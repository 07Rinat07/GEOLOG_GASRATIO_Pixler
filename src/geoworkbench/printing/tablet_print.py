from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from math import isfinite

import pyqtgraph as pg
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QImage, QPainter, QPen, QPixmap, QTransform
from PySide6.QtWidgets import QWidget

from geoworkbench.printing.form_column_layout import (
    AdaptiveColumnLayout,
    adaptive_column_layout,
    original_column_layout,
)
from geoworkbench.printing.print_layout import (
    REFERENCE_PRINT_DPI,
    PrintContinuationSlice,
    PrintScaleMode,
)
from geoworkbench.services.gas_curve_presentation import GAS_SCREEN_POINT_SIZE_PX
from geoworkbench.services.localization import AppLanguage
from geoworkbench.tablet.grid_renderer import TabletGridOverlay, TabletGridRenderer
from geoworkbench.tablet.models import CurveLineStyle
from geoworkbench.tablet.tablet_view import (
    RenderedTrack,
    TabletVerticalAxisItem,
    TabletView,
)
from geoworkbench.tablet.vertical_ruler import (
    VerticalRulerLayout,
    VerticalRulerTick,
)


_HEADER_GAP_FRACTION = 0.006
_PRINT_CURVE_MIN_WIDTH = 1.55
_PRINT_CURVE_DENSE_MIN_WIDTH = 1.35
# The Qt JPEG writer used by PDF cannot encode dimensions above 65,500.
# Bound the combined live ARGB column rasters to the same pixel budget as
# a standalone raster-page export. Do not lower resolution or omit columns.
_MAX_TABLET_RASTER_SIDE = 65_500
_MAX_TABLET_RASTER_PIXELS = 80_000_000


@dataclass(slots=True)
class _CurvePrintState:
    item: pg.PlotDataItem
    pen: QPen | None
    symbol_size: float
    symbol_brush: QBrush | None
    symbol_pen: QPen | None


def _qt_pen_style(style: CurveLineStyle) -> Qt.PenStyle:
    return {
        CurveLineStyle.SOLID: Qt.PenStyle.SolidLine,
        CurveLineStyle.DASH: Qt.PenStyle.DashLine,
        CurveLineStyle.DOT: Qt.PenStyle.DotLine,
        CurveLineStyle.DASH_DOT: Qt.PenStyle.DashDotLine,
    }[style]


def _print_curve_width(configured_width: float, curve_count: int) -> float:
    """Keep engineering curve weight readable after wide-form A4 fitting."""

    minimum = (
        _PRINT_CURVE_DENSE_MIN_WIDTH
        if max(1, int(curve_count)) >= 5
        else _PRINT_CURVE_MIN_WIDTH
    )
    return min(5.0, max(minimum, float(configured_width)))


def _activate_print_curve_styles(
    rendered: tuple[RenderedTrack, ...],
    *,
    raster_scale: float = 1.0,
) -> list[_CurvePrintState]:
    states: list[_CurvePrintState] = []
    for track in rendered:
        curve_count = max(1, len(track.definition.curve_mnemonics))
        for mnemonic, item in (track.curve_items or {}).items():
            pen_option = item.opts.get("pen")
            saved_pen = (
                QPen(pg.mkPen(pen_option))
                if pen_option is not None
                else None
            )
            saved_symbol_size = float(item.opts.get("symbolSize") or 0.0)
            symbol_brush_option = item.opts.get("symbolBrush")
            saved_symbol_brush = (
                QBrush(pg.mkBrush(symbol_brush_option))
                if symbol_brush_option is not None
                else None
            )
            symbol_pen_option = item.opts.get("symbolPen")
            saved_symbol_pen = (
                QPen(pg.mkPen(symbol_pen_option))
                if symbol_pen_option is not None
                else None
            )
            states.append(
                _CurvePrintState(
                    item,
                    saved_pen,
                    saved_symbol_size,
                    saved_symbol_brush,
                    saved_symbol_pen,
                )
            )
            style = track.definition.curve_style(mnemonic)
            point_only = (
                item.opts.get("symbol") is not None
                and (
                    saved_pen is None
                    or saved_pen.style() is Qt.PenStyle.NoPen
                )
            )
            if point_only:
                # Ratio observations are intentionally point-only. Paper mode may
                # enlarge markers for legibility, but must never create a line.
                # Interactive tablet colors may be muted; print capture uses the
                # persisted curve color and restores the live marker afterward.
                if style is not None:
                    item.setSymbolBrush(pg.mkBrush(style.color))
                item.setSymbolPen(pg.mkPen(None))
                item.setSymbolSize(
                    GAS_SCREEN_POINT_SIZE_PX * float(raster_scale)
                )
                continue
            if style is None:
                # Legacy/imported tracks may rely on the live PlotDataItem pen
                # instead of a persisted CurveStyle. Preserve its exact colour
                # and dash pattern while increasing only the paper line weight.
                if saved_pen is None:
                    continue
                print_pen = QPen(saved_pen)
                print_pen.setWidthF(
                    _print_curve_width(print_pen.widthF(), curve_count)
                )
                item.setPen(print_pen)
                continue
            item.setPen(
                pg.mkPen(
                    style.color,
                    width=_print_curve_width(style.width, curve_count),
                    style=_qt_pen_style(style.line_style),
                )
            )
    return states


