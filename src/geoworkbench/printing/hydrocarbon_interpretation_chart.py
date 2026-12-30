from __future__ import annotations

from geoworkbench.printing.interpretation_curve_strokes import curve_line_pen_style, relative_plot_rect
from geoworkbench.printing.hydrocarbon_interpretation_curve_selection import chart_panel_render_options

from geoworkbench.printing.gas_ratio_reference import (
    ratio_columns, paint_ratio_column_header,
    ratio_minor_ticks, ratio_lane_label, ratio_plot_tracks, ratio_reference_tracks as ratio_reference_tracks, ratio_reference_color,
)

from geoworkbench.printing.gas_context_track import (
    context_segments, context_track_heading_height, context_legend_rows, context_legend_height, paint_context_track, paint_context_legend,
)

from dataclasses import dataclass
from html import escape
from math import isfinite
from typing import TypedDict

import numpy as np
from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QPolygonF, QColor, QFontMetricsF, QImage, QPainter, QPainterPath, QPen

from geoworkbench.domain.depth_interval import scope_dataset
from geoworkbench.domain.models import CurveData, Dataset
from geoworkbench.domain.report_composition import (
    DEFAULT_REPORT_CHART_PANELS,
    ReportChartPanelSettings,
    ReportLegendMode,
)
from geoworkbench.domain.report_annotations import ReportAnnotationRecord
from geoworkbench.printing.geology_track_rendering import (
    paint_cuttings_track,
    paint_lba_track,
)
from geoworkbench.printing.hydrocarbon_interpretation_curve_labels import (
    curve_legend_text,
    column_label,
    report_curve_label_hints,
)
from geoworkbench.printing.hydrocarbon_interpretation_geology import (
    InterpretationGeologySnapshot,
    geology_for_dataset,
)
from geoworkbench.printing.hydrocarbon_interpretation_geology_legend import (
    build_interpretation_geology_legend,
    geology_legend_height,
    paint_geology_legend,
)
from geoworkbench.printing.hydrocarbon_interpretation_geology_settings import (
    DEFAULT_INTERPRETATION_GEOLOGY_TRACK_SETTINGS,
    InterpretationGeologyTrackSettings,
    forced_empty_geology_tracks,
    resolve_geology_track_kinds,
)
from geoworkbench.printing.hydrocarbon_interpretation_report_range import (
    ReportDepthRange,
)
from geoworkbench.printing.report_annotation_rendering import (
    build_report_annotation_track_map,
    paint_report_annotations,
)
from geoworkbench.printing.hydrocarbon_interpretation_curve_selection import report_curve_panels
from geoworkbench.printing.hydrocarbon_fluid_markers import (
    draw_fluid_marker,
    fluid_marker_legend_specs,
    fluid_marker_spec,
    marker_lane_offsets,
    marker_lanes,
)
from geoworkbench.printing.depth_curve_segments import continuous_depth_segments
from geoworkbench.printing.unicode_support import print_font
from geoworkbench.printing.report_visual_system import modern_oilfield_report_profile
from geoworkbench.printing.interpretation_track_headings import (
    track_heading_height,
)
from geoworkbench.services.hydrocarbon_interpretation import (
    HydrocarbonCandidateInterval,
    HydrocarbonInterpretationReport,
    hydrocarbon_interpretation_html,
)
from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.interpretation_method_comparison import MethodComparisonInterval
from geoworkbench.services.gas_curve_presentation import (
    GAS_PREVIEW_POINT_RADIUS_PX,
    gas_ratio_position,
    gas_ratio_scale_ticks,
    gas_scatter_point_budget,
    select_gas_scatter_samples,
)


_PANEL_METHOD_MARKERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "total",
        (
            "TG_NORM_CALC",
            "TG_NORM",
            "NORMALIZED_TOTAL_GAS",
            "TOTAL_GAS_NORM",
            "NORM_TG",
            "TGNORM",
            "TG_CALC",
            "TG",
            "TGAS",
            "TOTALGAS",
            "TOTAL_GAS",
        ),
    ),
    (
        "ratios",
        (
            "WH",
            "BH",
            "CH",
            "C1_C2",
            "C1_C3",
            "C1_C4",
            "C1_C5",
        ),
    ),
    (
        "drilling",
        (
            "DEXP",
            "DEXPC",
            "NCT",
            "DEXPC_NCT",
            "ROP",
            "BIT",
            "BS",
        ),
    ),
)

_OPUS_PANEL_METHOD_MARKERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "total",
        (
            "OPUS_TG_PCT",
            "TG_CALC",
            "TG",
            "TGAS",
            "TOTALGAS",
            "TOTAL_GAS",
        ),
    ),
    (
        "opus",
        ("OPUS3", "OPUS4", "OPUS_K1_3", "OPUS_1_5"),
    ),
    (
        "ratios",
        ("WH", "BH", "CH", "C1_C2", "C1_C3", "C1_C4", "C1_C5"),
    ),
)

_COLORS = (
    "#1d4ed8",
    "#dc2626",
    "#16a34a",
    "#9333ea",
    "#ea580c",
    "#0891b2",
    "#64748b",
)


def hydrocarbon_interpretation_html_with_chart(
    report: HydrocarbonInterpretationReport,
    dataset: Dataset,
    language: AppLanguage = AppLanguage.RU,
    *,
    annotations: tuple[ReportAnnotationRecord, ...] = (),
    chart_panels: ReportChartPanelSettings = DEFAULT_REPORT_CHART_PANELS,
    method_comparisons: tuple[MethodComparisonInterval, ...] = (),
) -> str:
    """Return the standard report HTML with a whole-well curve chart appended."""

    if method_comparisons:
        base = hydrocarbon_interpretation_html(
            report, language, method_comparisons=method_comparisons,
        )
    else:
        base = hydrocarbon_interpretation_html(report, language)
    from geoworkbench.services.hydrocarbon_interpretation_gas_html import (
        inject_interval_gas_statistics_html,
    )

    base = inject_interval_gas_statistics_html(
        base, report, scope_dataset(dataset, report.analysis_depth_interval), language,
    )
    uri = hydrocarbon_interpretation_chart_data_uri(
        report,
        dataset,
        language,
        annotations=annotations,
        **chart_panel_render_options(chart_panels),
    )
    if not uri:
        return base
    labels = _labels(language)
    block = (
        "<section class='interpretation-curves'>"
        f"<h2>{escape(labels['title'])}</h2>"
        "<div style='width:100%; text-align:center;'>"
        f'<img alt="{escape(labels["title"])}" '
        "style='display:block; width:100%; max-width:1050px; height:auto; "
        "margin:0 auto;' "
        f'src="{uri}" />'
        "</div></section>"
    )
    return base.replace("</body>", block + "</body>")


