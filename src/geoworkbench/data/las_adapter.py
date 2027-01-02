from __future__ import annotations

import io
import os
import re
import tempfile
from time import perf_counter, perf_counter_ns
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import lasio
import numpy as np

from geoworkbench.data.format_capabilities import CapabilityLevel, import_format_capabilities
from geoworkbench.data.las_import_report import (
    LasImportIssue,
    LasImportReport,
    LasIssueSeverity,
    LasSourceSnapshot,
)
from geoworkbench.data.las_export_plan import LasExportPlan, analyze_las_export
from geoworkbench.data.lossless_las import (
    LasSectionEditError,
    LosslessLasDocument,
    NewlineStyle,
    parse_lossless_las,
    read_lossless_las,
    replace_section_roles,
    section_role,
)
from geoworkbench.storage.atomic_file_publish import publish_staged_file
from geoworkbench.domain.models import (
    CurveData,
    CurveMetadata,
    Dataset,
    DatasetIndex,
    DatasetKind,
    DepthDomain,
    IndexRole,
    IndexType,
    new_id,
)
from geoworkbench.services.application_logging import log_event
from geoworkbench.services.depth_axis import DepthAxisReport, DepthDirection, analyze_depth_axis
from geoworkbench.services.index_detection import IndexColumn, detect_index_candidates
from geoworkbench.services.las_parameter_resolver import infer_canonical_mnemonic
from geoworkbench.services.process_metrics import process_memory_snapshot
from geoworkbench.services.semantic_channels import default_semantic_channel_dictionary
from geoworkbench.services.text_normalization import clean_display_text, clean_mnemonic, clean_uom_text


class LasImportError(RuntimeError):
    pass


