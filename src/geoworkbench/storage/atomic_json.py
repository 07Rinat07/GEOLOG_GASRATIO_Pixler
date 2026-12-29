from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any, TextIO
from collections.abc import Callable

import numpy as np

from geoworkbench.data.las_import_report import LasImportReport, validate_import_report
from geoworkbench.data.lossless_las import LosslessLasDocument
from geoworkbench.domain.models import Project
from geoworkbench.domain.rock_code_profiles import (
    RockCodeProfileRecord,
    RockCodeSourceBindingRecord,
)
from geoworkbench.domain.well_passport import validate_passport
from geoworkbench.project.integrity_tests import validate_integrity_tests
from geoworkbench.printing.image_assets import ImageAsset, save_image_assets
from geoworkbench.domain.report_annotations import (
    report_annotation_scope_id,
    report_annotation_to_dict,
)
from geoworkbench.domain.report_composition import (
    ReportChartPanelSettings,
    REPORT_CHART_DEPTH_PRESETS,
    InterpretationReportComposition,
    ReportGeologyLegendPages,
    ReportHeaderFields,
    ensure_report_composition_id,
)
from geoworkbench.services.report_preview_marks import preview_marks_to_list
from geoworkbench.storage.project_codec import (
    INTEGRITY_TESTS_PROJECT_FORMAT_VERSION,
    PROJECT_FORMAT_VERSION,
)
from geoworkbench.storage.source_artifacts import save_source_documents
from geoworkbench.tablet.layout_codec import layout_to_dict
from geoworkbench.tablet.models import TabletLayout


def _default(value: Any) -> Any:
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, Path):
        return str(value)
    if hasattr(value, "value"):
        return value.value
    raise TypeError(f"Неподдерживаемый тип: {type(value)!r}")


def _write_json_stream(stream: TextIO, document: object) -> None:
    """Write compatible JSON with a bounded text buffer, not a whole-project string."""
    encoder = json.JSONEncoder(ensure_ascii=False, indent=2, default=_default)
    fragments: list[str] = []
    buffered = 0
    for fragment in encoder.iterencode(document):
        fragments.append(fragment)
        buffered += len(fragment)
        if buffered >= 1_048_576:
            stream.write("".join(fragments))
            fragments.clear()
            buffered = 0
    if fragments:
        stream.write("".join(fragments))


def _validate_rock_profile_ledgers(
    profiles: dict[str, RockCodeProfileRecord],
    bindings: dict[str, RockCodeSourceBindingRecord],
) -> None:
    for digest, profile_record in profiles.items():
        if digest != profile_record.profile_sha256:
            raise ValueError("Ключ профиля не совпадает с profile_sha256")
    for source_digest, binding in bindings.items():
        if source_digest != binding.source_sha256:
            raise ValueError("Ключ источника не совпадает с source_sha256")
        bound_profile = profiles.get(binding.profile_sha256)
        if bound_profile is None:
            raise ValueError("Привязка источника ссылается на отсутствующий профиль")
        if bound_profile.supplier_name != binding.supplier_name:
            raise ValueError(
                "Поставщик привязки не совпадает с поставщиком ревизии профиля"
            )


def _validate_report_header(header: ReportHeaderFields | None) -> None:
    if header is None:
        return
    profile = str(getattr(header, "report_profile", "")).strip().casefold()
    if not profile or len(profile) > 100:
        raise ValueError("Профиль реквизитов report composition некорректен")
    for key, value in asdict(header).items():
        if key == "report_profile":
            continue
        if not isinstance(value, str):
            raise ValueError("Реквизиты report composition должны быть строками")
        maximum = 10_000 if key in {"remarks", "summary", "conclusion"} else 2_000
        if len(value) > maximum:
            raise ValueError("Реквизиты report composition превышают допустимый размер")


def _validate_report_compositions(
    project: Project,
    compositions: dict[str, InterpretationReportComposition],
) -> None:
    dataset_owners: dict[str, str] = {}
    for well_id, well in project.wells.items():
        for dataset_id in well.datasets:
            previous = dataset_owners.setdefault(dataset_id, well_id)
            if previous != well_id:
                raise ValueError(f"Dataset {dataset_id} принадлежит нескольким скважинам")
    unknown = set(compositions) - set(dataset_owners)
    if unknown:
        raise ValueError(
            "Report composition ссылается на неизвестный набор: "
            + ", ".join(sorted(unknown))
        )
    for dataset_id, composition in compositions.items():
        if not isinstance(composition.geology_legend_pages, ReportGeologyLegendPages):
            raise ValueError("Invalid report geology legend page policy")
        if not isinstance(composition.chart_panels, ReportChartPanelSettings):
            raise ValueError("Invalid report chart panel settings")
        if (
            isinstance(composition.target_depth_per_page, bool)
            or not isinstance(composition.target_depth_per_page, (int, float))
            or float(composition.target_depth_per_page) not in REPORT_CHART_DEPTH_PRESETS
        ):
            raise ValueError("Invalid report chart depth density")
        if (
            not composition.composition_id.strip()
            or len(composition.composition_id) > 128
        ):
            raise ValueError("Некорректный ID report composition")
        _validate_report_header(composition.header_ru)
        _validate_report_header(composition.header_kk)
        _validate_report_header(composition.header_en)
        if not isinstance(composition.show_summary, bool) or not isinstance(
            composition.show_conclusion, bool
        ):
            raise ValueError("Видимость narrative sections должна быть логической")
        preview_marks_to_list(composition.preview_marks)
        if len(composition.annotations) > 10_000:
            raise ValueError("report annotations превышают допустимое количество")
        identifiers = [annotation.annotation_id for annotation in composition.annotations]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("ID report annotations не должны повторяться")
        expected_scope = report_annotation_scope_id(
            dataset_owners[dataset_id],
            dataset_id,
            composition.composition_id,
        )
        for annotation in composition.annotations:
            report_annotation_to_dict(annotation)
            if annotation.scope_id != expected_scope:
                raise ValueError("Report annotation имеет чужую область владения")


