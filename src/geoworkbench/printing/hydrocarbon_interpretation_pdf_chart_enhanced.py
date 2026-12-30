from __future__ import annotations

from typing import TypedDict

from geoworkbench.printing.hydrocarbon_interpretation_curve_selection import chart_panel_render_options

from geoworkbench.printing.gas_ratio_reference import (
    ratio_columns, paint_ratio_column_header,
    ratio_minor_ticks, ratio_lane_label, ratio_plot_tracks, ratio_reference_color,
)

from geoworkbench.printing.gas_context_track import (
    context_segments, context_track_heading_height, paint_context_track, render_context_legend_pages,
)

from math import ceil, floor, isclose

import numpy as np
from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPen

from geoworkbench.domain.depth_interval import scope_dataset
from geoworkbench.domain.models import CurveData, Dataset
from geoworkbench.domain.report_composition import (
    DEFAULT_REPORT_CHART_PANELS,
    ReportChartPanelSettings,
    ReportLegendMode,
    ReportGeologyLegendPages,
)
from geoworkbench.domain.report_annotations import ReportAnnotationRecord
from geoworkbench.printing import hydrocarbon_interpretation_pdf_chart as base_chart
from geoworkbench.printing.hydrocarbon_fluid_markers import (
    draw_fluid_marker,
    fluid_marker_legend_specs,
    fluid_marker_spec,
    marker_lane_offsets,
    marker_lanes,
)
from geoworkbench.printing.hydrocarbon_interpretation_curve_labels import (
    column_label,
    report_curve_label_hints,
)
from geoworkbench.printing.geology_track_rendering import (
    paint_cuttings_track,
    paint_lba_track,
)
from geoworkbench.printing.hydrocarbon_interpretation_geology import (
    InterpretationGeologySnapshot,
    geology_for_dataset,
)
from geoworkbench.printing.hydrocarbon_interpretation_geology_legend import (
    GeologyLegendItem,
    InterpretationGeologyLegend,
    build_interpretation_geology_legend,
    geology_legend_height,
    paint_geology_legend,
    paginate_geology_legend,
)
from geoworkbench.printing.hydrocarbon_interpretation_geology_settings import (
    DEFAULT_INTERPRETATION_GEOLOGY_TRACK_SETTINGS,
    InterpretationGeologyTrackSettings,
    forced_empty_geology_tracks,
    resolve_geology_track_kinds,
    visible_geology_samples,
)
from geoworkbench.printing.hydrocarbon_interpretation_pdf_canvas import PageCanvas
from geoworkbench.printing.hydrocarbon_interpretation_pdf_layout import (
    CHART_HEADER_HEIGHT,
    CHART_TRACK_HEADER_HEIGHT,
    MIN_CHART_HEIGHT,
    MAX_AUTOMATIC_CHART_PAGES,
    POINTS_PER_MM,
    ChartGeometry,
    DepthPage,
    chart_geometry,
    plan_depth_pages,
)
from geoworkbench.printing.hydrocarbon_interpretation_report_range import (
    ReportDepthRange,
)
from geoworkbench.printing.report_visual_system import modern_oilfield_report_profile
from geoworkbench.printing.report_painter_fonts import paint_fitted_point_text, point_coordinate_font
from geoworkbench.printing.curve_legend_layout import curve_legend_layout, fit_curve_legend_pages
from geoworkbench.printing.fluid_marker_legend_layout import (
    MARKER_LEGEND_TEXT_FLAGS, fluid_marker_legend_layout,
)
from geoworkbench.printing.ratio_scale_heading import (
    paint_ratio_scale_heading, ratio_scale_header_height,
)
from geoworkbench.printing.report_annotation_rendering import (
    REFERENCE_PIXEL_TO_POINT,
    build_report_annotation_track_map,
    paint_report_annotations,
)
from geoworkbench.printing.interpretation_track_headings import (
    paint_track_heading,
    track_heading_height,
)
from geoworkbench.services.hydrocarbon_interpretation import (
    HydrocarbonCandidateInterval,
    HydrocarbonInterpretationReport,
)
from geoworkbench.services.gas_curve_presentation import (
    gas_ratio_position,
    gas_ratio_scale_ticks,
    gas_scatter_point_budget,
    select_gas_scatter_samples,
)
from geoworkbench.services.localization import AppLanguage


_MAJOR_TARGET_TICKS = 6
_MINOR_DIVISIONS = 5


def _reflow_depth_pages_after_first_legend(
    pages: tuple[DepthPage, ...],
    depth_min: float,
    depth_max: float,
    *,
    first_plot_capacity: float,
    later_plot_capacity: float,
) -> tuple[DepthPage, ...]:
    """Use extra space on later sheets at one consistent physical depth scale.

    The existing page planner chooses the physical denominator. The catalog is
    printed above only the first chart, so later sheets can hold a larger
    portion of that same depth scale instead of wasting its reserved height.
    Every source depth stays included exactly once; no interpolation occurs.
    """
    if not pages or len(pages) == 1 or first_plot_capacity <= 0.0:
        return pages
    if later_plot_capacity <= first_plot_capacity:
        return pages
    scale = pages[0].scale_denominator
    span = depth_max - depth_min
    if span <= 0.0:
        return pages
    total_plot_height = span * 1000.0 / scale * POINTS_PER_MM
    if total_plot_height <= first_plot_capacity:
        return pages
    remaining_height = total_plot_height - first_plot_capacity
    count = min(len(pages), max(2, 1 + ceil(remaining_height / later_plot_capacity)))
    following_plot_height = remaining_height / (count - 1)
    if following_plot_height > later_plot_capacity + 0.01:
        raise ValueError("Geology legend reflow exceeded available chart space")
    heights = (first_plot_capacity,) + (following_plot_height,) * (count - 1)
    result: list[DepthPage] = []
    top = depth_min
    for index, planned_height in enumerate(heights):
        bottom = (
            depth_max
            if index == count - 1
            else top + planned_height / POINTS_PER_MM * scale / 1000.0
        )
        plot_height = (bottom - top) * 1000.0 / scale * POINTS_PER_MM
        if plot_height > planned_height + 0.01:
            raise ValueError("Geology legend reflow exceeded available chart space")
        result.append(DepthPage(top, bottom, scale, plot_height))
        top = bottom
    return tuple(result)


