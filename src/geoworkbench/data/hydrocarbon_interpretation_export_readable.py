from __future__ import annotations

from geoworkbench.data.report_document_control_excel import write_document_control_sheet

import os
from pathlib import Path
import tempfile
from collections.abc import Callable, Iterator

import numpy as np
from openpyxl import Workbook  # type: ignore[import-untyped]
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side  # type: ignore[import-untyped]
from openpyxl.worksheet.table import Table, TableStyleInfo  # type: ignore[import-untyped]
from openpyxl.utils import get_column_letter  # type: ignore[import-untyped]

from geoworkbench.data.hydrocarbon_interpretation_export import (
    HydrocarbonInterpretationExportError,
)
from geoworkbench.data.spreadsheet_safety import (
    protect_spreadsheet_row,
    protect_spreadsheet_value,
)
from geoworkbench.domain.depth_interval import scope_dataset
from geoworkbench.domain.models import CurveData, Dataset
from geoworkbench.services.geology_depth_alignment import supports_saved_md_geology
from geoworkbench.printing.hydrocarbon_report_i18n import hydrocarbon_report_labels
from geoworkbench.printing.report_visual_system import REPORT_BRAND_WORDMARK
from geoworkbench.printing.hydrocarbon_interpretation_report_identity import InterpretationReportIdentity
from geoworkbench.printing.report_document_control import report_document_control, resolved_report_identity
from geoworkbench.services.hydrocarbon_interpretation import (
    HydrocarbonCandidateInterval,
    HydrocarbonInterpretationReport,
    ManualInterpretationInterval,
    candidate_evidence_summary,
    fluid_hypothesis_basis,
    fluid_hypothesis_label,
)
from geoworkbench.services.interval_gas_statistics import (
    CandidateIntervalGasStatistics,
    IntervalCurveStatistics,
    absolute_gas_components_summary,
    build_candidate_interval_statistics,
    build_interval_statistics,
    enhanced_fluid_hypothesis_basis,
    is_normalized_primary_gas,
)
from geoworkbench.services.lba_standard import describe_lba_assessment
from geoworkbench.services.gas_context_report_labels import (
    gas_context_type_text, gas_context_impact_label, gas_context_identity_label,
)

from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.interpretation_geology_interval_evidence import (
    EvidenceKind, GasGeologyIntervalEvidence,
)
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.interpretation_geology_field_handoff import (
    ConfirmedGeologyFieldSelection,
    verified_geology_field_html_handoff,
)
from geoworkbench.services.interpretation_geology_evidence_export import verified_report_geology_evidence
from geoworkbench.services.interpretation_gis_evidence_handoff import (
    ConfirmedGisGeologySelection, verified_gis_geology_handoff,
)
from geoworkbench.services.interpretation_gis_interval_evidence import GasGeologyGisIntervalEvidence
from geoworkbench.services.interpretation_gis_interval_evidence_html import (
    GisEvidenceTable, gis_interval_evidence_table,
)
from geoworkbench.services.interpretation_geology_interval_evidence_html import (
    GeologyEvidenceTable, geology_interval_evidence_table,
)
from geoworkbench.services.interpretation_method_comparison import MethodComparisonInterval
from geoworkbench.services.interpretation_method_comparison_html import method_comparison_table
from geoworkbench.services.hydrocarbon_interpretation_report_locale import (
    localize_method_calculation,
    localize_method_name,
)
from geoworkbench.services.hydrocarbon_interpretation_legacy import (
    pixler_assessment_labels,
)
from geoworkbench.services.interpretation_classification_audit import (
    CLASSIFICATION_AUDIT_SCHEMA,
    CLASSIFICATION_AUDIT_SHEET,
    interpretation_classification_audit_json,
)
from geoworkbench.services.parameter_labels import (
    localized_curve_name,
    localized_curve_reference,
)
from geoworkbench.services.opus_report_labels import opus_report_label


_EXCEL_MAX_ROWS = 1_048_576
_EXCEL_MAX_CELL_CHARACTERS = 32_767

