from __future__ import annotations

from geoworkbench.printing.hydrocarbon_interpretation_curve_selection import chart_panel_render_options

from dataclasses import replace
from functools import partial
import os
from pathlib import Path
import tempfile
from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QMarginsF
from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter

from geoworkbench.domain.depth_interval import scope_dataset
from geoworkbench.domain.localized_content import localized_text
from geoworkbench.domain.models import Dataset
from geoworkbench.domain.report_composition import (
    DEFAULT_REPORT_CHART_PANELS,
    DEFAULT_INTERPRETATION_REPORT_COMPOSITION,
    ensure_report_composition_id,
    ReportChartPanelSettings,
    ReportLayoutProfile,
    ReportLegendMode,
    ReportGeologyLegendPages,
)
from geoworkbench.domain.report_annotations import ReportAnnotationRecord, report_annotation_scope_id
from geoworkbench.printing.hydrocarbon_interpretation_pdf_renderer import (
    append_gis_evidence_pdf_html, render_hydrocarbon_interpretation_report,
)
from geoworkbench.printing.hydrocarbon_interpretation_geology import (
    InterpretationGeologySnapshot,
)
from geoworkbench.services.geology_depth_alignment import supports_saved_md_geology
from geoworkbench.printing.hydrocarbon_interpretation_geology_settings import (
    DEFAULT_INTERPRETATION_GEOLOGY_TRACK_SETTINGS,
    InterpretationGeologyTrackSettings,
)
from geoworkbench.printing.hydrocarbon_interpretation_report_identity import (
    InterpretationReportIdentity,
    default_interpretation_report_identity,
)
from geoworkbench.printing.hydrocarbon_interpretation_report_range import (
    ReportDepthRangeError,
    resolve_report_depth_range,
    scope_report_to_depth_range,
)
from geoworkbench.printing.hydrocarbon_report_print_i18n import hydrocarbon_report_print_labels
from geoworkbench.printing.report_visual_system import REPORT_BRAND_WORDMARK
from geoworkbench.printing.unicode_support import preflight_texts
from geoworkbench.services.hydrocarbon_interpretation import (
    HydrocarbonInterpretationReport,
    hydrocarbon_interpretation_html,
)
from geoworkbench.services.report_output_transaction import (
    ReportOverwriteConsent,
    ReportOutputTransactionResult,
    execute_report_output_transaction,
)
from geoworkbench.services.report_passport import (
    ReportKind,
    ReportPassportBuilder,
    ReportPassportRequest,
    ReportRenderSettings,
)
from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.interpretation_method_comparison import MethodComparisonInterval
from geoworkbench.services.interpretation_gis_evidence_handoff import (
    ConfirmedGisGeologySelection, verified_gis_geology_handoff,
)
from geoworkbench.services.interpretation_gis_interval_evidence import GasGeologyGisIntervalEvidence
from geoworkbench.services.interpretation_geology_interval_evidence import (
    EvidenceKind,
    GasGeologyIntervalEvidence,
)
from geoworkbench.services.interpretation_geology_evidence_export import (
    verified_report_geology_evidence,
    verified_session_geology_evidence,
)
from geoworkbench.services.interpretation_geology_field_handoff import (
    ConfirmedGeologyFieldSelection,
    verified_geology_field_html_handoff,
)
from geoworkbench.services.interpretation_geology_interval_evidence_html import (
    geology_interval_evidence_table,
)
from geoworkbench.printing.report_preview_overlays import write_annotated_preview_pdf
from geoworkbench.services.report_preview_marks import (
    PreviewMark,
    PreviewOverlay,
    preview_marks_to_list,
)

if TYPE_CHECKING:
    from geoworkbench.project.session import ProjectSession


class HydrocarbonInterpretationPdfError(RuntimeError):
    pass