def render_chart_pages(
    canvas: PageCanvas,
    report: HydrocarbonInterpretationReport,
    dataset: Dataset,
    language: AppLanguage,
    *,
    depth_range: ReportDepthRange | None = None,
    geology: InterpretationGeologySnapshot | None = None,
    geology_track_settings: InterpretationGeologyTrackSettings = (
        DEFAULT_INTERPRETATION_GEOLOGY_TRACK_SETTINGS
    ),
    legend_mode: ReportLegendMode = ReportLegendMode.FULL,
    geology_legend_pages: ReportGeologyLegendPages = ReportGeologyLegendPages.FIRST_CHART_PAGE,
    legend_reference_pages_emitted: bool = False,
    annotations: tuple[ReportAnnotationRecord, ...] = (),
    chart_panels: ReportChartPanelSettings = DEFAULT_REPORT_CHART_PANELS,
    target_depth_per_page: float = 100.0,
) -> None:
    """Render chart pages with printer-safe major and minor depth graduations."""
    visual = modern_oilfield_report_profile()
    typography = visual.typography

    interval = getattr(report, "analysis_depth_interval", None)
    depth_range = interval or depth_range
    dataset = scope_dataset(dataset, interval)
    geology = geology_for_dataset(geology, dataset)
    depth = np.asarray(dataset.depth, dtype=np.float64)
    finite_depth = np.isfinite(depth)
    if depth.ndim != 1 or np.count_nonzero(finite_depth) < 2:
        return
    scale_options: _ScaleOptions = {}
    if chart_panels.ratio_scale != "auto":
        scale_options["ratio_scale"] = chart_panels.ratio_scale
    panels = tuple(
        (name, curves)
        for name, curves in base_chart._panel_curves(report, dataset, **chart_panel_render_options(chart_panels))
        if curves
    )
    if not panels:
        return

    depth_min = float(np.nanmin(depth[finite_depth]))
    depth_max = float(np.nanmax(depth[finite_depth]))
    if depth_range is not None:
        depth_min = depth_range.top_depth
        depth_max = depth_range.bottom_depth
    context = context_segments(getattr(report, "gas_context_events", ()), depth_min, depth_max)
    geology_tracks = _geology_track_kinds(
        geology,
        depth_min,
        depth_max,
        geology_track_settings,
    )
    empty_state_tracks = _forced_empty_geology_tracks(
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
    legend_hidden = legend_mode is ReportLegendMode.HIDE
    full_legend_height = (
        0.0
        if legend_hidden
        else geology_legend_height(
            canvas.content_rect.width(),
            geology_legend,
            compact=legend_compact,
            paint_device=canvas.painter.device(),
        )
    )
    provisional = chart_geometry(
        canvas.content_rect, DepthPage(depth_min, depth_max, 1000, MIN_CHART_HEIGHT),
        len(panels), geology_track_count=len(geology_tracks), context_track=bool(context),
    )
    headings = []
    for (name, curves), rect in zip(panels, provisional.panel_rects, strict=True):
        headings.append((
            base_chart._labels(language)[name], rect.width(), typography.table_pt,
            ratio_scale_header_height(canvas.painter.device()) + 17.0,
        ))
    headings.extend(
        (_geology_track_labels(language)[name], rect.width(), typography.caption_pt, 20.0)
        for name, rect in zip(geology_tracks, provisional.geology_rects, strict=True)
    )
    headings.append((
        base_chart._labels(language)["depth"] + (f", {report.depth_unit}" if report.depth_unit else ""),
        provisional.left_axis_rect.width(), typography.caption_pt, 20.0,
    ))
    header_height = max(CHART_TRACK_HEADER_HEIGHT, max(
        offset + track_heading_height(text, width, size, canvas.painter.device(),
                                      point_coordinates=True)
        for text, width, size, offset in headings
    ))
    if provisional.context_rect is not None:
        header_height = max(header_height, 20.0 + context_track_heading_height(
            language, provisional.context_rect.width(), canvas.painter.device(),
        ))
    note_height = 0.0
    marker_specs = fluid_marker_legend_specs([item.fluid_hypothesis for item in report.candidates])
    if marker_specs:
        note_height = max(note_height, fluid_marker_legend_layout(
            canvas.content_rect.width(), marker_specs, language, canvas.painter.device(),
        ).height)
    chart_height_budget = (
        canvas.content_rect.height()
        - CHART_HEADER_HEIGHT
        - header_height
        - note_height
    )
    # Preserve a useful plot even on A4 landscape. Large catalogs belong on
    # dedicated legend pages; do not let them consume the depth-page budget.
    widths = tuple(rect.width() for rect in provisional.panel_rects)
    display_hints = report_curve_label_hints(report)
    def page_ranges(page: DepthPage) -> dict[str, tuple[float, float]]:
        return base_chart._curve_percentiles(panels, dataset, page=page)

    def selected_page_planner(top: float, bottom: float, height: float) -> tuple[DepthPage, ...]:
        # Preserve the established three-argument contract for the detailed
        # default; third-party and test callers may wrap the existing planner.
        # Non-default density is explicitly forwarded for overview/compact.
        if target_depth_per_page == 100.0:
            return plan_depth_pages(top, bottom, height)
        return plan_depth_pages(
            top, bottom, height, target_depth_per_page=target_depth_per_page,
        )

    provisional_pages, curve_legend_height = fit_curve_legend_pages(
        depth_min, depth_max, chart_height_budget, widths, panels,
        language, canvas.painter.device(), display_hints, selected_page_planner, page_ranges,
    )
    legend_budget = max(0.0, chart_height_budget - curve_legend_height - 4.0 * MIN_CHART_HEIGHT)
    chart_legend = (
        InterpretationGeologyLegend(())
        if legend_hidden
        else geology_legend
    )
    deferred_legend_pages: tuple[InterpretationGeologyLegend, ...] = ()
    if not legend_hidden and full_legend_height > legend_budget:
        legend_pages = paginate_geology_legend(
            canvas.content_rect.width(), geology_legend, canvas.content_rect.height(),
            compact=legend_compact, paint_device=canvas.painter.device(),
        )
        if legend_reference_pages_emitted:
            # The full report keeps methodology before charts. Preserve an
            # overflowing legend after the charts instead of silently dropping it.
            deferred_legend_pages = legend_pages
        else:
            _render_geology_legend_pages(canvas, legend_pages, language, compact=legend_compact)
        reference = {
            AppLanguage.RU: "Легенда: отдельные страницы",
            AppLanguage.KK: "Легенда: бөлек беттер",
            AppLanguage.EN: "Legend: separate pages",
        }[language]
        chart_legend = InterpretationGeologyLegend((
            GeologyLegendItem("reference", "legend-pages", "", reference),
        ))
        full_legend_height = geology_legend_height(
            canvas.content_rect.width(), chart_legend, compact=legend_compact,
            paint_device=canvas.painter.device(),
        )
    available_height = chart_height_budget - full_legend_height
    pages = provisional_pages
    if full_legend_height > 0.0:
        pages, curve_legend_height = fit_curve_legend_pages(
            depth_min, depth_max, available_height, widths, panels,
            language, canvas.painter.device(), display_hints, selected_page_planner, page_ranges,
            minimum_height=curve_legend_height,
        )
    first_sheet_only = (
        geology_legend_pages is ReportGeologyLegendPages.FIRST_CHART_PAGE
    )
    if first_sheet_only and full_legend_height > 0.0:
        # Reflow alters page-local curve percentiles and therefore legend wrapping.
        # Grow the measured legend and repeat until every new page fits.
        for _ in range(MAX_AUTOMATIC_CHART_PAGES + 1):
            pages = _reflow_depth_pages_after_first_legend(
                pages, depth_min, depth_max,
                first_plot_capacity=chart_height_budget - curve_legend_height - full_legend_height,
                later_plot_capacity=chart_height_budget - curve_legend_height,
            )
            required_height = curve_legend_height
            for page in pages:
                ranges = page_ranges(page)
                for width, (_name, curves) in zip(widths, panels, strict=True):
                    required_height = max(
                        required_height,
                        7.0 + curve_legend_layout(
                            width, curves, ranges, language, canvas.painter.device(),
                            display_hints,
                        ).height,
                    )
            if required_height <= curve_legend_height:
                break
            pages, curve_legend_height = fit_curve_legend_pages(
                depth_min, depth_max, available_height, widths, panels,
                language, canvas.painter.device(), display_hints,
                selected_page_planner, page_ranges, minimum_height=required_height,
            )
        else:
            raise ValueError("Geology legend and curve legend pagination did not converge")
    for page_index, page in enumerate(pages, start=1):
        canvas.new_page()
        percentiles = base_chart._curve_percentiles(panels, dataset, page=page)
        page_legend_height = (
            full_legend_height
            if page_index == 1 or not first_sheet_only
            else 0.0
        )
        geometry = chart_geometry(
            canvas.content_rect,
            page,
            len(panels),
            geology_track_count=len(geology_tracks),
            geology_legend_height=page_legend_height,
            track_header_height=header_height,
            chart_note_height=note_height,
            chart_curve_legend_height=curve_legend_height,
            context_track=bool(context),
        )
        if annotations:
            if legend_compact:
                _draw_chart_page(
                    canvas.painter,
                    geometry,
                    page,
                    page_index,
                    len(pages),
                    report,
                    dataset,
                    panels,
                    base_chart._display_curve_ranges(percentiles),
                    percentiles,
                    language,
                    geology,
                    geology_tracks,
                    empty_state_tracks,
                    chart_legend,
                    None,
                    **scale_options,
                    annotations=annotations,
                    geology_legend_compact=True,
                )
            else:
                _draw_chart_page(
                    canvas.painter,
                    geometry,
                    page,
                    page_index,
                    len(pages),
                    report,
                    dataset,
                    panels,
                    base_chart._display_curve_ranges(percentiles),
                    percentiles,
                    language,
                    geology,
                    geology_tracks,
                    empty_state_tracks,
                    chart_legend,
                    None,
                    **scale_options,
                    annotations=annotations,
                )
        elif legend_compact:
            _draw_chart_page(
                canvas.painter,
                geometry,
                page,
                page_index,
                len(pages),
                report,
                dataset,
                panels,
                base_chart._display_curve_ranges(percentiles),
                percentiles,
                language,
                geology,
                geology_tracks,
                empty_state_tracks,
                chart_legend,
                None,
                **scale_options,
                geology_legend_compact=True,
            )
        else:
            # Preserve the historical positional call contract for test/profiling
            # hooks that wrap _draw_chart_page without RPT-ANN keywords.
            _draw_chart_page(
                canvas.painter,
                geometry,
                page,
                page_index,
                len(pages),
                report,
                dataset,
                panels,
                base_chart._display_curve_ranges(percentiles),
                percentiles,
                language,
                geology,
                geology_tracks,
                empty_state_tracks,
                chart_legend,
                None,
                **scale_options,
            )
        canvas.y = canvas.content_rect.bottom()
    _render_geology_legend_pages(canvas, deferred_legend_pages, language, compact=legend_compact)
    render_context_legend_pages(canvas, context, language, report.depth_unit)


def _render_geology_legend_pages(
    canvas: PageCanvas, pages: tuple[InterpretationGeologyLegend, ...],
    language: AppLanguage, *, compact: bool,
) -> None:
    for legend_page in pages:
        canvas.new_page()
        height = geology_legend_height(
            canvas.content_rect.width(), legend_page, compact=compact,
            paint_device=canvas.painter.device(),
        )
        paint_geology_legend(
            canvas.painter,
            QRectF(canvas.content_rect.left(), canvas.content_rect.top(), canvas.content_rect.width(), height),
            legend_page, language, compact=compact,
        )
        canvas.y = canvas.content_rect.bottom()


def _geology_track_kinds(
    geology: InterpretationGeologySnapshot | None,
    top_depth: float,
    bottom_depth: float,
    settings: InterpretationGeologyTrackSettings,
) -> tuple[str, ...]:
    return resolve_geology_track_kinds(
        geology,
        top_depth,
        bottom_depth,
        settings,
    )


def _forced_empty_geology_tracks(
    geology: InterpretationGeologySnapshot | None,
    top_depth: float,
    bottom_depth: float,
    settings: InterpretationGeologyTrackSettings,
) -> tuple[str, ...]:
    return forced_empty_geology_tracks(
        geology,
        top_depth,
        bottom_depth,
        settings,
    )


def _geology_track_labels(language: AppLanguage) -> dict[str, str]:
    if language is AppLanguage.KK:
        return {"cuttings": "Шламограмма", "lba": "ЛБА"}
    if language is AppLanguage.EN:
        return {"cuttings": "Cuttings", "lba": "LBA"}
    return {"cuttings": "Шламограмма", "lba": "ЛБА"}


def _draw_geology_tracks(
    painter: QPainter,
    geometry: ChartGeometry,
    page: DepthPage,
    geology: InterpretationGeologySnapshot | None,
    geology_tracks: tuple[str, ...],
    empty_state_tracks: tuple[str, ...],
    language: AppLanguage,
) -> None:
    visual = modern_oilfield_report_profile()
    palette = visual.palette
    typography = visual.typography
    layout = visual.layout
    labels = _geology_track_labels(language)
    page_samples = visible_geology_samples(geology, page.top_depth, page.bottom_depth)
    lithotypes = geology.lithotype_map if geology is not None else {}
    for track, rect in zip(geology_tracks, geometry.geology_rects, strict=True):
        painter.fillRect(rect, QColor(palette.page))
        heading = labels[track]
        paint_track_heading(
            painter,
            QRectF(rect.left(), rect.top() - geometry.track_header_height + 2.0,
                   rect.width(), geometry.track_header_height - 20.0),
            heading, typography.caption_pt,
            point_coordinates=True,
        )
        for tick in minor_depth_ticks(page):
            y = base_chart._depth_y(tick, page, rect)
            painter.setPen(QPen(QColor(palette.border), layout.thin_rule_pt * 0.5))
            painter.drawLine(QLineF(rect.left(), y, rect.right(), y))
        for tick in base_chart._depth_ticks(
            page,
            base_chart._nice_tick_step(page.span, target_ticks=_MAJOR_TARGET_TICKS),
        ):
            y = base_chart._depth_y(tick, page, rect)
            painter.setPen(QPen(QColor(palette.border), layout.thin_rule_pt))
            painter.drawLine(QLineF(rect.left(), y, rect.right(), y))
        if track in empty_state_tracks:
            no_data = {
                AppLanguage.RU: "Нет данных",
                AppLanguage.KK: "Дерек жоқ",
                AppLanguage.EN: "No data",
            }[language]
            painter.setPen(QColor(palette.text_muted))
            painter.setFont(point_coordinate_font(typography.caption_pt, text=no_data, paint_device=painter.device()))
            painter.drawText(
                rect,
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                no_data,
            )
        elif track == "cuttings":
            paint_cuttings_track(
                painter,
                rect,
                page_samples,
                (page.top_depth, page.bottom_depth),
                lithotypes,
            )
        else:
            paint_lba_track(
                painter,
                rect,
                page_samples,
                (page.top_depth, page.bottom_depth),
            )


def major_depth_ticks(
    page: DepthPage,
    plot_height_points: float,
) -> tuple[float, ...]:
    """Return readable labelled ticks, always including exact page limits."""

    step = base_chart._nice_tick_step(page.span, target_ticks=_MAJOR_TARGET_TICKS)
    return base_chart._readable_depth_ticks(page, step, plot_height_points)


def minor_depth_ticks(page: DepthPage) -> tuple[float, ...]:
    """Return unlabelled subdivisions between the adaptive major ticks."""

    major_step = base_chart._nice_tick_step(
        page.span,
        target_ticks=_MAJOR_TARGET_TICKS,
    )
    minor_step = major_step / _MINOR_DIVISIONS
    if not np.isfinite(minor_step) or minor_step <= 0.0:
        return ()
    tolerance = minor_step * 1e-7
    value = floor(page.top_depth / minor_step) * minor_step
    ticks: list[float] = []
    while value <= page.bottom_depth + tolerance:
        if page.top_depth + tolerance < value < page.bottom_depth - tolerance:
            ratio = value / major_step
            if not isclose(ratio, round(ratio), abs_tol=1e-7):
                ticks.append(float(value))
        value += minor_step
    return tuple(ticks)


class _ScaleOptions(TypedDict, total=False):
    ratio_scale: str


def _draw_chart_page(
    painter: QPainter,
    geometry: ChartGeometry,
    page: DepthPage,
    page_index: int,
    page_count: int,
    report: HydrocarbonInterpretationReport,
    dataset: Dataset,
    panels: tuple[tuple[str, tuple[CurveData, ...]], ...],
    ranges: dict[str, tuple[float, float]],
    percentiles: dict[str, tuple[float, float]],
    language: AppLanguage,
    geology: InterpretationGeologySnapshot | None,
    geology_tracks: tuple[str, ...],
    empty_state_tracks: tuple[str, ...],
    geology_legend: InterpretationGeologyLegend,
    continuation_legend: InterpretationGeologyLegend | None = None,
    *,
    annotations: tuple[ReportAnnotationRecord, ...] = (),
    geology_legend_compact: bool = False,
    ratio_scale: str = "auto",
) -> None:
    palette = modern_oilfield_report_profile().palette
    labels = base_chart._labels(language)
    typography = modern_oilfield_report_profile().typography
    paint_fitted_point_text(
        painter,
        QRectF(
            geometry.page_rect.left(),
            geometry.page_rect.top(),
            geometry.page_rect.width(),
            25.0,
        ),
        labels["title"],
        typography.title_pt, palette.text, Qt.AlignmentFlag.AlignCenter, bold=True,
    )
    subtitle = labels["page"].format(
        current=page_index,
        total=page_count,
        top=page.top_depth,
        bottom=page.bottom_depth,
        unit=report.depth_unit,
        scale=page.scale_denominator,
    )
    paint_fitted_point_text(
        painter,
        QRectF(
            geometry.page_rect.left(),
            geometry.page_rect.top() + 27.0,
            geometry.page_rect.width(),
            20.0,
        ),
        subtitle,
        typography.subtitle_pt, palette.text_secondary, Qt.AlignmentFlag.AlignCenter,
    )

    if geometry.geology_legend_rect is not None:
        paint_geology_legend(
            painter,
            geometry.geology_legend_rect,
            geology_legend,
            language,
            compact=geology_legend_compact,
        )
    if geometry.geology_repeat_legend_rect is not None:
        paint_geology_legend(
            painter,
            geometry.geology_repeat_legend_rect,
            continuation_legend if continuation_legend is not None else geology_legend,
            language,
            compact=True,
        )

    _draw_depth_axis(
        painter,
        geometry.left_axis_rect,
        page,
        report.depth_unit,
        side="left",
        language=language,
        header_height=geometry.track_header_height,
    )
    _draw_depth_axis(
        painter,
        geometry.right_axis_rect,
        page,
        report.depth_unit,
        side="right",
        language=language,
        header_height=geometry.track_header_height,
    )
    if geology_tracks:
        _draw_geology_tracks(
            painter,
            geometry,
            page,
            geology,
            geology_tracks,
            empty_state_tracks,
            language,
        )
    if geometry.context_rect is not None:
        paint_context_track(
            painter, geometry.context_rect, getattr(report, "gas_context_events", ()),
            page.top_depth, page.bottom_depth, language,
            header_height=geometry.track_header_height,
            include_bottom_point=page_index == page_count,
        )
    candidates = tuple(report.candidates)
    display_hints = report_curve_label_hints(report)
    for panel_index, ((panel_name, curves), rect) in enumerate(
        zip(panels, geometry.panel_rects, strict=True)
    ):
        _draw_panel(
            painter,
            rect,
            page,
            dataset,
            panel_name,
            curves,
            ranges,
            candidates,
            language,
            header_height=geometry.track_header_height, ratio_scale=ratio_scale,
            display_hints=display_hints,
        )
        base_chart._draw_legend(
            painter,
            geometry.legend_rect,
            panel_index,
            len(panels),
            curves,
            percentiles,
            ratio_lanes=panel_name == "ratios",
            language=language,
            display_hints=display_hints,
            point_series=False,
        )

    _draw_fluid_markers(
        painter,
        geometry,
        page,
        candidates,
    )
    if annotations:
        track_map = build_report_annotation_track_map(
            panels=panels,
            panel_rects=geometry.panel_rects,
            geology_tracks=geology_tracks,
            geology_rects=geometry.geology_rects,
            left_depth_rect=geometry.left_axis_rect,
            right_depth_rect=geometry.right_axis_rect,
        )
        paint_report_annotations(
            painter,
            annotations,
            language,
            page_top_depth=page.top_depth,
            page_bottom_depth=page.bottom_depth,
            plot_bounds=QRectF(
                geometry.left_axis_rect.left(),
                geometry.left_axis_rect.top(),
                geometry.right_axis_rect.right() - geometry.left_axis_rect.left(),
                geometry.left_axis_rect.height(),
            ),
            track_map=track_map,
            pixel_scale=REFERENCE_PIXEL_TO_POINT,
            include_bottom_depth=page_index == page_count,
        )
    _draw_fluid_marker_legend(
        painter,
        geometry.note_rect,
        page,
        candidates,
        language,
        fallback_note=labels["note"],
    )


def _draw_depth_axis(
    painter: QPainter,
    rect: QRectF,
    page: DepthPage,
    unit: str,
    *,
    side: str,
    language: AppLanguage,
    header_height: float = CHART_TRACK_HEADER_HEIGHT,
) -> None:
    visual = modern_oilfield_report_profile()
    palette = visual.palette
    typography = visual.typography
    layout = visual.layout
    labels = base_chart._labels(language)
    painter.fillRect(rect, QColor(palette.page))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(palette.border_strong), layout.strong_rule_pt))
    painter.drawRect(rect)
    title = labels["depth"] + (f", {unit}" if unit else "")
    paint_track_heading(
        painter,
        QRectF(rect.left(), rect.top() - header_height + 2.0,
               rect.width(), header_height - 20.0),
        title, typography.caption_pt,
        point_coordinates=True,
    )

    for value in minor_depth_ticks(page):
        y = base_chart._depth_y(value, page, rect)
        painter.setPen(QPen(QColor(palette.border), layout.thin_rule_pt * 0.5))
        if side == "left":
            painter.drawLine(QLineF(rect.right() - 4.5, y, rect.right(), y))
        else:
            painter.drawLine(QLineF(rect.left(), y, rect.left() + 4.5, y))

    major_step = base_chart._nice_tick_step(
        page.span,
        target_ticks=_MAJOR_TARGET_TICKS,
    )
    ticks = major_depth_ticks(page, rect.height())
    tick_font = point_coordinate_font(typography.table_pt, text=f"{page.bottom_depth:.1f}", paint_device=painter.device())
    tick_font.setBold(True)
    painter.setFont(tick_font)
    for value in ticks:
        y = base_chart._depth_y(value, page, rect)
        painter.setPen(QPen(QColor(palette.border_strong), layout.thin_rule_pt))
        if side == "left":
            painter.drawLine(QLineF(rect.right() - 10.0, y, rect.right(), y))
            text_rect = QRectF(
                rect.left() + 1.0,
                y - 8.0,
                rect.width() - 13.0,
                16.0,
            )
            alignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        else:
            painter.drawLine(QLineF(rect.left(), y, rect.left() + 10.0, y))
            text_rect = QRectF(
                rect.left() + 12.0,
                y - 8.0,
                rect.width() - 13.0,
                16.0,
            )
            alignment = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        if text_rect.top() < rect.top() or text_rect.bottom() > rect.bottom():
            painter.fillRect(text_rect, QColor(palette.page))
        painter.setPen(QColor(palette.text))
        painter.drawText(
            text_rect,
            alignment,
            base_chart._depth_label(value, major_step),
        )