def export_readable_hydrocarbon_interpretation_xlsx(
    report: HydrocarbonInterpretationReport,
    dataset: Dataset,
    target: str | Path,
    *,
    language: AppLanguage = AppLanguage.RU,
    overwrite: bool = False,
    progress: Callable[[str, int, int], None] | None = None,
    identity: InterpretationReportIdentity | None = None,
    method_comparisons: tuple[MethodComparisonInterval, ...] = (),
    geology_evidence: tuple[GasGeologyIntervalEvidence, ...] = (),
    session: ProjectSession | None = None,
    geology_field_selection: ConfirmedGeologyFieldSelection | None = None,
    geology_source_key: tuple[object, ...] | None = None,
    gis_selection: ConfirmedGisGeologySelection | None = None,
    gis_source_key: tuple[object, ...] | None = None,
    current_gis_report: Callable[[], HydrocarbonInterpretationReport] | None = None,
) -> Path:
    # Keep the live dataset identity even after scoping the export arrays.
    source_dataset = dataset

    def verify_gis() -> GasGeologyGisIntervalEvidence | None:
        if gis_selection is None:
            if gis_source_key is not None or current_gis_report is not None:
                raise ValueError("Excel GIS source requires a confirmed selection")
            return None
        if (
            session is None or gis_source_key is None or not callable(current_gis_report)
            or session.current_dataset is not source_dataset
        ):
            raise ValueError("Excel GIS selection requires its live dataset, source key and report builder")
        return verified_gis_geology_handoff(
            session, report, current_gis_report(), gis_selection,
            source_key=gis_source_key, target="excel",
        )

    gis_evidence = verify_gis()
    if gis_evidence is not None:
        if geology_evidence or geology_field_selection is not None or geology_source_key is not None:
            raise ValueError("Excel GIS approval cannot be combined with a separate geology approval")
        geology_evidence = (gis_evidence.geology,)
    selected_fields: tuple[tuple[EvidenceKind, str], ...] = ()
    if geology_field_selection is not None:
        if session is None or geology_source_key is None:
            raise ValueError("Excel selected fields require a live session and source key")
        confirmed, selected_fields = verified_geology_field_html_handoff(
            session, report, geology_field_selection, source_key=geology_source_key,
        )
        if geology_evidence and geology_evidence != confirmed:
            raise ValueError("Excel measured fields and observations differ")
        geology_evidence = confirmed
    elif geology_source_key is not None:
        raise ValueError("Excel source key requires confirmed measured fields")
    labels = hydrocarbon_report_labels(language)
    if dataset.dataset_id != report.dataset_id:
        raise HydrocarbonInterpretationExportError(labels.xlsx_dataset_mismatch)
    invalid_curves = tuple(
        curve.metadata.original_mnemonic
        for curve in dataset.curves.values()
        if curve.values.size != dataset.active_index.values.size
    )
    if invalid_curves:
        names = ", ".join(invalid_curves[:5])
        suffix = "…" if len(invalid_curves) > 5 else ""
        raise HydrocarbonInterpretationExportError(
            f"{labels.xlsx_invalid_sample_count}: {names}{suffix}"
        )
    if geology_evidence and (
        dataset.active_index_id != report.depth_axis_id
        or not supports_saved_md_geology(dataset)
    ):
        raise ValueError("Measured geology evidence requires the report's metre MD dataset axis")
    dataset = scope_dataset(dataset, report.analysis_depth_interval)
    if dataset.depth.size + 1 > _EXCEL_MAX_ROWS:
        raise HydrocarbonInterpretationExportError(
            labels.xlsx_row_limit.format(
                rows=dataset.depth.size,
                limit=_EXCEL_MAX_ROWS - 1,
            )
        )
    verified_report_geology_evidence(report, geology_evidence)
    geology_tables = tuple(
        geology_interval_evidence_table(item, language, fields=selected_fields)
        for item in geology_evidence
    )
    # Legacy intervals contribute seven structural rows; measured-field
    # detail adds a section title, headings and one row per selected field.
    geology_rows = sum(
        7 + len(item.coverage_rows) + len(item.rows)
        + (2 + len(item.field_coverage_rows) if item.field_coverage_rows else 0)
        for item in geology_tables
    )
    if geology_rows > _EXCEL_MAX_ROWS:
        raise HydrocarbonInterpretationExportError("Geology evidence exceeds the Excel row limit")
    for row in _geology_evidence_rows(geology_tables):
        # Formula protection may add an apostrophe: check the exact stored text,
        # before openpyxl can silently truncate it or any target is prepared.
        if any(
            isinstance(value, str) and len(value) > _EXCEL_MAX_CELL_CHARACTERS
            for value in protect_spreadsheet_row(row)
        ):
            raise HydrocarbonInterpretationExportError(
                "Geology evidence exceeds the Excel cell text limit"
            )
    gis_table = (
        gis_interval_evidence_table(gis_evidence, language) if gis_evidence is not None else None
    )
    if gis_table is not None:
        for row in ((gis_table.title,), (gis_table.notice,), gis_table.headings, *gis_table.rows):
            if any(
                isinstance(value, str)
                and len(value.encode("utf-16-le")) // 2 > _EXCEL_MAX_CELL_CHARACTERS
                for value in protect_spreadsheet_row(row)
            ):
                raise HydrocarbonInterpretationExportError("GIS evidence exceeds the Excel cell text limit")
    destination = Path(target)
    if destination.suffix.casefold() != ".xlsx":
        destination = destination.with_suffix(".xlsx")
    if destination.exists() and not overwrite:
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)

    _notify(progress, labels.progress_prepare, 0, 100)
    # One immutable identity for the visible interpretation sheet and the
    # document-control sheet. Previously the former read stale report fields
    # while the latter read the user's saved well/project information.
    details = resolved_report_identity(report, identity, language)
    workbook = Workbook()
    try:
        main = workbook.active
        main.title = labels.sheet_interpretation
        _write_main_sheet(main, report, dataset, language, details, custom_title=identity is not None)
        _notify(progress, labels.progress_intervals, 15, 100)
        _write_methods_sheet(workbook, report, language)
        if method_comparisons:
            _write_method_comparisons_sheet(
                workbook, method_comparisons, language, depth_unit=report.depth_unit,
            )
        if geology_tables:
            _write_geology_evidence_sheet(workbook, geology_tables, language)
        if gis_table is not None:
            _write_gis_evidence_sheet(workbook, gis_table, language)
        _write_opus_gasomer_sheet(workbook, report, language)
        _write_gas_context_sheet(workbook, report, language)
        _write_whole_well_sheet(
            workbook,
            report,
            dataset,
            language=language,
            progress=progress,
        )
        _write_document_control_sheet(workbook, details, language)
        _write_classification_audit_sheet(workbook, report)
        _notify(progress, labels.progress_save, 95, 100)
        # Check after progress callbacks, which may dispatch events and mutate
        # the current well or report while a workbook is in preparation.
        if geology_field_selection is not None:
            if session is None or geology_source_key is None:
                raise ValueError("Excel selected fields require a live session and source key")
            current, fields = verified_geology_field_html_handoff(
                session, report, geology_field_selection, source_key=geology_source_key,
            )
            if current != geology_evidence or fields != selected_fields:
                raise ValueError("Excel measured field approval changed during export")

        if verify_gis() != gis_evidence:
            raise ValueError("Excel GIS approval changed during export")

        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{destination.stem}-",
            suffix=".xlsx",
            dir=destination.parent,
        )
        os.close(descriptor)
        temporary = Path(temporary_name)
        try:
            workbook.save(temporary)
            if geology_field_selection is not None:
                if session is None or geology_source_key is None:
                    raise ValueError("Excel selected fields require a live session and source key")
                current, fields = verified_geology_field_html_handoff(
                    session, report, geology_field_selection, source_key=geology_source_key,
                )
                if current != geology_evidence or fields != selected_fields:
                    raise ValueError("Excel measured field approval changed before commit")
            if verify_gis() != gis_evidence:
                raise ValueError("Excel GIS approval changed before commit")
            os.replace(temporary, destination)
            _notify(progress, labels.progress_ready, 100, 100)
        except Exception as exc:
            temporary.unlink(missing_ok=True)
            if isinstance(exc, (FileExistsError, HydrocarbonInterpretationExportError)):
                raise
            raise HydrocarbonInterpretationExportError(
                f"{labels.xlsx_export_failed}: {destination}"
            ) from exc
    finally:
        workbook.close()
    return destination