def hydrocarbon_interpretation_chart_data_uri(
    report: HydrocarbonInterpretationReport,
    dataset: Dataset,
    language: AppLanguage = AppLanguage.RU,
    *,
    geology: InterpretationGeologySnapshot | None = None,
    geology_track_settings: InterpretationGeologyTrackSettings = (
        DEFAULT_INTERPRETATION_GEOLOGY_TRACK_SETTINGS
    ),
    depth_range: ReportDepthRange | None = None,
    legend_mode: ReportLegendMode = ReportLegendMode.FULL,
    annotations: tuple[ReportAnnotationRecord, ...] = (),
    chart_panels: ReportChartPanelSettings = DEFAULT_REPORT_CHART_PANELS,
) -> str:
    """Render available interpretation curves against depth as a PNG data URI."""

    return render_hydrocarbon_interpretation_chart(
        report, dataset, language, geology=geology,
        geology_track_settings=geology_track_settings, depth_range=depth_range,
        legend_mode=legend_mode, annotations=annotations, chart_panels=chart_panels,
    ).data_uri


@dataclass(frozen=True, slots=True)
class InterpretationChartPlotGeometry:
    """Actual plot bounds in original PNG pixels, not an axis/source approval."""

    image_width: int
    image_height: int
    plot_left: float
    plot_top: float
    plot_right: float
    plot_bottom: float
    top_depth: float
    bottom_depth: float
    depth_unit: str

    def depth_y(self, depth: float) -> float | None:
        """Map a depth inside the painted range; never extrapolate or clamp."""
        if not isfinite(depth) or not self.top_depth <= depth <= self.bottom_depth:
            return None
        return _depth_y(
            depth, self.top_depth, self.bottom_depth, self.plot_top,
            self.plot_bottom - self.plot_top,
        )


@dataclass(frozen=True, slots=True)
class RenderedInterpretationChart:
    data_uri: str
    geometry: InterpretationChartPlotGeometry | None


class _PanelOptions(TypedDict, total=False):
    presentation_layout: bool
    ratio_scale: str