def _group_title(
    painter: QPainter, rect: QRectF, name: str, language: AppLanguage, header_height: float,
    *, relative: bool,
) -> None:
    typography = modern_oilfield_report_profile().typography
    column_height = ratio_scale_header_height(painter.device())
    top = rect.top() - column_height
    paint_track_heading(
        painter, QRectF(rect.left(), rect.top() - header_height + 1.0, rect.width(),
                        max(10.0, header_height - column_height - 15.0)),
        base_chart._labels(language)[name], typography.table_pt, point_coordinates=True,
    )
    subtitle = base_chart._relative_panel_heading(name, language).split("\n")[-1] if relative else {
        AppLanguage.RU: "Шкалы значений",
        AppLanguage.KK: "Мәндер шкаласы",
        AppLanguage.EN: "Value scales",
    }[language]
    paint_track_heading(painter, QRectF(rect.left(), top - 14.0, rect.width(), 14.0),
                        subtitle, typography.caption_pt, point_coordinates=True)


def _draw_panel(
    painter: QPainter,
    rect: QRectF,
    page: DepthPage,
    dataset: Dataset,
    panel_name: str,
    curves: tuple[CurveData, ...],
    ranges: dict[str, tuple[float, float]],
    candidates: tuple[HydrocarbonCandidateInterval, ...],
    language: AppLanguage,
    *,
    header_height: float = CHART_TRACK_HEADER_HEIGHT,
    ratio_scale: str = "auto",
    display_hints: dict[str, str] | None = None,
) -> None:
    visual = modern_oilfield_report_profile()
    palette = visual.palette
    typography = visual.typography
    layout = visual.layout
    if panel_name == "ratios" and _draw_ratio_tracks(
        painter,
        rect,
        page,
        dataset,
        curves,
        candidates,
        language,
        header_height=header_height, ratio_scale=ratio_scale,
    ):
        return

    painter.fillRect(rect, QColor(palette.page))
    for tick in minor_depth_ticks(page):
        y = base_chart._depth_y(tick, page, rect)
        painter.setPen(QPen(QColor(palette.border), layout.thin_rule_pt * 0.5))
        painter.drawLine(QLineF(rect.left(), y, rect.right(), y))

    major_step = base_chart._nice_tick_step(
        page.span,
        target_ticks=_MAJOR_TARGET_TICKS,
    )
    for tick in base_chart._depth_ticks(page, major_step):
        y = base_chart._depth_y(tick, page, rect)
        painter.setPen(QPen(QColor(palette.border_strong), layout.thin_rule_pt))
        painter.drawLine(QLineF(rect.left(), y, rect.right(), y))

    _draw_candidate_bands(painter, rect, page, candidates)
    _group_title(painter, rect, panel_name, language, header_height, relative=True)
    columns = ratio_columns(painter, rect, len(curves), gap=8.0, paper=QColor(palette.page))
    height = ratio_scale_header_height(painter.device())
    row = (height - 8.0) / 5.0
    for index, (curve, lane) in enumerate(zip(curves, columns, strict=True)):
        color = QColor(base_chart._COLORS[index % len(base_chart._COLORS)])
        paint_ratio_column_header(painter, lane, height, color)
        paint_track_heading(
            painter, QRectF(lane.left(), lane.top() - height + 2.0, lane.width(), 3.0 * row + 4.0),
            column_label(curve, language, display_hints), typography.caption_pt, point_coordinates=True,
        )
        font = point_coordinate_font(typography.caption_pt, text="100%", paint_device=painter.device())
        painter.setFont(font)
        metrics = QFontMetricsF(font, painter.device())
        plot = base_chart.relative_plot_rect(lane, margin=3.0)
        for tick in range(5):
            x = plot.left() + tick / 4 * plot.width()
            painter.setPen(QPen(QColor(palette.border), layout.thin_rule_pt))
            painter.drawLine(QLineF(x, lane.top(), x, lane.bottom()))
            painter.setPen(QPen(QColor(palette.text_secondary), layout.thin_rule_pt))
            painter.drawLine(QLineF(x, lane.bottom(), x, lane.bottom() - 3.0))
        # Stagger intermediate labels on narrow tracks, keeping both endpoints visible.
        stagger = lane.width() < 6 * (metrics.horizontalAdvance("100%") + 1.0)
        occupied: list[QRectF] = []
        for tick in (0, 4, 1, 3, 2):
            label = f"{tick * 25}%"
            width = metrics.horizontalAdvance(label) + 1.0
            x = plot.left() + tick / 4 * plot.width()
            left = max(lane.left(), min(x - width / 2, lane.right() - width))
            box = QRectF(left, lane.top() - 2 * row - 2.0, width, row)
            if (stagger and tick % 2) or any(box.intersects(old) for old in occupied):
                box.translate(0, row)
            if width <= lane.width() and not any(box.intersects(old) for old in occupied):
                painter.drawText(box, Qt.AlignmentFlag.AlignCenter, label)
                occupied.append(box)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(lane)
        painter.drawRect(QRectF(lane.left(), lane.top() - height, lane.width(), height))
    if not any(curve.metadata.curve_id in ranges for curve in curves):
        label = base_chart._labels(language)["no_data"]
        paint_fitted_point_text(painter, rect, label, typography.body_pt, palette.text_muted,
                                Qt.AlignmentFlag.AlignCenter)
    else:
        base_chart._draw_curves(
            painter,
            rect,
            page,
            dataset,
            curves,
            ranges,
            point_series=False, columns=columns,
        )


