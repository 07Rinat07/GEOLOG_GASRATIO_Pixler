from __future__ import annotations

from geoworkbench.printing.hydrocarbon_interpretation_curve_selection import chart_panel_render_options

from geoworkbench.printing.gas_ratio_reference import (
    interval_ratio_dataset, has_ratio_reference_summary, paint_ratio_reference_summary,
    RATIO_REFERENCE_WIDTH, RATIO_REFERENCE_HEIGHT,
)
from geoworkbench.printing.ratio_phase_summary import ratio_phase_summary_html

from html import escape
import re
from typing import Any

from PySide6.QtCore import QRectF
from PySide6.QtGui import QPainter

from geoworkbench.domain.models import Dataset
from geoworkbench.domain.report_composition import (
    DEFAULT_REPORT_CHART_PANELS,
    ReportChartPanelSettings,
    ReportLayoutProfile,
    ReportLegendMode,
    ReportGeologyLegendPages,
)
from geoworkbench.domain.report_annotations import ReportAnnotationRecord
from geoworkbench.domain.depth_interval import scope_dataset
from geoworkbench.printing.interpretation_chart_key import interpretation_chart_key_html
from geoworkbench.printing.hydrocarbon_interpretation_pdf_canvas import PageCanvas
from geoworkbench.printing.report_document_control import report_document_control, resolved_report_identity
from geoworkbench.printing.hydrocarbon_interpretation_report_identity import report_with_presentation_identity
from geoworkbench.printing.hydrocarbon_interpretation_pdf_chart_enhanced import (
    render_chart_pages,
)
from geoworkbench.printing.hydrocarbon_interpretation_pdf_chart import _panel_curves
from geoworkbench.printing.hydrocarbon_interpretation_pdf_cover import (
    render_report_cover,
)
from geoworkbench.printing.hydrocarbon_interpretation_geology import (
    InterpretationGeologySnapshot,
)
from geoworkbench.printing.hydrocarbon_interpretation_geology_settings import (
    DEFAULT_INTERPRETATION_GEOLOGY_TRACK_SETTINGS,
    InterpretationGeologyTrackSettings,
)
from geoworkbench.printing.hydrocarbon_interpretation_pdf_layout import (
    ChartGeometry,
    DepthPage,
    chart_geometry,
    plan_depth_pages,
)
from geoworkbench.printing.hydrocarbon_interpretation_pdf_text import (
    render_report_html, measure_report_html_height,
)
from geoworkbench.printing.hydrocarbon_interpretation_report_identity import (
    InterpretationReportIdentity,
    inject_report_optional_sections_html,
)
from geoworkbench.printing.hydrocarbon_interpretation_report_range import (
    ReportDepthRange,
)
from geoworkbench.services.hydrocarbon_interpretation import (
    HydrocarbonInterpretationReport,
    hydrocarbon_interpretation_html,
)
from geoworkbench.services.hydrocarbon_interpretation_gas_html import (
    inject_interval_gas_statistics_html,
)
from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.interpretation_method_comparison import MethodComparisonInterval
from geoworkbench.services.interpretation_gis_interval_evidence import GasGeologyGisIntervalEvidence
from geoworkbench.services.interpretation_gis_interval_evidence_html import gis_interval_evidence_table
from geoworkbench.services.interpretation_geology_interval_evidence import (
    EvidenceKind,
    GasGeologyIntervalEvidence,
)


def append_gis_evidence_pdf_html(
    html: str, evidence: GasGeologyGisIntervalEvidence, language: AppLanguage,
) -> str:
    """Append printable, paginatable source rows without repeating geology."""
    projection = gis_interval_evidence_table(evidence, language)
    blocks = [f"<h2>{escape(projection.title)}</h2><p>{escape(projection.notice)}</p>"]
    for row in projection.rows:
        # Each curve gets its own field/value table. This keeps all source
        # identities and bounds readable in both A4 orientations.
        rows = "".join(
            f"<tr><td>{escape(label)}</td><td>{escape(value)}</td></tr>"
            for label, value in zip(projection.headings, row, strict=True)
        )
        blocks.append(
            f"<h3>{escape(row[0])}</h3><table><thead><tr>"
            f"<th>{escape(projection.headings[0])}</th><th>{escape(row[0])}</th>"
            f"</tr></thead><tbody>{rows}</tbody></table>"
        )
    body, closing, tail = html.rpartition("</body>")
    if not closing:
        raise ValueError("PDF report HTML has no body terminator")
    return body + "".join(blocks) + closing + tail


def _ratio_reference_chart_rect(content: QRectF, phase_key_height: float) -> QRectF:
    """Reserve measured phase-key space on portrait and landscape pages."""
    available_height = max(1.0, content.height() - phase_key_height - 44.0)
    return QRectF(content.left(), content.top(), content.width(), available_height)


_FRONT_MATTER_PATTERN = re.compile(
    r"(<body\b[^>]*>)\s*<h1\b[^>]*>.*?</h1>\s*<p\b[^>]*>.*?</p>",
    re.IGNORECASE | re.DOTALL,
)