def export_hydrocarbon_interpretation_pdf_with_passport(
    session: "ProjectSession",
    report: HydrocarbonInterpretationReport,
    target: str | Path,
    *,
    language: AppLanguage = AppLanguage.RU,
    include_chart: bool = False,
    orientation: QPageLayout.Orientation = QPageLayout.Orientation.Landscape,
    identity: InterpretationReportIdentity | None = None,
    geology: InterpretationGeologySnapshot | None = None,
    geology_track_settings: InterpretationGeologyTrackSettings = (
        DEFAULT_INTERPRETATION_GEOLOGY_TRACK_SETTINGS
    ),
    legend_mode: ReportLegendMode = ReportLegendMode.FULL,
    geology_legend_pages: ReportGeologyLegendPages = ReportGeologyLegendPages.FIRST_CHART_PAGE,
    layout_profile: ReportLayoutProfile = ReportLayoutProfile.MODERN_OILFIELD,
    annotations: tuple[ReportAnnotationRecord, ...] = (),
    chart_panels: ReportChartPanelSettings = DEFAULT_REPORT_CHART_PANELS,
    target_depth_per_page: float = 100.0,
    include_preview_marks: bool = False,
    method_comparisons: tuple[MethodComparisonInterval, ...] = (),
    geology_evidence: tuple[GasGeologyIntervalEvidence, ...] = (),
    geology_field_selection: ConfirmedGeologyFieldSelection | None = None,
    geology_source_key: tuple[object, ...] | None = None,
    gis_selection: ConfirmedGisGeologySelection | None = None,
    gis_source_key: tuple[object, ...] | None = None,
    current_gis_report: Callable[[], HydrocarbonInterpretationReport] | None = None,
    overwrite: bool = False,
    consent: ReportOverwriteConsent | None = None,
) -> ReportOutputTransactionResult:
    labels = hydrocarbon_report_print_labels(language)
    dataset = session.current_dataset
    if dataset is None:
        raise HydrocarbonInterpretationPdfError(labels.pdf_passport_dataset_required)
    # Signed field-specific output requires an explicit, source-bound operator
    # confirmation. Plain geology evidence retains its existing separate path.
    selected_fields: tuple[tuple[EvidenceKind, str], ...] = ()
    if geology_field_selection is not None:
        try:
            if geology_source_key is None:
                raise ValueError("Selected PDF fields require a confirmed report source key")
            confirmed_evidence, selected_fields = verified_geology_field_html_handoff(
                session, report, geology_field_selection,
                source_key=geology_source_key,
            )
            if geology_evidence and geology_evidence != confirmed_evidence:
                raise ValueError("PDF measured fields and evidence belong to different selections")
            geology_evidence = confirmed_evidence
        except ValueError as exc:
            raise HydrocarbonInterpretationPdfError(str(exc)) from exc
    elif geology_source_key is not None:
        raise HydrocarbonInterpretationPdfError(
            "PDF field source key requires operator-confirmed measured fields"
        )
    def verify_combined() -> GasGeologyGisIntervalEvidence | None:
        if gis_selection is None:
            if gis_source_key is not None or current_gis_report is not None:
                raise HydrocarbonInterpretationPdfError("PDF GIS source requires explicit approval")
            return None
        if gis_source_key is None or current_gis_report is None:
            raise HydrocarbonInterpretationPdfError("PDF GIS approval requires its live report source")
        try:
            return verified_gis_geology_handoff(
                session, report, current_gis_report(), gis_selection,
                source_key=gis_source_key, target="pdf",
            )
        except (ValueError, RuntimeError, TypeError, OverflowError) as exc:
            raise HydrocarbonInterpretationPdfError(str(exc)) from exc

    if gis_selection is not None and (geology_evidence or geology_field_selection is not None):
        raise HydrocarbonInterpretationPdfError(
            "Combined PDF GIS and separate geology approvals must not be mixed"
        )
    combined = verify_combined()
    if combined is not None:
        geology_evidence = (combined.geology,)
    try:
        verified_session_geology_evidence(session, report, geology_evidence)
    except ValueError as exc:
        raise HydrocarbonInterpretationPdfError(str(exc)) from exc
    if not isinstance(include_preview_marks, bool):
        raise HydrocarbonInterpretationPdfError("Invalid report preview export selection")
    # Only the normal report exporter opts in. Full preview overlays the marks
    # independently and must not stamp its source PDF twice.
    preview_marks: tuple[PreviewMark, ...] = ()
    if include_preview_marks:
        if report.dataset_id != dataset.dataset_id:
            raise HydrocarbonInterpretationPdfError(
                "Report preview marks cannot be exported for a different dataset"
            )
        current_composition = session.report_compositions.get(
            dataset.dataset_id, DEFAULT_INTERPRETATION_REPORT_COMPOSITION,
        )
        preview_marks = current_composition.preview_marks
        try:
            preview_marks_to_list(preview_marks)
        except ValueError as exc:
            raise HydrocarbonInterpretationPdfError("Invalid stored report preview marks") from exc
    # A caller can supply an annotation snapshot independently from the
    # selected dataset. Never sign or paint notes from another well, dataset,
    # or report composition in the production passport export boundary.
    if annotations:
        well = session.current_well
        if well is None:
            raise HydrocarbonInterpretationPdfError(
                "Невозможно проверить принадлежность аннотаций без выбранной скважины"
            )
        composition = ensure_report_composition_id(
            session.report_compositions.get(
                dataset.dataset_id, DEFAULT_INTERPRETATION_REPORT_COMPOSITION,
            ),
            dataset.dataset_id,
        )
        expected_scope = report_annotation_scope_id(
            well.well_id, dataset.dataset_id, composition.composition_id,
        )
        if any(item.scope_id != expected_scope for item in annotations):
            raise HydrocarbonInterpretationPdfError(
                "Аннотация отчёта принадлежит другой скважине, набору данных или композиции"
            )
    destination = Path(target)
    if destination.suffix.casefold() != ".pdf":
        destination = destination.with_suffix(".pdf")
    details = (
        identity
        or default_interpretation_report_identity(report, language)
    ).cleaned()
    if report.analysis_depth_interval is not None:
        details = replace(details, interval=report.analysis_depth_interval.formatted(report.depth_unit))
    try:
        depth_range = report.analysis_depth_interval or resolve_report_depth_range(details.interval, dataset, language=language)
    except ReportDepthRangeError as exc:
        raise HydrocarbonInterpretationPdfError(
            f"{labels.pdf_invalid_interval}: {exc}"
        ) from exc

    if combined is not None and (
        combined.geology.gas_top < depth_range.top_depth
        or combined.geology.gas_bottom > depth_range.bottom_depth
    ):
        raise HydrocarbonInterpretationPdfError("PDF interval excludes confirmed GIS evidence")

    render_options: tuple[tuple[str, str], ...] = (
        ("geology_cuttings", geology_track_settings.cuttings.value),
        ("geology_lba", geology_track_settings.lba.value),
        ("legend_mode", legend_mode.value),
        ("geology_legend_pages", geology_legend_pages.value),
        ("layout_profile", layout_profile.value),
    )
    render_options = (*render_options, ("target_depth_per_page", str(target_depth_per_page)))
    if method_comparisons:
        render_options = (*render_options, ("method_comparison_intervals", str(len(method_comparisons))))
    if geology_evidence:
        render_options = (*render_options, ("measured_geology_intervals", str(len(geology_evidence))))
    if combined is not None:
        render_options = (*render_options, ("confirmed_gis_curves", str(len(combined.gis))))
    if selected_fields:
        render_options = (*render_options, (
            "measured_geology_fields",
            ",".join(f"{kind}:{attribute}" for kind, attribute in selected_fields),
        ))
    if annotations:
        render_options = (*render_options, ("report_annotations", str(len(annotations))))
    if preview_marks:
        render_options = (*render_options, ("report_preview_marks", str(len(preview_marks))))
    if chart_panels != DEFAULT_REPORT_CHART_PANELS:
        render_options = (
            *render_options,
            ("chart_panel_order", ",".join(panel.value for panel in chart_panels.order)),
            ("ratio_scale", chart_panels.ratio_scale),
            ("hidden_chart_panels", ",".join(panel.value for panel in chart_panels.hidden)),
        )

    passport = ReportPassportBuilder().build(
        session,
        ReportPassportRequest(
            report_kind=ReportKind.INTERPRETATION,
            report_name=details.report_title,
            language=language.value,
            render=ReportRenderSettings(
                renderer="interpretation-report:1",
                output_format="pdf",
                page_format="a4",
                orientation=orientation.name.casefold(),
                dpi=72,
                margins_mm=(14.0, 14.0, 14.0, 14.0),
                options=render_options,
            ),
            interval=(depth_range.top_depth, depth_range.bottom_depth),
            # Mnemonics may be ambiguous after GIS insertion. For a combined
            # approval fingerprint all current curves, including exact GIS IDs.
            curve_mnemonics=None if combined is not None else _interpretation_passport_curve_mnemonics(report),
        ),
    )

    def produce_staged_pdf(staged: Path) -> Path:
        if combined is not None and verify_combined() != combined:
            raise HydrocarbonInterpretationPdfError("Confirmed GIS evidence changed before PDF render")
        # Prevent stale confirmed fields from entering the signed staged output.
        if geology_field_selection is not None:
            try:
                current_evidence, current_fields = verified_geology_field_html_handoff(
                    session, report, geology_field_selection,
                    source_key=geology_source_key if geology_source_key is not None else (),
                )
                if current_evidence != geology_evidence or current_fields != selected_fields:
                    raise ValueError("Selected PDF measured geology fields changed")
            except ValueError as exc:
                raise HydrocarbonInterpretationPdfError(str(exc)) from exc
        # Compose page marks before the recoverable transaction signs and
        # fingerprints the output, including the optional passport sidecar.
        unmarked = staged.with_name(f".unmarked-{staged.name}") if preview_marks else staged
        try:
            export_pdf: Callable[..., Path]
            if method_comparisons and geology_evidence:
                export_pdf = partial(
                    export_hydrocarbon_interpretation_pdf,
                    method_comparisons=method_comparisons,
                    geology_evidence=geology_evidence,
                )
            elif method_comparisons:
                export_pdf = partial(
                    export_hydrocarbon_interpretation_pdf,
                    method_comparisons=method_comparisons,
                )
            elif geology_evidence:
                export_pdf = partial(
                    export_hydrocarbon_interpretation_pdf,
                    geology_evidence=geology_evidence,
                )
            else:
                export_pdf = export_hydrocarbon_interpretation_pdf
            if selected_fields:
                export_pdf = partial(export_pdf, geology_fields=selected_fields)
            if combined is not None:
                export_pdf = partial(export_pdf, gis_evidence=combined)
            export_pdf(
                report,
                unmarked,
                language=language,
                dataset=dataset,
                include_chart=include_chart,
                orientation=orientation,
                identity=details,
                geology=geology,
                geology_track_settings=geology_track_settings,
                legend_mode=legend_mode,
                geology_legend_pages=geology_legend_pages,
                layout_profile=layout_profile,
                annotations=annotations,
                target_depth_per_page=target_depth_per_page,
                **chart_panel_render_options(chart_panels),
                overwrite=True,
            )
            if preview_marks:
                try:
                    write_annotated_preview_pdf(
                        unmarked, staged, PreviewOverlay(preview_marks),
                    )
                except ValueError as exc:
                    raise HydrocarbonInterpretationPdfError(
                        f"Cannot place stored preview marks: {exc}"
                    ) from exc
            if combined is not None and verify_combined() != combined:
                raise HydrocarbonInterpretationPdfError("Confirmed GIS evidence changed during PDF render")
            return staged
        finally:
            if preview_marks:
                unmarked.unlink(missing_ok=True)

    # Preserve the original call signature for programmatic exports without a UI choice.
    publish = (
        partial(execute_report_output_transaction, consent=consent)
        if consent is not None else execute_report_output_transaction
    )
    return publish(
        destination,
        produce_staged_pdf,
        passport,
        overwrite=overwrite,
        single_file_only=True,
    )


