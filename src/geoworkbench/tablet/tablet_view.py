from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from html import escape
from enum import StrEnum
import re
from time import perf_counter
from typing import cast

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, QPointF, QRect, QRectF, Qt, Signal, QTimer
from PySide6.QtGui import (
    QAction,
    QColor,
    QCursor,
    QKeyEvent,
    QFont,
    QFontMetrics,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QBrush,
    QPixmap,
    QTextCharFormat,
    QTextCursor,
    QTextOption,
    QWheelEvent,
)
from shiboken6 import isValid as shiboken_is_valid
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QInputDialog,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QScrollBar,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QMenu,
)

from geoworkbench.domain.models import (
    CanvasObject,
    CurveData,
    CuttingsSample,
    Dataset,
    DatasetIndex,
    DepthDomain,
    IndexRole,
    IndexType,
    LithologyInterval,
    StratigraphyInterval,
    WellInterpretation,
)
from geoworkbench.domain.localized_content import localized_text
from geoworkbench.domain.text_presentation import pyqtgraph_angle_from_qt, text_angle
from geoworkbench.data.number_format import format_decimal_number
from geoworkbench.project.lithotype_catalog_controller import CatalogLithotype
from geoworkbench.project.stratigraphy_controller import (
    stratigraphy_rank_order,
    stratigraphy_text_anchor,
    stratigraphy_text_angle,
    stratigraphy_text_position_fraction,
)
from geoworkbench.printing.lba_visuals import (
    normalized_lba_intensity,
    resolve_lba_type_style,
)
from geoworkbench.printing.image_asset_rendering import image_asset_pixmap
from geoworkbench.printing.image_assets import ImageAsset
from geoworkbench.printing.rock_description_appendix import (
    RockDescriptionEntry, collect_rock_description_entries,
)
from geoworkbench.printing.rock_description_presentation import (
    ROCK_DESCRIPTION_COLOR, rock_description_font, rock_description_plain_text,
    rock_description_is_rich_text, rock_description_tooltip,
)
from geoworkbench.project.annotation_schema import (
    AnnotationAnchor,
    AnnotationKind,
    AnnotationRecord,
    annotation_from_canvas,
    is_annotation_object,
)
from geoworkbench.services.curve_editing import (
    DrawPoint, editable_source, interpolate_drawn_curve, stroke_sample_indices,
)
from geoworkbench.services.application_logging import log_event, log_exception
from geoworkbench.services.interval_overlap_index import IntervalOverlapIndex
from geoworkbench.services.lba_standard import lba_color_code
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.services.gis_reference_calibration import (
    CalibratedGisProfile, CalibratedGisProfileRow, validate_gis_reference_calibration,
)
from geoworkbench.ui.gis_reference_profile_track import GisReferenceProfileTrack
from geoworkbench.services.gis_vsh_profile import GisVshProfile, LINEAR_VSH_METHOD_ID
from geoworkbench.services.gis_archie_profile import ArchieProfile, ArchieProfileRow
from geoworkbench.services.gis_archie_handoff import ArchieTabletSourceSeal
from geoworkbench.services.curve_point_presentation import (
    uses_curve_point_presentation,
)
from geoworkbench.services.gas_curve_presentation import (
    GAS_SCREEN_POINT_SIZE_PX,
    gas_scatter_point_budget,
)
from geoworkbench.services.geology_labels import (
    localized_lithotype_name,
    localized_rock_text,
)
from geoworkbench.forms.templates import localized_factory_label
from geoworkbench.services.parameter_labels import localized_curve_name
from geoworkbench.services.process_metrics import process_memory_snapshot
from geoworkbench.services.time_display import (
    elapsed_to_seconds,
    format_datetime_at_row,
    format_datetime_axis_tick,
    format_duration_compact,
    format_elapsed_time,
    format_time_curve_at_row,
    format_unix_seconds,
)
from geoworkbench.ui.oriented_text_label import OrientedTextLabel
from geoworkbench.visualization.owned_plot_widget import OwnedPlotWidget
from geoworkbench.visualization.tablet_plot_item import TabletPlotItem
from geoworkbench.tablet.curve_scaling import (
    automatic_curve_range,
    normalize_curve_values,
    normalize_curve_values_for_plot,
)
from geoworkbench.tablet.axis_selection import (
    dataset_has_absolute_calendar_time,
    resolve_vertical_axis,
)
from geoworkbench.tablet.camera import (
    DEPTH_VIEW_SPAN_PRESETS,
    recommended_initial_range,
)
from geoworkbench.tablet.curve_pencil_state import (
    CurvePencilMode,
    CurvePencilPoint,
    CurvePencilState,
)
from geoworkbench.tablet.layout_mutations import TabletLayoutMutationController
from geoworkbench.tablet.navigation_coordinator import (
    NavigationCommand,
    TabletNavigationCoordinator,
)
from geoworkbench.tablet.geometry_cache import (
    CurveGeometryCache,
    CurveGeometryKey,
    GeometryCacheStats,
    is_gas_curve_id,
)
from geoworkbench.calculations.curve_continuity import (
    build_segment_connect_mask,
)
from geoworkbench.tablet.grid_renderer import (
    EngineeringGridAxisItem,
    GridSettings,
    TabletGridRenderer,
)


from geoworkbench.tablet.vertical_ruler import (
    VerticalRulerKind,
    VerticalRulerLayout,
    VerticalRulerMode,
    VerticalRulerTick,
    VerticalRulerTrackSettings,
    build_vertical_ruler_layout,
    vertical_ruler_presentation,
    visible_vertical_ruler_ticks,
)
from geoworkbench.tablet.grid_geometry import (
    DEFAULT_DEPTH_GRID_MAJOR_STEP,
    GridLine,
    normalized_grid_lines,
)
from geoworkbench.tablet.header_geometry import (
    CURVE_HEADER_BOTTOM_CLEARANCE,
    CURVE_HEADER_MAX_VISIBLE_ROWS,
    CURVE_HEADER_PRINT_ROW_HEIGHT,
    CURVE_HEADER_ROW_HEIGHT,
    align_curve_header_band_height,
    curve_header_content_height,
    curve_header_overflows,
    curve_header_viewport_height,
    compact_curve_header_rows,
    tablet_compact_screen,
)
from geoworkbench.tablet.screen_style import (
    muted_screen_curve_color,
    professional_curve_color,
    screen_curve_width,
)
from geoworkbench.tablet.curve_scale import format_scale_value, scale_value_at_fraction
from geoworkbench.tablet.sampling import snap_viewport_to_axis_samples
from geoworkbench.tablet.render_invalidation import (
    DirtyReason,
    DirtyRenderStats,
    TrackDirtyRegistry,
)
from geoworkbench.tablet.render_state import TabletRenderState
from geoworkbench.tablet.static_layer_cache import (
    StaticLayerCache,
    StaticLayerCacheStats,
    StaticLayerKey,
)
from geoworkbench.tablet.overlay_layers import (
    OverlayItem,
    OverlayLayerKind,
    OverlayLayerManager,
    OverlayLayerStats,
)
from geoworkbench.tablet.interval_interaction import (
    IntervalDragResult,
    IntervalEditMode,
    choose_resize_edge,
    normalize_drag_range,
    resize_interval_range,
    snap_depth_to_samples,
)
from geoworkbench.tablet.interval_editing_state import (
    IntervalEditingState,
    IntervalGesture,
)
from geoworkbench.tablet.lithology_graphics import DeviceTiledRectItem
from geoworkbench.tablet.lithology_patterns import lithology_brush
from geoworkbench.tablet.lithology_labels import lithology_label_is_visible
from geoworkbench.tablet.models import (
    CurveLineStyle,
    CurveStyle,
    TabletLayout,
    TrackDefinition,
    TrackKind,
    XScale,
    minimum_track_width,
)
from geoworkbench.tablet.relative_gas import (
    build_relative_gas_stack,
    is_relative_gas_track,
)
from geoworkbench.tablet.resize import TrackResizeGesture
from geoworkbench.tablet.track_geometry import (
    effective_track_width,
    horizontal_track_extent,
)
from geoworkbench.tablet.annotation_graphics import (
    TabletAnnotationItem,
    TabletAnnotationOverlay,
)
from geoworkbench.tablet.annotation_tool import (
    AnnotationGeometryChange,
    AnnotationInteractionHandler,
)
from geoworkbench.tablet.interaction_router import (
    InputEventKind,
    InteractionResponse,
    PointerButton,
    TabletInputEvent,
    TabletInteractionRouter,
)
from geoworkbench.tablet.track_edit_tool import TrackEditInteractionHandler
from geoworkbench.tablet.track_lifecycle import TrackLifecycleCoordinator
from geoworkbench.tablet.edit_mode_coordinator import TabletEditModeCoordinator
from geoworkbench.tablet.interaction_watchdog import TabletInteractionWatchdog
from geoworkbench.tablet.selection_interaction import (
    CallbackCommand,
    CommandStack,
    HitResult,
    InterpretationSelectionState,
    SelectableKind,
    SelectionManager,
    SelectionRef,
    SelectionSnapshot,
    TrackHeaderDrag,
    choose_best_hit,
)


_DESCRIPTION_HTML_ROLE = 0x4752
_DESCRIPTION_WORD_WRAP_ROLE = 0x4753
_CALCIMETRY_SEGMENT_WIDTH_ROLE = 0x4754
_ROCK_DESCRIPTION_TEXT_ROLE = 0x4755
_DESCRIPTION_MAX_FONT_POINTS = 10.0
_DESCRIPTION_MIN_FONT_POINTS = 5.5
_DESCRIPTION_VERTICAL_PADDING_PIXELS = 4.0


def _apply_description_font_size(
    item: pg.TextItem, point_size: float
) -> tuple[float, float]:
    document = item.textItem.document()
    cursor = QTextCursor(document)
    cursor.select(QTextCursor.SelectionType.Document)
    char_format = QTextCharFormat()
    char_format.setFontPointSize(float(point_size))
    cursor.mergeCharFormat(char_format)
    item.updateTextPos()
    bounds = item.textItem.boundingRect()
    return float(bounds.width()), float(bounds.height())


def _description_alignment_css(item: pg.TextItem) -> str:
    alignment = item.textItem.document().firstBlock().blockFormat().alignment()
    if alignment & Qt.AlignmentFlag.AlignRight:
        return "right"
    if alignment & Qt.AlignmentFlag.AlignHCenter:
        return "center"
    return "left"


def _fit_interval_description_text(
    item: pg.TextItem,
    *,
    width_pixels: float,
    height_pixels: float,
) -> bool:
    """Fit one rich description inside a screen-space interval rectangle."""

    raw_html = item.data(_DESCRIPTION_HTML_ROLE)
    if not isinstance(raw_html, str) or not raw_html.strip():
        return False
    available_width = max(20.0, float(width_pixels))
    available_height = max(
        0.0,
        float(height_pixels) - _DESCRIPTION_VERTICAL_PADDING_PIXELS,
    )
    if available_height < 8.0:
        return False

    item.setHtml(raw_html)
    document = item.textItem.document()
    wrap_value = item.data(_DESCRIPTION_WORD_WRAP_ROLE)
    word_wrap = wrap_value if isinstance(wrap_value, bool) else True

    def configure_document() -> None:
        current_document = item.textItem.document()
        option = current_document.defaultTextOption()
        option.setWrapMode(
            QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere
            if word_wrap
            else QTextOption.WrapMode.NoWrap
        )
        current_document.setDefaultTextOption(option)
        current_document.setDocumentMargin(1.0)
        current_document.setTextWidth(available_width if word_wrap else -1.0)
        item.updateTextPos()

    def fits(point_size: float) -> bool:
        width, height = _apply_description_font_size(item, point_size)
        return height <= available_height and (word_wrap or width <= available_width)

    configure_document()
    plain_text = document.toPlainText().strip()
    alignment = _description_alignment_css(item)

    point_size = _DESCRIPTION_MAX_FONT_POINTS
    while point_size >= _DESCRIPTION_MIN_FONT_POINTS:
        if fits(point_size):
            return True
        point_size -= 0.5

    if not plain_text:
        return False

    def set_shortened(character_count: int) -> bool:
        shortened = plain_text[:character_count].rstrip()
        if character_count < len(plain_text):
            shortened += "…"
        body = escape(shortened).replace("\n", "<br/>")
        item.setHtml(
            f'<div style="color:#202020; margin:0; padding:1px; '
            f'text-align:{alignment};">{body}</div>'
        )
        configure_document()
        return fits(_DESCRIPTION_MIN_FONT_POINTS)

    low, high = 1, len(plain_text)
    best = 0
    while low <= high:
        middle = (low + high) // 2
        if set_shortened(middle):
            best = middle
            low = middle + 1
        else:
            high = middle - 1
    if best <= 0:
        return False
    set_shortened(best)
    return True


def _set_uniform_rock_description_text(
    item: pg.TextItem, text: str, width_pixels: float, *, font: QFont | None = None,
) -> None:
    """Apply one font and ordinary paragraph style, independently of source HTML."""
    item.setText(text, color=ROCK_DESCRIPTION_COLOR)
    item.setFont(font if font is not None else rock_description_font(text))
    document = item.textItem.document()
    option = document.defaultTextOption()
    option.setAlignment(Qt.AlignmentFlag.AlignLeft)
    word_wrap = item.data(_DESCRIPTION_WORD_WRAP_ROLE) is not False
    option.setWrapMode(
        QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere
        if word_wrap else QTextOption.WrapMode.NoWrap
    )
    document.setDefaultTextOption(option)
    document.setDocumentMargin(1.0)
    document.setTextWidth(width_pixels if word_wrap else -1.0)
    item.updateTextPos()


def _fit_uniform_rock_description_text(
    item: pg.TextItem, *, width_pixels: float, height_pixels: float,
) -> bool:
    """Elide at fixed 9 pt; never squeeze a description to a smaller font."""
    full_text = item.data(_ROCK_DESCRIPTION_TEXT_ROLE)
    if not isinstance(full_text, str) or not full_text:
        return False
    width = float(width_pixels)
    height = float(height_pixels) - _DESCRIPTION_VERTICAL_PADDING_PIXELS
    if width <= 4.0 or height <= 0.0:
        return False

    # Reuse the same full-source font stack during all fit attempts. A
    # truncated string must not select a different primary font.
    font = rock_description_font(full_text)

    def fits(candidate: str) -> bool:
        _set_uniform_rock_description_text(item, candidate, width, font=font)
        bounds = item.textItem.boundingRect()
        return bounds.width() <= width + 0.01 and bounds.height() <= height + 0.01

    if fits(full_text):
        return True
    low, high, best = 1, len(full_text) - 1, 0
    while low <= high:
        middle = (low + high) // 2
        if fits(full_text[:middle].rstrip() + "…"):
            best = middle
            low = middle + 1
        else:
            high = middle - 1
    return best > 0 and fits(full_text[:best].rstrip() + "…")


def _qt_object_is_alive(target: object | None) -> bool:
    """Return False for wrappers whose underlying Qt C++ object was deleted.

    PySide keeps a Python wrapper alive for a short time after Qt destroys the
    corresponding C++ object.  Any method call on that wrapper raises
    ``RuntimeError: Internal C++ object already deleted``.  Cleanup paths must
    therefore validate every event-filter target before touching it.
    """

    if target is None:
        return False
    try:
        return bool(shiboken_is_valid(target))
    except (RuntimeError, TypeError):
        return False


def _safe_remove_event_filter(target: object | None, owner: QObject) -> bool:
    """Best-effort event-filter removal used by idempotent tablet teardown."""

    if not _qt_object_is_alive(target):
        return False
    try:
        cast(QObject, target).removeEventFilter(owner)
    except (RuntimeError, TypeError):
        return False
    return True


def _safe_delete_later(target: object | None) -> bool:
    """Schedule a live QObject for deletion and ignore an already-dead wrapper."""

    if not _qt_object_is_alive(target):
        return False
    try:
        cast(QObject, target).deleteLater()
    except (RuntimeError, TypeError):
        return False
    return True


def _clear_passive_tablet_layout(layout: QHBoxLayout) -> None:
    """Release passive captions and placeholders before building replacements.

    QLayout.removeWidget keeps ownership of its QWidgetItem in Qt; takeAt
    transfers that item to Python. In the normal widget path avoid retaining a
    detached item, hide its widget immediately and finish only that label's
    deferred deletion. Interactive tracks have their own disposal path.
    """
    while layout.count():
        item = layout.itemAt(0)
        if item is None:
            break
        widget = item.widget()
        del item
        if widget is None:
            # These two layouts normally contain only widgets. Dispose any
            # spacer item without transferring ownership to a long-lived local.
            layout.takeAt(0)
            continue
        layout.removeWidget(widget)
        widget.hide()
        if _safe_delete_later(widget) and isinstance(widget, QLabel):
            # Group headers and empty-state labels have no editor callbacks.
            # Never pump unrelated events or synchronously delete an active
            # interactive widget that might be the current signal sender.
            QCoreApplication.sendPostedEvents(widget, QEvent.Type.DeferredDelete)


CURVE_HEADER_EDITOR_HEIGHT = CURVE_HEADER_ROW_HEIGHT
CURVE_HEADER_LABEL_HEIGHT = CURVE_HEADER_EDITOR_HEIGHT
SCREEN_PLOT_MINIMUM_HEIGHT = 240
TIME_VIEW_SPAN_PRESETS_SECONDS: tuple[float, ...] = (
    60.0,
    5 * 60.0,
    15 * 60.0,
    30 * 60.0,
    60 * 60.0,
    2 * 60 * 60.0,
    6 * 60 * 60.0,
    12 * 60 * 60.0,
    24 * 60 * 60.0,
    7 * 24 * 60 * 60.0,
)


class GeologicalInputMode(StrEnum):
    """Explicit geological editing tool selected from the main toolbar."""

    SELECT = "select"
    LITHOLOGY = "lithology"
    SAMPLE = "sample"
    STRATIGRAPHY = "stratigraphy"
    DESCRIPTION = "description"
    EDIT = "edit"


@dataclass(frozen=True, slots=True)
class CurveRenderKey:
    """Raw viewport geometry plus the display transform applied to it."""

    geometry: CurveGeometryKey
    scale: XScale
    minimum: float
    maximum: float


class TabletPrintVariantError(ValueError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class TabletPrintDensitySample:
    track_id: str
    track_height: int
    plot_height: float
    start: float
    end: float


@dataclass(slots=True)
class RenderedTrack:
    definition: TrackDefinition
    widget: TabletTrackWidget
    plot: pg.PlotWidget | None = None
    legend_labels: tuple[str, ...] = ()
    curve_items: dict[str, pg.PlotDataItem] | None = None
    annotation_items: dict[str, TabletAnnotationItem] | None = None
    lithology_items: dict[str, pg.BarGraphItem] | None = None
    lithology_label_items: dict[str, pg.TextItem] | None = None
    lithology_description_items: dict[str, pg.TextItem] | None = None
    cuttings_items: dict[str, tuple[pg.BarGraphItem, ...]] | None = None
    analysis_items: dict[str, tuple[object, ...]] | None = None
    stratigraphy_items: dict[str, tuple[object, ...]] | None = None
    interpretation_items: dict[str, tuple[object, ...]] | None = None
    interpretation_lanes: dict[str, int] | None = None
    cursor_line: pg.InfiniteLine | None = None
    cursor_label: pg.TextItem | None = None
    interpretation_preview: pg.BarGraphItem | None = None
    lithology_preview: pg.BarGraphItem | None = None
    sample_preview: pg.BarGraphItem | None = None
    stratigraphy_preview: pg.BarGraphItem | None = None
    selection_highlight: pg.BarGraphItem | None = None
    curve_render_keys: dict[str, CurveRenderKey] | None = None
    relative_fill_items: dict[str, pg.FillBetweenItem] | None = None
    relative_baseline_item: pg.PlotDataItem | None = None
    curve_pencil_preview: pg.PlotDataItem | None = None
    curve_pencil_badge: QLabel | None = None
    curve_pencil_readout: QLabel | None = None
    analysis_region: pg.LinearRegionItem | None = None
    description_frames: dict[str, DeviceTiledRectItem] | None = None


@dataclass(frozen=True, slots=True)
class _QtPointerPayload:
    plot: pg.PlotWidget | None
    event: QMouseEvent | QKeyEvent


_CurvePencilPoint = CurvePencilPoint

@dataclass(slots=True)
class _LithologyGesture:
    track_id: str
    start_depth: float
    current_depth: float


@dataclass(slots=True)
class _SampleGesture:
    track_id: str
    start_depth: float
    current_depth: float


@dataclass(slots=True)
class _StratigraphyGesture:
    track_id: str
    start_depth: float
    current_depth: float


@dataclass(slots=True)
class _AnalysisIntervalGesture:
    track_id: str
    start_value: float
    current_value: float


_IntervalGesture = IntervalGesture

def curve_legend_label(curve: CurveData) -> str:
    mnemonic = curve.metadata.original_mnemonic
    unit = (curve.metadata.unit or "").strip()
    return f"{mnemonic} [{unit}]" if unit else mnemonic


@dataclass(frozen=True, slots=True)
class VerticalAxisDescriptor:
    index_id: str
    label: str
    unit: str
    role: IndexRole
    index_type: IndexType

    @property
    def is_datetime(self) -> bool:
        return self.index_type is IndexType.DATETIME

    @property
    def is_time(self) -> bool:
        return self.role is IndexRole.TIME


class TabletVerticalAxisItem(EngineeringGridAxisItem):
    """PyQtGraph adapter for one tablet-wide vertical-ruler layout.

    Tick values are never calculated by an individual axis. ``TabletView``
    resolves one immutable layout for the current depth/time window and every
    track receives either that full sequence or a configured subset of it.
    """

    def __init__(self, descriptor: VerticalAxisDescriptor) -> None:
        super().__init__("left")
        self.descriptor = descriptor
        self._shared_layout: VerticalRulerLayout | None = None
        self._resolved_ticks: tuple[VerticalRulerTick, ...] = ()

    @property
    def shared_layout(self) -> VerticalRulerLayout | None:
        return self._shared_layout

    @property
    def resolved_ticks(self) -> tuple[VerticalRulerTick, ...]:
        return self._resolved_ticks

    def tickStrings(self, values, scale, spacing):  # type: ignore[override]
        if not (self.descriptor.is_datetime or self.descriptor.is_time):
            return super().tickStrings(values, scale, spacing)

        scaled_spacing = abs(float(spacing) * float(scale))
        labels: list[str] = []
        for value in values:
            numeric = float(value) * float(scale)
            if not np.isfinite(numeric):
                labels.append("")
            elif self.descriptor.is_datetime:
                labels.append(format_datetime_axis_tick(numeric, scaled_spacing))
            else:
                labels.append(format_elapsed_time(numeric, self.descriptor.unit))
        return labels

    def clear_shared_layout(self) -> None:
        self._shared_layout = None
        self._resolved_ticks = ()
        self.setTicks(None)

    def apply_shared_layout(
        self,
        layout: VerticalRulerLayout,
        settings: VerticalRulerTrackSettings,
        *,
        show_labels: bool,
        axis_width: int,
        tick_length: int,
    ) -> None:
        self._shared_layout = layout
        visible_ticks = visible_vertical_ruler_ticks(layout, settings)
        self._resolved_ticks = tuple(
            VerticalRulerTick(
                value=tick.value,
                major=tick.major,
                label=tick.label if show_labels else "",
                major_index=tick.major_index,
                minor_index=tick.minor_index,
            )
            for tick in visible_ticks
        )
        major_ticks = [
            (tick.value, tick.label)
            for tick in self._resolved_ticks
            if tick.major
        ]
        minor_ticks = [
            (tick.value, "")
            for tick in self._resolved_ticks
            if not tick.major
        ]
        levels: list[list[tuple[float, str]]] = [major_ticks]
        if minor_ticks:
            levels.append(minor_ticks)
        self.setTicks(levels)
        self.setStyle(
            autoExpandTextSpace=False,
            tickTextWidth=max(1, int(axis_width) - 6),
            tickLength=int(tick_length),
            hideOverlappingLabels=True,
            maxTickLevel=1,
        )
        self.setWidth(max(1, int(axis_width)))

class CurveHeaderLabel(QLabel):
    clicked = Signal(str)
    double_clicked = Signal(str)
    context_requested = Signal(str, QPoint)

    def __init__(
        self,
        mnemonic: str,
        text: str,
        curve_color: str,
        text_color: str = "#0f172a",
        line_color: str | None = None,
    ) -> None:
        super().__init__(text)
        self.mnemonic = mnemonic
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.setToolTip(f"{text.replace(chr(10), ' · ')} [{mnemonic}]")
        self.setFixedHeight(CURVE_HEADER_LABEL_HEIGHT)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._curve_color = curve_color
        self._text_color = text_color
        self._line_color = line_color or curve_color
        self._selected = False
        self._print_mode = False
        self.set_selected(False)

    def set_print_mode(self, enabled: bool) -> None:
        self._print_mode = bool(enabled)
        self.setFixedHeight(
            CURVE_HEADER_PRINT_ROW_HEIGHT
            if self._print_mode
            else CURVE_HEADER_LABEL_HEIGHT
        )
        self.set_selected(self._selected)

    def set_selected(self, selected: bool) -> None:
        self._selected = bool(selected)
        background = "#dbeafe" if selected else "#ffffff"
        border = "#2563eb" if selected else "#e2e8f0"
        font_size = 10 if self._print_mode else 9
        horizontal_padding = 5 if self._print_mode else 3
        vertical_padding = 2 if self._print_mode else 1
        border_width = 6 if self._print_mode else 5
        self.setStyleSheet(
            f"QLabel {{ background: {background}; color: {self._text_color}; "
            f"border-left: {border_width}px solid {self._curve_color}; "
            f"border-bottom: 2px solid {self._line_color if not selected else border}; "
            f"padding: {vertical_padding}px {horizontal_padding}px; "
            f"font-size: {font_size}px; font-weight: 600; }} "
            "QLabel:hover { background: #eff6ff; }"
        )

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit(self.mnemonic)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.mnemonic)
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton:
            self.context_requested.emit(self.mnemonic, event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)


@dataclass(frozen=True, slots=True)
class CurveHeaderRangeSpec:
    minimum: float
    maximum: float
    unit: str
    scale: XScale
    automatic: bool
    linear_label: str
    logarithmic_label: str
    major_divisions: int
    minor_divisions: int
    settings_tooltip: str
    auto_tooltip: str
    unit_tooltip: str
    scale_tooltip: str
    apply_range_tooltip: str
    invalid_range_message: str


class CurveScaleRuler(QWidget):
    """Compact engineering scale labelled by the actual curve name.

    The former generic ``Scale`` caption duplicated information already shown
    above the ruler and consumed one complete title row in every parameter
    block.  The ruler now owns the curve identity itself, which removes that
    duplicate row while preserving the editable range and engineering ticks.
    """

    def __init__(
        self,
        minimum: float,
        maximum: float,
        scale: XScale,
        major_divisions: int,
        minor_divisions: int,
        line_color: str,
        *,
        unit: str = "",
        curve_caption: str = "",
        linear_label: str = "lin.",
        logarithmic_label: str = "log.",
    ) -> None:
        super().__init__()
        self._minimum = float(minimum)
        self._maximum = float(maximum)
        self._scale = scale
        self._unit = str(unit).strip()
        self._curve_caption = str(curve_caption).strip()
        self._linear_label = str(linear_label).strip() or "lin."
        self._logarithmic_label = str(logarithmic_label).strip() or "log."
        self._major_divisions = max(1, int(major_divisions))
        self._minor_divisions = max(1, int(minor_divisions))
        self._line_color = line_color
        self._print_mode = False
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(28)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_print_mode(self, enabled: bool) -> None:
        self._print_mode = bool(enabled)
        self.setFixedHeight(34 if self._print_mode else 28)
        self.update()

    def set_values(
        self, minimum: float, maximum: float, scale: XScale, unit: str | None = None
    ) -> None:
        self._minimum = float(minimum)
        self._maximum = float(maximum)
        self._scale = scale
        if unit is not None:
            self._unit = str(unit).strip()
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        rect = self.rect().adjusted(1, 1, -1, -1)
        if rect.width() <= 3 or rect.height() <= 3:
            return

        configured = QColor(self._line_color)
        if not configured.isValid():
            configured = QColor("#2563eb")
        # Bright curve colours (yellow, white, pale cyan) disappear on the
        # paper-white header.  Preserve the configured hue but force enough
        # contrast for the ruler itself; curve geometry keeps its exact colour.
        ruler_color = QColor(configured)
        if ruler_color.lightness() > 176:
            ruler_color = ruler_color.darker(185)

        painter.fillRect(rect, QColor("#ffffff"))
        painter.setPen(QPen(QColor("#cbd5e1"), 1.0))
        painter.drawRect(rect)

        caption_font = painter.font()
        caption_font.setPixelSize(10 if self._print_mode else 8)
        caption_font.setBold(True)
        painter.setFont(caption_font)
        painter.setPen(QPen(QColor("#0f172a"), 1.0))
        caption = self._curve_caption
        if self._unit:
            caption += f" · {self._unit}"
        caption = painter.fontMetrics().elidedText(
            caption,
            Qt.TextElideMode.ElideRight,
            max(1, rect.width() - 4),
        )
        painter.drawText(
            rect.left() + 2,
            rect.top(),
            max(1, rect.width() - 4),
            14 if self._print_mode else 9,
            Qt.AlignmentFlag.AlignCenter,
            caption,
        )

        baseline = rect.top() + (14 if self._print_mode else 9)
        # A dark under-stroke guarantees visibility; the configured curve hue
        # remains visible as the thinner foreground stroke.
        painter.setPen(QPen(QColor("#334155"), 3.0))
        painter.drawLine(rect.left() + 1, baseline, rect.right() - 1, baseline)
        painter.setPen(QPen(ruler_color, 1.5))
        painter.drawLine(rect.left() + 1, baseline, rect.right() - 1, baseline)

        value_font = painter.font()
        value_font.setPixelSize(9 if self._print_mode else 8)
        value_font.setBold(True)
        painter.setFont(value_font)
        metrics = painter.fontMetrics()
        text_pen = QPen(QColor("#0f172a"), 1.0)
        tick_pen = QPen(QColor("#334155"), 1.0)
        lines = normalized_grid_lines(self._major_divisions, self._minor_divisions)
        major_lines = [line for line in lines if line.major]

        for line in lines:
            x = rect.left() + round(rect.width() * line.fraction)
            tick = (
                7 if line.major else 4
            ) if self._print_mode else (6 if line.major else 3)
            painter.setPen(tick_pen)
            painter.drawLine(x, baseline, x, baseline + tick)

        # Endpoints are mandatory.  Interior labels are added only when enough
        # horizontal room exists, so narrow tracks never show clipped gibberish.
        labelled: list[GridLine] = []
        if major_lines:
            labelled.extend((major_lines[0], major_lines[-1]))
            if rect.width() >= 92 and len(major_lines) > 2:
                midpoint = min(major_lines[1:-1], key=lambda line: abs(line.fraction - 0.5))
                labelled.append(midpoint)
            if rect.width() >= 190:
                for line in major_lines[1:-1]:
                    if line not in labelled:
                        labelled.append(line)
        labelled = sorted(
            {line.fraction: line for line in labelled}.values(),
            key=lambda line: line.fraction,
        )

        occupied: list[tuple[int, int]] = []
        for line in labelled:
            try:
                value = scale_value_at_fraction(
                    self._minimum, self._maximum, self._scale, line.fraction
                )
            except ValueError:
                continue
            label = format_scale_value(value)
            maximum_label_width = max(14, rect.width() // (3 if rect.width() >= 92 else 2))
            label = metrics.elidedText(label, Qt.TextElideMode.ElideRight, maximum_label_width)
            width = max(1, metrics.horizontalAdvance(label))
            x = rect.left() + round(rect.width() * line.fraction)
            if line.fraction <= 0.0:
                left = rect.left() + 1
            elif line.fraction >= 1.0:
                left = rect.right() - width - 1
            else:
                left = max(rect.left() + 1, min(x - width // 2, rect.right() - width - 1))
            interval = (left, left + width)
            if line.fraction not in (0.0, 1.0) and any(
                interval[0] <= right + (5 if self._print_mode else 3)
                and interval[1] >= left_used - (5 if self._print_mode else 3)
                for left_used, right in occupied
            ):
                continue
            painter.setPen(text_pen)
            painter.drawText(
                left,
                baseline + (7 if self._print_mode else 7),
                width,
                max(1, rect.bottom() - baseline - (6 if self._print_mode else 6)),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                label,
            )
            occupied.append(interval)


class CurveHeaderEditor(QFrame):
    """Responsive per-curve engineering header.

    The working view follows a compact professional log-header layout: editable
    ``minimum — unit — maximum`` and a ruler labelled by the curve name.  Linear
    or logarithmic mode is deliberately absent from the working header and
    remains available only in the full curve-settings dialog, so switching scale
    cannot alter the header geometry or create blank bands in neighbouring tracks.
    """

    clicked = Signal(str)
    double_clicked = Signal(str)
    context_requested = Signal(str, QPoint)
    range_changed = Signal(str, float, float)
    auto_range_requested = Signal(str)
    unit_changed = Signal(str, str)
    scale_changed = Signal(str, str)

    RANGE_COMMIT_DELAY_MS = 220

    def __init__(
        self,
        mnemonic: str,
        title: str,
        curve_color: str,
        text_color: str,
        line_color: str | None,
        spec: CurveHeaderRangeSpec,
    ) -> None:
        super().__init__()
        self.mnemonic = mnemonic
        self._title_text = title
        self._curve_color = curve_color
        self._text_color = text_color
        self._line_color = line_color or curve_color
        self._invalid_range_message = spec.invalid_range_message
        self._scale = spec.scale
        self._disposed = False
        self._loading = True
        self._print_mode = False
        self.setFixedHeight(CURVE_HEADER_EDITOR_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(
            f"{title} · {spec.minimum:g} … {spec.maximum:g} {spec.unit} [{mnemonic}]"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(1, 1, 1, 1)
        root.setSpacing(0)

        # Row 1: compact Schlumberger-style scale endpoints.  The unit lives
        # between both boundaries; every control can shrink, so minimum and
        # maximum remain visible even in the narrowest supported column.
        range_row = QHBoxLayout()
        range_row.setContentsMargins(2, 0, 2, 0)
        range_row.setSpacing(2)
        self.minimum = self._spin(spec.minimum)
        self.maximum = self._spin(spec.maximum)
        self.minimum.setToolTip(spec.apply_range_tooltip)
        self.maximum.setToolTip(spec.apply_range_tooltip)
        range_row.addWidget(self.minimum, 1)
        self.separator = QLabel("—")
        self.separator.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.separator.setFixedWidth(6)
        self.separator.setStyleSheet(
            f"background:transparent; color:{self._line_color}; font-size:8px;"
        )
        range_row.addWidget(self.separator)

        self.unit = QLineEdit(spec.unit)
        self.unit.setMaxLength(40)
        self.unit.setPlaceholderText("—")
        self.unit.setToolTip(spec.unit_tooltip)
        self.unit.setMinimumWidth(16)
        self.unit.setMaximumWidth(56)
        self.unit.setFixedHeight(14)
        self.unit.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.unit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.unit.setStyleSheet(
            "QLineEdit {background:transparent; color:#334155; border:0; "
            "border-bottom:1px solid #94a3b8; padding:0 1px; font-size:8px; "
            "font-weight:600;} QLineEdit:focus {background:#ffffff; "
            "border:1px solid #2563eb;}"
        )
        range_row.addWidget(self.unit, 1)
        range_row.addWidget(self.maximum, 1)
        root.addLayout(range_row)

        # Row 2: the engineering ruler is labelled directly by the parameter
        # name.  Auto-range and settings use a narrow vertical action strip,
        # preserving both commands without recreating the former title row.
        ruler_row = QHBoxLayout()
        ruler_row.setContentsMargins(0, 0, 0, 0)
        ruler_row.setSpacing(0)
        self.ruler = CurveScaleRuler(
            spec.minimum,
            spec.maximum,
            spec.scale,
            spec.major_divisions,
            spec.minor_divisions,
            self._line_color,
            unit=spec.unit,
            curve_caption=title,
            linear_label=spec.linear_label,
            logarithmic_label=spec.logarithmic_label,
        )
        ruler_identity = title + (f" · {spec.unit}" if spec.unit else "")
        self.ruler.setToolTip(
            f"{ruler_identity} [{mnemonic}]\n{spec.scale_tooltip}"
        )
        ruler_row.addWidget(self.ruler, 1)

        self.action_strip = QWidget()
        self.action_strip.setFixedSize(14, 28)
        self.action_strip.setStyleSheet("background:#ffffff;")
        action_layout = QVBoxLayout(self.action_strip)
        action_layout.setContentsMargins(0, 0, 0, 0)
        action_layout.setSpacing(0)

        self.auto_button = QToolButton()
        self.auto_button.setText("A")
        self.auto_button.setAutoRaise(True)
        self.auto_button.setToolTip(spec.auto_tooltip)
        self.auto_button.setFixedSize(14, 14)
        self.auto_button.setStyleSheet("QToolButton {font-size:9px; padding:0;}")
        self.auto_button.clicked.connect(
            lambda: self.auto_range_requested.emit(self.mnemonic)
        )
        action_layout.addWidget(self.auto_button)

        self.settings_button = QToolButton()
        self.settings_button.setText("⚙")
        self.settings_button.setAutoRaise(True)
        self.settings_button.setToolTip(spec.settings_tooltip)
        self.settings_button.setFixedSize(14, 14)
        self.settings_button.clicked.connect(
            lambda: self.double_clicked.emit(self.mnemonic)
        )
        action_layout.addWidget(self.settings_button)
        ruler_row.addWidget(self.action_strip)
        root.addLayout(ruler_row)

        # Range changes are debounced.  This lets the user edit both boundaries
        # without the first field immediately rebuilding the whole header.  Once
        # focus leaves the pair, the curve geometry is updated automatically; no
        # tiny Apply button is required.
        self._last_range_editor: QDoubleSpinBox | None = None
        self._range_commit_timer = QTimer(self)
        self._range_commit_timer.setSingleShot(True)
        self._range_commit_timer.setInterval(self.RANGE_COMMIT_DELAY_MS)
        self._range_commit_timer.timeout.connect(self._commit_range_when_idle)
        self.minimum.valueChanged.connect(self._schedule_range_commit)
        self.maximum.valueChanged.connect(self._schedule_range_commit)
        self.minimum.editingFinished.connect(self._schedule_range_commit)
        self.maximum.editingFinished.connect(self._schedule_range_commit)
        self.minimum.lineEdit().returnPressed.connect(self._commit_range)
        self.maximum.lineEdit().returnPressed.connect(self._commit_range)
        self.unit.editingFinished.connect(self._commit_unit)
        self._loading = False
        self.set_selected(False)

    def set_print_mode(self, enabled: bool) -> None:
        """Render a physically readable engineering header on paper."""

        self._print_mode = bool(enabled)
        self.action_strip.setVisible(not self._print_mode)
        # Paper uses the labelled engineering ruler, not editable screen fields.
        # Hiding the duplicate range row leaves room for the full curve caption.
        for control in (self.minimum, self.maximum, self.unit, self.separator):
            control.setVisible(not self._print_mode)
        row_height = (
            CURVE_HEADER_PRINT_ROW_HEIGHT
            if self._print_mode
            else CURVE_HEADER_EDITOR_HEIGHT
        )
        control_height = 18 if self._print_mode else 14
        font_size = 10 if self._print_mode else 8
        self.setFixedHeight(row_height)
        self.minimum.setFixedHeight(control_height)
        self.maximum.setFixedHeight(control_height)
        self.unit.setFixedHeight(control_height)
        self.separator.setFixedWidth(6 if self._print_mode else 6)
        self.separator.setStyleSheet(
            f"background:transparent; color:{self._line_color}; "
            f"font-size:{font_size}px; font-weight:600;"
        )
        self.unit.setStyleSheet(
            "QLineEdit {background:transparent; color:#334155; border:0; "
            "border-bottom:1px solid #94a3b8; padding:0 1px; "
            f"font-size:{font_size}px; font-weight:600;}} "
            "QLineEdit:focus {background:#ffffff; border:1px solid #2563eb;}"
        )
        self._apply_spin_style(
            self.minimum.value() >= self.maximum.value()
            or (self._scale is XScale.LOGARITHMIC and self.minimum.value() <= 0)
        )
        self.ruler.set_print_mode(self._print_mode)

    def _apply_spin_style(self, invalid: bool) -> None:
        font_size = 10 if self._print_mode else 8
        if invalid:
            background, color, border = "#fee2e2", "#991b1b", "#dc2626"
        else:
            background, color, border = "#ffffff", "#111827", "#64748b"
        self.minimum.setStyleSheet(
            f"QDoubleSpinBox {{background:{background}; color:{color}; "
            f"border:1px solid {border}; border-radius:1px; "
            f"font-size:{font_size}px; font-weight:600; padding:0;}}"
        )
        self.maximum.setStyleSheet(self.minimum.styleSheet())

    def dispose(self) -> None:
        """Stop deferred editor work before Qt destroys the header widget.

        Form switching replaces an entire tablet tree.  A debounced range commit
        may still be queued while the old tree is being removed.  Letting that
        callback touch child widgets after Qt deleted them raises the PySide6
        ``Internal C++ object already deleted`` error and can also break rollback.
        Disposal is explicit and idempotent so every queued Python callback can
        return without dereferencing a dead Qt object.
        """

        if self._disposed:
            return
        self._disposed = True
        self._loading = True
        try:
            self._range_commit_timer.stop()
            self._range_commit_timer.timeout.disconnect(self._commit_range_when_idle)
        except (RuntimeError, TypeError):
            pass
        for control in (
            self.minimum,
            self.maximum,
            self.unit,
            self.auto_button,
            self.settings_button,
        ):
            try:
                control.blockSignals(True)
            except RuntimeError:
                pass

    @staticmethod
    def _spin(value: float) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setDecimals(6)
        spin.setRange(-1e12, 1e12)
        spin.setValue(float(value))
        spin.setKeyboardTracking(False)
        spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        spin.setFrame(True)
        spin.setMinimumWidth(24)
        spin.setFixedHeight(14)
        spin.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        spin.setStyleSheet(
            "QDoubleSpinBox {background:#ffffff; color:#111827; border:1px solid #64748b; "
            "border-radius:1px; font-size:8px; font-weight:600; padding:0;}"
        )
        return spin

    def text(self) -> str:
        if self._disposed:
            return self._title_text
        unit = self.unit.text().strip()
        return f"{self._title_text}\n{self.minimum.value():g} … {self.maximum.value():g}" + (
            f" {unit}" if unit else ""
        )

    def update_display_range(
        self, minimum: float, maximum: float, scale: XScale, unit: str
    ) -> None:
        """Refresh an automatic range without replacing this Qt editor.

        Curve-pencil commits update values in the current Dataset.  Recreating
        the complete header for that data-only change would dispose focused Qt
        controls and reintroduce the form-switch lifecycle failure.  The existing
        editor is therefore updated in place with signals and debounce disabled.
        """

        if self._disposed:
            return
        self._range_commit_timer.stop()
        self._loading = True
        try:
            self.minimum.setValue(float(minimum))
            self.maximum.setValue(float(maximum))
            self.unit.setText(str(unit))
            self._scale = scale
            self.ruler.set_values(float(minimum), float(maximum), scale, str(unit))
            self.setToolTip(
                f"{self._title_text} · {float(minimum):g} … "
                f"{float(maximum):g} {str(unit).strip()} [{self.mnemonic}]"
            )
        except RuntimeError:
            # The owner may already be inside a full Qt disposal path.  That path
            # will rebuild the header from the serialized layout model.
            self._disposed = True
        finally:
            self._loading = False

    def set_selected(self, selected: bool) -> None:
        if self._disposed:
            return
        background = "#dbeafe" if selected else "#ffffff"
        border = "#2563eb" if selected else self._line_color
        self.setStyleSheet(
            f"QFrame {{background:{background}; color:{self._text_color}; "
            f"border-left:5px solid {self._curve_color}; border-bottom:2px solid {border};}}"
        )

    def _schedule_range_commit(self, *_args: object) -> None:
        if self._disposed or self._loading:
            return
        sender = self.sender()
        if isinstance(sender, QDoubleSpinBox) and (
            sender is self.minimum or sender is self.maximum
        ):
            self._last_range_editor = sender
        self._preview_range()
        self._range_commit_timer.start()

    def _commit_range_when_idle(self) -> None:
        if self._disposed:
            return
        focused = (
            self.minimum
            if self.minimum.hasFocus()
            else self.maximum
            if self.maximum.hasFocus()
            else None
        )
        # Moving from one boundary to the other must not rebuild the header in
        # the middle of entering the pair. Arrow-key edits in the currently
        # focused field, however, are applied after the debounce interval.
        if focused is not None and focused is not self._last_range_editor:
            self._range_commit_timer.start()
            return
        self._commit_range()

    def _preview_range(self) -> None:
        if self._disposed or self._loading:
            return
        minimum = float(self.minimum.value())
        maximum = float(self.maximum.value())
        scale = self._scale
        if minimum < maximum and not (scale is XScale.LOGARITHMIC and minimum <= 0):
            self.ruler.set_values(minimum, maximum, scale, self.unit.text().strip())

    def _commit_range(self) -> None:
        if self._disposed or self._loading:
            return
        self._range_commit_timer.stop()
        minimum = float(self.minimum.value())
        maximum = float(self.maximum.value())
        scale = self._scale
        invalid = minimum >= maximum or (scale is XScale.LOGARITHMIC and minimum <= 0)
        if invalid:
            self.setToolTip(self._invalid_range_message)
            self._apply_spin_style(True)
            return
        self._apply_spin_style(False)
        self.ruler.set_values(minimum, maximum, scale, self.unit.text().strip())
        self.range_changed.emit(self.mnemonic, minimum, maximum)

    def _commit_unit(self) -> None:
        if not self._disposed and not self._loading:
            unit = self.unit.text().strip()
            self.ruler.set_values(
                float(self.minimum.value()),
                float(self.maximum.value()),
                self._scale,
                unit,
            )
            self.unit_changed.emit(self.mnemonic, unit)


    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._disposed:
            event.ignore()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit(self.mnemonic)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._disposed:
            event.ignore()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.mnemonic)
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton:
            self.context_requested.emit(self.mnemonic, event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)


class TabletTrackWidget(QFrame):
    selected = Signal(str)
    width_change_requested = Signal(str, int)
    header_drag_started = Signal(str, int)
    header_drag_moved = Signal(str, int)
    header_drag_finished = Signal(str, int)
    context_requested = Signal(str, QPoint)
    edit_requested = Signal(str)
    curve_selected = Signal(str, str)
    curve_context_requested = Signal(str, str, QPoint)
    curve_edit_requested = Signal(str, str)
    curve_range_change_requested = Signal(str, str, float, float)
    curve_auto_range_requested = Signal(str, str)
    curve_unit_change_requested = Signal(str, str, str)
    curve_scale_change_requested = Signal(str, str, str)

    RESIZE_MARGIN = 6

    def __init__(
        self,
        definition: TrackDefinition,
        navigation_hint: str = "",
        vertical_axis: VerticalAxisDescriptor | None = None,
        localizer: Localizer | None = None,
    ) -> None:
        super().__init__()
        # Track widgets render localized overflow/help text themselves.  Keep a
        # valid localizer on every instance, including direct test/plugin
        # construction, and let TabletView pass its active language explicitly.
        # The missing field previously raised AttributeError only on dense
        # forms whose curve-header list overflowed the visible row limit.
        self._localizer = localizer or Localizer.create(AppLanguage.RU)
        self.definition = definition
        self._resize_gesture: TrackResizeGesture | None = None
        self._header_drag_origin_x: int | None = None
        self._header_dragging = False
        self._curve_header_labels: dict[str, CurveHeaderLabel | CurveHeaderEditor] = {}
        self._natural_curve_header_height = 0
        self._curve_header_row_height = CURVE_HEADER_EDITOR_HEIGHT
        self._print_legend_visibility: tuple[bool, ...] | None = None
        self._shared_vertical_ruler_layout: VerticalRulerLayout | None = None
        self._print_mode = False
        self._no_numeric_message: pg.TextItem | None = None
        self.setObjectName(f"track-{definition.track_id}")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            "QFrame { background: #ffffff; border: 1px solid #cbd5e1; } "
            "QLabel { background: #f8fafc; color: #0f172a; }"
        )
        display_width = effective_track_width(
            definition,
            axis_role=vertical_axis.role if vertical_axis is not None else None,
            axis_type=vertical_axis.index_type if vertical_axis is not None else None,
        )
        self._display_width = display_width
        self.setMinimumWidth(display_width)
        self.setMaximumWidth(display_width)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)

        self.title = OrientedTextLabel(
            definition.title,
            orientation=definition.title_orientation,
            position=definition.title_position,
        )
        self.title.setStyleSheet(
            "font-weight: 600; padding: 6px; "
            "background: #f8fafc; color: #0f172a; "
            "border-bottom: 1px solid #cbd5e1;"
        )
        self.title.setFixedHeight(96 if definition.title_orientation != "horizontal" else 36)

        self.curve_header = QWidget()
        self.curve_header.setObjectName("tablet-curve-header-content")
        self.curve_header.setStyleSheet("background:#ffffff;")
        self.curve_header_layout = QVBoxLayout(self.curve_header)
        self.curve_header_layout.setContentsMargins(0, 0, 0, 0)
        self.curve_header_layout.setSpacing(0)
        # Professional well-log headers keep every curve title anchored at the
        # top of the common header band.  The remaining synchronized space must
        # stay below the last parameter; otherwise QBoxLayout distributes it
        # between fixed-height editors and creates the large blank gaps seen in
        # sparse tracks.
        self.curve_header_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.curve_header_scroll = QScrollArea()
        self.curve_header_scroll.setWidgetResizable(True)
        self.curve_header_scroll.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
        )
        self.curve_header_scroll.setWidget(self.curve_header)
        self.curve_header_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.curve_header_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.curve_header_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.curve_header_scroll.verticalScrollBar().setSingleStep(CURVE_HEADER_EDITOR_HEIGHT)
        self.curve_header_scroll.verticalScrollBar().setPageStep(
            CURVE_HEADER_MAX_VISIBLE_ROWS * CURVE_HEADER_EDITOR_HEIGHT
        )
        self.curve_header_scroll.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        # The application uses a dark global palette.  QScrollArea viewports do
        # not inherit the white TabletTrackWidget background reliably, so empty
        # synchronized header bands appeared as large black rectangles in
        # lithology, cuttings, text and gas columns.  Keep the common header
        # geometry, but paint every part of the band explicitly as paper-white.
        self.curve_header_scroll.setStyleSheet(
            "QScrollArea {background:#ffffff; border:0;} "
            "QScrollArea QWidget#qt_scrollarea_viewport {background:#ffffff;} "
            "QScrollBar:vertical {width:11px; background:#f1f5f9;} "
            "QScrollBar::handle:vertical {background:#94a3b8; min-height:24px; "
            "border-radius:4px; margin:1px;} "
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0;}"
        )
        self.curve_header_scroll.viewport().setStyleSheet("background:#ffffff;")
        self.curve_header_scroll.hide()

        axis_items: dict[str, pg.AxisItem] = {
            "bottom": EngineeringGridAxisItem("bottom"),
            "left": (
                TabletVerticalAxisItem(vertical_axis)
                if vertical_axis is not None
                else EngineeringGridAxisItem("left")
            ),
        }
        # Neither upstream context menu is used by tablet tracks. In
        # pyqtgraph 0.14, enableMenu=False still builds Plot Options actions.
        item = TabletPlotItem(self, axis_items)
        # Preserve PlotWidget's original standalone construction geometry.
        # A QWidget created with a parent starts with the child's small default
        # size, rather than the standalone viewport used by the existing tablet
        # renderer before its layout is activated. Hidden/report tablets can
        # fit rock descriptions against that premature size and truncate them.
        # The track layout below adopts the plot, exactly as before.
        self.plot = OwnedPlotWidget(plotItem=item)
        item.control_root.setParent(self.plot)
        item.control_root.hide()
        self.plot.setBackground("#ffffff")
        self.plot.setMinimumHeight(SCREEN_PLOT_MINIMUM_HEIGHT)
        self.plot.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        for axis_name in ("left", "bottom"):
            axis = self.plot.getAxis(axis_name)
            axis.setPen(pg.mkPen("#475569"))
            axis.setTextPen(pg.mkPen("#334155"))
        TabletGridRenderer.apply(self.plot, GridSettings.from_track(definition))
        TabletGridRenderer.set_horizontal_base_step(
            self.plot,
            DEFAULT_DEPTH_GRID_MAJOR_STEP
            if vertical_axis is not None and vertical_axis.role is IndexRole.DEPTH
            else None,
        )
        self.plot.setLabel("bottom", definition.x_axis_label)
        self.plot.getAxis("left").enableAutoSIPrefix(False)
        self.plot.hideAxis("left")
        self.plot.getViewBox().invertY(True)
        self.plot.setMenuEnabled(False)
        self.plot.setMouseEnabled(x=True, y=True)
        self.plot.setToolTip(navigation_hint)
        self.plot.viewport().setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.set_track_width(display_width)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.title)
        layout.addWidget(self.curve_header_scroll)
        layout.addWidget(self.plot, 1)

        for target in (self.title, self.plot, self.plot.viewport()):
            target.setMouseTracking(True)
            target.installEventFilter(self)

    def _dispose_curve_header_editors(self) -> None:
        for label in tuple(self._curve_header_labels.values()):
            if not _qt_object_is_alive(label):
                continue
            if isinstance(label, CurveHeaderEditor):
                try:
                    label.dispose()
                except RuntimeError:
                    # Qt may have already deleted the C++ object while a queued
                    # form/import refresh is draining.  The registry is still
                    # cleared below, making repeated disposal idempotent.
                    pass
        self._curve_header_labels.clear()

    def prepare_for_disposal(self) -> None:
        """Quiesce deferred callbacks before deleting a rendered track tree."""

        self._dispose_curve_header_editors()
        self.clear_no_numeric_message()
        targets: list[object | None] = [self.title, self.plot]
        if _qt_object_is_alive(self.plot):
            try:
                targets.append(self.plot.viewport())
            except RuntimeError:
                pass
        for target in targets:
            _safe_remove_event_filter(target, self)
        if _qt_object_is_alive(self):
            try:
                self.blockSignals(True)
            except RuntimeError:
                pass

    def set_curve_headers(
        self,
        rows: list[tuple[str, str, str, str, str | None]],
        editable_ranges: dict[str, CurveHeaderRangeSpec] | None = None,
    ) -> None:
        self._dispose_curve_header_editors()
        while self.curve_header_layout.count():
            item = self.curve_header_layout.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                _safe_delete_later(widget)
        # ``show_x_scale`` controls only the numeric engineering scale.  Keep
        # the curve caption (and therefore its colour/selection/context-menu
        # affordances) visible when the scale is hidden.  Centralising the
        # decision here also keeps the live tablet and print clone identical.
        show_x_scale = self.definition.show_x_scale
        ranges = (editable_ranges or {}) if show_x_scale else {}
        for mnemonic, text, curve_color, text_color, line_color in rows:
            spec = ranges.get(mnemonic)
            visible_text = text if show_x_scale else text.split("\n", 1)[0]
            if spec is None:
                label: CurveHeaderLabel | CurveHeaderEditor = CurveHeaderLabel(
                    mnemonic, visible_text, curve_color, text_color, line_color
                )
            else:
                label = CurveHeaderEditor(
                    mnemonic, text.split("\n", 1)[0], curve_color, text_color, line_color, spec
                )
                label.range_changed.connect(
                    lambda selected, minimum, maximum, track_id=self.definition.track_id: (
                        self.curve_range_change_requested.emit(
                            track_id, selected, minimum, maximum
                        )
                    )
                )
                label.auto_range_requested.connect(
                    lambda selected, track_id=self.definition.track_id: (
                        self.curve_auto_range_requested.emit(track_id, selected)
                    )
                )
                label.unit_changed.connect(
                    lambda selected, unit, track_id=self.definition.track_id: (
                        self.curve_unit_change_requested.emit(track_id, selected, unit)
                    )
                )
                label.scale_changed.connect(
                    lambda selected, scale, track_id=self.definition.track_id: (
                        self.curve_scale_change_requested.emit(track_id, selected, scale)
                    )
                )
            label.clicked.connect(
                lambda selected, track_id=self.definition.track_id: self.curve_selected.emit(
                    track_id, selected
                )
            )
            label.double_clicked.connect(
                lambda selected, track_id=self.definition.track_id: self.curve_edit_requested.emit(
                    track_id, selected
                )
            )
            label.context_requested.connect(
                lambda selected, pos, track_id=self.definition.track_id: (
                    self.curve_context_requested.emit(track_id, selected, pos)
                )
            )
            self._curve_header_labels[mnemonic] = label
            self.curve_header_layout.addWidget(
                label, 0, Qt.AlignmentFlag.AlignTop
            )
        # Absorb the synchronized band's unused height only after the final
        # parameter.  This is the key invariant: parameter blocks are packed at
        # y=0 in every track, and any empty area is below them, never between
        # them or above the first one.
        self.curve_header_layout.addStretch(1)
        # The natural height is used by TabletView to reserve one common
        # parameter-header band for every column.  Without that common band,
        # tracks with three curve captions and tracks without captions start
        # their PlotWidget at different Y pixels even though their numeric
        # depth ranges are identical.
        content_height = curve_header_content_height(
            len(rows),
            row_height=self._curve_header_row_height,
            bottom_clearance=CURVE_HEADER_BOTTOM_CLEARANCE,
        )
        self._natural_curve_header_height = curve_header_viewport_height(
            len(rows),
            row_height=self._curve_header_row_height,
            max_visible_rows=CURVE_HEADER_MAX_VISIBLE_ROWS,
        )
        self.curve_header.setFixedHeight(content_height)
        self.curve_header_scroll.setMaximumHeight(self._natural_curve_header_height)
        self.curve_header_scroll.setVisible(bool(rows))
        overflow = curve_header_overflows(
            len(rows), max_visible_rows=CURVE_HEADER_MAX_VISIBLE_ROWS
        )
        self.curve_header_scroll.setToolTip(
            self._localizer.text(
                "tablet.curve_header_scroll_hint",
                hidden=max(0, len(rows) - CURVE_HEADER_MAX_VISIBLE_ROWS),
            )
            if overflow
            else ""
        )

    @property
    def natural_title_header_height(self) -> int:
        return self.title_header_height_for_width(self._display_width)

    def title_header_height_for_width(self, track_width: int) -> int:
        """Measure the same wrapped title at a proposed width without changing the widget."""
        if self.definition.title_orientation != "horizontal":
            return 96
        # Horizontal titles may wrap after a form is adapted to paper width.
        # A fixed 36 px band clipped the second line both on the first page and
        # in the repeated footer header.  Ask QLabel for its word-wrapped height
        # at the actual track width, then keep the historical one-line minimum.
        content_width = max(24, int(track_width) - 12)
        bounds = QFontMetrics(self.title.font()).boundingRect(
            QRect(0, 0, content_width, 10_000),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap),
            self.title.text(),
        )
        # The stylesheet reserves 6 px above and below the wrapped text. Using
        # font metrics instead of QLabel.heightForWidth keeps this measurement
        # independent of a synchronized fixed height left by print rendering.
        return max(36, int(bounds.height()) + 12)

    def set_synchronized_title_header_height(self, height: int) -> None:
        self._base_title_header_height = max(36, int(height))
        self.title.setFixedHeight(self._base_title_header_height)

    @property
    def synchronized_header_heights(self) -> tuple[int, int]:
        """Return the currently applied title and curve-header bands."""

        return self.title.height(), self.curve_header_scroll.height()

    @property
    def natural_curve_header_height(self) -> int:
        return self._natural_curve_header_height

    @property
    def print_curve_header_row_count(self) -> int:
        return len(self._curve_header_labels)

    @property
    def print_curve_header_height(self) -> int:
        return curve_header_content_height(
            self.print_curve_header_row_count,
            row_height=CURVE_HEADER_PRINT_ROW_HEIGHT,
        )

    def set_synchronized_header_height(self, height: int) -> None:
        """Reserve one common band while keeping local parameters top-packed.

        A common band is required so every PlotWidget starts on the same pixel
        row and depth grids remain aligned.  The child layout owns a trailing
        stretch, therefore extra height is consumed below the local parameter
        list rather than distributed between editors.
        """

        normalized = align_curve_header_band_height(
            height, row_height=self._curve_header_row_height
        )
        if not self._curve_header_labels and normalized:
            # No curve parameters: one merged header cell instead of a title
            # stuck at the top of an otherwise empty synchronized band.
            # Keep total height identical to curve tracks for depth alignment.
            base = getattr(self, "_base_title_header_height", self.natural_title_header_height)
            self.title.setFixedHeight(base + normalized)
            normalized = 0
        else:
            base = getattr(self, "_base_title_header_height", self.natural_title_header_height)
            self.title.setFixedHeight(base)
        self.curve_header_scroll.setVisible(normalized > 0)
        self.curve_header_scroll.setMinimumHeight(normalized)
        self.curve_header_scroll.setMaximumHeight(normalized)
        self.curve_header_scroll.setFixedHeight(normalized)

    def set_print_mode(
        self, enabled: bool, *, legend_rows: tuple[int, int] | None = None,
    ) -> None:
        """Render a clean, enlarged curve legend for paper output.

        The on-screen no-data hint is intentionally omitted from paper output.
        Its TextItem is positioned in data coordinates; when a continuation page
        crops the column header, the stale scene position can otherwise appear as
        a clipped text fragment at the top of the graph body.  The track title
        already records the no-data state, so suppressing the duplicate hint on
        paper removes ambiguity without hiding diagnostic information.
        """

        enabled = bool(enabled)
        self._print_mode = enabled
        # A short final print page can have less than the 240 px screen
        # minimum available below its repeated column header.  Keeping the
        # interactive minimum here makes Qt lay the child plot outside the
        # captured widget and the overflow then reappears below the lower
        # header.  Print pagination owns the body height, so allow its plot to
        # shrink to one logical pixel and restore the screen constraint after
        # capture.
        self.plot.setMinimumHeight(1 if enabled else SCREEN_PLOT_MINIMUM_HEIGHT)
        if self._no_numeric_message is not None:
            self._no_numeric_message.setVisible(not enabled)
        self._curve_header_row_height = (
            CURVE_HEADER_PRINT_ROW_HEIGHT
            if enabled
            else CURVE_HEADER_EDITOR_HEIGHT
        )
        self.curve_header_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            if enabled
            else Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        labels = tuple(self._curve_header_labels.values())
        if legend_rows is not None:
            if not enabled or not 0 <= legend_rows[0] <= legend_rows[1]:
                raise ValueError("Invalid print legend row selection")
            if self._print_legend_visibility is None:
                self._print_legend_visibility = tuple(label.isHidden() for label in labels)
            start, end = legend_rows
            for index, label in enumerate(labels):
                label.setVisible(start <= index < end)
            rows = max(0, min(end, len(labels)) - start)
        else:
            if self._print_legend_visibility is not None:
                for label, hidden in zip(labels, self._print_legend_visibility, strict=True):
                    label.setVisible(not hidden)
                self._print_legend_visibility = None
            rows = len(labels)
        for label in labels:
            label.set_print_mode(enabled)
        content_height = curve_header_content_height(
            rows,
            row_height=self._curve_header_row_height,
            bottom_clearance=CURVE_HEADER_BOTTOM_CLEARANCE,
        )
        if enabled:
            # Paper has no scrollbar: every configured curve row must be part
            # of the captured header, including dense gas-component tracks.
            self._natural_curve_header_height = content_height
        else:
            self._natural_curve_header_height = curve_header_viewport_height(
                rows,
                row_height=self._curve_header_row_height,
                max_visible_rows=CURVE_HEADER_MAX_VISIBLE_ROWS,
            )
        self.curve_header.setFixedHeight(content_height)
        self.set_synchronized_header_height(self._natural_curve_header_height)

    def set_no_numeric_message(self, text: str, x: float, y: float) -> None:
        """Show one centered screen-only hint for a track without finite values."""

        self.clear_no_numeric_message()
        message = pg.TextItem(
            text,
            color="#64748b",
            anchor=(0.5, 0.5),
        )
        message.setPos(float(x), float(y))
        message.setVisible(not self._print_mode)
        self.plot.addItem(message)
        self._no_numeric_message = message

    def clear_no_numeric_message(self) -> None:
        """Remove the optional no-data hint without disturbing curve geometry."""

        message = self._no_numeric_message
        self._no_numeric_message = None
        if message is None:
            return
        try:
            self.plot.removeItem(message)
        except RuntimeError:
            # The plot may already be in Qt disposal while a dataset/form refresh
            # clears presentation state.  Dropping the Python reference remains
            # sufficient and keeps cleanup idempotent.
            pass

    def update_curve_header_range(
        self, mnemonic: str, minimum: float, maximum: float, scale: XScale, unit: str
    ) -> bool:
        """Update one editable header without replacing any child widgets."""

        label = self._curve_header_labels.get(mnemonic)
        if not isinstance(label, CurveHeaderEditor):
            return False
        label.update_display_range(minimum, maximum, scale, unit)
        return True

    def set_selected_curve(self, mnemonic: str | None) -> None:
        for key, label in self._curve_header_labels.items():
            label.set_selected(key == mnemonic)

    def set_pencil_active(self, active: bool) -> None:
        """Make the active pencil target unmistakable in wide Masterlog forms."""

        text = self.title.text().removeprefix("✎ ")
        self.title.setText(f"✎ {text}" if active else text)
        if active:
            self.title.setStyleSheet(
                "font-weight:700; padding:6px; background:#ffedd5; color:#9a3412; "
                "border:2px solid #f97316;"
            )
        else:
            self.title.setStyleSheet(
                "font-weight:600; padding:6px; background:#f8fafc; color:#0f172a; "
                "border-bottom:1px solid #cbd5e1;"
            )

    @staticmethod
    def _supports_inner_vertical_ruler(kind: TrackKind) -> bool:
        return kind in {
            TrackKind.CURVE,
            TrackKind.GAS,
            TrackKind.DEXP,
            TrackKind.CALCIMETRY,
        }

    def _vertical_ruler_settings(self) -> VerticalRulerTrackSettings:
        if self.definition.kind is TrackKind.DEPTH:
            return VerticalRulerTrackSettings(
                mode=VerticalRulerMode.LABELS_AND_TICKS
            )
        if self._supports_inner_vertical_ruler(self.definition.kind):
            return self.definition.vertical_ruler
        return VerticalRulerTrackSettings(mode=VerticalRulerMode.OFF)

    def set_shared_vertical_ruler_layout(
        self, layout: VerticalRulerLayout | None
    ) -> None:
        self._shared_vertical_ruler_layout = layout
        self._configure_vertical_ruler()

    def _configure_vertical_ruler(self) -> None:
        axis = self.plot.getAxis("left")
        if not isinstance(axis, TabletVerticalAxisItem):
            self.plot.hideAxis("left")
            return
        layout = self._shared_vertical_ruler_layout
        if layout is None:
            axis.clear_shared_layout()
            self.plot.hideAxis("left")
            return
        settings = self._vertical_ruler_settings()
        presentation = vertical_ruler_presentation(
            layout,
            track_kind=self.definition.kind.value,
            track_width=self._display_width,
            settings=settings,
            force_labels=self.definition.kind is TrackKind.DEPTH,
        )
        if not presentation.show_axis:
            axis.clear_shared_layout()
            self.plot.hideAxis("left")
            return
        axis.apply_shared_layout(
            layout,
            settings,
            show_labels=presentation.show_labels,
            axis_width=presentation.axis_width,
            tick_length=presentation.tick_length,
        )
        self.plot.showAxis("left")

    @property
    def display_width(self) -> int:
        return self._display_width

    def set_track_width(self, width: int) -> None:
        self._display_width = max(1, int(width))
        self.setFixedWidth(self._display_width)
        self._configure_vertical_ruler()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if self._handle_resize_event(event):
            return
        self.selected.emit(self.definition.track_id)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._handle_resize_event(event):
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self._handle_resize_event(event):
            return
        super().mouseReleaseEvent(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if isinstance(event, QMouseEvent):
            if (
                watched is self.title
                and event.type() == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.RightButton
            ):
                self.context_requested.emit(
                    self.definition.track_id, event.globalPosition().toPoint()
                )
                return True
            if self._handle_resize_event(event, watched):
                return True
        if watched is self.title and isinstance(event, QMouseEvent):
            global_x = event.globalPosition().toPoint().x()
            if (
                event.type() == QEvent.Type.MouseButtonDblClick
                and event.button() == Qt.MouseButton.LeftButton
            ):
                self._header_drag_origin_x = None
                self._header_dragging = False
                self.selected.emit(self.definition.track_id)
                self.edit_requested.emit(self.definition.track_id)
                event.accept()
                return True
            if (
                event.type() == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton
            ):
                self._header_drag_origin_x = global_x
                self._header_dragging = False
                return False
            if event.type() == QEvent.Type.MouseMove and self._header_drag_origin_x is not None:
                if not self._header_dragging and abs(global_x - self._header_drag_origin_x) >= 8:
                    self._header_dragging = True
                    self.header_drag_started.emit(
                        self.definition.track_id, self._header_drag_origin_x
                    )
                if self._header_dragging:
                    self.header_drag_moved.emit(self.definition.track_id, global_x)
                    return True
            if (
                event.type() == QEvent.Type.MouseButtonRelease
                and event.button() == Qt.MouseButton.LeftButton
            ):
                was_dragging = self._header_dragging
                self._header_drag_origin_x = None
                self._header_dragging = False
                if was_dragging:
                    self.header_drag_finished.emit(self.definition.track_id, global_x)
                    return True
        return super().eventFilter(watched, event)

    def _handle_resize_event(self, event: QMouseEvent, watched: QObject | None = None) -> bool:
        event_type = event.type()
        global_position = event.globalPosition().toPoint()
        in_resize_zone = self._in_resize_zone(global_position)
        cursor_target = watched if isinstance(watched, QWidget) else self

        if event_type == QEvent.Type.MouseMove and self._resize_gesture is None:
            cursor = Qt.CursorShape.SizeHorCursor if in_resize_zone else Qt.CursorShape.ArrowCursor
            cursor_target.setCursor(cursor)
            return False
        if (
            event_type == QEvent.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
            and in_resize_zone
        ):
            self._resize_gesture = TrackResizeGesture(
                self.width(),
                global_position.x(),
                minimum_width=minimum_track_width(self.definition.kind),
            )
            self.setCursor(Qt.CursorShape.SizeHorCursor)
            return True
        if event_type == QEvent.Type.MouseMove and self._resize_gesture is not None:
            width = self._resize_gesture.width_at(global_position.x())
            self.set_track_width(width)
            return True
        if (
            event_type == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
            and self._resize_gesture is not None
        ):
            width = self._resize_gesture.width_at(global_position.x())
            self._resize_gesture = None
            self.set_track_width(width)
            self.unsetCursor()
            if width != self.definition.width:
                self.width_change_requested.emit(self.definition.track_id, width)
            return True
        return self._resize_gesture is not None

    def _in_resize_zone(self, global_position: QPoint) -> bool:
        local_x = self.mapFromGlobal(global_position).x()
        return self.width() - self.RESIZE_MARGIN <= local_x <= self.width() + self.RESIZE_MARGIN


class TabletMiniMap(QWidget):
    """Compact full-domain navigator with draggable visible-window indicator."""

    range_requested = Signal(float, float)

    def __init__(self) -> None:
        super().__init__()
        self.setFixedWidth(34)
        self.setMinimumHeight(120)
        self._domain = (0.0, 1.0)
        self._visible = (0.0, 1.0)
        self._drag_offset = 0.0
        self._dragging = False

    def set_ranges(self, domain: tuple[float, float], visible: tuple[float, float]) -> None:
        self._domain = domain
        self._visible = visible
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        rect = self.rect().adjusted(8, 6, -8, -6)
        painter.fillRect(rect, QBrush(Qt.GlobalColor.white))
        painter.setPen(QPen(Qt.GlobalColor.darkGray, 1))
        painter.drawRect(rect)
        top, bottom = self._domain
        vtop, vbottom = self._visible
        span = max(bottom - top, 1e-12)
        y1 = rect.top() + int((vtop - top) / span * rect.height())
        y2 = rect.top() + int((vbottom - top) / span * rect.height())
        y1, y2 = sorted((max(rect.top(), y1), min(rect.bottom(), y2)))
        if y2 - y1 < 8:
            y2 = min(rect.bottom(), y1 + 8)
        window = rect.adjusted(2, 0, -2, 0)
        window.setTop(y1)
        window.setBottom(y2)
        painter.fillRect(window, QBrush(Qt.GlobalColor.lightGray))
        painter.setPen(QPen(Qt.GlobalColor.black, 1))
        painter.drawRect(window)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        value = self._value_at(event.position().y())
        vtop, vbottom = self._visible
        if vtop <= value <= vbottom:
            self._drag_offset = value - vtop
        else:
            self._drag_offset = (vbottom - vtop) / 2.0
            self._emit_centered(value)
        self._dragging = True

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._dragging:
            value = self._value_at(event.position().y())
            span = self._visible[1] - self._visible[0]
            self.range_requested.emit(value - self._drag_offset, value - self._drag_offset + span)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False

    def _emit_centered(self, value: float) -> None:
        span = self._visible[1] - self._visible[0]
        self.range_requested.emit(value - span / 2.0, value + span / 2.0)

    def _value_at(self, y: float) -> float:
        rect = self.rect().adjusted(8, 6, -8, -6)
        fraction = (float(y) - rect.top()) / max(rect.height(), 1)
        fraction = max(0.0, min(1.0, fraction))
        return self._domain[0] + fraction * (self._domain[1] - self._domain[0])


class TabletView(QWidget):
    """Многотрековый планшет с общей синхронизированной шкалой глубины."""

    track_selected = Signal(str)
    selection_changed = Signal(object)
    track_width_change_requested = Signal(str, int)
    track_order_change_requested = Signal(str, int)
    curve_selected = Signal(str, str)
    track_hide_requested = Signal(str)
    track_remove_requested = Signal(str)
    track_add_curves_requested = Signal(str)
    track_replace_curves_requested = Signal(str)
    track_properties_requested = Signal(str)
    track_full_edit_requested = Signal(str)
    track_rename_requested = Signal(str)
    track_group_rename_requested = Signal(str)
    track_curve_settings_requested = Signal(str, str)
    track_curve_range_requested = Signal(str, str, float, float)
    track_curve_auto_range_requested = Signal(str, str)
    track_curve_unit_requested = Signal(str, str, str)
    track_curve_scale_requested = Signal(str, str, str)
    curve_pencil_requested = Signal(str, str)
    curve_edit_requested = Signal(str, object, object)
    curve_pencil_mode_changed = Signal(bool, str)
    curve_pencil_undo_requested = Signal()
    curve_pencil_redo_requested = Signal()
    save_layout_requested = Signal()
    visible_depth_changed = Signal(float, float)
    vertical_index_changed = Signal(str)
    cursor_changed = Signal(float, str)
    interpretation_selected = Signal(str)
    interval_selected = Signal(str, str)
    interval_selection_cleared = Signal()
    interval_create_requested = Signal(str, float, float, str)
    interval_resize_requested = Signal(str, str, float, float)
    interval_interaction_cancelled = Signal()
    lithology_interval_requested = Signal(float, float)
    lithology_interval_edit_requested = Signal(str)
    cuttings_interval_requested = Signal(float, float)
    analysis_interval_requested = Signal(float, float)
    analysis_sample_edit_requested = Signal(str)
    cuttings_sample_edit_requested = Signal(str)
    description_interval_requested = Signal(float, float)
    description_edit_requested = Signal(str)
    stratigraphy_interval_requested = Signal(float, float)
    stratigraphy_interval_edit_requested = Signal(str)
    annotation_add_requested = Signal(object)
    annotation_edit_requested = Signal(str)
    annotation_delete_requested = Signal(str)
    annotation_duplicate_requested = Signal(str)
    annotation_geometry_changed = Signal(str, float, float, float, float)
    annotation_selection_changed = Signal(object)
    annotation_tool_changed = Signal(object)
    curve_value_save_requested = Signal(object)
    interval_analysis_requested = Signal(object)
    interval_analysis_cleared = Signal()

    def __init__(self, *, language: AppLanguage = AppLanguage.RU) -> None:
        super().__init__()
        self._print_source_density_samples: tuple[TabletPrintDensitySample, ...] | None = None
        self._print_track_height_override: int | None = None
        pg.setConfigOptions(antialias=False)
        self._localizer = Localizer.create(language)
        self._navigation_hint = self._localizer.text("tablet.depth_navigation_hint")
        self._dataset: Dataset | None = None
        self._canvas_objects: tuple[CanvasObject, ...] = ()
        self._image_assets: dict[str, ImageAsset] = {}
        self._annotation_print_mode = False
        self._lithology: tuple[LithologyInterval, ...] = ()
        self._cuttings: tuple[CuttingsSample, ...] = ()
        self._geology_window: tuple[float, float] | None = None
        self._lithology_index: IntervalOverlapIndex[LithologyInterval] = (
            IntervalOverlapIndex.build(())
        )
        self._cuttings_index: IntervalOverlapIndex[CuttingsSample] = (
            IntervalOverlapIndex.build(())
        )
        self._stratigraphy_index: IntervalOverlapIndex[StratigraphyInterval] = (
            IntervalOverlapIndex.build(())
        )
        self._calcimetry_presence = (False, False, False)
        self._depth_axis_mapping: tuple[int, int, np.ndarray, np.ndarray] | None = None
        self._axis_lookup_cache: tuple[int, np.ndarray, np.ndarray] | None = None
        self._stratigraphy: tuple[StratigraphyInterval, ...] = ()
        self._interpretations: tuple[WellInterpretation, ...] = ()
        self._selection = SelectionManager()
        self._interpretation_selection = InterpretationSelectionState(self._selection)
        self._lithotype_catalog: dict[str, CatalogLithotype] = {}
        self._layout_model = TabletLayout()
        self._layout_mutations = TabletLayoutMutationController(self._layout_model)
        self._track_lifecycle = TrackLifecycleCoordinator()
        self._rendered: dict[str, RenderedTrack] = {}
        self._layout_rebuild_active = False
        self._sync_guard = False
        self._depth_range_guard = False
        self._shared_vertical_ruler_layout: VerticalRulerLayout | None = None
        self._cursor_enabled = False
        self._selected_track_id: str | None = None
        self._curve_pencil_state = CurvePencilState()
        self._curve_pencil_last_hover: tuple[str, _CurvePencilPoint, QPoint] | None = None
        self._pencil_cursor = self._build_pencil_cursor()
        self._cursor_depth: float | None = None
        self._cursor_guard = False
        self._cursor_color = "#dc2626"
        self._cursor_width = 2.0
        self._depth_viewports: dict[QObject, pg.PlotWidget] = {}
        self._wheel_targets: dict[QObject, pg.PlotWidget] = {}
        self._interpretation_viewports: dict[QObject, RenderedTrack] = {}
        self._interval_editing = IntervalEditingState(
            creation_type=self._localizer.text("interpretations.default_type")
        )
        self._lithology_gesture: _LithologyGesture | None = None
        self._sample_gesture: _SampleGesture | None = None
        self._stratigraphy_gesture: _StratigraphyGesture | None = None
        self._analysis_interval_gesture: _AnalysisIntervalGesture | None = None
        self._analysis_interval: tuple[float, float] | None = None
        self._geological_input_mode = GeologicalInputMode.SELECT
        self._axis_combo_guard = False
        self._span_combo_guard = False
        self._scrollbar_guard = False
        self._navigation = TabletNavigationCoordinator()
        self._pan_viewport: QObject | None = None
        self._pan_last_position: QPointF | None = None
        self._space_pressed = False
        self._render_state = TabletRenderState()
        self._interaction_history = CommandStack()
        self._header_drag: TrackHeaderDrag | None = None
        self._tooltip_items: dict[str, pg.TextItem] = {}
        self._rubber_band_items: dict[str, pg.BarGraphItem] = {}

        # One scrollable canvas keeps the depth column in the exact template
        # order.  The previous implementation forcibly detached every depth
        # track and pinned it on the far left, which broke Masterlog layouts
        # where depth belongs in the middle and made group headers impossible.
        self._container = QWidget()
        self._container_layout = QVBoxLayout(self._container)
        self._container_layout.setContentsMargins(0, 0, 0, 0)
        self._container_layout.setSpacing(0)

        self._group_header_container = QWidget()
        self._group_header_layout = QHBoxLayout(self._group_header_container)
        self._group_header_layout.setContentsMargins(0, 0, 0, 0)
        self._group_header_layout.setSpacing(2)
        self._group_header_container.setFixedHeight(30)
        self._group_header_container.hide()

        self._tracks_container = QWidget()
        self._tracks_layout = QHBoxLayout(self._tracks_container)
        self._tracks_layout.setContentsMargins(0, 0, 0, 0)
        self._tracks_layout.setSpacing(2)
        self._tracks_container.setSizePolicy(
            QSizePolicy.Policy.MinimumExpanding, QSizePolicy.Policy.Expanding
        )
        self._annotation_overlay = TabletAnnotationOverlay(self._tracks_container)
        self._annotation_overlay.setGeometry(self._tracks_container.rect())
        self._annotation_overlay.edit_requested.connect(self.annotation_edit_requested.emit)
        self._annotation_overlay.delete_requested.connect(self.annotation_delete_requested.emit)
        self._annotation_overlay.duplicate_requested.connect(
            self.annotation_duplicate_requested.emit
        )
        self._annotation_overlay.selection_changed.connect(
            self.annotation_selection_changed.emit
        )

        # All edit gestures pass through one OOP router.  The paint overlay is
        # permanently mouse-transparent and can no longer block track menus or
        # remain in a stale native mouse-grab state.
        self._interaction_router = TabletInteractionRouter()
        self._annotation_interaction = AnnotationInteractionHandler(
            self._annotation_overlay,
            create_requested=self._create_annotation_from_input,
            edit_requested=self.annotation_edit_requested.emit,
            delete_requested=self.annotation_delete_requested.emit,
            context_requested=self._show_annotation_context_from_input,
            geometry_changed=self._commit_annotation_geometry,
            creation_tool_cancelled=lambda: self.set_annotation_tool(None),
        )
        self._track_edit_interaction = TrackEditInteractionHandler(
            select_track=self._select_track_from_interaction,
            edit_track=self.track_full_edit_requested.emit,
            can_edit_track=self._track_is_directly_editable,
        )
        self._interaction_router.register(self._annotation_interaction)
        self._interaction_router.register(self._track_edit_interaction)
        self._edit_mode_coordinator = TabletEditModeCoordinator(
            self._annotation_interaction,
            self._track_edit_interaction,
        )
        self._interaction_watchdog = TabletInteractionWatchdog(
            self._interaction_router,
            self._recover_lost_pointer_release,
            self,
        )
        self._container_layout.addWidget(self._group_header_container)
        self._container_layout.addWidget(self._tracks_container, 1)
        self._container.setSizePolicy(
            QSizePolicy.Policy.MinimumExpanding, QSizePolicy.Policy.Expanding
        )

        self._scroll = QScrollArea()
        # A visible QScrollArea frame consumes pixels around the common canvas.
        # Masterlog columns must share one pixel-exact vertical origin, so the
        # scroll frame is intentionally disabled.
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        # The tracks must always consume the full available vertical viewport.
        # Horizontal overflow is still handled by the scroll bar because the
        # container keeps a fixed content width.
        self._scroll.setWidgetResizable(True)
        self._scroll.setWidget(self._container)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Wheel events can land on the empty gaps between columns or on the common
        # viewport itself. Route those areas through the same depth camera too.
        self._scroll.viewport().installEventFilter(self)
        self._tracks_container.installEventFilter(self)
        self._group_header_container.installEventFilter(self)

        self._axis_combo = QComboBox()
        self._axis_combo.setMinimumWidth(220)
        self._axis_combo.currentIndexChanged.connect(self._axis_combo_changed)
        self._range_label = QLabel("—")
        self._range_label.setMinimumWidth(220)
        self._goto_value = QLineEdit()
        self._goto_value.setMaximumWidth(190)
        self._goto_value.returnPressed.connect(self._go_to_axis_value)
        self._goto_button = QPushButton(self._localizer.text("tablet.goto"))
        self._goto_button.clicked.connect(self._go_to_axis_value)
        self._zoom_in_button = QToolButton()
        self._zoom_in_button.setText("+")
        self._zoom_in_button.setToolTip(self._localizer.text("tablet.zoom_in"))
        self._zoom_in_button.clicked.connect(lambda: self.zoom_depth(0.8))
        self._zoom_out_button = QToolButton()
        self._zoom_out_button.setText("−")
        self._zoom_out_button.setToolTip(self._localizer.text("tablet.zoom_out"))
        self._zoom_out_button.clicked.connect(lambda: self.zoom_depth(1.25))
        self._page_up_button = QToolButton()
        self._page_up_button.setText("▲")
        self._page_up_button.setToolTip(self._localizer.text("tablet.page_up"))
        self._page_up_button.clicked.connect(lambda: self._page_depth(-1))
        self._page_down_button = QToolButton()
        self._page_down_button.setText("▼")
        self._page_down_button.setToolTip(self._localizer.text("tablet.page_down"))
        self._page_down_button.clicked.connect(lambda: self._page_depth(1))
        self._fit_width_button = QToolButton()
        self._fit_width_button.setText(self._localizer.text("tablet.fit_screen_width"))
        self._fit_width_button.setCheckable(True)
        self._fit_width_button.toggled.connect(self._fit_tracks_to_screen)
        self._full_range_button = QPushButton(self._localizer.text("tablet.full_range"))
        self._full_range_button.clicked.connect(self.show_full_vertical_range)
        self._span_combo = QComboBox()
        self._span_combo.setMinimumWidth(132)
        self._span_combo.setEditable(True)
        self._span_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._rebuild_vertical_span_presets()
        # currentIndexChanged is intentional here.  The former ``activated``
        # connection only committed a preset after a very specific mouse/keyboard
        # activation path.  On an editable combo box the displayed value could
        # therefore change while the graph kept the old vertical interval.
        self._span_combo.currentIndexChanged.connect(self._depth_span_selected)
        self._span_edit_timer = QTimer(self)
        self._span_edit_timer.setSingleShot(True)
        self._span_edit_timer.setInterval(180)
        self._span_edit_timer.timeout.connect(self._depth_span_typed)
        self._resize_restore_timer = QTimer(self)
        self._resize_restore_timer.setSingleShot(True)
        self._resize_restore_timer.timeout.connect(self._restore_visible_depth_after_resize)
        span_line_edit = self._span_combo.lineEdit()
        if span_line_edit is not None:
            span_line_edit.returnPressed.connect(self._depth_span_typed)
            span_line_edit.editingFinished.connect(self._depth_span_typed)
            # Apply a valid manually typed value automatically after a very short
            # editing pause.  Applying on every keystroke made ``30`` become ``3``
            # because the control synchronized itself after the first character.
            span_line_edit.textEdited.connect(self._depth_span_text_edited)
        self._span_combo.setToolTip(self._localizer.text("tablet.depth_span_tooltip"))

        navigation = QHBoxLayout()
        navigation.setContentsMargins(6, 4, 6, 4)
        self._vertical_axis_label = QLabel(self._localizer.text("tablet.vertical_axis"))
        navigation.addWidget(self._vertical_axis_label)
        navigation.addWidget(self._axis_combo)
        navigation.addWidget(self._range_label, 1)
        navigation.addWidget(self._goto_value)
        navigation.addWidget(self._goto_button)
        navigation.addWidget(self._zoom_in_button)
        navigation.addWidget(self._zoom_out_button)
        navigation.addWidget(self._page_up_button)
        navigation.addWidget(self._page_down_button)
        navigation.addWidget(self._fit_width_button)
        self._depth_span_label = QLabel(self._localizer.text("tablet.depth_span"))
        navigation.addWidget(self._depth_span_label)
        navigation.addWidget(self._span_combo)
        navigation.addWidget(self._full_range_button)
        self._navigation_help_label = QLabel(self._navigation_hint)
        self._navigation_help_label.setStyleSheet(
            "background:transparent; color:#64748b; font-size:10px;"
        )
        self._navigation_help_label.setToolTip(self._navigation_hint)
        navigation.addWidget(self._navigation_help_label)

        self._navigation_bar = QFrame()
        self._navigation_bar.setLayout(navigation)
        self._navigation_scroll = QScrollArea()
        self._navigation_scroll.setObjectName("tabletNavigationScroll")
        self._navigation_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._navigation_scroll.setWidgetResizable(True)
        self._navigation_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self._navigation_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._navigation_scroll.setWidget(self._navigation_bar)
        self._navigation_scroll.setMinimumWidth(0)
        navigation_height = (
            self._navigation_bar.sizeHint().height()
            + self._navigation_scroll.horizontalScrollBar().sizeHint().height()
        )
        self._navigation_scroll.setFixedHeight(navigation_height)

        self._curve_pencil_bar = QFrame()
        self._curve_pencil_bar.setObjectName("tabletCurvePencilBar")
        pencil_layout = QHBoxLayout(self._curve_pencil_bar)
        pencil_layout.setContentsMargins(6, 4, 6, 4)
        pencil_layout.setSpacing(6)
        self._curve_pencil_button = QPushButton(self._localizer.text("tablet.curve_pencil_button"))
        self._curve_pencil_button.setCheckable(True)
        self._curve_pencil_button.setToolTip(self._localizer.text("tablet.curve_pencil_tooltip"))
        self._curve_pencil_button.toggled.connect(self._tablet_pencil_button_toggled)
        pencil_layout.addWidget(self._curve_pencil_button)
        self._curve_pencil_mode_label = QLabel(
            self._localizer.text("tablet.curve_pencil_mode"), self._curve_pencil_bar,
        )
        self._curve_pencil_mode_label.hide()
        self._curve_pencil_mode_selector = QComboBox(self._curve_pencil_bar)
        self._curve_pencil_mode_selector.addItem(
            self._localizer.text("tablet.curve_pencil_mode_freehand"),
            CurvePencilMode.FREEHAND.value,
        )
        self._curve_pencil_mode_selector.addItem(
            self._localizer.text("tablet.curve_pencil_mode_points"),
            CurvePencilMode.CONNECT_POINTS.value,
        )
        self._curve_pencil_mode_selector.setToolTip(
            self._localizer.text("tablet.curve_pencil_mode_tooltip")
        )
        self._curve_pencil_mode_selector.currentIndexChanged.connect(
            self._curve_pencil_mode_changed
        )
        # Keep the combo as a compatibility model, but expose the two modes as
        # large, explicit buttons so the point-connection tool cannot disappear
        # in a crowded Masterlog toolbar.
        self._curve_pencil_mode_selector.hide()
        self._curve_pencil_freehand_button = QPushButton(
            self._localizer.text("tablet.curve_pencil_mode_freehand_button")
        )
        self._curve_pencil_freehand_button.setCheckable(True)
        self._curve_pencil_freehand_button.setToolTip(
            self._localizer.text("tablet.curve_pencil_mode_tooltip")
        )
        self._curve_pencil_freehand_button.clicked.connect(
            lambda _checked=False: self._select_curve_pencil_mode(CurvePencilMode.FREEHAND)
        )
        pencil_layout.addWidget(self._curve_pencil_freehand_button)
        self._curve_pencil_points_button = QPushButton(
            self._localizer.text("tablet.curve_pencil_mode_points_button")
        )
        self._curve_pencil_points_button.setCheckable(True)
        self._curve_pencil_points_button.setToolTip(
            self._localizer.text("tablet.curve_pencil_mode_tooltip")
        )
        self._curve_pencil_points_button.clicked.connect(
            lambda _checked=False: self._select_curve_pencil_mode(CurvePencilMode.CONNECT_POINTS)
        )
        pencil_layout.addWidget(self._curve_pencil_points_button)
        self._curve_pencil_target_label = QLabel(self._localizer.text("tablet.curve_pencil_target"))
        pencil_layout.addWidget(self._curve_pencil_target_label)
        self._curve_pencil_selector = QComboBox()
        self._curve_pencil_selector.setMinimumWidth(280)
        self._curve_pencil_selector.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._curve_pencil_selector.setMinimumContentsLength(28)
        self._curve_pencil_selector.setToolTip(
            self._localizer.text("tablet.curve_pencil_selector_tooltip")
        )
        self._curve_pencil_selector.currentIndexChanged.connect(self._curve_pencil_target_changed)
        pencil_layout.addWidget(self._curve_pencil_selector, 1)
        self._curve_pencil_apply_button = QPushButton(
            self._localizer.text("tablet.curve_pencil_apply_points")
        )
        self._curve_pencil_apply_button.setToolTip(
            self._localizer.text("tablet.curve_pencil_apply_points_tooltip")
        )
        self._curve_pencil_apply_button.clicked.connect(self._apply_curve_pencil_points)
        pencil_layout.addWidget(self._curve_pencil_apply_button)
        self._curve_pencil_clear_button = QPushButton(
            self._localizer.text("tablet.curve_pencil_clear_points")
        )
        self._curve_pencil_clear_button.clicked.connect(self.cancel_curve_pencil_gesture)
        pencil_layout.addWidget(self._curve_pencil_clear_button)
        self._curve_pencil_undo_button = QPushButton(
            self._localizer.text("tablet.curve_pencil_undo")
        )
        self._curve_pencil_undo_button.setToolTip(
            self._localizer.text("tablet.curve_pencil_undo_tooltip")
        )
        self._curve_pencil_undo_button.clicked.connect(
            lambda _checked=False: self.curve_pencil_undo_requested.emit()
        )
        pencil_layout.addWidget(self._curve_pencil_undo_button)
        self._curve_pencil_redo_button = QPushButton(
            self._localizer.text("tablet.curve_pencil_redo")
        )
        self._curve_pencil_redo_button.setToolTip(
            self._localizer.text("tablet.curve_pencil_redo_tooltip")
        )
        self._curve_pencil_redo_button.clicked.connect(
            lambda _checked=False: self.curve_pencil_redo_requested.emit()
        )
        pencil_layout.addWidget(self._curve_pencil_redo_button)
        self._curve_pencil_status = QLabel(self._localizer.text("tablet.curve_pencil_inactive"))
        self._curve_pencil_status.setMinimumWidth(180)
        self._curve_pencil_status.setToolTip(self._localizer.text("tablet.curve_pencil_tooltip"))
        pencil_layout.addWidget(self._curve_pencil_status)
        self._curve_pencil_status.style().unpolish(self._curve_pencil_status)
        self._curve_pencil_status.style().polish(self._curve_pencil_status)
        self._curve_pencil_status.update()
        self._update_curve_pencil_bar_style()
        self._update_curve_pencil_mode_controls()
        self.set_curve_pencil_history_state(False, False)

        self._curve_pencil_scroll = QScrollArea()
        self._curve_pencil_scroll.setObjectName("tabletCurvePencilScroll")
        self._curve_pencil_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._curve_pencil_scroll.setWidgetResizable(True)
        self._curve_pencil_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self._curve_pencil_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._curve_pencil_scroll.setWidget(self._curve_pencil_bar)
        self._curve_pencil_scroll.setMinimumWidth(0)
        pencil_height = (
            self._curve_pencil_bar.sizeHint().height()
            + self._curve_pencil_scroll.horizontalScrollBar().sizeHint().height()
        )
        self._curve_pencil_scroll.setFixedHeight(pencil_height)

        self._vertical_scrollbar = QScrollBar(Qt.Orientation.Vertical)
        self._vertical_scrollbar.setObjectName("tabletDepthScrollBar")
        self._vertical_scrollbar.setAccessibleName(self._localizer.text("tablet.depth_scrollbar"))
        self._vertical_scrollbar.setMinimumWidth(18)
        self._vertical_scrollbar.setStyleSheet(
            "QScrollBar:vertical {background:#e2e8f0; width:18px; margin:2px;} "
            "QScrollBar::handle:vertical {background:#2563eb; min-height:42px; "
            "border-radius:5px; margin:1px 2px;} "
            "QScrollBar::handle:vertical:hover {background:#1d4ed8;} "
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0;}"
        )
        self._vertical_scrollbar.setRange(0, 0)
        self._vertical_scrollbar.valueChanged.connect(self._vertical_scrollbar_changed)
        self._mini_map = TabletMiniMap()
        self._mini_map.range_requested.connect(
            lambda top, bottom: self._apply_visible_depth(top, bottom, emit_change=True)
        )
        charts = QHBoxLayout()
        charts.setContentsMargins(0, 0, 0, 0)
        charts.setSpacing(0)
        charts.addWidget(self._scroll, 1)
        charts.addWidget(self._mini_map, 0)
        charts.addWidget(self._vertical_scrollbar)
        # Transient screen-only companion, not a saved or printable track.
        self._gis_profile_host = QWidget(self)
        self._gis_profile_host.setObjectName("tablet-gis-profile-panel")
        self._gis_profile_host.setMaximumWidth(360)
        self._gis_profile_layout = QVBoxLayout(self._gis_profile_host)
        self._gis_profile_layout.setContentsMargins(6, 4, 6, 4)
        self._gis_profile_context = QLabel(self._gis_profile_host)
        self._gis_profile_context.setTextFormat(Qt.TextFormat.PlainText)
        self._gis_profile_context.setWordWrap(True)
        self._gis_profile_layout.addWidget(self._gis_profile_context)
        self._gis_profile_close = QPushButton(self._localizer.text("common.close"), self._gis_profile_host)
        self._gis_profile_close.clicked.connect(self.clear_gis_profile)
        self._gis_profile_layout.addWidget(self._gis_profile_close)
        self._gis_profile_track: GisReferenceProfileTrack[
            CalibratedGisProfile | GisVshProfile | ArchieProfile
        ] | None = None
        self._gis_profile_archie_seal: ArchieTabletSourceSeal | None = None
        self._gis_profile_context_valid: Callable[[], bool] | None = None
        self._gis_profile_timer = QTimer(self)
        self._gis_profile_timer.setInterval(1000)
        self._gis_profile_timer.timeout.connect(self._sync_gis_profile_panel)
        self._gis_profile_host.hide()
        charts.addWidget(self._gis_profile_host)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        # Keep density and pencil access outside the horizontally scrolling
        # navigation controls, so both remain reachable at narrow widths.
        self._workspace_focus_active = False
        self._workspace_focus_button = QToolButton()
        self._workspace_focus_button.setObjectName("tabletWorkspaceFocusButton")
        self._workspace_focus_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self._workspace_focus_button.hide()
        self._screen_density = QComboBox()
        self._screen_density.setObjectName("tabletScreenDensity")
        for mode in ("auto", "compact", "full"):
            self._screen_density.addItem(
                self._localizer.text(f"tablet.screen_density_{mode}"), mode
            )
        self._screen_density.setToolTip(self._localizer.text("tablet.screen_density_hint"))
        self._screen_density.currentIndexChanged.connect(self._screen_density_changed)
        self._compact_pencil_button = QToolButton()
        self._compact_pencil_button.setObjectName("tabletCompactPencil")
        self._compact_pencil_button.setText(self._localizer.text("tablet.curve_pencil_button"))
        self._compact_pencil_button.setToolTip(self._localizer.text("tablet.curve_pencil_tooltip"))
        self._compact_pencil_button.clicked.connect(
            lambda _checked=False: self._curve_pencil_button.click()
        )
        navigation_row = QHBoxLayout()
        navigation_row.setContentsMargins(0, 0, 4, 0)
        navigation_row.setSpacing(4)
        navigation_row.addWidget(self._navigation_scroll, 1)
        navigation_row.addWidget(self._compact_pencil_button)
        navigation_row.addWidget(self._screen_density)
        navigation_row.addWidget(self._workspace_focus_button)
        root.addLayout(navigation_row)
        root.addWidget(self._curve_pencil_scroll)
        root.addLayout(charts, 1)
        self._sync_screen_controls()

    @property
    def gis_profile_track(self) -> GisReferenceProfileTrack[
        CalibratedGisProfile | GisVshProfile | ArchieProfile
    ] | None:
        return self._gis_profile_track

    def _update_gis_profile_context(self) -> None:
        track = self._gis_profile_track
        if track is None:
            return
        profile = track.profile
        if isinstance(profile, ArchieProfile):
            params = profile.coefficients
            context = (
                self._localizer.text(
                    "petro_reference.archie_evidence_summary",
                    method=profile.method_id, reviewer=profile.reviewer,
                    phi=profile.porosity_source, rt=profile.resistivity_source,
                    alignment=profile.alignment_reference or "",
                    water=profile.water_resistivity_reference,
                    applicability=profile.applicability_reference,
                )
                + "\n" + self._localizer.text(
                    "petro_reference.archie_parameters",
                    rw=format(params.formation_water_resistivity_ohm_m, ".12g"),
                    a=format(params.tortuosity_factor, ".12g"),
                    m=format(params.cementation_exponent, ".12g"),
                    n=format(params.saturation_exponent, ".12g"),
                )
                + "\n" + self._localizer.text("petro_reference.archie_notice")
            )
            self._gis_profile_context.setText(context)
            self._gis_profile_close.setText(self._localizer.text("common.close"))
            track.localizer = self._localizer
            track.setAccessibleName(self._localizer.text("petro_reference.archie_title"))
            track.update()
            return
        calibration = profile.calibration
        method_id = profile.method_id if isinstance(profile, GisVshProfile) else calibration.source.method_id
        context = self._localizer.text(
            "petro_reference.profile_context", method=method_id,
            curve=calibration.source.curve_key, calibration=calibration.calibration_id,
            top=format(profile.md_bounds[0], ".17g"), base=format(profile.md_bounds[1], ".17g"),
        ) + "\n" + self._localizer.text("petro_reference.profile_panel_notice")
        if isinstance(profile, GisVshProfile):
            context += (
                "\n" + self._localizer.text("petro_reference.vsh_reviewer") + ": " + profile.reviewer
                + "\n" + self._localizer.text("petro_reference.vsh_evidence") + ": "
                + profile.applicability_reference
                + "\n" + self._localizer.text("petro_reference.vsh_notice")
            )
        self._gis_profile_context.setText(context)
        self._gis_profile_close.setText(self._localizer.text("common.close"))
        track.localizer = self._localizer
        track.setAccessibleName(self._localizer.text("petro_reference.profile_track_title"))
        track.update()

    def show_gis_profile(self, profile: CalibratedGisProfile | GisVshProfile,
                         context_valid: Callable[[], bool]) -> bool:
        """Explicit, transient display; never insert a persistent track or curve."""
        if self._dataset is None or not context_valid():
            return False
        if isinstance(profile, GisVshProfile) and (
            profile.method_id != LINEAR_VSH_METHOD_ID
            or not profile.reviewer.strip() or not profile.applicability_reference.strip()
        ):
            return False
        if self.vertical_index_id != profile.calibration.source.axis_id:
            return False
        bounds = self.visible_depth_range
        if bounds is None or not bounds[0] < bounds[1]:
            return False
        try:
            validate_gis_reference_calibration(self._dataset, profile.calibration)
        except (ValueError, TypeError, OverflowError, KeyError):
            return False
        self.clear_gis_profile()
        track: GisReferenceProfileTrack[
            CalibratedGisProfile | GisVshProfile | ArchieProfile
        ] = GisReferenceProfileTrack(profile, self._localizer, self._gis_profile_host)
        track.set_visible_md_bounds(bounds)
        self._gis_profile_track = track
        self._gis_profile_context_valid = context_valid
        self._gis_profile_layout.insertWidget(1, track, 1)
        self._update_gis_profile_context()
        self._gis_profile_host.show()
        self._sync_gis_profile_panel()
        if self._gis_profile_track is not None:
            self._gis_profile_timer.start()
            return True
        return False

    def show_archie_profile(
        self, seal: ArchieTabletSourceSeal, context_valid: Callable[[], bool],
    ) -> bool:
        """Show an explicit, live-sealed Archie Sw snapshot, never a saved curve."""
        dataset = self._dataset
        if (
            dataset is None or not context_valid() or not seal.is_current(dataset)
            or self.vertical_index_id != seal.axis_id
        ):
            return False
        bounds = self.visible_depth_range
        if bounds is None or not bounds[0] < bounds[1]:
            return False
        self.clear_gis_profile()
        track: GisReferenceProfileTrack[
            CalibratedGisProfile | GisVshProfile | ArchieProfile
        ] = GisReferenceProfileTrack(seal.profile, self._localizer, self._gis_profile_host)
        track.set_visible_md_bounds(bounds)
        self._gis_profile_track = track
        self._gis_profile_archie_seal = seal
        self._gis_profile_context_valid = context_valid
        self._gis_profile_layout.insertWidget(1, track, 1)
        self._update_gis_profile_context()
        self._gis_profile_host.show()
        self._sync_gis_profile_panel()
        if self._gis_profile_track is None:
            return False
        self._gis_profile_timer.start()
        return True

    def clear_gis_profile(self) -> None:
        self._gis_profile_timer.stop()
        self._gis_profile_archie_seal = None
        track = self._gis_profile_track
        self._gis_profile_track = None
        self._gis_profile_context_valid = None
        self._gis_profile_host.hide()
        if track is not None:
            self._gis_profile_layout.removeWidget(track)
            track.hide()
            track.deleteLater()

    def _sync_gis_profile_panel(self) -> None:
        track = self._gis_profile_track
        if track is None:
            return
        dataset = self._dataset
        valid = self._gis_profile_context_valid
        bounds = self.visible_depth_range
        seal = self._gis_profile_archie_seal
        profile = track.profile
        if (
            dataset is None or valid is None or not valid()
            or bounds is None or not bounds[0] < bounds[1]
        ):
            self.clear_gis_profile()
            return
        try:
            if isinstance(profile, ArchieProfile):
                if (
                    seal is None or seal.profile is not profile
                    or self.vertical_index_id != seal.axis_id
                    or not seal.is_current(dataset)
                ):
                    self.clear_gis_profile()
                    return
            else:
                if self.vertical_index_id != profile.calibration.source.axis_id:
                    self.clear_gis_profile()
                    return
                validate_gis_reference_calibration(dataset, profile.calibration)
            if track._visible_md_bounds != bounds:
                track.set_visible_md_bounds(bounds)
        except (ValueError, TypeError, OverflowError, KeyError):
            self.clear_gis_profile()
            return
        # Exact MD only, including missing values. No nearest-row substitution.
        rows: tuple[CalibratedGisProfileRow | ArchieProfileRow, ...] = profile.rows
        selected = next((i for i, row in enumerate(rows)
                         if self._cursor_enabled and row.md_m == self._cursor_depth), None)
        if selected != track.selected_row:
            track.select_row(selected)

    def _compact_screen(self) -> bool:
        if self.property("geoworkbench-print-clone") or not hasattr(self, "_screen_density"):
            return False
        mode = str(self._screen_density.currentData())
        if self._workspace_focus_active and mode == "auto":
            return True
        return tablet_compact_screen(mode, self.width(), self.height())

    def set_workspace_focus_action(self, action: QAction) -> None:
        """Use MainWindow's single checkable action; standalone/print views omit it."""
        self._workspace_focus_button.setDefaultAction(action)
        self._workspace_focus_button.show()

    def set_workspace_focus_active(self, enabled: bool) -> None:
        self._workspace_focus_active = bool(enabled)
        self._sync_screen_controls()
        self._resize_restore_timer.start(0)

    def _sync_screen_controls(self) -> None:
        if not hasattr(self, "_compact_pencil_button"):
            return
        compact = self._compact_screen()
        print_clone = bool(self.property("geoworkbench-print-clone"))
        self._screen_density.setVisible(not print_clone)
        self._workspace_focus_button.setVisible(
            not print_clone and self._workspace_focus_button.defaultAction() is not None
        )
        # Never hide active tools, including pending points and commit errors.
        show_pencil = (
            not compact or self._curve_pencil_enabled
            or bool(self._curve_pencil_commit_error)
        )
        self._curve_pencil_scroll.setVisible(show_pencil)
        self._compact_pencil_button.setVisible(compact and not show_pencil)
        self._compact_pencil_button.setEnabled(self._curve_pencil_button.isEnabled())
        self._navigation_help_label.setVisible(not compact)
        self._axis_combo.setMinimumWidth(160 if compact else 220)
        self._range_label.setMinimumWidth(160 if compact else 220)
        self._span_combo.setMinimumWidth(100 if compact else 132)
        navigation = self._navigation_bar.layout()
        if navigation is not None:
            if compact:
                navigation.setContentsMargins(4, 2, 4, 2)
            else:
                navigation.setContentsMargins(6, 4, 6, 4)
        self._navigation_scroll.setFixedHeight(
            self._navigation_bar.sizeHint().height()
            + self._navigation_scroll.horizontalScrollBar().sizeHint().height()
        )

    def _screen_density_changed(self, _row: int) -> None:
        self._sync_screen_controls()
        # Reuse the existing resize restoration path; do not rebuild plots.
        self._resize_restore_timer.start(0)

    @property
    def print_language(self) -> AppLanguage:
        """Language of this tablet, including a detached print clone."""
        return self._localizer.language

    def set_language(self, language: AppLanguage) -> None:
        previous_localizer = self._localizer
        previous_default_type = previous_localizer.text("interpretations.default_type")
        current_span_data = self._span_combo.currentData()
        current_span_text = self._span_combo.currentText()

        self._localizer = Localizer.create(language)
        self._navigation_hint = self._localizer.text("tablet.depth_navigation_hint")
        self._navigation_help_label.setText(self._navigation_hint)
        self._navigation_help_label.setToolTip(self._navigation_hint)
        if self._interval_creation_type == previous_default_type:
            self._interval_creation_type = self._localizer.text("interpretations.default_type")

        for row, mode in enumerate(("auto", "compact", "full")):
            self._screen_density.setItemText(row, self._localizer.text(f"tablet.screen_density_{mode}"))
        self._screen_density.setToolTip(self._localizer.text("tablet.screen_density_hint"))
        self._compact_pencil_button.setText(self._localizer.text("tablet.curve_pencil_button"))
        self._compact_pencil_button.setToolTip(self._localizer.text("tablet.curve_pencil_tooltip"))
        self._vertical_axis_label.setText(self._localizer.text("tablet.vertical_axis"))
        self._goto_button.setText(self._localizer.text("tablet.goto"))
        self._zoom_in_button.setToolTip(self._localizer.text("tablet.zoom_in"))
        self._zoom_out_button.setToolTip(self._localizer.text("tablet.zoom_out"))
        self._page_up_button.setToolTip(self._localizer.text("tablet.page_up"))
        self._page_down_button.setToolTip(self._localizer.text("tablet.page_down"))
        self._fit_width_button.setText(self._localizer.text("tablet.fit_screen_width"))
        self._vertical_scrollbar.setAccessibleName(self._localizer.text("tablet.depth_scrollbar"))
        self._full_range_button.setText(self._localizer.text("tablet.full_range"))
        self._depth_span_label.setText(self._localizer.text("tablet.depth_span"))
        self._curve_pencil_button.setText(self._localizer.text("tablet.curve_pencil_button"))
        self._curve_pencil_button.setToolTip(self._localizer.text("tablet.curve_pencil_tooltip"))
        self._curve_pencil_mode_label.setText(self._localizer.text("tablet.curve_pencil_mode"))
        self._curve_pencil_mode_selector.setItemText(
            0, self._localizer.text("tablet.curve_pencil_mode_freehand")
        )
        self._curve_pencil_mode_selector.setItemText(
            1, self._localizer.text("tablet.curve_pencil_mode_points")
        )
        self._curve_pencil_freehand_button.setText(
            self._localizer.text("tablet.curve_pencil_mode_freehand_button")
        )
        self._curve_pencil_freehand_button.setToolTip(
            self._localizer.text("tablet.curve_pencil_mode_tooltip")
        )
        self._curve_pencil_points_button.setText(
            self._localizer.text("tablet.curve_pencil_mode_points_button")
        )
        self._curve_pencil_points_button.setToolTip(
            self._localizer.text("tablet.curve_pencil_mode_tooltip")
        )
        self._curve_pencil_mode_selector.setToolTip(
            self._localizer.text("tablet.curve_pencil_mode_tooltip")
        )
        self._curve_pencil_apply_button.setText(
            self._localizer.text("tablet.curve_pencil_apply_points")
        )
        self._curve_pencil_undo_button.setText(
            self._localizer.text("tablet.curve_pencil_undo")
        )
        self._curve_pencil_redo_button.setText(
            self._localizer.text("tablet.curve_pencil_redo")
        )
        self._curve_pencil_undo_button.setToolTip(
            self._localizer.text("tablet.curve_pencil_undo_tooltip")
        )
        self._curve_pencil_redo_button.setToolTip(
            self._localizer.text("tablet.curve_pencil_redo_tooltip")
        )
        self._curve_pencil_apply_button.setToolTip(
            self._localizer.text("tablet.curve_pencil_apply_points_tooltip")
        )
        self._curve_pencil_clear_button.setText(
            self._localizer.text("tablet.curve_pencil_clear_points")
        )
        self._curve_pencil_target_label.setText(self._localizer.text("tablet.curve_pencil_target"))
        self._curve_pencil_selector.setToolTip(
            self._localizer.text("tablet.curve_pencil_selector_tooltip")
        )
        self._curve_pencil_status.setToolTip(self._localizer.text("tablet.curve_pencil_tooltip"))
        self._update_curve_pencil_status()

        self._span_combo.blockSignals(True)
        try:
            self._span_combo.clear()
            for span in DEPTH_VIEW_SPAN_PRESETS:
                self._span_combo.addItem(
                    f"{span:g} {self._vertical_span_unit()}",
                    span,
                )
            self._span_combo.addItem(
                self._localizer.text("tablet.depth_span_custom"),
                None,
            )
            selected_row = self._span_combo.findData(current_span_data)
            if selected_row >= 0:
                self._span_combo.setCurrentIndex(selected_row)
            elif current_span_text:
                self._span_combo.setEditText(current_span_text)
        finally:
            self._span_combo.blockSignals(False)
        self._span_combo.setToolTip(self._localizer.text("tablet.depth_span_tooltip"))

        # Language changes must not destroy and immediately rebuild the native
        # pyqtgraph scene. On Windows that can race deferred graphics teardown
        # and crash in PlotItem.__init__ (0xC0000005). Only captions, tooltips
        # and localized overlays change; data/curve geometry stays untouched.
        self._retranslate_rendered_view()
        self._update_gis_profile_context()
        self._sync_screen_controls()
        self._resize_restore_timer.start(0)

    def _retranslate_rendered_view(self) -> None:
        """Relabel existing plots in place while retaining Qt plot ownership."""
        self._refresh_axis_selector()
        descriptor = self._axis_descriptor()
        for entry in self._rendered.values():
            definition = entry.definition
            title = self._localized_track_title(definition)
            if definition.kind is TrackKind.DEPTH:
                axis_label = (
                    self._localizer.text("tablet.track.time")
                    if descriptor is not None and descriptor.is_time
                    else self._localizer.text("tablet.track.depth")
                )
                unit = (
                    descriptor.unit if descriptor is not None
                    else self._localizer.text("tablet.depth_span_unit")
                )
                title = f"{axis_label}, {unit}" if unit else axis_label
            entry.widget.title.setText(title)
            if definition.kind is TrackKind.LITHOLOGY:
                hint = self._localizer.text("lithology.drag_hint")
            elif definition.kind in {
                TrackKind.CUTTINGS, TrackKind.CALCIMETRY, TrackKind.LBA,
            }:
                hint = self._localizer.text("cuttings.drag_hint")
            elif definition.kind in {TrackKind.TEXT, TrackKind.INTERPRETATION}:
                hint = self._localizer.text("description.drag_hint")
            elif definition.kind in {
                TrackKind.DEPTH, TrackKind.CURVE, TrackKind.GAS, TrackKind.DEXP,
            }:
                hint = (
                    f"{self._navigation_hint}\\n"
                    f"{self._localizer.text('statistics.drag_hint')}"
                )
            else:
                hint = self._navigation_hint
            entry.widget.title.setToolTip(hint)
            if entry.plot is not None:
                entry.plot.setToolTip(hint)
        self._refresh_curve_pencil_targets()
        self._refresh_annotation_overlay()
        self._update_navigation_controls()

    @property
    def layout_model(self) -> TabletLayout:
        return self._layout_model

    def print_density_samples(self) -> tuple[TabletPrintDensitySample, ...]:
        """Snapshot actual live geometry, preserved by detached print clones."""
        if self._print_source_density_samples is not None:
            return self._print_source_density_samples
        samples: list[TabletPrintDensitySample] = []
        for item in self.printable_tracks():
            if item.plot is None:
                continue
            view = item.plot.getViewBox()
            start, end = sorted(float(value) for value in view.viewRange()[1])
            samples.append(TabletPrintDensitySample(
                item.definition.track_id, item.widget.height(), float(view.height()), start, end,
            ))
        return tuple(samples)

    def printable_tracks(self) -> tuple[RenderedTrack, ...]:
        """Return every currently rendered visible track in form order.

        Printing must not use the horizontal scroll viewport because it clips
        columns located outside the screen.  This method exposes the complete
        rendered form while keeping the internal mapping private.
        """

        return tuple(
            rendered
            for definition in self._layout_model.visible_tracks()
            if (rendered := self._rendered.get(definition.track_id)) is not None
        )

    def supports_rock_description_appendix(self) -> bool:
        """Only use original metre MD coordinates, never inferred axis mapping."""
        dataset = self._dataset
        index = self._vertical_index()
        return bool(
            dataset is not None and index is not None
            and index.index_type is IndexType.MD and index.role is IndexRole.DEPTH
            and isinstance(index.unit, str)
            and index.unit.strip().casefold() in {"m", "м", "meter", "metre"}
            and np.shares_memory(index.values, dataset.depth)
            and dataset.depth_domain is DepthDomain.MD
        )

    def printable_rock_description_entries(
        self, top: float, bottom: float, language: AppLanguage,
    ) -> tuple[RockDescriptionEntry, ...]:
        if not self.supports_rock_description_appendix():
            raise ValueError("Full rock descriptions require original metre MD coordinates")
        return collect_rock_description_entries(
            cuttings=self._cuttings, lithology=self._lithology,
            top_depth=top, bottom_depth=bottom, language=language.value,
        )

    @property
    def vertical_index_id(self) -> str | None:
        index = self._vertical_index()
        return index.index_id if index is not None else None

    @property
    def printable_depth_axis_type(self) -> IndexType | None:
        index = self._vertical_index()
        return index.index_type if index is not None and index.role is IndexRole.DEPTH else None

    @property
    def vertical_axis_is_time(self) -> bool:
        index = self._vertical_index()
        return index is not None and index.role is IndexRole.TIME

    def printable_vertical_range(self) -> tuple[float, float] | None:
        """Return the complete active depth/time domain for paged printing."""

        return self._axis_bounds()

    @property
    def printable_vertical_unit(self) -> str:
        descriptor = self._axis_descriptor()
        return descriptor.unit if descriptor is not None else ""

    @property
    def printable_vertical_label(self) -> str:
        descriptor = self._axis_descriptor()
        return descriptor.label if descriptor is not None else self._localizer.text("print.depth")

    @property
    def _geometry_cache(self) -> CurveGeometryCache:
        return self._render_state.geometry_cache

    @property
    def _static_layer_cache(self) -> StaticLayerCache:
        return self._render_state.static_layer_cache

    @property
    def _dirty_registry(self) -> TrackDirtyRegistry:
        return self._render_state.dirty_registry

    @property
    def _overlay_layers(self) -> OverlayLayerManager:
        return self._render_state.overlay_layers

    def geometry_cache_stats(self) -> GeometryCacheStats:
        return self._render_state.geometry_stats()

    def static_layer_cache_stats(self) -> StaticLayerCacheStats:
        return self._render_state.static_layer_stats()

    def dirty_render_stats(self) -> DirtyRenderStats:
        return self._render_state.dirty_stats()

    def overlay_layer_stats(self) -> OverlayLayerStats:
        return self._render_state.overlay_stats()

    def overlay_dirty_layers(self) -> tuple[OverlayLayerKind, ...]:
        return self._overlay_layers.dirty_layers()

    def set_overlay_visible(self, kind: OverlayLayerKind, visible: bool) -> bool:
        return self._overlay_layers.set_visible(kind, visible)

    def overlay_visible(self, kind: OverlayLayerKind) -> bool:
        return self._overlay_layers.is_visible(kind)

    def set_overlay_z_value(self, kind: OverlayLayerKind, z_value: float) -> bool:
        return self._overlay_layers.set_z_value(kind, z_value)

    def invalidate_track(self, track_id: str, reason: DirtyReason) -> None:
        rendered = self._rendered.get(track_id)
        if rendered is None:
            return
        self._render_state.invalidate_track(
            track_id,
            reason,
            curve_ids=tuple(rendered.curve_items or ()),
        )

    def refresh_dirty_tracks(self) -> int:
        dirty = self._dirty_registry.consume()
        updated = 0
        for track_id, reasons in dirty.items():
            rendered = self._rendered.get(track_id)
            if rendered is None:
                continue
            if reasons & DirtyReason.LAYOUT:
                # Topology/order changes still require a complete rebuild.
                self.refresh_view()
                return len(self._rendered)
            self._refresh_rendered_track(rendered, reasons)
            updated += 1
        self._dirty_registry.record_partial_update(updated)
        return updated

    def refresh_track(self, track_id: str, reason: DirtyReason) -> bool:
        if track_id not in self._rendered:
            return False
        self.invalidate_track(track_id, reason)
        return self.refresh_dirty_tracks() == 1

    def available_vertical_indexes(self) -> tuple[str, ...]:
        if self._dataset is None:
            return ()
        return tuple(
            index.index_id
            for index in self._dataset.indexes.values()
            if index.role in {IndexRole.DEPTH, IndexRole.TIME}
            and np.count_nonzero(np.isfinite(self._index_numeric_values(index))) >= 2
        )

    def set_vertical_index(self, index_id: str, *, emit_signal: bool = False) -> bool:
        if self._dataset is None or index_id not in self._dataset.indexes:
            return False
        index = self._dataset.indexes[index_id]
        if index.role not in {IndexRole.DEPTH, IndexRole.TIME}:
            return False
        changed = self._layout_mutations.set_vertical_index(index_id)
        if not changed:
            return False
        self._cursor_depth = None
        self.clear_gis_profile()
        self.refresh_view()
        if emit_signal:
            self.vertical_index_changed.emit(index_id)
        return True

    def format_vertical_value(self, value: float) -> str:
        return self._format_axis_value(value)

    def show_full_vertical_range(self) -> bool:
        bounds = self._axis_bounds()
        if bounds is None:
            return False
        return self._apply_visible_depth(*bounds, emit_change=True)

    def go_to_vertical_value(self, value: float) -> bool:
        bounds = self._axis_bounds()
        current = self.visible_depth_range
        if bounds is None or not np.isfinite(value):
            return False
        data_top, data_bottom = bounds
        bounded = min(max(float(value), data_top), data_bottom)
        data_span = data_bottom - data_top
        if current is None or current[1] - current[0] >= data_span * 0.999999:
            span = max(data_span * 0.2, data_span / 100_000.0)
        else:
            span = current[1] - current[0]
        return self._apply_visible_depth(
            bounded - span / 2.0, bounded + span / 2.0, emit_change=True
        )

    @property
    def rendered_track_ids(self) -> tuple[str, ...]:
        return tuple(self._rendered)

    def refresh_group_headers(self) -> None:
        """Refresh only merged group captions after a group-title edit."""

        self._rebuild_group_headers()
        self._synchronize_track_heights()
        current = self.visible_depth_range
        if current is not None:
            self._synchronize_depth_ranges(*current)
            self._synchronize_vertical_rulers(*current)
            self._update_lithology_text_visibility(*current)
            self._update_stratigraphy_text_visibility(*current)
        self._sync_annotation_overlay_geometry()
        self._update_navigation_controls()

    @property
    def group_header_titles(self) -> tuple[str, ...]:
        """Return merged visible form-section captions in screen order."""
        titles: list[str] = []
        for index in range(self._group_header_layout.count()):
            item = self._group_header_layout.itemAt(index)
            label = item.widget() if item is not None else None
            if isinstance(label, QLabel):
                titles.append(label.text().strip())
        return tuple(titles)

    def legend_labels(self, track_id: str) -> tuple[str, ...]:
        try:
            return self._rendered[track_id].legend_labels
        except KeyError as exc:
            raise KeyError(f"Трек не отрисован: {track_id}") from exc

    def rendered_curve_point_count(self, track_id: str, mnemonic: str) -> int:
        rendered = self._rendered.get(track_id)
        if rendered is None or rendered.curve_items is None or mnemonic not in rendered.curve_items:
            raise KeyError(f"Кривая не отрисована: {track_id}/{mnemonic}")
        x_values, _ = rendered.curve_items[mnemonic].getData()
        return 0 if x_values is None else len(x_values)

    def rendered_annotation_ids(self, track_id: str) -> tuple[str, ...]:
        rendered = self._rendered.get(track_id)
        if rendered is None:
            raise KeyError(f"Трек не отрисован: {track_id}")
        annotation_ids: list[str] = []
        visible_ids = set(self._annotation_overlay.annotation_ids)
        for canvas_item in self._canvas_objects:
            if not is_annotation_object(canvas_item):
                continue
            record = annotation_from_canvas(canvas_item)
            if record.annotation_id not in visible_ids:
                continue
            target = self._annotation_target_track(record)
            if target is rendered:
                annotation_ids.append(record.annotation_id)
        return tuple(annotation_ids)

    def rendered_annotation_item(
        self, annotation_id: str
    ) -> TabletAnnotationItem | None:
        return self._annotation_overlay.annotation_item(annotation_id)

    def rendered_lithology_ids(self, track_id: str) -> tuple[str, ...]:
        rendered = self._rendered.get(track_id)
        if rendered is None:
            raise KeyError(f"Трек не отрисован: {track_id}")
        return tuple((rendered.lithology_items or {}).keys())

    def rendered_lithology_codes(self, track_id: str) -> tuple[str, ...]:
        rendered = self._rendered.get(track_id)
        if rendered is None:
            raise KeyError(f"Трек не отрисован: {track_id}")
        return tuple(item.toPlainText() for item in (rendered.lithology_label_items or {}).values())

    def rendered_lithology_descriptions(self, track_id: str) -> tuple[str, ...]:
        rendered = self._rendered.get(track_id)
        if rendered is None:
            raise KeyError(f"Трек не отрисован: {track_id}")
        return tuple(
            item.toPlainText() for item in (rendered.lithology_description_items or {}).values()
        )

    def visible_lithology_text_ids(self, track_id: str) -> tuple[str, ...]:
        rendered = self._rendered.get(track_id)
        if rendered is None:
            raise KeyError(f"Трек не отрисован: {track_id}")
        items = rendered.lithology_label_items or rendered.lithology_description_items or {}
        return tuple(interval_id for interval_id, item in items.items() if item.isVisible())

    @property
    def _interval_edit_mode(self) -> IntervalEditMode:
        return self._interval_editing.mode

    @_interval_edit_mode.setter
    def _interval_edit_mode(self, value: IntervalEditMode) -> None:
        self._interval_editing.mode = value

    @property
    def _interval_creation_type(self) -> str:
        return self._interval_editing.creation_type

    @_interval_creation_type.setter
    def _interval_creation_type(self, value: str) -> None:
        self._interval_editing.creation_type = value

    @property
    def _interval_gesture(self) -> _IntervalGesture | None:
        return self._interval_editing.gesture

    @_interval_gesture.setter
    def _interval_gesture(self, value: _IntervalGesture | None) -> None:
        self._interval_editing.gesture = value

    @property
    def interval_edit_mode(self) -> IntervalEditMode:
        return self._interval_edit_mode

    @property
    def interval_preview_range(self) -> tuple[float, float] | None:
        preview = self._gesture_result()
        if preview is None:
            return None
        return preview.top_depth, preview.bottom_depth

    @property
    def lithology_preview_range(self) -> tuple[float, float] | None:
        preview = self._lithology_gesture_result()
        if preview is None:
            return None
        return preview.top_depth, preview.bottom_depth

    @property
    def sample_preview_range(self) -> tuple[float, float] | None:
        gesture = self._sample_gesture
        if gesture is None:
            return None
        preview = normalize_drag_range(
            gesture.start_depth,
            gesture.current_depth,
            minimum_span=self._minimum_depth_span(),
        )
        if preview is None:
            return None
        return preview.top_depth, preview.bottom_depth

    def set_interval_edit_mode(self, mode: IntervalEditMode | str) -> None:
        requested = IntervalEditMode(mode)
        if requested is self._interval_edit_mode:
            return
        self.cancel_interval_interaction()
        self._interval_editing.set_mode(requested)
        for rendered in self._rendered.values():
            if rendered.definition.kind is TrackKind.INTERPRETATION and rendered.plot is not None:
                cursor = (
                    Qt.CursorShape.CrossCursor
                    if requested is IntervalEditMode.CREATE
                    else Qt.CursorShape.SizeVerCursor
                    if requested is IntervalEditMode.RESIZE
                    else Qt.CursorShape.ArrowCursor
                )
                rendered.plot.viewport().setCursor(cursor)

    def set_interval_creation_type(self, interval_type: str) -> None:
        self._interval_editing.set_creation_type(interval_type)

    @property
    def _selected_interpretation_id(self) -> str | None:
        return self._interpretation_selection.interpretation_id

    @_selected_interpretation_id.setter
    def _selected_interpretation_id(self, value: str | None) -> None:
        self._interpretation_selection.set_interpretation(value)

    @property
    def _selected_interval_id(self) -> str | None:
        return self._interpretation_selection.interval_id

    @property
    def selected_interpretation_id(self) -> str | None:
        return self._interpretation_selection.interpretation_id

    @property
    def selected_interval_id(self) -> str | None:
        return self._interpretation_selection.interval_id

    def rendered_interpretation_ids(self, track_id: str) -> tuple[str, ...]:
        rendered = self._rendered.get(track_id)
        if rendered is None:
            raise KeyError(f"Трек не отрисован: {track_id}")
        return tuple((rendered.interpretation_items or {}).keys())

    def set_interpretations(
        self,
        interpretations: list[WellInterpretation],
        selected_interpretation_id: str | None = None,
        *,
        refresh: bool = True,
    ) -> None:
        self._interpretations = tuple(interpretations)
        available_ids = {item.interpretation_id for item in self._interpretations}
        requested = selected_interpretation_id or self._selected_interpretation_id
        if requested not in available_ids:
            requested = (
                self._interpretations[0].interpretation_id if self._interpretations else None
            )
        self._interpretation_selection.set_interpretation(requested)
        current = self._current_interpretation()
        valid_interval_ids = (
            {item.interval_id for item in current.intervals}
            if current is not None
            else set()
        )
        if self._interpretation_selection.retain_interval(valid_interval_ids):
            self._overlay_layers.mark_dirty(OverlayLayerKind.SELECTION)
            self.selection_changed.emit(self._selection.snapshot())
        if refresh:
            self.refresh_interpretations()

    def refresh_interpretations(self) -> None:
        """Refresh interpretation graphics without rebuilding existing PlotWidgets."""

        expected_ids = {
            definition.track_id
            for definition in self._layout_model.visible_tracks()
            if definition.kind is TrackKind.INTERPRETATION
        }
        rendered_ids = {
            track_id
            for track_id, rendered in self._rendered.items()
            if rendered.definition.kind is TrackKind.INTERPRETATION
        }
        if expected_ids != rendered_ids:
            self.refresh_view()
            return
        for track_id in expected_ids:
            rendered = self._rendered.get(track_id)
            if rendered is None or rendered.plot is None:
                self.refresh_view()
                return
            previous_lane_count = max(
                1,
                len(set((rendered.interpretation_lanes or {}).values())),
            )
            self._clear_interpretation_graphics(rendered)
            items, lanes = self._populate_interpretation(
                rendered.widget,
                rendered.definition,
            )
            rendered.interpretation_items = items
            rendered.interpretation_lanes = lanes
            self._register_interpretation_overlays(rendered)
            lane_count = max(1, len(set(lanes.values())))
            if lane_count != previous_lane_count:
                self._refresh_interpretation_descriptions(rendered)
        self._synchronize_track_header_bands()
        self._synchronize_track_heights()
        self._sync_annotation_overlay_geometry()
        self._refresh_annotation_overlay_anchors()
        current = self.visible_depth_range
        if current is not None:
            self._update_lithology_text_visibility(*current)
        self._apply_interpretation_selection_style()

    def _refresh_interpretation_descriptions(self, rendered: RenderedTrack) -> None:
        """Rebuild cuttings description geometry after interpretation lane changes."""

        if rendered.plot is None:
            rendered.lithology_description_items = {}
            rendered.description_frames = {}
            return
        track_id = rendered.definition.track_id
        for text_item in (rendered.lithology_description_items or {}).values():
            self._overlay_layers.unregister(
                OverlayLayerKind.ANNOTATION,
                track_id,
                text_item,
            )
            rendered.plot.removeItem(text_item)
        for frame in (rendered.description_frames or {}).values():
            rendered.plot.removeItem(frame)
        (
            rendered.lithology_description_items,
            rendered.description_frames,
        ) = self._populate_lithology_descriptions(
            rendered.widget,
            rendered.definition,
        )
        for text_item in (rendered.lithology_description_items or {}).values():
            self._overlay_layers.register(
                OverlayLayerKind.ANNOTATION,
                track_id,
                text_item,
            )

    def _clear_interpretation_graphics(self, rendered: RenderedTrack) -> None:
        if rendered.plot is None:
            rendered.interpretation_items = {}
            rendered.interpretation_lanes = {}
            return
        track_id = rendered.definition.track_id
        for items in (rendered.interpretation_items or {}).values():
            for graphics_item in items:
                if isinstance(graphics_item, pg.TextItem):
                    kind = OverlayLayerKind.ANNOTATION
                else:
                    kind = OverlayLayerKind.MARKER
                overlay_item = cast(OverlayItem, graphics_item)
                self._overlay_layers.unregister(kind, track_id, overlay_item)
                rendered.plot.removeItem(graphics_item)
        rendered.interpretation_items = {}
        rendered.interpretation_lanes = {}

    def _register_interpretation_overlays(self, rendered: RenderedTrack) -> None:
        track_id = rendered.definition.track_id
        for items in (rendered.interpretation_items or {}).values():
            for graphics_item in items:
                if not hasattr(graphics_item, "setZValue") or not hasattr(
                    graphics_item, "setVisible"
                ):
                    continue
                kind = (
                    OverlayLayerKind.ANNOTATION
                    if isinstance(graphics_item, pg.TextItem)
                    else OverlayLayerKind.MARKER
                )
                self._overlay_layers.register(kind, track_id, graphics_item)

    def set_selected_interpretation(
        self, interpretation_id: str | None, *, emit_signal: bool = False
    ) -> bool:
        if interpretation_id is not None and not any(
            item.interpretation_id == interpretation_id for item in self._interpretations
        ):
            return False
        changed = self._interpretation_selection.set_interpretation(interpretation_id)
        current = self._current_interpretation()
        valid_interval_ids = (
            {item.interval_id for item in current.intervals}
            if current is not None
            else set()
        )
        if self._interpretation_selection.retain_interval(valid_interval_ids):
            self._overlay_layers.mark_dirty(OverlayLayerKind.SELECTION)
            self.selection_changed.emit(self._selection.snapshot())
        if changed:
            self.refresh_interpretations()
            if emit_signal and interpretation_id is not None:
                self.interpretation_selected.emit(interpretation_id)
        return changed

    def set_selected_interval(
        self,
        interpretation_id: str,
        interval_id: str,
        *,
        emit_signal: bool = False,
    ) -> bool:
        interpretation = next(
            (item for item in self._interpretations if item.interpretation_id == interpretation_id),
            None,
        )
        if interpretation is None or not any(
            item.interval_id == interval_id for item in interpretation.intervals
        ):
            return False
        change = self._interpretation_selection.select_interval(
            interpretation_id,
            interval_id,
        )
        if change.selection_changed:
            self._overlay_layers.mark_dirty(OverlayLayerKind.SELECTION)
            self.selection_changed.emit(self._selection.snapshot())
        if change.interpretation_changed:
            self.refresh_view()
        else:
            self._apply_interpretation_selection_style()
        if emit_signal and change.changed:
            self.interval_selected.emit(interpretation_id, interval_id)
        return change.changed

    def clear_interval_selection(self, *, emit_signal: bool = False) -> bool:
        if not self._interpretation_selection.clear_interval():
            return False
        self._overlay_layers.mark_dirty(OverlayLayerKind.SELECTION)
        self.selection_changed.emit(self._selection.snapshot())
        self._apply_interpretation_selection_style()
        if emit_signal:
            self.interval_selection_cleared.emit()
        return True

    def _current_interpretation(self) -> WellInterpretation | None:
        return next(
            (
                item
                for item in self._interpretations
                if item.interpretation_id == self._selected_interpretation_id
            ),
            None,
        )

    @property
    def selection_snapshot(self) -> SelectionSnapshot:
        return self._selection.snapshot()

    def select_track(
        self,
        track_id: str,
        *,
        additive: bool = False,
        toggle: bool = False,
        emit_signal: bool = True,
    ) -> bool:
        if track_id not in {track.track_id for track in self._layout_model.tracks}:
            return False
        changed = self._selection.select(
            SelectionRef(SelectableKind.TRACK, track_id, track_id),
            additive=additive,
            toggle=toggle,
        )
        if changed:
            self._overlay_layers.mark_dirty(OverlayLayerKind.SELECTION)
            self._apply_track_selection_style()
            self._apply_curve_selection_style()
            if emit_signal:
                self.selection_changed.emit(self._selection.snapshot())
                self.track_selected.emit(track_id)
        return changed

    def select_curve(
        self,
        track_id: str,
        mnemonic: str,
        *,
        additive: bool = False,
        toggle: bool = False,
        emit_signal: bool = True,
    ) -> bool:
        try:
            definition = self._layout_model.track_by_id(track_id)
        except KeyError:
            return False
        if mnemonic not in definition.curve_mnemonics:
            return False
        changed = self._selection.select(
            SelectionRef(SelectableKind.CURVE, mnemonic, track_id),
            additive=additive,
            toggle=toggle,
        )
        if changed:
            self._overlay_layers.mark_dirty(OverlayLayerKind.SELECTION)
            self._apply_curve_selection_style()
            if emit_signal:
                self.selection_changed.emit(self._selection.snapshot())
                self.curve_selected.emit(track_id, mnemonic)
        return changed

    def clear_selection(self, *, emit_signal: bool = True) -> bool:
        changed = self._selection.clear()
        if changed:
            self._overlay_layers.mark_dirty(OverlayLayerKind.SELECTION)
            self._apply_track_selection_style()
            self._apply_curve_selection_style()
            self._apply_interpretation_selection_style()
            if emit_signal:
                self.selection_changed.emit(self._selection.snapshot())
        return changed

    def _track_selected_from_widget(self, track_id: str) -> None:
        self._selected_track_id = track_id
        modifiers = QApplication.keyboardModifiers()
        additive = bool(
            modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        )
        toggle = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
        self.select_track(track_id, additive=additive, toggle=toggle, emit_signal=True)

    @property
    def can_undo_interaction(self) -> bool:
        return self._interaction_history.can_undo

    @property
    def can_redo_interaction(self) -> bool:
        return self._interaction_history.can_redo

    def undo_interaction(self) -> bool:
        return self._interaction_history.undo()

    def redo_interaction(self) -> bool:
        return self._interaction_history.redo()

    def _track_display_width(self, definition: TrackDefinition) -> int:
        rendered = self._rendered.get(definition.track_id)
        if rendered is not None and isinstance(rendered.widget, TabletTrackWidget):
            return rendered.widget.display_width
        descriptor = self._axis_descriptor()
        return effective_track_width(
            definition,
            axis_role=descriptor.role if descriptor is not None else None,
            axis_type=descriptor.index_type if descriptor is not None else None,
        )

    def _update_track_canvas_width(self) -> int:
        visible = self._layout_model.visible_tracks()
        if self._rendered and not self._annotation_print_mode:
            descriptor = self._axis_descriptor()
            widths = [
                effective_track_width(
                    track,
                    axis_role=descriptor.role if descriptor is not None else None,
                    axis_type=descriptor.index_type if descriptor is not None else None,
                )
                for track in visible
            ]
            natural = horizontal_track_extent(widths, spacing=self._tracks_layout.spacing())
            available = self._scroll.viewport().width()
            if self._fit_width_button.isChecked() and len(widths) > 1 and 0 < natural < available:
                extra = available - natural
                weight = sum(widths)
                widths = [width + round(extra * width / weight) for width in widths]
                widths[-1] += available - horizontal_track_extent(
                    widths, spacing=self._tracks_layout.spacing()
                )
            for definition, width in zip(visible, widths, strict=True):
                rendered = self._rendered.get(definition.track_id)
                if rendered is not None and rendered.widget.display_width != width:
                    rendered.widget.set_track_width(width)
        total_width = horizontal_track_extent(
            (self._track_display_width(track) for track in visible),
            spacing=self._tracks_layout.spacing(),
        )
        self._container.setFixedWidth(max(total_width, 1))
        self._tracks_container.setFixedWidth(max(total_width, 1))
        return total_width

    def _fit_tracks_to_screen(self) -> None:
        if not self._rendered:
            return
        self._update_track_canvas_width()
        self._rebuild_group_headers()
        self._synchronize_track_header_bands()

    def _resize_track_from_widget(self, track_id: str, new_width: int) -> None:
        if self._fit_width_button.isChecked():
            self._fit_width_button.setChecked(False)
        try:
            definition = self._layout_model.track_by_id(track_id)
        except KeyError:
            return
        old_width = definition.width
        if old_width == new_width:
            return

        def apply(width: int) -> None:
            self.track_width_change_requested.emit(track_id, width)
            if definition.width != width:
                self._layout_mutations.set_track_width(track_id, width)
            rendered = self._rendered.get(track_id)
            if rendered is not None:
                descriptor = self._axis_descriptor()
                rendered.widget.set_track_width(
                    effective_track_width(
                        definition,
                        axis_role=descriptor.role if descriptor is not None else None,
                        axis_type=descriptor.index_type if descriptor is not None else None,
                    )
                )
            self._update_track_canvas_width()
            self._rebuild_group_headers()
            self.invalidate_track(track_id, DirtyReason.STATIC)
            self.refresh_dirty_tracks()
            # The plot viewport receives its final width on the next Qt layout
            # pass. Re-fit interval text against that real width, including
            # resize operations that do not resize the whole tablet widget.
            self._resize_restore_timer.start(0)

        self._interaction_history.execute(
            CallbackCommand(
                description=f"resize track {track_id}",
                _redo_callback=lambda: apply(new_width),
                _undo_callback=lambda: apply(old_width),
            )
        )

    def _start_track_header_drag(self, track_id: str, global_x: int) -> None:
        try:
            source_index = self._layout_model.tracks.index(self._layout_model.track_by_id(track_id))
        except (KeyError, ValueError):
            return
        self._header_drag = TrackHeaderDrag(track_id, source_index, global_x)
        self.select_track(track_id, emit_signal=True)

    def _move_track_header_drag(self, track_id: str, global_x: int) -> None:
        if self._header_drag is None or self._header_drag.track_id != track_id:
            return
        rendered = self._rendered.get(track_id)
        if rendered is not None:
            rendered.widget.title.setStyleSheet(
                rendered.widget.title.styleSheet() + " background: #dbeafe;"
            )

    def _track_center_positions(
        self, *, exclude_track_id: str | None = None
    ) -> tuple[tuple[int, int], ...]:
        centers: list[tuple[int, int]] = []
        for layout_index, definition in enumerate(self._layout_model.tracks):
            if definition.track_id == exclude_track_id or definition.kind is TrackKind.DEPTH:
                continue
            rendered = self._rendered.get(definition.track_id)
            if rendered is None:
                continue
            widget = rendered.widget
            center_x = widget.mapToGlobal(QPoint(widget.width() // 2, 0)).x()
            centers.append((layout_index, center_x))
        return tuple(centers)

    def _finish_track_header_drag(self, track_id: str, global_x: int) -> None:
        gesture = self._header_drag
        self._header_drag = None
        if gesture is None or gesture.track_id != track_id:
            return
        target_index = gesture.target_index(
            global_x, self._track_center_positions(exclude_track_id=track_id)
        )
        if target_index == gesture.source_index:
            self._apply_track_selection_style()
            return

        self.move_track_with_history(track_id, target_index, source_index=gesture.source_index)

    def move_track_with_history(
        self, track_id: str, target_index: int, *, source_index: int | None = None
    ) -> bool:
        try:
            definition = self._layout_model.track_by_id(track_id)
            current_index = self._layout_model.tracks.index(definition)
        except (KeyError, ValueError):
            return False
        original_index = current_index if source_index is None else source_index
        bounded_target = max(0, min(int(target_index), len(self._layout_model.tracks) - 1))
        if bounded_target == current_index:
            return False

        def move(index: int) -> None:
            self.track_order_change_requested.emit(track_id, index)
            current = self._layout_model.tracks.index(
                self._layout_model.track_by_id(track_id)
            )
            if current != index:
                self._layout_mutations.move_track_to_index(track_id, index)
            if not self._reorder_rendered_tracks():
                self.refresh_view()
            self.select_track(track_id, emit_signal=False)

        self._interaction_history.execute(
            CallbackCommand(
                description=f"move track {track_id}",
                _redo_callback=lambda: move(bounded_target),
                _undo_callback=lambda: move(original_index),
            )
        )
        return True

    def _reorder_rendered_tracks(self) -> bool:
        """Apply an order-only layout change without rebuilding chart widgets."""

        requested_ids = tuple(
            definition.track_id for definition in self._layout_model.visible_tracks()
        )
        plan = self._track_lifecycle.plan(tuple(self._rendered), requested_ids)
        if not plan.can_reorder_in_place:
            return False
        reordered = self._track_lifecycle.reorder_retained(self._rendered, plan)
        for index, track_id in enumerate(plan.ordered_ids):
            self._tracks_layout.insertWidget(index, reordered[track_id].widget)
        self._rendered = reordered
        self._rebuild_group_headers()
        self._synchronize_track_header_bands()
        self._synchronize_track_heights()
        self._apply_track_selection_style()
        self._apply_curve_selection_style()
        self._refresh_curve_pencil_targets()
        self._sync_annotation_overlay_geometry()
        self._refresh_annotation_overlay_anchors()
        self._resize_restore_timer.start(0)
        return True

    def hit_test_header(self, track_id: str, local_x: float, local_y: float) -> HitResult | None:
        rendered = self._rendered.get(track_id)
        if rendered is None:
            return None
        title = rendered.widget.title
        if 0.0 <= local_x <= title.width() and 0.0 <= local_y <= title.height():
            return HitResult(
                target=SelectionRef(SelectableKind.TRACK, track_id, track_id),
                priority=100,
                distance_px=0.0,
                local_x=float(local_x),
                local_y=float(local_y),
            )
        return None

    def hit_test_curve(
        self, track_id: str, local_x: float, local_y: float, *, tolerance_px: float = 8.0
    ) -> HitResult | None:
        """Return the nearest rendered curve at widget-local coordinates."""

        rendered = self._rendered.get(track_id)
        if rendered is None or rendered.plot is None or not rendered.curve_items:
            return None
        viewport = rendered.plot.viewport()
        scene_point = viewport.mapToGlobal(QPoint(int(local_x), int(local_y)))
        local_to_plot = rendered.plot.mapFromGlobal(scene_point)
        scene_pos = rendered.plot.mapToScene(local_to_plot)
        view_pos = rendered.plot.getViewBox().mapSceneToView(scene_pos)
        hits: list[HitResult] = []
        for mnemonic, item in rendered.curve_items.items():
            x_values, y_values = item.getData()
            if x_values is None or y_values is None or len(y_values) == 0:
                continue
            finite = np.isfinite(x_values) & np.isfinite(y_values)
            if not np.any(finite):
                continue
            xf = np.asarray(x_values)[finite]
            yf = np.asarray(y_values)[finite]
            candidate_index = int(np.argmin(np.abs(yf - float(view_pos.y()))))
            candidate_scene = rendered.plot.getViewBox().mapViewToScene(
                QPointF(float(xf[candidate_index]), float(yf[candidate_index]))
            )
            distance = float(
                (
                    (candidate_scene.x() - scene_pos.x()) ** 2
                    + (candidate_scene.y() - scene_pos.y()) ** 2
                )
                ** 0.5
            )
            if distance <= tolerance_px:
                hits.append(
                    HitResult(
                        target=SelectionRef(SelectableKind.CURVE, mnemonic, track_id),
                        priority=50,
                        distance_px=distance,
                        local_x=float(view_pos.x()),
                        local_y=float(view_pos.y()),
                    )
                )
        return choose_best_hit(hits)

    def select_curve_at(
        self,
        track_id: str,
        local_x: float,
        local_y: float,
        *,
        tolerance_px: float = 8.0,
        additive: bool = False,
        toggle: bool = False,
    ) -> HitResult | None:
        hit = self.hit_test_curve(track_id, local_x, local_y, tolerance_px=tolerance_px)
        if hit is None:
            return None
        if self._selection.select(hit.target, additive=additive, toggle=toggle):
            self._overlay_layers.mark_dirty(OverlayLayerKind.SELECTION)
            self._apply_curve_selection_style()
            self.selection_changed.emit(self._selection.snapshot())
            self.curve_selected.emit(track_id, hit.target.object_id)
        return hit

    def _apply_track_selection_style(self) -> None:
        selected = {
            item.object_id
            for item in self._selection.snapshot().items
            if item.kind is SelectableKind.TRACK
        }
        for track_id, rendered in self._rendered.items():
            frame = rendered.widget
            if track_id in selected:
                frame.setStyleSheet(
                    "QFrame { background: #ffffff; border: 2px solid #2563eb; } "
                    "QLabel { background: #eff6ff; color: #0f172a; }"
                )
            else:
                frame.setStyleSheet(
                    "QFrame { background: #ffffff; border: 1px solid #cbd5e1; } "
                    "QLabel { background: #f8fafc; color: #0f172a; }"
                )

    def _apply_curve_selection_style(self) -> None:
        selected_by_track: dict[str, str] = {}
        for item in self._selection.snapshot().items:
            if item.kind is SelectableKind.CURVE and item.track_id is not None:
                selected_by_track[item.track_id] = item.object_id
        for track_id, rendered in self._rendered.items():
            rendered.widget.set_selected_curve(selected_by_track.get(track_id))

    @staticmethod
    def _build_pencil_cursor() -> QCursor:
        """Build a compact pencil cursor whose hotspot is the graphite tip."""

        pixmap = QPixmap(26, 26)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # Short white halo keeps the compact cursor visible on dense curves.
        painter.setPen(
            QPen(
                QColor("#ffffff"),
                6.0,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
            )
        )
        painter.drawLine(6, 20, 19, 7)
        painter.setPen(
            QPen(
                QColor("#0f172a"),
                4.0,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
            )
        )
        painter.drawLine(6, 20, 19, 7)
        painter.setPen(
            QPen(
                QColor("#f97316"),
                2.2,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
            )
        )
        painter.drawLine(7, 19, 18, 8)
        painter.setPen(QPen(QColor("#0f172a"), 1.4))
        painter.setBrush(QBrush(QColor("#fde68a")))
        painter.drawPolygon([QPoint(3, 23), QPoint(7, 19), QPoint(8, 22)])
        painter.setBrush(QBrush(QColor("#0f172a")))
        painter.drawPolygon([QPoint(3, 23), QPoint(5, 21), QPoint(5, 23)])
        painter.end()
        return QCursor(pixmap, 3, 23)

    @staticmethod
    def _curve_is_directly_editable(curve: CurveData) -> bool:
        return editable_source(curve)

    @property
    def curve_pencil_enabled(self) -> bool:
        return self._curve_pencil_enabled

    @property
    def curve_pencil_target(self) -> tuple[str, str] | None:
        if self._curve_pencil_track_id is None or self._curve_pencil_mnemonic is None:
            return None
        return self._curve_pencil_track_id, self._curve_pencil_mnemonic

    @property
    def curve_pencil_controls_visible(self) -> bool:
        return self._curve_pencil_bar.isVisible()

    def selected_curve_pencil_target(self) -> tuple[str, str] | None:
        """Return the user's selected editable curve before choosing a fallback."""

        if self._dataset is None:
            return None
        selected = self._selection.snapshot().items
        for item in reversed(selected):
            if item.kind is not SelectableKind.CURVE or item.track_id is None:
                continue
            curve = self._dataset.curve_by_mnemonic(item.object_id)
            rendered = self._rendered.get(item.track_id)
            if (
                curve is not None
                and rendered is not None
                and rendered.curve_items
                and item.object_id in rendered.curve_items
                and self._curve_is_directly_editable(curve)
            ):
                return item.track_id, item.object_id
        return None

    @property
    def _curve_pencil_enabled(self) -> bool:
        return self._curve_pencil_state.enabled

    @_curve_pencil_enabled.setter
    def _curve_pencil_enabled(self, value: bool) -> None:
        self._curve_pencil_state.enabled = bool(value)

    @property
    def _curve_pencil_track_id(self) -> str | None:
        return self._curve_pencil_state.track_id

    @_curve_pencil_track_id.setter
    def _curve_pencil_track_id(self, value: str | None) -> None:
        self._curve_pencil_state.track_id = value

    @property
    def _curve_pencil_mnemonic(self) -> str | None:
        return self._curve_pencil_state.mnemonic

    @_curve_pencil_mnemonic.setter
    def _curve_pencil_mnemonic(self, value: str | None) -> None:
        self._curve_pencil_state.mnemonic = value

    @property
    def _curve_pencil_curve_id(self) -> str | None:
        return self._curve_pencil_state.curve_id

    @_curve_pencil_curve_id.setter
    def _curve_pencil_curve_id(self, value: str | None) -> None:
        self._curve_pencil_state.curve_id = value

    @property
    def _curve_pencil_points(self) -> list[_CurvePencilPoint]:
        return self._curve_pencil_state.points

    @_curve_pencil_points.setter
    def _curve_pencil_points(self, value: list[_CurvePencilPoint]) -> None:
        self._curve_pencil_state.points = value

    @property
    def _curve_pencil_mode(self) -> CurvePencilMode:
        return self._curve_pencil_state.mode

    @_curve_pencil_mode.setter
    def _curve_pencil_mode(self, value: CurvePencilMode) -> None:
        self._curve_pencil_state.mode = value

    @property
    def _curve_pencil_commit_ack(self) -> bool | None:
        return self._curve_pencil_state.commit_ack

    @_curve_pencil_commit_ack.setter
    def _curve_pencil_commit_ack(self, value: bool | None) -> None:
        self._curve_pencil_state.commit_ack = value

    @property
    def _curve_pencil_commit_error(self) -> str:
        return self._curve_pencil_state.commit_error

    @_curve_pencil_commit_error.setter
    def _curve_pencil_commit_error(self, value: str) -> None:
        self._curve_pencil_state.commit_error = value

    @property
    def _curve_pencil_unsaved(self) -> bool:
        return self._curve_pencil_state.unsaved

    @_curve_pencil_unsaved.setter
    def _curve_pencil_unsaved(self, value: bool) -> None:
        self._curve_pencil_state.unsaved = bool(value)

    @property
    def _curve_pencil_can_undo(self) -> bool:
        return self._curve_pencil_state.can_undo

    @_curve_pencil_can_undo.setter
    def _curve_pencil_can_undo(self, value: bool) -> None:
        self._curve_pencil_state.can_undo = bool(value)

    @property
    def _curve_pencil_can_redo(self) -> bool:
        return self._curve_pencil_state.can_redo

    @_curve_pencil_can_redo.setter
    def _curve_pencil_can_redo(self, value: bool) -> None:
        self._curve_pencil_state.can_redo = bool(value)

    def _select_curve_pencil_mode(self, mode: CurvePencilMode) -> None:
        row = self._curve_pencil_mode_selector.findData(mode.value)
        if row >= 0:
            self._curve_pencil_mode_selector.setCurrentIndex(row)

    def _sync_curve_pencil_mode_buttons(self) -> None:
        point_mode = self._curve_pencil_mode is CurvePencilMode.CONNECT_POINTS
        for button, checked in (
            (self._curve_pencil_freehand_button, not point_mode),
            (self._curve_pencil_points_button, point_mode),
        ):
            button.blockSignals(True)
            button.setChecked(checked)
            button.blockSignals(False)
            button.setStyleSheet(
                "QPushButton { padding: 5px 9px; border-radius: 4px; "
                + (
                    "background:#f97316; color:#ffffff; border:1px solid #c2410c; "
                    "font-weight:700; }"
                    if checked
                    else "background:#fff7ed; color:#9a3412; border:1px solid #fdba74; }"
                )
            )

    def _curve_pencil_mode_changed(self, _row: int) -> None:
        raw = self._curve_pencil_mode_selector.currentData()
        try:
            mode = CurvePencilMode(str(raw))
        except ValueError:
            mode = CurvePencilMode.FREEHAND
        if mode is self._curve_pencil_mode:
            self._sync_curve_pencil_mode_buttons()
            self._update_curve_pencil_mode_controls()
            return
        self.cancel_curve_pencil_gesture()
        self._curve_pencil_mode = mode
        self._curve_pencil_commit_error = ""
        self._sync_curve_pencil_mode_buttons()
        self._update_curve_pencil_mode_controls()
        self._update_curve_pencil_status()

    def _update_curve_pencil_mode_controls(self) -> None:
        self._sync_curve_pencil_mode_buttons()
        enabled = self._curve_pencil_enabled
        point_mode = enabled and self._curve_pencil_mode is CurvePencilMode.CONNECT_POINTS
        for widget in (
            self._curve_pencil_freehand_button,
            self._curve_pencil_points_button,
            self._curve_pencil_apply_button,
            self._curve_pencil_clear_button,
            self._curve_pencil_undo_button,
            self._curve_pencil_redo_button,
        ):
            widget.setVisible(enabled)
        self._curve_pencil_apply_button.setVisible(point_mode)
        self._curve_pencil_clear_button.setVisible(point_mode)
        self._curve_pencil_apply_button.setEnabled(
            point_mode and len(self._curve_pencil_points) >= 2
        )
        self._curve_pencil_clear_button.setEnabled(
            point_mode and bool(self._curve_pencil_points)
        )
        if not enabled and hasattr(self, "_curve_pencil_scroll"):
            self._curve_pencil_scroll.horizontalScrollBar().setValue(0)

    def set_curve_pencil_history_state(self, can_undo: bool, can_redo: bool) -> None:
        self._curve_pencil_state.set_history(can_undo=can_undo, can_redo=can_redo)
        self._curve_pencil_undo_button.setEnabled(self._curve_pencil_can_undo)
        self._curve_pencil_redo_button.setEnabled(self._curve_pencil_can_redo)

    @property
    def has_pending_curve_pencil_points(self) -> bool:
        return self._curve_pencil_enabled and bool(self._curve_pencil_points)

    def apply_pending_curve_pencil_points(self) -> bool:
        if not self.has_pending_curve_pencil_points:
            return True
        if not self._commit_curve_pencil_gesture():
            self._update_curve_pencil_status()
            return False
        self.cancel_curve_pencil_gesture()
        return True

    def _apply_curve_pencil_points(self) -> None:
        if self._curve_pencil_mode is not CurvePencilMode.CONNECT_POINTS:
            return
        self.apply_pending_curve_pencil_points()

    def acknowledge_curve_pencil_commit(self, accepted: bool, error: str = "") -> None:
        """Acknowledge synchronous application of the emitted curve edit request.

        TabletView deliberately does not mutate the project model itself.  The
        main-window controller applies the command and calls this method before
        the signal handler returns.  A failed edit therefore keeps the orange
        preview and selected points visible instead of silently discarding them.
        """

        self._curve_pencil_state.acknowledge_commit(accepted, error)
        self._update_curve_pencil_status()

    def _tablet_pencil_button_toggled(self, enabled: bool) -> None:
        if enabled == self._curve_pencil_enabled:
            return
        if not self.set_curve_pencil_mode(enabled):
            self._curve_pencil_button.blockSignals(True)
            self._curve_pencil_button.setChecked(False)
            self._curve_pencil_button.blockSignals(False)

    def _curve_pencil_target_changed(self, _row: int) -> None:
        data = self._curve_pencil_selector.currentData()
        if not (
            isinstance(data, tuple)
            and len(data) == 2
            and all(isinstance(value, str) for value in data)
        ):
            self._curve_pencil_track_id = None
            self._curve_pencil_mnemonic = None
            self._curve_pencil_curve_id = None
            if self._curve_pencil_enabled:
                self.set_curve_pencil_mode(False)
            self._update_curve_pencil_status()
            return
        track_id, mnemonic = data
        if not self._set_curve_pencil_target(track_id, mnemonic):
            return
        if self._curve_pencil_enabled:
            self._clear_curve_pencil_preview()
            self._curve_pencil_points.clear()
            self._curve_pencil_last_hover = None
            self._apply_curve_pencil_cursors()
            self._scroll_to_curve_pencil_target()
            self.curve_pencil_mode_changed.emit(True, mnemonic)
        self._update_curve_pencil_status()

    def _available_curve_pencil_targets(self) -> list[tuple[str, str, str]]:
        if self._dataset is None:
            return []
        targets: list[tuple[str, str, str]] = []
        for definition in self._layout_model.visible_tracks():
            rendered = self._rendered.get(definition.track_id)
            if (
                rendered is None
                or not rendered.curve_items
                or is_relative_gas_track(definition.curve_mnemonics)
            ):
                continue
            for mnemonic in definition.curve_mnemonics:
                if mnemonic not in rendered.curve_items:
                    continue
                curve = self._dataset.curve_by_mnemonic(mnemonic)
                if curve is None or not self._curve_is_directly_editable(curve):
                    continue
                display = self._curve_display_name(definition, mnemonic, curve)
                unit = (curve.metadata.unit or "").strip()
                suffix = f" [{mnemonic}]"
                if unit:
                    suffix += f" · {unit}"
                targets.append(
                    (definition.track_id, mnemonic, f"{definition.title} — {display}{suffix}")
                )
        return targets

    def _refresh_curve_pencil_targets(self) -> None:
        preferred = self.curve_pencil_target
        targets = self._available_curve_pencil_targets()
        self._curve_pencil_selector.blockSignals(True)
        try:
            self._curve_pencil_selector.clear()
            for track_id, mnemonic, label in targets:
                self._curve_pencil_selector.addItem(label, (track_id, mnemonic))
            selected = -1
            if preferred is not None:
                for row in range(self._curve_pencil_selector.count()):
                    if self._curve_pencil_selector.itemData(row) == preferred:
                        selected = row
                        break
            if selected < 0 and targets:
                selected = 0
            self._curve_pencil_selector.setCurrentIndex(selected)
        finally:
            self._curve_pencil_selector.blockSignals(False)
        enabled = bool(targets)
        self._curve_pencil_selector.setEnabled(enabled)
        self._curve_pencil_button.setEnabled(enabled)
        if not enabled:
            self._curve_pencil_track_id = None
            self._curve_pencil_mnemonic = None
            self._curve_pencil_curve_id = None
            if self._curve_pencil_enabled:
                self.set_curve_pencil_mode(False)
            self._update_curve_pencil_status()
            return
        data = self._curve_pencil_selector.currentData()
        if isinstance(data, tuple) and len(data) == 2:
            self._set_curve_pencil_target(str(data[0]), str(data[1]))
        if self._curve_pencil_enabled:
            self._apply_curve_pencil_cursors()
            self._scroll_to_curve_pencil_target()
        self._update_curve_pencil_status()

    def _set_curve_pencil_target(self, track_id: str, mnemonic: str) -> bool:
        if self._dataset is None:
            return False
        rendered = self._rendered.get(track_id)
        curve = self._dataset.curve_by_mnemonic(mnemonic)
        if (
            rendered is None
            or not rendered.curve_items
            or mnemonic not in rendered.curve_items
            or curve is None
            or not self._curve_is_directly_editable(curve)
            or is_relative_gas_track(rendered.definition.curve_mnemonics)
        ):
            return False
        self._curve_pencil_state.select_target(track_id, mnemonic, curve.metadata.curve_id)
        rendered.widget.set_selected_curve(mnemonic)
        return True

    def set_curve_pencil_mode(
        self,
        enabled: bool,
        *,
        track_id: str | None = None,
        mnemonic: str | None = None,
    ) -> bool:
        if not enabled:
            was_enabled = self._curve_pencil_enabled
            active_mnemonic = self._curve_pencil_mnemonic or ""
            active_track = self._curve_pencil_track_id or ""
            self._curve_pencil_enabled = False
            self._curve_pencil_points.clear()
            self._curve_pencil_last_hover = None
            self._clear_curve_pencil_preview()
            self._curve_pencil_button.blockSignals(True)
            self._curve_pencil_button.setChecked(False)
            self._curve_pencil_button.blockSignals(False)
            try:
                self._apply_geological_mode_cursors()
            except RuntimeError as exc:
                # A failed previous render may have left a deleted Qt wrapper in
                # the rendered map.  Disabling the tool must still complete; the
                # subsequent full rebuild replaces that map from the model.
                log_exception(
                    "tablet.pencil.cursor_cleanup_failed",
                    exc,
                    track_id=active_track,
                    mnemonic=active_mnemonic,
                )
            self._curve_pencil_track_id = None
            self._curve_pencil_mnemonic = None
            self._curve_pencil_curve_id = None
            self._update_curve_pencil_status()
            if was_enabled:
                log_event(
                    "tablet.pencil.disabled",
                    track_id=active_track,
                    mnemonic=active_mnemonic,
                )
                self.curve_pencil_mode_changed.emit(False, active_mnemonic)
            return True

        if self._dataset is None:
            log_event("tablet.pencil.enable_rejected", reason="dataset-missing")
            return False
        if track_id is not None and mnemonic is not None:
            requested = (track_id, mnemonic)
            for row in range(self._curve_pencil_selector.count()):
                if self._curve_pencil_selector.itemData(row) == requested:
                    self._curve_pencil_selector.setCurrentIndex(row)
                    break
            else:
                # Never redirect an explicit edit to a different visible curve.
                return False
        data = self._curve_pencil_selector.currentData()
        if not (
            isinstance(data, tuple)
            and len(data) == 2
            and self._set_curve_pencil_target(str(data[0]), str(data[1]))
        ):
            self._refresh_curve_pencil_targets()
            data = self._curve_pencil_selector.currentData()
            if not (
                isinstance(data, tuple)
                and len(data) == 2
                and self._set_curve_pencil_target(str(data[0]), str(data[1]))
            ):
                log_event(
                    "tablet.pencil.enable_rejected",
                    reason="editable-target-missing",
                    requested_track=track_id or "",
                    requested_mnemonic=mnemonic or "",
                )
                return False
        self._curve_pencil_enabled = True
        self._curve_pencil_points.clear()
        self._clear_curve_pencil_preview()
        self._curve_pencil_button.blockSignals(True)
        self._curve_pencil_button.setChecked(True)
        self._curve_pencil_button.blockSignals(False)
        self._apply_curve_pencil_cursors()
        self._scroll_to_curve_pencil_target()
        self._update_curve_pencil_status()
        log_event(
            "tablet.pencil.enabled",
            track_id=self._curve_pencil_track_id or "",
            mnemonic=self._curve_pencil_mnemonic or "",
            curve_id=self._curve_pencil_curve_id or "",
            mode=self._curve_pencil_mode.value,
        )
        self.curve_pencil_mode_changed.emit(True, self._curve_pencil_mnemonic or "")
        return True

    def activate_curve_pencil_for_mnemonic(self, mnemonic: str) -> bool:
        for row in range(self._curve_pencil_selector.count()):
            data = self._curve_pencil_selector.itemData(row)
            if isinstance(data, tuple) and len(data) == 2 and data[1] == mnemonic:
                self._curve_pencil_selector.setCurrentIndex(row)
                return self.set_curve_pencil_mode(
                    True, track_id=str(data[0]), mnemonic=str(data[1])
                )
        return False

    def _scroll_to_curve_pencil_target(self) -> None:
        if self._curve_pencil_track_id is None:
            return
        rendered = self._rendered.get(self._curve_pencil_track_id)
        if rendered is not None:
            self._scroll.ensureWidgetVisible(rendered.widget, 20, 0)

    def _update_curve_pencil_bar_style(self) -> None:
        self._curve_pencil_bar.setProperty("pencilActive", self._curve_pencil_enabled)
        self._curve_pencil_bar.style().unpolish(self._curve_pencil_bar)
        self._curve_pencil_bar.style().polish(self._curve_pencil_bar)
        self._curve_pencil_bar.update()

    def _update_curve_pencil_status(self) -> None:
        if self._curve_pencil_commit_error:
            self._curve_pencil_status.setText(
                self._localizer.text(
                    "tablet.curve_pencil_commit_failed",
                    error=self._curve_pencil_commit_error,
                )
            )
            self._curve_pencil_status.setProperty("statusRole", "error")
        elif self._curve_pencil_enabled and self._curve_pencil_mnemonic:
            if (
                self._curve_pencil_mode is CurvePencilMode.CONNECT_POINTS
                and self._curve_pencil_points
            ):
                self._curve_pencil_status.setText(
                    self._localizer.text(
                        "tablet.curve_pencil_points_selected",
                        curve=self._curve_pencil_display_label(),
                        count=len(self._curve_pencil_points),
                    )
                )
            else:
                key = (
                    "tablet.curve_pencil_unsaved"
                    if self._curve_pencil_unsaved
                    else "tablet.curve_pencil_active"
                )
                self._curve_pencil_status.setText(
                    self._localizer.text(key, curve=self._curve_pencil_display_label())
                )
            self._curve_pencil_status.setProperty("statusRole", "active")
        elif self._curve_pencil_selector.count() == 0:
            self._curve_pencil_status.setText(self._localizer.text("tablet.curve_pencil_no_curves"))
            self._curve_pencil_status.setProperty("statusRole", "muted")
        else:
            self._curve_pencil_status.setText(self._localizer.text("tablet.curve_pencil_inactive"))
            self._curve_pencil_status.setProperty("statusRole", "muted")
        self._update_curve_pencil_bar_style()
        self._update_curve_pencil_mode_controls()
        if hasattr(self, "_compact_pencil_button"):
            was_hidden = self._curve_pencil_scroll.isHidden()
            self._sync_screen_controls()
            if was_hidden != self._curve_pencil_scroll.isHidden():
                self._resize_restore_timer.start(0)

    def mark_curve_pencil_unsaved(self) -> None:
        self._curve_pencil_state.mark_unsaved()
        self._update_curve_pencil_status()

    def clear_curve_pencil_unsaved(self) -> None:
        # Saving clears only the dirty indicator.  Undo/redo history remains
        # available, matching standard editor behaviour; an undo after Save
        # marks the project dirty again through the controller.
        self._curve_pencil_state.clear_unsaved()
        self._update_curve_pencil_status()

    def _curve_pencil_display_label(self) -> str:
        """Return one human-readable label shared by pencil status and hover UI."""

        mnemonic = self._curve_pencil_mnemonic or ""
        if not mnemonic or self._dataset is None or self._curve_pencil_track_id is None:
            return mnemonic
        rendered = self._rendered.get(self._curve_pencil_track_id)
        curve = self._dataset.curve_by_mnemonic(mnemonic)
        if rendered is None or curve is None:
            return mnemonic
        display_name = self._curve_display_name(rendered.definition, mnemonic, curve)
        return f"{display_name} [{mnemonic}]"

    def _apply_curve_pencil_cursors(self) -> None:
        self._apply_geological_mode_cursors_base()
        for item in self._rendered.values():
            item.widget.set_pencil_active(False)
            if item.curve_pencil_badge is not None:
                item.curve_pencil_badge.hide()
            if item.curve_pencil_readout is not None:
                item.curve_pencil_readout.hide()
        if not self._curve_pencil_enabled or self._curve_pencil_track_id is None:
            return
        rendered = self._rendered.get(self._curve_pencil_track_id)
        if rendered is not None and rendered.plot is not None:
            rendered.widget.set_pencil_active(True)
            viewport = rendered.plot.viewport()
            viewport.setMouseTracking(True)
            viewport.setCursor(self._pencil_cursor)
            rendered.plot.setCursor(self._pencil_cursor)
            rendered.plot.setToolTip(
                self._localizer.text(
                    "tablet.curve_pencil_active", curve=self._curve_pencil_display_label()
                )
            )
            if rendered.curve_pencil_badge is None:
                badge = QLabel(viewport)
                badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                badge.setStyleSheet(
                    "background:rgba(255,237,213,235); color:#9a3412; "
                    "border:1px solid #f97316; border-radius:5px; "
                    "padding:3px 7px; font-weight:700;"
                )
                rendered.curve_pencil_badge = badge
            rendered.curve_pencil_badge.setText(
                f"✎ {self._curve_pencil_display_label()}"
            )
            rendered.curve_pencil_badge.adjustSize()
            rendered.curve_pencil_badge.move(8, 8)
            rendered.curve_pencil_badge.show()
            rendered.curve_pencil_badge.raise_()
            if rendered.curve_pencil_readout is None:
                readout = QLabel(viewport)
                readout.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                readout.setWordWrap(False)
                readout.setStyleSheet(
                    "background:rgba(15,23,42,238); color:#ffffff; "
                    "border:1px solid #f97316; border-radius:5px; "
                    "padding:4px 6px; font-size:11px; font-weight:700;"
                )
                rendered.curve_pencil_readout = readout
            if (
                self._curve_pencil_last_hover is not None
                and self._curve_pencil_last_hover[0] == self._curve_pencil_track_id
            ):
                _, last_point, last_position = self._curve_pencil_last_hover
                self._show_curve_pencil_readout(rendered, last_point, last_position)

    def _curve_pencil_point_from_values(
        self, axis_value: float, source_value: float
    ) -> _CurvePencilPoint:
        if self._curve_pencil_track_id is None or self._curve_pencil_mnemonic is None:
            raise RuntimeError("Кривая карандаша не выбрана")
        rendered = self._rendered.get(self._curve_pencil_track_id)
        if rendered is None:
            raise RuntimeError("Дорожка карандаша не отрисована")
        display_x = self._curve_pencil_display_x(
            rendered.definition, self._curve_pencil_mnemonic, source_value
        )
        return _CurvePencilPoint(float(axis_value), float(source_value), display_x)

    def _curve_pencil_point(
        self, plot: pg.PlotWidget, event: QMouseEvent
    ) -> _CurvePencilPoint | None:
        if self._curve_pencil_track_id is None or self._curve_pencil_mnemonic is None:
            return None
        rendered = self._rendered.get(self._curve_pencil_track_id)
        if rendered is None:
            return None
        point = self._mouse_event_plot_point(plot, event)
        display_x = float(point.x())
        axis_value = float(point.y())
        if not np.isfinite(display_x) or not np.isfinite(axis_value):
            return None
        source_value = self._curve_pencil_source_value(
            rendered.definition, self._curve_pencil_mnemonic, display_x
        )
        if source_value is None or not np.isfinite(source_value):
            return None
        return _CurvePencilPoint(axis_value, float(source_value), display_x)

    def _update_curve_pencil_hover(
        self, plot: pg.PlotWidget, event: QMouseEvent, track_id: str | None
    ) -> None:
        """Keep a visible pencil and live depth/value readout under the mouse."""

        if (
            not self._curve_pencil_enabled
            or track_id != self._curve_pencil_track_id
            or self._curve_pencil_mnemonic is None
            or self._dataset is None
        ):
            return
        rendered = self._rendered.get(track_id) if track_id is not None else None
        if rendered is None or rendered.plot is None:
            return
        viewport = rendered.plot.viewport()
        # Some pyqtgraph/Qt interactions restore ArrowCursor after a scene event.
        # Reassert the pencil cursor on every movement so it cannot disappear.
        viewport.setCursor(self._pencil_cursor)
        plot.setCursor(self._pencil_cursor)
        point = self._curve_pencil_point(plot, event)
        if point is None:
            if rendered.curve_pencil_readout is not None:
                rendered.curve_pencil_readout.hide()
            return
        if track_id is None:
            return
        position = event.position().toPoint()
        self._curve_pencil_last_hover = (track_id, point, position)
        self._show_curve_pencil_readout(rendered, point, position)

    def _show_curve_pencil_readout(
        self, rendered: RenderedTrack, point: _CurvePencilPoint, cursor_position: QPoint
    ) -> None:
        if self._dataset is None or self._curve_pencil_mnemonic is None or rendered.plot is None:
            return
        curve = self._dataset.curve_by_mnemonic(self._curve_pencil_mnemonic)
        unit = (curve.metadata.unit or "").strip() if curve is not None else ""
        old_value: float | None = None
        axis = np.asarray(self._axis_values(), dtype=float)
        if curve is not None and axis.size and curve.values.size == axis.size:
            finite = np.flatnonzero(np.isfinite(axis))
            if finite.size:
                sample_index = int(finite[np.argmin(np.abs(axis[finite] - point.axis_value))])
                candidate = float(curve.values[sample_index])
                if np.isfinite(candidate):
                    old_value = candidate
        axis_text = self._format_axis_value(point.axis_value)
        axis_descriptor = self._axis_descriptor()
        axis_name = axis_descriptor.label if axis_descriptor is not None else "Axis"
        unit_suffix = f" {unit}" if unit else ""
        value_text = f"{format_decimal_number(point.source_value, precision=7)}{unit_suffix}"
        old_text = (
            f"{format_decimal_number(old_value, precision=7)}{unit_suffix}"
            if old_value is not None
            else "—"
        )
        delta_text = "—"
        if old_value is not None:
            delta = point.source_value - old_value
            delta_prefix = "+" if delta > 0.0 else ""
            delta_text = f"{delta_prefix}{format_decimal_number(delta, precision=7)}{unit_suffix}"
        label = rendered.curve_pencil_readout
        if label is None:
            return
        label.setText(
            self._localizer.text(
                "tablet.curve_pencil_live_readout",
                # The full localized name is already visible in the fixed badge.
                # Keep the moving box narrow enough for standard curve tracks.
                curve=self._curve_pencil_mnemonic,
                axis_name=axis_name,
                axis=axis_text,
                value=value_text,
                old=old_text,
                delta=delta_text,
            )
        )
        label.adjustSize()
        viewport = rendered.plot.viewport()
        margin = 10
        # The cursor hotspot is the pencil tip. Center the compact readout just
        # below it so the changing curve remains visible on either side.
        position = QPoint(
            cursor_position.x() - label.width() // 2 + 6,
            cursor_position.y() + 16,
        )
        maximum_x = max(margin, viewport.width() - label.width() - margin)
        maximum_y = max(margin, viewport.height() - label.height() - margin)
        position.setX(max(margin, min(position.x(), maximum_x)))
        position.setY(max(margin, min(position.y(), maximum_y)))
        label.move(position)
        label.show()
        label.raise_()

    def _hide_curve_pencil_hover(self, track_id: str | None) -> None:
        if track_id is None:
            return
        if (
            self._curve_pencil_last_hover is not None
            and self._curve_pencil_last_hover[0] == track_id
        ):
            self._curve_pencil_last_hover = None
        rendered = self._rendered.get(track_id)
        if rendered is not None and rendered.curve_pencil_readout is not None:
            rendered.curve_pencil_readout.hide()

    def _curve_pencil_source_value(
        self, definition: TrackDefinition, mnemonic: str, display_x: float
    ) -> float | None:
        if self._dataset is None:
            return None
        curve = self._dataset.curve_by_mnemonic(mnemonic)
        if curve is None:
            return None
        if definition.kind is TrackKind.CALCIMETRY:
            return float(np.clip(display_x, 0.0, 100.0))
        fraction = float(np.clip(display_x, 0.0, 1.0))
        settings = definition.curve_display_settings(mnemonic)
        minimum, maximum = self._curve_display_range(
            definition, mnemonic, np.asarray(curve.values, dtype=float)
        )
        if settings.x_scale is XScale.LOGARITHMIC:
            if minimum <= 0 or maximum <= minimum:
                return None
            lower = np.log10(minimum)
            upper = np.log10(maximum)
            return float(10.0 ** (lower + fraction * (upper - lower)))
        return float(minimum + fraction * (maximum - minimum))

    def _curve_pencil_display_x(
        self, definition: TrackDefinition, mnemonic: str, source_value: float
    ) -> float:
        if self._dataset is None:
            return 0.0
        if definition.kind is TrackKind.CALCIMETRY:
            return float(np.clip(source_value, 0.0, 100.0))
        curve = self._dataset.curve_by_mnemonic(mnemonic)
        if curve is None:
            return 0.0
        settings = definition.curve_display_settings(mnemonic)
        minimum, maximum = self._curve_display_range(
            definition, mnemonic, np.asarray(curve.values, dtype=float)
        )
        normalized = self._normalize_curve_values(
            np.asarray([source_value], dtype=float), settings.x_scale, minimum, maximum
        )
        return float(normalized[0]) if normalized.size and np.isfinite(normalized[0]) else 0.0

    def _update_curve_pencil_preview(self) -> None:
        if self._curve_pencil_track_id is None or not self._curve_pencil_points:
            self._clear_curve_pencil_preview()
            return
        rendered = self._rendered.get(self._curve_pencil_track_id)
        if rendered is None or rendered.plot is None:
            return
        if rendered.curve_pencil_preview is None:
            preview = pg.PlotDataItem(
                pen=pg.mkPen("#f97316", width=3.0),
                symbol="o",
                symbolSize=4,
                symbolBrush=pg.mkBrush("#f97316"),
                connect="finite",
            )
            preview.setZValue(200)
            rendered.plot.addItem(preview)
            rendered.curve_pencil_preview = preview
        rendered.curve_pencil_preview.setData(
            [point.display_x for point in self._curve_pencil_points],
            [point.axis_value for point in self._curve_pencil_points],
            connect="finite",
        )

    def _clear_curve_pencil_preview(self) -> None:
        for rendered in self._rendered.values():
            preview = rendered.curve_pencil_preview
            if preview is None or rendered.plot is None:
                continue
            try:
                rendered.plot.removeItem(preview)
            except RuntimeError:
                pass
            rendered.curve_pencil_preview = None

    def cancel_curve_pencil_gesture(self) -> None:
        self._curve_pencil_state.cancel_gesture()
        self._clear_curve_pencil_preview()
        self._update_curve_pencil_mode_controls()
        self._update_curve_pencil_status()

    def _commit_curve_pencil_gesture(self) -> bool:
        if (
            not self._curve_pencil_enabled
            or self._dataset is None
            or self._curve_pencil_curve_id is None
            or len(self._curve_pencil_points) < 2
        ):
            return False
        unique: dict[float, _CurvePencilPoint] = {}
        for point in self._curve_pencil_points:
            unique[point.axis_value] = point
        points = list(unique.values())
        if len(points) < 2:
            return False
        top = min(point.axis_value for point in points)
        bottom = max(point.axis_value for point in points)
        axis = np.asarray(self._axis_values(), dtype=np.float64)
        indices = stroke_sample_indices(axis, top, bottom)
        if indices.size == 0:
            self.acknowledge_curve_pencil_commit(False, self._localizer.text("tablet.pencil_no_sample"))
            return False
        order = np.argsort(axis[indices], kind="stable")
        sorted_indices = indices[order]
        draw_points = [DrawPoint(point.axis_value, point.source_value) for point in points]
        try:
            sorted_values = interpolate_drawn_curve(axis[sorted_indices], draw_points)
        except ValueError:
            return False
        new_values = np.empty(sorted_values.shape, dtype=np.float64)
        new_values[order] = sorted_values
        self._curve_pencil_commit_ack = None
        self._curve_pencil_commit_error = ""
        log_event(
            "tablet.pencil.commit_requested",
            track_id=self._curve_pencil_track_id or "",
            mnemonic=self._curve_pencil_mnemonic or "",
            curve_id=self._curve_pencil_curve_id,
            points=len(points),
            samples=int(indices.size),
            top=top,
            bottom=bottom,
        )
        self.curve_edit_requested.emit(self._curve_pencil_curve_id, indices, new_values)
        # Legacy/test receivers may not acknowledge explicitly.  In that case the
        # emitted request is treated as accepted.  The real application always
        # acknowledges success or failure synchronously from MainWindow.
        accepted = self._curve_pencil_commit_ack is not False
        log_event(
            "tablet.pencil.commit_finished",
            accepted=accepted,
            error=self._curve_pencil_commit_error,
            mnemonic=self._curve_pencil_mnemonic or "",
        )
        return accepted

    def _handle_curve_pencil_event(
        self,
        plot: pg.PlotWidget,
        event: QMouseEvent,
        track_id: str | None,
    ) -> bool:
        if not self._curve_pencil_enabled or track_id != self._curve_pencil_track_id:
            return False
        event_type = event.type()
        if self._curve_pencil_mode is CurvePencilMode.CONNECT_POINTS:
            if (
                event_type in {QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick}
                and event.button() == Qt.MouseButton.LeftButton
            ):
                point = self._curve_pencil_point(plot, event)
                if point is None:
                    return False
                self._curve_pencil_commit_error = ""
                self._curve_pencil_points.append(point)
                # Keep one point per sampled vertical position while preserving
                # click order for the user's visual feedback.
                deduplicated: list[_CurvePencilPoint] = []
                for candidate in self._curve_pencil_points:
                    if deduplicated and np.isclose(
                        deduplicated[-1].axis_value, candidate.axis_value, rtol=0.0, atol=1e-9
                    ):
                        deduplicated[-1] = candidate
                    else:
                        deduplicated.append(candidate)
                self._curve_pencil_points = deduplicated
                self._update_curve_pencil_preview()
                self._update_curve_pencil_status()
                if (
                    event_type == QEvent.Type.MouseButtonDblClick
                    and len(self._curve_pencil_points) >= 2
                ):
                    if self._commit_curve_pencil_gesture():
                        self.cancel_curve_pencil_gesture()
                event.accept()
                return True
            return False

        if (
            event_type == QEvent.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
        ):
            point = self._curve_pencil_point(plot, event)
            if point is None:
                return False
            self._curve_pencil_commit_error = ""
            self._curve_pencil_points = [point]
            self._update_curve_pencil_preview()
            event.accept()
            return True
        if (
            event_type == QEvent.Type.MouseMove
            and event.buttons() & Qt.MouseButton.LeftButton
            and self._curve_pencil_points
        ):
            point = self._curve_pencil_point(plot, event)
            if point is not None:
                self._curve_pencil_points.append(point)
                self._update_curve_pencil_preview()
            event.accept()
            return True
        if (
            event_type == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
            and self._curve_pencil_points
        ):
            point = self._curve_pencil_point(plot, event)
            if point is not None:
                self._curve_pencil_points.append(point)
            if (
                len({point.axis_value for point in self._curve_pencil_points}) < 2
                or self._commit_curve_pencil_gesture()
            ):
                self.cancel_curve_pencil_gesture()
            else:
                # Keep the preview in place so the user can see what failed and
                # retry after correcting the target or scale.
                self._update_curve_pencil_status()
            event.accept()
            return True
        return False

    @property
    def form_edit_mode(self) -> bool:
        return self._edit_mode_coordinator.state.form_edit_enabled

    @property
    def annotation_tool(self) -> AnnotationKind | None:
        tool = self._edit_mode_coordinator.state.annotation_tool
        return tool if isinstance(tool, AnnotationKind) else None

    def set_annotation_tool(self, kind: AnnotationKind | str | None) -> None:
        """Arm a direct annotation tool for the next click in any plot body.

        Unlike the old toolbar behavior, selecting a tool does not create an
        object at the viewport center and does not open a modal dialog first.
        The user chooses the exact track and depth/time position with the mouse;
        the new box then appears selected for immediate move/resize editing.
        """

        normalized: AnnotationKind | None
        previous = self.annotation_tool
        if kind is None or not self.form_edit_mode:
            normalized = None
        else:
            try:
                normalized = kind if isinstance(kind, AnnotationKind) else AnnotationKind(str(kind))
            except ValueError:
                normalized = None
        state = self._edit_mode_coordinator.set_annotation_tool(normalized)
        effective = state.annotation_tool
        normalized = effective if isinstance(effective, AnnotationKind) else None
        if normalized == previous:
            return
        cursor = (
            Qt.CursorShape.CrossCursor
            if normalized is not None
            else Qt.CursorShape.ArrowCursor
        )
        for rendered in self._rendered.values():
            if rendered.plot is not None:
                rendered.plot.viewport().setCursor(cursor)
        self.annotation_tool_changed.emit(
            normalized.value if normalized is not None else None
        )

    def set_form_edit_mode(self, enabled: bool) -> None:
        """Enable structural form editing while leaving geological data entry intact."""

        requested = bool(enabled)
        if not requested and self.annotation_tool is not None:
            # Disarm through the same public path so every viewport cursor and
            # toolbar action is restored before the handlers are disabled.
            self.set_annotation_tool(None)
        state = self._edit_mode_coordinator.set_form_edit_enabled(requested)
        active = state.form_edit_enabled
        if not active:
            self._interaction_router.reset("form_edit_disabled")
            self._interaction_watchdog.sync()
        hint = self._localizer.text(
            "tablet.form_edit_on" if active else "tablet.form_edit_off"
        )
        for rendered in self._rendered.values():
            rendered.widget.title.setToolTip(hint)
            for item in (rendered.annotation_items or {}).values():
                item.set_edit_mode(active)
        self._annotation_overlay.set_edit_mode(active)
        self._annotation_overlay.raise_()

    def show_geological_context_menu(
        self,
        track_id: str,
        depth: float,
        global_pos: QPoint,
        *,
        axis_value: float | None = None,
        x_fraction: float = 0.5,
    ) -> None:
        """Show data-entry actions at the clicked geological interval."""

        try:
            definition = self._layout_model.track_by_id(track_id)
        except KeyError:
            return
        self.select_track(track_id, emit_signal=True)
        menu = QMenu(self)
        sample = self.editable_sample_at_depth(
            depth,
            definition.kind,
            calcimetry_show_total=definition.calcimetry_show_total,
        )
        lithology = self.lithology_interval_at_depth(depth)
        stratigraphy = self.stratigraphy_interval_at_depth(depth)

        create_action = edit_action = full_edit_action = None
        if definition.kind is TrackKind.STRATIGRAPHY:
            if stratigraphy is None:
                create_action = menu.addAction(self._localizer.text("stratigraphy.new_interval"))
            else:
                edit_action = menu.addAction(self._localizer.text("stratigraphy.edit_interval"))
        elif definition.kind is TrackKind.LITHOLOGY:
            if lithology is None:
                create_action = menu.addAction(
                    self._localizer.text("geology.context.new_lithology")
                )
            else:
                edit_action = menu.addAction(self._localizer.text("geology.context.edit_lithology"))
        elif definition.kind in {TrackKind.TEXT, TrackKind.INTERPRETATION}:
            if sample is None:
                create_action = menu.addAction(
                    self._localizer.text("geology.context.new_description")
                )
            else:
                edit_action = menu.addAction(
                    self._localizer.text("geology.context.edit_description")
                )
                full_edit_action = menu.addAction(
                    self._localizer.text("geology.context.edit_full_sample")
                )
        else:
            if sample is None:
                create_action = menu.addAction(
                    self._localizer.text(
                        "geology.context.new_analysis"
                        if definition.kind in {TrackKind.CALCIMETRY, TrackKind.LBA}
                        else "geology.context.new_sample"
                    )
                )
            else:
                edit_action = menu.addAction(
                    self._localizer.text(
                        "geology.context.edit_analysis"
                        if definition.kind in {TrackKind.CALCIMETRY, TrackKind.LBA}
                        else "geology.context.edit_full_sample"
                    )
                )

        annotation_callout_action = annotation_comment_action = None
        annotation_image_action = annotation_symbol_action = None
        if self.form_edit_mode:
            menu.addSeparator()
            annotation_callout_action = menu.addAction(
                self._localizer.text("annotations.add_callout_action")
            )
            annotation_comment_action = menu.addAction(
                self._localizer.text("annotations.add_comment_action")
            )
            annotation_image_action = menu.addAction(
                self._localizer.text("annotations.add_image_action")
            )
            annotation_symbol_action = menu.addAction(
                self._localizer.text("annotations.add_symbol_action")
            )

        edit_track_action = rename_track_action = rename_group_action = None
        properties_action = save_action = None
        if self.form_edit_mode:
            menu.addSeparator()
            edit_track_action = menu.addAction(self._localizer.text("tablet.edit_track_full"))
            rename_track_action = menu.addAction(self._localizer.text("tablet.rename_track"))
            rename_group_action = menu.addAction(self._localizer.text("tablet.rename_group"))
            properties_action = menu.addAction(self._localizer.text("tablet.track_properties"))
            save_action = menu.addAction(self._localizer.text("tablet.save_layout_as_form"))
        chosen = menu.exec(global_pos)
        annotation_kind = None
        if chosen is annotation_callout_action:
            annotation_kind = AnnotationKind.CALLOUT
        elif chosen is annotation_comment_action:
            annotation_kind = AnnotationKind.COMMENT
        elif chosen is annotation_image_action:
            annotation_kind = AnnotationKind.IMAGE
        elif chosen is annotation_symbol_action:
            annotation_kind = AnnotationKind.SYMBOL
        if annotation_kind is not None:
            self.annotation_add_requested.emit(
                self._annotation_request_payload(
                    track_id=track_id,
                    depth=depth,
                    axis_value=axis_value,
                    x_fraction=x_fraction,
                    kind=annotation_kind,
                )
            )
            return
        if chosen is edit_track_action:
            self.track_full_edit_requested.emit(track_id)
            return
        if chosen is rename_track_action:
            self.track_rename_requested.emit(track_id)
            return
        if chosen is rename_group_action:
            self.track_group_rename_requested.emit(track_id)
            return
        if chosen is properties_action:
            self.track_properties_requested.emit(track_id)
            return
        if chosen is save_action:
            self.save_layout_requested.emit()
            return
        if chosen is full_edit_action and sample is not None:
            self.cuttings_sample_edit_requested.emit(sample.sample_id)
            return
        if chosen == edit_action:
            self._emit_geological_edit_request(definition, depth)
            return
        if chosen is create_action:
            top, bottom = self._default_geological_interval(depth)
            if definition.kind is TrackKind.STRATIGRAPHY:
                self.stratigraphy_interval_requested.emit(top, bottom)
            elif definition.kind is TrackKind.LITHOLOGY:
                self.lithology_interval_requested.emit(top, bottom)
            elif definition.kind in {TrackKind.TEXT, TrackKind.INTERPRETATION}:
                self.description_interval_requested.emit(top, bottom)
            elif definition.kind in {TrackKind.CALCIMETRY, TrackKind.LBA}:
                self.analysis_interval_requested.emit(top, bottom)
            else:
                self.cuttings_interval_requested.emit(top, bottom)

    def _default_geological_interval(self, depth: float) -> tuple[float, float]:
        """Return an editable one-sample interval for right-click creation."""

        bounds = self._depth_bounds()
        snapped = self._snap_depth(float(depth))
        step = max(self._minimum_depth_span(), 1.0)
        if bounds is None:
            return snapped, snapped + step
        domain_top, domain_bottom = sorted(bounds)
        top = max(domain_top, min(snapped, domain_bottom))
        bottom = min(domain_bottom, top + step)
        if bottom <= top:
            top = max(domain_top, domain_bottom - step)
            bottom = domain_bottom
        return float(top), float(bottom)

    def show_track_context_menu(
        self,
        track_id: str,
        global_pos: QPoint,
        *,
        depth: float | None = None,
        axis_value: float | None = None,
        x_fraction: float = 0.5,
        local_x: float | None = None,
        local_y: float | None = None,
        plot_x: float | None = None,
    ) -> None:
        try:
            definition = self._layout_model.track_by_id(track_id)
            index = self._layout_model.tracks.index(definition)
        except (KeyError, ValueError):
            return
        self.select_track(track_id, emit_signal=True)
        menu = QMenu(self)

        graphical = definition.kind in {TrackKind.CURVE, TrackKind.GAS, TrackKind.DEXP}
        add_curves = replace_curves = properties_action = None
        curve_settings_action = save_layout_action = pencil_action = None
        selected_curve = ""
        if graphical:
            for selected in self._selection.snapshot().items:
                if selected.kind is SelectableKind.CURVE and selected.track_id == track_id:
                    selected_curve = selected.object_id
                    break
            if not selected_curve and definition.curve_mnemonics:
                selected_curve = definition.curve_mnemonics[0]
            pencil_action = menu.addAction(self._localizer.text("tablet.curve_pencil_action"))
            pencil_action.setEnabled(bool(selected_curve))
            if self.form_edit_mode:
                add_curves = menu.addAction(self._localizer.text("tablet.add_curves"))
                replace_curves = menu.addAction(self._localizer.text("tablet.choose_track_curves"))
                curve_settings_action = menu.addAction(
                    self._localizer.text("tablet.curve_settings")
                )
                menu.addSeparator()

        annotation_callout_action = annotation_comment_action = None
        annotation_image_action = annotation_symbol_action = None
        save_value_action = None
        curve_value = None
        if local_x is not None and local_y is not None:
            curve_value = self._curve_value_payload(track_id, local_x, local_y)
        value_choices = (
            self._curve_value_choices(track_id, plot_x, axis_value)
            if graphical and curve_value is None and plot_x is not None and axis_value is not None
            else ()
        )
        if curve_value is not None:
            value_text = self._curve_value_caption(curve_value)
            value_label_action = menu.addAction(value_text)
            value_label_action.setEnabled(False)
            save_value_action = menu.addAction(
                self._localizer.text("annotations.save_curve_value_action")
            )
            menu.addSeparator()
        elif value_choices:
            save_value_action = menu.addAction(
                self._localizer.text("annotations.save_curve_value_action")
            )
            menu.addSeparator()
        if self.form_edit_mode and depth is not None:
            annotation_callout_action = menu.addAction(
                self._localizer.text("annotations.add_callout_action")
            )
            annotation_comment_action = menu.addAction(
                self._localizer.text("annotations.add_comment_action")
            )
            annotation_image_action = menu.addAction(
                self._localizer.text("annotations.add_image_action")
            )
            annotation_symbol_action = menu.addAction(
                self._localizer.text("annotations.add_symbol_action")
            )
            menu.addSeparator()

        edit_track_action = rename_track_action = rename_group_action = None
        move_left = move_right = hide_action = remove_action = None
        save_layout_action = None
        if self.form_edit_mode:
            edit_track_action = menu.addAction(self._localizer.text("tablet.edit_track_full"))
            rename_track_action = menu.addAction(self._localizer.text("tablet.rename_track"))
            rename_group_action = menu.addAction(self._localizer.text("tablet.rename_group"))
            properties_action = menu.addAction(self._localizer.text("tablet.track_properties"))
            menu.addSeparator()
            move_left = menu.addAction(self._localizer.text("tablet.move_left"))
            move_right = menu.addAction(self._localizer.text("tablet.move_right"))
            menu.addSeparator()
            hide_action = menu.addAction(self._localizer.text("tablet.hide_track"))
            remove_action = menu.addAction(self._localizer.text("tablet.remove_track"))
            menu.addSeparator()
            save_layout_action = menu.addAction(self._localizer.text("tablet.save_layout_as_form"))
            menu.addSeparator()
        curve_undo_action = curve_redo_action = None
        if graphical:
            menu.addSeparator()
            curve_undo_action = menu.addAction(
                self._localizer.text("tablet.curve_pencil_undo_context")
            )
            curve_redo_action = menu.addAction(
                self._localizer.text("tablet.curve_pencil_redo_context")
            )
            curve_undo_action.setEnabled(self._curve_pencil_can_undo)
            curve_redo_action.setEnabled(self._curve_pencil_can_redo)
        undo_action = menu.addAction(self._localizer.text("tablet.undo_interaction"))
        redo_action = menu.addAction(self._localizer.text("tablet.redo_interaction"))
        if move_left is not None:
            move_left.setEnabled(index > 0 and definition.kind is not TrackKind.DEPTH)
        if move_right is not None:
            move_right.setEnabled(
                index < len(self._layout_model.tracks) - 1
                and definition.kind is not TrackKind.DEPTH
            )
        undo_action.setEnabled(self.can_undo_interaction)
        redo_action.setEnabled(self.can_redo_interaction)
        chosen = menu.exec(global_pos)
        if chosen is None:
            return
        if save_value_action is not None and chosen is save_value_action:
            if curve_value is None and value_choices:
                caption, accepted = QInputDialog.getItem(
                    self,
                    self._localizer.text("annotations.save_curve_value_action"),
                    self._localizer.text("inspector.curve"),
                    [label for _payload, label in value_choices], 0, False,
                )
                if not accepted:
                    return
                curve_value = next(
                    (payload for payload, label in value_choices if label == caption), None,
                )
            if curve_value is not None:
                self.curve_value_save_requested.emit(curve_value)
        elif (
            chosen is not None
            and depth is not None
            and (
                chosen is annotation_callout_action
                or chosen is annotation_comment_action
                or chosen is annotation_image_action
                or chosen is annotation_symbol_action
            )
        ):
            kind = (
                AnnotationKind.CALLOUT
                if chosen is annotation_callout_action
                else AnnotationKind.COMMENT
                if chosen is annotation_comment_action
                else AnnotationKind.IMAGE
                if chosen is annotation_image_action
                else AnnotationKind.SYMBOL
            )
            self.annotation_add_requested.emit(
                self._annotation_request_payload(
                    track_id=track_id,
                    depth=depth,
                    axis_value=axis_value,
                    x_fraction=x_fraction,
                    kind=kind,
                )
            )
        elif pencil_action is not None and chosen is pencil_action:
            self.curve_pencil_requested.emit(track_id, selected_curve)
        elif add_curves is not None and chosen is add_curves:
            self.track_add_curves_requested.emit(track_id)
        elif replace_curves is not None and chosen is replace_curves:
            self.track_replace_curves_requested.emit(track_id)
        elif curve_settings_action is not None and chosen is curve_settings_action:
            first_curve = definition.curve_mnemonics[0] if definition.curve_mnemonics else ""
            self.track_curve_settings_requested.emit(track_id, first_curve)
        elif chosen is edit_track_action:
            self.track_full_edit_requested.emit(track_id)
        elif chosen is rename_track_action:
            self.track_rename_requested.emit(track_id)
        elif chosen is rename_group_action:
            self.track_group_rename_requested.emit(track_id)
        elif chosen is properties_action:
            self.track_properties_requested.emit(track_id)
        elif chosen is move_left:
            self.move_track_with_history(track_id, index - 1)
        elif chosen is move_right:
            self.move_track_with_history(track_id, index + 1)
        elif chosen is hide_action:
            self.track_hide_requested.emit(track_id)
        elif chosen is remove_action:
            self.track_remove_requested.emit(track_id)
        elif save_layout_action is not None and chosen is save_layout_action:
            self.save_layout_requested.emit()
        elif curve_undo_action is not None and chosen is curve_undo_action:
            self.curve_pencil_undo_requested.emit()
        elif curve_redo_action is not None and chosen is curve_redo_action:
            self.curve_pencil_redo_requested.emit()
        elif chosen is undo_action:
            self.undo_interaction()
        elif chosen is redo_action:
            self.redo_interaction()

    def _annotation_request_payload(
        self,
        *,
        track_id: str,
        depth: float,
        axis_value: float | None,
        x_fraction: float,
        kind: AnnotationKind,
    ) -> dict[str, object]:
        descriptor = self._axis_descriptor()
        anchor = (
            AnnotationAnchor.TIME
            if descriptor is not None and descriptor.role is not IndexRole.DEPTH
            else AnnotationAnchor.DEPTH
        )
        fraction = max(0.0, min(1.0, float(x_fraction)))
        if kind is AnnotationKind.CALLOUT:
            width, height = 240.0, 86.0
            offset_x = 54.0 if fraction <= 0.65 else -(width + 54.0)
            offset_y = -68.0
        elif kind is AnnotationKind.COMMENT:
            width, height = 220.0, 76.0
            offset_x = 12.0 if fraction <= 0.65 else -(width + 12.0)
            offset_y = -42.0
        elif kind is AnnotationKind.IMAGE:
            width, height = 240.0, 160.0
            offset_x = 18.0 if fraction <= 0.65 else -(width + 18.0)
            offset_y = -80.0
        else:
            width, height = 64.0, 64.0
            offset_x = -width / 2.0
            offset_y = -height / 2.0
        return {
            "kind": kind.value,
            "anchor": anchor.value,
            "track_id": track_id,
            "depth": float(depth),
            "axis_value": float(axis_value) if axis_value is not None else None,
            "axis_id": self.vertical_index_id,
            "x_fraction": fraction,
            "offset_x": offset_x,
            "offset_y": offset_y,
            "width": width,
            "height": height,
        }

    def _direct_annotation_payload(
        self,
        plot: pg.PlotWidget,
        event: QMouseEvent,
        track_id: str,
        definition: TrackDefinition | None,
        *,
        kind: AnnotationKind | None = None,
    ) -> dict[str, object] | None:
        kind = kind or self.annotation_tool
        if kind is None:
            return None
        point = self._mouse_event_plot_point(plot, event)
        axis_value = float(point.y())
        depth = self._axis_to_depth_value(axis_value)
        viewport_width = max(1.0, float(plot.viewport().width()))
        x_fraction = max(0.0, min(1.0, float(event.position().x()) / viewport_width))
        payload = self._annotation_request_payload(
            track_id=track_id,
            depth=depth,
            axis_value=axis_value,
            x_fraction=x_fraction,
            kind=kind,
        )
        payload["direct_create"] = kind in {AnnotationKind.CALLOUT, AnnotationKind.COMMENT}
        payload["text"] = self._localizer.text(
            "annotations.default_callout_text"
            if kind is AnnotationKind.CALLOUT
            else "annotations.default_comment_text"
        )
        # Keep a freshly created box completely inside the graph body.  Near
        # the upper/lower edge the default negative offset would otherwise put
        # part of the object under the track header or outside the viewport.
        viewport_height = max(1.0, float(plot.viewport().height()))
        raw_height = payload.get("height", 76.0)
        raw_offset_y = payload.get("offset_y", -42.0)
        box_height = float(raw_height) if isinstance(raw_height, (int, float)) else 76.0
        offset_y = float(raw_offset_y) if isinstance(raw_offset_y, (int, float)) else -42.0
        local_y = float(event.position().y())
        margin = 12.0
        if local_y + offset_y < margin:
            payload["offset_y"] = margin
        elif local_y + offset_y + box_height > viewport_height - margin:
            payload["offset_y"] = -(box_height + margin)
        return payload

    @staticmethod
    def _plot_x_fraction(definition: TrackDefinition | None, x_value: float) -> float:
        if definition is not None and definition.kind is TrackKind.CALCIMETRY:
            return max(0.0, min(1.0, float(x_value) / 100.0))
        return max(0.0, min(1.0, float(x_value)))

    def _curve_value_choices(
        self, track_id: str, local_x: float, local_y: float,
    ) -> tuple[tuple[dict[str, object], str], ...]:
        try:
            definition = self._layout_model.track_by_id(track_id)
        except KeyError:
            return ()
        sample_index = self._nearest_axis_index(local_y)
        if sample_index is None:
            return ()
        choices = []
        for mnemonic in dict.fromkeys(definition.curve_mnemonics):
            payload = self._curve_value_payload(
                track_id, local_x, local_y, mnemonic=mnemonic, sample_index=sample_index,
            )
            if payload is not None:
                choices.append((payload, self._curve_value_caption(payload)))
        return tuple(choices)

    def _curve_value_payload(
        self, track_id: str, local_x: float, local_y: float, *, mnemonic: str | None = None,
        sample_index: int | None = None,
    ) -> dict[str, object] | None:
        if self._dataset is None or not np.isfinite(local_x) or not np.isfinite(local_y):
            return None
        try:
            definition = self._layout_model.track_by_id(track_id)
        except KeyError:
            return None
        if mnemonic is None:
            hit = self.hit_test_curve(track_id, local_x, local_y, tolerance_px=10.0)
            if hit is None or hit.local_y is None or not np.isfinite(float(hit.local_y)):
                return None
            mnemonic = hit.target.object_id
            sample_coordinate = float(hit.local_y)
            display_x = float(hit.local_x) if hit.local_x is not None else 0.5
        else:
            if mnemonic not in definition.curve_mnemonics:
                return None
            sample_coordinate = local_y
            display_x = local_x
        if sample_index is None:
            sample_index = self._nearest_axis_index(sample_coordinate)
        curve = self._dataset.curve_by_mnemonic(mnemonic)
        if (
            sample_index is None
            or curve is None
            or sample_index >= curve.values.size
            or sample_index >= self._dataset.depth.size
        ):
            return None
        axis_values = self._axis_values()
        if sample_index >= axis_values.size:
            return None
        sample_axis = float(axis_values[sample_index])
        value = float(curve.values[sample_index])
        depth = float(self._dataset.depth[sample_index])
        if not np.isfinite(value) or not np.isfinite(depth) or not np.isfinite(sample_axis):
            return None
        payload: dict[str, object] = {
            "track_id": track_id,
            "depth": depth,
            "axis_value": sample_axis,
            "axis_id": self.vertical_index_id,
            "mnemonic": mnemonic,
            "value": value,
            "unit": (curve.metadata.unit or "").strip(),
            "depth_unit": (self._dataset.active_index.unit or "м").strip(),
            "x_fraction": self._plot_x_fraction(definition, display_x),
        }
        # Preserve source readings, but show WOB in metric ton-force when
        # its unit is unambiguous. The existing VALUE marker/Undo/PDF path
        # consumes display_value without changing the LAS/WITS source data.
        from geoworkbench.services.wob_value_flags import _TO_TF, _is_wob
        wob_unit = (curve.metadata.unit or "").strip().casefold()
        if _is_wob(curve) and wob_unit in _TO_TF:
            payload["display_value"] = f"{value * _TO_TF[wob_unit]:g} тс"
        # A time-axis marker must disclose the actual selected sample time,
        # not merely its (possibly repeated) measured depth.
        vertical_index = self._vertical_index()
        if vertical_index is not None and vertical_index.role is IndexRole.TIME:
            if vertical_index.index_type is IndexType.DATETIME:
                time_value = np.datetime_as_string(
                    vertical_index.values[sample_index], unit="s",
                )
            else:
                time_unit = (vertical_index.unit or "").strip()
                time_value = f"{sample_axis:g} {time_unit}".strip()
            payload["axis_caption"] = f"{vertical_index.mnemonic}: {time_value}"
        time_text = format_time_curve_at_row(self._dataset, curve, sample_index)
        if time_text is not None:
            payload["display_value"] = time_text
        return payload

    @staticmethod
    def _curve_value_caption(payload: dict[str, object]) -> str:
        display_value = str(payload.get("display_value", "")).strip()
        if display_value:
            rendered_value = display_value
        else:
            unit = str(payload.get("unit", "")).strip()
            suffix = f" {unit}" if unit else ""
            raw_value = payload.get("value", 0.0)
            value = float(raw_value) if isinstance(raw_value, (int, float)) else 0.0
            rendered_value = f"{value:g}{suffix}"
        depth_unit = str(payload.get("depth_unit", "м")).strip() or "м"
        raw_depth = payload.get("depth", 0.0)
        depth = float(raw_depth) if isinstance(raw_depth, (int, float)) else 0.0
        caption = f"{payload.get('mnemonic', '')}: {rendered_value}"
        axis_caption = str(payload.get("axis_caption", "")).strip()
        if axis_caption:
            caption += f" · {axis_caption}"
        return f"{caption} · {depth:g} {depth_unit}"

    def _show_curve_value_popup(
        self,
        track_id: str,
        local_x: float,
        local_y: float,
        global_pos: QPoint,
    ) -> None:
        payload = self._curve_value_payload(track_id, local_x, local_y)
        if payload is None:
            return
        menu = QMenu(self)
        value_action = menu.addAction(self._curve_value_caption(payload))
        value_action.setEnabled(False)
        menu.addSeparator()
        save_action = menu.addAction(
            self._localizer.text("annotations.save_curve_value_action")
        )
        cancel_action = menu.addAction(self._localizer.text("common.cancel"))
        chosen = menu.exec(global_pos)
        if chosen is save_action:
            self.curve_value_save_requested.emit(payload)
        elif chosen is cancel_action:
            return

    def _curve_header_selected(self, track_id: str, mnemonic: str) -> None:
        self.select_curve(track_id, mnemonic, emit_signal=True)

    def _curve_header_context(self, track_id: str, mnemonic: str, pos: QPoint) -> None:
        self.select_curve(track_id, mnemonic, emit_signal=True)
        menu = QMenu(self)
        pencil_action = menu.addAction(self._localizer.text("tablet.curve_pencil_action"))
        settings_action = (
            menu.addAction(self._localizer.text("tablet.curve_settings"))
            if self.form_edit_mode
            else None
        )
        chosen = menu.exec(pos)
        if chosen is pencil_action:
            self.curve_pencil_requested.emit(track_id, mnemonic)
        elif chosen is settings_action:
            self.track_curve_settings_requested.emit(track_id, mnemonic)

    @property
    def visible_depth_range(self) -> tuple[float, float] | None:
        # The layout model is the authoritative camera state.  Reading the first
        # pyqtgraph ViewBox here caused the toolbar to observe transient ranges
        # during widget resize/rebuild and then silently restore an older span.
        top = self._layout_model.visible_depth_top
        bottom = self._layout_model.visible_depth_bottom
        if top is not None and bottom is not None:
            ordered = sorted((float(top), float(bottom)))
            return ordered[0], ordered[1]
        first = next((entry.plot for entry in self._rendered.values() if entry.plot), None)
        if first is None:
            return None
        y_range = first.getViewBox().viewRange()[1]
        plot_top, plot_bottom = sorted((float(y_range[0]), float(y_range[1])))
        return plot_top, plot_bottom

    def track_depth_range(self, track_id: str) -> tuple[float, float]:
        rendered = self._rendered.get(track_id)
        if rendered is None or rendered.plot is None:
            raise KeyError(f"Трек не отрисован: {track_id}")
        y_range = rendered.plot.getViewBox().viewRange()[1]
        top, bottom = sorted((float(y_range[0]), float(y_range[1])))
        return top, bottom

    def _replace_dataset_reference(self, dataset: Dataset | None) -> None:
        if dataset is not self._dataset:
            self.clear_gis_profile()
        previous_id = self._dataset.dataset_id if self._dataset is not None else None
        next_id = dataset.dataset_id if dataset is not None else None
        if previous_id != next_id:
            self._analysis_interval = None
            self._analysis_interval_gesture = None
            self.interval_analysis_cleared.emit()
        self._dataset = dataset
        self._depth_axis_mapping = None
        self._axis_lookup_cache = None
        self._geometry_cache.clear()
        self._static_layer_cache.clear()

    def _prefer_calendar_time_axis_for_geoscape(self, dataset: Dataset | None) -> None:
        """Reconcile the saved form axis with the current GS2 dataset.

        A form can retain ``vertical_index_id`` from the previously displayed
        dataset.  Looking up that id in a newly imported GS2 dataset may return
        ``None``; dereferencing it caused form application and rollback to fail
        with ``'NoneType' object has no attribute 'role'``.

        Resolve stale ids safely, preserve explicit depth selections and migrate
        legacy relative TIME axes to the companion DATETIME index when import
        provenance proves that absolute calendar timestamps are available.
        """

        if dataset is None:
            return
        resolution = resolve_vertical_axis(
            dataset,
            self._layout_model.vertical_index_id,
            prefer_calendar_time=dataset_has_absolute_calendar_time(dataset),
        )
        if resolution.index is None or not resolution.replace_layout_index:
            return
        previous_index_id = self._layout_model.vertical_index_id
        self._layout_mutations.set_vertical_index(resolution.index.index_id)
        log_event(
            "tablet.vertical_axis.reconciled",
            previous_index_id=previous_index_id or "",
            next_index_id=resolution.index.index_id,
            calendar_time_preferred=resolution.calendar_time_preferred,
        )

    @property
    def is_rebuilding_layout(self) -> bool:
        return self._layout_rebuild_active

    def set_dataset(self, dataset: Dataset | None) -> None:
        self._replace_dataset_reference(dataset)
        self._prefer_calendar_time_axis_for_geoscape(dataset)
        self.refresh_view()

    def refresh_dataset_metadata(self, dataset: Dataset) -> int:
        """Refresh curve metadata without rebuilding the form widget tree.

        Metadata undo/redo can change mnemonic aliases, units, descriptions and
        semantic bindings while preserving the Dataset and TabletLayout objects.
        Reconcile rendered curve membership first, then run a STYLE refresh so
        curve headers and display metadata update in place.
        """

        current_id = self._dataset.dataset_id if self._dataset is not None else None
        if current_id != dataset.dataset_id:
            self.set_dataset(dataset)
            return len(self._rendered)

        self._dataset = dataset
        track_ids: list[str] = []
        structural_change = False
        for track_id, rendered in self._rendered.items():
            definition = rendered.definition
            if not definition.curve_mnemonics:
                continue
            expected = self._renderable_curve_mnemonics(definition)
            existing = tuple((rendered.curve_items or {}).keys())
            if existing != expected:
                self._repopulate_rendered_track_curves(rendered)
                structural_change = True
            self.invalidate_track(track_id, DirtyReason.STYLE)
            track_ids.append(track_id)

        updated = self.refresh_dirty_tracks() if track_ids else 0
        if structural_change:
            self._synchronize_track_header_bands()
            self._refresh_curve_pencil_targets()
        log_event(
            "tablet.curve_metadata.incremental_refresh",
            dataset_id=dataset.dataset_id,
            tracks=",".join(track_ids),
            updated=updated,
            structural_change=structural_change,
        )
        return updated

    def refresh_dataset_curves(
        self, dataset: Dataset, mnemonics: tuple[str, ...] | list[str] | set[str]
    ) -> int:
        """Refresh edited curves without rebuilding the form widget tree.

        Pencil edits mutate the current Dataset in memory.  Replacing the complete
        tablet after every stroke used to delete every CurveHeaderEditor, reset the
        horizontal scroll position and leave the active pencil target pointing at
        destroyed Qt objects.  A data-only invalidation preserves the working form,
        column widths and editor lifecycle while updating affected curves and their
        automatic header ranges in place.
        """

        current_id = self._dataset.dataset_id if self._dataset is not None else None
        if current_id != dataset.dataset_id:
            self.set_dataset(dataset)
            return len(self._rendered)

        self._dataset = dataset
        requested = {str(item).strip() for item in mnemonics if str(item).strip()}
        changed = set(requested)
        for mnemonic in tuple(requested):
            curve = dataset.curve_by_mnemonic(mnemonic)
            if curve is None:
                continue
            changed.add(curve.metadata.original_mnemonic)
            if curve.metadata.canonical_mnemonic:
                changed.add(curve.metadata.canonical_mnemonic)
        if not changed:
            return 0
        for mnemonic in changed:
            self._geometry_cache.invalidate_curve(mnemonic)

        changed_keys = {mnemonic.casefold() for mnemonic in changed}
        track_ids: list[str] = []
        structural_change = False
        for track_id, rendered in self._rendered.items():
            affected = {
                mnemonic
                for mnemonic in rendered.definition.curve_mnemonics
                if mnemonic.casefold() in changed_keys
            }
            if not affected:
                continue
            track_ids.append(track_id)
            expected = self._renderable_curve_mnemonics(rendered.definition)
            existing = tuple((rendered.curve_items or {}).keys())
            if existing != expected:
                self._repopulate_rendered_track_curves(rendered)
                structural_change = True
                for mnemonic in affected:
                    self._geometry_cache.invalidate_curve(mnemonic)
                self.invalidate_track(track_id, DirtyReason.DATA)
                continue
            # Preserve every existing CurveHeaderEditor.  Automatic ranges are
            # refreshed in place; the curve geometry receives a data-only dirty
            # reason, so no form/header widget is recreated after a pencil stroke.
            if not is_relative_gas_track(rendered.definition.curve_mnemonics):
                for mnemonic in affected:
                    curve = dataset.curve_by_mnemonic(mnemonic)
                    if curve is None:
                        continue
                    settings = rendered.definition.curve_display_settings(mnemonic)
                    if not settings.automatic_range:
                        continue
                    minimum, maximum = self._curve_display_range(
                        rendered.definition,
                        mnemonic,
                        np.asarray(curve.values, dtype=float),
                    )
                    source_unit = (curve.metadata.unit or "").strip()
                    unit = (
                        settings.unit_override
                        if settings.unit_override is not None
                        else source_unit
                    )
                    rendered.widget.update_curve_header_range(
                        mnemonic, minimum, maximum, settings.x_scale, unit
                    )
            self.invalidate_track(track_id, DirtyReason.DATA)
        updated = self.refresh_dirty_tracks() if track_ids else 0
        if structural_change:
            self._synchronize_track_header_bands()
            self._refresh_curve_pencil_targets()
        log_event(
            "tablet.curves.incremental_refresh",
            dataset_id=dataset.dataset_id,
            mnemonics=",".join(sorted(changed)),
            tracks=",".join(track_ids),
            updated=updated,
            pencil_active=self._curve_pencil_enabled,
        )
        return updated

    def _renderable_curve_mnemonics(
        self, definition: TrackDefinition
    ) -> tuple[str, ...]:
        """Return the curve-item membership produced by ``_populate_track``."""

        if self._dataset is None or definition.kind in {
            TrackKind.DEPTH,
            TrackKind.LITHOLOGY,
            TrackKind.CUTTINGS,
            TrackKind.LBA,
            TrackKind.STRATIGRAPHY,
            TrackKind.INTERPRETATION,
            TrackKind.TEXT,
        }:
            return ()
        relative_gas = is_relative_gas_track(definition.curve_mnemonics)
        depth = self._axis_values()
        available: list[str] = []
        for mnemonic in definition.curve_mnemonics:
            curve = self._dataset.curve_by_mnemonic(mnemonic)
            if curve is None:
                continue
            values = np.asarray(curve.values, dtype=float)
            valid = np.isfinite(values)
            if not relative_gas:
                valid &= np.isfinite(depth)
            if (
                not relative_gas
                and definition.kind is not TrackKind.CALCIMETRY
                and definition.curve_display_settings(mnemonic).x_scale
                is XScale.LOGARITHMIC
            ):
                valid &= values > 0
            if np.any(valid):
                available.append(mnemonic)
        return tuple(available)

    def _repopulate_rendered_track_curves(self, rendered: RenderedTrack) -> None:
        """Reconcile curve graphics while preserving the containing track widget."""

        plot = rendered.plot
        if plot is None:
            return
        for fill in tuple((rendered.relative_fill_items or {}).values()):
            plot.removeItem(fill)
        for item in tuple((rendered.curve_items or {}).values()):
            plot.removeItem(item)
        if rendered.relative_baseline_item is not None:
            plot.removeItem(rendered.relative_baseline_item)
        rendered.widget.clear_no_numeric_message()
        rendered.widget.title.setText(self._localized_track_title(rendered.definition))
        visible = self.visible_depth_range
        visible_top, visible_bottom = visible if visible is not None else (None, None)
        (
            rendered.legend_labels,
            rendered.curve_items,
            rendered.relative_fill_items,
            rendered.relative_baseline_item,
        ) = self._populate_track(
            rendered.widget,
            rendered.definition,
            visible_top,
            visible_bottom,
        )
        if rendered.curve_render_keys is not None:
            rendered.curve_render_keys.clear()
        self._register_wheel_targets(rendered.widget, plot)

    def set_canvas_objects(self, canvas_objects: list[CanvasObject]) -> None:
        """Synchronize project canvas objects without rebuilding curves.

        An annotation edit changes only the transparent overlay. The former
        implementation called ``refresh_view()`` here, rebuilding every track,
        curve and header after each drag release and causing a full-tablet flash.
        Existing rendered tracks are now preserved and only the annotation layer
        is synchronized. Initial dataset/layout construction still owns the full
        render path.
        """

        self._canvas_objects = tuple(canvas_objects)
        if self._rendered:
            self._refresh_annotation_overlay()
        else:
            self._annotation_overlay.set_entries([])

    def set_image_assets(self, image_assets: dict[str, ImageAsset]) -> None:
        """Provide project-owned images without rebuilding tablet tracks."""

        next_assets = dict(image_assets)
        if next_assets == self._image_assets:
            return
        self._image_assets = next_assets
        if self._rendered:
            self._refresh_annotation_overlay()

    def set_annotation_print_mode(
        self, enabled: bool, *, included_value_ids: frozenset[str] | None = None
    ) -> None:
        """Use one ephemeral VALUE selection in screen clone/PDF/printer captures.

        Only VALUE items are filtered. No change to persisted print_enabled,
        visible, canvas objects, source arrays or screen presentation.
        """

        self._annotation_print_mode = bool(enabled)
        selected = included_value_ids if enabled else None
        self.refresh_shared_vertical_rulers()
        for rendered in self._rendered.values():
            for item in (rendered.annotation_items or {}).values():
                item.set_print_mode(
                    self._annotation_print_mode, included_value_ids=selected
                )
        self._annotation_overlay.set_print_mode(
            self._annotation_print_mode, included_value_ids=selected
        )

    def create_variant_print_clone(
        self, layout: TabletLayout, *, dataset: Dataset, track_mapping: dict[str, str],
        language: AppLanguage,
        included_value_annotation_ids: tuple[str, ...] | None = None,
    ) -> TabletView:
        """Copy a chosen print layout and remap annotations without touching the live tablet."""
        if self._dataset is not dataset:
            raise TabletPrintVariantError("axis")
        resolution = resolve_vertical_axis(
            dataset, layout.vertical_index_id,
            prefer_calendar_time=dataset_has_absolute_calendar_time(dataset),
        )
        if resolution.index is None or resolution.index.index_id != self.vertical_index_id:
            raise TabletPrintVariantError("axis")
        if resolution.replace_layout_index:
            layout = deepcopy(layout)
            layout.vertical_index_id = resolution.index.index_id
        target_ids = {track.track_id for track in layout.visible_tracks()}
        mapped: list[CanvasObject] = []
        included_values = (frozenset(included_value_annotation_ids)
                           if included_value_annotation_ids is not None else None)
        for item in self._canvas_objects:
            copied = deepcopy(item)
            if is_annotation_object(item):
                record = annotation_from_canvas(item)
                print_enabled = (
                    record.annotation_id in included_values
                    if record.kind is AnnotationKind.VALUE and included_values is not None
                    else record.print_enabled
                )
                if not record.visible or not print_enabled:
                    # A nonprinted annotation cannot be made printable by the
                    # variant handoff; retain it only when its track is known.
                    if record.track_id not in track_mapping:
                        continue
                else:
                    bound = self._annotation_target_track(record)
                    if bound is None or (record.track_id and record.track_id not in self._rendered):
                        raise TabletPrintVariantError("annotations")
                    target = track_mapping.get(bound.definition.track_id)
                    if target is None or target not in target_ids:
                        raise TabletPrintVariantError("annotations")
                    copied.track_id = target
                    mapped.append(copied)
                    continue
            if copied.track_id is not None:
                target = track_mapping.get(copied.track_id)
                if target is None or target not in target_ids:
                    raise TabletPrintVariantError("annotations")
                copied.track_id = target
            mapped.append(copied)

        clone = self._create_print_clone(language=language, layout=layout, canvas_objects=mapped)
        try:
            if clone.vertical_index_id != self.vertical_index_id or clone.visible_depth_range != self.visible_depth_range:
                raise TabletPrintVariantError("axis")
            return clone
        except Exception:
            clone.close()
            clone.deleteLater()
            raise

    def create_print_clone(self, *, language: AppLanguage | None = None) -> TabletView:
        """Create an off-screen copy used by preview, PDF and printer rendering.

        Printing changes the visible vertical range and temporarily resizes
        columns for each page.  Those operations must never run against the
        operator's live tablet because they produce visible scrolling and
        flashing during long jobs.
        """

        return self._create_print_clone(language=language)

    def _create_print_clone(
        self, *,
        language: AppLanguage | None,
        layout: TabletLayout | None = None,
        canvas_objects: list[CanvasObject] | None = None,
    ) -> TabletView:
        density_samples = self.print_density_samples() if layout is None else None
        clone = TabletView(language=language or self._localizer.language)
        try:
            clone._print_source_density_samples = density_samples
            clone.setProperty("geoworkbench-print-clone", True)
            clone.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
            clone.resize(max(1, self.width()), max(1, self.height()))
            clone.set_image_assets(dict(self._image_assets))
            clone.set_canvas_objects(list(self._canvas_objects) if canvas_objects is None else canvas_objects)
            clone.set_lithology(
                list(self._lithology),
                tuple(self._lithotype_catalog.values()),
                refresh=False,
            )
            clone.set_cuttings(list(self._cuttings), refresh=False)
            clone.set_stratigraphy(list(self._stratigraphy), refresh=False)
            clone.set_interpretations(
                list(self._interpretations),
                self._selected_interpretation_id,
                refresh=False,
            )
            if self._selected_interpretation_id is not None and self._selected_interval_id is not None:
                clone._interpretation_selection.select_interval(
                    self._selected_interpretation_id,
                    self._selected_interval_id,
                )
            clone.set_layout_and_dataset(
                deepcopy(self._layout_model if layout is None else layout),
                self._dataset,
                preserve_current_range=False,
            )
            visible_range = self.visible_depth_range
            if visible_range is not None:
                clone.set_visible_depth(*visible_range)
            clone.show()
            QApplication.processEvents()
            if layout is not None:
                # A different authored form has its own settled graph geometry.
                # This snapshot must never reuse the old form's track IDs.
                clone._print_source_density_samples = clone.print_density_samples()
            return clone
        except Exception:
            clone.close()
            clone.deleteLater()
            raise

    def annotation_request_at_view_center(
        self,
        kind: AnnotationKind | str,
        *,
        track_id: str | None = None,
    ) -> dict[str, object] | None:
        if self._dataset is None or not self._layout_model.tracks:
            return None
        try:
            normalized_kind = (
                kind
                if isinstance(kind, AnnotationKind)
                else AnnotationKind(str(kind))
            )
        except ValueError:
            return None
        selected_track = track_id
        if selected_track is None or not any(
            track.track_id == selected_track for track in self._layout_model.tracks
        ):
            selected_track = next(
                (
                    track.track_id
                    for track in self._layout_model.tracks
                    if track.kind is not TrackKind.DEPTH
                ),
                self._layout_model.tracks[0].track_id,
            )
        visible = self.visible_depth_range or self._axis_bounds()
        if visible is None:
            return None
        axis_value = (visible[0] + visible[1]) / 2.0
        depth = self._axis_to_depth_value(axis_value)
        return self._annotation_request_payload(
            track_id=selected_track,
            depth=depth,
            axis_value=axis_value,
            x_fraction=0.5,
            kind=normalized_kind,
        )

    def set_lithology(
        self,
        intervals: list[LithologyInterval],
        catalog: tuple[CatalogLithotype, ...],
        *,
        refresh: bool = True,
    ) -> None:
        self._lithology = tuple(intervals)
        self._lithology_index = IntervalOverlapIndex.build(self._lithology)
        self._lithotype_catalog = {item.lithotype_id: item for item in catalog}
        if refresh:
            self.refresh_view()

    def refresh_lithology_history(
        self, intervals: list[LithologyInterval], catalog: tuple[CatalogLithotype, ...]
    ) -> None:
        """Update lithology graphics without replacing the existing plot tree."""
        self.set_lithology(intervals, catalog, refresh=False)
        self.cancel_lithology_interaction()
        for rendered in self._rendered.values():
            plot = rendered.plot
            if plot is None:
                continue
            track_id = rendered.definition.track_id
            if rendered.definition.kind is TrackKind.LITHOLOGY:
                for item in (rendered.lithology_items or {}).values():
                    plot.removeItem(item)
                for item in (rendered.lithology_label_items or {}).values():
                    self._overlay_layers.unregister(
                        OverlayLayerKind.ANNOTATION, track_id, item
                    )
                    plot.removeItem(item)
                rendered.lithology_items = self._populate_lithology(
                    rendered.widget, rendered.definition
                )
                rendered.lithology_label_items = self._populate_lithology_labels(
                    rendered.widget, rendered.definition
                )
                for item in rendered.lithology_label_items.values():
                    self._overlay_layers.register(
                        OverlayLayerKind.ANNOTATION, track_id, item
                    )
            elif rendered.definition.kind in {TrackKind.TEXT, TrackKind.INTERPRETATION}:
                self._refresh_interpretation_descriptions(rendered)
        current = self.visible_depth_range
        if current is not None:
            self._update_lithology_text_visibility(*current)

    @property
    def geological_input_mode(self) -> GeologicalInputMode:
        return self._geological_input_mode

    def set_geological_input_mode(self, mode: GeologicalInputMode | str) -> None:
        """Select a creation/edit tool while retaining Shift+drag shortcuts."""

        self.cancel_lithology_interaction()
        self.cancel_sample_interaction()
        self.cancel_stratigraphy_interaction()
        self._geological_input_mode = GeologicalInputMode(mode)
        self._apply_geological_mode_cursors()

    def _apply_geological_mode_cursors(self) -> None:
        self._apply_curve_pencil_cursors()

    def _apply_geological_mode_cursors_base(self) -> None:
        for rendered in self._rendered.values():
            if rendered.plot is None or not _qt_object_is_alive(rendered.plot):
                continue
            kind = rendered.definition.kind
            active = (
                (
                    self._geological_input_mode is GeologicalInputMode.LITHOLOGY
                    and kind is TrackKind.LITHOLOGY
                )
                or (
                    self._geological_input_mode is GeologicalInputMode.SAMPLE
                    and kind in {TrackKind.CUTTINGS, TrackKind.CALCIMETRY, TrackKind.LBA}
                )
                or (
                    self._geological_input_mode is GeologicalInputMode.STRATIGRAPHY
                    and kind is TrackKind.STRATIGRAPHY
                )
                or (
                    self._geological_input_mode is GeologicalInputMode.DESCRIPTION
                    and kind in {TrackKind.TEXT, TrackKind.INTERPRETATION}
                )
                or (
                    self._geological_input_mode is GeologicalInputMode.EDIT
                    and kind
                    in {
                        TrackKind.LITHOLOGY,
                        TrackKind.CUTTINGS,
                        TrackKind.CALCIMETRY,
                        TrackKind.LBA,
                        TrackKind.STRATIGRAPHY,
                        TrackKind.TEXT,
                        TrackKind.INTERPRETATION,
                    }
                )
            )
            cursor = Qt.CursorShape.CrossCursor if active else Qt.CursorShape.ArrowCursor
            try:
                viewport = rendered.plot.viewport()
            except RuntimeError:
                continue
            if _qt_object_is_alive(viewport):
                viewport.setCursor(cursor)
            if _qt_object_is_alive(rendered.plot):
                rendered.plot.setCursor(cursor)

    def set_cuttings(
        self, samples: list[CuttingsSample], *, refresh: bool = True
    ) -> None:
        self._cuttings = tuple(samples)
        self._cuttings_index = IntervalOverlapIndex.build(self._cuttings)
        self._calcimetry_presence = (
            any(sample.calcite_percent is not None for sample in self._cuttings),
            any(sample.dolomite_percent is not None for sample in self._cuttings),
            any(
                sample.total_carbonate_percent is not None
                for sample in self._cuttings
            ),
        )
        if refresh:
            self.refresh_view()

    def stratigraphy_interval_at_depth(self, depth: float) -> StratigraphyInterval | None:
        value = float(depth)
        candidates = self._stratigraphy_index.overlapping(value, value)
        matches = [
            item for item in candidates if item.top_depth <= value < item.bottom_depth
        ]
        if not matches:
            matches = [item for item in candidates if value == item.bottom_depth]
        if not matches:
            return None
        return min(
            matches,
            key=lambda item: (
                item.bottom_depth - item.top_depth,
                -stratigraphy_rank_order(item.rank)[0],
                item.interval_id,
            ),
        )

    def lithology_interval_at_depth(self, depth: float) -> LithologyInterval | None:
        value = float(depth)
        candidates = self._lithology_index.overlapping(value, value)
        # Use half-open intervals so a shared boundary belongs to the deeper
        # interval.  The final bottom is accepted as a fallback for usability.
        matches = [
            item for item in candidates if item.top_depth <= value < item.bottom_depth
        ]
        if not matches:
            matches = [
                item for item in candidates if np.isclose(item.bottom_depth, value)
            ]
        return max(matches, key=lambda item: item.top_depth) if matches else None

    def cuttings_sample_at_depth(self, depth: float) -> CuttingsSample | None:
        value = float(depth)
        candidates = self._cuttings_index.overlapping(value, value)
        matches = [item for item in candidates if item.top_depth <= value < item.bottom_depth]
        if not matches:
            matches = [item for item in candidates if np.isclose(item.bottom_depth, value)]
        return max(matches, key=lambda item: item.top_depth) if matches else None

    def editable_sample_at_depth(
        self,
        depth: float,
        kind: TrackKind,
        *,
        calcimetry_show_total: bool | None = None,
    ) -> CuttingsSample | None:
        """Resolve the sample that actually renders in a geological track.

        Analysis and description intervals may overlap imported cuttings.  A
        generic depth hit-test can therefore select a different sample than the
        one visible in the clicked column.  Filter by track semantics first,
        then prefer the narrowest interval.
        """

        value = float(depth)
        candidates = self._cuttings_index.overlapping(value, value)

        def belongs_to_track(sample: CuttingsSample) -> bool:
            if kind is TrackKind.CUTTINGS:
                return bool(sample.components)
            if kind is TrackKind.CALCIMETRY:
                return (
                    sample.calcite_percent is not None
                    or sample.dolomite_percent is not None
                    or (
                        calcimetry_show_total is not False
                        and sample.total_carbonate_percent is not None
                    )
                )
            if kind is TrackKind.LBA:
                return any(
                    bool(item)
                    for item in (
                        sample.lba_group,
                        sample.lba_type_id,
                        sample.lba_intensity,
                        sample.lba_color,
                        sample.lba_distribution,
                        sample.lba_cut,
                        sample.lba_cut_speed,
                        sample.lba_cut_color,
                        sample.lba_residue_type,
                        sample.lba_residue_color,
                        sample.lba_odour,
                        sample.lba_stain,
                        sample.lba_description,
                        sample.lba_description_i18n,
                    )
                )
            if kind in {TrackKind.TEXT, TrackKind.INTERPRETATION}:
                return bool(sample.description or sample.description_i18n)
            return True

        matches = [
            item
            for item in candidates
            if belongs_to_track(item) and item.top_depth <= value < item.bottom_depth
        ]
        if not matches:
            matches = [
                item
                for item in candidates
                if belongs_to_track(item) and np.isclose(item.bottom_depth, value)
            ]
        if not matches:
            return None
        return min(
            matches,
            key=lambda item: (
                item.bottom_depth - item.top_depth,
                -item.top_depth,
                item.sample_id,
            ),
        )

    def _emit_geological_edit_request(
        self,
        definition: TrackDefinition,
        depth: float,
    ) -> bool:
        if definition.kind is TrackKind.STRATIGRAPHY:
            stratigraphy_interval = self.stratigraphy_interval_at_depth(depth)
            if stratigraphy_interval is None:
                return False
            self.stratigraphy_interval_edit_requested.emit(
                stratigraphy_interval.interval_id
            )
            return True
        if definition.kind is TrackKind.LITHOLOGY:
            lithology_interval = self.lithology_interval_at_depth(depth)
            if lithology_interval is None:
                return False
            self.lithology_interval_edit_requested.emit(
                lithology_interval.interval_id
            )
            return True

        sample = self.editable_sample_at_depth(
            depth,
            definition.kind,
            calcimetry_show_total=definition.calcimetry_show_total,
        )
        if sample is None:
            return False
        if definition.kind in {TrackKind.TEXT, TrackKind.INTERPRETATION}:
            self.description_edit_requested.emit(sample.sample_id)
            return True
        if definition.kind in {TrackKind.CALCIMETRY, TrackKind.LBA}:
            self.analysis_sample_edit_requested.emit(sample.sample_id)
            return True
        if definition.kind is TrackKind.CUTTINGS:
            self.cuttings_sample_edit_requested.emit(sample.sample_id)
            return True
        return False

    def set_stratigraphy(
        self, intervals: list[StratigraphyInterval], *, refresh: bool = True
    ) -> None:
        self._stratigraphy = tuple(intervals)
        self._stratigraphy_index = IntervalOverlapIndex.build(self._stratigraphy)
        if refresh:
            self.refresh_view()

    def _bind_layout_model(
        self, layout_model: TabletLayout, *, preserve_current_range: bool
    ) -> None:
        if not isinstance(layout_model, TabletLayout):
            raise TypeError("Ожидалась модель планшета")
        previous_range = self.visible_depth_range
        previous_index = self.vertical_index_id
        same_axis = (
            previous_index is None
            or layout_model.vertical_index_id is None
            or layout_model.vertical_index_id == previous_index
        )
        self._layout_mutations.bind(layout_model)
        if (
            preserve_current_range
            and previous_range is not None
            and same_axis
            and layout_model.visible_depth_top is None
            and layout_model.visible_depth_bottom is None
        ):
            # Changing a form/layout must not throw away the user's current
            # depth scale and scroll position.  The range is normalized against
            # the dataset during refresh, so it remains safe for the new tracks.
            self._layout_mutations.set_visible_depth(*previous_range)
        self._layout_model = layout_model
        was_blocked = self._fit_width_button.blockSignals(True)
        self._fit_width_button.setChecked(layout_model.localize_factory_labels)
        self._fit_width_button.blockSignals(was_blocked)
        self._cursor_depth = layout_model.cursor_depth

    def set_layout_model(self, layout_model: TabletLayout) -> None:
        self._bind_layout_model(layout_model, preserve_current_range=True)
        self._prefer_calendar_time_axis_for_geoscape(self._dataset)
        self.refresh_view()
        if self._cursor_depth is not None and self._dataset is not None:
            self.set_cursor_depth(self._cursor_depth)

    def set_layout_and_dataset(
        self,
        layout_model: TabletLayout,
        dataset: Dataset | None,
        *,
        preserve_current_range: bool = True,
    ) -> None:
        """Install a form layout and its dataset in one render pass.

        MainWindow uses this method inside a transaction.  Rendering the candidate
        before committing it to ProjectSession prevents a failed form from leaving
        the saved working layout half-replaced.
        """

        self._replace_dataset_reference(dataset)
        self._bind_layout_model(
            layout_model, preserve_current_range=preserve_current_range
        )
        self._prefer_calendar_time_axis_for_geoscape(dataset)
        self.refresh_view()
        if self._cursor_depth is not None and self._dataset is not None:
            self.set_cursor_depth(self._cursor_depth)

    @property
    def cursor_depth(self) -> float | None:
        return self._cursor_depth

    def set_cursor_enabled(self, enabled: bool) -> None:
        self._cursor_enabled = enabled
        self._overlay_layers.set_visible(OverlayLayerKind.CURSOR, enabled)
        for rendered in self._rendered.values():
            if rendered.cursor_line is not None:
                rendered.cursor_line.setVisible(enabled)
            if rendered.cursor_label is not None:
                rendered.cursor_label.setVisible(enabled and self._cursor_depth is not None)
        if enabled and self._cursor_depth is None:
            depth_range = self.visible_depth_range
            if depth_range is not None:
                self.set_cursor_depth(sum(depth_range) / 2.0)
        elif enabled and self._cursor_depth is not None:
            self._update_cursor_labels(self._cursor_depth)
        self._sync_gis_profile_panel()

    def set_cursor_depth(self, depth: float) -> None:
        if self._dataset is None or not np.isfinite(depth):
            return
        axis_values = self._axis_values()
        nearest = self._nearest_axis_index(float(depth))
        if nearest is None:
            return
        bounded = float(axis_values[nearest])
        self._cursor_depth = bounded
        self._overlay_layers.mark_dirty(OverlayLayerKind.CURSOR)
        self._cursor_guard = True
        try:
            for rendered in self._rendered.values():
                if rendered.cursor_line is not None:
                    rendered.cursor_line.setPos(bounded)
                    rendered.cursor_line.setVisible(self._cursor_enabled)
        finally:
            self._cursor_guard = False
        self._update_cursor_labels(bounded)
        self.cursor_changed.emit(bounded, self.cursor_summary(bounded))
        self._sync_gis_profile_panel()

    def set_cursor_style(self, color: str, width: float) -> None:
        if not pg.mkColor(color).isValid():
            raise ValueError("Некорректный цвет визирной линии")
        if not np.isfinite(width) or not 0.5 <= width <= 10.0:
            raise ValueError("Толщина визирной линии должна быть от 0.5 до 10 px")
        self._cursor_color = color
        self._cursor_width = float(width)
        for rendered in self._rendered.values():
            if rendered.cursor_line is not None:
                rendered.cursor_line.setPen(pg.mkPen(self._cursor_color, width=self._cursor_width))

    def cursor_summary(self, depth: float) -> str:
        if self._dataset is None:
            return ""
        axis_values = self._axis_values()
        index = self._nearest_axis_index(float(depth))
        if index is None:
            return ""
        depths = np.asarray(self._dataset.depth, dtype=float)
        sample_depth = float(depths[index])
        depth_unit = self._localizer.text("tablet.depth_span_unit")
        depth_index = next(
            (item for item in self._dataset.indexes.values() if item.role is IndexRole.DEPTH),
            None,
        )
        if depth_index is not None and depth_index.unit:
            depth_unit = depth_index.unit
        values = [f"{self._localizer.text('cursor.depth')}: {sample_depth:g} {depth_unit}"]
        descriptor = self._axis_descriptor()
        absolute_datetime = format_datetime_at_row(self._dataset, index)
        if absolute_datetime is not None:
            values.insert(
                0,
                f"{self._localizer.text('cursor.datetime')}: {absolute_datetime}",
            )
        elif descriptor is not None and descriptor.is_time:
            values.insert(
                0,
                f"{self._localizer.text('cursor.time')}: "
                f"{self._format_axis_value(float(axis_values[index]))}",
            )
        interval = self.lithology_interval_at_depth(sample_depth)
        if interval is not None:
            lithotype = self._lithotype_catalog.get(interval.lithotype_id)
            rock = self._localized_lithotype_name(lithotype, interval.lithotype_id)
            interval_text = (
                f"{self._localizer.text('cursor.lithology')}: {rock} "
                f"({interval.top_depth:g}–{interval.bottom_depth:g} {depth_unit})"
            )
            interval_description = localized_text(
                interval.description_i18n,
                self._localizer.language,
                legacy=interval.description,
            )
            if interval_description:
                interval_text += f" — {interval_description}"
            values.append(interval_text)
        active_stratigraphy = sorted(
            self._stratigraphy_index.overlapping(sample_depth, sample_depth),
            key=lambda item: (stratigraphy_rank_order(item.rank), item.top_depth),
        )
        for stratigraphy in active_stratigraphy:
            stratigraphy_name = localized_text(
                stratigraphy.name_i18n,
                self._localizer.language,
                legacy=stratigraphy.name,
            )
            stratigraphy_description = localized_text(
                stratigraphy.description_i18n,
                self._localizer.language,
                legacy=stratigraphy.description,
            )
            label = " / ".join(
                value
                for value in (stratigraphy.rank, stratigraphy.code, stratigraphy_name)
                if value
            )
            values.append(
                f"{self._localizer.text('cursor.stratigraphy')}: {label} "
                f"({stratigraphy.top_depth:g}–{stratigraphy.bottom_depth:g} {depth_unit})"
                + (f" — {stratigraphy_description}" if stratigraphy_description else "")
            )
        interpretation = self._current_interpretation()
        if interpretation is not None:
            for interpretation_interval in interpretation.intervals:
                if (
                    interpretation_interval.top_depth
                    <= sample_depth
                    <= interpretation_interval.bottom_depth
                ):
                    interval_text = (
                        f"{self._localizer.text('cursor.interpretation')} «{interpretation.name}»: "
                        f"{interpretation_interval.interval_type} / "
                        f"{interpretation_interval.label} "
                        f"({interpretation_interval.top_depth:g}–"
                        f"{interpretation_interval.bottom_depth:g} {depth_unit})"
                    )
                    if interpretation_interval.comment:
                        interval_text += f" — {interpretation_interval.comment}"
                    values.append(interval_text)
        sample = self.cuttings_sample_at_depth(sample_depth)
        if sample is not None:
            parts = []
            for component in sample.components:
                lithotype = self._lithotype_catalog.get(component.lithotype_id)
                name = self._localized_lithotype_name(lithotype, component.lithotype_id)
                parts.append(f"{name}: {component.percentage:g}%")
            if parts:
                values.append(
                    f"{self._localizer.text('cursor.cuttings')} "
                    f"{sample.top_depth:g}–{sample.bottom_depth:g} {depth_unit}: "
                    + "; ".join(parts)
                )
            if any(value is not None for value in (
                sample.calcite_percent, sample.dolomite_percent,
                sample.total_carbonate_percent,
            )):
                residue = sample.insoluble_residue_percent
                components = []
                if sample.calcite_percent is not None:
                    components.append(f"CaCO₃ {sample.calcite_percent:g}%")
                if sample.dolomite_percent is not None:
                    components.append(f"CaMg(CO₃)₂ {sample.dolomite_percent:g}%")
                if sample.total_carbonate_percent is not None:
                    components.append(
                        f"{self._localizer.text('tablet.calcimetry_total')}: "
                        f"{sample.total_carbonate_percent:g}%"
                    )
                if residue is not None:
                    components.append(
                        f"{self._localizer.text('cursor.insoluble_residue')} {residue:g}%"
                    )
                values.append(
                    f"{self._localizer.text('cursor.calcimetry')}: " + "; ".join(components)
                )
            lba = [
                f"G={sample.lba_group}" if sample.lba_group is not None else None,
                sample.lba_type_id,
                f"I={sample.lba_intensity}" if sample.lba_intensity is not None else None,
                sample.lba_color,
                sample.lba_distribution,
                sample.lba_cut,
                sample.lba_cut_speed,
                sample.lba_cut_color,
                sample.lba_residue_type,
                sample.lba_residue_color,
                sample.lba_odour,
                sample.lba_stain,
                localized_text(
                    sample.lba_description_i18n,
                    self._localizer.language,
                    legacy=sample.lba_description,
                ),
            ]
            if any(lba):
                values.append(
                    f"{self._localizer.text('cursor.lba')}: "
                    + "; ".join(value for value in lba if value)
                )
            analysis_interpretation = localized_text(
                sample.analysis_interpretation_i18n,
                self._localizer.language,
                legacy=sample.analysis_interpretation,
            )
            if analysis_interpretation:
                values.append(
                    f"{self._localizer.text('cursor.geologist_interpretation')}: "
                    + analysis_interpretation
                )
        seen: set[str] = set()
        for definition in self._layout_model.visible_tracks():
            for mnemonic in definition.curve_mnemonics:
                if mnemonic in seen:
                    continue
                curve = self._dataset.curve_by_mnemonic(mnemonic)
                if curve is None or index >= curve.values.size:
                    continue
                value = float(curve.values[index])
                if not np.isfinite(value):
                    continue
                unit = (curve.metadata.unit or "").strip()
                display_name = self._curve_display_name(definition, mnemonic, curve)
                time_text = format_time_curve_at_row(self._dataset, curve, index)
                if time_text is not None:
                    values.append(f"{display_name} [{mnemonic}]: {time_text}")
                else:
                    values.append(
                        f"{display_name} [{mnemonic}]: {value:g}{f' {unit}' if unit else ''}"
                    )
                seen.add(mnemonic)
        return " | ".join(values)

    def add_track(self, definition: TrackDefinition) -> None:
        self._layout_mutations.add_track(definition)
        self.refresh_view()

    def remove_track(self, track_id: str) -> None:
        self._layout_mutations.remove_track(track_id)
        self.refresh_view()

    def refresh_interpretation_tracks(
        self, layout: TabletLayout, dataset: Dataset, mnemonics: tuple[str, ...],
    ) -> None:
        """Append calculated tracks without retiring the live tablet plot tree.

        Calculation mutates the current layout in place and may append tracks
        or change their curve membership. Form replacement, axis changes and
        any other topology change still use the full transactional render.
        """
        visible = layout.visible_tracks()
        existing_ids = tuple(self._rendered)
        requested_ids = tuple(definition.track_id for definition in visible)
        current = self.visible_depth_range
        if (
            self._dataset is not dataset
            or self._layout_model is not layout
            or not existing_ids
            or requested_ids[:len(existing_ids)] != existing_ids
            or current is None
            or self._layout_rebuild_active
            or any(
                self._rendered[definition.track_id].definition is not definition
                or not _qt_object_is_alive(self._rendered[definition.track_id].widget)
                or not _qt_object_is_alive(self._rendered[definition.track_id].plot)
                for definition in visible[:len(existing_ids)]
            )
        ):
            self.set_layout_and_dataset(layout, dataset)
            return

        # Refresh data and changed curve membership using the established
        # in-place rendering path. Include all calculated curve bindings,
        # not only newly created mnemonics (a calculation may overwrite data).
        self.refresh_dataset_curves(dataset, mnemonics)
        appended = visible[len(existing_ids):]
        if not appended:
            return

        top, bottom = current
        axis_descriptor = self._axis_descriptor()
        # Creating a view can emit a range signal; do not let the new view's
        # default range overwrite the retained tracks' synchronized MD window.
        previous_guard = self._depth_range_guard
        self._depth_range_guard = True
        try:
            created = self._track_lifecycle.create_entries(
                appended,
                identify=lambda definition: definition.track_id,
                create=lambda definition: self._create_rendered_track(
                    definition, top, bottom, axis_descriptor,
                ),
                rollback=self._dispose_rendered_track,
                on_rollback_error=lambda track_id, exc: log_exception(
                    "tablet.track.rollback.failed", exc, track_id=track_id
                ),
            )
        finally:
            self._depth_range_guard = previous_guard
        self._rendered.update(created)
        for rendered in created.values():
            self._tracks_layout.addWidget(rendered.widget)
        self._update_track_canvas_width()
        self._rebuild_group_headers()
        self._synchronize_track_header_bands()
        self._apply_geological_mode_cursors()
        self._synchronize_track_heights()
        self._synchronize_depth_ranges(top, bottom)
        self._synchronize_vertical_rulers(top, bottom)
        self._update_lithology_text_visibility(top, bottom)
        self._update_stratigraphy_text_visibility(top, bottom)
        self._apply_interpretation_selection_style()
        self._apply_track_selection_style()
        self._apply_curve_selection_style()
        if self._cursor_depth is not None:
            self._update_cursor_labels(self._cursor_depth)
        self._update_navigation_controls()
        self._refresh_curve_pencil_targets()
        self._refresh_annotation_overlay()
        self._resize_restore_timer.start(0)

    def _create_rendered_track(
        self,
        definition: TrackDefinition,
        visible_top: float | None,
        visible_bottom: float | None,
        axis_descriptor: VerticalAxisDescriptor | None,
    ) -> RenderedTrack:
        """Build and register one track through the lifecycle adapter boundary."""

        track = TabletTrackWidget(
            definition,
            self._navigation_hint,
            axis_descriptor,
            localizer=self._localizer,
        )
        track.title.setText(self._localized_track_title(definition))
        if definition.kind is TrackKind.LITHOLOGY:
            hint = self._localizer.text("lithology.drag_hint")
        elif definition.kind in {
            TrackKind.CUTTINGS,
            TrackKind.CALCIMETRY,
            TrackKind.LBA,
        }:
            hint = self._localizer.text("cuttings.drag_hint")
        elif definition.kind in {TrackKind.TEXT, TrackKind.INTERPRETATION}:
            hint = self._localizer.text("description.drag_hint")
        elif definition.kind in {
            TrackKind.DEPTH,
            TrackKind.CURVE,
            TrackKind.GAS,
            TrackKind.DEXP,
        }:
            hint = f"{self._navigation_hint}\n{self._localizer.text('statistics.drag_hint')}"
        else:
            hint = self._navigation_hint
        track.plot.setToolTip(hint)
        track.title.setToolTip(hint)
        track.selected.connect(self._track_selected_from_widget)
        track.width_change_requested.connect(self._resize_track_from_widget)
        track.header_drag_started.connect(self._start_track_header_drag)
        track.header_drag_moved.connect(self._move_track_header_drag)
        track.header_drag_finished.connect(self._finish_track_header_drag)
        track.context_requested.connect(self.show_track_context_menu)
        track.edit_requested.connect(self.track_full_edit_requested.emit)
        track.curve_selected.connect(self._curve_header_selected)
        track.curve_context_requested.connect(self._curve_header_context)
        track.curve_edit_requested.connect(self.track_curve_settings_requested.emit)
        track.curve_range_change_requested.connect(self.track_curve_range_requested.emit)
        track.curve_auto_range_requested.connect(self.track_curve_auto_range_requested.emit)
        track.curve_unit_change_requested.connect(self.track_curve_unit_requested.emit)
        track.curve_scale_change_requested.connect(self.track_curve_scale_requested.emit)
        (
            legend_labels,
            curve_items,
            relative_fill_items,
            relative_baseline_item,
        ) = self._populate_track(track, definition, visible_top, visible_bottom)
        lithology_items = self._populate_lithology(track, definition)
        lithology_label_items = self._populate_lithology_labels(track, definition)
        lithology_description_items, description_frames = self._populate_lithology_descriptions(
            track, definition
        )
        # Professional annotations live once in the canvas-wide overlay;
        # rendered tracks deliberately keep no duplicate annotation items.
        annotation_items: dict[str, TabletAnnotationItem] = {}
        rendered = RenderedTrack(
            definition,
            track,
            track.plot,
            legend_labels,
            curve_items,
            annotation_items,
            lithology_items,
            lithology_label_items,
            lithology_description_items,
            self._populate_cuttings(track, definition),
            self._populate_sample_analysis(track, definition),
            self._populate_stratigraphy(track, definition),
            *self._populate_interpretation(track, definition),
            curve_render_keys={},
            relative_fill_items=relative_fill_items,
            relative_baseline_item=relative_baseline_item,
            description_frames=description_frames,
        )
        view_box = track.plot.getViewBox()
        view_box.disableAutoRange(axis=pg.ViewBox.YAxis)
        self._apply_depth_limits(view_box)
        track.plot.sigYRangeChanged.connect(self._on_depth_range_changed)
        self._install_analysis_region(rendered)
        self._register_track_overlays(rendered)
        self._install_cursor(rendered)
        if definition.kind is TrackKind.INTERPRETATION:
            track.plot.scene().sigMouseClicked.connect(
                lambda event, entry=rendered: self._interpretation_plot_clicked(
                    entry, event
                )
            )
        viewport = track.plot.viewport()
        viewport.installEventFilter(self)
        self._depth_viewports[viewport] = track.plot
        self._register_wheel_targets(track, track.plot)
        if definition.kind is TrackKind.INTERPRETATION:
            self._interpretation_viewports[viewport] = rendered
            cursor = (
                Qt.CursorShape.CrossCursor
                if self._interval_edit_mode is IntervalEditMode.CREATE
                else Qt.CursorShape.SizeVerCursor
                if self._interval_edit_mode is IntervalEditMode.RESIZE
                else Qt.CursorShape.ArrowCursor
            )
            viewport.setCursor(cursor)
        return rendered

    def _dispose_rendered_track(self, rendered: RenderedTrack) -> None:
        """Release one track without ever dereferencing a dead Qt wrapper.

        Import recovery, form switching and pencil teardown may all request a
        rebuild in the same event-loop turn.  Qt can therefore destroy a child
        ``CurveHeaderEditor`` before Python drains the previous registry.  Every
        cleanup operation is best-effort and the Python registries are cleared
        regardless, so the operation is safe to repeat.
        """

        track_id = rendered.definition.track_id
        widget = rendered.widget
        plot = rendered.plot
        try:
            if _qt_object_is_alive(rendered.widget):
                rendered.widget.prepare_for_disposal()
        except BaseException as exc:  # cleanup must never block recovery
            log_exception("tablet.track.dispose.widget_failed", exc, track_id=track_id)

        viewport: QObject | None = None
        if plot is not None and _qt_object_is_alive(plot):
            try:
                viewport = plot.viewport()
            except RuntimeError:
                viewport = None
        _safe_remove_event_filter(viewport, self)
        if viewport is not None:
            try:
                self._depth_viewports.pop(viewport, None)
                self._interpretation_viewports.pop(viewport, None)
            except RuntimeError:
                pass

        for target, registered_plot in tuple(self._wheel_targets.items()):
            if not _qt_object_is_alive(target) or registered_plot is plot:
                _safe_remove_event_filter(target, self)
                try:
                    self._wheel_targets.pop(target, None)
                except RuntimeError:
                    pass

        self._overlay_layers.clear_track(track_id)
        self._tooltip_items.pop(track_id, None)
        self._rubber_band_items.pop(track_id, None)
        if plot is not None and _qt_object_is_alive(plot):
            try:
                # pyqtgraph closes proxy/menu/axis objects explicitly for PySide
                # before the parent QWidget destroys its native graphics scene.
                if plot.plotItem is not None:
                    plot.close()
                # PlotWidget.close() detaches itself with setParent(None).
                # Restore ownership before settling the track's DeferredDelete:
                # otherwise its native viewport/scene outlives the track and is
                # collected unpredictably while the next plot is constructed.
                if _qt_object_is_alive(plot) and _qt_object_is_alive(widget):
                    plot.setParent(widget)
            except RuntimeError as exc:
                log_exception("tablet.track.dispose.plot_failed", exc, track_id=track_id)
        try:
            if _qt_object_is_alive(widget):
                self._tracks_layout.removeWidget(widget)
        except RuntimeError:
            pass
        _safe_delete_later(widget)


    def clear(self) -> None:
        self.clear_gis_profile()
        # A full widget-tree rebuild invalidates the active track and all header
        # editors.  Leave pencil mode before disposal instead of carrying stale
        # Qt references into the next form.  Data-only pencil updates use
        # refresh_dataset_curves() and therefore do not pass through this path.
        if self._curve_pencil_enabled:
            log_event(
                "tablet.pencil.cancelled_for_full_rebuild",
                track_id=self._curve_pencil_track_id or "",
                mnemonic=self._curve_pencil_mnemonic or "",
            )
            self.set_curve_pencil_mode(False)
        else:
            self.cancel_curve_pencil_gesture()
        self.cancel_interval_interaction(emit_signal=False)
        self.cancel_lithology_interaction()
        self.cancel_sample_interaction()
        self.cancel_interval_analysis(clear_interval=False)
        self._dirty_registry.clear()
        self._annotation_overlay.set_entries([])
        self._track_lifecycle.dispose_entries(
            self._rendered,
            self._dispose_rendered_track,
            on_error=lambda track_id, exc: log_exception(
                "tablet.track.dispose.failed", exc, track_id=track_id
            ),
        )
        self._rendered.clear()
        self._geology_window = None
        self._shared_vertical_ruler_layout = None
        self._overlay_layers.clear()
        self._tooltip_items.clear()
        self._rubber_band_items.clear()
        self._depth_viewports.clear()
        self._wheel_targets.clear()
        self._interpretation_viewports.clear()
        for layout in (self._group_header_layout, self._tracks_layout):
            _clear_passive_tablet_layout(layout)

    def refresh_view(self) -> None:
        if self._layout_rebuild_active:
            log_event("tablet.render.full.skipped", reason="already-rebuilding")
            return
        self._layout_rebuild_active = True
        render_started_at = perf_counter()
        memory_started = process_memory_snapshot()
        log_event(
            "tablet.render.full.started",
            dataset_id=self._dataset.dataset_id if self._dataset is not None else "",
            tracks=len(self._layout_model.tracks),
            visible_tracks=len(self._layout_model.visible_tracks()),
            pencil_active=self._curve_pencil_enabled,
        )
        try:
            self._refresh_view_impl()
        except BaseException as exc:
            log_exception(
                "tablet.render.full.failed",
                exc,
                dataset_id=self._dataset.dataset_id if self._dataset is not None else "",
                tracks=len(self._layout_model.tracks),
            )
            raise
        else:
            memory_finished = process_memory_snapshot()
            peak_candidates = [
                value
                for value in (
                    memory_started.peak_rss_bytes,
                    memory_finished.peak_rss_bytes,
                )
                if value is not None
            ]
            peak_rss_bytes = max(peak_candidates) if peak_candidates else None
            log_event(
                "tablet.render.full.finished",
                rendered_tracks=len(self._rendered),
                duration_ms=round(
                    max(0.0, perf_counter() - render_started_at) * 1_000.0,
                    3,
                ),
                rss_start_bytes=memory_started.rss_bytes,
                rss_end_bytes=memory_finished.rss_bytes,
                peak_rss_bytes=peak_rss_bytes,
            )
        finally:
            self._layout_rebuild_active = False

    def _refresh_view_impl(self) -> None:
        self.clear()
        self._dirty_registry.record_full_update()
        self._refresh_axis_selector()
        if self._dataset is None:
            label = QLabel(self._localizer.text("tablet.empty"))
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._tracks_layout.addWidget(label)
            self._refresh_curve_pencil_targets()
            return

        visible = self._layout_model.visible_tracks()
        if not visible:
            label = QLabel(self._localizer.text("tablet.empty_add_track"))
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._tracks_layout.addWidget(label)
            self._refresh_curve_pencil_targets()
            return

        depth = self._axis_values()
        finite_depth = depth[np.isfinite(depth)]
        visible_top = self._layout_model.visible_depth_top
        visible_bottom = self._layout_model.visible_depth_bottom
        if finite_depth.size and (visible_top is None or visible_bottom is None):
            data_top = float(np.min(finite_depth))
            data_bottom = float(np.max(finite_depth))
            descriptor = self._axis_descriptor()
            visible_top, visible_bottom = recommended_initial_range(
                data_top,
                data_bottom,
                is_time=descriptor.is_time if descriptor is not None else False,
                is_datetime=descriptor.is_datetime if descriptor is not None else False,
                unit=descriptor.unit if descriptor is not None else "",
            )
            self._layout_mutations.set_visible_depth(visible_top, visible_bottom)
        elif visible_top is not None and visible_bottom is not None:
            visible_top, visible_bottom = self._normalize_depth_window(visible_top, visible_bottom)
            self._layout_mutations.set_visible_depth(visible_top, visible_bottom)

        if visible_top is not None and visible_bottom is not None:
            self._geology_window = self._prefetched_geology_window(visible_top, visible_bottom)

        axis_descriptor = self._axis_descriptor()
        self._rendered = self._track_lifecycle.create_entries(
            visible,
            identify=lambda definition: definition.track_id,
            create=lambda definition: self._create_rendered_track(
                definition,
                visible_top,
                visible_bottom,
                axis_descriptor,
            ),
            rollback=self._dispose_rendered_track,
            on_rollback_error=lambda track_id, exc: log_exception(
                "tablet.track.rollback.failed", exc, track_id=track_id
            ),
        )
        for rendered in self._rendered.values():
            self._tracks_layout.addWidget(rendered.widget)
        master_plot = next(
            (
                rendered.plot
                for rendered in self._rendered.values()
                if rendered.plot is not None
            ),
            None,
        )

        self._update_track_canvas_width()
        self._rebuild_group_headers()
        self._synchronize_track_header_bands()
        self._apply_geological_mode_cursors()
        self._synchronize_track_heights()
        if master_plot is not None and visible_top is not None and visible_bottom is not None:
            self._synchronize_depth_ranges(visible_top, visible_bottom)
            self._synchronize_vertical_rulers(visible_top, visible_bottom)
            self._update_lithology_text_visibility(visible_top, visible_bottom)
            self._update_stratigraphy_text_visibility(visible_top, visible_bottom)
            self._apply_interpretation_selection_style()
        self._apply_track_selection_style()
        self._apply_curve_selection_style()
        if self._cursor_depth is not None:
            self._update_cursor_labels(self._cursor_depth)
        self._update_navigation_controls()
        self._refresh_curve_pencil_targets()
        self._refresh_annotation_overlay()
        # refresh_view is commonly executed before the widget receives its final
        # on-screen geometry. Reuse the instance timer after Qt has laid out the
        # horizontal scrollbar and the final chart viewport.
        self._resize_restore_timer.start(0)

    @property
    def interval_analysis_range(self) -> tuple[float, float] | None:
        return self._analysis_interval

    def visible_curve_mnemonics(self) -> tuple[str, ...]:
        if self._dataset is None:
            return ()
        result: list[str] = []
        seen: set[str] = set()
        for definition in self._layout_model.visible_tracks():
            for mnemonic in definition.curve_mnemonics:
                curve = self._dataset.curve_by_mnemonic(mnemonic)
                if curve is None:
                    continue
                original = curve.metadata.original_mnemonic
                key = original.casefold()
                if key in seen:
                    continue
                seen.add(key)
                result.append(original)
        return tuple(result)

    def begin_interval_analysis(self, track_id: str, axis_value: float) -> bool:
        rendered = self._rendered.get(track_id)
        if (
            self._dataset is None
            or rendered is None
            or rendered.plot is None
            or rendered.definition.kind
            not in {TrackKind.DEPTH, TrackKind.CURVE, TrackKind.GAS, TrackKind.DEXP}
            or self.form_edit_mode
            or self._curve_pencil_enabled
            or self.annotation_tool is not None
        ):
            return False
        snapped = self._snap_analysis_axis_value(axis_value)
        if snapped is None:
            return False
        self._analysis_interval_gesture = _AnalysisIntervalGesture(track_id, snapped, snapped)
        self._analysis_interval = (snapped, snapped)
        self._update_analysis_regions()
        rendered.plot.viewport().setCursor(Qt.CursorShape.CrossCursor)
        return True

    def update_interval_analysis(self, axis_value: float) -> bool:
        gesture = self._analysis_interval_gesture
        if gesture is None:
            return False
        snapped = self._snap_analysis_axis_value(axis_value)
        if snapped is None:
            return False
        gesture.current_value = snapped
        ordered = sorted((gesture.start_value, snapped))
        self._analysis_interval = (ordered[0], ordered[1])
        self._update_analysis_regions()
        return True

    def finish_interval_analysis(self, axis_value: float) -> bool:
        gesture = self._analysis_interval_gesture
        if gesture is None:
            return False
        self.update_interval_analysis(axis_value)
        interval = self._analysis_interval
        self._analysis_interval_gesture = None
        rendered = self._rendered.get(gesture.track_id)
        if rendered is not None and rendered.plot is not None:
            rendered.plot.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        if interval is None or interval[0] >= interval[1]:
            self.clear_interval_analysis(emit_signal=False)
            return True
        descriptor = self._axis_descriptor()
        self.interval_analysis_requested.emit(
            {
                "top": interval[0],
                "bottom": interval[1],
                "axis_id": descriptor.index_id if descriptor is not None else "",
                "axis_label": descriptor.label if descriptor is not None else "",
                "axis_unit": descriptor.unit if descriptor is not None else "",
                "axis_is_datetime": descriptor.is_datetime if descriptor is not None else False,
                "mnemonics": self.visible_curve_mnemonics(),
            }
        )
        return True

    def cancel_interval_analysis(self, *, clear_interval: bool = False) -> bool:
        gesture = self._analysis_interval_gesture
        changed = gesture is not None
        self._analysis_interval_gesture = None
        if gesture is not None:
            rendered = self._rendered.get(gesture.track_id)
            if rendered is not None and rendered.plot is not None:
                rendered.plot.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        if clear_interval:
            changed = self.clear_interval_analysis(emit_signal=False) or changed
        return changed

    def clear_interval_analysis(self, *, emit_signal: bool = True) -> bool:
        if self._analysis_interval is None and self._analysis_interval_gesture is None:
            return False
        self._analysis_interval = None
        self._analysis_interval_gesture = None
        self._update_analysis_regions()
        if emit_signal:
            self.interval_analysis_cleared.emit()
        return True

    def _snap_analysis_axis_value(self, value: float) -> float | None:
        axis = self._axis_values()
        nearest = self._nearest_axis_index(float(value))
        return None if nearest is None else float(axis[nearest])

    def _install_analysis_region(self, rendered: RenderedTrack) -> None:
        if rendered.plot is None:
            return
        region = pg.LinearRegionItem(
            values=self._analysis_interval or (0.0, 0.0),
            orientation=pg.LinearRegionItem.Horizontal,
            movable=False,
            brush=pg.mkBrush(37, 99, 235, 42),
            pen=pg.mkPen("#2563eb", width=1.3, style=Qt.PenStyle.DashLine),
        )
        region.setZValue(72)
        rendered.plot.addItem(region, ignoreBounds=True)
        rendered.analysis_region = region
        region.setVisible(self._analysis_interval is not None)

    def _update_analysis_regions(self) -> None:
        for rendered in self._rendered.values():
            region = rendered.analysis_region
            if region is None:
                continue
            if self._analysis_interval is None:
                region.hide()
            else:
                region.setRegion(self._analysis_interval)
                region.show()

    def _rebuild_group_headers(self) -> None:
        """Build merged section captions aligned with contiguous form columns."""

        _clear_passive_tablet_layout(self._group_header_layout)

        visible = self._layout_model.visible_tracks()
        if not visible or not any(track.group_title.strip() for track in visible):
            self._group_header_container.hide()
            self._group_header_container.setFixedHeight(0)
            return

        groups: list[tuple[str, int]] = []
        for track in visible:
            title = track.group_title.strip()
            width = self._track_display_width(track) + self._group_header_layout.spacing()
            if groups and groups[-1][0] == title:
                previous_title, previous_width = groups[-1]
                groups[-1] = (previous_title, previous_width + width)
            else:
                groups.append((title, width))

        for title, width in groups:
            localized_title = title
            if self._layout_model.localize_factory_labels:
                localized_title = localized_factory_label(title, self._localizer.language)
            label = QLabel(localized_title or " ")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setFixedWidth(max(1, width - 2))
            label.setFixedHeight(30)
            label.setStyleSheet(
                "font-weight: 700; padding: 4px; "
                "background: #eef2f7; color: #0f172a; "
                "border: 1px solid #94a3b8;"
            )
            self._group_header_layout.addWidget(label)
        self._group_header_container.setFixedHeight(30)
        self._group_header_container.show()

    def _synchronize_track_header_bands(self) -> None:
        """Align plot origins while pinning every parameter stack to the top.

        The form reserves the maximum natural header height so all depth plots
        begin on the same pixel row.  Each track's internal header layout is
        top-aligned and has a trailing stretch, so sparse columns show any
        unavoidable remainder below their last parameter instead of producing
        gaps between rows.
        """

        title_height = max(
            (entry.widget.natural_title_header_height for entry in self._rendered.values()),
            default=36,
        )
        curve_height = max(
            (entry.widget.natural_curve_header_height for entry in self._rendered.values()),
            default=0,
        )
        compact = self._compact_screen() and not any(
            entry.widget._print_mode for entry in self._rendered.values()
        )
        rows = CURVE_HEADER_MAX_VISIBLE_ROWS
        if compact:
            group_height = self._group_header_container.height() if self._group_header_container.isVisible() else 0
            rows = compact_curve_header_rows(
                self._scroll.viewport().height() - group_height, title_height,
                minimum_plot_height=SCREEN_PLOT_MINIMUM_HEIGHT,
            )
            curve_height = min(curve_height, curve_header_viewport_height(rows))
        for rendered in self._rendered.values():
            track = rendered.widget
            track.set_synchronized_title_header_height(title_height)
            track.set_synchronized_header_height(curve_height)
            if not track._print_mode:
                count = len(track._curve_header_labels)
                visible_rows = min(rows, count)
                track.curve_header_scroll.verticalScrollBar().setPageStep(
                    max(1, visible_rows) * CURVE_HEADER_EDITOR_HEIGHT
                )
                track.curve_header_scroll.setToolTip(
                    self._localizer.text("tablet.curve_header_scroll_hint", hidden=count - visible_rows)
                    if count > visible_rows else ""
                )

    def set_print_track_height_override(self, height: int | None) -> int | None:
        """Scope a direct track raster capture independently of the outer viewport."""
        if height is not None and height <= 0:
            raise ValueError("Print track height must be positive")
        previous = self._print_track_height_override
        self._print_track_height_override = height
        self._synchronize_track_heights()
        self._sync_annotation_overlay_geometry()
        return previous

    def _synchronize_track_heights(self) -> None:
        """Give every track one identical chart-body height.

        The horizontal scrollbar belongs to the common scroll area. Using merely
        a minimum height allowed some tracks to expand into the
        scrollbar's row, so the same 50 m range occupied a different number of
        pixels.  Fixing every track to the scroll viewport height keeps the top
        and bottom depth coordinates pixel-aligned.
        """

        group_height = 30 if self._group_header_container.isVisible() else 0
        screen = not self.property("geoworkbench-print-clone")
        available = self._scroll.viewport().height() - group_height
        height = (
            self._print_track_height_override
            if self._print_track_height_override is not None
            else max(available, 1 if screen else 240)
        )
        self._tracks_container.setFixedHeight(height)
        self._container.setFixedHeight(height + group_height)
        for rendered in self._rendered.values():
            track = rendered.widget
            if not track._print_mode:
                # At very small heights a fixed 240 px plot would overflow
                # its parent. Keep the body inside the actual scroll viewport.
                header = sum(track.synchronized_header_heights)
                track.plot.setMinimumHeight(
                    max(1, min(SCREEN_PLOT_MINIMUM_HEIGHT, height - header - 2))
                    if screen else SCREEN_PLOT_MINIMUM_HEIGHT
                )
            track.setFixedHeight(height)

    def _register_wheel_targets(self, root: QWidget, plot: pg.PlotWidget) -> None:
        """Route wheel navigation from every visible part of a tablet column.

        Qt sends wheel events to the deepest child under the cursor. Registering
        only the plot viewport leaves curve-header labels and nested widgets
        outside the depth navigation path, which feels like intermittent broken
        scrolling.
        """

        targets: list[QWidget] = [root, *root.findChildren(QWidget)]
        for target in targets:
            target.installEventFilter(self)
            self._wheel_targets[target] = plot

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._sync_screen_controls()
        self._synchronize_track_heights()
        self._sync_annotation_overlay_geometry()
        # pyqtgraph may briefly recalculate a ViewBox while the form/tablet is
        # being resized. Re-assert the camera range after Qt finishes geometry
        # processing so the selected metres-on-screen value cannot be lost.
        self._resize_restore_timer.start(0)

    def _restore_visible_depth_after_resize(self) -> None:
        self._sync_screen_controls()
        if not self._rendered:
            return
        previous_widths = tuple(item.widget.display_width for item in self._rendered.values())
        self._update_track_canvas_width()
        if previous_widths != tuple(item.widget.display_width for item in self._rendered.values()):
            self._rebuild_group_headers()
        self._synchronize_track_header_bands()
        self._synchronize_track_heights()
        current = self.visible_depth_range
        if current is None:
            return
        self._synchronize_depth_ranges(*current)
        # Scatter LOD depends on the final viewport height. A resize can keep
        # the same depth range while changing the correct marker budget.
        self._update_visible_curve_data(*current)
        self._synchronize_vertical_rulers(*current)
        self._update_lithology_text_visibility(*current)
        self._update_stratigraphy_text_visibility(*current)
        self._update_navigation_controls()
        self._refresh_annotation_overlay()

    def _register_track_overlays(self, rendered: RenderedTrack) -> None:
        track_id = rendered.definition.track_id
        for annotation_item in (rendered.annotation_items or {}).values():
            self._overlay_layers.register(
                OverlayLayerKind.MARKER, track_id, annotation_item
            )
        for label_item in (rendered.lithology_label_items or {}).values():
            self._overlay_layers.register(
                OverlayLayerKind.ANNOTATION, track_id, label_item
            )
        for description_item in (rendered.lithology_description_items or {}).values():
            self._overlay_layers.register(
                OverlayLayerKind.ANNOTATION, track_id, description_item
            )
        for items in (rendered.stratigraphy_items or {}).values():
            for graphics_item in items:
                if hasattr(graphics_item, "setZValue") and hasattr(
                    graphics_item, "setVisible"
                ):
                    kind = (
                        OverlayLayerKind.ANNOTATION
                        if isinstance(graphics_item, pg.TextItem)
                        else OverlayLayerKind.MARKER
                    )
                    self._overlay_layers.register(kind, track_id, graphics_item)
        self._register_interpretation_overlays(rendered)

    def _install_cursor(self, rendered: RenderedTrack) -> None:
        if rendered.plot is None:
            return
        line = pg.InfiniteLine(
            pos=self._cursor_depth or 0.0,
            angle=0,
            movable=True,
            pen=pg.mkPen(self._cursor_color, width=self._cursor_width),
            hoverPen=pg.mkPen("#ef4444", width=3),
        )
        line.setVisible(self._cursor_enabled and self._cursor_depth is not None)
        line.sigPositionChanged.connect(lambda source: self._cursor_line_moved(source))
        rendered.plot.addItem(line)
        rendered.cursor_line = line
        label = pg.TextItem(
            "",
            color="#0f172a",
            fill=pg.mkBrush(255, 255, 255, 225),
            border=pg.mkPen("#dc2626", width=1),
            anchor=(0.0, 1.0),
        )
        label.setZValue(10_001)
        label.setVisible(self._cursor_enabled and self._cursor_depth is not None)
        rendered.plot.addItem(label)
        rendered.cursor_label = label
        self._overlay_layers.register(OverlayLayerKind.CURSOR, rendered.definition.track_id, line)
        self._overlay_layers.register(OverlayLayerKind.CURSOR, rendered.definition.track_id, label)
        rendered.plot.scene().sigMouseClicked.connect(
            lambda event, entry=rendered: self._cursor_plot_clicked(entry, event)
        )

    def _cursor_sample_index(self, axis_value: float) -> int | None:
        if self._dataset is None:
            return None
        axis_values = self._axis_values()
        valid = np.flatnonzero(np.isfinite(axis_values))
        if not valid.size:
            return None
        return int(valid[np.argmin(np.abs(axis_values[valid] - float(axis_value)))])

    def _cursor_track_text(self, rendered: RenderedTrack, sample_index: int) -> str:
        if self._dataset is None:
            return ""
        definition = rendered.definition
        if definition.kind is TrackKind.DEPTH:
            axis_values = self._axis_values()
            if sample_index >= axis_values.size:
                return ""
            descriptor = self._axis_descriptor()
            unit = descriptor.unit if descriptor is not None else ""
            axis_text = self._format_axis_value(float(axis_values[sample_index]))
            key = "cursor.time" if descriptor is not None and descriptor.is_time else "cursor.depth"
            return f"{self._localizer.text(key)}: {axis_text}{f' {unit}' if unit else ''}"

        lines: list[str] = []
        for mnemonic in definition.curve_mnemonics:
            curve = self._dataset.curve_by_mnemonic(mnemonic)
            if curve is None or sample_index >= curve.values.size:
                continue
            curve_value = float(curve.values[sample_index])
            if not np.isfinite(curve_value):
                continue
            name = self._curve_display_name(definition, mnemonic, curve)
            unit = (curve.metadata.unit or "").strip()
            time_text = format_time_curve_at_row(self._dataset, curve, sample_index)
            if time_text is not None:
                lines.append(f"{name}: {time_text}")
            else:
                lines.append(f"{name}: {curve_value:g}{f' {unit}' if unit else ''}")
        return "\n".join(lines)

    def _update_cursor_labels(self, axis_value: float) -> None:
        sample_index = self._cursor_sample_index(axis_value)
        if sample_index is None:
            return
        for rendered in self._rendered.values():
            label = rendered.cursor_label
            if label is None:
                continue
            text = self._cursor_track_text(rendered, sample_index)
            label.setText(text)
            label.setPos(0.015, float(axis_value))
            label.setVisible(self._cursor_enabled and bool(text))

    def _cursor_plot_clicked(self, rendered: RenderedTrack, event: object) -> None:
        if not self._cursor_enabled or rendered.plot is None:
            return
        scene_position = event.scenePos()  # type: ignore[attr-defined]
        if not rendered.plot.sceneBoundingRect().contains(scene_position):
            return
        point = rendered.plot.getViewBox().mapSceneToView(scene_position)
        self.set_cursor_depth(float(point.y()))

    def _cursor_line_moved(self, line: pg.InfiniteLine) -> None:
        if not self._cursor_enabled or self._cursor_guard:
            return
        self.set_cursor_depth(float(line.value()))

    def _refresh_axis_selector(self) -> None:
        self._axis_combo_guard = True
        try:
            self._axis_combo.clear()
            if self._dataset is None:
                self._axis_combo.setEnabled(False)
                return
            selected = self.vertical_index_id
            selected_row = -1
            for index in self._dataset.indexes.values():
                values = self._index_numeric_values(index)
                if (
                    index.role not in {IndexRole.DEPTH, IndexRole.TIME}
                    or np.count_nonzero(np.isfinite(values)) < 2
                ):
                    continue
                if index.role is IndexRole.DEPTH:
                    prefix = self._localizer.text("tablet.depth_axis")
                elif index.index_type is IndexType.DATETIME:
                    prefix = self._localizer.text("tablet.datetime_axis")
                else:
                    prefix = self._localizer.text("tablet.time_axis")
                unit = f" [{index.unit}]" if index.unit else ""
                self._axis_combo.addItem(f"{prefix}: {index.mnemonic}{unit}", index.index_id)
                if index.index_id == selected:
                    selected_row = self._axis_combo.count() - 1
            if selected_row < 0 and self._axis_combo.count():
                selected_row = 0
                first = self._axis_combo.itemData(0)
                if isinstance(first, str):
                    self._layout_mutations.set_vertical_index(first)
            self._axis_combo.setCurrentIndex(selected_row)
            self._axis_combo.setEnabled(self._axis_combo.count() > 1)
            self._rebuild_vertical_span_presets()
        finally:
            self._axis_combo_guard = False

    def _axis_combo_changed(self, row: int) -> None:
        if self._axis_combo_guard or row < 0:
            return
        index_id = self._axis_combo.itemData(row)
        if isinstance(index_id, str):
            self.vertical_index_changed.emit(index_id)
            # Signals are synchronous in the main application. If the view is
            # used standalone and nobody handled the request, still switch the
            # local layout so the control remains functional.
            if self._layout_model.vertical_index_id != index_id:
                self.set_vertical_index(index_id)

    def horizontal_scroll_range(self) -> tuple[int, int]:
        bar = self._scroll.horizontalScrollBar()
        return bar.minimum(), bar.maximum()

    @property
    def pinned_track_ids(self) -> tuple[str, ...]:
        """Depth columns now follow the form order instead of being detached."""

        return ()

    def _update_navigation_controls(self) -> None:
        current = self.visible_depth_range
        bounds = self._axis_bounds()
        control_state = self._navigation.control_state(bounds, current)
        for widget in (
            self._goto_value,
            self._goto_button,
            self._zoom_in_button,
            self._zoom_out_button,
            self._page_up_button,
            self._page_down_button,
            self._fit_width_button,
            self._full_range_button,
            self._span_combo,
            self._vertical_scrollbar,
        ):
            widget.setEnabled(control_state.enabled)
        if not control_state.enabled or current is None or bounds is None:
            self._range_label.setText("—")
            self._range_label.setToolTip("")
            self._vertical_scrollbar.setRange(0, 0)
            return
        top, bottom = current
        self._range_label.setText(
            self._localizer.text(
                "tablet.visible_range",
                top=self._format_axis_value(top),
                bottom=self._format_axis_value(bottom),
                span=self._format_vertical_span(control_state.visible_span),
            )
        )
        self._range_label.setToolTip(self._range_label.text())
        descriptor = self._axis_descriptor()
        self._goto_value.setPlaceholderText(
            self._localizer.text(
                "tablet.goto_time_placeholder"
                if descriptor is not None and descriptor.is_datetime
                else "tablet.goto_value_placeholder"
            )
        )
        self._sync_depth_span_control(control_state.visible_span)
        self._scrollbar_guard = True
        try:
            self._vertical_scrollbar.setRange(0, control_state.scrollbar_maximum)
            self._vertical_scrollbar.setPageStep(control_state.scrollbar_page_step)
            self._vertical_scrollbar.setSingleStep(control_state.scrollbar_single_step)
            self._vertical_scrollbar.setValue(control_state.scrollbar_value)
        finally:
            self._scrollbar_guard = False

    def _vertical_scrollbar_changed(self, value: int) -> None:
        if self._scrollbar_guard:
            return
        current = self.visible_depth_range
        bounds = self._axis_bounds()
        maximum = self._vertical_scrollbar.maximum()
        if current is None or bounds is None or maximum <= 0:
            return
        top, bottom = self._navigation.range_from_scrollbar(
            bounds, current, value, maximum
        )
        self._apply_visible_depth(top, bottom, emit_change=True)

    def _go_to_axis_value(self) -> None:
        text = self._goto_value.text().strip()
        if not text:
            return
        value = self._parse_axis_value(text)
        if value is None:
            self._goto_value.setStyleSheet("border: 1px solid #dc2626;")
            return
        self._goto_value.setStyleSheet("")
        self.go_to_vertical_value(value)

    def _parse_axis_value(self, text: str) -> float | None:
        descriptor = self._axis_descriptor()
        if descriptor is not None and descriptor.is_datetime:
            localized = " ".join(text.replace("\n", " ").split())
            for pattern in (
                "%d.%m.%Y %H:%M:%S",
                "%d.%m.%Y %H:%M",
                "%d.%m.%Y",
            ):
                try:
                    moment = datetime.strptime(localized, pattern).replace(
                        tzinfo=timezone.utc
                    )
                    return float(moment.timestamp())
                except ValueError:
                    continue
            try:
                normalized = localized.replace("Z", "+00:00")
                moment = datetime.fromisoformat(normalized)
                if moment.tzinfo is None:
                    moment = moment.replace(tzinfo=timezone.utc)
                return float(moment.timestamp())
            except ValueError:
                try:
                    parsed = np.datetime64(text, "ns")
                    if np.isnat(parsed):
                        return None
                    return float(parsed.astype(np.int64)) / 1_000_000_000.0
                except (TypeError, ValueError):
                    return None
        try:
            return float(text.replace(",", "."))
        except ValueError:
            return None

    def _depth_span_selected(self, row: int) -> None:
        if self._span_combo_guard or row < 0:
            return
        raw = self._span_combo.itemData(row)
        if raw is None:
            current = self.visible_depth_range
            initial = (current[1] - current[0]) if current is not None else 50.0
            span, accepted = QInputDialog.getDouble(
                self,
                self._localizer.text("tablet.depth_span"),
                self._localizer.text("tablet.depth_span_prompt"),
                float(initial),
                0.001,
                1_000_000.0,
                3,
            )
            if not accepted:
                self._sync_depth_span_control(initial)
                return
        else:
            span = float(raw)
        current = self.visible_depth_range
        top = current[0] if current is not None else None
        self.set_vertical_span(span, top=top)

    def _depth_span_typed(self) -> None:
        self._span_edit_timer.stop()
        if self._span_combo_guard:
            return
        line_edit = self._span_combo.lineEdit()
        if line_edit is None:
            return
        if not self._apply_depth_span_text(line_edit.text()):
            current = self.visible_depth_range
            if current is not None:
                self._sync_depth_span_control(current[1] - current[0])

    def _depth_span_text_edited(self, text: str) -> None:
        if self._span_combo_guard:
            return
        # Do not mutate the combo contents while the user is still typing a
        # multi-digit value. The timer commits the complete number automatically.
        span = self._parse_vertical_span_text(text)
        if span is None:
            self._span_edit_timer.stop()
            return
        if np.isfinite(span) and span > 0:
            self._span_edit_timer.start()
        else:
            self._span_edit_timer.stop()

    def _apply_depth_span_text(self, text: str) -> bool:
        span = self._parse_vertical_span_text(text)
        if span is None:
            return False
        current = self.visible_depth_range
        top = current[0] if current is not None else None
        return self.set_vertical_span(span, top=top)

    def _parse_vertical_span_text(self, text: str) -> float | None:
        normalized = text.strip().casefold().replace(",", ".")
        if not normalized:
            return None
        descriptor = self._axis_descriptor()
        if descriptor is not None and descriptor.is_time:
            match = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)\s*([a-zа-яёқүұөәіµ]*)", normalized)
            if match is None:
                return None
            numeric = float(match.group(1))
            suffix = match.group(2)
            factors = {
                "": 1.0,
                "s": 1.0,
                "sec": 1.0,
                "с": 1.0,
                "сек": 1.0,
                "min": 60.0,
                "m": 60.0,
                "мин": 60.0,
                "h": 3_600.0,
                "hr": 3_600.0,
                "ч": 3_600.0,
                "сағ": 3_600.0,
                "d": 86_400.0,
                "day": 86_400.0,
                "сут": 86_400.0,
                "тәул": 86_400.0,
            }
            if suffix not in factors or not np.isfinite(numeric) or numeric <= 0:
                return None
            seconds = numeric * factors[suffix]
            seconds_per_axis_unit = 1.0
            if not descriptor.is_datetime:
                converted = elapsed_to_seconds(1.0, descriptor.unit)
                if converted is not None and converted > 0:
                    seconds_per_axis_unit = converted
            return seconds / seconds_per_axis_unit

        unit = self._vertical_span_unit().casefold()
        if unit and normalized.endswith(unit):
            normalized = normalized[: -len(unit)].strip()
        try:
            span = float(normalized)
        except ValueError:
            return None
        return span if np.isfinite(span) and span > 0 else None

    def _vertical_span_presets(self) -> tuple[float, ...]:
        descriptor = self._axis_descriptor()
        if descriptor is None or not descriptor.is_time:
            return DEPTH_VIEW_SPAN_PRESETS
        seconds_per_axis_unit = 1.0
        if not descriptor.is_datetime:
            converted = elapsed_to_seconds(1.0, descriptor.unit)
            if converted is not None and converted > 0:
                seconds_per_axis_unit = converted
        return tuple(seconds / seconds_per_axis_unit for seconds in TIME_VIEW_SPAN_PRESETS_SECONDS)

    def _rebuild_vertical_span_presets(self) -> None:
        current = self.visible_depth_range
        visible_span = current[1] - current[0] if current is not None else None
        self._span_combo_guard = True
        self._span_combo.blockSignals(True)
        try:
            self._span_combo.clear()
            for span in self._vertical_span_presets():
                self._span_combo.addItem(self._format_vertical_span(span), span)
            self._span_combo.addItem(
                self._localizer.text("tablet.depth_span_custom"), None
            )
            if visible_span is not None:
                self._span_combo.setEditText(self._format_vertical_span(visible_span))
        finally:
            self._span_combo.blockSignals(False)
            self._span_combo_guard = False

    def _vertical_span_unit(self) -> str:
        descriptor = self._axis_descriptor()
        # Depth windows are presented in the localized metre label even when the
        # LAS header stores the ASCII unit ``m``.  Mixing ``м`` in the editor with
        # ``m`` in the parser made a valid value such as ``30 м`` fail silently.
        if descriptor is None or descriptor.role is IndexRole.DEPTH:
            return self._localizer.text("tablet.depth_span_unit")
        if descriptor.is_datetime:
            return "s"
        if descriptor.unit:
            return descriptor.unit
        return "s"

    def _format_vertical_span(self, span: float) -> str:
        descriptor = self._axis_descriptor()
        if descriptor is not None and descriptor.is_time:
            seconds = float(span)
            if not descriptor.is_datetime:
                converted = elapsed_to_seconds(float(span), descriptor.unit)
                if converted is not None:
                    seconds = converted
            return format_duration_compact(
                seconds, language=self._localizer.language.value
            )
        return f"{float(span):g} {self._vertical_span_unit()}".strip()

    def _sync_depth_span_control(self, visible_span: float) -> None:
        if not np.isfinite(visible_span) or visible_span <= 0:
            return
        matching_row = -1
        self._span_combo_guard = True
        self._span_combo.blockSignals(True)
        try:
            for row in range(self._span_combo.count()):
                raw = self._span_combo.itemData(row)
                if raw is None:
                    self._span_combo.setItemText(
                        row, self._localizer.text("tablet.depth_span_custom")
                    )
                    continue
                self._span_combo.setItemText(row, self._format_vertical_span(float(raw)))
                if np.isclose(float(raw), visible_span, rtol=0.0, atol=1e-6):
                    matching_row = row
            if matching_row >= 0:
                self._span_combo.setCurrentIndex(matching_row)
            else:
                self._span_combo.setEditText(self._format_vertical_span(visible_span))
        finally:
            self._span_combo.blockSignals(False)
            self._span_combo_guard = False

    def set_vertical_span(
        self,
        span: float,
        *,
        center: float | None = None,
        top: float | None = None,
    ) -> bool:
        current = self.visible_depth_range
        bounds = self._axis_bounds()
        if current is None or bounds is None or not np.isfinite(span) or span <= 0:
            return False
        data_span = bounds[1] - bounds[0]
        requested = min(float(span), data_span)
        if top is not None and np.isfinite(top):
            window_top = float(top)
            window_bottom = window_top + requested
        else:
            anchor = float(center) if center is not None else sum(current) / 2.0
            window_top = anchor - requested / 2.0
            window_bottom = anchor + requested / 2.0
        return self._apply_visible_depth(window_top, window_bottom, emit_change=True)

    def set_visible_depth(self, top: float, bottom: float) -> None:
        self._apply_visible_depth(top, bottom, emit_change=False)

    def scroll_depth(self, steps: float) -> bool:
        current = self.visible_depth_range
        bounds = self._axis_bounds()
        if current is None or bounds is None or not np.isfinite(steps) or steps == 0:
            return False
        descriptor = self._axis_descriptor()
        top, bottom = self._navigation.scroll(
            bounds,
            current,
            float(steps),
            is_time=descriptor.is_time if descriptor is not None else False,
            is_datetime=descriptor.is_datetime if descriptor is not None else False,
            unit=descriptor.unit if descriptor is not None else "",
        )
        return self._apply_visible_depth(top, bottom, emit_change=True)

    def _page_depth(self, direction: int) -> bool:
        visible = self.visible_depth_range
        if visible is None:
            return False
        offset = (visible[1] - visible[0]) * 0.8 * direction
        return self._apply_visible_depth(visible[0] + offset, visible[1] + offset, emit_change=True)

    def zoom_depth(self, factor: float, anchor: float | None = None) -> bool:
        current = self.visible_depth_range
        bounds = self._axis_bounds()
        if current is None or bounds is None or not np.isfinite(factor) or factor <= 0:
            return False
        top, bottom = self._navigation.zoom(
            bounds, current, float(factor), anchor=anchor
        )
        return self._apply_visible_depth(top, bottom, emit_change=True)

    def _axis_value_at_event(
        self,
        plot: pg.PlotWidget,
        watched: QObject,
        event: QMouseEvent | QWheelEvent,
    ) -> float | None:
        try:
            local_position = event.position().toPoint()
            if isinstance(watched, QWidget):
                global_position = watched.mapToGlobal(local_position)
                viewport_position = plot.viewport().mapFromGlobal(global_position)
            else:
                viewport_position = local_position
            scene_position = plot.mapToScene(viewport_position)
            value = float(plot.getViewBox().mapSceneToView(scene_position).y())
        except (AttributeError, TypeError, ValueError):
            return None
        return value if np.isfinite(value) else None

    def _keyboard_navigation(self, event: QKeyEvent) -> bool:
        current = self.visible_depth_range
        bounds = self._axis_bounds()
        if current is None or bounds is None:
            return False
        commands: dict[int, NavigationCommand] = {
            int(Qt.Key.Key_Home): NavigationCommand.HOME,
            int(Qt.Key.Key_End): NavigationCommand.END,
            int(Qt.Key.Key_PageUp): NavigationCommand.PAGE_UP,
            int(Qt.Key.Key_PageDown): NavigationCommand.PAGE_DOWN,
            int(Qt.Key.Key_Up): NavigationCommand.LINE_UP,
            int(Qt.Key.Key_Down): NavigationCommand.LINE_DOWN,
        }
        command = commands.get(event.key())
        if command is None:
            return False
        target = self._navigation.navigate(bounds, current, command)
        self._apply_visible_depth(*target, emit_change=True)
        return True

    @staticmethod
    def _annotation_ancestor(item: object | None) -> TabletAnnotationItem | None:
        """Resolve a graphics-scene hit or child to its annotation item."""

        current = item
        visited: set[int] = set()
        while current is not None and id(current) not in visited:
            visited.add(id(current))
            if isinstance(current, TabletAnnotationItem):
                return current
            parent_item = getattr(current, "parentItem", None)
            current = parent_item() if callable(parent_item) else None
        return None

    @staticmethod
    def _pointer_button(button: Qt.MouseButton) -> PointerButton:
        if button == Qt.MouseButton.LeftButton:
            return PointerButton.LEFT
        if button == Qt.MouseButton.RightButton:
            return PointerButton.RIGHT
        if button == Qt.MouseButton.MiddleButton:
            return PointerButton.MIDDLE
        return PointerButton.NONE

    @classmethod
    def _pressed_pointer_buttons(cls, buttons: Qt.MouseButton) -> frozenset[PointerButton]:
        pressed: set[PointerButton] = set()
        for qt_button in (
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.RightButton,
            Qt.MouseButton.MiddleButton,
        ):
            if buttons & qt_button:
                pressed.add(cls._pointer_button(qt_button))
        return frozenset(pressed)

    @staticmethod
    def _keyboard_modifiers(modifiers: Qt.KeyboardModifier) -> frozenset[str]:
        names: set[str] = set()
        if modifiers & Qt.KeyboardModifier.ShiftModifier:
            names.add("shift")
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            names.add("control")
        if modifiers & Qt.KeyboardModifier.AltModifier:
            names.add("alt")
        if modifiers & Qt.KeyboardModifier.MetaModifier:
            names.add("meta")
        return frozenset(names)

    @staticmethod
    def _key_name(event: QKeyEvent) -> str | None:
        keys: dict[int, str] = {
            int(Qt.Key.Key_Escape): "escape",
            int(Qt.Key.Key_Return): "return",
            int(Qt.Key.Key_Enter): "enter",
            int(Qt.Key.Key_F2): "f2",
            int(Qt.Key.Key_Delete): "delete",
            int(Qt.Key.Key_Backspace): "backspace",
        }
        return keys.get(event.key())

    def _tablet_input_from_mouse(
        self,
        plot: pg.PlotWidget | None,
        event: QMouseEvent,
    ) -> TabletInputEvent:
        kind = {
            QEvent.Type.MouseButtonPress: InputEventKind.POINTER_PRESS,
            QEvent.Type.MouseMove: InputEventKind.POINTER_MOVE,
            QEvent.Type.MouseButtonRelease: InputEventKind.POINTER_RELEASE,
            QEvent.Type.MouseButtonDblClick: InputEventKind.POINTER_DOUBLE_CLICK,
        }.get(event.type(), InputEventKind.POINTER_MOVE)
        global_point = event.globalPosition().toPoint()
        canvas_point = self._tracks_container.mapFromGlobal(global_point)
        return TabletInputEvent(
            kind=kind,
            x=float(canvas_point.x()),
            y=float(canvas_point.y()),
            track_id=self._track_id_for_plot(plot) if plot is not None else None,
            button=self._pointer_button(event.button()),
            pressed_buttons=self._pressed_pointer_buttons(event.buttons()),
            modifiers=self._keyboard_modifiers(event.modifiers()),
            global_x=global_point.x(),
            global_y=global_point.y(),
            payload=_QtPointerPayload(plot, event),
        )

    def _tablet_input_from_key(
        self,
        plot: pg.PlotWidget | None,
        event: QKeyEvent,
    ) -> TabletInputEvent:
        return TabletInputEvent(
            kind=InputEventKind.KEY_PRESS,
            track_id=self._track_id_for_plot(plot) if plot is not None else None,
            key=self._key_name(event),
            modifiers=self._keyboard_modifiers(event.modifiers()),
            payload=_QtPointerPayload(plot, event),
        )

    @staticmethod
    def _cursor_shape(name: str | None) -> Qt.CursorShape | None:
        if name is None:
            return None
        return {
            "arrow": Qt.CursorShape.ArrowCursor,
            "cross": Qt.CursorShape.CrossCursor,
            "size_all": Qt.CursorShape.SizeAllCursor,
            "size_fdiag": Qt.CursorShape.SizeFDiagCursor,
            "size_bdiag": Qt.CursorShape.SizeBDiagCursor,
            "size_ver": Qt.CursorShape.SizeVerCursor,
            "size_hor": Qt.CursorShape.SizeHorCursor,
        }.get(name)

    def _apply_interaction_cursor(
        self, watched: QObject, response: InteractionResponse
    ) -> None:
        setter = getattr(watched, "setCursor", None)
        if not callable(setter):
            return
        shape = self._cursor_shape(response.cursor)
        if shape is not None:
            setter(shape)
            return
        if self.annotation_tool is not None:
            setter(Qt.CursorShape.CrossCursor)
        elif not self._curve_pencil_enabled:
            setter(Qt.CursorShape.ArrowCursor)

    def _route_interaction_event(
        self, event: TabletInputEvent
    ) -> InteractionResponse:
        response = self._interaction_router.route(event)
        self._interaction_watchdog.sync()
        return response

    def _recover_lost_pointer_release(self) -> None:
        if not self._interaction_router.has_active_capture:
            return
        global_point = QCursor.pos()
        canvas_point = self._tracks_container.mapFromGlobal(global_point)
        self._route_interaction_event(
            TabletInputEvent(
                kind=InputEventKind.POINTER_RELEASE,
                x=float(canvas_point.x()),
                y=float(canvas_point.y()),
                button=PointerButton.LEFT,
                global_x=global_point.x(),
                global_y=global_point.y(),
            )
        )

    def _create_annotation_from_input(
        self, event: TabletInputEvent, tool: object
    ) -> bool:
        native = event.payload
        if not isinstance(native, _QtPointerPayload):
            return False
        if not isinstance(native.event, QMouseEvent) or native.plot is None:
            return False
        if event.track_id is None:
            return False
        try:
            kind = tool if isinstance(tool, AnnotationKind) else AnnotationKind(str(tool))
        except ValueError:
            return False
        try:
            definition = self._layout_model.track_by_id(event.track_id)
        except KeyError:
            definition = None
        payload = self._direct_annotation_payload(
            native.plot,
            native.event,
            event.track_id,
            definition,
            kind=kind,
        )
        if payload is None:
            return False
        self.select_track(event.track_id, emit_signal=True)
        self.annotation_add_requested.emit(payload)
        return True

    def _show_annotation_context_from_input(
        self, annotation_id: str, global_x: int, global_y: int
    ) -> None:
        self._show_annotation_context_menu(annotation_id, QPoint(global_x, global_y))

    def _commit_annotation_geometry(self, change: AnnotationGeometryChange) -> None:
        self.annotation_geometry_changed.emit(
            change.annotation_id,
            change.offset_x,
            change.offset_y,
            change.width,
            change.height,
        )

    def _track_is_directly_editable(self, track_id: str) -> bool:
        try:
            definition = self._layout_model.track_by_id(track_id)
        except KeyError:
            return False
        return definition.kind in {TrackKind.CURVE, TrackKind.GAS, TrackKind.DEXP}

    def _track_id_for_plot(self, plot: pg.PlotWidget) -> str | None:
        return next(
            (track_id for track_id, rendered in self._rendered.items() if rendered.plot is plot),
            None,
        )

    def _select_track_from_interaction(self, track_id: str) -> None:
        self.select_track(track_id, emit_signal=True)

    def _handle_depth_wheel(
        self,
        event: QWheelEvent,
        *,
        plot: pg.PlotWidget | None = None,
        watched: QObject | None = None,
    ) -> bool:
        angle_delta = event.angleDelta().y()
        pixel_delta = event.pixelDelta().y()
        delta = angle_delta if angle_delta else pixel_delta
        if not delta:
            return False
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            steps = float(delta) / (120.0 if angle_delta else 60.0)
            anchor = (
                self._axis_value_at_event(plot, watched, event)
                if plot is not None and watched is not None
                else None
            )
            changed = self.zoom_depth(0.8**steps, anchor=anchor)
        elif angle_delta:
            changed = self.scroll_depth(-float(angle_delta) / 120.0)
        else:
            current = self.visible_depth_range
            if current is None:
                return False
            viewport_height = max(
                1, plot.viewport().height() if plot is not None else self.height()
            )
            depth_per_pixel = (current[1] - current[0]) / viewport_height
            changed = self._apply_pan_delta(-float(pixel_delta) * depth_per_pixel)
        event.accept()
        return bool(changed)

    def event(self, event: QEvent) -> bool:  # noqa: A003
        if event.type() in {
            QEvent.Type.WindowDeactivate,
            QEvent.Type.Hide,
        }:
            self._interaction_router.cancel_active(event.type().name)
            self._interaction_watchdog.sync()
        return super().event(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if not _qt_object_is_alive(watched):
            return False
        wheel_plot = self._wheel_targets.get(watched)
        if wheel_plot is not None and not _qt_object_is_alive(wheel_plot):
            self._wheel_targets.pop(watched, None)
            wheel_plot = None
        depth_plot = self._depth_viewports.get(watched)
        if depth_plot is not None and not _qt_object_is_alive(depth_plot):
            self._depth_viewports.pop(watched, None)
            self._interpretation_viewports.pop(watched, None)
        if event.type() in {
            QEvent.Type.UngrabMouse,
            QEvent.Type.WindowDeactivate,
            QEvent.Type.Hide,
        }:
            self._interaction_router.cancel_active(event.type().name)
            self._interaction_watchdog.sync()

        if wheel_plot is not None and isinstance(event, QWheelEvent):
            self._handle_depth_wheel(event, plot=wheel_plot, watched=watched)
            return True
        if isinstance(event, QWheelEvent) and watched in {
            self._scroll.viewport(),
            self._tracks_container,
            self._group_header_container,
        }:
            self._handle_depth_wheel(event)
            return True
        plot = self._depth_viewports.get(watched)
        if plot is not None and not _qt_object_is_alive(plot):
            self._depth_viewports.pop(watched, None)
            self._interpretation_viewports.pop(watched, None)
            plot = None
        if plot is not None and isinstance(event, QKeyEvent):
            if event.type() == QEvent.Type.KeyPress:
                if event.key() == Qt.Key.Key_Escape and self._analysis_interval_gesture is not None:
                    self.cancel_interval_analysis(clear_interval=True)
                    event.accept()
                    return True
                response = self._route_interaction_event(
                    self._tablet_input_from_key(plot, event)
                )
                if response.consume:
                    event.accept()
                    return True
            if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Space:
                self._space_pressed = True
                event.accept()
                return True
            if event.type() == QEvent.Type.KeyRelease and event.key() == Qt.Key.Key_Space:
                self._space_pressed = False
                self._pan_viewport = None
                self._pan_last_position = None
                event.accept()
                return True
            if event.type() == QEvent.Type.KeyPress and self._keyboard_navigation(event):
                event.accept()
                return True
        if plot is not None and event.type() == QEvent.Type.Leave:
            self._hide_curve_pencil_hover(self._track_id_for_plot(plot))

        pan_pointer = isinstance(event, QMouseEvent) and (
            event.button() == Qt.MouseButton.MiddleButton
            or bool(event.buttons() & Qt.MouseButton.MiddleButton)
            or (
                self._space_pressed
                and (
                    event.button() == Qt.MouseButton.LeftButton
                    or bool(event.buttons() & Qt.MouseButton.LeftButton)
                )
            )
        )
        if (
            isinstance(event, QMouseEvent)
            and (plot is not None or self._interaction_router.has_active_capture)
            and (self._interaction_router.has_active_capture or not pan_pointer)
        ):
            response = self._route_interaction_event(self._tablet_input_from_mouse(plot, event))
            self._apply_interaction_cursor(watched, response)
            if response.consume:
                if event.type() in {
                    QEvent.Type.MouseButtonPress,
                    QEvent.Type.MouseButtonDblClick,
                } and isinstance(watched, QWidget):
                    watched.setFocus(Qt.FocusReason.MouseFocusReason)
                event.accept()
                return True

        if plot is not None and isinstance(event, QMouseEvent):
            track_id = self._track_id_for_plot(plot)
            if event.type() in {
                QEvent.Type.MouseMove,
                QEvent.Type.MouseButtonPress,
                QEvent.Type.MouseButtonRelease,
                QEvent.Type.MouseButtonDblClick,
            }:
                self._update_curve_pencil_hover(plot, event, track_id)
            definition = None
            if track_id is not None:
                try:
                    definition = self._layout_model.track_by_id(track_id)
                except KeyError:
                    definition = None
            if self._handle_curve_pencil_event(plot, event, track_id):
                return True
            if (
                event.type() == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton
                and bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                and track_id is not None
            ):
                point = self._mouse_event_plot_point(plot, event)
                if self.begin_interval_analysis(track_id, float(point.y())):
                    event.accept()
                    return True
            if (
                event.type() == QEvent.Type.MouseMove
                and self._analysis_interval_gesture is not None
            ):
                point = self._mouse_event_plot_point(plot, event)
                if self.update_interval_analysis(float(point.y())):
                    event.accept()
                    return True
            if (
                event.type() == QEvent.Type.MouseButtonRelease
                and event.button() == Qt.MouseButton.LeftButton
                and self._analysis_interval_gesture is not None
            ):
                point = self._mouse_event_plot_point(plot, event)
                if self.finish_interval_analysis(float(point.y())):
                    event.accept()
                    return True
            if (
                definition is not None
                and event.type() == QEvent.Type.MouseButtonDblClick
                and event.button() == Qt.MouseButton.LeftButton
            ):
                point = self._mouse_event_plot_point(plot, event)
                depth = self._axis_to_depth_value(float(point.y()))
                if self._emit_geological_edit_request(definition, depth):
                    event.accept()
                    return True
            if (
                definition is not None
                and self._geological_input_mode is GeologicalInputMode.EDIT
                and event.type() == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton
            ):
                point = self._mouse_event_plot_point(plot, event)
                depth = self._axis_to_depth_value(float(point.y()))
                if self._emit_geological_edit_request(definition, depth):
                    event.accept()
                    return True

            if definition is not None and definition.kind in {
                TrackKind.CUTTINGS,
                TrackKind.CALCIMETRY,
                TrackKind.LBA,
                TrackKind.TEXT,
            }:
                if (
                    event.type() == QEvent.Type.MouseButtonPress
                    and event.button() == Qt.MouseButton.LeftButton
                    and (
                        bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                        or (
                            self._geological_input_mode is GeologicalInputMode.SAMPLE
                            and definition.kind
                            in {TrackKind.CUTTINGS, TrackKind.CALCIMETRY, TrackKind.LBA}
                        )
                        or (
                            self._geological_input_mode is GeologicalInputMode.DESCRIPTION
                            and definition.kind is TrackKind.TEXT
                        )
                    )
                ):
                    point = self._mouse_event_plot_point(plot, event)
                    if track_id is not None and self.begin_sample_drag(
                        track_id, float(point.y())
                    ):
                        event.accept()
                        return True
                if event.type() == QEvent.Type.MouseMove and self._sample_gesture is not None:
                    point = self._mouse_event_plot_point(plot, event)
                    if self.update_sample_drag(float(point.y())):
                        event.accept()
                        return True
                if (
                    event.type() == QEvent.Type.MouseButtonRelease
                    and event.button() == Qt.MouseButton.LeftButton
                    and self._sample_gesture is not None
                ):
                    point = self._mouse_event_plot_point(plot, event)
                    if self.finish_sample_drag(float(point.y())):
                        event.accept()
                        return True
            if definition is not None and definition.kind is TrackKind.STRATIGRAPHY:
                if (
                    event.type() == QEvent.Type.MouseButtonPress
                    and event.button() == Qt.MouseButton.LeftButton
                    and (
                        bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                        or self._geological_input_mode is GeologicalInputMode.STRATIGRAPHY
                    )
                ):
                    point = self._mouse_event_plot_point(plot, event)
                    if track_id is not None and self.begin_stratigraphy_drag(
                        track_id, float(point.y())
                    ):
                        event.accept()
                        return True
                if event.type() == QEvent.Type.MouseMove and self._stratigraphy_gesture is not None:
                    point = self._mouse_event_plot_point(plot, event)
                    if self.update_stratigraphy_drag(float(point.y())):
                        event.accept()
                        return True
                if (
                    event.type() == QEvent.Type.MouseButtonRelease
                    and event.button() == Qt.MouseButton.LeftButton
                    and self._stratigraphy_gesture is not None
                ):
                    point = self._mouse_event_plot_point(plot, event)
                    if self.finish_stratigraphy_drag(float(point.y())):
                        event.accept()
                        return True
            if definition is not None and definition.kind is TrackKind.LITHOLOGY:
                if (
                    event.type() == QEvent.Type.MouseButtonPress
                    and event.button() == Qt.MouseButton.LeftButton
                    and (
                        bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                        or self._geological_input_mode is GeologicalInputMode.LITHOLOGY
                    )
                ):
                    point = self._mouse_event_plot_point(plot, event)
                    if track_id is not None and self.begin_lithology_drag(
                        track_id, float(point.y())
                    ):
                        event.accept()
                        return True
                if event.type() == QEvent.Type.MouseMove and self._lithology_gesture is not None:
                    point = self._mouse_event_plot_point(plot, event)
                    if self.update_lithology_drag(float(point.y())):
                        event.accept()
                        return True
                if (
                    event.type() == QEvent.Type.MouseButtonRelease
                    and event.button() == Qt.MouseButton.LeftButton
                    and self._lithology_gesture is not None
                ):
                    point = self._mouse_event_plot_point(plot, event)
                    if self.finish_lithology_drag(float(point.y())):
                        event.accept()
                        return True
            if (
                event.type() == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.RightButton
            ):
                track_id = self._track_id_for_plot(plot)
                if track_id is not None:
                    point = self._mouse_event_plot_point(plot, event)
                    depth = self._axis_to_depth_value(float(point.y()))
                    x_fraction = self._plot_x_fraction(definition, float(point.x()))
                    if definition is not None and definition.kind in {
                        TrackKind.STRATIGRAPHY,
                        TrackKind.LITHOLOGY,
                        TrackKind.CUTTINGS,
                        TrackKind.CALCIMETRY,
                        TrackKind.LBA,
                        TrackKind.TEXT,
                        TrackKind.INTERPRETATION,
                    }:
                        self.show_geological_context_menu(
                            track_id,
                            depth,
                            event.globalPosition().toPoint(),
                            axis_value=float(point.y()),
                            x_fraction=x_fraction,
                        )
                    else:
                        self.show_track_context_menu(
                            track_id,
                            event.globalPosition().toPoint(),
                            depth=depth,
                            axis_value=float(point.y()),
                            x_fraction=x_fraction,
                            local_x=event.position().x(),
                            local_y=event.position().y(),
                            plot_x=float(point.x()),
                        )
                    event.accept()
                    return True
            if (
                event.type() == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton
                and not self._space_pressed
                and watched not in self._interpretation_viewports
            ):
                track_id = self._track_id_for_plot(plot)
                if track_id is not None:
                    additive = bool(
                        event.modifiers()
                        & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
                    )
                    toggle = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
                    hit = self.select_curve_at(
                        track_id,
                        event.position().x(),
                        event.position().y(),
                        additive=additive,
                        toggle=toggle,
                    )
                    if hit is not None:
                        if not additive and not toggle and not self.form_edit_mode:
                            popup_args = (
                                track_id,
                                float(event.position().x()),
                                float(event.position().y()),
                                QPoint(event.globalPosition().toPoint()),
                            )
                            # Opening a modal menu directly from MouseButtonPress can
                            # leave the viewport in a pressed state on some platforms.
                            # Defer it until Qt has completed dispatching this event.
                            QTimer.singleShot(
                                0,
                                lambda args=popup_args: self._show_curve_value_popup(*args),
                            )
                        event.accept()
                        return True
            pan_button = event.button() == Qt.MouseButton.MiddleButton or (
                event.button() == Qt.MouseButton.LeftButton and self._space_pressed
            )
            if event.type() == QEvent.Type.MouseButtonPress and pan_button:
                self._pan_viewport = watched
                self._pan_last_position = event.position()
                watched.setProperty("tablet_pan_active", True)
                event.accept()
                return True
            if (
                event.type() == QEvent.Type.MouseMove
                and self._pan_viewport is watched
                and self._pan_last_position is not None
            ):
                previous = self._pan_last_position
                self._pan_last_position = event.position()
                previous_scene = plot.mapToScene(previous.toPoint())
                current_scene = plot.mapToScene(event.position().toPoint())
                previous_axis = plot.getViewBox().mapSceneToView(previous_scene).y()
                current_axis = plot.getViewBox().mapSceneToView(current_scene).y()
                self._apply_pan_delta(float(previous_axis - current_axis))
                event.accept()
                return True
            if event.type() == QEvent.Type.MouseButtonRelease and self._pan_viewport is watched:
                self._pan_viewport = None
                self._pan_last_position = None
                watched.setProperty("tablet_pan_active", False)
                event.accept()
                return True
        if plot is not None and isinstance(event, QKeyEvent):
            if (
                event.type() == QEvent.Type.KeyPress
                and self._curve_pencil_mode is CurvePencilMode.CONNECT_POINTS
                and event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter}
                and len(self._curve_pencil_points) >= 2
            ):
                self._apply_curve_pencil_points()
                event.accept()
                return True
            if (
                event.type() == QEvent.Type.KeyPress
                and self._curve_pencil_mode is CurvePencilMode.CONNECT_POINTS
                and event.key() in {Qt.Key.Key_Backspace, Qt.Key.Key_Delete}
                and self._curve_pencil_points
            ):
                self._curve_pencil_points.pop()
                self._update_curve_pencil_preview()
                self._update_curve_pencil_status()
                event.accept()
                return True
            if event.key() == Qt.Key.Key_Escape and self._curve_pencil_points:
                self.cancel_curve_pencil_gesture()
                event.accept()
                return True
            if event.key() == Qt.Key.Key_Escape and self._lithology_gesture is not None:
                self.cancel_lithology_interaction()
                event.accept()
                return True
            if event.key() == Qt.Key.Key_Escape and self._sample_gesture is not None:
                self.cancel_sample_interaction()
                event.accept()
                return True
            if event.key() == Qt.Key.Key_Escape and self._stratigraphy_gesture is not None:
                self.cancel_stratigraphy_interaction()
                event.accept()
                return True
        rendered = self._interpretation_viewports.get(watched)
        if rendered is not None and isinstance(event, QKeyEvent):
            if event.key() == Qt.Key.Key_Escape and self._interval_gesture is not None:
                self.cancel_interval_interaction()
                event.accept()
                return True
        if rendered is not None and isinstance(event, QMouseEvent):
            if self._handle_interpretation_mouse_event(rendered, event):
                event.accept()
                return True
        return super().eventFilter(watched, event)

    @staticmethod
    def _mouse_event_plot_point(plot: pg.PlotWidget, event: QMouseEvent) -> QPointF:
        # QMouseEvent.position() is expressed in the PlotWidget viewport because
        # the event filter is installed on that viewport. QGraphicsView.mapToScene
        # expects viewport coordinates, so no global/widget remapping is needed.
        scene_position = plot.mapToScene(event.position().toPoint())
        return plot.getViewBox().mapSceneToView(scene_position)

    def begin_sample_drag(self, track_id: str, axis_depth: float) -> bool:
        rendered = self._rendered.get(track_id)
        descriptor = self._axis_descriptor()
        if (
            rendered is None
            or rendered.definition.kind
            not in {
                TrackKind.CUTTINGS,
                TrackKind.CALCIMETRY,
                TrackKind.LBA,
                TrackKind.TEXT,
                TrackKind.INTERPRETATION,
            }
            or rendered.plot is None
            or (descriptor is not None and descriptor.role is not IndexRole.DEPTH)
        ):
            return False
        depth = self._snap_depth(self._axis_to_depth_value(float(axis_depth)))
        self.cancel_sample_interaction()
        self._sample_gesture = _SampleGesture(track_id, depth, depth)
        rendered.plot.viewport().setCursor(Qt.CursorShape.CrossCursor)
        self._update_sample_preview()
        return True

    def update_sample_drag(self, axis_depth: float) -> bool:
        if self._sample_gesture is None:
            return False
        self._sample_gesture.current_depth = self._snap_depth(
            self._axis_to_depth_value(float(axis_depth))
        )
        self._update_sample_preview()
        return True

    def finish_sample_drag(self, axis_depth: float) -> bool:
        gesture = self._sample_gesture
        if gesture is None:
            return False
        gesture.current_depth = self._snap_depth(self._axis_to_depth_value(float(axis_depth)))
        result = normalize_drag_range(
            gesture.start_depth,
            gesture.current_depth,
            minimum_span=self._minimum_depth_span(),
        )
        self.cancel_sample_interaction()
        if result is None:
            return False
        rendered = self._rendered.get(gesture.track_id)
        if rendered is not None and rendered.definition.kind in {
            TrackKind.TEXT,
            TrackKind.INTERPRETATION,
        }:
            self.description_interval_requested.emit(result.top_depth, result.bottom_depth)
        elif rendered is not None and rendered.definition.kind in {
            TrackKind.CALCIMETRY,
            TrackKind.LBA,
        }:
            self.analysis_interval_requested.emit(result.top_depth, result.bottom_depth)
        else:
            self.cuttings_interval_requested.emit(result.top_depth, result.bottom_depth)
        return True

    def cancel_sample_interaction(self) -> None:
        gesture = self._sample_gesture
        if gesture is not None:
            rendered = self._rendered.get(gesture.track_id)
            if rendered is not None and rendered.plot is not None:
                preview = rendered.sample_preview
                if preview is not None:
                    self._overlay_layers.unregister(
                        OverlayLayerKind.PREVIEW, rendered.definition.track_id, preview
                    )
                    rendered.plot.removeItem(preview)
                rendered.sample_preview = None
                rendered.plot.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        self._sample_gesture = None

    def _update_sample_preview(self) -> None:
        gesture = self._sample_gesture
        if gesture is None:
            return
        rendered = self._rendered.get(gesture.track_id)
        if rendered is None or rendered.plot is None:
            return
        result = normalize_drag_range(
            gesture.start_depth,
            gesture.current_depth,
            minimum_span=self._minimum_depth_span(),
        )
        top = gesture.current_depth if result is None else result.top_depth
        bottom = gesture.current_depth if result is None else result.bottom_depth
        axis_top, axis_bottom = self._depth_interval_to_axis(top, bottom)
        x_width = (
            100.0 if rendered.definition.kind in {TrackKind.CUTTINGS, TrackKind.CALCIMETRY} else 1.0
        )
        options = dict(
            x=[x_width / 2.0],
            y=[(axis_top + axis_bottom) / 2.0],
            width=x_width,
            height=max(axis_bottom - axis_top, np.finfo(float).eps),
            brush=pg.mkBrush(14, 165, 233, 55),
            pen=pg.mkPen("#0284c7", width=2.0, style=Qt.PenStyle.DashLine),
        )
        if rendered.sample_preview is None:
            preview = pg.BarGraphItem(**options)
            rendered.plot.addItem(preview)
            rendered.sample_preview = preview
            self._overlay_layers.register(
                OverlayLayerKind.PREVIEW, rendered.definition.track_id, preview
            )
        else:
            rendered.sample_preview.setOpts(**options)

    def begin_stratigraphy_drag(self, track_id: str, axis_depth: float) -> bool:
        rendered = self._rendered.get(track_id)
        descriptor = self._axis_descriptor()
        if (
            rendered is None
            or rendered.definition.kind is not TrackKind.STRATIGRAPHY
            or rendered.plot is None
            or (descriptor is not None and descriptor.role is not IndexRole.DEPTH)
        ):
            return False
        depth = self._snap_depth(self._axis_to_depth_value(float(axis_depth)))
        self.cancel_stratigraphy_interaction()
        self._stratigraphy_gesture = _StratigraphyGesture(track_id, depth, depth)
        rendered.plot.viewport().setCursor(Qt.CursorShape.CrossCursor)
        self._update_stratigraphy_preview()
        return True

    def update_stratigraphy_drag(self, axis_depth: float) -> bool:
        if self._stratigraphy_gesture is None:
            return False
        self._stratigraphy_gesture.current_depth = self._snap_depth(
            self._axis_to_depth_value(float(axis_depth))
        )
        self._update_stratigraphy_preview()
        return True

    def finish_stratigraphy_drag(self, axis_depth: float) -> bool:
        gesture = self._stratigraphy_gesture
        if gesture is None:
            return False
        gesture.current_depth = self._snap_depth(self._axis_to_depth_value(float(axis_depth)))
        result = normalize_drag_range(
            gesture.start_depth,
            gesture.current_depth,
            minimum_span=self._minimum_depth_span(),
        )
        self.cancel_stratigraphy_interaction()
        if result is None:
            return False
        self.stratigraphy_interval_requested.emit(result.top_depth, result.bottom_depth)
        return True

    def cancel_stratigraphy_interaction(self) -> None:
        gesture = self._stratigraphy_gesture
        if gesture is not None:
            rendered = self._rendered.get(gesture.track_id)
            if rendered is not None and rendered.plot is not None:
                preview = rendered.stratigraphy_preview
                if preview is not None:
                    self._overlay_layers.unregister(
                        OverlayLayerKind.PREVIEW, rendered.definition.track_id, preview
                    )
                    rendered.plot.removeItem(preview)
                rendered.stratigraphy_preview = None
                rendered.plot.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        self._stratigraphy_gesture = None

    def _update_stratigraphy_preview(self) -> None:
        gesture = self._stratigraphy_gesture
        if gesture is None:
            return
        rendered = self._rendered.get(gesture.track_id)
        if rendered is None or rendered.plot is None:
            return
        result = normalize_drag_range(
            gesture.start_depth,
            gesture.current_depth,
            minimum_span=self._minimum_depth_span(),
        )
        top = gesture.current_depth if result is None else result.top_depth
        bottom = gesture.current_depth if result is None else result.bottom_depth
        axis_top, axis_bottom = self._depth_interval_to_axis(top, bottom)
        options = dict(
            x=[0.5],
            y=[(axis_top + axis_bottom) / 2.0],
            width=0.94,
            height=max(axis_bottom - axis_top, np.finfo(float).eps),
            brush=pg.mkBrush(99, 102, 241, 55),
            pen=pg.mkPen("#4f46e5", width=2.0, style=Qt.PenStyle.DashLine),
        )
        if rendered.stratigraphy_preview is None:
            preview = pg.BarGraphItem(**options)
            rendered.plot.addItem(preview)
            rendered.stratigraphy_preview = preview
            self._overlay_layers.register(
                OverlayLayerKind.PREVIEW, rendered.definition.track_id, preview
            )
        else:
            rendered.stratigraphy_preview.setOpts(**options)

    def begin_lithology_drag(self, track_id: str, axis_depth: float) -> bool:
        rendered = self._rendered.get(track_id)
        descriptor = self._axis_descriptor()
        if (
            rendered is None
            or rendered.definition.kind is not TrackKind.LITHOLOGY
            or rendered.plot is None
            or (descriptor is not None and descriptor.role is not IndexRole.DEPTH)
        ):
            return False
        depth = self._snap_depth(self._axis_to_depth_value(float(axis_depth)))
        self.cancel_lithology_interaction()
        self._lithology_gesture = _LithologyGesture(track_id, depth, depth)
        rendered.plot.viewport().setCursor(Qt.CursorShape.CrossCursor)
        self._update_lithology_preview()
        return True

    def update_lithology_drag(self, axis_depth: float) -> bool:
        if self._lithology_gesture is None:
            return False
        self._lithology_gesture.current_depth = self._snap_depth(
            self._axis_to_depth_value(float(axis_depth))
        )
        self._update_lithology_preview()
        return True

    def finish_lithology_drag(self, axis_depth: float) -> bool:
        gesture = self._lithology_gesture
        if gesture is None:
            return False
        gesture.current_depth = self._snap_depth(self._axis_to_depth_value(float(axis_depth)))
        result = self._lithology_gesture_result()
        self.cancel_lithology_interaction()
        if result is None:
            return False
        self.lithology_interval_requested.emit(result.top_depth, result.bottom_depth)
        return True

    def cancel_lithology_interaction(self) -> None:
        gesture = self._lithology_gesture
        if gesture is not None:
            rendered = self._rendered.get(gesture.track_id)
            if rendered is not None and rendered.plot is not None:
                preview = rendered.lithology_preview
                if preview is not None:
                    self._overlay_layers.unregister(
                        OverlayLayerKind.PREVIEW, rendered.definition.track_id, preview
                    )
                    rendered.plot.removeItem(preview)
                rendered.lithology_preview = None
                rendered.plot.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        self._lithology_gesture = None

    def _lithology_gesture_result(self) -> IntervalDragResult | None:
        gesture = self._lithology_gesture
        if gesture is None:
            return None
        return normalize_drag_range(
            gesture.start_depth,
            gesture.current_depth,
            minimum_span=self._minimum_depth_span(),
        )

    def _update_lithology_preview(self) -> None:
        gesture = self._lithology_gesture
        if gesture is None:
            return
        rendered = self._rendered.get(gesture.track_id)
        if rendered is None or rendered.plot is None:
            return
        result = self._lithology_gesture_result()
        if result is None:
            top = bottom = gesture.current_depth
        else:
            top, bottom = result.top_depth, result.bottom_depth
        axis_top, axis_bottom = self._depth_interval_to_axis(top, bottom)
        options = dict(
            x=[0.5],
            y=[(axis_top + axis_bottom) / 2.0],
            width=1.0,
            height=max(axis_bottom - axis_top, np.finfo(float).eps),
            brush=pg.mkBrush(16, 185, 129, 65),
            pen=pg.mkPen("#059669", width=2.0, style=Qt.PenStyle.DashLine),
        )
        if rendered.lithology_preview is None:
            preview = pg.BarGraphItem(**options)
            rendered.plot.addItem(preview)
            rendered.lithology_preview = preview
            self._overlay_layers.register(
                OverlayLayerKind.PREVIEW, rendered.definition.track_id, preview
            )
        else:
            rendered.lithology_preview.setOpts(**options)

    def _apply_pan_delta(self, delta: float) -> bool:
        current = self.visible_depth_range
        bounds = self._axis_bounds()
        if current is None or bounds is None or not np.isfinite(delta):
            return False
        top, bottom = self._navigation.pan(bounds, current, float(delta))
        return self._apply_visible_depth(top, bottom, emit_change=True)

    @property
    def shared_vertical_ruler_layout(self) -> VerticalRulerLayout | None:
        return self._shared_vertical_ruler_layout

    def refresh_shared_vertical_rulers(self) -> VerticalRulerLayout | None:
        current = self.visible_depth_range
        if current is None:
            self._shared_vertical_ruler_layout = None
            for rendered in self._rendered.values():
                rendered.widget.set_shared_vertical_ruler_layout(None)
            return None
        self._synchronize_vertical_rulers(*current)
        return self._shared_vertical_ruler_layout

    def _vertical_ruler_kind(self) -> VerticalRulerKind | None:
        descriptor = self._axis_descriptor()
        if descriptor is None:
            return None
        if descriptor.is_datetime:
            return VerticalRulerKind.DATETIME
        if descriptor.is_time:
            return VerticalRulerKind.RELATIVE_TIME
        return VerticalRulerKind.DEPTH

    def _synchronize_vertical_rulers(self, top: float, bottom: float) -> None:
        descriptor = self._axis_descriptor()
        kind = self._vertical_ruler_kind()
        live_entries = tuple(
            entry
            for entry in self._rendered.values()
            if entry.plot is not None and _qt_object_is_alive(entry.plot)
        )
        if descriptor is None or kind is None or not live_entries:
            self._shared_vertical_ruler_layout = None
            for rendered in self._rendered.values():
                rendered.widget.set_shared_vertical_ruler_layout(None)
            return
        viewport_height = max(
            (
                entry.plot.viewport().height()
                for entry in live_entries
                if entry.plot is not None
            ),
            default=max(240, self.height()),
        )
        shared = build_vertical_ruler_layout(
            top,
            bottom,
            pixel_height=float(max(1, viewport_height)),
            kind=kind,
            unit=descriptor.unit,
            print_mode=self._annotation_print_mode,
            settings=self._layout_model.vertical_ruler_scale,
        )
        self._shared_vertical_ruler_layout = shared
        for rendered in live_entries:
            rendered.widget.set_shared_vertical_ruler_layout(shared)

    def _apply_visible_depth(self, top: float, bottom: float, *, emit_change: bool) -> bool:
        live_entries = tuple(
            entry
            for entry in self._rendered.values()
            if entry.plot is not None and _qt_object_is_alive(entry.plot)
        )
        if not live_entries or not np.isfinite(top) or not np.isfinite(bottom) or top == bottom:
            return False
        normalized_top, normalized_bottom = self._normalize_depth_window(top, bottom)
        current = self.visible_depth_range
        changed = current is None or not np.allclose(
            current, (normalized_top, normalized_bottom), rtol=0.0, atol=1e-9
        )
        if changed and emit_change:
            self.visible_depth_changed.emit(normalized_top, normalized_bottom)
        current_after_request = self.visible_depth_range
        if current_after_request is None or not np.allclose(
            current_after_request,
            (normalized_top, normalized_bottom),
            rtol=0.0,
            atol=1e-9,
        ):
            self._layout_mutations.set_visible_depth(normalized_top, normalized_bottom)
        self._depth_range_guard = True
        try:
            for rendered in live_entries:
                plot = rendered.plot
                if plot is None or not _qt_object_is_alive(plot):
                    continue
                try:
                    plot.setYRange(
                        normalized_top, normalized_bottom, padding=0
                    )
                except RuntimeError as exc:
                    log_exception(
                        "tablet.depth_range.stale_plot_skipped",
                        exc,
                        track_id=rendered.definition.track_id,
                    )
            self._synchronize_vertical_rulers(normalized_top, normalized_bottom)
            self._update_visible_curve_data(normalized_top, normalized_bottom)
            self._refresh_visible_geology(normalized_top, normalized_bottom)
            self._update_lithology_text_visibility(normalized_top, normalized_bottom)
            self._update_stratigraphy_text_visibility(normalized_top, normalized_bottom)
        finally:
            self._depth_range_guard = False
        # setYRange changes the data-to-screen transform immediately. Remap the
        # annotation anchors before the next repaint so comments and callouts
        # scroll/zoom together with their depth or time coordinate.
        self._refresh_annotation_overlay_anchors()
        self._update_navigation_controls()
        self._sync_gis_profile_panel()
        return changed

    def _vertical_index(self) -> DatasetIndex | None:
        if self._dataset is None:
            return None
        requested = self._layout_model.vertical_index_id
        if requested in self._dataset.indexes:
            index = self._dataset.indexes[requested]
            if index.role in {IndexRole.DEPTH, IndexRole.TIME}:
                return index
        active = self._dataset.active_index
        if active.role in {IndexRole.DEPTH, IndexRole.TIME}:
            return active
        return next(
            (
                index
                for index in self._dataset.indexes.values()
                if index.role in {IndexRole.DEPTH, IndexRole.TIME}
            ),
            None,
        )

    @staticmethod
    def _index_numeric_values(index: DatasetIndex) -> np.ndarray:
        raw = np.asarray(index.values)
        if index.index_type is IndexType.DATETIME:
            dates = raw.astype("datetime64[ns]")
            values = dates.astype(np.int64).astype(np.float64) / 1_000_000_000.0
            values[np.isnat(dates)] = np.nan
            return values
        try:
            # Numeric indexes are persisted as float64 in the normal path.
            # Reusing that array keeps CurveGeometryKey.axis_revision stable and
            # avoids an O(N) copy on every pan/zoom refresh.
            return raw.astype(np.float64, copy=False)
        except (TypeError, ValueError):
            return np.full(raw.shape, np.nan, dtype=np.float64)

    def _axis_values(self) -> np.ndarray:
        index = self._vertical_index()
        if index is None:
            return np.array([], dtype=np.float64)
        return self._index_numeric_values(index)

    def _nearest_axis_index(self, value: float) -> int | None:
        """Return the nearest finite axis row without scanning monotonic LAS axes.

        Depth/time indexes from LAS are normally monotonic. Cursor and interval
        gestures can call this path on every mouse move, so an O(N) argmin over a
        million-row file produces visible UI lag. Cache a finite sorted lookup
        and use searchsorted (O(log N)); mixed axes keep the conservative O(N)
        fallback.
        """

        axis = self._axis_values()
        if axis.size == 0 or not np.isfinite(value):
            return None
        index = self._vertical_index()
        cache_key = id(index.values) if index is not None else id(axis)
        cache = self._axis_lookup_cache
        if cache is None or cache[0] != cache_key:
            finite_positions = np.flatnonzero(np.isfinite(axis))
            finite_values = axis[finite_positions]
            if finite_values.size == 0:
                self._axis_lookup_cache = (
                    cache_key,
                    np.array([], dtype=np.float64),
                    np.array([], dtype=np.int64),
                )
            elif finite_values.size == 1 or np.all(np.diff(finite_values) >= 0):
                self._axis_lookup_cache = (
                    cache_key,
                    np.asarray(finite_values, dtype=np.float64),
                    np.asarray(finite_positions, dtype=np.int64),
                )
            elif np.all(np.diff(finite_values) <= 0):
                self._axis_lookup_cache = (
                    cache_key,
                    np.asarray(finite_values[::-1], dtype=np.float64),
                    np.asarray(finite_positions[::-1], dtype=np.int64),
                )
            else:
                # Empty sorted-values marks a mixed axis; positions retain the
                # finite rows for the exact fallback.
                self._axis_lookup_cache = (
                    cache_key,
                    np.array([], dtype=np.float64),
                    np.asarray(finite_positions, dtype=np.int64),
                )
            cache = self._axis_lookup_cache

        assert cache is not None
        sorted_values, positions = cache[1], cache[2]
        if positions.size == 0:
            return None
        if sorted_values.size == 0:
            nearest = int(
                positions[
                    np.argmin(np.abs(axis[positions] - float(value)))
                ]
            )
            return nearest

        insertion = int(np.searchsorted(sorted_values, float(value), side="left"))
        if insertion <= 0:
            return int(positions[0])
        if insertion >= sorted_values.size:
            return int(positions[-1])
        before = insertion - 1
        after = insertion
        if abs(float(value) - sorted_values[before]) <= abs(
            sorted_values[after] - float(value)
        ):
            return int(positions[before])
        return int(positions[after])

    def _axis_descriptor(self) -> VerticalAxisDescriptor | None:
        index = self._vertical_index()
        if index is None:
            return None
        if index.role is IndexRole.DEPTH:
            label = self._localizer.text("tablet.depth_axis")
        elif index.index_type is IndexType.DATETIME:
            label = self._localizer.text("tablet.datetime_axis")
        else:
            label = self._localizer.text("tablet.time_axis")
        return VerticalAxisDescriptor(
            index.index_id,
            label,
            (index.unit or "").strip(),
            index.role,
            index.index_type,
        )

    def _axis_bounds(self) -> tuple[float, float] | None:
        finite = self._axis_values()
        finite = finite[np.isfinite(finite)]
        if finite.size < 2:
            return None
        minimum = float(np.min(finite))
        maximum = float(np.max(finite))
        if minimum == maximum:
            return None
        return minimum, maximum

    def _depth_bounds(self) -> tuple[float, float] | None:
        # Legacy method name retained for existing code/tests. The returned
        # interval belongs to the active vertical index (depth or time).
        return self._axis_bounds()

    def _depth_to_axis_value(self, depth: float) -> float:
        if self._dataset is None:
            return float(depth)
        index = self._vertical_index()
        if index is None:
            return float(depth)
        if index.role is IndexRole.DEPTH and np.shares_memory(index.values, self._dataset.depth):
            return float(depth)
        cache = self._depth_axis_mapping
        axis = self._axis_values()
        source_depth = self._dataset.depth
        if cache is None or cache[0] != id(source_depth) or cache[1] != id(index.values):
            valid = np.isfinite(source_depth) & np.isfinite(axis)
            if not np.any(valid):
                return float(depth)
            order = np.argsort(source_depth[valid], kind="stable")
            sorted_depth = source_depth[valid][order]
            sorted_axis = axis[valid][order]
            unique_depth, positions = np.unique(sorted_depth, return_index=True)
            cache = (id(source_depth), id(index.values), unique_depth, sorted_axis[positions])
            self._depth_axis_mapping = cache
        if cache[2].size == 1:
            return float(cache[3][0])
        return float(np.interp(float(depth), cache[2], cache[3]))

    def _axis_to_depth_value(self, value: float) -> float:
        if self._dataset is None:
            return float(value)
        source_depth = np.asarray(self._dataset.depth, dtype=float)
        nearest = self._nearest_axis_index(float(value))
        if nearest is None or nearest >= source_depth.size:
            return float(value)
        return float(source_depth[nearest])

    def _depth_interval_to_axis(self, top: float, bottom: float) -> tuple[float, float]:
        first = self._depth_to_axis_value(top)
        second = self._depth_to_axis_value(bottom)
        return (first, second) if first <= second else (second, first)

    def _format_axis_value(self, value: float) -> str:
        descriptor = self._axis_descriptor()
        if descriptor is None or not np.isfinite(value):
            return "—"
        if descriptor.is_datetime:
            return format_unix_seconds(value)
        if descriptor.is_time:
            return format_elapsed_time(value, descriptor.unit)
        suffix = f" {descriptor.unit}" if descriptor.unit else ""
        return f"{value:g}{suffix}"

    def _normalize_depth_window(self, top: float, bottom: float) -> tuple[float, float]:
        requested_top, requested_bottom = sorted((float(top), float(bottom)))
        bounds = self._depth_bounds()
        if bounds is None:
            return requested_top, requested_bottom
        data_top, data_bottom = bounds
        data_span = data_bottom - data_top
        requested_span = requested_bottom - requested_top
        if requested_span >= data_span:
            return data_top, data_bottom
        minimum_span = max(data_span / 100_000.0, np.finfo(float).eps)
        span = max(requested_span, minimum_span)
        normalized_top = requested_top
        normalized_bottom = requested_top + span
        if normalized_top < data_top:
            normalized_top = data_top
            normalized_bottom = data_top + span
        if normalized_bottom > data_bottom:
            normalized_bottom = data_bottom
            normalized_top = data_bottom - span
        descriptor = self._axis_descriptor()
        if descriptor is not None and descriptor.is_time:
            normalized_top, normalized_bottom = snap_viewport_to_axis_samples(
                self._axis_values(), normalized_top, normalized_bottom
            )
        return normalized_top, normalized_bottom

    def _apply_depth_limits(self, view_box: pg.ViewBox) -> None:
        bounds = self._depth_bounds()
        if bounds is None:
            return
        top, bottom = bounds
        span = bottom - top
        view_box.setLimits(
            yMin=top,
            yMax=bottom,
            minYRange=max(span / 100_000.0, np.finfo(float).eps),
            maxYRange=span,
        )

    @staticmethod
    def _lod_point_budget(viewport_height: int) -> int:
        """Return a pixel-aware point budget for peak-preserving curve LOD."""
        return max(5_000, min(20_000, max(int(viewport_height), 1) * 4))

    def _track_static_descriptor(
        self, definition: TrackDefinition
    ) -> tuple[str, int, GridSettings, str]:
        key = StaticLayerKey(
            track_id=definition.track_id,
            layer="frame-grid-axis",
            signature=(
                definition.title,
                definition.width,
                definition.grid_x,
                definition.grid_y,
                definition.grid_major_divisions,
                definition.grid_minor_divisions,
                round(float(definition.grid_alpha), 6),
                definition.x_axis_label,
            ),
        )
        return cast(
            tuple[str, int, GridSettings, str],
            self._static_layer_cache.get_or_build(
                key,
                lambda: (
                    definition.title,
                    int(definition.width),
                    GridSettings.from_track(definition),
                    definition.x_axis_label,
                ),
            ),
        )

    def _apply_static_track_configuration(
        self, rendered: RenderedTrack, definition: TrackDefinition
    ) -> None:
        _title, width, grid, x_axis_label = self._track_static_descriptor(definition)
        if isinstance(rendered.widget, TabletTrackWidget):
            rendered.widget.definition = definition
            rendered.widget.title.setText(self._localized_track_title(definition))
            descriptor = self._axis_descriptor()
            rendered.widget.set_track_width(
                effective_track_width(
                    definition,
                    axis_role=descriptor.role if descriptor is not None else None,
                    axis_type=descriptor.index_type if descriptor is not None else None,
                )
            )
        if rendered.plot is not None:
            TabletGridRenderer.apply(rendered.plot, grid)
            rendered.plot.setLabel("bottom", str(x_axis_label))

    def _apply_curve_styles(self, rendered: RenderedTrack, definition: TrackDefinition) -> None:
        if definition.kind in {TrackKind.CALCIMETRY, TrackKind.LBA} and not (
            rendered.curve_items
        ):
            # Discrete sample-analysis tracks own their specialized captions
            # (Calcite/Dolomite/Residue or the LBA column legend).  A generic
            # STYLE refresh has no curve items to restyle and must not replace
            # those captions with an empty header.
            return
        relative_gas = is_relative_gas_track(definition.curve_mnemonics)
        if rendered.plot is not None:
            rendered.plot.setLogMode(x=False, y=False)
            rendered.plot.setXRange(
                0.0,
                100.0 if definition.kind is TrackKind.CALCIMETRY or relative_gas else 1.0,
                padding=0,
            )
        header_rows: list[tuple[str, str, str, str, str | None]] = []
        header_ranges: dict[str, CurveHeaderRangeSpec] = {}
        for index, (mnemonic, item) in enumerate((rendered.curve_items or {}).items()):
            style = definition.curve_style(mnemonic)
            if style is None:
                style = CurveStyle(
                    color=professional_curve_color(index),
                    width=1.25,
                )
            screen_color = muted_screen_curve_color(style.color)
            curve = (
                self._dataset.curve_by_mnemonic(mnemonic)
                if self._dataset is not None
                else None
            )
            point_series = (
                not relative_gas
                and uses_curve_point_presentation(
                    (
                        mnemonic,
                        curve.metadata.original_mnemonic if curve is not None else "",
                        curve.metadata.canonical_mnemonic if curve is not None else "",
                    )
                )
            )
            if point_series:
                item.setPen(None)
                item.setSymbol("o")
                item.setSymbolSize(GAS_SCREEN_POINT_SIZE_PX)
                item.setSymbolBrush(pg.mkBrush(screen_color))
                item.setSymbolPen(pg.mkPen(None))
            else:
                item.setSymbol(None)
                item.setPen(
                    pg.mkPen(
                        screen_color,
                        width=screen_curve_width(
                            style.width, len(definition.curve_mnemonics)
                        ),
                        style={
                            CurveLineStyle.SOLID: Qt.PenStyle.SolidLine,
                            CurveLineStyle.DASH: Qt.PenStyle.DashLine,
                            CurveLineStyle.DOT: Qt.PenStyle.DotLine,
                            CurveLineStyle.DASH_DOT: Qt.PenStyle.DashDotLine,
                        }[style.line_style],
                    )
                )
            fill = (rendered.relative_fill_items or {}).get(mnemonic)
            if fill is not None:
                color = pg.mkColor(screen_color)
                color.setAlpha(105)
                fill.setBrush(pg.mkBrush(color))
            if self._dataset is None or curve is None:
                continue
            settings = definition.curve_display_settings(mnemonic)
            display_name = self._curve_display_name(definition, mnemonic, curve)
            source_unit = (curve.metadata.unit or "").strip()
            unit = settings.unit_override if settings.unit_override is not None else source_unit
            if relative_gas:
                text = f"{display_name}\n0 … 100 % · Σ=100%"
            elif definition.kind is TrackKind.CALCIMETRY:
                text = f"{display_name}\n0 … 100"
                if unit:
                    text += f" {unit}"
            else:
                minimum, maximum = self._curve_display_range(
                    definition, mnemonic, np.asarray(curve.values, dtype=float)
                )
                scale_marker = self._localizer.text(
                    "curve_settings.scale_short.logarithmic"
                    if settings.x_scale is XScale.LOGARITHMIC
                    else "curve_settings.scale_short.linear"
                )
                text = f"{display_name}\n{minimum:g} … {maximum:g}"
                if unit:
                    text += f" {unit}"
                text += f" · {scale_marker}"
                header_ranges[mnemonic] = CurveHeaderRangeSpec(
                    minimum=minimum,
                    maximum=maximum,
                    unit=unit,
                    scale=settings.x_scale,
                    automatic=settings.automatic_range,
                    linear_label=self._localizer.text("curve_settings.scale_short.linear"),
                    logarithmic_label=self._localizer.text(
                        "curve_settings.scale_short.logarithmic"
                    ),
                    major_divisions=definition.grid_major_divisions,
                    minor_divisions=definition.grid_minor_divisions,
                    settings_tooltip=self._localizer.text("curve_settings.title"),
                    auto_tooltip=self._localizer.text("curve_settings.auto_range"),
                    unit_tooltip=self._localizer.text("curve_settings.unit_override_tooltip"),
                    scale_tooltip=self._localizer.text("curve_settings.header_scale_tooltip"),
                    apply_range_tooltip=self._localizer.text(
                        "curve_settings.header_apply_range_tooltip"
                    ),
                    invalid_range_message=self._localizer.text("curve_settings.invalid_range"),
                )
            header_rows.append(
                (
                    mnemonic,
                    text,
                    style.color,
                    settings.header_text_color,
                    settings.header_line_color,
                )
            )
        rendered.widget.set_curve_headers(header_rows, header_ranges)
        if rendered.curve_render_keys is not None:
            rendered.curve_render_keys.clear()

    def _refresh_rendered_track(self, rendered: RenderedTrack, reasons: DirtyReason) -> None:
        try:
            definition = self._layout_model.track_by_id(rendered.definition.track_id)
        except KeyError:
            return
        rendered.definition = definition
        if reasons & (DirtyReason.STATIC | DirtyReason.STYLE):
            self._apply_static_track_configuration(rendered, definition)
        if reasons & DirtyReason.STYLE:
            self._apply_curve_styles(rendered, definition)
        if reasons & (DirtyReason.STATIC | DirtyReason.STYLE):
            # Captions, widths and scale-header visibility can change the
            # natural header height without requiring a full track rebuild.
            self._synchronize_track_header_bands()
        if reasons & (DirtyReason.DATA | DirtyReason.VIEWPORT | DirtyReason.STYLE):
            visible = self.visible_depth_range
            if visible is not None:
                self._update_rendered_track_curve_data(rendered, *visible)
        self._apply_curve_selection_style()
        if self._cursor_depth is not None:
            self._update_cursor_labels(self._cursor_depth)
        if rendered.plot is not None:
            rendered.plot.viewport().update()

    def _update_rendered_track_curve_data(
        self, rendered: RenderedTrack, top: float, bottom: float
    ) -> None:
        if self._dataset is None:
            return
        if is_relative_gas_track(rendered.definition.curve_mnemonics):
            self._update_relative_gas_track_data(rendered, top, bottom)
            return
        depth = self._axis_values()
        for mnemonic, item in (rendered.curve_items or {}).items():
            curve = self._dataset.curve_by_mnemonic(mnemonic)
            if curve is None:
                item.setData([], [])
                continue
            source_values = np.asarray(curve.values, dtype=float)
            settings = rendered.definition.curve_display_settings(mnemonic)
            logarithmic = settings.x_scale is XScale.LOGARITHMIC
            point_series = uses_curve_point_presentation(
                (
                    mnemonic,
                    curve.metadata.original_mnemonic,
                    curve.metadata.canonical_mnemonic,
                )
            )
            viewport_height = (
                rendered.plot.viewport().height()
                if rendered.plot is not None
                else 1000
            )
            budget = (
                gas_scatter_point_budget(viewport_height)
                if point_series
                else self._lod_point_budget(viewport_height)
            )
            geometry_key = self._curve_geometry_key(
                mnemonic,
                depth,
                source_values,
                top,
                bottom,
                budget,
                logarithmic,
                point_series=point_series,
            )
            minimum, maximum = self._curve_display_range(
                rendered.definition, mnemonic, source_values
            )
            render_key = CurveRenderKey(
                geometry=geometry_key,
                scale=settings.x_scale,
                minimum=float(minimum),
                maximum=float(maximum),
            )
            render_keys = rendered.curve_render_keys
            if render_keys is not None and render_keys.get(mnemonic) == render_key:
                continue
            values, visible_depth = self._geometry_cache.get_or_build(
                geometry_key, depth, source_values
            )
            if rendered.definition.kind is TrackKind.CALCIMETRY:
                normalized = np.where(
                    np.isfinite(values),
                    values,
                    np.nan,
                )
            else:
                normalized = self._normalize_curve_values_for_plot(
                    values, settings.x_scale, minimum, maximum
                )
            if point_series:
                item.setData(normalized, visible_depth)
            else:
                connect: object = "finite"
                if is_gas_curve_id(mnemonic):
                    connect = build_segment_connect_mask(visible_depth, normalized)
                item.setData(normalized, visible_depth, connect=connect)
            if render_keys is not None:
                render_keys[mnemonic] = render_key

    def _update_relative_gas_track_data(
        self, rendered: RenderedTrack, top: float, bottom: float
    ) -> None:
        """Refresh all cumulative boundaries from one shared viewport geometry."""

        if self._dataset is None:
            return
        available: dict[str, np.ndarray] = {}
        for mnemonic in rendered.definition.curve_mnemonics:
            curve = self._dataset.curve_by_mnemonic(mnemonic)
            if curve is not None and mnemonic in (rendered.curve_items or {}):
                available[mnemonic] = np.asarray(curve.values, dtype=np.float64)
        if not available:
            if rendered.relative_baseline_item is not None:
                rendered.relative_baseline_item.setData([], [])
            for item in (rendered.curve_items or {}).values():
                item.setData([], [])
            return

        stack = build_relative_gas_stack(
            self._axis_values(),
            available,
            top,
            bottom,
            max_points=self._lod_point_budget(
                rendered.plot.viewport().height() if rendered.plot is not None else 1000
            ),
        )
        if rendered.relative_baseline_item is not None:
            rendered.relative_baseline_item.setData(
                stack.baseline, stack.depth, connect=stack.connect
            )
        bands = {band.mnemonic: band for band in stack.bands}
        for mnemonic, item in (rendered.curve_items or {}).items():
            band = bands.get(mnemonic)
            if band is None:
                item.setData([], [])
            else:
                item.setData(band.upper, stack.depth, connect=stack.connect)
        if rendered.curve_render_keys is not None:
            rendered.curve_render_keys.clear()

    def _populate_track(
        self,
        track: TabletTrackWidget,
        definition: TrackDefinition,
        visible_top: float | None,
        visible_bottom: float | None,
    ) -> tuple[
        tuple[str, ...],
        dict[str, pg.PlotDataItem],
        dict[str, pg.FillBetweenItem],
        pg.PlotDataItem | None,
    ]:
        assert self._dataset is not None
        depth = self._axis_values()

        if definition.kind == TrackKind.DEPTH:
            descriptor = self._axis_descriptor()
            track.plot.showAxis("left")
            if descriptor is not None and descriptor.is_time:
                label = self._localizer.text("tablet.track.time")
            else:
                label = self._localizer.text("tablet.track.depth")
            unit = (
                descriptor.unit
                if descriptor is not None
                else self._localizer.text("tablet.depth_span_unit")
            )
            track.title.setText(f"{label}, {unit}" if unit else label)
            # The title already explains the axis. A second rotated axis label
            # consumed most of the narrow depth column and made it look broken.
            axis = track.plot.getAxis("left")
            axis.setLabel(text="")
            axis.setStyle(
                autoExpandTextSpace=False,
                tickTextWidth=max(30, min(track.width() - 12, 88)),
                tickLength=-6,
                hideOverlappingLabels=True,
            )
            axis.setWidth(max(36, min(track.width() - 8, 92)))
            track.plot.hideAxis("bottom")
            track.plot.setXRange(0.0, 1.0, padding=0)
            track.plot.getViewBox().setDefaultPadding(0.0)
            track.plot.setMouseEnabled(x=False, y=False)
            return (), {}, {}, None

        if definition.kind is TrackKind.CALCIMETRY:
            track.plot.hideAxis("bottom")
            track.plot.setXRange(0.0, 100.0, padding=0)
            track.plot.setMouseEnabled(x=False, y=True)
            has_sample_calcimetry = any(
                sample.calcite_percent is not None
                or sample.dolomite_percent is not None
                or sample.total_carbonate_percent is not None
                for sample in self._cuttings
            )
            if has_sample_calcimetry:
                # LAS geology import already materializes calcimetry into factual
                # cuttings intervals. Prefer those discrete laboratory samples
                # over continuous source curves so imported values are not drawn
                # twice or relabelled as a different carbonate component.
                return (), {}, {}, None
            calc_curve_items: dict[str, pg.PlotDataItem] = {}
            calc_header_rows: list[tuple[str, str, str, str, str | None]] = []
            calc_legend_labels: list[str] = []
            for index, mnemonic in enumerate(definition.curve_mnemonics):
                curve = self._dataset.curve_by_mnemonic(mnemonic)
                if curve is None:
                    continue
                source_values = np.asarray(curve.values, dtype=np.float64)
                if not np.any(np.isfinite(source_values) & np.isfinite(depth)):
                    continue
                style = definition.curve_style(mnemonic) or CurveStyle(
                    color=("#06b6d4" if index == 0 else "#8b5cf6"),
                    width=2.0,
                )
                if visible_top is None or visible_bottom is None:
                    visible_values = np.array([], dtype=np.float64)
                    visible_depth = np.array([], dtype=np.float64)
                else:
                    budget = self._lod_point_budget(track.plot.viewport().height())
                    key = self._curve_geometry_key(
                        mnemonic,
                        depth,
                        source_values,
                        visible_top,
                        visible_bottom,
                        budget,
                        False,
                    )
                    visible_values, visible_depth = self._geometry_cache.get_or_build(
                        key, depth, source_values
                    )
                    visible_values = np.where(
                        np.isfinite(visible_values), visible_values, np.nan
                    )
                item = track.plot.plot(
                    visible_values,
                    visible_depth,
                    pen=pg.mkPen(
                        style.color,
                        width=style.width,
                        style={
                            CurveLineStyle.SOLID: Qt.PenStyle.SolidLine,
                            CurveLineStyle.DASH: Qt.PenStyle.DashLine,
                            CurveLineStyle.DOT: Qt.PenStyle.DotLine,
                            CurveLineStyle.DASH_DOT: Qt.PenStyle.DashDotLine,
                        }[style.line_style],
                    ),
                    connect="finite",
                )
                display_name = self._curve_display_name(definition, mnemonic, curve)
                display = definition.curve_display_settings(mnemonic)
                source_unit = (curve.metadata.unit or "%").strip() or "%"
                unit = display.unit_override if display.unit_override is not None else source_unit
                item.setToolTip(
                    f"{display_name} [{mnemonic}]" + (f" · {unit}" if unit else "")
                )
                calc_header_rows.append(
                    (
                        mnemonic,
                        f"{display_name}\n0 … 100 {unit}",
                        style.color,
                        display.header_text_color,
                        display.header_line_color,
                    )
                )
                calc_legend_labels.append(display_name)
                calc_curve_items[mnemonic] = item
            track.set_curve_headers(calc_header_rows)
            return tuple(calc_legend_labels), calc_curve_items, {}, None

        if definition.kind in (
            TrackKind.LITHOLOGY,
            TrackKind.CUTTINGS,
            TrackKind.LBA,
            TrackKind.STRATIGRAPHY,
            TrackKind.INTERPRETATION,
            TrackKind.TEXT,
        ):
            track.plot.hideAxis("bottom")
            track.plot.setXRange(0.0, 1.0, padding=0)
            track.plot.setMouseEnabled(x=False, y=True)
            return (), {}, {}, None

        if is_relative_gas_track(definition.curve_mnemonics):
            return self._populate_relative_gas_track(track, definition, visible_top, visible_bottom)

        track.plot.hideAxis("bottom")
        track.plot.setMouseEnabled(x=False, y=True)
        track.plot.setLogMode(x=False, y=False)
        track.plot.setXRange(0.0, 1.0, padding=0)
        track.plot.getViewBox().setDefaultPadding(0.0)
        legend_labels: list[str] = []
        curve_items: dict[str, pg.PlotDataItem] = {}
        header_rows: list[tuple[str, str, str, str, str | None]] = []
        header_ranges: dict[str, CurveHeaderRangeSpec] = {}
        for index, mnemonic in enumerate(definition.curve_mnemonics):
            curve = self._dataset.curve_by_mnemonic(mnemonic)
            if curve is None:
                continue
            values = np.asarray(curve.values, dtype=float)
            settings = definition.curve_display_settings(mnemonic)
            logarithmic = settings.x_scale is XScale.LOGARITHMIC
            valid = np.isfinite(values) & np.isfinite(depth)
            if logarithmic:
                valid &= values > 0
            if not np.any(valid):
                continue
            resolved_style = definition.curve_style(mnemonic)
            if resolved_style is None:
                resolved_style = CurveStyle(
                    color=professional_curve_color(index),
                    width=1.25,
                )
            screen_color = muted_screen_curve_color(resolved_style.color)
            pen = pg.mkPen(
                screen_color,
                width=screen_curve_width(
                    resolved_style.width, len(definition.curve_mnemonics)
                ),
                style={
                    CurveLineStyle.SOLID: Qt.PenStyle.SolidLine,
                    CurveLineStyle.DASH: Qt.PenStyle.DashLine,
                    CurveLineStyle.DOT: Qt.PenStyle.DotLine,
                    CurveLineStyle.DASH_DOT: Qt.PenStyle.DashDotLine,
                }[resolved_style.line_style],
            )
            minimum, maximum = self._curve_display_range(definition, mnemonic, values)
            point_series = uses_curve_point_presentation(
                (
                    mnemonic,
                    curve.metadata.original_mnemonic,
                    curve.metadata.canonical_mnemonic,
                )
            )
            if visible_top is None or visible_bottom is None:
                visible_values = np.array([], dtype=np.float64)
                visible_depth = np.array([], dtype=np.float64)
            else:
                viewport_height = track.plot.viewport().height()
                budget = (
                    gas_scatter_point_budget(viewport_height)
                    if point_series
                    else self._lod_point_budget(viewport_height)
                )
                key = self._curve_geometry_key(
                    mnemonic,
                    depth,
                    values,
                    visible_top,
                    visible_bottom,
                    budget,
                    logarithmic,
                    point_series=point_series,
                )
                raw_visible, visible_depth = self._geometry_cache.get_or_build(key, depth, values)
                visible_values = self._normalize_curve_values_for_plot(
                    raw_visible, settings.x_scale, minimum, maximum
                )
            display_name = self._curve_display_name(definition, mnemonic, curve)
            source_unit = (curve.metadata.unit or "").strip()
            unit = settings.unit_override if settings.unit_override is not None else source_unit
            scale_marker = self._localizer.text(
                "curve_settings.scale_short.logarithmic"
                if logarithmic
                else "curve_settings.scale_short.linear"
            )
            range_text = f"{minimum:g} … {maximum:g}"
            header_text = f"{display_name}\n{range_text}"
            if unit:
                header_text += f" {unit}"
            header_text += f" · {scale_marker}"
            # The geometry cache already supplies only the visible depth window.
            # Do not pass clipToView at construction time: pyqtgraph 0.14 with
            # PySide6 6.11 may query the temporary PlotWidget before the item is
            # parented to its ViewBox and raise AttributeError(autoRangeEnabled).
            if point_series:
                item = track.plot.plot(
                    visible_values,
                    visible_depth,
                    pen=None,
                    symbol="o",
                    symbolSize=GAS_SCREEN_POINT_SIZE_PX,
                    symbolBrush=pg.mkBrush(screen_color),
                    symbolPen=pg.mkPen(None),
                )
            else:
                item = track.plot.plot(
                    visible_values,
                    visible_depth,
                    pen=pen,
                    connect="finite",
                )
            item.setToolTip(
                f"{display_name} [{mnemonic}]" + (f" · {unit}" if unit else "")
            )
            curve_items[mnemonic] = item
            legend_labels.append(display_name)
            header_rows.append(
                (
                    mnemonic,
                    header_text,
                    resolved_style.color,
                    settings.header_text_color,
                    settings.header_line_color,
                )
            )
            header_ranges[mnemonic] = CurveHeaderRangeSpec(
                minimum=minimum,
                maximum=maximum,
                unit=unit,
                scale=settings.x_scale,
                automatic=settings.automatic_range,
                linear_label=self._localizer.text("curve_settings.scale_short.linear"),
                logarithmic_label=self._localizer.text("curve_settings.scale_short.logarithmic"),
                major_divisions=definition.grid_major_divisions,
                minor_divisions=definition.grid_minor_divisions,
                settings_tooltip=self._localizer.text("curve_settings.title"),
                auto_tooltip=self._localizer.text("curve_settings.auto_range"),
                unit_tooltip=self._localizer.text("curve_settings.unit_override_tooltip"),
                scale_tooltip=self._localizer.text("curve_settings.header_scale_tooltip"),
                apply_range_tooltip=self._localizer.text(
                    "curve_settings.header_apply_range_tooltip"
                ),
                invalid_range_message=self._localizer.text("curve_settings.invalid_range"),
            )
        track.set_curve_headers(header_rows, header_ranges)
        if not curve_items:
            track.title.setText(
                self._localizer.text(
                    "tablet.no_numeric_data",
                    title=self._localized_track_title(definition),
                )
            )
            depth_bounds = self._depth_bounds()
            center_depth = sum(depth_bounds) / 2.0 if depth_bounds is not None else 0.0
            track.set_no_numeric_message(
                self._localizer.text("tablet.no_numeric_data_short"),
                0.5,
                center_depth,
            )
        return tuple(legend_labels), curve_items, {}, None

    def _populate_relative_gas_track(
        self,
        track: TabletTrackWidget,
        definition: TrackDefinition,
        visible_top: float | None,
        visible_bottom: float | None,
    ) -> tuple[
        tuple[str, ...],
        dict[str, pg.PlotDataItem],
        dict[str, pg.FillBetweenItem],
        pg.PlotDataItem | None,
    ]:
        """Render C1_REL…C5_REL as a cumulative 0–100% composition fill.

        Each component occupies the horizontal band between two cumulative
        boundaries. Missing rows remain gaps; measured values are normalized to
        100% defensively so vendor relative curves can be displayed consistently.
        """

        assert self._dataset is not None
        track.plot.hideAxis("bottom")
        track.plot.setMouseEnabled(x=False, y=True)
        track.plot.setLogMode(x=False, y=False)
        track.plot.setXRange(0.0, 100.0, padding=0)
        track.plot.getViewBox().setDefaultPadding(0.0)

        available: dict[str, np.ndarray] = {}
        styles: dict[str, CurveStyle] = {}
        header_rows: list[tuple[str, str, str, str, str | None]] = []
        legend_labels: list[str] = []
        for index, mnemonic in enumerate(definition.curve_mnemonics):
            curve = self._dataset.curve_by_mnemonic(mnemonic)
            if curve is None:
                continue
            values = np.asarray(curve.values, dtype=np.float64)
            if not np.any(np.isfinite(values)):
                continue
            style = definition.curve_style(mnemonic) or CurveStyle(
                color=professional_curve_color(index),
                width=1.10,
            )
            available[mnemonic] = values
            styles[mnemonic] = style
            display_name = self._curve_display_name(definition, mnemonic, curve)
            settings = definition.curve_display_settings(mnemonic)
            header_rows.append(
                (
                    mnemonic,
                    f"{display_name}\n0 … 100 % · Σ=100%",
                    style.color,
                    settings.header_text_color,
                    settings.header_line_color,
                )
            )
            legend_labels.append(display_name)

        if not available:
            track.set_curve_headers([])
            track.title.setText(
                self._localizer.text(
                    "tablet.no_numeric_data",
                    title=self._localized_track_title(definition),
                )
            )
            bounds = self._depth_bounds()
            track.set_no_numeric_message(
                self._localizer.text("tablet.no_numeric_data_short"),
                50.0,
                sum(bounds) / 2.0 if bounds is not None else 0.0,
            )
            return (), {}, {}, None

        depth = self._axis_values()
        if visible_top is None or visible_bottom is None:
            stack = build_relative_gas_stack(depth, available, 0.0, -1.0, max_points=2)
        else:
            stack = build_relative_gas_stack(
                depth,
                available,
                visible_top,
                visible_bottom,
                max_points=self._lod_point_budget(track.plot.viewport().height()),
            )

        baseline = pg.PlotDataItem(
            stack.baseline,
            stack.depth,
            pen=None,
            connect="finite",
        )
        baseline.setZValue(-20)
        track.plot.addItem(baseline)

        curve_items: dict[str, pg.PlotDataItem] = {}
        fill_items: dict[str, pg.FillBetweenItem] = {}
        lower_curve: pg.PlotDataItem = baseline
        band_by_name = {band.mnemonic: band for band in stack.bands}
        for mnemonic in available:
            band = band_by_name[mnemonic]
            style = styles[mnemonic]
            screen_color = muted_screen_curve_color(style.color)
            upper_curve = pg.PlotDataItem(
                band.upper,
                stack.depth,
                pen=pg.mkPen(
                    screen_color,
                    width=screen_curve_width(style.width, len(available)),
                ),
                connect="finite",
            )
            upper_curve.setZValue(2)
            track.plot.addItem(upper_curve)
            color = pg.mkColor(screen_color)
            color.setAlpha(92)
            fill = pg.FillBetweenItem(lower_curve, upper_curve, brush=pg.mkBrush(color), pen=None)
            fill.setZValue(-10)
            curve = self._dataset.curve_by_mnemonic(mnemonic)
            display_name = (
                self._curve_display_name(definition, mnemonic, curve)
                if curve is not None
                else mnemonic
            )
            tooltip = f"{display_name} [{mnemonic}] · %"
            upper_curve.setToolTip(tooltip)
            fill.setToolTip(tooltip)
            track.plot.addItem(fill)
            curve_items[mnemonic] = upper_curve
            fill_items[mnemonic] = fill
            lower_curve = upper_curve

        track.set_curve_headers(header_rows)
        return tuple(legend_labels), curve_items, fill_items, baseline

    def _curve_display_name(
        self, definition: TrackDefinition, mnemonic: str, curve: CurveData
    ) -> str:
        metadata = curve.metadata
        configured = definition.curve_display_settings(mnemonic).display_name
        if self._layout_model.localize_factory_labels:
            configured = localized_factory_label(
                configured,
                self._localizer.language,
            )
        return localized_curve_name(
            metadata.original_mnemonic or mnemonic,
            description=metadata.description or "",
            unit=metadata.unit or "",
            language=self._localizer.language,
            configured=configured,
        )

    def _localized_track_title(self, definition: TrackDefinition) -> str:
        standard = {
            TrackKind.DEPTH: "tablet.track.depth",
            TrackKind.GAS: "tablet.track.gas",
            TrackKind.LITHOLOGY: "tablet.track.lithology",
            TrackKind.CUTTINGS: "tablet.track.cuttings",
            TrackKind.CALCIMETRY: "tablet.track.calcimetry",
            TrackKind.LBA: "tablet.track.lba",
            TrackKind.STRATIGRAPHY: "tablet.track.stratigraphy",
            TrackKind.INTERPRETATION: "tablet.track.interpretation",
            TrackKind.TEXT: "tablet.track.description",
        }
        key = standard.get(definition.kind)
        if self._layout_model.localize_factory_labels:
            localized_title = localized_factory_label(
                definition.title,
                self._localizer.language,
            )
            # Factory captions are translated through their RU/KK/EN aliases,
            # while an unknown caption is a deliberate user rename and must be
            # displayed exactly as it was entered.
            if localized_title.strip():
                return localized_title
            if key is not None:
                return self._localizer.text(key)

        if definition.kind in {TrackKind.CURVE, TrackKind.DEXP} and definition.curve_mnemonics:
            generated = " / ".join(definition.curve_mnemonics)
            if len(definition.curve_mnemonics) == 1:
                mnemonic = definition.curve_mnemonics[0]
                if (
                    definition.title.strip().casefold() == mnemonic.casefold()
                    and self._dataset is not None
                ):
                    curve = self._dataset.curve_by_mnemonic(mnemonic)
                    if curve is not None:
                        display = self._curve_display_name(definition, mnemonic, curve).strip()
                        if display and display.casefold() != mnemonic.casefold():
                            return f"{display} [{mnemonic}]"
            if definition.title.strip() == generated or len(definition.title.strip()) > 64:
                return self._localizer.text(
                    "tablet.track.parameters_count", count=len(definition.curve_mnemonics)
                )
        return definition.title

    def _curve_display_range(
        self, definition: TrackDefinition, mnemonic: str, values: np.ndarray
    ) -> tuple[float, float]:
        settings = definition.curve_display_settings(mnemonic)
        if settings.x_min is not None and settings.x_max is not None:
            return float(settings.x_min), float(settings.x_max)
        return automatic_curve_range(values, settings.x_scale)

    @staticmethod
    def _normalize_curve_values(
        values: np.ndarray, scale: XScale, minimum: float, maximum: float
    ) -> np.ndarray:
        return normalize_curve_values(values, scale, minimum, maximum)

    @staticmethod
    def _normalize_curve_values_for_plot(
        values: np.ndarray, scale: XScale, minimum: float, maximum: float
    ) -> np.ndarray:
        return normalize_curve_values_for_plot(values, scale, minimum, maximum)

    def _automatic_track_x_range(
        self, definition: TrackDefinition, logarithmic: bool
    ) -> tuple[float, float] | None:
        if self._dataset is None:
            return None
        values: list[np.ndarray] = []
        for mnemonic in definition.curve_mnemonics:
            curve = self._dataset.curve_by_mnemonic(mnemonic)
            if curve is None:
                continue
            finite = np.asarray(curve.values, dtype=float)
            finite = finite[np.isfinite(finite)]
            if logarithmic:
                finite = finite[finite > 0]
            if finite.size:
                values.append(finite)
        if not values:
            return None
        combined = np.concatenate(values)
        if combined.size >= 10:
            minimum, maximum = (float(value) for value in np.nanpercentile(combined, [1.0, 99.0]))
        else:
            minimum, maximum = float(np.min(combined)), float(np.max(combined))
        if logarithmic:
            minimum = float(np.log10(max(minimum, float(np.min(combined)))))
            maximum = float(np.log10(maximum))
        if not np.isfinite(minimum) or not np.isfinite(maximum):
            return None
        if minimum == maximum:
            padding = max(abs(minimum) * 0.05, 0.1)
        else:
            padding = (maximum - minimum) * 0.04
        return minimum - padding, maximum + padding

    def _localized_lithotype_name(
        self, lithotype: CatalogLithotype | None, fallback: str
    ) -> str:
        return localized_lithotype_name(
            lithotype,
            self._localizer.language,
            fallback,
        )

    def _localized_rock_text(self, value: str) -> str:
        return localized_rock_text(
            value,
            self._lithotype_catalog.values(),
            self._localizer.language,
        )

    def _populate_lithology(
        self, track: TabletTrackWidget, definition: TrackDefinition
    ) -> dict[str, pg.BarGraphItem]:
        if definition.kind is not TrackKind.LITHOLOGY:
            return {}
        rendered: dict[str, pg.BarGraphItem] = {}
        for interval in self._loaded_lithology():
            lithotype = self._lithotype_catalog.get(interval.lithotype_id)
            color = lithotype.color if lithotype is not None else "#b0b0b0"
            pattern = lithotype.pattern_key if lithotype is not None else "solid"
            axis_top, axis_bottom = self._depth_interval_to_axis(
                interval.top_depth, interval.bottom_depth
            )
            item = DeviceTiledRectItem(
                QRectF(
                    0.0,
                    axis_top,
                    1.0,
                    max(axis_bottom - axis_top, np.finfo(float).eps),
                ),
                lithology_brush(color, pattern),
                pg.mkPen("#303030", width=0.7),
            )
            track.plot.addItem(item)
            rendered[interval.interval_id] = item
        return rendered

    def _populate_stratigraphy(
        self, track: TabletTrackWidget, definition: TrackDefinition
    ) -> dict[str, tuple[object, ...]]:
        if definition.kind is not TrackKind.STRATIGRAPHY:
            return {}
        ranks = sorted(
            {item.rank or "" for item in self._stratigraphy}, key=stratigraphy_rank_order
        )
        lane_by_rank = {rank: index for index, rank in enumerate(ranks)}
        track.plot.hideAxis("bottom")
        track.plot.setXRange(0.0, float(max(1, len(ranks))), padding=0)
        track.plot.setMouseEnabled(x=False, y=True)
        rendered: dict[str, tuple[object, ...]] = {}
        for interval in self._loaded_stratigraphy():
            lane = lane_by_rank[interval.rank or ""]
            color = interval.color if pg.mkColor(interval.color).isValid() else "#dbeafe"
            axis_top, axis_bottom = self._depth_interval_to_axis(
                interval.top_depth, interval.bottom_depth
            )
            bar = pg.BarGraphItem(
                x=[lane + 0.5],
                y=[(axis_top + axis_bottom) / 2.0],
                width=0.94,
                height=max(axis_bottom - axis_top, np.finfo(float).eps),
                brush=pg.mkBrush(color),
                pen=pg.mkPen("#334155", width=0.7),
            )
            track.plot.addItem(bar)
            interval_name = localized_text(
                interval.name_i18n,
                self._localizer.language,
                legacy=interval.name,
            )
            label_text = "\n".join(value for value in (interval.code, interval_name) if value)
            label = pg.TextItem(
                label_text,
                color="#ffffff" if QColor(color).lightness() < 110 else "#0f172a",
                anchor=stratigraphy_text_anchor(interval.text_orientation, interval.text_position),
                angle=pyqtgraph_angle_from_qt(stratigraphy_text_angle(interval.text_orientation)),
            )
            label.setZValue(10)
            label.textItem.document().setDocumentMargin(1.0)
            # Keep the original full label in the tooltip even when a narrow
            # lane can display only its code at the current zoom level.
            label_position = stratigraphy_text_position_fraction(interval.text_position)
            label.setPos(
                lane + 0.5,
                axis_top + (axis_bottom - axis_top) * label_position,
            )
            description = localized_text(
                interval.description_i18n, self._localizer.language, legacy=interval.description,
            )
            label.setToolTip(
                f"{interval.top_depth:g}–{interval.bottom_depth:g} m\n{label_text}"
                + (f"\n{description}" if description else "")
            )
            bar.setToolTip(label.toolTip())
            track.plot.addItem(label)
            rendered[interval.interval_id] = (bar, label)
        return rendered

    def _populate_interpretation(
        self, track: TabletTrackWidget, definition: TrackDefinition
    ) -> tuple[dict[str, tuple[object, ...]], dict[str, int]]:
        if definition.kind is not TrackKind.INTERPRETATION:
            return {}, {}
        has_descriptions = any(
            localized_text(
                sample.description_i18n,
                self._localizer.language,
                legacy=sample.description,
            ).strip()
            for sample in self._cuttings
        )
        interpretation = self._current_interpretation()
        track.plot.hideAxis("bottom")
        track.plot.setMouseEnabled(x=False, y=True)
        localized_title = self._localized_track_title(definition)
        if interpretation is None:
            track.title.setText(localized_title)
            track.plot.setXRange(0.0, 1.0, padding=0)
            return {}, {}
        track.title.setText(
            localized_title
            if has_descriptions
            else f"{localized_title}: {interpretation.name}"
        )
        interval_types = sorted(
            {item.interval_type for item in interpretation.intervals}, key=str.casefold
        )
        lane_by_type = {name: index for index, name in enumerate(interval_types)}
        track.plot.setXRange(0.0, float(max(1, len(interval_types))), padding=0)
        rendered: dict[str, tuple[object, ...]] = {}
        lane_by_interval: dict[str, int] = {}
        for interval in sorted(
            interpretation.intervals,
            key=lambda item: (item.top_depth, item.bottom_depth, item.interval_type.casefold()),
        ):
            lane = lane_by_type[interval.interval_type]
            color = interval.color if pg.mkColor(interval.color).isValid() else "#fde68a"
            axis_top, axis_bottom = self._depth_interval_to_axis(
                interval.top_depth, interval.bottom_depth
            )
            bar = pg.BarGraphItem(
                x=[lane + 0.5],
                y=[(axis_top + axis_bottom) / 2.0],
                width=0.94,
                height=max(axis_bottom - axis_top, np.finfo(float).eps),
                brush=pg.mkBrush(color),
                pen=pg.mkPen("#475569", width=0.8),
            )
            track.plot.addItem(bar)
            label_text = f"{interval.interval_type}\n{interval.label}"
            label = pg.TextItem(label_text, color="#0f172a", anchor=(0.5, 0.5))
            label.setPos(lane + 0.5, (axis_top + axis_bottom) / 2.0)
            label.setToolTip(
                f"{interval.top_depth:g}–{interval.bottom_depth:g} m\n"
                f"{interval.interval_type}: {interval.label}"
                + (f"\n{interval.comment}" if interval.comment else "")
            )
            track.plot.addItem(label)
            rendered[interval.interval_id] = (bar, label)
            lane_by_interval[interval.interval_id] = lane
        return rendered, lane_by_interval

    def hit_test_interpretation(self, track_id: str, x_value: float, depth: float) -> str | None:
        rendered = self._rendered.get(track_id)
        interpretation = self._current_interpretation()
        if (
            rendered is None
            or rendered.definition.kind is not TrackKind.INTERPRETATION
            or interpretation is None
        ):
            return None
        lane = int(np.floor(float(x_value)))
        model_depth = self._axis_to_depth_value(depth)
        candidates = [
            item
            for item in interpretation.intervals
            if (rendered.interpretation_lanes or {}).get(item.interval_id) == lane
            and item.top_depth <= model_depth <= item.bottom_depth
        ]
        if not candidates:
            return None
        return min(
            candidates,
            key=lambda item: (item.bottom_depth - item.top_depth, item.top_depth, item.interval_id),
        ).interval_id

    def begin_interval_drag(self, track_id: str, x_value: float, depth: float) -> bool:
        rendered = self._rendered.get(track_id)
        interpretation = self._current_interpretation()
        if (
            rendered is None
            or rendered.definition.kind is not TrackKind.INTERPRETATION
            or rendered.plot is None
            or interpretation is None
            or self._interval_edit_mode is IntervalEditMode.SELECT
        ):
            return False
        snapped = self._snap_depth(self._axis_to_depth_value(depth))
        lane_types = self._interpretation_lane_types(interpretation)
        lane = max(0, int(np.floor(float(x_value))))
        if lane_types:
            lane = min(lane, len(lane_types) - 1)
            interval_type = lane_types[lane]
        else:
            lane = 0
            interval_type = self._interval_creation_type

        if self._interval_edit_mode is IntervalEditMode.CREATE:
            self._interval_editing.begin_gesture(
                _IntervalGesture(
                    track_id=track_id,
                    interpretation_id=interpretation.interpretation_id,
                    mode=IntervalEditMode.CREATE,
                    lane=lane,
                    interval_type=interval_type,
                    start_depth=snapped,
                    current_depth=snapped,
                )
            )
            self._update_interval_preview()
            return True

        tolerance = self._resize_tolerance(rendered)
        interval = self._interval_for_resize(rendered, lane, snapped, tolerance)
        if interval is None:
            interval_id = self.hit_test_interpretation(track_id, x_value, snapped)
            if interval_id is not None:
                self.set_selected_interval(
                    interpretation.interpretation_id, interval_id, emit_signal=True
                )
            return False
        edge = choose_resize_edge(interval, snapped, tolerance=tolerance)
        if edge is None:
            return False
        self.set_selected_interval(
            interpretation.interpretation_id, interval.interval_id, emit_signal=True
        )
        self._interval_editing.begin_gesture(
            _IntervalGesture(
                track_id=track_id,
                interpretation_id=interpretation.interpretation_id,
                mode=IntervalEditMode.RESIZE,
                lane=lane,
                interval_type=interval.interval_type,
                start_depth=snapped,
                current_depth=snapped,
                interval_id=interval.interval_id,
                edge=edge,
                original_top=interval.top_depth,
                original_bottom=interval.bottom_depth,
            )
        )
        self._update_interval_preview()
        return True

    def update_interval_drag(self, depth: float) -> bool:
        if self._interval_gesture is None:
            return False
        self._interval_editing.update_current_depth(
            self._snap_depth(self._axis_to_depth_value(depth))
        )
        self._update_interval_preview()
        return True

    def finish_interval_drag(self, depth: float) -> bool:
        gesture = self._interval_gesture
        if gesture is None:
            return False
        self._interval_editing.update_current_depth(
            self._snap_depth(self._axis_to_depth_value(depth))
        )
        result = self._gesture_result()
        self.cancel_interval_interaction(emit_signal=False)
        if result is None:
            return False
        if gesture.mode is IntervalEditMode.CREATE:
            self.interval_create_requested.emit(
                gesture.interpretation_id,
                result.top_depth,
                result.bottom_depth,
                gesture.interval_type,
            )
            return True
        if gesture.interval_id is None:
            return False
        self.interval_resize_requested.emit(
            gesture.interpretation_id,
            gesture.interval_id,
            result.top_depth,
            result.bottom_depth,
        )
        return True

    def cancel_interval_interaction(self, *, emit_signal: bool = True) -> None:
        gesture = self._interval_gesture
        if gesture is not None:
            rendered = self._rendered.get(gesture.track_id)
            if rendered is not None and rendered.plot is not None:
                preview = rendered.interpretation_preview
                if preview is not None:
                    self._overlay_layers.unregister(
                        OverlayLayerKind.PREVIEW, rendered.definition.track_id, preview
                    )
                    rendered.plot.removeItem(preview)
                rendered.interpretation_preview = None
        self._interval_editing.cancel_gesture()
        if gesture is not None and emit_signal:
            self.interval_interaction_cancelled.emit()

    def _handle_interpretation_mouse_event(
        self, rendered: RenderedTrack, event: QMouseEvent
    ) -> bool:
        if rendered.plot is None:
            return False
        event_type = event.type()
        if self._interval_edit_mode is IntervalEditMode.SELECT:
            if (
                event_type == QEvent.Type.MouseButtonDblClick
                and event.button() == Qt.MouseButton.LeftButton
            ):
                point = self._mouse_event_view_point(rendered, event)
                sample = self.editable_sample_at_depth(
                    self._axis_to_depth_value(float(point.y())),
                    TrackKind.INTERPRETATION,
                )
                if sample is not None:
                    self.description_edit_requested.emit(sample.sample_id)
                    return True
            if (
                event_type == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton
                and bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            ):
                point = self._mouse_event_view_point(rendered, event)
                return self.begin_sample_drag(
                    rendered.definition.track_id, float(point.y())
                )
            if event_type == QEvent.Type.MouseMove and self._sample_gesture is not None:
                point = self._mouse_event_view_point(rendered, event)
                return self.update_sample_drag(float(point.y()))
            if (
                event_type == QEvent.Type.MouseButtonRelease
                and event.button() == Qt.MouseButton.LeftButton
                and self._sample_gesture is not None
            ):
                point = self._mouse_event_view_point(rendered, event)
                return self.finish_sample_drag(float(point.y()))
            return False
        if event_type == QEvent.Type.MouseButtonPress:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            point = self._mouse_event_view_point(rendered, event)
            return self.begin_interval_drag(
                rendered.definition.track_id, float(point.x()), float(point.y())
            )
        if event_type == QEvent.Type.MouseMove and self._interval_gesture is not None:
            point = self._mouse_event_view_point(rendered, event)
            return self.update_interval_drag(float(point.y()))
        if event_type == QEvent.Type.MouseButtonRelease and self._interval_gesture is not None:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            point = self._mouse_event_view_point(rendered, event)
            return self.finish_interval_drag(float(point.y()))
        return False

    @staticmethod
    def _mouse_event_view_point(rendered: RenderedTrack, event: QMouseEvent) -> QPointF:
        assert rendered.plot is not None
        plot_position = rendered.plot.mapFromGlobal(event.globalPosition().toPoint())
        scene_position = rendered.plot.mapToScene(plot_position)
        return rendered.plot.getViewBox().mapSceneToView(scene_position)

    def _snap_depth(self, depth: float) -> float:
        if self._dataset is None:
            return float(depth)
        return snap_depth_to_samples(float(depth), self._dataset.depth)

    def _minimum_depth_span(self) -> float:
        if self._dataset is None:
            return 0.0
        values = np.asarray(self._dataset.depth, dtype=float)
        values = np.unique(values[np.isfinite(values)])
        if values.size < 2:
            return 0.0
        differences = np.diff(values)
        positive = differences[differences > 0]
        return float(np.min(positive)) * 0.25 if positive.size else 0.0

    def _gesture_result(self) -> IntervalDragResult | None:
        gesture = self._interval_gesture
        if gesture is None:
            return None
        minimum_span = self._minimum_depth_span()
        if gesture.mode is IntervalEditMode.CREATE:
            return normalize_drag_range(
                gesture.start_depth,
                gesture.current_depth,
                minimum_span=minimum_span,
            )
        interpretation = self._current_interpretation()
        if interpretation is None or gesture.interval_id is None or gesture.edge is None:
            return None
        interval = next(
            (item for item in interpretation.intervals if item.interval_id == gesture.interval_id),
            None,
        )
        if interval is None:
            return None
        return resize_interval_range(
            interval,
            gesture.edge,
            gesture.current_depth,
            minimum_span=minimum_span,
        )

    def _update_interval_preview(self) -> None:
        gesture = self._interval_gesture
        if gesture is None:
            return
        rendered = self._rendered.get(gesture.track_id)
        result = self._gesture_result()
        if rendered is None or rendered.plot is None:
            return
        if result is None:
            top = bottom = gesture.current_depth
        else:
            top, bottom = result.top_depth, result.bottom_depth
        axis_top, axis_bottom = self._depth_interval_to_axis(top, bottom)
        height = max(axis_bottom - axis_top, np.finfo(float).eps)
        middle = (axis_top + axis_bottom) / 2.0
        options = dict(
            x=[gesture.lane + 0.5],
            y=[middle],
            width=0.94,
            height=height,
            brush=pg.mkBrush(37, 99, 235, 75),
            pen=pg.mkPen("#2563eb", width=2.0, style=Qt.PenStyle.DashLine),
        )
        if rendered.interpretation_preview is None:
            preview = pg.BarGraphItem(**options)
            rendered.plot.addItem(preview)
            rendered.interpretation_preview = preview
            self._overlay_layers.register(
                OverlayLayerKind.PREVIEW, rendered.definition.track_id, preview
            )
        else:
            rendered.interpretation_preview.setOpts(**options)

    @staticmethod
    def _interpretation_lane_types(
        interpretation: WellInterpretation,
    ) -> list[str]:
        return sorted({item.interval_type for item in interpretation.intervals}, key=str.casefold)

    def _resize_tolerance(self, rendered: RenderedTrack) -> float:
        if rendered.plot is None:
            return 0.0
        y_range = rendered.plot.getViewBox().viewRange()[1]
        axis_span = abs(float(y_range[1]) - float(y_range[0]))
        height = max(1, rendered.plot.viewport().height())
        axis_tolerance = axis_span * 8.0 / height
        center = sum(map(float, y_range)) / 2.0
        depth_tolerance = abs(
            self._axis_to_depth_value(center + axis_tolerance) - self._axis_to_depth_value(center)
        )
        return max(depth_tolerance, self._minimum_depth_span())

    def _interval_for_resize(
        self, rendered: RenderedTrack, lane: int, depth: float, tolerance: float
    ):
        interpretation = self._current_interpretation()
        if interpretation is None:
            return None
        candidates = [
            item
            for item in interpretation.intervals
            if (rendered.interpretation_lanes or {}).get(item.interval_id) == lane
            and item.top_depth - tolerance <= depth <= item.bottom_depth + tolerance
            and choose_resize_edge(item, depth, tolerance=tolerance) is not None
        ]
        if not candidates:
            return None
        return min(
            candidates,
            key=lambda item: min(abs(depth - item.top_depth), abs(depth - item.bottom_depth)),
        )

    def _interpretation_plot_clicked(self, rendered: RenderedTrack, event: object) -> None:
        if self._interval_edit_mode is not IntervalEditMode.SELECT or rendered.plot is None:
            return
        button = getattr(event, "button", lambda: Qt.MouseButton.LeftButton)()
        if button != Qt.MouseButton.LeftButton:
            return
        scene_position = event.scenePos()  # type: ignore[attr-defined]
        if not rendered.plot.sceneBoundingRect().contains(scene_position):
            return
        point = rendered.plot.getViewBox().mapSceneToView(scene_position)
        interval_id = self.hit_test_interpretation(
            rendered.definition.track_id, float(point.x()), float(point.y())
        )
        interpretation = self._current_interpretation()
        if interval_id is None or interpretation is None:
            self.clear_interval_selection(emit_signal=True)
            return
        self.set_selected_interval(interpretation.interpretation_id, interval_id, emit_signal=True)

    def _apply_interpretation_selection_style(self) -> None:
        self._overlay_layers.mark_dirty(OverlayLayerKind.SELECTION)
        interpretation = self._current_interpretation()
        selected = None
        if interpretation is not None and self._selected_interval_id is not None:
            selected = next(
                (
                    item
                    for item in interpretation.intervals
                    if item.interval_id == self._selected_interval_id
                ),
                None,
            )
        for rendered in self._rendered.values():
            for interval_id, items in (rendered.interpretation_items or {}).items():
                if not items or not isinstance(items[0], pg.BarGraphItem):
                    continue
                is_selected = interval_id == self._selected_interval_id
                items[0].setOpts(
                    pen=pg.mkPen(
                        "#111827" if is_selected else "#475569",
                        width=3.0 if is_selected else 0.8,
                    )
                )
                if len(items) > 1 and isinstance(items[1], pg.TextItem):
                    items[1].setColor("#000000" if is_selected else "#0f172a")
            if rendered.selection_highlight is not None and rendered.plot is not None:
                self._overlay_layers.unregister(
                    OverlayLayerKind.SELECTION,
                    rendered.definition.track_id,
                    rendered.selection_highlight,
                )
                rendered.plot.removeItem(rendered.selection_highlight)
                rendered.selection_highlight = None
            if (
                selected is None
                or rendered.plot is None
                or rendered.definition.kind is not TrackKind.INTERPRETATION
            ):
                continue
            lane = (rendered.interpretation_lanes or {}).get(selected.interval_id)
            if lane is None:
                continue
            axis_top, axis_bottom = self._depth_interval_to_axis(
                selected.top_depth, selected.bottom_depth
            )
            highlight = pg.BarGraphItem(
                x=[lane + 0.5],
                y=[(axis_top + axis_bottom) / 2.0],
                width=0.94,
                height=max(axis_bottom - axis_top, np.finfo(float).eps),
                brush=pg.mkBrush(0, 0, 0, 0),
                pen=pg.mkPen("#111827", width=3.0),
            )
            rendered.plot.addItem(highlight)
            rendered.selection_highlight = highlight
            self._overlay_layers.register(
                OverlayLayerKind.SELECTION, rendered.definition.track_id, highlight
            )
        self._overlay_layers.consume_dirty(OverlayLayerKind.SELECTION)

    def show_overlay_tooltip(
        self, track_id: str, x_value: float, axis_value: float, text: str
    ) -> bool:
        rendered = self._rendered.get(track_id)
        if rendered is None or rendered.plot is None:
            return False
        item = self._tooltip_items.get(track_id)
        if item is None:
            item = pg.TextItem("", color="#0f172a", fill=pg.mkBrush(255, 255, 255, 225))
            rendered.plot.addItem(item)
            self._tooltip_items[track_id] = item
            self._overlay_layers.register(OverlayLayerKind.TOOLTIP, track_id, item)
        item.setText(str(text))
        item.setPos(float(x_value), float(axis_value))
        item.setVisible(True)
        self._overlay_layers.mark_dirty(OverlayLayerKind.TOOLTIP)
        self._overlay_layers.consume_dirty(OverlayLayerKind.TOOLTIP)
        return True

    def clear_overlay_tooltip(self, track_id: str | None = None) -> int:
        target_ids = tuple(self._tooltip_items) if track_id is None else (track_id,)
        cleared = 0
        for current_id in target_ids:
            item = self._tooltip_items.get(current_id)
            if item is not None and item.isVisible():
                item.setVisible(False)
                cleared += 1
        if cleared:
            self._overlay_layers.mark_dirty(OverlayLayerKind.TOOLTIP)
            self._overlay_layers.consume_dirty(OverlayLayerKind.TOOLTIP)
        return cleared

    def show_rubber_band(
        self, track_id: str, x_left: float, x_right: float, axis_top: float, axis_bottom: float
    ) -> bool:
        rendered = self._rendered.get(track_id)
        if rendered is None or rendered.plot is None:
            return False
        left, right = sorted((float(x_left), float(x_right)))
        top, bottom = sorted((float(axis_top), float(axis_bottom)))
        options = dict(
            x=[(left + right) / 2.0],
            y=[(top + bottom) / 2.0],
            width=max(right - left, np.finfo(float).eps),
            height=max(bottom - top, np.finfo(float).eps),
            brush=pg.mkBrush(59, 130, 246, 35),
            pen=pg.mkPen("#3b82f6", width=1.5, style=Qt.PenStyle.DashLine),
        )
        item = self._rubber_band_items.get(track_id)
        if item is None:
            item = pg.BarGraphItem(**options)
            rendered.plot.addItem(item)
            self._rubber_band_items[track_id] = item
            self._overlay_layers.register(OverlayLayerKind.RUBBER_BAND, track_id, item)
        else:
            item.setOpts(**options)
            item.setVisible(True)
        self._overlay_layers.mark_dirty(OverlayLayerKind.RUBBER_BAND)
        self._overlay_layers.consume_dirty(OverlayLayerKind.RUBBER_BAND)
        return True

    def clear_rubber_band(self, track_id: str | None = None) -> int:
        target_ids = tuple(self._rubber_band_items) if track_id is None else (track_id,)
        cleared = 0
        for current_id in target_ids:
            item = self._rubber_band_items.get(current_id)
            if item is not None and item.isVisible():
                item.setVisible(False)
                cleared += 1
        if cleared:
            self._overlay_layers.mark_dirty(OverlayLayerKind.RUBBER_BAND)
            self._overlay_layers.consume_dirty(OverlayLayerKind.RUBBER_BAND)
        return cleared

    def _populate_cuttings(
        self, track: TabletTrackWidget, definition: TrackDefinition
    ) -> dict[str, tuple[pg.BarGraphItem, ...]]:
        if definition.kind is not TrackKind.CUTTINGS:
            return {}
        track.plot.hideAxis("bottom")
        track.plot.setXRange(0.0, 100.0, padding=0)
        track.plot.setMouseEnabled(x=False, y=True)
        rendered: dict[str, tuple[pg.BarGraphItem, ...]] = {}
        for sample in self._loaded_cuttings():
            left = 0.0
            axis_top, axis_bottom = self._depth_interval_to_axis(
                sample.top_depth, sample.bottom_depth
            )
            items: list[pg.BarGraphItem] = []
            for component in sample.components:
                lithotype = self._lithotype_catalog.get(component.lithotype_id)
                color = lithotype.color if lithotype is not None else "#b0b0b0"
                pattern = lithotype.pattern_key if lithotype is not None else "solid"
                width = float(component.percentage)
                item = DeviceTiledRectItem(
                    QRectF(
                        left,
                        axis_top,
                        width,
                        max(axis_bottom - axis_top, np.finfo(float).eps),
                    ),
                    lithology_brush(color, pattern),
                    pg.mkPen("#303030", width=0.7),
                )
                track.plot.addItem(item)
                items.append(item)
                left += width
            rendered[sample.sample_id] = tuple(items)
        return rendered

    def _populate_sample_analysis(
        self,
        track: TabletTrackWidget,
        definition: TrackDefinition,
        *,
        initialize_track: bool = True,
    ) -> dict[str, tuple[object, ...]]:
        """Render discrete calcimetry and LBA samples as interval observations.

        These laboratory results are not continuous LAS curves.  They belong to
        cuttings sample intervals, therefore they are drawn as bounded sample
        blocks and symbols and are never interpolated between neighbouring
        samples.
        """
        if definition.kind not in {TrackKind.CALCIMETRY, TrackKind.LBA}:
            return {}

        track.plot.hideAxis("bottom")
        if definition.kind is TrackKind.CALCIMETRY:
            track.plot.setXRange(0.0, 100.0, padding=0)
            has_calcite, has_dolomite, has_total_anywhere = self._calcimetry_presence
            has_total = (
                definition.calcimetry_show_total is not False
                and has_total_anywhere
            )
            if has_calcite or has_dolomite or has_total:
                headers: list[tuple[str, str, str, str, str | None]] = []
                if has_calcite:
                    headers.append(
                        (
                            "__calcite__",
                            self._localizer.text("tablet.calcimetry_header_calcite"),
                            "#06b6d4",
                            "#0f172a",
                            None,
                        )
                    )
                if has_dolomite:
                    headers.append(
                        (
                            "__dolomite__",
                            self._localizer.text("tablet.calcimetry_header_dolomite"),
                            "#8b5cf6",
                            "#0f172a",
                            None,
                        )
                    )
                if has_total:
                    headers.append(
                        (
                            "__total_carbonate__",
                            self._localizer.text("tablet.calcimetry_header_total"),
                            "#14b8a6",
                            "#0f172a",
                            None,
                        )
                    )
                headers.append(
                    (
                        "__residue__",
                        self._localizer.text("tablet.calcimetry_header_residue"),
                        "#94a3b8",
                        "#0f172a",
                        None,
                    )
                )
                if initialize_track:
                    track.set_curve_headers(headers)
                    for key, name in (
                        ("__calcite__", "tablet.calcimetry_calcite"),
                        ("__dolomite__", "tablet.calcimetry_dolomite"),
                        ("__total_carbonate__", "tablet.calcimetry_total"),
                        ("__residue__", "tablet.calcimetry_residue"),
                    ):
                        header = track._curve_header_labels.get(key)
                        if header is not None:
                            header.setToolTip(
                                self._localizer.text(name) + " · 0–100 %"
                            )
        else:
            # GeoData-style LBA track: three synchronized subcolumns for
            # score, fluorescence color and bitumoid type.  This is a
            # discrete laboratory observation, not a continuous curve.
            track.plot.setXRange(0.0, 3.0, padding=0)
            if initialize_track:
                track.set_curve_headers(
                    [
                        (
                            "__lba_legend__",
                            self._localizer.text("tablet.lba_columns"),
                            "#f97316",
                            "#0f172a",
                            None,
                        )
                    ]
                )
                for divider in (1.0, 2.0):
                    track.plot.addItem(
                        pg.InfiniteLine(
                            pos=divider,
                            angle=90,
                            movable=False,
                            pen=pg.mkPen("#94a3b8", width=0.8),
                        )
                    )
        track.plot.setMouseEnabled(x=False, y=True)

        rendered: dict[str, tuple[object, ...]] = {}
        for sample in self._loaded_cuttings():
            axis_top, axis_bottom = self._depth_interval_to_axis(
                sample.top_depth, sample.bottom_depth
            )
            center = (axis_top + axis_bottom) / 2.0
            height = max(axis_bottom - axis_top, np.finfo(float).eps)
            items: list[object] = []

            if definition.kind is TrackKind.CALCIMETRY:
                if (
                    sample.calcite_percent is None
                    and sample.dolomite_percent is None
                    and (
                        sample.total_carbonate_percent is None
                        or definition.calcimetry_show_total is False
                    )
                ):
                    continue
                calcite = sample.calcite_percent
                dolomite = sample.dolomite_percent
                total = (
                    sample.total_carbonate_percent
                    if definition.calcimetry_show_total is not False
                    else None
                )
                residue = sample.insoluble_residue_percent
                tooltip_parts = [
                    self._localizer.text(
                        "tablet.sample_interval",
                        top=f"{sample.top_depth:g}",
                        bottom=f"{sample.bottom_depth:g}",
                    )
                ]
                if calcite is not None:
                    tooltip_parts.append(
                        f"{self._localizer.text('tablet.calcimetry_calcite')}: {calcite:g} %"
                    )
                if dolomite is not None:
                    tooltip_parts.append(
                        f"{self._localizer.text('tablet.calcimetry_dolomite')}: {dolomite:g} %"
                    )
                if total is not None:
                    tooltip_parts.append(
                        f"{self._localizer.text('tablet.calcimetry_total')}: {total:g} %"
                    )
                if residue is not None:
                    tooltip_parts.append(
                        f"{self._localizer.text('tablet.calcimetry_residue')}: {residue:g} %"
                    )
                tooltip = "\n".join(tooltip_parts)

                frame = pg.BarGraphItem(
                    x=[50.0],
                    y=[center],
                    width=100.0,
                    height=height,
                    brush=pg.mkBrush(255, 255, 255, 0),
                    pen=pg.mkPen("#64748b", width=0.8),
                )
                frame.setToolTip(tooltip)
                track.plot.addItem(frame)
                items.append(frame)

                left = 0.0
                components = (
                    (
                        (self._localizer.text("tablet.calcimetry_total"), total, "#14b8a6"),
                        (self._localizer.text("tablet.calcimetry_residue"), residue, "#cbd5e1"),
                    )
                    if calcite is None and dolomite is None
                    else (
                        (self._localizer.text("tablet.calcimetry_calcite"), calcite, "#06b6d4"),
                        (self._localizer.text("tablet.calcimetry_dolomite"), dolomite, "#8b5cf6"),
                        (self._localizer.text("tablet.calcimetry_residue"), residue, "#cbd5e1"),
                    )
                )
                for label, value, color in components:
                    if value is None:
                        continue
                    numeric = min(100.0, max(0.0, float(value)))
                    if numeric > 0.0:
                        bar = pg.BarGraphItem(
                            x=[left + numeric / 2.0],
                            y=[center],
                            width=numeric,
                            height=height,
                            brush=pg.mkBrush(color),
                            pen=pg.mkPen("#334155", width=0.55),
                        )
                        bar.setToolTip(f"{tooltip}\n{label}: {value:g} %")
                        track.plot.addItem(bar)
                        items.append(bar)
                        # One number belongs to one colour segment. Never
                        # concatenate component names across a sample row.
                        caption = pg.TextItem(
                            f"{value:g}", color="#0f172a", anchor=(0.5, 0.5),
                        )
                        caption.textItem.document().setDocumentMargin(0.0)
                        caption.setAngle(pyqtgraph_angle_from_qt(
                            text_angle(definition.calcimetry_label_orientation)
                        ))
                        caption.setPos(left + numeric / 2.0, center)
                        caption.setData(_CALCIMETRY_SEGMENT_WIDTH_ROLE, numeric)
                        caption.setToolTip(tooltip)
                        caption.setZValue(10)
                        # The final ViewBox geometry decides whether text fits.
                        caption.hide()
                        track.plot.addItem(caption)
                        items.append(caption)
                    else:
                        zero = pg.PlotDataItem(
                            [left, left],
                            [axis_top, axis_bottom],
                            pen=pg.mkPen(color, width=2.0),
                            connect="finite",
                        )
                        zero.setToolTip(f"{tooltip}\n{label}: 0 %")
                        track.plot.addItem(zero)
                        items.append(zero)
                    left += numeric

            else:
                fields = [
                    f"{self._localizer.text('tablet.lba_group')}: {sample.lba_group}"
                    if sample.lba_group is not None
                    else None,
                    f"{self._localizer.text('tablet.lba_type')}: {sample.lba_type_id}"
                    if sample.lba_type_id
                    else None,
                    f"{self._localizer.text('tablet.lba_intensity')}: {sample.lba_intensity}"
                    if sample.lba_intensity is not None
                    else None,
                    f"{self._localizer.text('tablet.lba_color')}: {sample.lba_color}"
                    if sample.lba_color
                    else None,
                    f"{self._localizer.text('tablet.lba_distribution')}: {sample.lba_distribution}"
                    if sample.lba_distribution
                    else None,
                    f"{self._localizer.text('tablet.lba_cut')}: {sample.lba_cut}"
                    if sample.lba_cut
                    else None,
                    f"{self._localizer.text('tablet.lba_cut_speed')}: {sample.lba_cut_speed}"
                    if sample.lba_cut_speed
                    else None,
                    f"{self._localizer.text('tablet.lba_cut_color')}: {sample.lba_cut_color}"
                    if sample.lba_cut_color
                    else None,
                    f"{self._localizer.text('tablet.lba_residue_type')}: {sample.lba_residue_type}"
                    if sample.lba_residue_type
                    else None,
                    f"{self._localizer.text('tablet.lba_residue_color')}: {sample.lba_residue_color}"
                    if sample.lba_residue_color
                    else None,
                    f"{self._localizer.text('tablet.lba_odour')}: {sample.lba_odour}"
                    if sample.lba_odour
                    else None,
                    f"{self._localizer.text('tablet.lba_stain')}: {sample.lba_stain}"
                    if sample.lba_stain
                    else None,
                    localized_text(
                        sample.lba_description_i18n,
                        self._localizer.language,
                        legacy=sample.lba_description,
                    ),
                ]
                if not any(value not in (None, "") for value in fields):
                    continue
                tooltip = (
                    self._localizer.text(
                        "tablet.sample_interval",
                        top=f"{sample.top_depth:g}",
                        bottom=f"{sample.bottom_depth:g}",
                    )
                    + "\n"
                    + "\n".join(str(value) for value in fields if value not in (None, ""))
                )
                style = resolve_lba_type_style(sample.lba_type_id)
                intensity = normalized_lba_intensity(sample.lba_intensity)

                band = pg.BarGraphItem(
                    x=[1.5],
                    y=[center],
                    width=3.0,
                    height=height,
                    brush=pg.mkBrush(255, 255, 255, 0),
                    pen=pg.mkPen("#94a3b8", width=0.7),
                )
                band.setToolTip(tooltip)
                track.plot.addItem(band)
                items.append(band)

                # 1. BALЛЫ: larger ring/spot for a stronger 1–5 result.
                size = (
                    {1: 8.0, 2: 12.0, 3: 14.0, 4: 17.0, 5: 20.0}.get(
                        intensity, 10.0
                    )
                    if intensity is not None
                    else 10.0
                )
                line_width = 3.0 if intensity == 4 else 1.4
                line_style = Qt.PenStyle.DashLine if intensity == 2 else Qt.PenStyle.SolidLine
                brush = pg.mkBrush(style.color) if intensity in {1, 5} else pg.mkBrush(None)
                scatter = pg.ScatterPlotItem(
                    x=[0.5],
                    y=[center],
                    symbol="o",
                    size=size,
                    pen=pg.mkPen(style.color, width=line_width, style=line_style),
                    brush=brush,
                    pxMode=True,
                )
                scatter.setToolTip(tooltip)
                track.plot.addItem(scatter)
                items.append(scatter)
                if intensity is not None:
                    score = pg.TextItem(str(intensity), color="#0f172a", anchor=(0.5, 0.5))
                    score.setPos(0.5, center)
                    score.setToolTip(tooltip)
                    track.plot.addItem(score)
                    items.append(score)

                # 2. ЦВЕТ: fluorescence code entered by the geologist.
                fluorescence_colors = {
                    "БГ": "#e0f2fe",
                    "БЖ": "#fef9c3",
                    "СЖ": "#fde68a",
                    "ГЖ": "#bef264",
                    "Ж": "#facc15",
                    "ОЖ": "#fb923c",
                    "О": "#f97316",
                    "К": "#ef4444",
                    "ТК": "#991b1b",
                    "Ч": "#111827",
                }
                fluorescence_code = (lba_color_code(sample.lba_color) or "").strip().upper()
                fluorescence_color = fluorescence_colors.get(fluorescence_code, "#ffffff")
                color_cell = pg.BarGraphItem(
                    x=[1.5],
                    y=[center],
                    width=0.88,
                    height=height,
                    brush=pg.mkBrush(fluorescence_color),
                    pen=pg.mkPen("#64748b", width=0.6),
                )
                color_cell.setToolTip(tooltip)
                track.plot.addItem(color_cell)
                items.append(color_cell)
                if fluorescence_code:
                    foreground = "#ffffff" if fluorescence_code in {"ТК", "Ч"} else "#0f172a"
                    color_label = pg.TextItem(
                        fluorescence_code, color=foreground, anchor=(0.5, 0.5)
                    )
                    color_label.setAngle(
                        pyqtgraph_angle_from_qt(text_angle(definition.lba_label_orientation))
                    )
                    color_label.setPos(1.5, center)
                    color_label.setToolTip(tooltip)
                    track.plot.addItem(color_label)
                    items.append(color_label)

                # 3. БИТУМ: interval block colored by LB/MB/MSB/SB/SAB class.
                bitumen_cell = pg.BarGraphItem(
                    x=[2.5],
                    y=[center],
                    width=0.88,
                    height=height,
                    brush=pg.mkBrush(style.color),
                    pen=pg.mkPen("#475569", width=0.65),
                )
                bitumen_cell.setToolTip(tooltip)
                track.plot.addItem(bitumen_cell)
                items.append(bitumen_cell)
                label_color = "#0f172a" if style.code in {"ЛБ", "МБ", "МСБ"} else "#ffffff"
                label = pg.TextItem(style.code, color=label_color, anchor=(0.5, 0.5))
                label.setAngle(pyqtgraph_angle_from_qt(
                    text_angle(definition.lba_label_orientation)
                ))
                label.setPos(2.5, center)
                label.setToolTip(tooltip)
                track.plot.addItem(label)
                items.append(label)

            if items:
                rendered[sample.sample_id] = tuple(items)

        if not rendered:
            has_curve_data = False
            if definition.kind is TrackKind.CALCIMETRY and self._dataset is not None:
                for mnemonic in definition.curve_mnemonics:
                    curve = self._dataset.curve_by_mnemonic(mnemonic)
                    if curve is not None and np.any(np.isfinite(curve.values)):
                        has_curve_data = True
                        break
            if not has_curve_data:
                message = pg.TextItem(
                    self._localizer.text(
                        "tablet.calcimetry_empty"
                        if definition.kind is TrackKind.CALCIMETRY
                        else "tablet.lba_empty"
                    ),
                    color="#64748b",
                    anchor=(0.5, 0.5),
                )
                bounds = self._depth_bounds()
                center_depth = sum(bounds) / 2.0 if bounds is not None else 0.0
                message.setPos(
                    50.0 if definition.kind is TrackKind.CALCIMETRY else 1.5, center_depth
                )
                track.plot.addItem(message)
                rendered["__empty__"] = (message,)
        return rendered

    def _populate_lithology_descriptions(
        self, track: TabletTrackWidget, definition: TrackDefinition
    ) -> tuple[dict[str, pg.TextItem], dict[str, DeviceTiledRectItem]]:
        """Render rich cuttings text and lithology fallback in one text track.

        Cuttings descriptions have priority because they are entered for an
        exact sample interval and may contain rich HTML or embedded images.
        Lithology text is used only when no cuttings description overlaps the
        interval, which keeps old projects readable without duplicating text.
        """
        if definition.kind not in {TrackKind.TEXT, TrackKind.INTERPRETATION}:
            return {}, {}
        rendered: dict[str, pg.TextItem] = {}
        frames: dict[str, DeviceTiledRectItem] = {}
        text_width = max(32, definition.width - 16)
        described_ranges: list[tuple[float, float]] = []
        interpretation = self._current_interpretation()
        interpretation_width = 1.0
        if definition.kind is TrackKind.INTERPRETATION and interpretation is not None:
            interpretation_width = float(
                max(1, len({item.interval_type for item in interpretation.intervals}))
            )

        def plain_html(value: str) -> str:
            normalized = value.replace("\r\n", "\n").replace("\r", "\n")
            return "<br/>".join(escape(line) for line in normalized.split("\n"))

        def rich_body(value: str) -> str:
            body_match = re.search(
                r"<body[^>]*>(?P<body>.*)</body>",
                value,
                flags=re.IGNORECASE | re.DOTALL,
            )
            return body_match.group("body") if body_match is not None else value

        for sample in self._loaded_cuttings():
            description = localized_text(
                sample.description_i18n,
                self._localizer.language,
                legacy=sample.description,
            ).strip()
            if not description:
                continue
            described_ranges.append((sample.top_depth, sample.bottom_depth))
            if not self._geology_interval_is_loaded(sample.top_depth, sample.bottom_depth):
                continue
            uniform = definition.kind is TrackKind.TEXT
            label = pg.TextItem(anchor=(0.0, 0.0 if uniform else 0.5))
            body = (
                rich_body(description)
                if rock_description_is_rich_text(description)
                else plain_html(description)
            )
            style = "color:#202020; margin:0; padding:2px;"
            if definition.kind is TrackKind.INTERPRETATION and definition.show_description_borders:
                style += " background:#f8fafc; border:1px solid #94a3b8;"
            display_html = f'<div style="{style}">{body}</div>'
            label.setData(_DESCRIPTION_HTML_ROLE, display_html)
            label.setData(
                _DESCRIPTION_WORD_WRAP_ROLE,
                sample.description_word_wrap,
            )
            if uniform:
                plain = rock_description_plain_text(description)
                label.setData(_ROCK_DESCRIPTION_TEXT_ROLE, plain)
                _set_uniform_rock_description_text(label, plain, float(text_width))
            else:
                label.setHtml(display_html)
                label.textItem.setTextWidth(float(text_width))
                label.updateTextPos()
            axis_top, axis_bottom = self._depth_interval_to_axis(
                sample.top_depth, sample.bottom_depth
            )
            # Even borderless TEXT intervals need a tooltip hit area when
            # the fixed-size label is hidden because the interval is too small.
            if uniform or definition.kind is TrackKind.INTERPRETATION:
                interval_block = DeviceTiledRectItem(
                    QRectF(
                        0.0,
                        axis_top,
                        interpretation_width,
                        max(axis_bottom - axis_top, np.finfo(float).eps),
                    ),
                    (
                        pg.mkBrush("#f8fafc")
                        if definition.kind is TrackKind.INTERPRETATION
                        else pg.mkBrush(255, 255, 255, 0)
                    ),
                    (
                        pg.mkPen("#64748b", width=0.8)
                        if definition.show_description_borders
                        else pg.mkPen(None)
                    ),
                )
                interval_block.setZValue(20.0)
                track.plot.addItem(interval_block)
                frames[sample.sample_id] = interval_block
                if uniform and not definition.show_description_borders:
                    interval_block.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
                label.setZValue(21.0)
            label.setPos(0.02, axis_top if uniform else (axis_top + axis_bottom) / 2.0)
            if uniform:
                tooltip = rock_description_tooltip(sample.top_depth, sample.bottom_depth, plain)
                label.setToolTip(tooltip)
                if sample.sample_id in frames:
                    frames[sample.sample_id].setToolTip(tooltip)
            else:
                label.setToolTip(
                    self._localizer.text(
                        "tablet.sample_interval",
                        top=f"{sample.top_depth:g}",
                        bottom=f"{sample.bottom_depth:g}",
                    )
                )
            track.plot.addItem(label)
            rendered[sample.sample_id] = label

        if definition.kind is TrackKind.INTERPRETATION:
            return rendered, frames

        for interval in self._loaded_lithology():
            overlaps_sample_text = any(
                interval.top_depth < bottom and interval.bottom_depth > top
                for top, bottom in described_ranges
            )
            if overlaps_sample_text:
                continue
            lithotype = self._lithotype_catalog.get(interval.lithotype_id)
            fallback = self._localized_lithotype_name(lithotype, interval.lithotype_id)
            raw_description = localized_text(
                interval.description_i18n,
                self._localizer.language,
                legacy=interval.description,
            ).strip()
            description = (
                self._localized_rock_text(raw_description) if raw_description else fallback
            )
            label = pg.TextItem(anchor=(0.0, 0.0))
            # Lithology descriptions are historically plain text, even when
            # they contain literal angle-bracket strings.
            plain = rock_description_plain_text(description, rich=False)
            label.setData(_ROCK_DESCRIPTION_TEXT_ROLE, plain)
            label.setData(_DESCRIPTION_WORD_WRAP_ROLE, True)
            _set_uniform_rock_description_text(label, plain, float(text_width))
            tooltip = rock_description_tooltip(interval.top_depth, interval.bottom_depth, plain)
            label.setToolTip(tooltip)
            axis_top, axis_bottom = self._depth_interval_to_axis(
                interval.top_depth, interval.bottom_depth
            )
            # Preserve hover access independently of the border preference.
            interval_block = DeviceTiledRectItem(
                QRectF(
                    0.0,
                    axis_top,
                    1.0,
                    max(axis_bottom - axis_top, np.finfo(float).eps),
                ),
                pg.mkBrush(255, 255, 255, 0),
                pg.mkPen("#64748b", width=0.8)
                if definition.show_description_borders else pg.mkPen(None),
            )
            if not definition.show_description_borders:
                interval_block.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            interval_block.setZValue(20.0)
            interval_block.setToolTip(tooltip)
            track.plot.addItem(interval_block)
            frames[interval.interval_id] = interval_block
            label.setZValue(21.0)
            label.setPos(0.02, axis_top)
            track.plot.addItem(label)
            rendered[interval.interval_id] = label
        return rendered, frames

    def _populate_lithology_labels(
        self, track: TabletTrackWidget, definition: TrackDefinition
    ) -> dict[str, pg.TextItem]:
        if definition.kind is not TrackKind.LITHOLOGY or not definition.show_interval_labels:
            return {}
        rendered: dict[str, pg.TextItem] = {}
        # Keep the lightweight interval labels materialized for the full well.
        # Their visibility is pixel/zoom dependent and is updated in-place; if
        # labels are window-indexed, an interval that was initially too thin to
        # show can remain absent when the operator zooms into it.
        for interval in self._lithology:
            lithotype = self._lithotype_catalog.get(interval.lithotype_id)
            code = lithotype.code if lithotype is not None else interval.lithotype_id
            label = pg.TextItem(code, color="#202020", anchor=(0.5, 0.5))
            axis_top, axis_bottom = self._depth_interval_to_axis(
                interval.top_depth, interval.bottom_depth
            )
            label.setPos(0.5, (axis_top + axis_bottom) / 2.0)
            track.plot.addItem(label)
            rendered[interval.interval_id] = label
        return rendered

    def _sync_annotation_overlay_geometry(self) -> None:
        self._annotation_overlay.setGeometry(self._tracks_container.rect())
        content_rect = QRectF()
        for rendered in self._rendered.values():
            plot = rendered.plot
            if plot is None:
                continue
            try:
                scene_rect = plot.getViewBox().sceneBoundingRect()
                top_left = plot.mapFromScene(scene_rect.topLeft())
                bottom_right = plot.mapFromScene(scene_rect.bottomRight())
                mapped_top_left = plot.mapTo(self._tracks_container, top_left)
                mapped_bottom_right = plot.mapTo(self._tracks_container, bottom_right)
                plot_rect = QRectF(
                    QPointF(mapped_top_left), QPointF(mapped_bottom_right)
                ).normalized()
            except (AttributeError, RuntimeError, TypeError, ValueError):
                origin = plot.mapTo(self._tracks_container, QPoint(0, 0))
                plot_rect = QRectF(
                    QPointF(origin),
                    QPointF(origin.x() + plot.width(), origin.y() + plot.height()),
                )
            content_rect = plot_rect if content_rect.isEmpty() else content_rect.united(plot_rect)
            plot.viewport().setCursor(
                Qt.CursorShape.CrossCursor
                if self.annotation_tool is not None
                else Qt.CursorShape.ArrowCursor
            )
        self._annotation_overlay.set_content_rect(content_rect)
        self._annotation_overlay.raise_()

    def _annotation_target_track(self, record) -> RenderedTrack | None:
        if record.track_id and record.track_id in self._rendered:
            return self._rendered[record.track_id]
        # A legacy/all-tracks annotation is a single object, not one duplicate
        # per column. Prefer the currently selected track, then the first
        # visible non-depth track.
        selected = getattr(self, "_selected_track_id", None)
        if selected and selected in self._rendered:
            return self._rendered[selected]
        return next(
            (
                item
                for item in self._rendered.values()
                if item.definition.kind is not TrackKind.DEPTH
            ),
            next(iter(self._rendered.values()), None),
        )

    def _annotation_anchor_in_canvas(self, record) -> QPointF | None:
        rendered = self._annotation_target_track(record)
        if rendered is None or rendered.plot is None:
            return None
        axis_value = self._annotation_axis_value(record)
        if axis_value is None or not np.isfinite(axis_value):
            return None
        anchor_x = self._annotation_anchor_x(rendered.widget, record)
        try:
            scene_point = rendered.plot.getViewBox().mapViewToScene(
                QPointF(float(anchor_x), float(axis_value))
            )
            viewport_point = rendered.plot.mapFromScene(scene_point)
            return QPointF(
                rendered.plot.mapTo(self._tracks_container, viewport_point)
            )
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None

    def _refresh_annotation_overlay(self) -> None:
        self._sync_annotation_overlay_geometry()
        entries: list[tuple[AnnotationRecord, QPointF, QPixmap | None]] = []
        for canvas_item in self._canvas_objects:
            if not is_annotation_object(canvas_item):
                continue
            record = annotation_from_canvas(canvas_item)
            record = replace(
                record,
                text=localized_text(
                    record.text_i18n,
                    self._localizer.language,
                    legacy=record.text,
                ),
            )
            anchor = self._annotation_anchor_in_canvas(record)
            if anchor is None:
                continue
            pixmap = None
            if record.asset_ref:
                asset = self._image_assets.get(record.asset_ref)
                if asset is not None:
                    pixmap = image_asset_pixmap(asset)
            entries.append((record, anchor, pixmap))
        self._annotation_overlay.set_entries(entries)
        self._annotation_overlay.set_edit_mode(self.form_edit_mode)
        self._annotation_overlay.set_print_mode(self._annotation_print_mode)
        self._annotation_overlay.raise_()

    def _refresh_annotation_overlay_anchors(self) -> None:
        """Remap data-bound annotations after scrolling or zooming the axis.

        Saved ``offset_x``/``offset_y`` values describe the callout box relative
        to its depth/time/curve anchor. Only the anchor's screen position changes
        during navigation. Updating just those positions preserves user geometry
        and avoids rebuilding the complete annotation layer on every wheel step.
        """

        if not self._canvas_objects:
            return
        anchors: dict[str, QPointF] = {}
        for canvas_item in self._canvas_objects:
            if not is_annotation_object(canvas_item):
                continue
            record = annotation_from_canvas(canvas_item)
            anchor = self._annotation_anchor_in_canvas(record)
            if anchor is not None:
                anchors[record.annotation_id] = anchor
        self._annotation_overlay.set_anchor_positions(anchors)

    @property
    def selected_annotation_id(self) -> str | None:
        return self._annotation_overlay.selected_annotation_id

    def select_annotation(self, annotation_id: str | None) -> None:
        self._annotation_overlay.select_annotation(annotation_id)

    def edit_selected_annotation(self) -> bool:
        return self._annotation_overlay.edit_selected()

    def delete_selected_annotation(self) -> bool:
        return self._annotation_overlay.delete_selected()

    def duplicate_selected_annotation(self) -> bool:
        return self._annotation_overlay.duplicate_selected()

    def paint_annotations_for_track(
        self,
        track_id: str,
        painter: QPainter,
    ) -> None:
        rendered = self._rendered.get(track_id)
        if rendered is None:
            return
        origin = QPointF(rendered.widget.mapTo(self._tracks_container, QPoint(0, 0)))
        self._annotation_overlay.paint_translated(painter, origin, print_mode=True)

    def _annotation_axis_value(self, record) -> float | None:
        if (
            record.anchor is AnnotationAnchor.CURVE
            and record.axis_id == self.vertical_index_id
            and record.axis_value is not None
        ):
            return float(record.axis_value)
        if record.anchor is AnnotationAnchor.TIME:
            if record.axis_value is not None and (
                record.axis_id is None or record.axis_id == self.vertical_index_id
            ):
                return float(record.axis_value)
            if record.depth is not None:
                return self._depth_to_axis_value(float(record.depth))
            return None
        if record.depth is not None:
            return self._depth_to_axis_value(float(record.depth))
        if record.axis_value is not None:
            return float(record.axis_value)
        return None

    def _annotation_anchor_x(self, track: TabletTrackWidget, record) -> float:
        definition = track.definition
        if (
            record.anchor is AnnotationAnchor.CURVE
            and record.parameter_mnemonic
            and record.depth is not None
            and self._dataset is not None
        ):
            curve = self._dataset.curve_by_mnemonic(record.parameter_mnemonic)
            if curve is not None and curve.values.size == self._dataset.depth.size:
                # A time sample can share MD with other rows during a pause.
                # Resolve the saved sample on its own axis before falling back
                # to the legacy depth-only annotation contract.
                lookup_values = self._dataset.depth
                lookup_value = float(record.depth)
                if record.axis_id == self.vertical_index_id and record.axis_value is not None:
                    lookup_values = self._axis_values()
                    lookup_value = float(record.axis_value)
                has_sample_axis = (
                    record.axis_id == self.vertical_index_id and record.axis_value is not None
                )
                finite = np.flatnonzero(
                    np.isfinite(lookup_values)
                    & (True if has_sample_axis else np.isfinite(curve.values))
                )
                value = (
                    float(record.parameter_value)
                    if has_sample_axis and record.parameter_value is not None
                    else float("nan")
                )
                if finite.size:
                    index = int(finite[np.argmin(np.abs(lookup_values[finite] - lookup_value))])
                    sample_matches = not has_sample_axis or np.isclose(
                        lookup_values[index], lookup_value, rtol=0.0, atol=1e-9,
                    )
                    candidate = float(curve.values[index])
                    if sample_matches and np.isfinite(candidate):
                        value = candidate
                # The persisted flag is an authored sample snapshot. Missing
                # timestamps or curve gaps must not borrow a neighbour's value.
                if np.isfinite(value):
                    return self._curve_pencil_display_x(
                        definition, record.parameter_mnemonic, value
                    )
        if definition.kind is TrackKind.CALCIMETRY:
            return float(record.x_fraction) * 100.0
        view_range = None
        track_range = track.plot.getViewBox().viewRange()[0]
        if track_range is not None:
            view_range = tuple(float(value) for value in track_range)
        if view_range is None:
            if definition.kind is TrackKind.STRATIGRAPHY:
                rank_count = len({item.rank or "" for item in self._stratigraphy})
                view_range = (0.0, float(max(1, rank_count)))
            elif definition.kind is TrackKind.INTERPRETATION:
                type_count = len(
                    {
                        interval.interval_type
                        for interpretation in self._interpretations
                        for interval in interpretation.intervals
                    }
                )
                view_range = (0.0, float(max(1, type_count)))
            else:
                view_range = (0.0, 1.0)
        return view_range[0] + float(record.x_fraction) * (view_range[1] - view_range[0])

    def _show_annotation_context_menu(self, annotation_id: str, global_pos: QPoint) -> None:
        menu = QMenu(self)
        edit_action = menu.addAction(self._localizer.text("annotations.edit_action"))
        duplicate_action = menu.addAction(
            self._localizer.text("annotations.duplicate_action")
        )
        menu.addSeparator()
        delete_action = menu.addAction(self._localizer.text("annotations.delete_action"))
        chosen = menu.exec(global_pos)
        if chosen == edit_action:
            self.annotation_edit_requested.emit(annotation_id)
        elif chosen == duplicate_action:
            self.annotation_duplicate_requested.emit(annotation_id)
        elif chosen == delete_action:
            self.annotation_delete_requested.emit(annotation_id)

    def _curve_geometry_key(
        self,
        mnemonic: str,
        axis: np.ndarray,
        values: np.ndarray,
        top: float,
        bottom: float,
        max_points: int,
        positive_values_only: bool,
        *,
        point_series: bool = False,
    ) -> CurveGeometryKey:
        axis_id = self.vertical_index_id or "vertical-axis"
        return CurveGeometryKey(
            curve_id=mnemonic,
            axis_id=axis_id,
            values_revision=(id(values), values.size),
            axis_revision=(id(axis), axis.size),
            top=float(top),
            bottom=float(bottom),
            max_points=int(max_points),
            positive_values_only=positive_values_only,
            point_series=bool(point_series),
        )

    def _update_visible_curve_data(self, top: float, bottom: float) -> None:
        for rendered in self._rendered.values():
            self._update_rendered_track_curve_data(rendered, top, bottom)

    def _prefetched_geology_window(self, top: float, bottom: float) -> tuple[float, float]:
        depth_top, depth_bottom = sorted(
            (self._axis_to_depth_value(top), self._axis_to_depth_value(bottom))
        )
        margin = max(10.0, min(100.0, depth_bottom - depth_top))
        return depth_top - margin, depth_bottom + margin

    def _geology_interval_is_loaded(self, top: float, bottom: float) -> bool:
        window = self._geology_window
        return window is None or (bottom >= window[0] and top <= window[1])

    def _loaded_cuttings(self) -> tuple[CuttingsSample, ...]:
        window = self._geology_window
        return (
            self._cuttings
            if window is None
            else self._cuttings_index.overlapping(*window)
        )

    def _loaded_lithology(self) -> tuple[LithologyInterval, ...]:
        window = self._geology_window
        return (
            self._lithology
            if window is None
            else self._lithology_index.overlapping(*window)
        )

    def _loaded_stratigraphy(self) -> tuple[StratigraphyInterval, ...]:
        window = self._geology_window
        return (
            self._stratigraphy
            if window is None
            else self._stratigraphy_index.overlapping(*window)
        )

    def _visible_geology_is_materialized(
        self,
        depth_top: float,
        depth_bottom: float,
    ) -> bool:
        """Return whether all indexed geology visible now exists in the Qt scene.

        Prefetch bounds are only a cache hint.  A layout rebuild, late data update,
        or zoom can leave the bounds valid while a newly relevant interval has not
        yet been instantiated.  In that case we must rebuild instead of treating
        the window containment check as proof that the scene is complete.
        """

        expected_lithology = {
            item.interval_id
            for item in self._lithology_index.overlapping(depth_top, depth_bottom)
        }
        expected_stratigraphy = {
            item.interval_id
            for item in self._stratigraphy_index.overlapping(depth_top, depth_bottom)
        }
        expected_cuttings = {
            item.sample_id
            for item in self._cuttings_index.overlapping(depth_top, depth_bottom)
        }

        for rendered in self._rendered.values():
            kind = rendered.definition.kind
            if kind is TrackKind.LITHOLOGY:
                materialized = set((rendered.lithology_items or {}).keys())
                labels = set((rendered.lithology_label_items or {}).keys())
                if not expected_lithology.issubset(materialized):
                    return False
                if rendered.definition.show_interval_labels and not expected_lithology.issubset(
                    labels
                ):
                    return False
            elif kind is TrackKind.STRATIGRAPHY:
                if not expected_stratigraphy.issubset(
                    set((rendered.stratigraphy_items or {}).keys())
                ):
                    return False
            elif kind is TrackKind.CUTTINGS:
                if not expected_cuttings.issubset(
                    set((rendered.cuttings_items or {}).keys())
                ):
                    return False
            elif kind in {TrackKind.CALCIMETRY, TrackKind.LBA}:
                analysis_ids = set((rendered.analysis_items or {}).keys())
                relevant_ids = {
                    sample.sample_id
                    for sample in self._cuttings_index.overlapping(
                        depth_top, depth_bottom
                    )
                    if (
                        kind is TrackKind.LBA
                        and any(
                            value not in (None, "")
                            for value in (
                                sample.lba_type_id,
                                sample.lba_intensity,
                                sample.lba_color,
                                sample.lba_distribution,
                                sample.lba_cut,
                                sample.lba_description,
                            )
                        )
                    )
                    or (
                        kind is TrackKind.CALCIMETRY
                        and (
                            sample.calcite_percent is not None
                            or sample.dolomite_percent is not None
                            or sample.total_carbonate_percent is not None
                        )
                    )
                }
                if not relevant_ids.issubset(analysis_ids):
                    return False
            elif kind in {TrackKind.TEXT, TrackKind.INTERPRETATION}:
                description_ids = set(
                    (rendered.lithology_description_items or {}).keys()
                )
                if kind is TrackKind.TEXT and not (
                    expected_lithology | expected_cuttings
                ).intersection(description_ids) and (
                    expected_lithology or expected_cuttings
                ):
                    # TEXT tracks may suppress lithology descriptions when a
                    # cuttings description covers the same interval, so require
                    # at least one materialized visible text object rather than
                    # one-to-one IDs.
                    return False
        return True

    def _refresh_visible_geology(self, top: float, bottom: float) -> None:
        """Keep only nearby sample graphics in the Qt scene while panning.

        The domain samples remain complete. Print pagination calls set_visible_depth
        for every page, so its page geometry is materialized from the same source.
        """

        if self._geology_window is None or not self._rendered:
            return
        depth_top, depth_bottom = sorted(
            (self._axis_to_depth_value(top), self._axis_to_depth_value(bottom))
        )
        if (
            self._geology_window[0] <= depth_top
            and depth_bottom <= self._geology_window[1]
            and self._visible_geology_is_materialized(depth_top, depth_bottom)
        ):
            return
        self._geology_window = self._prefetched_geology_window(top, bottom)
        for rendered in self._rendered.values():
            plot = rendered.plot
            if plot is None:
                continue
            if rendered.definition.kind is TrackKind.LITHOLOGY:
                for item in (rendered.lithology_items or {}).values():
                    plot.removeItem(item)
                for item in (rendered.lithology_label_items or {}).values():
                    plot.removeItem(item)
                rendered.lithology_items = self._populate_lithology(
                    rendered.widget, rendered.definition
                )
                rendered.lithology_label_items = self._populate_lithology_labels(
                    rendered.widget, rendered.definition
                )
            elif rendered.definition.kind is TrackKind.STRATIGRAPHY:
                for items in (rendered.stratigraphy_items or {}).values():
                    for item in items:
                        plot.removeItem(item)
                rendered.stratigraphy_items = self._populate_stratigraphy(
                    rendered.widget, rendered.definition
                )
            elif rendered.definition.kind is TrackKind.CUTTINGS:
                for items in (rendered.cuttings_items or {}).values():
                    for item in items:
                        plot.removeItem(item)
                rendered.cuttings_items = self._populate_cuttings(
                    rendered.widget, rendered.definition
                )
            elif rendered.definition.kind in {TrackKind.CALCIMETRY, TrackKind.LBA}:
                for items in (rendered.analysis_items or {}).values():
                    for item in items:
                        plot.removeItem(item)
                rendered.analysis_items = self._populate_sample_analysis(
                    rendered.widget, rendered.definition, initialize_track=False
                )
            elif rendered.definition.kind in {TrackKind.TEXT, TrackKind.INTERPRETATION}:
                for item in (rendered.lithology_description_items or {}).values():
                    plot.removeItem(item)
                for item in (rendered.description_frames or {}).values():
                    plot.removeItem(item)
                (rendered.lithology_description_items, rendered.description_frames) = (
                    self._populate_lithology_descriptions(rendered.widget, rendered.definition)
                )

    def _update_calcimetry_text_visibility(self, top: float, bottom: float) -> None:
        """Fit numeric captions inside their own visible sample segments."""
        low, high = sorted((top, bottom))
        span = high - low
        if span <= 0.0:
            return
        samples = {sample.sample_id: sample for sample in self._loaded_cuttings()}
        for rendered in self._rendered.values():
            if rendered.definition.kind is not TrackKind.CALCIMETRY or rendered.plot is None:
                continue
            box = rendered.plot.getViewBox()
            for sample_id, items in (rendered.analysis_items or {}).items():
                sample = samples.get(sample_id)
                if sample is None:
                    continue
                axis_top, axis_bottom = sorted(self._depth_interval_to_axis(
                    sample.top_depth, sample.bottom_depth,
                ))
                visible_top = max(low, axis_top)
                visible_bottom = min(high, axis_bottom)
                height = max(0.0, visible_bottom - visible_top) / span * float(box.height())
                for item in items:
                    if not isinstance(item, pg.TextItem):
                        continue
                    width = item.data(_CALCIMETRY_SEGMENT_WIDTH_ROLE)
                    if not isinstance(width, (int, float)):
                        continue
                    # Respect the plot's fixed 0–100 percent domain even if
                    # an inconsistent source has components summing over 100.
                    x = item.pos().x()
                    visible_width = max(0.0, min(100.0, x + width / 2.0) - max(0.0, x - width / 2.0))
                    width_px = visible_width / 100.0 * float(box.width())
                    bounds = item.textItem.boundingRect()
                    rotated = item.angle != 0.0
                    text_width = bounds.height() if rotated else bounds.width()
                    text_height = bounds.width() if rotated else bounds.height()
                    fits = width_px >= text_width + 4.0 and height >= text_height + 4.0
                    # The original x center stays fixed; don't label a segment
                    # partially outside the percentage scale.
                    fits = fits and visible_width >= width - 1e-9
                    if fits:
                        item.setPos(x, (visible_top + visible_bottom) / 2.0)
                    item.setVisible(fits)

    def _update_lithology_text_visibility(self, top: float, bottom: float) -> None:
        self._update_calcimetry_text_visibility(top, bottom)
        lithology_intervals = {item.interval_id: item for item in self._lithology}
        visible_ids = {
            identifier
            for rendered in self._rendered.values()
            for identifier in (rendered.lithology_description_items or {})
        }
        cuttings_intervals = {
            item.sample_id: item for item in self._cuttings if item.sample_id in visible_ids
        }
        for rendered in self._rendered.values():
            if rendered.plot is None:
                continue
            viewport_height = rendered.plot.viewport().height()
            for items, minimum_pixels, auto_fit in (
                (rendered.lithology_label_items or {}, 16, False),
                (rendered.lithology_description_items or {}, 18, True),
            ):
                for interval_id, text_item in items.items():
                    lithology_interval = lithology_intervals.get(interval_id)
                    cuttings_interval = cuttings_intervals.get(interval_id)
                    interval_top = (
                        lithology_interval.top_depth
                        if lithology_interval is not None
                        else cuttings_interval.top_depth
                        if cuttings_interval is not None
                        else None
                    )
                    interval_bottom = (
                        lithology_interval.bottom_depth
                        if lithology_interval is not None
                        else cuttings_interval.bottom_depth
                        if cuttings_interval is not None
                        else None
                    )
                    axis_interval = (
                        self._depth_interval_to_axis(interval_top, interval_bottom)
                        if interval_top is not None and interval_bottom is not None
                        else None
                    )
                    visible = axis_interval is not None and lithology_label_is_visible(
                        axis_interval[0],
                        axis_interval[1],
                        top,
                        bottom,
                        viewport_height,
                        minimum_pixels=minimum_pixels,
                    )
                    if auto_fit and rendered.definition.kind is TrackKind.TEXT and axis_interval is not None:
                        # Fit only the visible part, using the actual plotting area.
                        view_top, view_bottom = sorted((top, bottom))
                        clipped_top = max(view_top, axis_interval[0])
                        clipped_bottom = min(view_bottom, axis_interval[1])
                        box = rendered.plot.getViewBox()
                        box_height = float(box.height())
                        box_width = float(box.width())
                        span = view_bottom - view_top
                        visible = False
                        if clipped_bottom > clipped_top and box_height > 0.0 and box_width > 4.0 and span > 0.0:
                            # Use one two-pixel inset on each side in the actual
                            # ViewBox, not a percentage of the geological x axis.
                            # This keeps the text inside the track at every width.
                            visible = _fit_uniform_rock_description_text(
                                text_item,
                                width_pixels=box_width - 4.0,
                                height_pixels=(clipped_bottom - clipped_top) / span * box_height,
                            )
                            if visible:
                                x_left, x_right = box.viewRange()[0]
                                text_item.setPos(
                                    x_left + 2.0 / box_width * (x_right - x_left),
                                    clipped_top + 2.0 / box_height * span,
                                )
                    elif visible and auto_fit and axis_interval is not None:
                        interval_pixels = (
                            abs(axis_interval[1] - axis_interval[0])
                            / max(abs(bottom - top), np.finfo(float).eps)
                            * viewport_height
                        )
                        visible = _fit_interval_description_text(
                            text_item,
                            width_pixels=max(
                                20.0,
                                float(rendered.plot.viewport().width()) - 4.0,
                            ),
                            height_pixels=interval_pixels,
                        )
                    text_item.setVisible(visible)

    def _update_stratigraphy_text_visibility(self, top: float, bottom: float) -> None:
        """Keep a readable caption within the visible part of each rank lane."""
        intervals = {item.interval_id: item for item in self._stratigraphy}
        ranks = sorted({item.rank or "" for item in self._stratigraphy}, key=stratigraphy_rank_order)
        lane_by_rank = {rank: index for index, rank in enumerate(ranks)}
        view_top, view_bottom = sorted((top, bottom))
        span = view_bottom - view_top
        for rendered in self._rendered.values():
            if rendered.plot is None or span <= 0.0:
                continue
            box = rendered.plot.getViewBox()
            height = float(box.height())
            # Match the actual 0.94-wide coloured bar, not the full lane.
            lane_width = float(box.width()) * 0.94 / max(1, len(ranks))
            for interval_id, items in (rendered.stratigraphy_items or {}).items():
                interval = intervals.get(interval_id)
                label = next((item for item in items if isinstance(item, pg.TextItem)), None)
                if label is None:
                    continue
                if interval is None:
                    label.hide()
                    continue
                axis_top, axis_bottom = sorted(self._depth_interval_to_axis(
                    interval.top_depth, interval.bottom_depth,
                ))
                visible_top = max(axis_top, view_top)
                visible_bottom = min(axis_bottom, view_bottom)
                visible_pixels = (visible_bottom - visible_top) / span * height
                # A visible coloured interval can have its full midpoint far
                # outside the viewport. Anchor to the clipped interval instead.
                if visible_pixels < 12.0 or lane_width < 12.0:
                    label.hide()
                    continue
                name = localized_text(
                    interval.name_i18n, self._localizer.language, legacy=interval.name,
                )
                full_text = "\n".join(value for value in (interval.code, name) if value)
                # Try the full original text before reducing it to its code.
                # In a compact lane, a horizontal caption can temporarily read
                # bottom-to-top; the saved interval orientation stays intact.
                preferred_angle = stratigraphy_text_angle(interval.text_orientation)
                single_line = " · ".join(value for value in (interval.code, name) if value)
                choices = [(full_text, preferred_angle), (single_line, preferred_angle)]
                if preferred_angle == 0.0:
                    choices.append((single_line, -90.0))
                compact_text = interval.code or name
                choices.append((compact_text, preferred_angle))
                if preferred_angle == 0.0:
                    choices.append((compact_text, -90.0))
                label.textItem.document().setTextWidth(-1.0)
                font = label.textItem.font()
                fitted = False
                rotated = False
                for caption, angle in dict.fromkeys(choices):
                    if not caption:
                        continue
                    rotated = angle != 0.0
                    width_limit = (visible_pixels if rotated else lane_width) - 4.0
                    height_limit = (lane_width if rotated else visible_pixels) - 4.0
                    for size in (10.0, 9.0, 8.0, 7.0, 6.0):
                        font.setPointSizeF(size)
                        label.setFont(font)
                        label.setText(caption)
                        rect = label.textItem.boundingRect()
                        if rect.width() <= width_limit and rect.height() <= height_limit:
                            label.setAngle(pyqtgraph_angle_from_qt(angle))
                            fitted = True
                            break
                    if fitted:
                        break
                if not fitted and compact_text:
                    # An exceptionally long source identifier can still be
                    # read in abbreviated form. Never replace it with a guessed
                    # stratigraphic code; the tooltip retains the complete value.
                    font.setPointSizeF(6.0)
                    label.setFont(font)
                    metrics = QFontMetrics(font)
                    angles = (preferred_angle, -90.0) if preferred_angle == 0.0 else (preferred_angle,)
                    for angle in angles:
                        rotated = angle != 0.0
                        width_limit = (visible_pixels if rotated else lane_width) - 4.0
                        height_limit = (lane_width if rotated else visible_pixels) - 4.0
                        if width_limit <= 4.0 or height_limit <= 0.0:
                            continue
                        caption = metrics.elidedText(
                            compact_text.replace("\n", " "), Qt.TextElideMode.ElideRight,
                            int(width_limit - 2.0),
                        )
                        if not caption or caption == "…":
                            continue
                        label.setText(caption)
                        rect = label.textItem.boundingRect()
                        if rect.width() <= width_limit and rect.height() <= height_limit:
                            label.setAngle(pyqtgraph_angle_from_qt(angle))
                            fitted = True
                            break
                if not fitted:
                    label.hide()
                    continue
                label_height = rect.width() if rotated else rect.height()
                padding = (label_height / 2.0 + 2.0) / height * span
                fraction = stratigraphy_text_position_fraction(interval.text_position)
                requested = visible_top + (visible_bottom - visible_top) * fraction
                center = min(max(requested, visible_top + padding), visible_bottom - padding)
                # The fitted rectangle is centered on its chosen position.
                # The fraction retains top/bottom preferences without clipping.
                label.anchor = pg.Point(0.5, 0.5)
                label.setPos(lane_by_rank[interval.rank or ""] + 0.5, center)
                label.updateTextPos()
                label.show()

    def _synchronize_depth_ranges(self, top: float, bottom: float) -> None:
        self._depth_range_guard = True
        try:
            for rendered in self._rendered.values():
                if rendered.plot is not None:
                    rendered.plot.setYRange(top, bottom, padding=0)
        finally:
            self._depth_range_guard = False

    def _on_depth_range_changed(self, _view_box, y_range) -> None:
        if self._sync_guard or self._depth_range_guard:
            return
        self._sync_guard = True
        try:
            top, bottom = self._normalize_depth_window(float(y_range[0]), float(y_range[1]))
            self.visible_depth_changed.emit(top, bottom)
            current_after_request = self.visible_depth_range
            if current_after_request is None or not np.allclose(
                current_after_request, (top, bottom), rtol=0.0, atol=1e-9
            ):
                self._layout_mutations.set_visible_depth(top, bottom)
            self._update_visible_curve_data(top, bottom)
            self._synchronize_depth_ranges(top, bottom)
            self._refresh_visible_geology(top, bottom)
            self._update_lithology_text_visibility(top, bottom)
            self._update_stratigraphy_text_visibility(top, bottom)
            # A direct ViewBox gesture (wheel, pan or zoom) bypasses
            # _apply_visible_depth, so synchronize data-bound annotations here
            # as well. Otherwise their boxes stay at stale screen coordinates.
            self._refresh_annotation_overlay_anchors()
            self._update_navigation_controls()
            self._sync_gis_profile_panel()
        finally:
            self._sync_guard = False