def render_hydrocarbon_interpretation_chart(
    report: HydrocarbonInterpretationReport,
    dataset: Dataset,
    language: AppLanguage = AppLanguage.RU,
    *,
    geology: InterpretationGeologySnapshot | None = None,
    geology_track_settings: InterpretationGeologyTrackSettings = (
        DEFAULT_INTERPRETATION_GEOLOGY_TRACK_SETTINGS
    ),
    depth_range: ReportDepthRange | None = None,
    legend_mode: ReportLegendMode = ReportLegendMode.FULL,
    annotations: tuple[ReportAnnotationRecord, ...] = (),
    chart_panels: ReportChartPanelSettings = DEFAULT_REPORT_CHART_PANELS,
    presentation_layout: bool = False,
) -> RenderedInterpretationChart:
    """Return the original PNG with geometry captured from the same render.

    The consumer must separately validate the report/source axis and its
    permissions before using the geometry to place interactive marks.
    """

    interval = getattr(report, "analysis_depth_interval", None)
    depth_range = interval or depth_range
    dataset = scope_dataset(dataset, interval)
    geology = geology_for_dataset(geology, dataset)
    depth = np.asarray(dataset.depth, dtype=np.float64)
    finite_depth = np.isfinite(depth)
    if depth.ndim != 1 or np.count_nonzero(finite_depth) < 2:
        return RenderedInterpretationChart("", None)

    panels = _panel_curves(report, dataset, **chart_panel_render_options(chart_panels))
    panels = tuple((panel, curves) for panel, curves in panels if curves)
    display_hints = report_curve_label_hints(report)
    if not panels:
        return RenderedInterpretationChart("", None)

    # The existing landscape preview stays unchanged; the presentation chart
    # is rendered near the aspect of its own page viewport, never stretched.
    canvas_width = 1550 if presentation_layout else 2000
    content_width = float(canvas_width - 180)
    legend_device = QImage(1, 1, QImage.Format.Format_ARGB32_Premultiplied)
    if presentation_layout:
        legend_device.setDotsPerMeterX(7087)
        legend_device.setDotsPerMeterY(7087)
    depth_min = float(np.nanmin(depth[finite_depth]))
    depth_max = float(np.nanmax(depth[finite_depth]))
    if depth_range is not None:
        depth_min = depth_range.top_depth
        depth_max = depth_range.bottom_depth
    has_real_depth_span = depth_max > depth_min
    if depth_max <= depth_min:
        depth_max = depth_min + 1.0
    context = context_segments(getattr(report, "gas_context_events", ()), depth_min, depth_max)
    context_rows = context_legend_rows(context, language, report.depth_unit)
    context_legend_size = context_legend_height(context_rows, content_width, legend_device, scale=2.0, language=language)
    visible_depth = (
        finite_depth
        & (depth >= depth_min)
        & (depth <= depth_max)
    )
    geology_tracks = resolve_geology_track_kinds(
        geology,
        depth_min,
        depth_max,
        geology_track_settings,
    )
    empty_state_tracks = forced_empty_geology_tracks(
        geology,
        depth_min,
        depth_max,
        geology_track_settings,
    )
    geology_legend = build_interpretation_geology_legend(
        geology,
        depth_min,
        depth_max,
        language,
        include_cuttings="cuttings" in geology_tracks,
        include_lba="lba" in geology_tracks,
    )
    legend_compact = legend_mode is ReportLegendMode.COMPACT
    preview_legend_height = (
        0.0
        if legend_mode is ReportLegendMode.HIDE
        else geology_legend_height(
            content_width,
            geology_legend,
            compact=legend_compact,
            paint_device=legend_device,
        )
    )
    outer_margin, depth_width, axis_gap = (24.0, 148.0, 16.0) if presentation_layout else (35.0, 128.0, 16.0)
    geology_track_width, geology_track_gap, panel_gap = 94.0, 10.0, 20.0
    geology_reserved_width = (
        len(geology_tracks) * geology_track_width
        + max(0, len(geology_tracks) - 1) * geology_track_gap
    )
    panel_left = outer_margin + depth_width + axis_gap + geology_reserved_width
    if geology_tracks:
        panel_left += axis_gap
    context_left = panel_left
    if context:
        panel_left += 112.0
    panel_right = float(canvas_width) - outer_margin - depth_width - axis_gap
    panel_width = (panel_right - panel_left - panel_gap * (len(panels) - 1)) / len(panels)
    minimum_header = 88.0 if presentation_layout else 62.0
    heading_padding = 58.0 if presentation_layout else 34.0
    header_height = max(minimum_header, heading_padding + max(
        track_heading_height(_labels(language)[name], panel_width,
                             modern_oilfield_report_profile().typography.section_pt, legend_device)
        for name, _curves in panels
    ))
    if context:
        header_height = max(header_height, 40.0 + context_track_heading_height(language, 96.0, legend_device, scale=2.0))
    legend_offset = max(0.0, preview_legend_height) + header_height - minimum_header
    if presentation_layout:
        plot_top_base, plot_bottom_base = 174.0, 1265.0
        max_legend_rows = max(len(curves) for _, curves in panels)
        fluid_top = plot_bottom_base + 18.0 + max_legend_rows * 42.0
        fluid_spec_count = len(fluid_marker_legend_specs(
            [c.fluid_hypothesis for c in report.candidates
             if c.bottom_depth >= depth_min and c.top_depth <= depth_max]
        ))
        fluid_height = max(36.0, 32.0 * int(np.ceil(fluid_spec_count / 3)))
        footer_top = fluid_top + fluid_height + 8.0
        context_top = footer_top + 90.0
        image_height = int(np.ceil(context_top + 20.0 + legend_offset + context_legend_size))
    else:
        plot_top_base, plot_bottom_base = 134.0, 1015.0
        fluid_top, fluid_height = 1136.0, 30.0
        footer_top, context_top = 1170.0, 1260.0
        image_height = 1280 + int(np.ceil(legend_offset + context_legend_size))
    image = QImage(canvas_width, image_height, QImage.Format.Format_ARGB32_Premultiplied)
    if presentation_layout:
        # Match the header measurement device; physical tick glyphs are larger
        # at the common page placement while ordinary report DPI is unchanged.
        image.setDotsPerMeterX(7087)
        image.setDotsPerMeterY(7087)
    image.fill(QColor(modern_oilfield_report_profile().palette.page))
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        labels = _labels(language)
        visual = modern_oilfield_report_profile()
        _paint_preview_text(
            painter,
            QRectF(90.0, 18.0, content_width, 55.0 if presentation_layout else 45.0),
            labels["title"],
            visual.typography.title_pt, visual.palette.text,
            Qt.AlignmentFlag.AlignCenter, bold=True,
        )

        if preview_legend_height > 0.0:
            paint_geology_legend(
                painter,
                QRectF(90.0, 72.0, content_width, preview_legend_height),
                geology_legend,
                language,
                compact=legend_compact,
            )

        # Grow the canvas with the legend, keeping the depth plot height stable.
        plot_top = plot_top_base + legend_offset
        plot_bottom = plot_bottom_base + legend_offset
        plot_height = plot_bottom - plot_top
        left_depth_rect = QRectF(
            outer_margin,
            plot_top,
            depth_width,
            plot_height,
        )
        right_depth_rect = QRectF(
            image.width() - outer_margin - depth_width,
            plot_top,
            depth_width,
            plot_height,
        )
        geology_left = left_depth_rect.right() + axis_gap
        geology_rects = tuple(
            QRectF(
                geology_left + index * (geology_track_width + geology_track_gap),
                plot_top,
                geology_track_width,
                plot_height,
            )
            for index in range(len(geology_tracks))
        )

        _draw_depth_axis(
            painter,
            left_depth_rect,
            depth_min,
            depth_max,
            report.depth_unit,
            side="left",
            language=language,
            **({"presentation_layout": True} if presentation_layout else {}),
        )
        _draw_depth_axis(
            painter,
            right_depth_rect,
            depth_min,
            depth_max,
            report.depth_unit,
            side="right",
            language=language,
            **({"presentation_layout": True} if presentation_layout else {}),
        )
        if geology_tracks:
            _draw_geology_preview_tracks(
                painter,
                geology_rects,
                geology,
                geology_tracks,
                empty_state_tracks,
                depth_min,
                depth_max,
                language,
                header_height,
            )

        if context:
            paint_context_track(painter, QRectF(context_left, plot_top, 96.0, plot_height), getattr(report, "gas_context_events", ()), depth_min, depth_max, language, header_height=header_height, scale=2.0)
            paint_context_legend(painter, QRectF(90.0, context_top + legend_offset, content_width, context_legend_size), context_rows, language, scale=2.0)

        candidates = tuple(
            candidate
            for candidate in report.candidates
            if candidate.bottom_depth >= depth_min
            and candidate.top_depth <= depth_max
        )
        panel_rects = tuple(
            QRectF(
                panel_left + panel_index * (panel_width + panel_gap),
                plot_top,
                panel_width,
                plot_height,
            )
            for panel_index in range(len(panels))
        )
        # Keep the legacy/default draw hook unchanged, forwarding only enabled options.
        panel_options: _PanelOptions = {}
        if presentation_layout:
            panel_options["presentation_layout"] = True
        if chart_panels.ratio_scale != "auto":
            panel_options["ratio_scale"] = chart_panels.ratio_scale
        for (panel_name, curves), rect in zip(panels, panel_rects, strict=True):
            _draw_panel(
                painter,
                rect,
                depth,
                visible_depth,
                depth_min,
                depth_max,
                panel_name,
                curves,
                candidates,
                language,
                display_hints,
                header_height,
                **panel_options,
            )

        if panel_rects and candidates:
            _draw_whole_well_fluid_markers(
                painter,
                panel_rects[-1],
                depth_min,
                depth_max,
                candidates,
            )
            _draw_whole_well_fluid_legend(
                painter,
                QRectF(90.0, fluid_top + legend_offset, content_width, fluid_height),
                candidates,
                language,
                **({"presentation_layout": True} if presentation_layout else {}),
            )

        if annotations:
            track_map = build_report_annotation_track_map(
                panels=panels,
                panel_rects=panel_rects,
                geology_tracks=geology_tracks,
                geology_rects=geology_rects,
                left_depth_rect=left_depth_rect,
                right_depth_rect=right_depth_rect,
            )
            paint_report_annotations(
                painter,
                annotations,
                language,
                page_top_depth=depth_min,
                page_bottom_depth=depth_max,
                plot_bounds=QRectF(
                    left_depth_rect.left(),
                    plot_top,
                    right_depth_rect.right() - left_depth_rect.left(),
                    plot_height,
                ),
                track_map=track_map,
            )

        _paint_preview_text(
            painter,
            QRectF(90.0, footer_top + legend_offset, content_width, 84.0),
            labels["footer"],
            visual.typography.footer_pt, visual.palette.text_secondary,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
        )
    finally:
        painter.end()

    payload = QByteArray()
    buffer = QBuffer(payload)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    saved = image.save(buffer, "PNG")  # type: ignore[call-overload]
    data_uri = "data:image/png;base64," + bytes(payload.toBase64().data()).decode(
        "ascii"
    )
    geometry = (
        InterpretationChartPlotGeometry(
            image.width(), image.height(), left_depth_rect.left(), plot_top,
            right_depth_rect.right(), plot_bottom, depth_min, depth_max,
            report.depth_unit,
        )
        if saved and has_real_depth_span else None
    )
    return RenderedInterpretationChart(data_uri, geometry)


