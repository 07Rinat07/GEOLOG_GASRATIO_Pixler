"""Native project codec with optional well-level integrity-test observations."""

from __future__ import annotations

from copy import deepcopy
from collections.abc import Mapping
from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any, cast

from geoworkbench.domain.localized_content import (
    normalize_content_language,
    validate_localized_texts,
)
from geoworkbench.domain.gas_context_events import (
    GasContextEvent,
    GasContextEventType,
    InterpretationImpact,
)
from geoworkbench.domain.integrity_tests import IntegrityTestObservation
from geoworkbench.domain.models import DepthDomain, DescriptionTemplateBlock, Project
from geoworkbench.domain.oil_show_observations import (
    OilShowObservation,
    oil_show_observations_from_list,
)
from geoworkbench.domain.translation_status import TranslationState, TranslationStatus
from geoworkbench.domain.report_annotations import (
    ReportAnnotationRecord,
    report_annotation_from_mapping,
    report_annotation_scope_id,
)
from geoworkbench.domain.report_composition import (
    DEFAULT_REPORT_CHART_PANELS,
    REPORT_CHART_DEPTH_PRESETS,
    report_chart_panels_from_mapping,
    InterpretationReportComposition,
    ReportHeaderFields,
    ReportLegendMode,
    ReportGeologyLegendPages,
    ReportLayoutProfile,
    ReportPageOrientation,
    ReportPrintOrder,
    ReportTrackVisibility,
    stable_report_composition_id,
)
from geoworkbench.project.integrity_tests import integrity_tests_from_records
from geoworkbench.services.report_preview_marks import preview_marks_from_list
from geoworkbench.storage import project_codec_v29 as _v29
from geoworkbench.storage.project_codec_v29 import (
    ProjectDocument as _V29ProjectDocument,
    ProjectFormatError,
)


# The base format is still emitted for projects that do not contain this ledger.
PROJECT_FORMAT_VERSION = 38
INTEGRITY_TESTS_PROJECT_FORMAT_VERSION = 39
_MAX_TEMPLATE_BLOCKS_PER_SAMPLE = 10_000
_BLOCK_KEYS = {"block_id", "template_id", "template_version", "text_i18n"}
_GAS_CONTEXT_EVENT_KEYS_V35_LEGACY = {
    "event_id",
    "event_type",
    "top_depth",
    "bottom_depth",
    "impact",
    "confirmed",
    "reported_total_gas",
    "reported_unit",
    "comment",
    "source",
}
_GAS_CONTEXT_EVENT_KEYS = {
    *_GAS_CONTEXT_EVENT_KEYS_V35_LEGACY,
    "depth_domain",
}
_MAX_GAS_CONTEXT_EVENTS_PER_WELL = 100_000


@dataclass(slots=True)
class ProjectDocument(_V29ProjectDocument):
    """Current project document plus persisted report presentation compositions."""

    report_compositions: dict[str, InterpretationReportComposition] = field(default_factory=dict)


_REPORT_COMPOSITION_KEYS_V37 = {"orientation", "print_order", "cuttings", "lba"}
_REPORT_COMPOSITION_KEYS_LEGEND = {*_REPORT_COMPOSITION_KEYS_V37, "legend_mode"}
_REPORT_COMPOSITION_KEYS_HEADERS = {*_REPORT_COMPOSITION_KEYS_LEGEND, "headers"}
_REPORT_COMPOSITION_KEYS = {
    *_REPORT_COMPOSITION_KEYS_HEADERS,
    "composition_id",
    "layout_profile",
    "show_summary",
    "show_conclusion",
    "annotations",
    "preview_marks",
    "chart_panels",
    "target_depth_per_page",
    "geology_legend_pages",
}
_REPORT_HEADER_KEYS_LEGACY = {
    "report_title",
    "report_subtitle",
    "project_name",
    "well_name",
    "field_name",
    "location",
    "operator_name",
    "contractor_name",
    "rig_name",
    "dataset_name",
    "document_number",
    "revision",
    "document_status",
    "report_date",
    "prepared_by",
    "checked_by",
    "approved_by",
    "confidentiality",
    "remarks",
}
_REPORT_HEADER_KEYS_PROFILE = {*_REPORT_HEADER_KEYS_LEGACY, "report_profile"}
_REPORT_HEADER_KEYS = {*_REPORT_HEADER_KEYS_PROFILE, "summary", "conclusion"}
_REPORT_HEADER_LANGUAGES = {"ru", "kk", "en"}