_GEOLOGY_EVIDENCE_SHEET_NAMES: dict[AppLanguage, str] = {
    AppLanguage.RU: "Газ и геология MD",
    AppLanguage.KK: "Газ және геология MD",
    AppLanguage.EN: "Gas and geology MD",
}


def _geology_evidence_rows(
    presentations: tuple[GeologyEvidenceTable, ...],
) -> Iterator[tuple[str, ...]]:
    for item in presentations:
        yield from (
            (item.title,), (item.intro,), (item.interval,), (item.coverage_title,),
            item.coverage_headings,
        )
        yield from item.coverage_rows
        if item.field_coverage_rows:
            yield (item.field_coverage_title,)
            yield item.field_coverage_headings
            yield from item.field_coverage_rows
        yield item.headings
        yield from item.rows
        yield ()


def _write_geology_evidence_sheet(
    workbook: Workbook,
    presentations: tuple[GeologyEvidenceTable, ...],
    language: AppLanguage,
) -> None:
    """Publish selected source observations using the shared HTML/Word projection."""

    sheet = workbook.create_sheet(_GEOLOGY_EVIDENCE_SHEET_NAMES[language])
    for row in _geology_evidence_rows(presentations):
        sheet.append(protect_spreadsheet_row(row))
    _format_auxiliary_sheet(sheet, widths=(32, 40, 32, 32, 100), wrap_header=True)
    # Several narrative/coverage/observation sections are not one sortable table.
    sheet.auto_filter.ref = None
    sheet.sheet_view.showGridLines = False


_GIS_EVIDENCE_SHEET_NAMES: dict[AppLanguage, str] = {
    AppLanguage.RU: "Исходные ГИС MD",
    AppLanguage.KK: "Бастапқы ГИС MD",
    AppLanguage.EN: "Source GIS MD",
}


def _write_gis_evidence_sheet(
    workbook: Workbook, presentation: GisEvidenceTable, language: AppLanguage,
) -> None:
    """Keep discrete GIS observations separate from geological depth coverage."""
    sheet = workbook.create_sheet(_GIS_EVIDENCE_SHEET_NAMES[language])
    for row in ((presentation.title,), (presentation.notice,), presentation.headings, *presentation.rows):
        sheet.append(protect_spreadsheet_row(row))
    # The two ranges are generated from measured numbers. Store their exact text
    # without the apostrophe used to protect arbitrary source metadata.
    for row_index, row in enumerate(presentation.rows, start=4):
        for column, bounds in enumerate(row[8:10], start=9):
            sheet.cell(row=row_index, column=column, value=bounds).data_type = "s"
    _format_auxiliary_sheet(
        sheet, widths=(30, 32, 32, 16, 40, 14, 18, 14, 24, 24, 22), wrap_header=True,
    )
    sheet.merge_cells("A1:K1")
    sheet.merge_cells("A2:K2")
    sheet.row_dimensions[2].height = 30
    for cell in sheet[3]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="315A7D")
    sheet.freeze_panes = "A4"
    sheet.auto_filter.ref = f"A3:K{sheet.max_row}"
    sheet.sheet_view.showGridLines = False


_METHOD_COMPARISON_SHEET_NAMES: dict[AppLanguage, str] = {
    AppLanguage.RU: "Сравнение методов",
    AppLanguage.KK: "Әдістерді салыстыру",
    AppLanguage.EN: "Method comparison",
}


def _write_method_comparisons_sheet(
    workbook: Workbook,
    comparisons: tuple[MethodComparisonInterval, ...],
    language: AppLanguage,
    *,
    depth_unit: str,
) -> None:
    """Record the same evidence and reasons as PDF/HTML, with audit IDs hidden."""

    presentation = method_comparison_table(
        comparisons, language, depth_unit=depth_unit,
    )
    if len(presentation.rows) + 1 > _EXCEL_MAX_ROWS:
        raise HydrocarbonInterpretationExportError(
            "Method comparison exceeds the Excel row limit"
        )
    sheet = workbook.create_sheet(_METHOD_COMPARISON_SHEET_NAMES[language])
    sheet.append((*presentation.headings, "reason_code", "reason_schema_version"))
    for entry in presentation.rows:
        sheet.append(
            protect_spreadsheet_row(
                (*entry.cells, entry.reason_code, entry.reason_version)
            )
        )
    _format_auxiliary_sheet(
        sheet, widths=(28, 28, 29, 76, 100, 22, 22), wrap_header=True,
    )
    # Stable machine-audit provenance stays in the file but is not a client
    # facing replacement for the localized explanation.
    sheet.column_dimensions["F"].hidden = True
    sheet.column_dimensions["G"].hidden = True
    sheet.sheet_view.showGridLines = False


def _write_document_control_sheet(
    workbook: Workbook,
    details: InterpretationReportIdentity,
    language: AppLanguage,
) -> None:
    snapshot = report_document_control(details, language)
    write_document_control_sheet(workbook, snapshot, language)