def _draw_ratio_tracks(
    painter: QPainter,
    rect: QRectF,
    page: DepthPage,
    dataset: Dataset,
    curves: tuple[CurveData, ...],
    candidates: tuple[HydrocarbonCandidateInterval, ...],
    language: AppLanguage,
    *,
    header_height: float,
    ratio_scale: str = "auto",
) -> bool:
    """Draw Wh, Bh and Ch on separate axes."""
    visual = modern_oilfield_report_profile()
    palette = visual.palette
    layout = visual.layout

    tracks = ratio_plot_tracks(curves, ratio_scale)
    if not tracks:
        return False

    painter.fillRect(rect, QColor(palette.page))
    _draw_candidate_bands(painter, rect, page, candidates)

    _group_title(painter, rect, "ratios", language, header_height, relative=False)

    depth = np.asarray(dataset.depth, dtype=np.float64)
    # Compute and sort the visible page rows once; the collector below then
    # sees only page-local observations for every ratio track, not all 1M rows.
    page_rows = np.flatnonzero(
        np.isfinite(depth)
        & (depth >= page.top_depth)
        & (depth <= page.bottom_depth)
    )
    page_rows = page_rows[np.argsort(depth[page_rows], kind="stable")]
    page_depth = depth[page_rows]
    lane_count = max(group for _, _, group in tracks) + 1
    columns = ratio_columns(
        painter, rect, lane_count, gap=8.0, paper=QColor(visual.palette.page),
    )
    column_header = ratio_scale_header_height(painter.device())
    labelled_lanes: set[int] = set()
    for curve, scale, lane_index in tracks:
        lane = columns[lane_index]
        for tick in minor_depth_ticks(page):
            y = base_chart._depth_y(tick, page, lane)
            painter.setPen(QPen(QColor(palette.border), layout.thin_rule_pt * 0.5))
            painter.drawLine(QLineF(lane.left(), y, lane.right(), y))
        for tick in base_chart._depth_ticks(
            page,
            base_chart._nice_tick_step(page.span, target_ticks=_MAJOR_TARGET_TICKS),
        ):
            y = base_chart._depth_y(tick, page, lane)
            painter.setPen(QPen(QColor(palette.border), layout.thin_rule_pt))
            painter.drawLine(QLineF(lane.left(), y, lane.right(), y))

        painter.setPen(QPen(QColor(palette.text_secondary), layout.thin_rule_pt))
        for fraction in ratio_minor_ticks(scale):
            x = lane.left() + fraction * lane.width()
            painter.drawLine(QLineF(x, lane.top(), x, lane.top() + 3.0))
            painter.drawLine(QLineF(x, lane.bottom(), x, lane.bottom() - 3.0))
        scale_ticks = gas_ratio_scale_ticks(scale)
        for fraction, label in scale_ticks:
            x = lane.left() + fraction * lane.width()
            painter.setPen(QPen(QColor(palette.border), layout.thin_rule_pt * 0.5))
            painter.drawLine(QLineF(x, lane.top(), x, lane.bottom()))

        paint_ratio_column_header(painter, lane, column_header, ratio_reference_color(curve))
        mnemonic = ratio_lane_label(curve, curves)
        if lane_index not in labelled_lanes:
            paint_ratio_scale_heading(painter, lane, mnemonic, scale_ticks)
            labelled_lanes.add(lane_index)

        values = np.asarray(curve.values, dtype=np.float64)
        if values.shape == depth.shape:
            # Ratios are observations, not interpolated continuous logs. Reuse
            # the same extrema-aware point budget as standard PDF and preview.
            point_values, point_depths = select_gas_scatter_samples(
                page_depth,
                values[page_rows],
                page.top_depth,
                page.bottom_depth,
                max_points=gas_scatter_point_budget(lane.height()),
                positive_values_only=scale.logarithmic,
            )
            color = ratio_reference_color(curve)
            radius = base_chart.GAS_PRINT_POINT_RADIUS_PT
            painter.save()
            try:
                # Exact depth/scale-boundary observations must remain visible:
                # a marker centered on an edge should keep its inner half.
                painter.setClipRect(lane)
                # Keep the historical 0.7 pt dashed ratio outline for
                # physical-print contrast, but draw it around *individual*
                # observations. No line segments connect distinct depths.
                painter.setPen(QPen(color, 0.7, Qt.PenStyle.DashLine))
                painter.setBrush(color)
                for value, depth_value in zip(point_values, point_depths, strict=True):
                    position = gas_ratio_position(float(value), scale)
                    if position is None:
                        continue
                    painter.drawEllipse(
                        QPointF(
                            lane.left() + position * lane.width(),
                            base_chart._depth_y(float(depth_value), page, lane),
                        ),
                        radius,
                        radius,
                    )
            finally:
                painter.restore()

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(visual.palette.text_secondary), layout.thin_rule_pt))
        painter.drawRect(lane)
        painter.drawRect(QRectF(lane.left(), lane.top() - column_header, lane.width(), column_header))

    return True