def _restore_print_curve_styles(states: list[_CurvePrintState]) -> None:
    for state in reversed(states):
        if state.pen is not None:
            state.item.setPen(state.pen)
        if state.item.opts.get("symbol") is not None:
            state.item.setSymbolSize(state.symbol_size)
            state.item.setSymbolBrush(state.symbol_brush)
            state.item.setSymbolPen(state.symbol_pen)


def _activate_layout_tree(widget: QWidget) -> None:
    """Synchronously settle a hidden print clone after an off-screen resize."""

    widgets = (widget, *widget.findChildren(QWidget))
    for current in widgets:
        layout = current.layout()
        if layout is None:
            continue
        layout.invalidate()
        layout.activate()
    # QWidget.render also delivers pending layout requests. Settle those before
    # measuring/cropping the legend, otherwise its last row leaks into graph pages.
    QCoreApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
    for current in widgets:
        layout = current.layout()
        if layout is not None:
            layout.activate()


class TabletPrintError(RuntimeError):
    pass


class TabletRasterBudgetError(ValueError):
    """The requested sheet would exceed the supported raster resource budget."""


def _raster_budget_error(language: AppLanguage) -> TabletRasterBudgetError:
    return TabletRasterBudgetError({
        AppLanguage.RU: "Размер растров печати превышает безопасный предел; выберите меньший лист или меньший DPI",
        AppLanguage.KK: "Баспа растрларының өлшемі қауіпсіз шектен асты; кішірек парақты немесе төменірек DPI таңдаңыз",
        AppLanguage.EN: "Print raster size exceeds the safe limit; choose smaller media or lower DPI",
    }[language])


def _validate_raster_budget(sizes: tuple[tuple[int, int], ...], language: AppLanguage) -> None:
    if (any(max(width, height) > _MAX_TABLET_RASTER_SIDE for width, height in sizes)
            or sum(width * height for width, height in sizes) > _MAX_TABLET_RASTER_PIXELS):
        raise _raster_budget_error(language)


def _settled_print_header_height(rendered: tuple[RenderedTrack, ...]) -> int:
    """Return the exact pixel row where every synchronized plot body starts."""

    plot_tops = tuple(int(item.widget.plot.geometry().top()) for item in rendered)
    if not plot_tops or min(plot_tops) <= 0:
        raise TabletPrintError("Печатная шапка колонок не получила допустимую геометрию")
    # A dense track can settle its minimum header height later than a sparse
    # one. Crop below the deepest measured boundary so no parameter row is
    # mistaken for graph pixels on continuation pages.
    return max(plot_tops)


@dataclass(frozen=True, slots=True)
class TabletDepthRasterSamples:
    """Actual ViewBox coordinates in a captured column's raster pixel space.

    The axis values are supplied by the caller. No depth unit, physical
    scale, visibility or device calibration is inferred from these samples.
    """

    track_index: int
    track_id: str
    samples: tuple[tuple[float, float], ...]


def _sample_depth_raster(
    item: RenderedTrack,
    track_index: int,
    values: tuple[float, ...],
    raster_scale: float,
) -> TabletDepthRasterSamples:
    plot = item.widget.plot
    box = plot.getViewBox()
    x_min, x_max = box.viewRange()[0]
    x = float(x_min) + (float(x_max) - float(x_min)) / 2.0
    # mapFromScene returns integer viewport coordinates. Use its floating
    # transform instead, then add the viewport origin in the captured widget.
    transform = plot.viewportTransform()
    origin = plot.viewport().mapTo(item.widget, QPoint(0, 0))
    measured = []
    for value in values:
        scene_point = box.mapViewToScene(QPointF(x, value))
        viewport_point = transform.map(scene_point)
        y = (float(origin.y()) + viewport_point.y()) * raster_scale
        if not isfinite(y):
            raise TabletPrintError("Non-finite captured depth coordinate")
        measured.append((value, y))
    return TabletDepthRasterSamples(
        track_index, item.definition.track_id, tuple(measured),
    )


@dataclass(frozen=True, slots=True)
class TabletPrintSnapshot:
    # None marks a column outside the captured horizontal continuation.
    # The complete layout remains authoritative for offsets and ruler alignment.
    pixmaps: tuple[QImage | QPixmap | None, ...]
    layout: AdaptiveColumnLayout
    content_height: int
    header_height: int
    raster_scale: float = 1.0
    vertical_ruler_layout: VerticalRulerLayout | None = None
    vertical_ruler_ticks_by_track: tuple[
        tuple[str, tuple[VerticalRulerTick, ...]], ...
    ] = ()
    depth_raster_samples: tuple[TabletDepthRasterSamples, ...] = ()

    def __post_init__(self) -> None:
        if not self.pixmaps or len(self.pixmaps) != len(self.layout.widths):
            raise ValueError("Некорректный снимок печатной формы")
        if not any(raster is not None for raster in self.pixmaps):
            raise ValueError("Print snapshot contains no captured columns")
        if self.content_height <= 0:
            raise ValueError("Высота печатной формы должна быть положительной")
        if not 0 < self.header_height < self.content_height:
            raise ValueError("Высота повторяемой шапки колонок некорректна")
        if not 1.0 <= self.raster_scale <= 8.0:
            raise ValueError("Некорректный масштаб печатного снимка")