def _paint_preview_text(
    painter: QPainter, rect: QRectF, text: str, size: float, color: str,
    flags: Qt.AlignmentFlag | Qt.TextFlag, *, bold: bool = False,
) -> None:
    painter.save()
    try:
        font = print_font(size, text=text, bold=bold)
        # Fit complete localized labels without changing the chart's reserved geometry.
        for _ in range(8):
            metrics = QFontMetricsF(font, painter.device())
            bounds = metrics.boundingRect(QRectF(0, 0, rect.width(), 10000), int(flags), text)
            factor = min(rect.width() / max(1.0, bounds.width()),
                         rect.height() / max(1.0, bounds.height()))
            if factor >= 1.0 or size <= 1.0:
                break
            size = max(1.0, size * factor * 0.98)
            font = print_font(size, text=text, bold=bold)
        painter.setFont(font)
        painter.setPen(QColor(color))
        painter.drawText(rect, int(flags), text)
    finally:
        painter.restore()


def _panel_curves(
    report: HydrocarbonInterpretationReport,
    dataset: Dataset,
    chart_panels: ReportChartPanelSettings = DEFAULT_REPORT_CHART_PANELS,
) -> tuple[tuple[str, tuple[CurveData, ...]], ...]:
    marker_groups = (
        _OPUS_PANEL_METHOD_MARKERS
        if report.report_profile == "opus"
        else _PANEL_METHOD_MARKERS
    )
    return report_curve_panels(report, dataset, marker_groups, chart_panels)


def _draw_depth_axis(
    painter: QPainter,
    rect: QRectF,
    depth_min: float,
    depth_max: float,
    unit: str,
    *,
    side: str,
    language: AppLanguage,
    presentation_layout: bool = False,
) -> None:
    labels = _labels(language)
    visual = modern_oilfield_report_profile()
    painter.fillRect(rect, QColor(visual.palette.table_alt))
    painter.setPen(QPen(QColor(visual.palette.border_strong), 2.4))
    painter.drawRect(rect)

    title = labels["depth"] + (f", {unit}" if unit else "")
    _paint_preview_text(
        painter,
        QRectF(rect.left() - 4.0, rect.top() - (72.0 if presentation_layout else 38.0),
               rect.width() + 8.0, 38.0 if presentation_layout else 28.0),
        title,
        visual.typography.section_pt, visual.palette.text,
        Qt.AlignmentFlag.AlignCenter, bold=True,
    )

    tick_height = 46.0 if presentation_layout else 20.0
    for major in range(11):
        fraction = major / 10.0
        y = rect.top() + fraction * rect.height()
        depth_value = depth_min + fraction * (depth_max - depth_min)
        painter.setPen(QPen(QColor(visual.palette.text_muted), 1.2))
        if side == "left":
            painter.drawLine(QLineF(rect.right() - 12.0, y, rect.right(), y))
            text_rect = QRectF(
                rect.left() + 3.0,
                y - tick_height / 2,
                rect.width() - 19.0,
                tick_height,
            )
            alignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        else:
            painter.drawLine(QLineF(rect.left(), y, rect.left() + 12.0, y))
            text_rect = QRectF(
                rect.left() + 17.0,
                y - tick_height / 2,
                rect.width() - 20.0,
                tick_height,
            )
            alignment = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        if major in (0, 10):
            # Keep edge labels inside the axis, leaving the ticks at exact depths.
            if major == 0:
                text_rect.moveTop(rect.top() + 2.0)
            else:
                text_rect.moveBottom(rect.bottom() - 2.0)
        _paint_preview_text(painter, text_rect, f"{depth_value:.1f}",
                            visual.typography.table_pt * (1.65 if presentation_layout else 1.0),
                            visual.palette.text, alignment)

        if major == 10:
            continue
        for minor in range(1, 5):
            minor_y = y + minor / 5.0 * rect.height() / 10.0
            painter.setPen(QPen(QColor(visual.palette.border), 0.8))
            if side == "left":
                painter.drawLine(
                    QLineF(rect.right() - 6.0, minor_y, rect.right(), minor_y)
                )
            else:
                painter.drawLine(
                    QLineF(rect.left(), minor_y, rect.left() + 6.0, minor_y)
                )

    # Restore the outer border after painting major and minor ticks.
    painter.setPen(QPen(QColor(visual.palette.border_strong), 2.4))
    painter.drawRect(rect)


def _draw_geology_preview_tracks(
    painter: QPainter,
    rects: tuple[QRectF, ...],
    geology: InterpretationGeologySnapshot | None,
    geology_tracks: tuple[str, ...],
    empty_state_tracks: tuple[str, ...],
    depth_min: float,
    depth_max: float,
    language: AppLanguage,
    header_height: float = 62.0,
) -> None:
    labels = {
        AppLanguage.RU: {"cuttings": "Шламограмма", "lba": "ЛБА", "empty": "Нет данных"},
        AppLanguage.KK: {"cuttings": "Шламограмма", "lba": "ЛБА", "empty": "Дерек жоқ"},
        AppLanguage.EN: {"cuttings": "Cuttings", "lba": "LBA", "empty": "No data"},
    }[language]
    samples = tuple(geology.samples) if geology is not None else ()
    lithotypes = geology.lithotype_map if geology is not None else {}
    for track, rect in zip(geology_tracks, rects, strict=True):
        visual = modern_oilfield_report_profile()
        painter.fillRect(rect, QColor(visual.palette.page))
        painter.setPen(QPen(QColor(visual.palette.border_strong), 2.0))
        painter.drawRect(rect)
        heading = labels[track]
        _paint_preview_text(
            painter,
            QRectF(rect.left(), rect.top() - header_height + 4.0,
                   rect.width(), header_height - 30.0),
            heading, visual.typography.table_pt, visual.palette.text,
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap | Qt.TextFlag.TextWrapAnywhere,
            bold=True,
        )
        for major in range(11):
            y = rect.top() + major / 10.0 * rect.height()
            painter.setPen(QPen(QColor(visual.palette.border), 0.9))
            painter.drawLine(QLineF(rect.left(), y, rect.right(), y))
        if track in empty_state_tracks:
            _paint_preview_text(
                painter,
                rect,
                labels["empty"],
                visual.typography.body_pt, visual.palette.text_muted,
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            )
        elif track == "cuttings":
            paint_cuttings_track(
                painter,
                rect,
                samples,
                (depth_min, depth_max),
                lithotypes,
            )
        else:
            paint_lba_track(
                painter,
                rect,
                samples,
                (depth_min, depth_max),
            )