def _report_optional_bool(
    data: dict[str, object],
    key: str,
    *,
    default: bool,
) -> bool:
    value = data.get(key, default)
    if not isinstance(value, bool):
        raise ProjectFormatError("Видимость narrative sections должна быть логической")
    return value


def _report_header_from_dict(data: object) -> ReportHeaderFields:
    if not isinstance(data, dict):
        raise ProjectFormatError("Некорректные реквизиты report composition")
    keys = set(data)
    if (
        not _REPORT_HEADER_KEYS_LEGACY <= keys
        or keys - _REPORT_HEADER_KEYS
    ):
        raise ProjectFormatError("Некорректные реквизиты report composition")
    profile = data.get("report_profile", "standard")
    if not isinstance(profile, str):
        raise ProjectFormatError("Профиль реквизитов report composition должен быть строкой")
    profile = profile.strip().casefold() or "standard"
    if len(profile) > 100:
        raise ProjectFormatError("Профиль реквизитов report composition превышает допустимый размер")
    values: dict[str, str] = {"report_profile": profile}
    for key in _REPORT_HEADER_KEYS - {"report_profile"}:
        value = data.get(key, "")
        if not isinstance(value, str):
            raise ProjectFormatError("Реквизиты report composition должны быть строками")
        maximum = 10_000 if key in {"remarks", "summary", "conclusion"} else 2_000
        if len(value) > maximum:
            raise ProjectFormatError("Реквизиты report composition превышают допустимый размер")
        values[key] = value
    return ReportHeaderFields(**values)


def _report_headers_from_dict(data: object) -> dict[str, ReportHeaderFields]:
    if not isinstance(data, dict) or set(data) - _REPORT_HEADER_LANGUAGES:
        raise ProjectFormatError("Некорректные языковые реквизиты report composition")
    return {
        language: _report_header_from_dict(raw)
        for language, raw in data.items()
    }


_MAX_REPORT_ANNOTATIONS_PER_COMPOSITION = 10_000


def _report_annotations_from_list(data: object) -> tuple[ReportAnnotationRecord, ...]:
    if not isinstance(data, list) or len(data) > _MAX_REPORT_ANNOTATIONS_PER_COMPOSITION:
        raise ProjectFormatError("report annotations должны быть ограниченным списком")
    try:
        annotations = tuple(report_annotation_from_mapping(item) for item in data)
    except (TypeError, ValueError) as exc:
        raise ProjectFormatError("Некорректная report annotation") from exc
    identifiers = [item.annotation_id for item in annotations]
    if len(identifiers) != len(set(identifiers)):
        raise ProjectFormatError("ID report annotations не должны повторяться")
    return annotations


def _report_depth_per_page(raw: dict[str, object]) -> float:
    value = raw.get("target_depth_per_page", REPORT_CHART_DEPTH_PRESETS[0])
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProjectFormatError("Некорректный масштаб PDF-графиков")
    if float(value) not in REPORT_CHART_DEPTH_PRESETS:
        raise ProjectFormatError("Недопустимый масштаб PDF-графиков")
    return float(value)