def _intersecting_columns(
    layout: AdaptiveColumnLayout,
    continuation: PrintContinuationSlice | None,
) -> tuple[bool, ...]:
    """Use the full source layout, including spacing and overlap, without refitting."""
    if continuation is None:
        return (True,) * len(layout.widths)
    left, right = continuation.source_left_px, continuation.source_right_px
    source_x = 0.0
    result: list[bool] = []
    for width in layout.widths:
        track_right = source_x + width
        result.append(min(right, track_right) > max(left, source_x))
        source_x = track_right + layout.spacing
    return tuple(result)


def _require_snapshot_coverage(
    snapshot: TabletPrintSnapshot,
    continuation: PrintContinuationSlice | None,
) -> None:
    required = _intersecting_columns(snapshot.layout, continuation)
    if not any(required) or any(
        needed and raster is None
        for needed, raster in zip(required, snapshot.pixmaps, strict=True)
    ):
        raise TabletPrintError("Print snapshot does not cover the requested continuation")


def _required_raster(raster: QImage | QPixmap | None) -> QImage | QPixmap:
    if raster is None:
        raise TabletPrintError("Requested print column was not captured")
    return raster


def tablet_header_gap_height(content_height: int) -> int:
    """Return the logical gap used around an optional repeated track header."""

    return max(1, round(max(1, int(content_height)) * _HEADER_GAP_FRACTION))


def tablet_print_layout_height(
    content_height: int,
    header_height: int,
    *,
    show_column_header: bool,
    repeat_column_header_at_bottom: bool,
) -> int:
    """Return source height represented by one complete printed page."""

    body_height = max(1, int(content_height) - int(header_height))
    header_count = int(bool(show_column_header)) + int(
        bool(repeat_column_header_at_bottom)
    )
    gap_count = header_count if repeat_column_header_at_bottom else 0
    return (
        body_height
        + header_count * int(header_height)
        + gap_count * tablet_header_gap_height(content_height)
    )


def maximum_tablet_body_height_with_repeated_header(
    available_height: int,
    header_height: int,
    *,
    show_column_header: bool,
) -> int:
    """Return the largest graph body that fits beside a repeated header.

    ``available_height`` is expressed in the canonical logical pixels that fit
    on the physical page at the document-wide horizontal scale.  The gap is a
    function of the resulting snapshot height, therefore a small binary search
    keeps this calculation identical to the renderer instead of approximating
    it with a fixed percentage.
    """

    available = int(available_height)
    header = int(header_height)
    if available <= 0:
        raise ValueError("Доступная высота печатной формы должна быть положительной")
    if header <= 0:
        raise ValueError("Высота повторяемой шапки должна быть положительной")

    low = 0
    high = available
    while low < high:
        candidate = (low + high + 1) // 2
        total = tablet_print_layout_height(
            header + candidate,
            header,
            show_column_header=show_column_header,
            repeat_column_header_at_bottom=True,
        )
        if total <= available:
            low = candidate
        else:
            high = candidate - 1
    return low