def _draw_relative_grid(painter: QPainter, lane: QRectF, plot: QRectF, height: float) -> None:
    """Show plotting coordinates separately from measured units, even on an empty track."""
    visual = modern_oilfield_report_profile()
    for tick in range(5):
        x = plot.left() + tick / 4.0 * plot.width()
        painter.setPen(QPen(QColor(visual.palette.border), 0.9))
        painter.drawLine(QLineF(x, lane.top(), x, lane.bottom()))
        if lane.width() < 130 and tick % 2:
            continue
        width = min(44.0, lane.width() / (3 if lane.width() < 130 else 5))
        left = max(lane.left(), min(x - width / 2, lane.right() - width))
        _paint_preview_text(
            painter, QRectF(left, lane.top() - height * 0.49, width, height * 0.40),
            str(tick * 25), visual.typography.caption_pt, visual.palette.text_muted,
            Qt.AlignmentFlag.AlignCenter,
        )


def _draw_panel(
    painter: QPainter,
    rect: QRectF,
    depth: np.ndarray,
    finite_depth: np.ndarray,
    depth_min: float,
    depth_max: float,
    panel_name: str,
    curves: tuple[CurveData, ...],
    candidates: tuple[HydrocarbonCandidateInterval, ...],
    language: AppLanguage,
    display_hints: dict[str, str],
    header_height: float = 62.0,
    presentation_layout: bool = False,
    ratio_scale: str = "auto",
) -> None:
    if panel_name == "ratios" and _draw_ratio_preview_tracks(
        painter,
        rect,
        depth,
        finite_depth,
        depth_min,
        depth_max,
        curves,
        candidates,
        language,
        header_height=header_height, presentation_layout=presentation_layout, ratio_scale=ratio_scale,
    ):
        return

    labels = _labels(language)
    visual = modern_oilfield_report_profile()
    painter.fillRect(rect, QColor(visual.palette.page))

    for major in range(11):
        y = rect.top() + major / 10.0 * rect.height()
        painter.setPen(QPen(QColor(visual.palette.border_strong), 1.0))
        painter.drawLine(QLineF(rect.left(), y, rect.right(), y))
        if major == 10:
            continue
        for minor in range(1, 5):
            minor_y = y + minor / 5.0 * rect.height() / 10.0
            painter.setPen(QPen(QColor(visual.palette.border), 0.7))
            painter.drawLine(
                QLineF(rect.left(), minor_y, rect.right(), minor_y)
            )

    for candidate in candidates:
        top = _depth_y(
            candidate.top_depth,
            depth_min,
            depth_max,
            rect.top(),
            rect.height(),
        )
        bottom = _depth_y(
            candidate.bottom_depth,
            depth_min,
            depth_max,
            rect.top(),
            rect.height(),
        )
        band_top = min(top, bottom)
        band_height = max(2.0, abs(bottom - top))
        spec = fluid_marker_spec(candidate.fluid_hypothesis)
        band_color = QColor(spec.color)
        band_color.setAlpha(34)
        painter.fillRect(
            QRectF(rect.left(), band_top, rect.width(), band_height),
            band_color,
        )
        painter.setPen(QPen(QColor(spec.color), 0.9))
        painter.drawLine(QLineF(rect.left(), top, rect.right(), top))
        painter.drawLine(QLineF(rect.left(), bottom, rect.right(), bottom))

    height = 56.0 if presentation_layout else 33.0
    if not curves:
        _draw_relative_grid(painter, rect, rect, height)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(visual.palette.border_strong), 1.5))
        painter.drawRect(rect)
    _paint_preview_text(
        painter,
        QRectF(rect.left(), rect.top() - header_height + 2.0, rect.width(),
               max(16.0, header_height - (58.0 if presentation_layout else 34.0))),
        labels[panel_name], visual.typography.section_pt, visual.palette.text,
        Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
        | (Qt.TextFlag(0) if presentation_layout else Qt.TextFlag.TextWrapAnywhere),
        bold=True,
    )
    columns = ratio_columns(painter, rect, len(curves), gap=16.0, paper=QColor(visual.palette.page))
    plots = tuple(relative_plot_rect(lane, margin=7.0) for lane in columns)
    for index, (curve, lane) in enumerate(zip(curves, columns, strict=True)):
        paint_ratio_column_header(painter, lane, height, QColor(_COLORS[index % len(_COLORS)]))
        _paint_preview_text(
            painter, QRectF(lane.left(), lane.top() - height + 2, lane.width(), height * 0.45),
            column_label(curve, language, display_hints), visual.typography.table_pt, visual.palette.text,
            Qt.AlignmentFlag.AlignCenter,
        )
        plot = plots[index]
        _draw_relative_grid(painter, lane, plot, height)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(visual.palette.text_secondary), 1.5))
        painter.drawRect(lane)
        painter.drawRect(QRectF(lane.left(), lane.top() - height, lane.width(), height))

    depth_indices = np.flatnonzero(finite_depth)
    depth_indices = depth_indices[np.argsort(depth[depth_indices], kind="stable")]
    segments = continuous_depth_segments(depth, depth_indices, limit=1_800)
    painter.save()
    painter.setClipRect(rect.adjusted(1.0, 1.0, -1.0, -1.0))
    point_series = False
    minimum_samples = 1 if point_series else 2
    legend_rows: list[tuple[QColor, str, bool, Qt.PenStyle]] = []
    for curve_index, curve in enumerate(curves):
        curve_rect = plots[curve_index]
        values = np.asarray(curve.values, dtype=np.float64)
        usable = finite_depth & np.isfinite(values)
        if np.count_nonzero(usable) < minimum_samples:
            continue
        finite_values = values[usable]
        low = float(np.percentile(finite_values, 5.0))
        high = float(np.percentile(finite_values, 95.0))
        if not np.isfinite(low) or not np.isfinite(high):
            continue
        color = QColor(_COLORS[curve_index % len(_COLORS)])
        if point_series:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            point_values, point_depth = select_gas_scatter_samples(
                depth,
                values,
                depth_min,
                depth_max,
                max_points=gas_scatter_point_budget(curve_rect.height()),
            )
            radius = GAS_PREVIEW_POINT_RADIUS_PX
            for value, depth_value in zip(point_values, point_depth, strict=True):
                if high <= low:
                    normalized = 0.5 if value == low else 1.0 if value > low else 0.0
                else:
                    normalized = float(np.clip((value - low) / (high - low), 0.0, 1.0))
                x = curve_rect.left() + normalized * curve_rect.width()
                y = _depth_y(
                    float(depth_value),
                    depth_min,
                    depth_max,
                    curve_rect.top(),
                    curve_rect.height(),
                )
                painter.drawEllipse(
                    QRectF(
                        float(x) - radius,
                        float(y) - radius,
                        radius * 2.0,
                        radius * 2.0,
                    )
                )
            painter.setBrush(Qt.BrushStyle.NoBrush)
        else:
            stroke_style = curve_line_pen_style(curve_index)
            painter.setPen(QPen(color, 3.0 if presentation_layout else 2.2, stroke_style))
            for segment in segments:
                previous: tuple[float, float] | None = None
                previous_normalized: float | None = None
                previous_clipped = False
                stroke_path = QPainterPath()
                stroke_points = 0
                for index in segment:
                    if not usable[index]:
                        if stroke_points > 1:
                            painter.drawPath(stroke_path)
                        stroke_path = QPainterPath()
                        stroke_points = 0
                        previous = None
                        previous_normalized = None
                        previous_clipped = False
                        continue
                    if high <= low:
                        normalized = (
                            0.5
                            if values[index] == low
                            else 1.0
                            if values[index] > low
                            else 0.0
                        )
                        clipped = values[index] != low
                    else:
                        raw_normalized = float((values[index] - low) / (high - low))
                        normalized = float(np.clip(raw_normalized, 0.0, 1.0))
                        clipped = raw_normalized < 0.0 or raw_normalized > 1.0
                    current = (
                        float(curve_rect.left() + normalized * curve_rect.width()),
                        float(
                            _depth_y(
                                depth[index],
                                depth_min,
                                depth_max,
                                curve_rect.top(),
                                curve_rect.height(),
                            )
                        ),
                    )
                    spike = (
                        previous_normalized is not None
                        and (clipped or previous_clipped)
                        and abs(normalized - previous_normalized) >= 0.72
                    )
                    if previous is not None and not spike:
                        if stroke_style == Qt.PenStyle.SolidLine:
                            painter.drawLine(
                                QLineF(previous[0], previous[1], current[0], current[1])
                            )
                        else:
                            if stroke_points == 0:
                                stroke_path.moveTo(*previous)
                                stroke_points = 1
                            stroke_path.lineTo(*current)
                            stroke_points += 1
                    elif stroke_points > 1:
                        painter.drawPath(stroke_path)
                        stroke_path = QPainterPath()
                        stroke_points = 0
                    previous = current
                    previous_normalized = normalized
                    previous_clipped = clipped
                if stroke_points > 1:
                    painter.drawPath(stroke_path)

        canonical_hint = display_hints.get(
            curve.metadata.original_mnemonic.strip().upper()
        )
        legend = curve_legend_text(
            curve,
            low,
            high,
            language,
            canonical_hint=canonical_hint,
        )
        legend_rows.append((color, legend, point_series, curve_line_pen_style(curve_index)))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.restore()

    legend_top = rect.bottom() + 12.0
    for row_index, (color, legend, point_marker, stroke) in enumerate(legend_rows):
        legend_y = legend_top + row_index * (42.0 if presentation_layout else 21.0)
        if point_marker:
            painter.setPen(QPen(color, 1.0))
            painter.setBrush(color)
            for offset in (12.0, 21.0, 30.0):
                painter.drawEllipse(
                    QRectF(
                        rect.left() + offset - 2.0,
                        legend_y + 6.0,
                        4.0,
                        4.0,
                    )
                )
            painter.setBrush(Qt.BrushStyle.NoBrush)
        else:
            painter.setPen(QPen(color, 1.6, stroke))
            painter.drawLine(
                QLineF(
                    rect.left() + 8.0,
                    legend_y + 8.0,
                    rect.left() + 34.0,
                    legend_y + 8.0,
                )
            )
        _paint_preview_text(
            painter,
            QRectF(rect.left() + 40.0, legend_y, rect.width() - 46.0,
                   38.0 if presentation_layout else 18.0),
            legend,
            visual.typography.table_pt, visual.palette.text,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            | (Qt.TextFlag.TextWordWrap | Qt.TextFlag.TextWrapAnywhere if presentation_layout else Qt.TextFlag(0)),
        )