class LasExportError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class LasInputLimits:
    max_file_size: int = 512 * 1024**2
    chunk_size: int = 1024 * 1024

    def __post_init__(self) -> None:
        for value, name in (
            (self.max_file_size, "max_file_size"),
            (self.chunk_size, "chunk_size"),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")


@dataclass(frozen=True, slots=True)
class LasImportResult:
    dataset: Dataset
    report: LasImportReport
    source_document: LosslessLasDocument


def import_las(path: str | Path, kind: DatasetKind = DatasetKind.GTI) -> Dataset:
    """Import a LAS dataset while preserving the original public API."""

    return import_las_with_report(path, kind).dataset


def import_las_with_report(
    path: str | Path,
    kind: DatasetKind = DatasetKind.GTI,
    *,
    limits: LasInputLimits | None = None,
) -> LasImportResult:
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(source)
    if source.suffix.lower() != ".las":
        raise LasImportError(f"Ожидался LAS-файл, получен: {source.suffix}")

    safety = limits or LasInputLimits()
    memory_started = process_memory_snapshot()
    import_started_at = perf_counter()
    try:
        source_document = read_lossless_las(
            source,
            max_bytes=safety.max_file_size,
            chunk_size=safety.chunk_size,
        )
        source_loaded_at = perf_counter()
        memory_source = process_memory_snapshot()

        parse_stream_started_ns = perf_counter_ns()
        decoded_source = io.TextIOWrapper(
            io.BytesIO(source_document.raw_bytes),
            encoding=source_document.encoding,
            errors="replace",
            newline=None,
        )
        parse_stream_setup_ns = perf_counter_ns() - parse_stream_started_ns

        parse_lasio_started_ns = perf_counter_ns()
        with decoded_source:
            header_las = lasio.read(
                decoded_source,
                ignore_header_errors=True,
                ignore_data=True,
                encoding=source_document.encoding,
                encoding_errors="replace",
                autodetect_encoding=False,
            )
        if _try_assign_fast_numeric_data(source_document, header_las):
            las = header_las
            parse_backend = "numpy-loadtxt"
        else:
            fallback_source = io.TextIOWrapper(
                io.BytesIO(source_document.raw_bytes),
                encoding=source_document.encoding,
                errors="replace",
                newline=None,
            )
            with fallback_source:
                las = lasio.read(
                    fallback_source,
                    ignore_header_errors=True,
                    encoding=source_document.encoding,
                    encoding_errors="replace",
                    autodetect_encoding=False,
                )
            parse_backend = "lasio"
        parse_lasio_ns = perf_counter_ns() - parse_lasio_started_ns

        parse_index_started_ns = perf_counter_ns()
        depth = np.asarray(las.index, dtype=np.float64).copy()
        parse_index_ns = perf_counter_ns() - parse_index_started_ns
        parsed_at = perf_counter()
        memory_parse = process_memory_snapshot()
    except Exception as exc:
        raise LasImportError(f"Не удалось прочитать LAS-файл: {source}") from exc

    materialization_started_ns = perf_counter_ns()
    index_curve = list(las.curves)[0]
    index_candidate = detect_index_candidates(
        (
            IndexColumn(
                curve_id="source-index",
                mnemonic=clean_mnemonic(index_curve.mnemonic, fallback="DEPT"),
                unit=clean_uom_text(index_curve.unit) if index_curve.unit else None,
                description=clean_display_text(index_curve.descr) if index_curve.descr else None,
                values=depth,
            ),
        )
    )[0]
    depth_domain = (
        _candidate_depth_domain(index_candidate.role, index_candidate.index_type)
        if index_candidate.confidence >= 0.7
        else DepthDomain.MD
    )
    dataset_id = new_id()
    dataset = Dataset(
        dataset_id=dataset_id,
        name=source.stem,
        kind=kind,
        depth_domain=depth_domain,
        depth=depth,
        source_path=source,
    )
    dataset.active_index.mnemonic = clean_mnemonic(index_curve.mnemonic, fallback="DEPT")
    dataset.active_index.unit = clean_uom_text(index_curve.unit) if index_curve.unit else None
    dataset.active_index.confidence = index_candidate.confidence
    dataset.active_index.evidence = index_candidate.evidence
    dataset.active_index.datetime_format = index_candidate.datetime_format
    dataset.active_index.timezone = index_candidate.timezone
    if index_candidate.confidence >= 0.7:
        dataset.active_index.index_type = index_candidate.index_type
        dataset.active_index.role = index_candidate.role

    semantic_dictionary = default_semantic_channel_dictionary()
    materialization_setup_ns = perf_counter_ns() - materialization_started_ns
    curve_values_ns = 0
    curve_canonical_ns = 0
    curve_semantic_ns = 0
    curve_store_ns = 0
    channel_issues: list[LasImportIssue] = []
    try:
        curve_values_started_ns = perf_counter_ns()
        curve_matrix = _curve_matrix_by_position(las, depth.shape)
        curve_values_ns += perf_counter_ns() - curve_values_started_ns
        for curve_index, item in enumerate(list(las.curves)[1:], start=1):
            raw_mnemonic = str(item.mnemonic)
            mnemonic = clean_mnemonic(raw_mnemonic)
            unit = clean_uom_text(item.unit) if item.unit else ""
            description = clean_display_text(item.descr) if item.descr else ""
            curve_stage_started_ns = perf_counter_ns()
            try:
                values = _curve_values_by_position(
                    las,
                    curve_index,
                    raw_mnemonic,
                    depth.shape,
                    matrix=curve_matrix,
                )
            except (IndexError, KeyError, TypeError, ValueError) as exc:
                curve_values_ns += perf_counter_ns() - curve_stage_started_ns
                # One malformed channel must not make an otherwise readable LAS
                # unusable.  Keep the source immutable, skip only that channel and
                # expose the exact reason in the import diagnostic report.
                channel_issues.append(
                    _warning(
                        "channel-import-skipped",
                        f"Канал {mnemonic or raw_mnemonic!r} пропущен: "
                        f"{type(exc).__name__}: {exc}",
                    )
                )
                continue
            curve_values_ns += perf_counter_ns() - curve_stage_started_ns

            curve_stage_started_ns = perf_counter_ns()
            canonical = infer_canonical_mnemonic(
                mnemonic,
                description=description,
                unit=unit,
            )
            curve_canonical_ns += perf_counter_ns() - curve_stage_started_ns

            curve_stage_started_ns = perf_counter_ns()
            semantic_context = semantic_dictionary.context(
                source_mnemonic=raw_mnemonic,
                mapped_mnemonic=mnemonic,
                source_uom=unit,
                description=description,
                canonical_mnemonic=canonical,
                mapping_evidence=(f"las_curve_index={curve_index}",),
            )
            semantic = semantic_dictionary.resolve_context(semantic_context)
            curve_semantic_ns += perf_counter_ns() - curve_stage_started_ns

            curve_stage_started_ns = perf_counter_ns()
            curve_id = new_id()
            dataset.curves[curve_id] = CurveData(
                metadata=CurveMetadata(
                    curve_id=curve_id,
                    original_mnemonic=mnemonic,
                    canonical_mnemonic=semantic.canonical_mnemonic,
                    unit=unit or None,
                    description=description or None,
                    source_dataset_id=dataset_id,
                    semantic=semantic,
                ),
                values=values,
            )
            curve_store_ns += perf_counter_ns() - curve_stage_started_ns
        headers_started_ns = perf_counter_ns()
        dataset.version_headers = {
            clean_mnemonic(item.mnemonic): clean_display_text(item.value) for item in las.version
        }
        dataset.headers = {
            clean_mnemonic(item.mnemonic): clean_display_text(item.value) for item in las.well
        }
        dataset.parameters = {
            clean_mnemonic(item.mnemonic): clean_display_text(item.value) for item in las.params
        }
        materialization_headers_ns = perf_counter_ns() - headers_started_ns
    except Exception as exc:
        raise LasImportError(
            f"Некорректные метаданные LAS-файла: {source}: "
            f"{type(exc).__name__}: {exc}"
        ) from exc
    dataset_materialized_at = perf_counter()
    memory_dataset = process_memory_snapshot()
    report = _build_import_report(
        source, source_document, las, depth, extra_issues=tuple(channel_issues)
    )
    report_built_at = perf_counter()
    memory_report = process_memory_snapshot()
    log_event(
        "las.import.performance",
        source_name=source.name,
        size_bytes=source_document.size_bytes,
        encoding=source_document.encoding,
        rows=int(depth.size),
        curves=len(dataset.curves),
        warnings=report.warning_count,
        source_ms=_elapsed_ms(import_started_at, source_loaded_at),
        parse_ms=_elapsed_ms(source_loaded_at, parsed_at),
        parse_backend=parse_backend,
        parse_stream_setup_ms=_elapsed_ns_ms(parse_stream_setup_ns),
        parse_lasio_ms=_elapsed_ns_ms(parse_lasio_ns),
        parse_index_ms=_elapsed_ns_ms(parse_index_ns),
        dataset_ms=_elapsed_ms(parsed_at, dataset_materialized_at),
        dataset_setup_ms=_elapsed_ns_ms(materialization_setup_ns),
        dataset_curve_values_ms=_elapsed_ns_ms(curve_values_ns),
        dataset_curve_canonical_ms=_elapsed_ns_ms(curve_canonical_ns),
        dataset_curve_semantic_ms=_elapsed_ns_ms(curve_semantic_ns),
        dataset_curve_store_ms=_elapsed_ns_ms(curve_store_ns),
        dataset_headers_ms=_elapsed_ns_ms(materialization_headers_ns),
        report_ms=_elapsed_ms(dataset_materialized_at, report_built_at),
        total_ms=_elapsed_ms(import_started_at, report_built_at),
        rss_start_bytes=memory_started.rss_bytes,
        rss_source_bytes=memory_source.rss_bytes,
        rss_parse_bytes=memory_parse.rss_bytes,
        rss_dataset_bytes=memory_dataset.rss_bytes,
        rss_report_bytes=memory_report.rss_bytes,
        peak_rss_bytes=_max_optional(
            memory_started.peak_rss_bytes,
            memory_source.peak_rss_bytes,
            memory_parse.peak_rss_bytes,
            memory_dataset.peak_rss_bytes,
            memory_report.peak_rss_bytes,
        ),
    )
    return LasImportResult(dataset=dataset, report=report, source_document=source_document)


def _elapsed_ms(started_at: float, finished_at: float) -> float:
    return round(max(0.0, finished_at - started_at) * 1000.0, 3)


def _elapsed_ns_ms(duration_ns: int) -> float:
    return round(max(0, int(duration_ns)) / 1_000_000.0, 3)


def _max_optional(*values: int | None) -> int | None:
    present = [value for value in values if value is not None]
    return max(present) if present else None


def _try_assign_fast_numeric_data(
    source_document: LosslessLasDocument,
    las: Any,
) -> bool:
    """Use a strict numeric fast path for ordinary unwrapped LAS data.

    Header parsing remains lasio-owned. The fast path is accepted only when one
    LAS 1.2/2.x ASCII section maps exactly to the declared curve count. Any
    unsupported layout or numeric parse error falls back to the established
    full lasio reader without changing source bytes.
    """

    version = (_section_value(getattr(las, "version", ()), "VERS") or "").strip()
    if not version.startswith(("1.2", "2.")):
        return False

    wrapped = (_section_value(getattr(las, "version", ()), "WRAP") or "NO").strip().upper()
    if wrapped not in {"", "NO"}:
        return False

    delimiter = (_section_value(getattr(las, "version", ()), "DLM") or "").strip().upper()
    if delimiter not in {"", "SPACE", "TAB"}:
        return False

    ascii_sections = tuple(
        section
        for section in source_document.sections
        if section_role(section.name) == "ascii"
    )
    curves = list(getattr(las, "curves", ()))
    if len(ascii_sections) != 1 or not curves:
        return False

    ascii_section = ascii_sections[0]
    numeric_lines = _iter_section_payload_lines(
        source_document.raw_bytes,
        ascii_section.start_offset,
        ascii_section.end_offset,
    )

    try:
        matrix = np.loadtxt(
            numeric_lines,
            dtype=np.float64,
            comments="#",
            ndmin=2,
        )
    except (OSError, TypeError, ValueError):
        return False

    if matrix.ndim != 2 or matrix.shape[1] != len(curves):
        return False

    null_value = _optional_float(_section_value(getattr(las, "well", ()), "NULL"))
    if null_value is not None:
        matrix[matrix == null_value] = np.nan

    for index, curve in enumerate(curves):
        curve.data = np.asarray(matrix[:, index], dtype=np.float64).copy()
    las.index_initial = np.asarray(las.index, dtype=np.float64).copy()
    return True


def _iter_section_payload_lines(
    raw_bytes: bytes,
    start_offset: int,
    end_offset: int,
) -> Iterable[bytes]:
    """Yield one bounded payload line at a time without copying the whole section."""

    # One forward scan avoids repeatedly searching the entire remaining section
    # for an absent CR or LF in files with a uniform newline convention.
    line_ends = re.compile(rb"\r\n|\r|\n").finditer(raw_bytes, start_offset, end_offset)
    header_end = next(line_ends, None)
    if header_end is None:
        return
    cursor = header_end.end()
    for line_end in line_ends:
        yield raw_bytes[cursor:line_end.start()]
        cursor = line_end.end()
    if cursor < end_offset:
        yield raw_bytes[cursor:end_offset]


def _curve_matrix_by_position(
    las: Any,
    expected_shape: tuple[int, ...],
) -> np.ndarray | None:
    """Materialize the lasio positional matrix once for the whole import.

    LASFile.data is a computed property in lasio. Reading it for every curve
    repeatedly rebuilds the full row-by-curve matrix and turns Dataset
    materialization into quadratic work. A single snapshot also preserves
    positional access for duplicate mnemonics.
    """

    matrix = np.asarray(getattr(las, "data", np.empty((0, 0))))
    if matrix.ndim != 2 or matrix.shape[0] != expected_shape[0]:
        return None
    return matrix


def _curve_values_by_position(
    las: Any,
    curve_index: int,
    raw_mnemonic: str,
    expected_shape: tuple[int, ...],
    *,
    matrix: np.ndarray | None = None,
) -> np.ndarray:
    """Read one curve from a pre-materialized positional matrix when available."""

    if matrix is not None:
        if curve_index >= matrix.shape[1]:
            raise IndexError(
                f"столбец {curve_index} отсутствует в матрице из {matrix.shape[1]} столбцов"
            )
        values = np.asarray(matrix[:, curve_index], dtype=np.float64).copy()
    else:
        values = np.asarray(las[raw_mnemonic], dtype=np.float64).copy()
    if values.shape != expected_shape:
        raise ValueError(
            f"размер {values.shape} не совпадает со шкалой индекса {expected_shape}"
        )
    return values


def _build_import_report(
    source: Path,
    source_document: LosslessLasDocument,
    las: Any,
    depth: np.ndarray,
    *,
    extra_issues: tuple[LasImportIssue, ...] = (),
) -> LasImportReport:
    depth_report = analyze_depth_axis(depth)
    version = _section_value(getattr(las, "version", ()), "VERS")
    wrap = _section_value(getattr(las, "version", ()), "WRAP")
    null_text = _section_value(getattr(las, "well", ()), "NULL")
    snapshot = LasSourceSnapshot(
        path=source,
        size_bytes=source_document.size_bytes,
        sha256=source_document.sha256,
        encoding=source_document.encoding,
        newline_style=source_document.newline_style,
        section_names=tuple(section.name for section in source_document.sections),
        las_version=version,
        wrap=wrap,
        null_value=_optional_float(null_text),
    )
    issues: list[LasImportIssue] = list(extra_issues)

    _append_structure_issues(issues, source_document)

    if version is None:
        issues.append(_warning("missing-version", "В LAS не удалось определить версию VERS"))
    elif import_format_capabilities("las", las_version=version).sample_read is not CapabilityLevel.VERIFIED:
        issues.append(
            _warning(
                "partial-version-support",
                f"LAS {version} открыт в режиме ограниченной совместимости",
            )
        )
    if snapshot.null_value is None:
        issues.append(_warning("missing-null", "Не удалось определить числовое значение NULL"))

    curve_names = [str(item.mnemonic).strip().casefold() for item in getattr(las, "curves", ())]
    duplicates = sorted(name for name, count in Counter(curve_names).items() if name and count > 1)
    if duplicates:
        issues.append(
            _warning(
                "duplicate-mnemonics",
                "Повторяющиеся мнемоники кривых: " + ", ".join(duplicates),
            )
        )

    direction_messages = {
        DepthDirection.DESCENDING: "Индекс записан по убыванию; исходные данные не изменены",
        DepthDirection.MIXED: "Индекс имеет смешанное направление",
        DepthDirection.CONSTANT: "Все конечные значения индекса одинаковы",
        DepthDirection.UNKNOWN: "Направление индекса определить невозможно",
    }
    if depth_report.direction in direction_messages:
        issues.append(
            _warning(
                f"index-{depth_report.direction}",
                direction_messages[depth_report.direction],
            )
        )
    if depth_report.duplicate_count:
        issues.append(
            _warning(
                "duplicate-index-values",
                f"Повторяющихся значений индекса: {depth_report.duplicate_count}",
            )
        )
    if depth_report.missing_count:
        issues.append(
            _warning(
                "missing-index-values",
                f"Пропущенных значений индекса: {depth_report.missing_count}",
            )
        )
    if not depth_report.is_uniform and depth.size > 1:
        issues.append(_warning("non-uniform-step", "Шаг индекса не является равномерным"))
    if depth_report.gap_count:
        issues.append(
            _warning("index-gaps", f"Обнаружено разрывов индекса: {depth_report.gap_count}")
        )

    _append_header_mismatches(issues, las, depth_report)
    return LasImportReport(snapshot, depth_report, tuple(issues))


def _append_header_mismatches(
    issues: list[LasImportIssue],
    las: Any,
    report: DepthAxisReport,
) -> None:
    for mnemonic, actual, label in (
        ("STRT", report.start, "STRT"),
        ("STOP", report.stop, "STOP"),
        ("STEP", report.nominal_step, "STEP"),
    ):
        declared = _optional_float(_section_value(getattr(las, "well", ()), mnemonic))
        if declared is None or actual is None:
            continue
        if mnemonic == "STEP":
            actual = -actual if report.direction is DepthDirection.DESCENDING else actual
        tolerance = max(abs(declared), abs(actual), 1.0) * 1e-6
        if not np.isclose(declared, actual, rtol=0.0, atol=tolerance):
            issues.append(
                _warning(
                    f"header-{mnemonic.casefold()}-mismatch",
                    f"{label} в заголовке ({declared:g}) не совпадает с данными ({actual:g})",
                )
            )


def _section_value(section: Iterable[Any], mnemonic: str) -> str | None:
    wanted = mnemonic.casefold()
    for item in section:
        if str(getattr(item, "mnemonic", "")).strip().casefold() == wanted:
            value = str(getattr(item, "value", "")).strip()
            return value or None
    return None


def _optional_float(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        parsed = float(value)
    except ValueError:
        return None
    return parsed if np.isfinite(parsed) else None


def _warning(code: str, message: str) -> LasImportIssue:
    return LasImportIssue(code, LasIssueSeverity.WARNING, message)


def _candidate_depth_domain(role: IndexRole, index_type: IndexType) -> DepthDomain:
    if role is IndexRole.TIME:
        return DepthDomain.TIME
    if index_type in {IndexType.MD, IndexType.TVD, IndexType.TVDSS}:
        return DepthDomain(index_type.value)
    return DepthDomain.MD


def _append_structure_issues(
    issues: list[LasImportIssue],
    document: LosslessLasDocument,
) -> None:
    if not document.sections:
        issues.append(_warning("missing-sections", "В исходнике не найдены секции LAS"))
        return
    names = [section.name for section in document.sections]
    counts = Counter(names)
    repeated = sorted(name for name, count in counts.items() if name and count > 1)
    if repeated:
        issues.append(
            _warning(
                "duplicate-sections",
                "Повторяющиеся секции LAS: " + ", ".join(repeated),
            )
        )
    ascii_aliases = {"a", "ascii", "ascii_log_data", "log_data"}
    if not any(name in ascii_aliases for name in names):
        issues.append(_warning("missing-ascii-section", "Не найдена секция данных ASCII"))
    if document.newline_style.value == "mixed":
        issues.append(_warning("mixed-newlines", "В исходнике смешаны типы перевода строк"))


def export_las(
    dataset: Dataset,
    target: str | Path,
    *,
    overwrite: bool = False,
    source_document: LosslessLasDocument | None = None,
    plan: LasExportPlan | None = None,
    finalize: Callable[[Path], None] | None = None,
) -> Path:
    """Write the complete LAS, including any annotations, before publication."""
    export_plan = plan or LasExportPlan()
    destination = Path(target)
    if destination.suffix.casefold() != ".las":
        raise LasExportError("Файл экспорта должен иметь расширение .las")
    if dataset.source_path is not None and _same_path(destination, dataset.source_path):
        raise LasExportError("Исходный LAS нельзя перезаписывать")
    if destination.exists() and not overwrite:
        raise FileExistsError(destination)
    active_values = np.asarray(dataset.active_index.values)
    if active_values.ndim != 1:
        raise LasExportError("Индекс LAS должен быть одномерным")
    analysis = analyze_las_export(dataset, export_plan, source_document)
    if not analysis.can_export:
        raise LasExportError("; ".join(issue.message for issue in analysis.errors))

    index_mnemonic = _las_index_mnemonic(dataset)
    mnemonics: set[str] = {index_mnemonic.casefold()}
    for curve in dataset.curves.values():
        mnemonic = curve.metadata.original_mnemonic.strip()
        normalized = mnemonic.casefold()
        if not mnemonic:
            raise LasExportError("Мнемоника кривой не может быть пустой")
        if normalized in mnemonics:
            raise LasExportError(f"Повторяющаяся или зарезервированная мнемоника: {mnemonic}")
        if curve.values.shape != active_values.shape:
            raise LasExportError(f"Размер кривой {mnemonic} не совпадает с активным индексом")
        mnemonics.add(normalized)

    destination.parent.mkdir(parents=True, exist_ok=True)
    las = _build_las_file(dataset, null_value=export_plan.null_value)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".tmp",
        dir=destination.parent,
    )
    os.close(fd)
    try:
        # lasio opens a path with the operating-system default encoding. On
        # Windows this is commonly CP1251, while the lossless composer parses
        # the generated temporary file independently. Russian descriptions then
        # caused a hidden UnicodeDecodeError during external-LAS insertion.
        # Write the intermediate document explicitly as UTF-8 and let the
        # lossless layer convert sections back to the original source encoding.
        with Path(temporary_name).open("w", encoding="utf-8", newline="") as stream:
            las.write(
                stream,
                version=export_plan.version.writer_value,
                wrap=export_plan.wrap,
                fmt=export_plan.number_format,
            )
            stream.flush()
            os.fsync(stream.fileno())
        if source_document is not None and export_plan.preserve_custom_sections:
            generated = parse_lossless_las(Path(temporary_name).read_bytes())
            composed = _compose_lossless_export(source_document, generated)
            Path(temporary_name).write_bytes(composed.to_bytes())
        if finalize is not None:
            finalize(Path(temporary_name))
        if finalize is not None or (source_document is not None and export_plan.preserve_custom_sections):
            # The composer and annotation writers may replace all bytes after
            # the initial fsync. Flush the completed file before publishing it.
            with Path(temporary_name).open("r+b") as stream:
                os.fsync(stream.fileno())
        publish_staged_file(temporary_name, destination, overwrite=overwrite)
    except (FileExistsError, LasExportError):
        raise
    except Exception as exc:
        raise LasExportError(f"Не удалось экспортировать LAS: {destination}") from exc
    finally:
        Path(temporary_name).unlink(missing_ok=True)
    return destination


def _compose_lossless_export(
    source: LosslessLasDocument,
    generated: LosslessLasDocument,
) -> LosslessLasDocument:
    generated_by_role = {
        role: generated.section_bytes(section)
        for section in generated.sections
        if (role := section_role(section.name)) is not None
    }
    source_roles = {
        role for section in source.sections if (role := section_role(section.name)) is not None
    }
    required_roles = {"version", "well", "curve", "ascii"}
    missing = required_roles - source_roles
    if missing:
        raise LasExportError(
            "Lossless-экспорт невозможен: отсутствуют секции " + ", ".join(sorted(missing))
        )
    missing_generated = source_roles - set(generated_by_role)
    if missing_generated:
        raise LasExportError(
            "Lossless-экспорт невозможен: генератор не создал секции "
            + ", ".join(sorted(missing_generated))
        )
    replacements = {
        role: _adapt_generated_section(payload, source)
        for role, payload in generated_by_role.items()
        if role in source_roles
    }
    try:
        return replace_section_roles(source, replacements)
    except LasSectionEditError as exc:
        raise LasExportError(f"Lossless-экспорт секций невозможен: {exc}") from exc


def _adapt_generated_section(payload: bytes, source: LosslessLasDocument) -> bytes:
    text = payload.decode("utf-8")
    if source.newline_style is not NewlineStyle.MIXED:
        newline = {
            NewlineStyle.CRLF: "\r\n",
            NewlineStyle.CR: "\r",
            NewlineStyle.LF: "\n",
            NewlineStyle.NONE: "\n",
        }[source.newline_style]
        text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", newline)
    try:
        target_encoding = "utf-8" if source.encoding == "utf-8-sig" else source.encoding
        return text.encode(target_encoding)
    except UnicodeEncodeError as exc:
        raise LasExportError(
            f"Новые данные нельзя представить в исходной кодировке {source.encoding}"
        ) from exc


def _build_las_file(dataset: Dataset, *, null_value: float) -> lasio.LASFile:
    las = lasio.LASFile()
    active = dataset.active_index
    index_mnemonic = _las_index_mnemonic(dataset)
    index_unit = active.unit or ("s" if active.role is IndexRole.TIME else "m")
    index_description = "ELAPSED TIME" if active.role is IndexRole.TIME else "MEASURED DEPTH"
    las.append_curve(
        index_mnemonic,
        np.asarray(active.values, dtype=np.float64),
        unit=index_unit,
        descr=index_description,
    )
    for curve in dataset.curves.values():
        las.append_curve(
            curve.metadata.original_mnemonic.strip(),
            np.asarray(curve.values, dtype=np.float64),
            unit=curve.metadata.unit or "",
            descr=curve.metadata.description or "",
        )
    _apply_header_values(
        las.version,
        {
            key: value
            for key, value in dataset.version_headers.items()
            if key not in {"VERS", "WRAP"}
        },
    )
    _apply_header_values(las.well, dataset.headers)
    _apply_header_values(las.params, dataset.parameters)
    _apply_active_index_headers(las, active)
    las.well["NULL"].value = null_value
    return las



def _apply_active_index_headers(las: lasio.LASFile, index: DatasetIndex) -> None:
    values = np.asarray(index.values, dtype=np.float64)
    finite = values[np.isfinite(values)]
    if not finite.size:
        return
    las.well["STRT"].value = float(finite[0])
    las.well["STOP"].value = float(finite[-1])
    differences = np.diff(finite)
    positive = differences[differences > 0]
    if positive.size:
        nominal_step = float(np.median(positive))
    else:
        negative = differences[differences < 0]
        nominal_step = float(np.median(negative)) if negative.size else 0.0
    las.well["STEP"].value = nominal_step
    unit = index.unit or ("s" if index.role is IndexRole.TIME else "m")
    las.well["STRT"].unit = unit
    las.well["STOP"].unit = unit
    las.well["STEP"].unit = unit


def _las_index_mnemonic(dataset: Dataset) -> str:
    active = dataset.active_index
    if active.role is IndexRole.TIME:
        mnemonic = active.mnemonic.strip().upper()
        return mnemonic if mnemonic in {"TIME", "ETIME"} else "TIME"
    mnemonic = active.mnemonic.strip().upper()
    return mnemonic if mnemonic in {"DEPT", "DEPTH", "MD", "TVD", "TVDSS"} else "DEPT"

def _apply_header_values(section, values: dict[str, str]) -> None:
    for mnemonic, value in values.items():
        try:
            section[mnemonic].value = value
        except KeyError:
            section.append(lasio.HeaderItem(mnemonic, "", value, ""))


def _same_path(first: Path, second: Path) -> bool:
    return first.expanduser().resolve(strict=False) == second.expanduser().resolve(strict=False)