def capture_tablet_print_snapshot(
    tablet: TabletView,
    *,
    page_aspect_ratio: float,
    fit_columns: bool = True,
    raster_scale: float = 1.0,
    included_track_ids: tuple[str, ...] | None = None,
    included_value_annotation_ids: tuple[str, ...] | None = None,
    grid_print_overrides: Mapping[str, bool] | None = None,
    show_column_header: bool = True,
    repeat_column_header_at_bottom: bool = False,
    target_content_height: int | None = None,
    layout_content_height: int | None = None,
    fixed_fit_layout_body_height: int | None = None,
    continuation: PrintContinuationSlice | None = None,
    depth_sample_values: tuple[float, ...] = (),
    max_visible_height: int | None = None,
    legend_rows: tuple[int, int] | None = None,
    target_graph_body_height: int | None = None,
) -> TabletPrintSnapshot:
    """Settle all selected tracks, then rasterize only the requested paper strip.

    A full capture remains the default. A continuation uses the original
    column layout, never a re-fit of the smaller subset. Rulers and shared
    header heights are computed from the entire selected form.
    """
    if continuation is not None and fit_columns:
        raise TabletPrintError("Horizontal continuation requires original column widths")

    if (
        isinstance(raster_scale, bool)
        or not isinstance(raster_scale, (int, float))
        or not isfinite(raster_scale)
        or not 1.0 <= raster_scale <= 8.0
    ):
        raise TabletPrintError("Масштаб печатного renderer должен быть от 1 до 8")
    if target_content_height is not None and (
        isinstance(target_content_height, bool)
        or not isinstance(target_content_height, int)
        or target_content_height <= 0
    ):
        raise TabletPrintError("Автоматическая высота печатной формы должна быть положительной")
    if layout_content_height is not None and (
        isinstance(layout_content_height, bool)
        or not isinstance(layout_content_height, int)
        or layout_content_height <= 0
    ):
        raise TabletPrintError("Высота эталонной компоновки должна быть положительной")

    if fixed_fit_layout_body_height is not None and (
        isinstance(fixed_fit_layout_body_height, bool)
        or not isinstance(fixed_fit_layout_body_height, int)
        or fixed_fit_layout_body_height <= 0
        or legend_rows is None
    ):
        raise TabletPrintError("Invalid fixed Fit layout body height")

    if max_visible_height is not None and (
        isinstance(max_visible_height, bool)
        or not isinstance(max_visible_height, int)
        or max_visible_height <= 0
        or fit_columns
        or target_content_height is None
        or repeat_column_header_at_bottom
    ):
        raise TabletPrintError("Invalid physical viewport height limit")

    if target_graph_body_height is not None and (
        isinstance(target_graph_body_height, bool)
        or not isinstance(target_graph_body_height, int)
        or target_graph_body_height <= 0
        or show_column_header
        or legend_rows != (0, 0)
        or (fit_columns and fixed_fit_layout_body_height is None)
    ):
        raise TabletPrintError("Invalid headerless graph height")
    if depth_sample_values and (
        len(depth_sample_values) < 3
        or any(not isfinite(value) for value in depth_sample_values)
        or any(a >= b for a, b in zip(depth_sample_values, depth_sample_values[1:]))
    ):
        raise TabletPrintError("Depth samples require at least three increasing finite values")

    rendered = tablet.printable_tracks()
    if included_track_ids is not None:
        included = frozenset(included_track_ids)
        rendered = tuple(item for item in rendered if item.definition.track_id in included)
    if not rendered:
        raise TabletPrintError("На планшете нет видимых колонок для печати")
    if legend_rows is not None:
        start, end = legend_rows
        row_count = max(item.widget.print_curve_header_row_count for item in rendered)
        if (
            (fit_columns and fixed_fit_layout_body_height is None)
            or repeat_column_header_at_bottom
            or not 0 <= start <= end <= row_count
            or (start == end and target_graph_body_height is None)
            or (start != end and (not show_column_header or depth_sample_values))
        ):
            raise TabletPrintError("Invalid print legend row slice")

    definitions = [item.definition for item in rendered]
    original_widths = [item.widget.width() for item in rendered]
    original_header_heights = [
        item.widget.synchronized_header_heights for item in rendered
    ]
    original_tablet_size = tablet.size()
    original_print_height: int | None = None
    print_height_overridden = False
    pixmaps: list[QImage | QPixmap | None] = []
    depth_samples: list[TabletDepthRasterSamples] = []
    curve_style_states: list[_CurvePrintState] = []
    grid_states: list[tuple[TabletGridOverlay, bool, bool]] = []
    layout: AdaptiveColumnLayout | None = None
    content_height = 1
    header_height = 0
    annotation_print_enabled = False
    print_ruler_layout: VerticalRulerLayout | None = None
    print_ruler_ticks_by_track: tuple[
        tuple[str, tuple[VerticalRulerTick, ...]], ...
    ] = ()

    try:
        tablet.set_annotation_print_mode(
            True,
            included_value_ids=(
                frozenset(included_value_annotation_ids)
                if included_value_annotation_ids is not None else None
            ),
        )
        annotation_print_enabled = True
        for item in rendered:
            if legend_rows is None:
                item.widget.set_print_mode(True)
            else:
                item.widget.set_print_mode(True, legend_rows=legend_rows)
        curve_style_states = _activate_print_curve_styles(
            rendered,
            raster_scale=float(raster_scale),
        )
        print_title_band = max(
            item.widget.natural_title_header_height for item in rendered
        )
        print_header_band = max(
            item.widget.natural_curve_header_height for item in rendered
        )
        for item in rendered:
            item.widget.set_synchronized_title_header_height(print_title_band)
            item.widget.set_synchronized_header_height(print_header_band)
        _activate_layout_tree(tablet)
        tablet.refresh_shared_vertical_rulers()

        content_height = max(item.widget.height() for item in rendered)
        if content_height <= 0:
            raise TabletPrintError("Печатная форма не имеет допустимой высоты")
        # Crop at the actual plot boundary. A semantic sum can drift from the
        # settled Qt geometry on a short final page and include graph pixels in
        # the repeated lower header.
        header_height = _settled_print_header_height(rendered)

        requested_body_height: int | None = target_graph_body_height
        if requested_body_height is None and target_content_height is not None:
            # Preserve the graph body requested by pagination. Adaptive print
            # widths can wrap titles and increase the final header after this
            # initial measurement; settle the viewport as final header + body.
            requested_body_height = max(
                1,
                int(target_content_height) - header_height,
            )

        canonical_layout_height = max(1, int(layout_content_height or content_height))

        def build_layout(measured_header_height: int) -> AdaptiveColumnLayout:
            if not fit_columns:
                return original_column_layout(definitions)
            canonical_body_height = (
                fixed_fit_layout_body_height
                if fixed_fit_layout_body_height is not None
                else max(1, canonical_layout_height - measured_header_height)
            )
            return adaptive_column_layout(
                definitions,
                page_aspect_ratio=page_aspect_ratio,
                content_height=canonical_body_height,
            )

        layout = build_layout(header_height)
        for item in rendered:
            overlay = TabletGridRenderer.overlay_for(item.widget.plot)
            if overlay is not None:
                grid_states.append(
                    (overlay, overlay.print_mode, overlay.print_suppressed)
                )
                overlay.set_print_mode(True)
                print_grid = (
                    grid_print_overrides.get(
                        item.definition.track_id,
                        item.definition.grid_print,
                    )
                    if grid_print_overrides is not None
                    else item.definition.grid_print
                )
                overlay.set_print_suppressed(not print_grid)

        for _attempt in range(6):
            # A Fit aspect can produce extreme logical widths before the
            # widget geometry settles. Reject an unencodable width early.
            if any(round(width * raster_scale) > _MAX_TABLET_RASTER_SIDE
                   for width, required in zip(layout.widths, _intersecting_columns(layout, continuation), strict=True)
                   if required):
                raise _raster_budget_error(tablet.print_language)
            for item, width in zip(rendered, layout.widths, strict=True):
                item.widget.set_track_width(width)
            _activate_layout_tree(tablet)

            # Width fitting can change both wrapped track titles and curve
            # header controls. Remeasure and synchronize both bands before
            # deciding the hidden viewport height.
            print_title_band = max(
                item.widget.natural_title_header_height for item in rendered
            )
            print_header_band = max(
                item.widget.natural_curve_header_height for item in rendered
            )
            for item in rendered:
                item.widget.set_synchronized_title_header_height(print_title_band)
                item.widget.set_synchronized_header_height(print_header_band)
            _activate_layout_tree(tablet)
            tablet.refresh_shared_vertical_rulers()

            measured_header_height = _settled_print_header_height(rendered)
            current_height = max(item.widget.height() for item in rendered)
            desired_height = current_height
            if requested_body_height is not None:
                desired_height = measured_header_height + requested_body_height
            elif current_height <= measured_header_height:
                desired_height = measured_header_height + 1

            # Actual-size pages must fit the physical graph band after the
            # real legend has settled, not just the planner's estimate.
            height_limit = None
            if max_visible_height is not None:
                height_limit = max_visible_height + (
                    0 if show_column_header else measured_header_height
                )
                if height_limit <= measured_header_height + 1:
                    raise TabletPrintError(
                        "Печатная шапка не оставляет места для графика; "
                        "выберите больший лист или Fit"
                    )
                # Reserve one logical pixel for layout and raster rounding.
                desired_height = min(desired_height, height_limit - 1)

            delta = desired_height - current_height
            if target_graph_body_height is not None and fixed_fit_layout_body_height is not None:
                # Headerless slices are rendered directly from each track.
                # The outer clone keeps a 240 px minimum for normal pages;
                # that minimum must not inflate a short final depth interval.
                previous_print_height = tablet.set_print_track_height_override(desired_height)
                if not print_height_overridden:
                    original_print_height = previous_print_height
                    print_height_overridden = True
                _activate_layout_tree(tablet)
                tablet.refresh_shared_vertical_rulers()
            elif abs(delta) > 1 or (
                height_limit is not None and current_height > height_limit - 1
            ):
                tablet.resize(
                    max(1, tablet.width()),
                    max(1, tablet.height() + delta),
                )
                _activate_layout_tree(tablet)
                tablet.refresh_shared_vertical_rulers()

            content_height = max(item.widget.height() for item in rendered)
            if content_height <= measured_header_height:
                tablet.resize(
                    max(1, tablet.width()),
                    max(
                        1,
                        tablet.height()
                        + measured_header_height
                        + 1
                        - content_height,
                    ),
                )
                _activate_layout_tree(tablet)
                tablet.refresh_shared_vertical_rulers()
                content_height = max(item.widget.height() for item in rendered)

            next_layout = build_layout(measured_header_height)
            header_height = measured_header_height
            height_is_stable = (
                requested_body_height is None
                or abs(content_height - desired_height) <= 1
            ) and (height_limit is None or content_height < height_limit)
            if next_layout == layout and height_is_stable:
                break
            layout = next_layout

        content_height = max(item.widget.height() for item in rendered)
        if (
            fixed_fit_layout_body_height is not None and target_graph_body_height is not None
            and abs(content_height - header_height - target_graph_body_height) > 1
        ):
            raise TabletPrintError("Headerless Fit graph cannot retain the planned body height")
        if not 0 < header_height < content_height:
            raise TabletPrintError(
                "После адаптации печатной формы шапка не оставляет места для графика"
            )

        print_ruler_layout = tablet.refresh_shared_vertical_rulers()
        print_ruler_ticks_by_track = tuple(
            (
                item.definition.track_id,
                axis.resolved_ticks,
            )
            for item in rendered
            if isinstance(
                axis := item.widget.plot.getAxis("left"),
                TabletVerticalAxisItem,
            )
        )

        required_columns = _intersecting_columns(layout, continuation)
        if not any(required_columns):
            raise TabletPrintError("Requested continuation contains no selected tracks")
        pixel_height = max(1, round(content_height * raster_scale))
        pixel_widths = tuple(max(1, round(width * raster_scale)) for width in layout.widths)
        # Validate the entire required sheet before allocating even its first
        # column. Uncaptured continuation columns do not consume this budget.
        _validate_raster_budget(tuple(
            (width, pixel_height)
            for width, required in zip(pixel_widths, required_columns, strict=True) if required
        ), tablet.print_language)
        for track_index, (item, pixel_width, required) in enumerate(zip(
            rendered, pixel_widths, required_columns, strict=True,
        )):
            if not required:
                # No QImage allocation, QWidget.render or annotation paint for
                # tracks completely outside this sheet's source window.
                pixmaps.append(None)
                continue
            # Every track uses one canonical height, so the repeated-header crop
            # cannot include graph pixels from a differently sized column.
            pixel_size = QSize(pixel_width, pixel_height)
            image = QImage(
                pixel_size,
                QImage.Format.Format_ARGB32_Premultiplied,
            )
            if image.isNull():
                raise TabletPrintError(
                    "Не удалось выделить память для печати колонки "
                    f"{item.definition.title} ({pixel_size.width()}×"
                    f"{pixel_size.height()} px)"
                )
            image.fill(Qt.GlobalColor.white)
            painter = QPainter(image)
            if not painter.isActive():
                raise TabletPrintError(
                    f"Не удалось начать отрисовку колонки: {item.definition.title}"
                )
            try:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                painter.scale(raster_scale, raster_scale)
                item.widget.render(painter, QPoint())
                tablet.paint_annotations_for_track(item.definition.track_id, painter)
            finally:
                if painter.isActive():
                    painter.end()
            pixmaps.append(image)
            if depth_sample_values:
                depth_samples.append(_sample_depth_raster(
                    item, track_index, depth_sample_values, float(raster_scale),
                ))
        # Rendering polishes child widgets and can settle a larger header than
        # the pre-capture layout reported. Crop using the actual captured state.
        header_height = _settled_print_header_height(rendered)
        if requested_body_height == 1:
            # Exclude the widget's bottom frame from the one-pixel safety body.
            content_height = header_height + 1
            pixel_height = round(content_height * raster_scale)
            pixmaps = [
                image.copy(0, 0, image.width(), pixel_height) if image is not None else None
                for image in pixmaps
            ]
        if max_visible_height is not None:
            hidden_height = 0 if show_column_header else header_height
            if any(
                image is not None
                and image.height() / raster_scale - hidden_height > max_visible_height
                for image in pixmaps
            ):
                raise TabletPrintError(
                    "Печатная форма превышает доступную высоту листа; "
                    "выберите больший лист или Fit"
                )
    finally:
        _restore_print_curve_styles(curve_style_states)
        for overlay, print_mode, print_suppressed in reversed(grid_states):
            overlay.set_print_mode(print_mode)
            overlay.set_print_suppressed(print_suppressed)
        if annotation_print_enabled:
            tablet.set_annotation_print_mode(False)
        for item, width, header_heights in zip(
            rendered,
            original_widths,
            original_header_heights,
            strict=True,
        ):
            title_height, curve_header_height = header_heights
            item.widget.set_print_mode(False)
            item.widget.set_track_width(width)
            item.widget.set_synchronized_title_header_height(title_height)
            item.widget.set_synchronized_header_height(curve_header_height)
        if print_height_overridden:
            tablet.set_print_track_height_override(original_print_height)
        if tablet.size() != original_tablet_size:
            tablet.resize(original_tablet_size)
        _activate_layout_tree(tablet)
        tablet.refresh_shared_vertical_rulers()

    if layout is None:
        raise TabletPrintError("Не удалось рассчитать компоновку печатной формы")
    return TabletPrintSnapshot(
        tuple(pixmaps),
        layout,
        content_height,
        header_height,
        float(raster_scale),
        print_ruler_layout,
        print_ruler_ticks_by_track,
        tuple(depth_samples),
    )