def _write_classification_audit_sheet(
    workbook: Workbook,
    report: HydrocarbonInterpretationReport,
) -> None:
    sheet = workbook.create_sheet(CLASSIFICATION_AUDIT_SHEET)
    sheet.append(("schema", "chunk_index", "payload_json"))
    payload = interpretation_classification_audit_json(report)
    # Even supplementary Unicode characters fit Excel's 32767 UTF-16-unit limit.
    chunk_size = 16_000
    for index, offset in enumerate(range(0, len(payload), chunk_size)):
        sheet.append((CLASSIFICATION_AUDIT_SCHEMA, index, payload[offset:offset + chunk_size]))
        # A split chunk can start with '='. Preserve exact JSON as literal text.
        sheet.cell(row=index + 2, column=3).data_type = "s"
    sheet.sheet_state = "hidden"


def _write_gas_context_sheet(
    workbook: Workbook,
    report: HydrocarbonInterpretationReport,
    language: AppLanguage,
) -> None:
    if not report.gas_context_events:
        return
    title = {
        AppLanguage.RU: "Газовый контекст",
        AppLanguage.KK: "Газ контексті",
        AppLanguage.EN: "Gas context",
    }[language]
    headers = {
        AppLanguage.RU: (
            "Тип газа", "Кровля", "Подошва", "Статус", "Влияние",
            "Измеренный TG", "TG мин", "TG среднее", "TG макс",
            "Измеренные C1–C5 min/mean/max",
            "Ручной TG / QC", "Единица QC", "QC Δ к среднему TG", "Единица Δ",
            "Комментарий", "Источник", "Event ID",
        ),
        AppLanguage.KK: (
            "Газ түрі", "Жоғарғы", "Төменгі", "Күй", "Әсер",
            "Өлшенген TG", "TG ең аз", "TG орташа", "TG ең көп",
            "Өлшенген C1–C5 min/mean/max",
            "Қолмен TG / QC", "QC бірлігі", "Орташа TG-ге QC Δ", "Δ бірлігі",
            "Түсініктеме", "Дереккөз", "Event ID",
        ),
        AppLanguage.EN: (
            "Gas type", "Top", "Bottom", "Status", "Impact",
            "Measured TG", "TG min", "TG mean", "TG max",
            "Measured C1–C5 min/mean/max",
            "Manual TG / QC", "QC unit", "QC Δ vs mean TG", "Δ unit",
            "Comment", "Source", "Event ID",
        ),
    }[language]
    headers = (*headers[:-1], gas_context_identity_label(language))
    confirmed = {
        AppLanguage.RU: "подтверждено",
        AppLanguage.KK: "расталған",
        AppLanguage.EN: "confirmed",
    }[language]
    audit_by_id = {item.event_id: item for item in report.gas_context_audit}

    def component_summary(audit) -> str:
        if audit is None or not audit.measured_components:
            return ""
        parts: list[str] = []
        for item in audit.measured_components:
            if item.minimum is None or item.mean is None or item.maximum is None:
                continue
            unit = f" {item.unit}" if item.unit else ""
            parts.append(
                f"{localized_curve_name(item.mnemonic, language=language)}: "
                f"{item.minimum:.6g}/{item.mean:.6g}/{item.maximum:.6g}{unit}"
            )
        return "; ".join(parts)

    sheet = workbook.create_sheet(title)
    sheet.append(headers)
    for event in report.gas_context_events:
        audit = audit_by_id.get(event.event_id)
        measured = audit.measured_total_gas if audit is not None else None
        sheet.append(
            protect_spreadsheet_row(
                (
                    gas_context_type_text(event.event_type, language),
                    event.top_depth,
                    event.bottom_depth,
                    confirmed,
                    gas_context_impact_label(event.effective_impact, language),
                    (
                        ""
                        if measured is None
                        else localized_curve_name(
                            measured.mnemonic,
                            language=language,
                        ) + (f" [{measured.unit}]" if measured.unit else "")
                    ),
                    None if measured is None else measured.minimum,
                    None if measured is None else measured.mean,
                    None if measured is None else measured.maximum,
                    component_summary(audit),
                    event.reported_total_gas,
                    event.reported_unit or "",
                    None if audit is None else audit.qc_delta_vs_measured_mean,
                    "" if audit is None else audit.qc_delta_unit,
                    event.comment,
                    event.source,
                    event.event_id,
                )
            )
        )
    last_row = 1 + len(report.gas_context_events)
    table = Table(displayName="GasContextEvents", ref=f"A1:Q{last_row}")
    table.tableStyleInfo = TableStyleInfo(
        name="TableStyleMedium2",
        showFirstColumn=False,
        showLastColumn=False,
        showRowStripes=True,
        showColumnStripes=False,
    )
    sheet.add_table(table)

    audit_last_row = last_row
    sheet.freeze_panes = "A2"
    widths = (24, 14, 14, 16, 24, 22, 14, 14, 14, 64, 16, 14, 18, 14, 44, 18, 40)
    for column, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(column)].width = width
    for row in sheet.iter_rows(min_row=1, max_row=audit_last_row, min_col=1, max_col=17):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)