def _draw_ratio_preview_tracks(
    painter: QPainter,
    rect: QRectF,
    depth: np.ndarray,
    finite_depth: np.ndarray,
    depth_min: float,
    depth_max: float,
    curves: tuple[CurveData, ...],
    candidates: tuple[HydrocarbonCandidateInterval, ...],
    language: AppLanguage,
    *,
    header_height: float,
    presentation_layout: bool = False,
    ratio_scale: str = "auto",
) -> bool:
    """Preview Wh, Bh and Ch separately using reference scales."""

    tracks = ratio_plot_tracks(curves, ratio_scale)
    if not tracks:
        return False

    visual = modern_oilfield_report_profile()
    painter.fillRect(rect, QColor(visual.palette.page))
    for candidate in candidates:
        top = _depth_y(candidate.top_depth, depth_min, depth_max, rect.top(), rect.height())
        bottom = _depth_y(
            candidate.bottom_depth, depth_min, depth_max, rect.top(), rect.height()
        )
        spec = fluid_marker_spec(candidate.fluid_hypothesis)
        band_color = QColor(spec.color)
        band_color.setAlpha(26)
        painter.fillRect(
            QRectF(
                rect.left(),
                min(top, bottom),
                rect.width(),
                max(2.0, abs(bottom - top)),
            ),
            band_color,
        )

    _paint_preview_text(
        painter,
        QRectF(
            rect.left(),
            rect.top() - header_height + 2.0,
            rect.width(),
            max(16.0, header_height - (58.0 if presentation_layout else 34.0)),
        ),
        _labels(language)["ratios"], visual.typography.section_pt, visual.palette.text,
        Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
        | (Qt.TextFlag(0) if presentation_layout else Qt.TextFlag.TextWrapAnywhere),
        bold=True,
    )

    indices = np.flatnonzero(
        finite_depth
        & (depth >= depth_min)
        & (depth <= depth_max)
    )
    indices = indices[np.argsort(depth[indices], kind="stable")]
    point_limit = max(256, min(4_000, int(max(rect.height(), 1.0) * 4.0)))

    lane_count = max(group for _, _, group in tracks) + 1
    columns = ratio_columns(
        painter, rect, lane_count, gap=16.0, paper=QColor(visual.palette.page),
    )
    column_header = 56.0 if presentation_layout else 33.0
    for curve, scale, lane_index in tracks:
        lane = columns[lane_index]
        for major in range(11):
            y = lane.top() + major / 10.0 * lane.height()
            painter.setPen(QPen(QColor(visual.palette.border), 0.8))
            painter.drawLine(QLineF(lane.left(), y, lane.right(), y))

        painter.setPen(QPen(QColor(visual.palette.text_secondary), 0.8))
        for fraction in ratio_minor_ticks(scale):
            x = lane.left() + fraction * lane.width()
            painter.drawLine(QLineF(x, lane.top(), x, lane.top() + 6.0))
            painter.drawLine(QLineF(x, lane.bottom(), x, lane.bottom() - 6.0))
        scale_ticks = gas_ratio_scale_ticks(scale)
        for fraction, _label in scale_ticks:
            x = lane.left() + fraction * lane.width()
            painter.setPen(QPen(QColor(visual.palette.border), 0.8))
            painter.drawLine(QLineF(x, lane.top(), x, lane.bottom()))

        paint_ratio_column_header(painter, lane, column_header, ratio_reference_color(curve))
        mnemonic = ratio_lane_label(curve, curves)
        _paint_preview_text(
            painter,
            QRectF(lane.left(), lane.top() - (54.0 if presentation_layout else 31.0),
                   lane.width(), 24.0 if presentation_layout else 13.0),
            mnemonic,
            visual.typography.table_pt, visual.palette.text,
            Qt.AlignmentFlag.AlignCenter,
        )
        labelled = (
            scale_ticks
            if len(scale_ticks) <= 3
            else (scale_ticks[0], scale_ticks[len(scale_ticks) // 2], scale_ticks[-1])
        )
        for fraction, label in labelled:
            x = lane.left() + fraction * lane.width()
            width = min(52.0, max(26.0, lane.width() * 0.48))
            _paint_preview_text(
                painter,
                QRectF(
                    min(max(x - width / 2.0, lane.left()), lane.right() - width),
                    lane.top() - (28.0 if presentation_layout else 17.0),
                    width,
                    22.0 if presentation_layout else 13.0,
                ),
                label,
                visual.typography.caption_pt, visual.palette.text_muted,
                Qt.AlignmentFlag.AlignCenter,
            )

        values = np.asarray(curve.values, dtype=np.float64)
        if values.shape == depth.shape:
            # Select factual curve rows before reducing depth geometry; otherwise
            # an isolated observation can disappear from the shared depth sample.
            usable = np.isfinite(values[indices])
            if scale.logarithmic:
                usable &= values[indices] > 0.0
            valid_runs = np.split(indices, np.flatnonzero(usable[1:] != usable[:-1]) + 1)
            segments = tuple(
                segment
                for run in valid_runs
                if run.size and np.isfinite(values[run[0]])
                and (not scale.logarithmic or values[run[0]] > 0.0)
                for segment in continuous_depth_segments(
                    depth, run, limit=max(2, int(point_limit * run.size / max(1, indices.size)))
                )
            )
            color = ratio_reference_color(curve)
            painter.save()
            painter.setClipRect(lane.adjusted(1.0, 1.0, -1.0, -1.0))
            painter.setPen(QPen(color, 2.1 if presentation_layout else 1.0, Qt.PenStyle.DashLine))
            for segment in segments:
                points: list[QPointF] = []
                for row_index in segment:
                    position = gas_ratio_position(float(values[row_index]), scale)
                    if position is None:
                        continue
                    points.append(
                        QPointF(
                            lane.left() + position * lane.width(),
                            _depth_y(
                                float(depth[row_index]),
                                depth_min,
                                depth_max,
                                lane.top(),
                                lane.height(),
                            ),
                        )
                    )
                if len(points) == 1:
                    painter.setBrush(color)
                    painter.drawEllipse(points[0], 1.4, 1.4)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                else:
                    painter.drawPolyline(QPolygonF(points))
            painter.restore()

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(visual.palette.text_secondary), 1.5))
        painter.drawRect(lane)
        painter.drawRect(QRectF(lane.left(), lane.top() - column_header, lane.width(), column_header))

    return True