def _report_compositions_from_dict(
    data: object,
) -> dict[str, InterpretationReportComposition]:
    if not isinstance(data, dict) or len(data) > 100_000:
        raise ProjectFormatError("report_compositions должен быть ограниченным объектом")
    result: dict[str, InterpretationReportComposition] = {}
    for dataset_id, raw in data.items():
        if not isinstance(dataset_id, str) or not dataset_id.strip():
            raise ProjectFormatError("ID набора для report composition не может быть пустым")
        if not isinstance(raw, dict):
            raise ProjectFormatError("Некорректная report composition")
        raw_keys = set(raw)
        if (
            not _REPORT_COMPOSITION_KEYS_V37 <= raw_keys
            or raw_keys - _REPORT_COMPOSITION_KEYS
        ):
            raise ProjectFormatError("Некорректная report composition")
        try:
            headers = _report_headers_from_dict(raw.get("headers", {}))
            if "composition_id" in raw:
                composition_id = raw["composition_id"]
            else:
                composition_id = stable_report_composition_id(dataset_id)
            if (
                not isinstance(composition_id, str)
                or not composition_id.strip()
                or len(composition_id) > 128
            ):
                raise ProjectFormatError("Некорректный ID report composition")
            result[dataset_id] = InterpretationReportComposition(
                composition_id=composition_id.strip(),
                orientation=ReportPageOrientation(raw["orientation"]),
                print_order=ReportPrintOrder(raw["print_order"]),
                cuttings=ReportTrackVisibility(raw["cuttings"]),
                lba=ReportTrackVisibility(raw["lba"]),
                legend_mode=ReportLegendMode(
                    raw.get("legend_mode", ReportLegendMode.FULL.value)
                ),
                geology_legend_pages=ReportGeologyLegendPages(
                    raw.get(
                        "geology_legend_pages",
                        ReportGeologyLegendPages.FIRST_CHART_PAGE.value,
                    )
                ),
                layout_profile=ReportLayoutProfile(
                    raw.get("layout_profile", ReportLayoutProfile.MODERN_OILFIELD.value)
                ),
                show_summary=_report_optional_bool(
                    raw, "show_summary", default=True
                ),
                show_conclusion=_report_optional_bool(
                    raw, "show_conclusion", default=True
                ),
                annotations=_report_annotations_from_list(raw.get("annotations", [])),
                preview_marks=preview_marks_from_list(raw.get("preview_marks", [])),
                chart_panels=(
                    report_chart_panels_from_mapping(raw["chart_panels"])
                    if "chart_panels" in raw else DEFAULT_REPORT_CHART_PANELS
                ),
                target_depth_per_page=_report_depth_per_page(raw),
                header_ru=headers.get("ru"),
                header_kk=headers.get("kk"),
                header_en=headers.get("en"),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ProjectFormatError("Некорректная report composition") from exc
    return result


def _validate_report_composition_bindings(
    document: ProjectDocument,
) -> None:
    dataset_owners: dict[str, str] = {}
    for well_id, well in document.project.wells.items():
        for dataset_id in well.datasets:
            previous = dataset_owners.setdefault(dataset_id, well_id)
            if previous != well_id:
                raise ProjectFormatError(
                    f"Dataset {dataset_id} принадлежит нескольким скважинам"
                )

    unknown = set(document.report_compositions) - set(dataset_owners)
    if unknown:
        raise ProjectFormatError(
            "Report composition ссылается на неизвестный набор: "
            + ", ".join(sorted(unknown))
        )

    for dataset_id, composition in document.report_compositions.items():
        expected_scope = report_annotation_scope_id(
            dataset_owners[dataset_id],
            dataset_id,
            composition.composition_id,
        )
        foreign = [
            annotation.annotation_id
            for annotation in composition.annotations
            if annotation.scope_id != expected_scope
        ]
        if foreign:
            raise ProjectFormatError(
                "Report annotation имеет чужую область владения: "
                + ", ".join(sorted(foreign))
            )


def _validated_i18n(value: object, *, maximum: int) -> dict[str, str]:
    if not isinstance(value, Mapping):
        raise ProjectFormatError("Некорректное локализованное поле интерпретации")
    try:
        return validate_localized_texts(
            cast("Mapping[str, str]", value),
            maximum=maximum,
            allow_undetermined=True,
        )
    except (TypeError, ValueError) as exc:
        raise ProjectFormatError("Некорректное локализованное поле интерпретации") from exc


def _validated_revisions(value: object) -> dict[str, int]:
    if not isinstance(value, Mapping):
        raise ProjectFormatError("authored_field_revisions должен быть объектом")
    revisions: dict[str, int] = {}
    for field_id, revision in value.items():
        if not isinstance(field_id, str) or not field_id.strip():
            raise ProjectFormatError("ID авторского поля не может быть пустым")
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
            raise ProjectFormatError("Ревизия авторского поля должна быть неотрицательной")
        revisions[field_id] = revision
    return revisions


def _validated_source_languages(value: object) -> dict[str, str]:
    if not isinstance(value, Mapping):
        raise ProjectFormatError("authored_field_source_languages должен быть объектом")
    source_languages: dict[str, str] = {}
    for field_id, language in value.items():
        if not isinstance(field_id, str) or not field_id.strip():
            raise ProjectFormatError("ID авторского поля не может быть пустым")
        normalized_field_id = field_id.strip()
        if normalized_field_id in source_languages:
            raise ProjectFormatError("ID языков оригинала авторских полей не должны повторяться")
        if not isinstance(language, str):
            raise ProjectFormatError("Язык оригинала авторского поля должен быть строкой")
        try:
            source_languages[normalized_field_id] = normalize_content_language(language)
        except ValueError as exc:
            raise ProjectFormatError("Некорректный язык оригинала авторского поля") from exc
    return source_languages


def _format_version(data: dict[str, Any]) -> int:
    version = data.get("format_version", 1)
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise ProjectFormatError("Некорректная версия формата проекта")
    if version > INTEGRITY_TESTS_PROJECT_FORMAT_VERSION:
        raise ProjectFormatError(
            f"Версия проекта {version} новее поддерживаемой {INTEGRITY_TESTS_PROJECT_FORMAT_VERSION}"
        )
    return version


def _template_block_from_dict(data: object) -> DescriptionTemplateBlock:
    if not isinstance(data, dict) or set(data) != _BLOCK_KEYS:
        raise ProjectFormatError("Некорректный блок шаблона описания шлама")
    block_id, template_id, version = (
        data["block_id"],
        data["template_id"],
        data["template_version"],
    )
    if not isinstance(block_id, str) or not block_id.strip():
        raise ProjectFormatError("ID блока шаблона описания не может быть пустым")
    if not isinstance(template_id, str) or not template_id.strip():
        raise ProjectFormatError("ID шаблона описания не может быть пустым")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise ProjectFormatError("Некорректная версия шаблона описания")
    texts = validate_localized_texts(data["text_i18n"], maximum=2_000_000)
    if set(texts) != {"ru", "kk", "en"}:
        raise ProjectFormatError("Блок шаблона должен содержать снимок RU/KK/EN")
    return DescriptionTemplateBlock(block_id, template_id, version, texts)


def _gas_context_events_from_dict(
    data: object,
    *,
    version: int,
) -> list[GasContextEvent]:
    if not isinstance(data, list) or len(data) > _MAX_GAS_CONTEXT_EVENTS_PER_WELL:
        raise ProjectFormatError("gas_context_events должен быть ограниченным списком")
    expected_keys = (
        _GAS_CONTEXT_EVENT_KEYS
        if version >= 36
        else _GAS_CONTEXT_EVENT_KEYS_V35_LEGACY
    )
    events: list[GasContextEvent] = []
    for raw in data:
        if not isinstance(raw, dict) or frozenset(raw) != frozenset(expected_keys):
            raise ProjectFormatError("Некорректная запись gas context event")
        try:
            impact_raw = raw["impact"]
            depth_domain_raw = raw.get("depth_domain")
            event = GasContextEvent(
                event_id=raw["event_id"],
                event_type=GasContextEventType(raw["event_type"]),
                top_depth=raw["top_depth"],
                bottom_depth=raw["bottom_depth"],
                depth_domain=(
                    DepthDomain(depth_domain_raw)
                    if depth_domain_raw is not None
                    else None
                ),
                impact=(
                    InterpretationImpact(impact_raw)
                    if impact_raw is not None
                    else None
                ),
                confirmed=raw["confirmed"],
                reported_total_gas=raw["reported_total_gas"],
                reported_unit=raw["reported_unit"],
                comment=raw["comment"],
                source=raw["source"],
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ProjectFormatError("Некорректная запись gas context event") from exc
        events.append(event)
    ids = [event.event_id for event in events]
    if len(ids) != len(set(ids)):
        raise ProjectFormatError("ID gas context events не должны повторяться")
    return events


def _legacy_payload_and_blocks(
    data: dict[str, Any], version: int
) -> tuple[
    dict[str, Any],
    dict[tuple[str, str], list[DescriptionTemplateBlock]],
    dict[tuple[str, str], tuple[dict[str, str], dict[str, str]]],
    dict[tuple[str, str, str], tuple[dict[str, str], dict[str, str]]],
    dict[str, dict[str, dict[str, TranslationStatus]]],
    dict[str, dict[str, int]],
    dict[str, dict[str, str]],
    dict[str, list[GasContextEvent]],
    dict[tuple[str, str], list[OilShowObservation]],
    dict[str, list[IntegrityTestObservation]],
]:
    legacy = deepcopy(data)
    found: dict[tuple[str, str], list[DescriptionTemplateBlock]] = {}
    interpretation_texts: dict[tuple[str, str], tuple[dict[str, str], dict[str, str]]] = {}
    interval_texts: dict[tuple[str, str, str], tuple[dict[str, str], dict[str, str]]] = {}
    translation_statuses: dict[str, dict[str, dict[str, TranslationStatus]]] = {}
    authored_field_revisions: dict[str, dict[str, int]] = {}
    authored_field_source_languages: dict[str, dict[str, str]] = {}
    gas_context_events: dict[str, list[GasContextEvent]] = {}
    show_observations: dict[tuple[str, str], list[OilShowObservation]] = {}
    integrity_test_observations: dict[str, list[IntegrityTestObservation]] = {}
    root = legacy.get("project", legacy)
    wells = root.get("wells", {}) if isinstance(root, dict) else {}
    if not isinstance(wells, dict):
        raise ProjectFormatError("Список скважин должен быть объектом")
    for well_id, well in wells.items():
        if not isinstance(well, dict):
            continue
        raw_tests = well.pop("integrity_test_observations", [])
        if version >= INTEGRITY_TESTS_PROJECT_FORMAT_VERSION:
            try:
                integrity_test_observations[str(well_id)] = list(integrity_tests_from_records(raw_tests))
            except (TypeError, ValueError) as exc:
                raise ProjectFormatError("Некорректный журнал испытаний целостности скважины") from exc
        elif not isinstance(raw_tests, list) or raw_tests:
            raise ProjectFormatError("Журнал испытаний целостности требует формат проекта 39")
        raw_gas_context_events = well.pop("gas_context_events", [])
        if version >= 35:
            gas_context_events[str(well_id)] = _gas_context_events_from_dict(
                raw_gas_context_events,
                version=version,
            )
        raw_source_languages = well.pop("authored_field_source_languages", {})
        if version >= 34:
            authored_field_source_languages[str(well_id)] = _validated_source_languages(
                raw_source_languages
            )
        raw_field_revisions = well.pop("authored_field_revisions", {})
        if version >= 33:
            authored_field_revisions[str(well_id)] = _validated_revisions(raw_field_revisions)
        raw_statuses = well.pop("translation_statuses", {})
        if version >= 32:
            if not isinstance(raw_statuses, dict):
                raise ProjectFormatError("translation_statuses должен быть объектом")
            parsed_fields: dict[str, dict[str, TranslationStatus]] = {}
            for field_id, languages in raw_statuses.items():
                if (
                    not isinstance(field_id, str)
                    or not field_id.strip()
                    or not isinstance(languages, dict)
                ):
                    raise ProjectFormatError("Некорректное состояние переводимого поля")
                parsed_languages: dict[str, TranslationStatus] = {}
                for language, raw_status in languages.items():
                    if not isinstance(raw_status, dict):
                        raise ProjectFormatError("Некорректное состояние перевода")
                    try:
                        language_code = normalize_content_language(language)
                        parsed_languages[language_code] = TranslationStatus(
                            state=TranslationState(raw_status["state"]),
                            source_language=raw_status["source_language"],
                            source_revision=raw_status["source_revision"],
                            translation_revision=raw_status.get("translation_revision", 0),
                            dependency_revisions=dict(raw_status.get("dependency_revisions", {})),
                        )
                    except (KeyError, TypeError, ValueError) as exc:
                        raise ProjectFormatError("Некорректное состояние перевода") from exc
                parsed_fields[field_id] = parsed_languages
            translation_statuses[str(well_id)] = parsed_fields
        cuttings = well.get("cuttings", [])
        if not isinstance(cuttings, list):
            continue
        for sample in cuttings:
            if not isinstance(sample, dict):
                continue
            # The frozen v29 decoder has no knowledge of the independent show schema.
            if version >= 38:
                raw_shows = sample.pop("show_observations", [])
                try:
                    parsed_shows = oil_show_observations_from_list(raw_shows)
                except (TypeError, ValueError) as error:
                    raise ProjectFormatError("Некорректные независимые наблюдения нефтепроявлений") from error
                show_observations[(str(well_id), str(sample.get("sample_id", "")))] = parsed_shows
            raw = sample.pop("description_template_blocks", [])
            if version < 30:
                continue
            if not isinstance(raw, list) or len(raw) > _MAX_TEMPLATE_BLOCKS_PER_SAMPLE:
                raise ProjectFormatError("История шаблонов описания слишком велика")
            blocks = [_template_block_from_dict(item) for item in raw]
            ids = [item.block_id for item in blocks]
            if len(ids) != len(set(ids)):
                raise ProjectFormatError("ID блоков шаблонов описания не должны повторяться")
            found[(str(well_id), str(sample.get("sample_id", "")))] = blocks
        interpretations = well.get("interpretations", {})
        if isinstance(interpretations, dict):
            for interpretation_id, interpretation in interpretations.items():
                if not isinstance(interpretation, dict):
                    continue
                name_i18n = interpretation.pop("name_i18n", {})
                description_i18n = interpretation.pop("description_i18n", {})
                if version >= 31:
                    interpretation_texts[(str(well_id), str(interpretation_id))] = (
                        _validated_i18n(name_i18n, maximum=200),
                        _validated_i18n(description_i18n, maximum=4_000),
                    )
                intervals = interpretation.get("intervals", [])
                if not isinstance(intervals, list):
                    continue
                for interval in intervals:
                    if not isinstance(interval, dict):
                        continue
                    label_i18n = interval.pop("label_i18n", {})
                    comment_i18n = interval.pop("comment_i18n", {})
                    if version >= 31:
                        interval_texts[
                            (
                                str(well_id),
                                str(interpretation_id),
                                str(interval.get("interval_id", "")),
                            )
                        ] = (
                            _validated_i18n(label_i18n, maximum=300),
                            _validated_i18n(comment_i18n, maximum=4_000),
                        )
    if version >= 30 and "format_version" in legacy:
        legacy["format_version"] = _v29.PROJECT_FORMAT_VERSION
    return (
        legacy,
        found,
        interpretation_texts,
        interval_texts,
        translation_statuses,
        authored_field_revisions,
        authored_field_source_languages,
        gas_context_events,
        show_observations,
        integrity_test_observations,
    )


def _attach_blocks(
    project: Project,
    blocks: dict[tuple[str, str], list[DescriptionTemplateBlock]],
    interpretation_texts: dict[tuple[str, str], tuple[dict[str, str], dict[str, str]]],
    interval_texts: dict[tuple[str, str, str], tuple[dict[str, str], dict[str, str]]],
    translation_statuses: dict[str, dict[str, dict[str, TranslationStatus]]],
    authored_field_revisions: dict[str, dict[str, int]],
    authored_field_source_languages: dict[str, dict[str, str]],
    gas_context_events: dict[str, list[GasContextEvent]],
    show_observations: dict[tuple[str, str], list[OilShowObservation]],
    integrity_test_observations: dict[str, list[IntegrityTestObservation]],
) -> None:
    for well_id, well in project.wells.items():
        well.translation_statuses = translation_statuses.get(well_id, {})
        well.authored_field_revisions = authored_field_revisions.get(well_id, {})
        well.authored_field_source_languages = authored_field_source_languages.get(well_id, {})
        well.gas_context_events = gas_context_events.get(well_id, [])
        well.integrity_test_observations = integrity_test_observations.get(well_id, [])
        for sample in well.cuttings:
            sample.description_template_blocks = blocks.get((well_id, sample.sample_id), [])
            sample.show_observations = show_observations.get((well_id, sample.sample_id), [])
        for interpretation_id, interpretation in well.interpretations.items():
            interpretation.name_i18n, interpretation.description_i18n = interpretation_texts.get(
                (well_id, interpretation_id), ({}, {})
            )
            for interval in interpretation.intervals:
                interval.label_i18n, interval.comment_i18n = interval_texts.get(
                    (well_id, interpretation_id, interval.interval_id), ({}, {})
                )


def project_from_dict(data: dict[str, Any]) -> Project:
    # A bare project object has no document-level version marker and therefore
    # follows the current schema. Versioned documents are handled below.
    version = (
        _format_version(data)
        if "format_version" in data
        else INTEGRITY_TESTS_PROJECT_FORMAT_VERSION
    )
    (
        legacy,
        blocks,
        interpretation_texts,
        interval_texts,
        statuses,
        revisions,
        source_languages,
        gas_context_events,
        show_observations,
        integrity_test_observations,
    ) = _legacy_payload_and_blocks(data, version)
    project = _v29.project_from_dict(legacy)
    _attach_blocks(
        project,
        blocks,
        interpretation_texts,
        interval_texts,
        statuses,
        revisions,
        source_languages,
        gas_context_events,
        show_observations,
        integrity_test_observations,
    )
    return project


def project_document_from_dict(data: dict[str, Any]) -> ProjectDocument:
    version = _format_version(data)
    report_compositions = (
        _report_compositions_from_dict(data.get("report_compositions", {}))
        if version >= 37
        else {}
    )
    payload = deepcopy(data)
    payload.pop("report_compositions", None)
    (
        legacy,
        blocks,
        interpretation_texts,
        interval_texts,
        statuses,
        revisions,
        source_languages,
        gas_context_events,
        show_observations,
        integrity_test_observations,
    ) = _legacy_payload_and_blocks(payload, version)
    legacy_document = _v29.project_document_from_dict(legacy)
    document = ProjectDocument(
        project=legacy_document.project,
        tablet_layouts=legacy_document.tablet_layouts,
        tablet_presets=legacy_document.tablet_presets,
        source_documents=legacy_document.source_documents,
        import_reports=legacy_document.import_reports,
        image_assets=legacy_document.image_assets,
        rock_code_profiles=legacy_document.rock_code_profiles,
        rock_code_source_bindings=legacy_document.rock_code_source_bindings,
        report_compositions=report_compositions,
    )
    _attach_blocks(
        document.project,
        blocks,
        interpretation_texts,
        interval_texts,
        statuses,
        revisions,
        source_languages,
        gas_context_events,
        show_observations,
        integrity_test_observations,
    )
    _validate_report_composition_bindings(document)
    return document


def load_project_document(path: str | Path, *, max_size_mb: int = 512) -> ProjectDocument:
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(source)
    if source.stat().st_size > max_size_mb * 1024 * 1024:
        raise ProjectFormatError(f"Файл проекта превышает лимит {max_size_mb} МБ")
    try:
        raw = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ProjectFormatError(f"Не удалось прочитать проект: {source}") from exc
    if not isinstance(raw, dict):
        raise ProjectFormatError("Корень проекта должен быть JSON-объектом")
    document = project_document_from_dict(raw)
    try:
        document.source_documents = _v29.load_source_documents(
            source, dict(raw.get("source_artifacts", {}))
        )
        _v29._validate_report_artifact_consistency(document)
        document.image_assets = _v29.load_image_assets(source, raw.get("image_assets", {}))
    except (_v29.SourceArtifactError, _v29.ImageAssetError) as exc:
        raise ProjectFormatError(str(exc)) from exc
    missing_logo_assets = {
        entry.asset_id for entry in document.project.logo_catalog.values()
    } - set(document.image_assets)
    if missing_logo_assets:
        raise ProjectFormatError(
            "Каталог логотипов ссылается на отсутствующие image assets: "
            + ", ".join(sorted(missing_logo_assets))
        )
    missing_passport_assets = {
        asset_ref
        for well in document.project.wells.values()
        if well.passport is not None
        for asset_ref in well.passport.logo_refs.values()
        if asset_ref
    } - set(document.image_assets)
    if missing_passport_assets:
        raise ProjectFormatError("Паспорт скважины ссылается на отсутствующие image assets")
    return document


def load_project(path: str | Path, *, max_size_mb: int = 512) -> Project:
    return load_project_document(path, max_size_mb=max_size_mb).project


def __getattr__(name: str) -> Any:
    return getattr(_v29, name)