def _write_main_sheet(
    sheet,
    report: HydrocarbonInterpretationReport,
    dataset: Dataset,
    language: AppLanguage,
    details: InterpretationReportIdentity,
    *,
    custom_title: bool = False,
) -> None:
    labels = hydrocarbon_report_labels(language)
    sheet.sheet_view.showGridLines = False
    sheet.merge_cells("A1:W1")
    report_title = (
        labels.title_opus
        if report.report_profile == "opus"
        else labels.title_standard
    )
    sheet["A1"] = protect_spreadsheet_value(
        details.report_title if custom_title and details.report_title else report_title
    )
    print_wordmark = "&B" + REPORT_BRAND_WORDMARK.replace("&", "&&") + "&B"
    sheet.oddHeader.left.text = print_wordmark
    sheet.oddFooter.left.text = print_wordmark
    sheet["A1"].font = Font(size=16, bold=True, color="FFFFFF")
    sheet["A1"].fill = PatternFill("solid", fgColor="17365D")
    sheet["A1"].alignment = Alignment(horizontal="center", vertical="center")
    sheet.row_dimensions[1].height = 28

    metadata = (
        (labels.project, details.project_name, labels.well, details.well_name),
        (
            labels.dataset, details.dataset_name,
            {AppLanguage.RU: "Интервал", AppLanguage.KK: "Аралық", AppLanguage.EN: "Interval"}[language]
            if details.interval else "",
            details.interval,
        ),
        (
            labels.primary_gas_curve,
            localized_curve_reference(
                report.primary_mnemonic,
                language=language,
            ) if report.primary_mnemonic else "-",
            "",
            "",
        ),
        (
            labels.prospective_count,
            len(report.candidates),
            labels.confirmed_count,
            len(report.manual_intervals),
        ),
    )
    for row_index, metadata_row in enumerate(metadata, start=2):
        sheet.cell(row_index, 1, metadata_row[0])
        sheet.cell(row_index, 2, protect_spreadsheet_value(metadata_row[1]))
        sheet.cell(row_index, 5, metadata_row[2])
        sheet.cell(row_index, 6, protect_spreadsheet_value(metadata_row[3]))
        for column in (1, 5):
            sheet.cell(row_index, column).font = Font(bold=True, color="17365D")
        sheet.merge_cells(start_row=row_index, start_column=2, end_row=row_index, end_column=4)
        sheet.merge_cells(start_row=row_index, start_column=6, end_row=row_index, end_column=9)

    sheet.merge_cells("A7:W7")
    sheet["A7"] = labels.note_zero_missing
    sheet["A7"].fill = PatternFill("solid", fgColor="FFF2CC")
    sheet["A7"].font = Font(italic=True, color="7F6000")
    sheet["A7"].alignment = Alignment(wrap_text=True, vertical="center")
    sheet.row_dimensions[7].height = 34

    group_specs = (
        ("A8:H8", labels.group_interval, "D9EAF7"),
        ("I8:L8", labels.group_raw_gas, "E2F0D9"),
        ("M8:P8", labels.group_normalized_gas if is_normalized_primary_gas(report.primary_mnemonic) else labels.primary_gas_curve, "FCE4D6"),
        ("Q8:Q8", labels.group_anomaly, "E4DFEC"),
        ("R8:W8", labels.group_control, "DDEBF7"),
    )
    for range_name, title, color in group_specs:
        if ":" in range_name and range_name.split(":", 1)[0] != range_name.split(":", 1)[1]:
            sheet.merge_cells(range_name)
        cell = sheet[range_name.split(":", 1)[0]]
        cell.value = title
        cell.fill = PatternFill("solid", fgColor=color)
        cell.font = Font(bold=True, color="17365D")
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for column, value in enumerate(labels.headers, start=1):
        cell = sheet.cell(9, column, value)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="315A7D")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    sheet.row_dimensions[9].height = 58

    rows: list[tuple[object, ...]] = []
    candidate_ranges: list[tuple[float, float]] = []
    for index, candidate in enumerate(report.candidates, start=1):
        statistics = build_candidate_interval_statistics(dataset, candidate)
        matching_manual = _matching_manual_intervals(report, candidate.top_depth, candidate.bottom_depth)
        rows.append(
            _candidate_row(
                index,
                report,
                candidate,
                statistics,
                matching_manual,
                language,
            )
        )
        candidate_ranges.append((candidate.top_depth, candidate.bottom_depth))

    manual_only = [
        item
        for item in report.manual_intervals
        if not any(
            _overlaps(item.top_depth, item.bottom_depth, top, bottom)
            for top, bottom in candidate_ranges
        )
    ]
    primary_mnemonic = _first_primary_name(report.primary_mnemonic)
    for manual_index, item in enumerate(manual_only, start=1):
        statistics = build_interval_statistics(
            dataset,
            item.top_depth,
            item.bottom_depth,
            primary_mnemonic=primary_mnemonic,
        )
        rows.append(_manual_row(manual_index, report, item, statistics, language))

    if not rows:
        rows.append(
            (
                1,
                None,
                None,
                None,
                report.depth_unit,
                labels.no_intervals,
                labels.check_threshold,
                None,
                *(None for _ in range(len(labels.headers) - 8)),
            )
        )

    for data_row in rows:
        sheet.append(protect_spreadsheet_row(data_row))
    last_row = 9 + len(rows)

    table = Table(displayName="HydrocarbonIntervals", ref=f"A9:W{last_row}")
    table.tableStyleInfo = TableStyleInfo(
        name="TableStyleMedium2",
        showFirstColumn=False,
        showLastColumn=False,
        showRowStripes=True,
        showColumnStripes=False,
    )
    sheet.add_table(table)
    sheet.freeze_panes = "I10"
    sheet.auto_filter.ref = f"A9:W{last_row}"

    thin = Side(style="thin", color="B7C9D6")
    for row in sheet.iter_rows(min_row=10, max_row=last_row, min_col=1, max_col=23):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = Border(bottom=thin)
    for row_index in range(10, last_row + 1):
        components = str(sheet.cell(row_index, 18).value or "")
        sheet.row_dimensions[row_index].height = max(72, 30 * len(components.splitlines()))
        strength = sheet.cell(row_index, 8).value
        if strength == labels.strength_high:
            sheet.cell(row_index, 8).fill = PatternFill("solid", fgColor="F4CCCC")
        elif strength == labels.strength_medium:
            sheet.cell(row_index, 8).fill = PatternFill("solid", fgColor="FCE5CD")
        elif strength == labels.strength_low:
            sheet.cell(row_index, 8).fill = PatternFill("solid", fgColor="FFF2CC")
        if sheet.cell(row_index, 6).value == labels.status_confirmed:
            sheet.cell(row_index, 6).fill = PatternFill("solid", fgColor="D9EAD3")

    for column in (2, 3, 4, 10, 11, 12, 14, 15, 16, 17):
        for row_index in range(10, last_row + 1):
            sheet.cell(row_index, column).number_format = "0.######"

    widths = (
        6, 12, 12, 11, 8, 24, 38, 15,
        24, 15, 17, 15,
        26, 16, 18, 16,
        14, 60, 38, 30, 42, 42, 58,
    )
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.print_title_rows = "1:9"
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True