def _draw_whole_well_fluid_markers(
    painter: QPainter,
    target: QRectF,
    depth_min: float,
    depth_max: float,
    candidates: tuple[HydrocarbonCandidateInterval, ...],
) -> None:
    """Draw marker shapes at true whole-well depth; dense collisions use horizontal lanes."""

    y_positions = tuple(
        _depth_y(
            (candidate.top_depth + candidate.bottom_depth) / 2.0,
            depth_min,
            depth_max,
            target.top(),
            target.height(),
        )
        for candidate in candidates
    )
    zone_width = min(420.0, max(140.0, target.width() * 0.48))
    badge_width = 58.0
    badge_height = 18.0
    badge_gap = 6.0
    badge_centers = tuple(
        min(
            max(y, target.top() + badge_height / 2.0 + 2.0),
            target.bottom() - badge_height / 2.0 - 2.0,
        )
        for y in y_positions
    )
    coded_lanes = marker_lanes(
        badge_centers,
        minimum_gap=badge_height + 2.0,
    )
    coded_lane_count = max(coded_lanes, default=0) + 1
    show_codes = (
        coded_lane_count * (badge_width + badge_gap) <= zone_width
    )

    if show_codes:
        for candidate, center_y, lane in zip(
            candidates,
            badge_centers,
            coded_lanes,
            strict=True,
        ):
            spec = fluid_marker_spec(candidate.fluid_hypothesis)
            box_right = target.right() - 7.0 - lane * (badge_width + badge_gap)
            box = QRectF(
                box_right - badge_width,
                center_y - badge_height / 2.0,
                badge_width,
                badge_height,
            )
            fill = QColor(modern_oilfield_report_profile().palette.page)
            fill.setAlpha(238)
            painter.fillRect(box, fill)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(spec.color), 1.2))
            painter.drawRoundedRect(box, 3.0, 3.0)
            draw_fluid_marker(
                painter,
                QPointF(box.left() + 10.0, box.center().y()),
                spec,
                size=9.0,
            )
            visual = modern_oilfield_report_profile()
            _paint_preview_text(
                painter,
                QRectF(
                    box.left() + 18.0,
                    box.top(),
                    box.width() - 21.0,
                    box.height(),
                ),
                spec.code,
                visual.typography.caption_pt, visual.palette.text,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, bold=True,
            )
        return

    marker_centers = tuple(
        min(max(y, target.top() + 6.0), target.bottom() - 6.0)
        for y in y_positions
    )
    marker_lanes_by_y = marker_lanes(marker_centers, minimum_gap=10.0)
    marker_lane_count = max(marker_lanes_by_y, default=0) + 1
    offsets = marker_lane_offsets(
        marker_lane_count,
        zone_width=zone_width,
        max_spacing=22.0,
    )
    lane_spacing = (
        offsets[1] - offsets[0]
        if len(offsets) > 1
        else min(22.0, zone_width)
    )
    marker_size = max(4.0, min(10.0, lane_spacing * 0.58))
    for candidate, y, lane in zip(
        candidates,
        marker_centers,
        marker_lanes_by_y,
        strict=True,
    ):
        spec = fluid_marker_spec(candidate.fluid_hypothesis)
        x = target.right() - 7.0 - offsets[lane]
        halo = QColor(modern_oilfield_report_profile().palette.page)
        halo.setAlpha(225)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(
            QRectF(
                x - marker_size / 2.0 - 2.0,
                y - marker_size / 2.0 - 2.0,
                marker_size + 4.0,
                marker_size + 4.0,
            )
        )
        draw_fluid_marker(
            painter,
            QPointF(x, y),
            spec,
            size=marker_size,
        )


