from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from math import floor, isfinite

from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from geoworkbench.printing.print_layout import (
    REFERENCE_PRINT_DPI,
    PrintContinuationSlice,
    PrintScaleMode,
)
from geoworkbench.printing.tablet_print import (
    TabletPrintError,
    TabletPrintSnapshot,
    TabletRasterBudgetError,
    TabletRasterPlacement,
    physical_depth_samples_from_placement,
    capture_tablet_print_snapshot,
    paint_tablet_header_repeat,
    paint_tablet_snapshot,
    tablet_header_gap_height,
    tablet_print_layout_height,
)
from geoworkbench.tablet.tablet_view import TabletView


class PageRenderError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class PageDepthCoordinates:
    track_index: int
    track_id: str
    samples_mm: tuple[tuple[float, float], ...]


@dataclass(frozen=True, slots=True)
class PageDepthCoordinateProbe:
    """Opt-in measurement, not a scale setting or printer calibration.

    The caller establishes the active depth axis, units, sample values and DPI
    in the actual device-pixel coordinate system. Results are emitted only
    after all captured graph columns have been mapped successfully.
    """

    values: tuple[float, ...]
    device_dpi_y: float
    receive: Callable[[tuple[PageDepthCoordinates, ...]], None]

    def __post_init__(self) -> None:
        if (
            len(self.values) < 3
            or any(not isfinite(v) for v in self.values)
            or any(a >= b for a, b in zip(self.values, self.values[1:]))
        ):
            raise ValueError("Depth probe requires three increasing finite values")
        if (
            isinstance(self.device_dpi_y, bool)
            or not isfinite(self.device_dpi_y)
            or self.device_dpi_y <= 0.0
        ):
            raise ValueError("Depth probe requires positive finite device DPI")
        if not callable(self.receive):
            raise ValueError("Depth probe requires a receiver")


def _emit_depth_coordinates(
    probe: PageDepthCoordinateProbe,
    snapshot: TabletPrintSnapshot,
    placements: list[TabletRasterPlacement],
) -> None:
    captured = {
        index for index, raster in enumerate(snapshot.pixmaps) if raster is not None
    }
    by_track = {item.track_index: item for item in snapshot.depth_raster_samples}
    drawn = {item.track_index: item for item in placements}
    if (
        not captured
        or set(by_track) != captured
        or set(drawn) != captured
        or len(by_track) != len(snapshot.depth_raster_samples)
        or len(drawn) != len(placements)
    ):
        raise TabletPrintError("Incomplete or duplicate depth evidence for captured graph columns")
    results = []
    for index in sorted(captured):
        evidence = by_track[index]
        if tuple(value for value, _ in evidence.samples) != probe.values:
            raise TabletPrintError("Captured depth values differ from the requested probe")
        samples = physical_depth_samples_from_placement(
            evidence, drawn[index], device_dpi_y=probe.device_dpi_y,
        )
        results.append(PageDepthCoordinates(index, evidence.track_id, samples))
    probe.receive(tuple(results))


_MIN_HIGH_QUALITY_RASTER_SCALE = 2.5


def _tablet_raster_scale(requested_scale: float, *, high_quality: bool) -> float:
    if not high_quality:
        return 1.0
    return min(4.0, max(_MIN_HIGH_QUALITY_RASTER_SCALE, float(requested_scale)))


def _print_page_aspect_ratio(painter: QPainter, content_rect: QRectF) -> float:
    """Return a page-stable aspect ratio for adaptive tablet column widths."""

    device = painter.device()
    if device is not None:
        width = float(device.width())
        height = float(device.height())
        if width > 0.0 and height > 0.0:
            return width / height
    return content_rect.width() / content_rect.height()