def save_project(
    project: Project,
    target: Path,
    *,
    tablet_layouts: dict[str, TabletLayout] | None = None,
    tablet_presets: dict[str, TabletLayout] | None = None,
    report_compositions: dict[str, InterpretationReportComposition] | None = None,
    source_documents: dict[str, LosslessLasDocument] | None = None,
    import_reports: dict[str, LasImportReport] | None = None,
    image_assets: dict[str, ImageAsset] | None = None,
    rock_code_profiles: dict[str, RockCodeProfileRecord] | None = None,
    rock_code_source_bindings: dict[str, RockCodeSourceBindingRecord] | None = None,
    payload_transform: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> None:
    format_version = PROJECT_FORMAT_VERSION
    for well in project.wells.values():
        validate_integrity_tests(well.integrity_test_observations)
        if well.integrity_test_observations:
            format_version = INTEGRITY_TESTS_PROJECT_FORMAT_VERSION
        if well.passport is not None:
            passport = validate_passport(well.passport)
            if set(filter(None, passport.logo_refs.values())) - set(image_assets or {}):
                raise ValueError("Паспорт скважины ссылается на отсутствующие image assets")
    target.parent.mkdir(parents=True, exist_ok=True)
    documents = source_documents or {}
    dataset_ids = {dataset_id for well in project.wells.values() for dataset_id in well.datasets}
    source_artifact_ids = {
        revision.artifact_id
        for well in project.wells.values()
        for dataset in well.datasets.values()
        for revision in dataset.source_revisions
    }
    unknown_document_ids = set(documents) - dataset_ids - source_artifact_ids
    if unknown_document_ids:
        unknown = ", ".join(sorted(unknown_document_ids))
        raise ValueError(f"Source document ссылается на неизвестный набор: {unknown}")
    reports = import_reports or {}
    unknown_report_ids = set(reports) - dataset_ids
    if unknown_report_ids:
        unknown = ", ".join(sorted(unknown_report_ids))
        raise ValueError(f"Import report ссылается на неизвестный набор: {unknown}")
    for report in reports.values():
        validate_import_report(report)
    for dataset_id in set(documents) & set(reports):
        document_source = documents[dataset_id]
        report_source = reports[dataset_id].source
        if (
            document_source.size_bytes != report_source.size_bytes
            or document_source.sha256 != report_source.sha256
        ):
            raise ValueError(f"Import report не соответствует source document: {dataset_id}")
    profiles = rock_code_profiles or {}
    bindings = rock_code_source_bindings or {}
    compositions = {
        dataset_id: ensure_report_composition_id(composition, dataset_id)
        for dataset_id, composition in (report_compositions or {}).items()
    }
    _validate_rock_profile_ledgers(profiles, bindings)
    _validate_report_compositions(project, compositions)
    source_artifacts = save_source_documents(target, documents)
    image_asset_manifest = save_image_assets(target, image_assets or {})
    project_payload = asdict(project)
    for well_payload in project_payload["wells"].values():
        if not well_payload["integrity_test_observations"]:
            del well_payload["integrity_test_observations"]
    document = {
        "format_version": format_version,
        "project": project_payload,
        "tablet_layouts": {
            dataset_id: layout_to_dict(layout)
            for dataset_id, layout in (tablet_layouts or {}).items()
        },
        "tablet_presets": {
            name: layout_to_dict(layout) for name, layout in (tablet_presets or {}).items()
        },
        "report_compositions": {
            dataset_id: {
                "composition_id": composition.composition_id,
                "orientation": composition.orientation.value,
                "print_order": composition.print_order.value,
                "cuttings": composition.cuttings.value,
                "lba": composition.lba.value,
                "legend_mode": composition.legend_mode.value,
                "geology_legend_pages": composition.geology_legend_pages.value,
                "layout_profile": composition.layout_profile.value,
                "target_depth_per_page": composition.target_depth_per_page,
                "chart_panels": {
                    "order": [panel.value for panel in composition.chart_panels.order],
                    "hidden": [panel.value for panel in composition.chart_panels.hidden],
                    **({"ratio_scale": composition.chart_panels.ratio_scale}
                       if composition.chart_panels.ratio_scale != "auto" else {}),
                },
                "show_summary": composition.show_summary,
                "show_conclusion": composition.show_conclusion,
                "annotations": [
                    report_annotation_to_dict(annotation)
                    for annotation in composition.annotations
                ],
                "preview_marks": preview_marks_to_list(composition.preview_marks),
                "headers": {
                    language: asdict(header)
                    for language, header in (
                        ("ru", composition.header_ru),
                        ("kk", composition.header_kk),
                        ("en", composition.header_en),
                    )
                    if header is not None
                },
            }
            for dataset_id, composition in compositions.items()
        },
        "source_artifacts": source_artifacts,
        "image_assets": image_asset_manifest,
        "import_reports": {dataset_id: asdict(report) for dataset_id, report in reports.items()},
        "rock_code_profiles": {
            digest: asdict(profile) for digest, profile in profiles.items()
        },
        "rock_code_source_bindings": {
            digest: asdict(binding) for digest, binding in bindings.items()
        },
    }
    if payload_transform is not None:
        document = payload_transform(document)
    fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            _write_json_stream(stream, document)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, target)
    except Exception:
        Path(temp_name).unlink(missing_ok=True)
        raise