def _draw_whole_well_fluid_legend(
    painter: QPainter,
    rect: QRectF,
    candidates: tuple[HydrocarbonCandidateInterval, ...],
    language: AppLanguage,
    *,
    presentation_layout: bool = False,
) -> None:
    specs = fluid_marker_legend_specs(
        [item.fluid_hypothesis for item in candidates]
    )
    if not specs:
        return
    columns = min(3 if presentation_layout else 6, len(specs))
    rows = (len(specs) + columns - 1) // columns
    cell_width = rect.width() / columns
    row_height = rect.height() / rows
    visual = modern_oilfield_report_profile()
    for index, spec in enumerate(specs):
        row = index // columns
        column = index % columns
        left = rect.left() + column * cell_width
        center_y = rect.top() + row * row_height + row_height / 2.0
        draw_fluid_marker(
            painter,
            QPointF(left + 7.0, center_y),
            spec,
            size=7.0,
        )
        _paint_preview_text(
            painter,
            QRectF(left + 14.0, center_y - (14.0 if presentation_layout else 7.0),
                   cell_width - 16.0, 28.0 if presentation_layout else 14.0),
            f"{spec.code} {spec.label(language)}",
            visual.typography.caption_pt, visual.palette.text,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        )

def _depth_y(
    depth: float,
    depth_min: float,
    depth_max: float,
    top: float,
    height: float,
) -> float:
    return top + (float(depth) - depth_min) / (depth_max - depth_min) * height


def _sample_indices(size: int, *, limit: int) -> np.ndarray:
    if size <= limit:
        return np.arange(size, dtype=np.int64)
    return np.linspace(0, size - 1, limit, dtype=np.int64)


def _labels(language: AppLanguage) -> dict[str, str]:
    return {
        AppLanguage.RU: {
            "title": "Графики интерпретационных кривых по глубине",
            "note": "",
            "depth": "Глубина",
            "total": "Газосодержание",
            "opus": "Показатели ОПУС",
            "ratios": "Газовые отношения",
            "drilling": "Параметры бурения",
            "footer": (
                "Для обычных дорожек условная шкала 0–100 соответствует p5–p95 каждой кривой. "
                "Исходные единицы и границы указаны в легенде. "
                "Wh, Bh и Ch показаны раздельно. Над каждой дорожкой указаны "
                "значения её шкалы; разрывы исходных данных не соединяются."
            ),
        },
        AppLanguage.KK: {
            "title": "Тереңдік бойынша интерпретациялық қисықтар графиктері",
            "note": "",
            "depth": "Тереңдік",
            "total": "Газ мөлшері",
            "opus": "ОПУС көрсеткіштері",
            "ratios": "Газ қатынастары",
            "drilling": "Бұрғылау параметрлері",
            "footer": (
                "Қалыпты жолдардың 0–100 шартты шкаласы әр қисықтың p5–p95 ауқымына сәйкес; "
                "бастапқы бірліктер мен шектер легендада. "
                "Түсті жолақтар мен пішін/түс маркерлері перспективалы аралықтарды және "
                "флюидтің алдын ала түрін көрсетеді; түсіндірме легендада, толық мәтін "
                "кестеде беріледі. Тереңдік шкаласы екі жақта қайталанады; "
                "газ қатынастары үшін әр тар жолдың үстінде оның тұрақты шкаласының "
                "нақты мәндері көрсетіледі; бастапқы дерек үзілістері қосылмайды."
            ),
        },
        AppLanguage.EN: {
            "title": "Depth plots of interpretation curves",
            "note": "",
            "depth": "Depth",
            "total": "Gas content",
            "opus": "OPUS indicators",
            "ratios": "Gas ratios",
            "drilling": "Drilling parameters",
            "footer": (
                "Ordinary tracks use a relative 0–100 scale for each curve’s p5–p95 range; "
                "original units and limits appear in the legend. "
                "Colored bands plus shape/colour markers show prospective intervals and "
                "preliminary fluid type; the legend decodes markers and the table keeps "
                "the full wording. Depth scales are shown on both sides; "
                "gas-ratio lanes show the real values of their scales and "
                "never connect across source-data gaps."
            ),
        },
    }[language]


__all__ = [
    "InterpretationChartPlotGeometry",
    "RenderedInterpretationChart",
    "render_hydrocarbon_interpretation_chart",
    "hydrocarbon_interpretation_chart_data_uri",
    "hydrocarbon_interpretation_html_with_chart",
]