def _candidate_row(
    index: int,
    report: HydrocarbonInterpretationReport,
    candidate: HydrocarbonCandidateInterval,
    statistics: CandidateIntervalGasStatistics,
    manual_intervals: tuple[ManualInterpretationInterval, ...],
    language: AppLanguage,
) -> tuple[object, ...]:
    labels = hydrocarbon_report_labels(language)
    raw = statistics.raw_total
    normalized = statistics.primary
    status = labels.status_prospective
    geologist = labels.requires_geologist
    if manual_intervals:
        status = labels.status_confirmed
        geologist = " | ".join(
            f"{item.interpretation_name}: {item.label or item.interval_type}; {item.comment}".strip("; ")
            for item in manual_intervals
        )
    readable_basis = enhanced_fluid_hypothesis_basis(
        fluid_hypothesis_basis(candidate, language),
        candidate,
        statistics,
        language, include_statistics=False,
    )
    return (
        index,
        candidate.top_depth,
        candidate.bottom_depth,
        candidate.bottom_depth - candidate.top_depth,
        report.depth_unit,
        status,
        fluid_hypothesis_label(candidate, language),
        {
            "low": labels.strength_low,
            "medium": labels.strength_medium,
            "high": labels.strength_high,
        }.get(candidate.anomaly_strength, candidate.anomaly_strength),
        _curve_identity(raw, language),
        _stat(raw, "minimum"),
        _stat(raw, "mean"),
        _stat(raw, "maximum"),
        _curve_identity(normalized, language),
        _stat(normalized, "minimum"),
        _stat(normalized, "mean"),
        _stat(normalized, "maximum"),
        candidate.max_robust_z,
        "\n".join(absolute_gas_components_summary((c,), language) for c in statistics.components) or labels.no_data,
        _haworth_pixler_text(candidate, language),
        _dexp_text(statistics.dexp, language),
        _lba_text(candidate, language),
        geologist,
        readable_basis or candidate_evidence_summary(candidate, language),
    )


def _manual_row(
    index: int,
    report: HydrocarbonInterpretationReport,
    item: ManualInterpretationInterval,
    statistics: CandidateIntervalGasStatistics,
    language: AppLanguage,
) -> tuple[object, ...]:
    labels = hydrocarbon_report_labels(language)
    raw = statistics.raw_total
    normalized = statistics.primary
    return (
        f"{labels.manual_interval_prefix}-{index}",
        item.top_depth,
        item.bottom_depth,
        item.bottom_depth - item.top_depth,
        report.depth_unit,
        labels.status_confirmed,
        item.interpretation_name,
        None,
        _curve_identity(raw, language),
        _stat(raw, "minimum"),
        _stat(raw, "mean"),
        _stat(raw, "maximum"),
        _curve_identity(normalized, language),
        _stat(normalized, "minimum"),
        _stat(normalized, "mean"),
        _stat(normalized, "maximum"),
        None,
        "\n".join(absolute_gas_components_summary((c,), language) for c in statistics.components) or labels.no_data,
        None,
        _dexp_text(statistics.dexp, language),
        None,
        f"{item.label or item.interval_type}; {item.comment}".strip("; "),
        labels.manual_interval_basis,
    )


def _write_methods_sheet(
    workbook: Workbook,
    report: HydrocarbonInterpretationReport,
    language: AppLanguage = AppLanguage.RU,
) -> None:
    labels = hydrocarbon_report_labels(language)
    sheet = workbook.create_sheet(labels.sheet_methods)
    sheet.sheet_view.showGridLines = False
    sheet.append(
        protect_spreadsheet_row(
            (
                labels.method,
                labels.status,
                labels.used_data,
                labels.calculation_rule,
                labels.source_evidence,
            )
        )
    )
    for method in report.methods:
        sheet.append(
            protect_spreadsheet_row(
                (
                    localize_method_name(method.method, language),
                    labels.available if method.available else labels.no_data,
                    ", ".join(
                        localized_curve_reference(name, language=language)
                        for name in method.available_mnemonics
                    ) or labels.no_data,
                    localize_method_calculation(method.calculation, language) or "—",
                    method.source,
                )
            )
        )
    _format_auxiliary_sheet(sheet, widths=(42, 16, 48, 90, 90))