def _draw_candidate_bands(
    painter: QPainter,
    rect: QRectF,
    page: DepthPage,
    candidates: tuple[HydrocarbonCandidateInterval, ...],
) -> None:
    for candidate in candidates:
        overlap_top = max(
            page.top_depth,
            min(candidate.top_depth, candidate.bottom_depth),
        )
        overlap_bottom = min(
            page.bottom_depth,
            max(candidate.top_depth, candidate.bottom_depth),
        )
        if overlap_bottom <= overlap_top:
            continue
        spec = fluid_marker_spec(candidate.fluid_hypothesis)
        band_color = QColor(spec.color)
        band_color.setAlpha(12)
        y1 = base_chart._depth_y(overlap_top, page, rect)
        y2 = base_chart._depth_y(overlap_bottom, page, rect)
        painter.fillRect(
            QRectF(
                rect.left(),
                min(y1, y2),
                rect.width(),
                max(1.0, abs(y2 - y1)),
            ),
            band_color,
        )
        painter.setPen(QPen(QColor(spec.color), 0.65))
        painter.drawLine(QLineF(rect.left(), y1, rect.right(), y1))
        painter.drawLine(QLineF(rect.left(), y2, rect.right(), y2))



def _visible_candidates(
    page: DepthPage,
    candidates: tuple[HydrocarbonCandidateInterval, ...],
) -> tuple[HydrocarbonCandidateInterval, ...]:
    return tuple(
        candidate
        for candidate in candidates
        if min(candidate.top_depth, candidate.bottom_depth) < page.bottom_depth
        and max(candidate.top_depth, candidate.bottom_depth) > page.top_depth
    )