def _draw_snapshot_raster(
    painter: QPainter,
    target: QRectF,
    raster: QImage | QPixmap,
    source: QRectF,
) -> None:
    """Draw CPU-backed captures while retaining legacy QPixmap compatibility."""

    if isinstance(raster, QImage):
        painter.drawImage(target, raster, source)
    else:
        painter.drawPixmap(target, raster, source)


@dataclass(frozen=True, slots=True)
class TabletRasterPlacement:
    """Evidence of a submitted raster draw, not a calibrated depth scale.

    Rectangles are copied from the actual drawImage/drawPixmap arguments.
    The source rectangle is in raster coordinates; the target and page clip
    are in painter coordinates. The device transform is captured at draw time.
    This does not prove the source depth mapping or physical device calibration.
    """

    track_index: int
    source_rect: QRectF
    target_rect: QRectF
    page_clip_rect: QRectF
    device_transform: QTransform


def physical_depth_samples_from_placement(
    evidence: TabletDepthRasterSamples,
    placement: TabletRasterPlacement,
    *,
    device_dpi_y: float,
) -> tuple[tuple[float, float], ...]:
    """Map captured depth ordinates to submitted device millimetres.

    The caller supplies DPI in the same device-pixel space as deviceTransform.
    Only vertical coverage of the recorded source and page clip is certified;
    this is neither a printer calibration nor a check of other painter clips.
    """
    if evidence.track_index != placement.track_index:
        raise TabletPrintError("Depth evidence and raster placement track differ")
    if (
        isinstance(device_dpi_y, bool)
        or not isfinite(device_dpi_y)
        or device_dpi_y <= 0.0
    ):
        raise TabletPrintError("Device DPI must be finite and positive")
    source = placement.source_rect
    target = placement.target_rect
    clip = placement.page_clip_rect
    for rect in (source, target, clip):
        if not rect.isValid() or not all(
            isfinite(value) for value in (
                rect.left(), rect.top(), rect.right(), rect.bottom(),
            )
        ):
            raise TabletPrintError("Invalid depth placement rectangle")
    transform = placement.device_transform
    if (
        not transform.isAffine()
        or transform.m12() != 0.0
        or transform.m21() != 0.0
        or transform.m33() != 1.0
        or not all(isfinite(value) for value in (
            transform.m11(), transform.m22(), transform.dx(), transform.dy(),
        ))
        or transform.m11() <= 0.0
        or transform.m22() <= 0.0
    ):
        raise TabletPrintError("Depth evidence requires a positive axis-aligned device transform")
    if min(target.right(), clip.right()) <= max(target.left(), clip.left()):
        raise TabletPrintError("Depth placement lies outside the page clip")
    if len(evidence.samples) < 3:
        raise TabletPrintError("Depth evidence requires at least three samples")
    result: list[tuple[float, float]] = []
    for depth, source_y in evidence.samples:
        if not isfinite(depth) or not isfinite(source_y):
            raise TabletPrintError("Non-finite depth evidence")
        if not source.top() <= source_y <= source.bottom():
            raise TabletPrintError("Depth sample lies outside the source crop")
        fraction = (source_y - source.top()) / source.height()
        target_y = target.top() + fraction * target.height()
        if not clip.top() <= target_y <= clip.bottom():
            raise TabletPrintError("Depth sample lies outside the page clip")
        device_y = transform.map(QPointF(target.left(), target_y)).y()
        millimetres = device_y / device_dpi_y * 25.4
        if not isfinite(millimetres):
            raise TabletPrintError("Non-finite physical depth coordinate")
        if result and (depth <= result[-1][0] or millimetres <= result[-1][1]):
            raise TabletPrintError("Physical depth samples must increase")
        result.append((depth, millimetres))
    return tuple(result)