def _write_opus_gasomer_sheet(
    workbook: Workbook,
    report: HydrocarbonInterpretationReport,
    language: AppLanguage = AppLanguage.RU,
) -> None:
    labels = hydrocarbon_report_labels(language)
    section = report.opus_gasomer
    if section is None:
        return
    sheet = workbook.create_sheet(labels.sheet_opus)
    sheet.sheet_view.showGridLines = False
    sheet.append(protect_spreadsheet_row((labels.opus_heading,)))
    sheet.append(
        protect_spreadsheet_row(
            (
                labels.profile,
                f"{section.profile_id} v{section.profile_version}",
                labels.status,
                section.profile_status,
            )
        )
    )
    sheet.append(
        protect_spreadsheet_row(
            (
                labels.mode,
                section.calculation_mode,
                labels.interval_source,
                section.interval_source,
            )
        )
    )
    sheet.append(
        protect_spreadsheet_row(
            (
                labels.working_unit,
                section.working_unit,
                labels.total_gas_lod,
                section.total_gas_lod,
            )
        )
    )
    sheet.append(
        protect_spreadsheet_row(
            (labels.workbook_sha, section.source_workbook_sha256)
        )
    )
    sheet.append(())
    sheet.append(
        protect_spreadsheet_row(
            (labels.input_label, labels.curve, labels.source_unit)
        )
    )
    curve_names = dict(section.input_curves)
    curve_units = dict(section.input_units)
    for name in ("TOTAL_GAS", "C1", "C2", "C3", "C4", "C5"):
        sheet.append(
            protect_spreadsheet_row(
                (
                    localized_curve_reference(name, language=language),
                    localized_curve_reference(
                        curve_names.get(name, "—"),
                        language=language,
                    ),
                    curve_units.get(name, "—") or "—",
                )
            )
        )
    sheet.append(())
    sheet.append(
        protect_spreadsheet_row((labels.indicator, labels.exact_formula))
    )
    for name, formula in section.formulas:
        sheet.append(
            protect_spreadsheet_row(
                (localized_curve_reference(name, language=language), formula)
            )
        )
    sheet.append(())
    sheet.append(
        protect_spreadsheet_row(
            (
                labels.interval,
                labels.class_label,
                labels.interpretation,
                labels.class_support,
                labels.valid_rows,
                labels.local_background,
                labels.peak_total_gas,
                labels.delta_tg,
                labels.max_robust_z,
                labels.max_contrast,
            )
        )
    )
    for interval in section.intervals:
        sheet.append(
            protect_spreadsheet_row(
                (
                    f"{interval.top_depth:.2f}–{interval.bottom_depth:.2f} {report.depth_unit}",
                    interval.class_code,
                    opus_report_label(f"class_{interval.class_code}", language),
                    interval.support_fraction * 100.0,
                    f"{interval.valid_rows}/{interval.total_rows}",
                    interval.background_median,
                    interval.peak_total_gas,
                    interval.delta_peak,
                    interval.max_robust_z,
                    interval.max_contrast,
                )
            )
        )
        sheet.append(
            protect_spreadsheet_row(
                (
                    labels.indicator,
                    labels.median,
                    labels.vote,
                    labels.vote_interpretation,
                    labels.vote_support,
                    labels.available_rows,
                    labels.votes_qc,
                    "QC",
                )
            )
        )
        for item in interval.indicators:
            sheet.append(
                protect_spreadsheet_row(
                    (
                        localized_curve_reference(item.mnemonic, language=language),
                        item.median_value,
                        item.class_code,
                        opus_report_label(f"class_{item.class_code}", language),
                        item.vote_support * 100.0,
                        f"{item.available_rows}/{item.total_rows}",
                        ", ".join(f"{code}:{count}" for code, count in item.vote_counts),
                        ", ".join(
                            f"{opus_report_label(name, language)}:{count}"
                            for name, count in item.state_counts
                        ),
                    )
                )
            )
    sheet.append(())
    sheet.append(protect_spreadsheet_row((labels.formula_provenance,)))
    for provenance_item in section.provenance:
        sheet.append(protect_spreadsheet_row((provenance_item,)))
    _format_auxiliary_sheet(
        sheet,
        widths=(34, 22, 34, 34, 24, 24, 52, 68, 20, 20),
    )


def _write_whole_well_sheet(
    workbook: Workbook,
    report: HydrocarbonInterpretationReport,
    dataset: Dataset,
    *,
    language: AppLanguage,
    progress: Callable[[str, int, int], None] | None = None,
) -> None:
    labels = hydrocarbon_report_labels(language)
    sheet = workbook.create_sheet(labels.sheet_depth)
    curves = _report_source_curves(report, dataset)
    index_header = (
        f"{dataset.active_index.mnemonic} [{dataset.active_index.unit}]"
        if dataset.active_index.unit
        else dataset.active_index.mnemonic
    )
    curve_headers = tuple(
        f"{curve.metadata.original_mnemonic} [{curve.metadata.unit}]"
        if curve.metadata.unit
        else curve.metadata.original_mnemonic
        for curve in curves
    )
    sheet.append(protect_spreadsheet_row((index_header, *curve_headers)))
    index_values = np.asarray(dataset.active_index.values)
    row_count = int(index_values.size)
    progress_step = max(1, row_count // 100)
    for row_index in range(row_count):
        row: list[object] = [_excel_value(index_values[row_index])]
        row.extend(_excel_value(curve.values[row_index]) for curve in curves)
        sheet.append(protect_spreadsheet_row(row))
        if row_index % progress_step == 0 or row_index + 1 == row_count:
            completed = 20 + int(70 * (row_index + 1) / max(1, row_count))
            _notify(
                progress,
                labels.progress_depth.format(
                    current=row_index + 1,
                    total=row_count,
                ),
                completed,
                100,
            )
    _format_hidden_source_sheet(
        sheet,
        widths=(18, *(14 for _curve in curves)),
    )
    sheet.sheet_state = "hidden"


def _report_source_curves(
    report: HydrocarbonInterpretationReport,
    dataset: Dataset,
) -> tuple[CurveData, ...]:
    """Return only curves that can contribute to this interpretation report.

    Exporting every LAS channel to the hidden audit sheet scales as rows × all
    imported channels and can make openpyxl appear hung on field datasets. The
    audit sheet only needs source/derived channels that the report actually uses.
    """

    requested: set[str] = set()
    if report.primary_mnemonic:
        requested.update(
            part.strip().removeprefix("server:").removeprefix("local-calculation:").strip().upper()
            for part in report.primary_mnemonic.split("|")
            if part.strip()
        )
    for method in report.methods:
        requested.update(
            str(name).strip().removeprefix("server:").removeprefix("local-calculation:").strip().upper()
            for name in method.available_mnemonics
            if str(name).strip()
        )
    requested.update(
        {
            "C1", "C2", "C3", "IC4", "NC4", "C4", "IC5", "NC5", "C5",
            "TOTAL_GAS", "TG", "TG_CALC", "OPUS_TG_PCT",
            "WH", "BH", "CH", "WETNESS", "BALANCE", "CHARACTER",
            "C1_C2", "C1_C3", "C1_C4", "C1_C5",
            "DEXP", "DEXPC",
            "OPUS3", "OPUS4", "OPUS_K1_3", "OPUS_1_5",
        }
    )
    selected = tuple(
        curve
        for curve in dataset.curves.values()
        if curve.metadata.original_mnemonic.strip().upper() in requested
        or (curve.metadata.canonical_mnemonic or "").strip().upper() in requested
    )
    return selected or tuple(dataset.curves.values())


def _format_hidden_source_sheet(sheet, *, widths: tuple[int, ...]) -> None:
    """Format only the header of the hidden audit sheet.

    Per-cell alignment across the whole well is intentionally avoided: it adds
    no value to a hidden machine-audit sheet and was a major O(rows × curves)
    export cost.
    """

    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="315A7D")
        cell.alignment = Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=True,
        )
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width