def paint_widget_page(
    widget: QWidget,
    painter: QPainter,
    content_rect: QRectF,
    *,
    fit_form_columns: bool = True,
    scale_mode: PrintScaleMode = PrintScaleMode.FIT,
    continuation: PrintContinuationSlice | None = None,
    high_quality: bool = True,
    show_column_header: bool = True,
    repeat_column_header_at_bottom: bool = False,
    column_header_only: bool = False,
    column_header_rows: tuple[int, int] | None = None,
    headerless_graph_body_height: int | None = None,
    included_track_ids: tuple[str, ...] | None = None,
    included_value_annotation_ids: tuple[str, ...] | None = None,
    grid_print_overrides: tuple[tuple[str, bool], ...] = (),
    target_content_height: int | None = None,
    layout_content_height: int | None = None,
    fixed_fit_layout_body_height: int | None = None,
    page_aspect_ratio: float | None = None,
    depth_probe: PageDepthCoordinateProbe | None = None,
) -> None:
    """Render a chart/tablet into one deterministic paper continuation."""

    width = widget.width()
    height = widget.height()
    if width <= 0 or height <= 0:
        raise PageRenderError("Визуализация не имеет допустимого размера")
    if content_rect.width() <= 0 or content_rect.height() <= 0:
        raise PageRenderError("Устройство печати не предоставило допустимую область страницы")

    if column_header_rows is not None and not column_header_only:
        raise PageRenderError("Legend row slices require a header-only page")
    if fixed_fit_layout_body_height is not None and scale_mode is not PrintScaleMode.FIT:
        raise PageRenderError("Fixed Fit layout requires Fit scale mode")
    if depth_probe is not None and (
        column_header_only or not isinstance(widget, TabletView) or not widget.printable_tracks()
    ):
        raise PageRenderError("Depth probe requires a tablet graph page")

    painter.save()
    try:
        if high_quality:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.fillRect(content_rect, Qt.GlobalColor.white)
        if isinstance(widget, TabletView) and widget.printable_tracks():
            effective_height = target_content_height or height
            requested_scale = content_rect.height() / max(1, effective_height)
            raster_scale = _tablet_raster_scale(
                requested_scale,
                high_quality=high_quality,
            )
            try:
                max_visible_height = None
                if (
                    scale_mode is PrintScaleMode.ACTUAL_SIZE
                    and target_content_height is not None
                    and not column_header_only
                    and not repeat_column_header_at_bottom
                ):
                    device = painter.device()
                    dpi = max(1, device.logicalDpiX()) if device is not None else REFERENCE_PRINT_DPI
                    max_visible_height = floor(content_rect.height() * REFERENCE_PRINT_DPI / dpi)
                    if max_visible_height <= 0:
                        raise TabletPrintError("Устройство печати не оставляет места для графика")
                placements: list[TabletRasterPlacement] = []
                observe = placements.append if depth_probe is not None else None
                snapshot = capture_tablet_print_snapshot(
                    widget,
                    page_aspect_ratio=(
                        page_aspect_ratio
                        if page_aspect_ratio is not None
                        else _print_page_aspect_ratio(painter, content_rect)
                    ),
                    fit_columns=(fit_form_columns if scale_mode is PrintScaleMode.FIT else False),
                    raster_scale=raster_scale,
                    included_track_ids=included_track_ids,
                    included_value_annotation_ids=included_value_annotation_ids,
                    grid_print_overrides=dict(grid_print_overrides),
                    show_column_header=(show_column_header or column_header_only),
                    repeat_column_header_at_bottom=(
                        repeat_column_header_at_bottom and not column_header_only
                    ),
                    target_content_height=1 if column_header_rows is not None else target_content_height,
                    max_visible_height=max_visible_height,
                    legend_rows=(0, 0) if headerless_graph_body_height is not None else column_header_rows,
                    target_graph_body_height=headerless_graph_body_height,
                    layout_content_height=layout_content_height,
                    fixed_fit_layout_body_height=fixed_fit_layout_body_height,
                    depth_sample_values=depth_probe.values if depth_probe is not None else (),
                    continuation=(
                        continuation if scale_mode is PrintScaleMode.ACTUAL_SIZE else None
                    ),
                )
                if column_header_only:
                    paint_tablet_header_repeat(
                        painter,
                        content_rect,
                        snapshot,
                        scale_mode=scale_mode,
                        continuation=continuation,
                        fit_width=True,
                    )
                elif repeat_column_header_at_bottom:
                    _paint_tablet_with_repeated_header(
                        painter,
                        content_rect,
                        snapshot,
                        scale_mode=scale_mode,
                        continuation=continuation,
                        show_column_header=show_column_header,
                        on_raster_placement=observe,
                    )
                else:
                    paint_tablet_snapshot(
                        painter,
                        content_rect,
                        snapshot,
                        scale_mode=scale_mode,
                        continuation=continuation,
                        fill_height=False,
                        show_column_header=show_column_header,
                        on_raster_placement=observe,
                    )
                if depth_probe is not None:
                    _emit_depth_coordinates(depth_probe, snapshot, placements)
            except TabletPrintError as exc:
                raise PageRenderError(str(exc)) from exc
            return

        if scale_mode is PrintScaleMode.FIT:
            scale = min(content_rect.width() / width, content_rect.height() / height)
            painter.translate(
                content_rect.left() + (content_rect.width() - width * scale) / 2.0,
                content_rect.top() + (content_rect.height() - height * scale) / 2.0,
            )
            painter.scale(scale, scale)
            widget.render(painter, QPoint())
            return

        device = painter.device()
        dpi = max(1, device.logicalDpiX()) if device is not None else REFERENCE_PRINT_DPI
        scale = dpi / REFERENCE_PRINT_DPI
        left = continuation.source_left_px if continuation is not None else 0.0
        rendered_height = height * scale
        top = content_rect.top() + max(0.0, (content_rect.height() - rendered_height) / 2.0)
        painter.setClipRect(content_rect)
        painter.translate(content_rect.left() - left * scale, top)
        painter.scale(scale, scale)
        widget.render(painter, QPoint())
    except Exception as exc:
        if isinstance(exc, (PageRenderError, TabletRasterBudgetError)):
            raise
        detail = str(exc).strip()
        cause = type(exc).__name__ + (f": {detail}" if detail else "")
        raise PageRenderError(
            f"Не удалось отрисовать визуализацию: {cause}"
        ) from exc
    finally:
        painter.restore()