def _raster_placement(
    painter: QPainter,
    track_index: int,
    source: QRectF,
    target: QRectF,
    page: QRectF,
) -> TabletRasterPlacement:
    return TabletRasterPlacement(
        track_index,
        QRectF(source),
        QRectF(target),
        QRectF(page),
        QTransform(painter.deviceTransform()),
    )


def paint_tablet_snapshot(
    painter: QPainter,
    page: QRectF,
    snapshot: TabletPrintSnapshot,
    *,
    scale_mode: PrintScaleMode = PrintScaleMode.FIT,
    continuation: PrintContinuationSlice | None = None,
    fill_height: bool = False,
    show_column_header: bool = True,
    on_raster_placement: Callable[[TabletRasterPlacement], None] | None = None,
) -> None:
    if page.width() <= 0 or page.height() <= 0:
        raise TabletPrintError("Устройство печати не предоставило допустимую область страницы")

    _require_snapshot_coverage(
        snapshot, continuation if scale_mode is PrintScaleMode.ACTUAL_SIZE else None,
    )
    source_top = 0.0 if show_column_header else float(snapshot.header_height)
    logical_content_height = max(1.0, snapshot.content_height - source_top)

    if scale_mode is PrintScaleMode.FIT:
        horizontal_scale = page.width() / snapshot.layout.total_width
        vertical_scale = page.height() / logical_content_height
        scale = horizontal_scale
        rendered_width = snapshot.layout.total_width * scale
        rendered_height = logical_content_height * scale
        if rendered_height > page.height() + 2.0:
            # Runtime layout drift must not abort the whole PDF; keep one bounded
            # uniform fallback so every column remains visible on the page.
            scale = min(horizontal_scale, vertical_scale)
            rendered_width = snapshot.layout.total_width * scale
            rendered_height = logical_content_height * scale
        x = page.left() + (page.width() - rendered_width) / 2.0
        y = page.top()
        if fill_height and rendered_height < page.height():
            y += (page.height() - rendered_height) / 2.0

        painter.save()
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.fillRect(page, Qt.GlobalColor.white)
            painter.setClipRect(page)
            for track_index, (pixmap, logical_width) in enumerate(zip(
                snapshot.pixmaps, snapshot.layout.widths, strict=True
            )):
                pixmap = _required_raster(pixmap)
                source_height = max(
                    1.0,
                    pixmap.height() - source_top * snapshot.raster_scale,
                )
                target = QRectF(
                    x,
                    y,
                    logical_width * scale,
                    (source_height / snapshot.raster_scale) * scale,
                )
                source = QRectF(
                    0.0,
                    source_top * snapshot.raster_scale,
                    float(pixmap.width()),
                    source_height,
                )
                _draw_snapshot_raster(painter, target, pixmap, source)
                if on_raster_placement is not None:
                    on_raster_placement(_raster_placement(
                        painter, track_index, source, target, page,
                    ))
                x += (logical_width + snapshot.layout.spacing) * scale
        finally:
            painter.restore()
        return

    device = painter.device()
    dpi = max(1, device.logicalDpiX()) if device is not None else REFERENCE_PRINT_DPI
    scale = dpi / REFERENCE_PRINT_DPI
    left = continuation.source_left_px if continuation is not None else 0.0
    right = (
        continuation.source_right_px
        if continuation is not None
        else float(snapshot.layout.total_width)
    )
    if right <= left:
        raise TabletPrintError("Некорректная страница продолжения")
    rendered_height = logical_content_height * scale
    # Keep horizontal sheets aligned at the top of the planned graph band.
    # Centering made a short body jump vertically between continuation sheets.
    target_top = page.top() if continuation is not None and continuation.total > 1 else (
        page.top() + (page.height() - rendered_height) / 2.0
    )

    painter.save()
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.fillRect(page, Qt.GlobalColor.white)
        painter.setClipRect(page)
        source_x = 0.0
        for track_index, (pixmap, logical_width) in enumerate(zip(
            snapshot.pixmaps, snapshot.layout.widths, strict=True
        )):
            track_left = source_x
            track_right = track_left + logical_width
            visible_left = max(left, track_left)
            visible_right = min(right, track_right)
            if visible_right > visible_left:
                pixmap = _required_raster(pixmap)
                source_left = (visible_left - track_left) * snapshot.raster_scale
                source_width = (visible_right - visible_left) * snapshot.raster_scale
                source_height = max(
                    1.0,
                    pixmap.height() - source_top * snapshot.raster_scale,
                )
                target = QRectF(
                    page.left() + (visible_left - left) * scale,
                    target_top,
                    (visible_right - visible_left) * scale,
                    (source_height / snapshot.raster_scale) * scale,
                )
                source = QRectF(
                    source_left,
                    source_top * snapshot.raster_scale,
                    source_width,
                    source_height,
                )
                _draw_snapshot_raster(painter, target, pixmap, source)
                if on_raster_placement is not None:
                    on_raster_placement(_raster_placement(
                        painter, track_index, source, target, page,
                    ))
            source_x = track_right + snapshot.layout.spacing
    finally:
        painter.restore()