def _format_auxiliary_sheet(sheet, *, widths: tuple[int, ...], wrap_header: bool = False) -> None:
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="315A7D")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=wrap_header)
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    for row in sheet.iter_rows():
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)


def _matching_manual_intervals(
    report: HydrocarbonInterpretationReport,
    top: float,
    bottom: float,
) -> tuple[ManualInterpretationInterval, ...]:
    return tuple(
        item
        for item in report.manual_intervals
        if _overlaps(top, bottom, item.top_depth, item.bottom_depth)
    )


def _overlaps(left_top: float, left_bottom: float, right_top: float, right_bottom: float) -> bool:
    return max(left_top, right_top) < min(left_bottom, right_bottom)


def _curve_identity(
    item: IntervalCurveStatistics | None,
    language: AppLanguage,
) -> str | None:
    if item is None:
        return None
    name = localized_curve_name(item.mnemonic, language=language)
    return f"{name} [{item.unit}]" if item.unit else name


def _stat(item: IntervalCurveStatistics | None, field: str) -> float | None:
    if item is None or not item.has_values:
        return None
    value = getattr(item, field)
    return float(value) if value is not None else None


def _haworth_pixler_text(
    candidate: HydrocarbonCandidateInterval,
    language: AppLanguage,
) -> str:
    labels = hydrocarbon_report_labels(language)
    parts = [
        f"Wh={_optional(candidate.interval_wetness, language)}",
        f"Bh={_optional(candidate.interval_balance, language)}",
        f"Ch={_optional(candidate.interval_character, language)}",
    ]
    if candidate.pixler_assessment is not None:
        pixler = candidate.pixler_assessment
        phase, shape = pixler_assessment_labels(pixler, language)
        parts.append(
            f"Pixler={phase}; C1/C2={pixler.c1_c2:.6g}; "
            f"{labels.profile_word}={shape}"
        )
    return "; ".join(parts)


def _dexp_text(
    item: IntervalCurveStatistics | None,
    language: AppLanguage,
) -> str | None:
    if item is None or not item.has_values:
        return None
    labels = hydrocarbon_report_labels(language)
    return (
        f"{localized_curve_name(item.mnemonic, language=language)}: "
        f"{labels.min_word} {_optional(item.minimum, language)}; "
        f"{labels.mean_word} {_optional(item.mean, language)}; "
        f"{labels.max_word} {_optional(item.maximum, language)}"
    )


def _lba_text(
    candidate: HydrocarbonCandidateInterval,
    language: AppLanguage,
) -> str:
    labels = hydrocarbon_report_labels(language)
    descriptions = [
        describe_lba_assessment(item, language)
        for item in candidate.lba_assessments
    ]
    correlation_labels = {
        AppLanguage.RU: {
            "gas_only": "только газовые данные",
            "concordant": "признаки согласуются",
            "partial": "частичное согласие",
            "divergent": "признаки расходятся",
            "mixed": "смешанное сопоставление",
            "indeterminate": "недостаточно данных",
        },
        AppLanguage.KK: {
            "gas_only": "тек газ деректері",
            "concordant": "белгілер сәйкес",
            "partial": "ішінара сәйкестік",
            "divergent": "белгілер қайшы",
            "mixed": "аралас сәйкестік",
            "indeterminate": "дерек жеткіліксіз",
        },
        AppLanguage.EN: {
            "gas_only": "gas data only",
            "concordant": "evidence concordant",
            "partial": "partial agreement",
            "divergent": "evidence divergent",
            "mixed": "mixed correlation",
            "indeterminate": "insufficient data",
        },
    }[language]
    correlation = correlation_labels.get(
        candidate.gas_lba_correlation,
        candidate.gas_lba_correlation,
    )
    if descriptions:
        return "; ".join(
            (*descriptions, f"{labels.correlation}: {correlation}")
        )
    return f"{labels.lba_absent}; {labels.correlation}: {correlation}"


def _optional(value: float | None, language: AppLanguage) -> str:
    if value is None or not np.isfinite(value):
        return hydrocarbon_report_labels(language).no_data
    return f"{value:.6g}"


def _first_primary_name(primary: str | None) -> str | None:
    if not primary:
        return None
    name = primary.split(" | ", 1)[0].strip()
    for prefix in ("server: ", "local-calculation: "):
        if name.startswith(prefix):
            return name[len(prefix) :].strip()
    return name


def _notify(
    progress: Callable[[str, int, int], None] | None,
    stage: str,
    current: int,
    total: int,
) -> None:
    if progress is not None:
        progress(stage, current, total)


def _excel_value(value: object) -> object:
    if isinstance(value, np.datetime64):
        return str(value)
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


__all__ = ["export_readable_hydrocarbon_interpretation_xlsx"]