def _paint_tablet_with_repeated_header(
    painter: QPainter,
    content_rect: QRectF,
    snapshot: TabletPrintSnapshot,
    *,
    scale_mode: PrintScaleMode,
    continuation: PrintContinuationSlice | None,
    show_column_header: bool,
    on_raster_placement: Callable[[TabletRasterPlacement], None] | None = None,
) -> None:
    """Paint body and optional header copies with one common geometric scale."""

    body_height = max(1.0, float(snapshot.content_height - snapshot.header_height))
    gap_height = float(tablet_header_gap_height(snapshot.content_height))
    logical_total_height = float(
        tablet_print_layout_height(
            snapshot.content_height,
            snapshot.header_height,
            show_column_header=show_column_header,
            repeat_column_header_at_bottom=True,
        )
    )

    if scale_mode is PrintScaleMode.FIT:
        scale = content_rect.width() / snapshot.layout.total_width
        rendered_width = snapshot.layout.total_width * scale
        rendered_height = logical_total_height * scale
        if rendered_height > content_rect.height() + 2.0:
            raise TabletPrintError(
                "Нижняя шапка не помещается при едином масштабе формы. "
                "Включите автоматический интервал страницы или уменьшите "
                "ручной интервал."
            )
        x = content_rect.left()
        # Keep the final graph and its repeated legend together. A partial
        # depth/time interval deliberately remains short to preserve the same
        # engineering scale as the preceding pages.
        y = content_rect.top()
        region_width = rendered_width
    else:
        device = painter.device()
        dpi = max(1, device.logicalDpiX()) if device is not None else REFERENCE_PRINT_DPI
        scale = dpi / REFERENCE_PRINT_DPI
        rendered_height = logical_total_height * scale
        if rendered_height > content_rect.height() + 1e-6:
            raise TabletPrintError(
                "График и повторная шапка не помещаются на листе при масштабе 100%; "
                "выберите больший лист или Fit"
            )
        x = content_rect.left()
        y = content_rect.top() + max(0.0, (content_rect.height() - rendered_height) / 2.0)
        region_width = content_rect.width()

    header_target_height = snapshot.header_height * scale
    body_target_height = body_height * scale
    gap_target_height = gap_height * scale

    top_header: QRectF | None = None
    if show_column_header:
        top_header = QRectF(x, y, region_width, header_target_height)
        y = top_header.bottom() + gap_target_height

    body = QRectF(x, y, region_width, body_target_height)
    repeated_header_top = body.bottom() + gap_target_height
    repeated_header = QRectF(
        x,
        repeated_header_top,
        region_width,
        header_target_height,
    )

    if top_header is not None:
        paint_tablet_header_repeat(
            painter,
            top_header,
            snapshot,
            scale_mode=scale_mode,
            continuation=continuation,
        )
    paint_tablet_snapshot(
        painter,
        body,
        snapshot,
        scale_mode=scale_mode,
        continuation=continuation,
        fill_height=False,
        show_column_header=False,
        on_raster_placement=on_raster_placement,
    )
    paint_tablet_header_repeat(
        painter,
        repeated_header,
        snapshot,
        scale_mode=scale_mode,
        continuation=continuation,
    )