def paint_tablet_header_repeat(
    painter: QPainter,
    page: QRectF,
    snapshot: TabletPrintSnapshot,
    *,
    scale_mode: PrintScaleMode = PrintScaleMode.FIT,
    continuation: PrintContinuationSlice | None = None,
    fit_width: bool = False,
) -> None:
    """Repeat the captured track/curve header without duplicating graph data."""

    if page.width() <= 0 or page.height() <= 0:
        raise TabletPrintError("Область нижней шапки колонок имеет неверный размер")

    _require_snapshot_coverage(
        snapshot, continuation if scale_mode is PrintScaleMode.ACTUAL_SIZE else None,
    )
    painter.save()
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.fillRect(page, Qt.GlobalColor.white)
        painter.setClipRect(page)
        if scale_mode is PrintScaleMode.FIT:
            horizontal_scale = page.width() / snapshot.layout.total_width
            vertical_scale = page.height() / snapshot.header_height
            scale = horizontal_scale if fit_width else min(horizontal_scale, vertical_scale)
            rendered_width = snapshot.layout.total_width * scale
            rendered_height = snapshot.header_height * scale
            if fit_width and rendered_height > page.height() + 2.0:
                raise TabletPrintError(
                    "Шапка колонок не помещается на отдельной странице при "
                    "масштабе полной ширины"
                )
            x = page.left() + (page.width() - rendered_width) / 2.0
            y = page.top() + (page.height() - rendered_height) / 2.0
            for pixmap, logical_width in zip(
                snapshot.pixmaps, snapshot.layout.widths, strict=True
            ):
                pixmap = _required_raster(pixmap)
                source = QRectF(
                    0.0,
                    0.0,
                    float(pixmap.width()),
                    snapshot.header_height * snapshot.raster_scale,
                )
                target = QRectF(
                    x,
                    y,
                    logical_width * scale,
                    rendered_height,
                )
                _draw_snapshot_raster(painter, target, pixmap, source)
                x += (logical_width + snapshot.layout.spacing) * scale
            painter.drawLine(
                QPoint(round(page.left()), round(y)),
                QPoint(round(page.right()), round(y)),
            )
            painter.drawLine(
                QPoint(round(page.left()), round(y + rendered_height)),
                QPoint(round(page.right()), round(y + rendered_height)),
            )
            return

        device = painter.device()
        dpi = max(1, device.logicalDpiX()) if device is not None else REFERENCE_PRINT_DPI
        scale = dpi / REFERENCE_PRINT_DPI
        left = continuation.source_left_px if continuation is not None else 0.0
        right = (
            continuation.source_right_px
            if continuation is not None
            else float(snapshot.layout.total_width)
        )
        rendered_height = snapshot.header_height * scale
        # At actual size we cannot shrink the legend without changing its
        # physical column widths. Reject overflow before drawing any raster.
        if rendered_height > page.height() + 1e-6:
            raise TabletPrintError(
                "Шапка колонок не помещается на листе при масштабе 100%; "
                "выберите больший лист или Fit"
            )
        target_top = page.top() + (page.height() - rendered_height) / 2.0
        source_x = 0.0
        for pixmap, logical_width in zip(
            snapshot.pixmaps, snapshot.layout.widths, strict=True
        ):
            track_left = source_x
            track_right = track_left + logical_width
            visible_left = max(left, track_left)
            visible_right = min(right, track_right)
            if visible_right > visible_left:
                pixmap = _required_raster(pixmap)
                source = QRectF(
                    (visible_left - track_left) * snapshot.raster_scale,
                    0.0,
                    (visible_right - visible_left) * snapshot.raster_scale,
                    snapshot.header_height * snapshot.raster_scale,
                )
                target = QRectF(
                    page.left() + (visible_left - left) * scale,
                    target_top,
                    (visible_right - visible_left) * scale,
                    rendered_height,
                )
                _draw_snapshot_raster(painter, target, pixmap, source)
            source_x = track_right + snapshot.layout.spacing
        painter.drawLine(
            QPoint(round(page.left()), round(target_top)),
            QPoint(round(page.right()), round(target_top)),
        )
        painter.drawLine(
            QPoint(round(page.left()), round(target_top + rendered_height)),
            QPoint(round(page.right()), round(target_top + rendered_height)),
        )
    finally:
        painter.restore()