def _interpretation_passport_curve_mnemonics(
    report: HydrocarbonInterpretationReport,
) -> tuple[str, ...] | None:
    values = tuple(
        dict.fromkeys(
            mnemonic
            for method in report.methods
            for mnemonic in method.available_mnemonics
            if mnemonic.strip()
        )
    )
    return values or None


def export_hydrocarbon_interpretation_pdf(
    report: HydrocarbonInterpretationReport,
    target: str | Path,
    *,
    language: AppLanguage = AppLanguage.RU,
    dataset: Dataset | None = None,
    include_chart: bool = False,
    orientation: QPageLayout.Orientation = QPageLayout.Orientation.Landscape,
    identity: InterpretationReportIdentity | None = None,
    geology: InterpretationGeologySnapshot | None = None,
    geology_track_settings: InterpretationGeologyTrackSettings = (
        DEFAULT_INTERPRETATION_GEOLOGY_TRACK_SETTINGS
    ),
    legend_mode: ReportLegendMode = ReportLegendMode.FULL,
    geology_legend_pages: ReportGeologyLegendPages = ReportGeologyLegendPages.FIRST_CHART_PAGE,
    layout_profile: ReportLayoutProfile = ReportLayoutProfile.MODERN_OILFIELD,
    annotations: tuple[ReportAnnotationRecord, ...] = (),
    chart_panels: ReportChartPanelSettings = DEFAULT_REPORT_CHART_PANELS,
    target_depth_per_page: float = 100.0,
    method_comparisons: tuple[MethodComparisonInterval, ...] = (),
    geology_evidence: tuple[GasGeologyIntervalEvidence, ...] = (),
    geology_fields: tuple[tuple[EvidenceKind, str], ...] = (),
    gis_evidence: GasGeologyGisIntervalEvidence | None = None,
    overwrite: bool = False,
) -> Path:
    labels = hydrocarbon_report_print_labels(language)
    try:
        verified_report_geology_evidence(report, geology_evidence)
        if gis_evidence is not None and (
            geology_evidence != (gis_evidence.geology,) or geology_fields or dataset is None
        ):
            raise ValueError("PDF GIS rendering requires matching measured geology and dataset")
        if geology_fields:
            if not geology_evidence:
                raise ValueError("Measured PDF fields require selected geology evidence")
            for observation in geology_evidence:
                geology_interval_evidence_table(
                    observation, AppLanguage.EN, fields=geology_fields,
                )
    except ValueError as exc:
        raise HydrocarbonInterpretationPdfError(str(exc)) from exc
    if geology_evidence and dataset is not None and (
        dataset.dataset_id != report.dataset_id
        or dataset.active_index_id != report.depth_axis_id
        or not supports_saved_md_geology(dataset)
    ):
        raise HydrocarbonInterpretationPdfError("Measured geology evidence requires a verified metre MD dataset axis")
    destination = Path(target)
    if destination.suffix.casefold() != ".pdf":
        destination = destination.with_suffix(".pdf")
    if destination.exists() and not overwrite:
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.stem}-",
        suffix=".pdf",
        dir=destination.parent,
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    details = (
        identity
        or default_interpretation_report_identity(report, language)
    ).cleaned()
    if report.analysis_depth_interval is not None:
        details = replace(details, interval=report.analysis_depth_interval.formatted(report.depth_unit))
    effective_report = report
    depth_range = None
    if dataset is not None:
        try:
            depth_range = report.analysis_depth_interval or resolve_report_depth_range(details.interval, dataset, language=language)
        except ReportDepthRangeError as exc:
            temporary.unlink(missing_ok=True)
            raise HydrocarbonInterpretationPdfError(
                f"{labels.pdf_invalid_interval}: {exc}"
            ) from exc
        effective_report = scope_report_to_depth_range(report, depth_range)
        if details.interval:
            details = replace(
                details,
                interval=depth_range.formatted(report.depth_unit),
            )
    try:
        writer = QPdfWriter(str(temporary))
        writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        writer.setPageOrientation(orientation)
        writer.setPageMargins(
            QMarginsF(14.0, 14.0, 14.0, 14.0),
            QPageLayout.Unit.Millimeter,
        )
        # The renderer works in PostScript points. At 72 DPI one logical
        # painter unit is exactly one point, so fonts and chart geometry share
        # the same physical scale without an additional DPI transform.
        writer.setResolution(72)
        writer.setTitle(details.report_title)
        writer.setCreator(REPORT_BRAND_WORDMARK)

        if geology_fields:
            html = hydrocarbon_interpretation_html(
                effective_report, language,
                method_comparisons=method_comparisons,
                geology_evidence=geology_evidence,
                geology_fields=geology_fields,
            )
        elif method_comparisons and geology_evidence:
            html = hydrocarbon_interpretation_html(
                effective_report, language,
                method_comparisons=method_comparisons, geology_evidence=geology_evidence,
            )
        elif method_comparisons:
            html = hydrocarbon_interpretation_html(
                effective_report, language, method_comparisons=method_comparisons,
            )
        elif geology_evidence:
            html = hydrocarbon_interpretation_html(
                effective_report, language, geology_evidence=geology_evidence,
            )
        else:
            html = hydrocarbon_interpretation_html(effective_report, language)
        if gis_evidence is not None:
            html = append_gis_evidence_pdf_html(html, gis_evidence, language)
        if dataset is not None:
            from geoworkbench.services.hydrocarbon_interpretation_gas_html import (
                inject_interval_gas_statistics_html,
            )

            html = inject_interval_gas_statistics_html(
                html,
                effective_report,
                scope_dataset(dataset, report.analysis_depth_interval),
                language,
            )
        identity_texts = (
            details.report_title,
            details.report_subtitle,
            details.project_name,
            details.well_name,
            details.field_name,
            details.location,
            details.operator_name,
            details.contractor_name,
            details.rig_name,
            details.dataset_name,
            details.interval,
            details.document_number,
            details.revision,
            details.document_status,
            details.report_date,
            details.prepared_by,
            details.checked_by,
            details.approved_by,
            details.confidentiality,
            details.remarks,
            details.summary,
            details.conclusion,
        )
        annotation_texts = tuple(
            localized_text(item.text_i18n, language, legacy=item.text)
            for item in annotations
            if item.visible and item.print_enabled
        )
        unicode_report = preflight_texts([html, *identity_texts, *annotation_texts])
        if not unicode_report.ok:
            raise HydrocarbonInterpretationPdfError(
                unicode_report.error_message(language=language)
            )

        pdf_renderer: Callable[..., None]
        if geology_fields:
            pdf_renderer = partial(
                render_hydrocarbon_interpretation_report,
                method_comparisons=method_comparisons,
                geology_evidence=geology_evidence,
                geology_fields=geology_fields,
            )
        elif method_comparisons and geology_evidence:
            pdf_renderer = partial(
                render_hydrocarbon_interpretation_report,
                method_comparisons=method_comparisons,
                geology_evidence=geology_evidence,
            )
        elif method_comparisons:
            pdf_renderer = partial(
                render_hydrocarbon_interpretation_report,
                method_comparisons=method_comparisons,
            )
        elif geology_evidence:
            pdf_renderer = partial(
                render_hydrocarbon_interpretation_report,
                geology_evidence=geology_evidence,
            )
        else:
            pdf_renderer = render_hydrocarbon_interpretation_report
        if gis_evidence is not None:
            pdf_renderer = partial(pdf_renderer, gis_evidence=gis_evidence)
        pdf_renderer(
            writer,
            effective_report,
            language=language,
            dataset=dataset,
            include_chart=include_chart,
            identity=details,
            depth_range=depth_range,
            geology=geology,
            geology_track_settings=geology_track_settings,
            legend_mode=legend_mode,
            geology_legend_pages=geology_legend_pages,
            layout_profile=layout_profile,
            annotations=annotations,
            target_depth_per_page=target_depth_per_page,
            **chart_panel_render_options(chart_panels),
        )
        del writer
        if temporary.stat().st_size <= 0:
            raise HydrocarbonInterpretationPdfError(labels.pdf_create_failed)
        os.replace(temporary, destination)
    except Exception as exc:
        temporary.unlink(missing_ok=True)
        if isinstance(exc, (FileExistsError, HydrocarbonInterpretationPdfError)):
            raise
        raise HydrocarbonInterpretationPdfError(
            f"{labels.pdf_export_failed}: {destination}"
        ) from exc
    return destination