def _draw_fluid_markers(
    painter: QPainter,
    geometry: ChartGeometry,
    page: DepthPage,
    candidates: tuple[HydrocarbonCandidateInterval, ...],
) -> None:
    """Draw compact fluid markers without leaking QPainter state to later pages."""

    if not geometry.panel_rects:
        return
    visible = _visible_candidates(page, candidates)
    if not visible:
        return

    painter.save()
    try:
        _draw_visible_fluid_markers(
            painter,
            geometry,
            page,
            visible,
        )
    finally:
        painter.restore()


def _draw_visible_fluid_markers(
    painter: QPainter,
    geometry: ChartGeometry,
    page: DepthPage,
    visible: tuple[HydrocarbonCandidateInterval, ...],
) -> None:
    visual = modern_oilfield_report_profile()
    palette = visual.palette
    target = geometry.panel_rects[-1]
    y_positions = tuple(
        base_chart._depth_y(
            (
                max(page.top_depth, min(item.top_depth, item.bottom_depth))
                + min(page.bottom_depth, max(item.top_depth, item.bottom_depth))
            )
            / 2.0,
            page,
            target,
        )
        for item in visible
    )
    zone_width = min(126.0, max(50.0, target.width() * 0.50))
    badge_width = 34.0
    badge_height = 11.0
    badge_gap = 3.0
    badge_centers = tuple(
        min(
            max(y, target.top() + badge_height / 2.0 + 1.0),
            target.bottom() - badge_height / 2.0 - 1.0,
        )
        for y in y_positions
    )
    coded_lanes = marker_lanes(
        badge_centers,
        minimum_gap=badge_height + 1.0,
    )
    coded_lane_count = max(coded_lanes, default=0) + 1
    show_codes = coded_lane_count * (badge_width + badge_gap) <= zone_width

    if show_codes:
        for candidate, center_y, lane in zip(
            visible,
            badge_centers,
            coded_lanes,
            strict=True,
        ):
            spec = fluid_marker_spec(candidate.fluid_hypothesis)
            box_right = target.right() - 4.0 - lane * (badge_width + badge_gap)
            box = QRectF(
                box_right - badge_width,
                center_y - badge_height / 2.0,
                badge_width,
                badge_height,
            )
            fill = QColor(palette.page)
            fill.setAlpha(238)
            painter.fillRect(box, fill)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(spec.color), 0.75))
            painter.drawRoundedRect(box, 2.0, 2.0)
            draw_fluid_marker(
                painter,
                QPointF(box.left() + 6.0, box.center().y()),
                spec,
                size=5.0,
            )
            paint_fitted_point_text(
                painter,
                QRectF(
                    box.left() + 11.0,
                    box.top(),
                    box.width() - 13.0,
                    box.height(),
                ),
                spec.code,
                visual.typography.caption_pt, palette.text,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, bold=True,
            )
        return

    marker_centers = tuple(
        min(max(y, target.top() + 3.0), target.bottom() - 3.0)
        for y in y_positions
    )
    marker_lanes_by_y = marker_lanes(marker_centers, minimum_gap=5.5)
    marker_lane_count = max(marker_lanes_by_y, default=0) + 1
    offsets = marker_lane_offsets(
        marker_lane_count,
        zone_width=zone_width,
        max_spacing=12.0,
    )
    lane_spacing = offsets[1] - offsets[0] if len(offsets) > 1 else min(12.0, zone_width)
    marker_size = max(2.5, min(5.5, lane_spacing * 0.62))
    for candidate, y, lane in zip(
        visible,
        marker_centers,
        marker_lanes_by_y,
        strict=True,
    ):
        spec = fluid_marker_spec(candidate.fluid_hypothesis)
        x = target.right() - 4.0 - offsets[lane]
        halo = QColor(palette.page)
        halo.setAlpha(220)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(
            QRectF(
                x - marker_size / 2.0 - 1.4,
                y - marker_size / 2.0 - 1.4,
                marker_size + 2.8,
                marker_size + 2.8,
            )
        )
        draw_fluid_marker(
            painter,
            QPointF(x, y),
            spec,
            size=marker_size,
        )