def render_hydrocarbon_interpretation_report(
    device: Any,
    report: HydrocarbonInterpretationReport,
    *,
    language: AppLanguage = AppLanguage.RU,
    dataset: Dataset | None = None,
    include_chart: bool = False,
    identity: InterpretationReportIdentity | None = None,
    depth_range: ReportDepthRange | None = None,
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
) -> None:
    """Render one controlled multi-page report to QPdfWriter or QPrinter."""

    presentation_report = report_with_presentation_identity(report, identity)
    if geology_fields:
        # Signed exporters validate this opt-in selection before rendering.
        # Never infer missing fields from source observations.
        html = hydrocarbon_interpretation_html(
            presentation_report, language,
            method_comparisons=method_comparisons,
            geology_evidence=geology_evidence,
            geology_fields=geology_fields,
        )
    elif method_comparisons and geology_evidence:
        html = hydrocarbon_interpretation_html(
            presentation_report, language,
            method_comparisons=method_comparisons, geology_evidence=geology_evidence,
        )
    elif method_comparisons:
        html = hydrocarbon_interpretation_html(
            presentation_report, language, method_comparisons=method_comparisons,
        )
    elif geology_evidence:
        html = hydrocarbon_interpretation_html(
            presentation_report, language, geology_evidence=geology_evidence,
        )
    else:
        html = hydrocarbon_interpretation_html(presentation_report, language)
    if dataset is not None:
        html = inject_interval_gas_statistics_html(html, report, dataset, language)
    if gis_evidence is not None:
        html = append_gis_evidence_pdf_html(html, gis_evidence, language)
    html = inject_report_optional_sections_html(html, identity, language)
    body_html = _FRONT_MATTER_PATTERN.sub(r"\1", html, count=1)

    painter = QPainter(device)
    if not painter.isActive():
        raise RuntimeError("Не удалось запустить движок печати отчёта")
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    painter.scale(
        float(device.logicalDpiX()) / 72.0,
        float(device.logicalDpiY()) / 72.0,
    )
    canvas = PageCanvas(
        device,
        painter,
        language,
        layout_profile=layout_profile,
        document_control=report_document_control(resolved_report_identity(report, identity, language), language),
    )
    try:
        canvas.new_page()
        render_report_cover(canvas, report, language, identity)

        if include_chart and dataset is not None and (
            chart_panels == DEFAULT_REPORT_CHART_PANELS
            or any(curves for _name, curves in _panel_curves(report, dataset, chart_panels))
        ):
            scoped = scope_dataset(dataset, report.analysis_depth_interval)
            key_html = interpretation_chart_key_html(
                report, scoped, language,
                **chart_panel_render_options(chart_panels),
            )
            # Interpretation reports start with the method/formula explanation.
            # A separate geology-catalog page before it is not useful and wastes
            # printable space. FULL therefore means a compact decoded legend on
            # chart sheets; HIDE still suppresses geology legend rendering.
            chart_legend_mode = (
                ReportLegendMode.COMPACT
                if legend_mode is ReportLegendMode.FULL
                else legend_mode
            )
            legend_reference_pages_emitted = True
            if key_html:
                canvas.new_page()
                render_report_html(
                    canvas,
                    key_html,
                    leading_block_count=0,
                    start_body_on_new_page=False,
                )
            render_chart_pages(
                canvas,
                report,
                dataset,
                language,
                depth_range=depth_range,
                geology=geology,
                geology_track_settings=geology_track_settings,
                legend_mode=chart_legend_mode,
                geology_legend_pages=geology_legend_pages,
                legend_reference_pages_emitted=legend_reference_pages_emitted,
                annotations=annotations,
                target_depth_per_page=target_depth_per_page,
                **chart_panel_render_options(chart_panels),
            )

            reference_dataset = scope_dataset(dataset, report.analysis_depth_interval or depth_range)
            reference_dataset = interval_ratio_dataset(reference_dataset, report.candidates)
            if has_ratio_reference_summary(reference_dataset):
                canvas.new_page()
                phase_html = ratio_phase_summary_html(report, language, include_rows=False)
                phase_height = measure_report_html_height(
                    phase_html, canvas.content_rect.width(), visual=canvas.visual,
                )
                chart_rect = _ratio_reference_chart_rect(canvas.content_rect, phase_height)
                paint_ratio_reference_summary(
                    painter, chart_rect, reference_dataset, language, candidates=report.candidates,
                )
                scale = min(chart_rect.width() / RATIO_REFERENCE_WIDTH, chart_rect.height() / RATIO_REFERENCE_HEIGHT)
                canvas.y = chart_rect.top() + RATIO_REFERENCE_HEIGHT * scale + 10.0
                render_report_html(
                    canvas,
                    phase_html,
                    leading_block_count=0,
                    start_body_on_new_page=False,
                )

        render_report_html(
            canvas,
            body_html,
            leading_block_count=0,
        )
    finally:
        painter.end()


__all__ = [
    "ChartGeometry",
    "DepthPage",
    "chart_geometry",
    "plan_depth_pages",
    "render_hydrocarbon_interpretation_report",
]