def _draw_fluid_marker_legend(
    painter: QPainter,
    rect: QRectF,
    page: DepthPage,
    candidates: tuple[HydrocarbonCandidateInterval, ...],
    language: AppLanguage,
    *,
    fallback_note: str,
) -> None:
    palette = modern_oilfield_report_profile().palette
    visible = _visible_candidates(page, candidates)
    specs = fluid_marker_legend_specs(
        [item.fluid_hypothesis for item in visible]
    )
    if not specs:
        painter.setPen(QColor(palette.text_secondary))
        painter.setFont(point_coordinate_font(modern_oilfield_report_profile().typography.caption_pt, text=fallback_note, paint_device=painter.device()))
        painter.drawText(
            rect,
            Qt.AlignmentFlag.AlignLeft
            | Qt.AlignmentFlag.AlignTop
            | Qt.TextFlag.TextWordWrap,
            fallback_note,
        )
        return

    legend = fluid_marker_legend_layout(rect.width(), specs, language, painter.device())
    painter.save()
    try:
        painter.setClipRect(rect)
        size = modern_oilfield_report_profile().typography.caption_pt
        for cell in legend.cells:
            left = rect.left() + cell.left
            top = rect.top() + cell.top
            font = point_coordinate_font(size, text=cell.text, paint_device=painter.device())
            metrics = QFontMetricsF(font, painter.device())
            draw_fluid_marker(painter, QPointF(left + 4.0, top + 2.0 + metrics.height() / 2.0),
                              cell.spec, size=4.4)
            painter.setPen(QColor(palette.text))
            painter.setFont(font)
            for index, line in enumerate(cell.lines):
                painter.drawText(QRectF(left + 10.0, top + 2.0 + index * legend.line_height,
                                        cell.width - 12.0, legend.line_height),
                                 MARKER_LEGEND_TEXT_FLAGS, line)
        painter.setPen(QColor(palette.text_muted))
        painter.setFont(point_coordinate_font(size, text=legend.note, paint_device=painter.device()))
        for index, line in enumerate(legend.note_lines):
            painter.drawText(QRectF(rect.left(), rect.top() + legend.note_top + index * legend.line_height,
                                    rect.width(), legend.line_height),
                             MARKER_LEGEND_TEXT_FLAGS, line)
    finally:
        painter.restore()



__all__ = [
    "major_depth_ticks",
    "minor_depth_ticks",
    "render_chart_pages",
]
