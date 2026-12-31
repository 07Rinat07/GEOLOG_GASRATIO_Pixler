from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, replace
from math import floor, isfinite
from typing import Iterator

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QPagedPaintDevice, QPainter, QPen
from PySide6.QtWidgets import QWidget

from geoworkbench.printing.report_visual_system import modern_oilfield_report_profile
from geoworkbench.domain.models import MasterlogTemplate
from geoworkbench.printing.auto_pagination import (
    PRINT_FOOTER_MM,
    PRINT_SIMPLE_HEADER_MM,
    PRINT_VERTICAL_GAP_MM,
    VerticalPageOverlapError,
    automatic_tablet_first_page_geometry,
    automatic_tablet_page_geometry,
    balanced_automatic_page_ranges,
    bounded_automatic_page_capacities,
    overlapping_page_ranges,
    printable_tablet_body_height_mm,
    reserved_ending_page_ranges,
)
from geoworkbench.printing.form_column_layout import adaptive_column_layout, original_column_layout
from geoworkbench.printing.header_fields import template_header_values
from geoworkbench.printing.masterlog_renderer import (
    masterlog_header_band_mm,
    paint_masterlog_header,
)
from geoworkbench.printing.page_renderer import (
    PageDepthCoordinates, PageDepthCoordinateProbe, paint_widget_page,
)
from geoworkbench.printing.physical_depth_scale import (
    PhysicalDepthPlan, validate_physical_depth_axis, validate_physical_depth_coordinates,
    validate_physical_depth_plan,
)
from geoworkbench.printing.pagination import (
    MAX_PRINT_PAGE_COUNT,
    PrintPageSlice,
    PrintPaginationSettings,
    PrintRangeMode,
    build_page_slices,
    validate_print_page_count,
)
from geoworkbench.printing.print_job import PrintHeaderPlacement, PrintJobSettings
from geoworkbench.printing.print_layout import (
    REFERENCE_PRINT_DPI,
    PrintContinuationSlice,
    PrintScaleMode,
    build_horizontal_continuations,
)
from geoworkbench.printing.report_painter_fonts import point_coordinate_font
from geoworkbench.printing.rock_description_pages import (
    RockAppendixPlan, build_rock_appendix_plan, paint_rock_appendix_page,
)
from geoworkbench.printing.unicode_support import UnicodePrintError, preflight_texts
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.tablet.camera import recommended_initial_span
from geoworkbench.tablet.header_geometry import (
    CURVE_HEADER_BOTTOM_CLEARANCE, CURVE_HEADER_PRINT_ROW_HEIGHT,
)
from geoworkbench.tablet.models import TrackKind, minimum_track_width
from geoworkbench.tablet.tablet_view import TabletPrintDensitySample, TabletView


# Avoid squeezing an entire first interval into a sliver below a tall passport.
_MIN_FIRST_PAGE_GRAPH_HEIGHT_PX = 32  # at REFERENCE_PRINT_DPI
# Use the same useful-graph floor for short automatically scaled sheets.
_MIN_AUTOMATIC_FIXED_FIT_GRAPH_HEIGHT_PX = _MIN_FIRST_PAGE_GRAPH_HEIGHT_PX


@dataclass(frozen=True, slots=True)
class PrintDocumentContext:
    title: str
    language: AppLanguage = AppLanguage.RU
    header_template: MasterlogTemplate | None = None
    session: ProjectSession | None = None


@dataclass(frozen=True, slots=True)
class PrintDocumentPage:
    vertical: PrintPageSlice
    continuation: PrintContinuationSlice
    index: int
    total: int
    is_column_header_page: bool = False
    rock_appendix_index: int | None = None
    is_passport_page: bool = False
    column_header_rows: tuple[int, int] | None = None
    suppress_column_header: bool = False

    @property
    def start(self) -> float | None:
        return self.vertical.start

    @property
    def end(self) -> float | None:
        return self.vertical.end

    @property
    def has_vertical_range(self) -> bool:
        return self.vertical.has_vertical_range

    @property
    def is_last_vertical_page(self) -> bool:
        return (
            not self.is_column_header_page
            and not self.is_passport_page
            and self.rock_appendix_index is None
            and self.vertical.index == self.vertical.total
        )


@dataclass(frozen=True, slots=True)
class PrintDocumentPlan:
    pages: tuple[PrintDocumentPage, ...]
    axis_label: str = ""
    axis_unit: str = ""
    source_width_px: int = 1
    source_height_px: int = 1
    target_content_height_px: int | None = None
    tablet_page_aspect_ratio: float | None = None
    resolved_units_per_page: float | None = None
    tablet_header_height_px: int | None = None
    first_page_target_content_height_px: int | None = None
    first_page_units_per_page: float | None = None
    rock_appendix: RockAppendixPlan | None = None
    separated_legend_row_count: int | None = None
    fixed_fit_layout_body_height_px: int | None = None
    fit_graph_frame_loss_px: int = 0

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def continuation_count(self) -> int:
        return max(page.continuation.total for page in self.pages)


def printable_content_dimensions(widget: QWidget, job: PrintJobSettings) -> tuple[int, int]:
    width = max(1, int(widget.width()))
    height = max(1, int(widget.height()))
    if isinstance(widget, TabletView) and widget.printable_tracks():
        printable_tracks = _selected_tablet_tracks(widget, job)
        definitions = [item.definition for item in printable_tracks]
        if job.page.scale_mode is PrintScaleMode.ACTUAL_SIZE:
            width = original_column_layout(definitions).total_width
        else:
            width = max(
                width,
                sum(
                    max(minimum_track_width(item.kind), int(item.width))
                    for item in definitions
                ),
            )
        height = max(1, max(item.widget.height() for item in printable_tracks))
    return width, height


def _selected_tablet_tracks(widget: TabletView, job: PrintJobSettings):
    rendered = widget.printable_tracks()
    if job.included_track_ids is None:
        return rendered
    selected_ids = set(job.included_track_ids)
    selected = tuple(
        item for item in rendered if item.definition.track_id in selected_ids
    )
    if len(selected) != len(selected_ids):
        missing = selected_ids.difference(item.definition.track_id for item in selected)
        raise ValueError(
            "Выбранные для печати колонки больше не доступны: "
            + ", ".join(sorted(missing))
        )
    return selected


def _selected_tablet_print_header_height(printable_tracks) -> int:
    """Measure the print header from selected tracks' natural title and legend bands.

    Screen titles can absorb a synchronized parameter band when their track has
    no curves. That merged display height must not leak into pagination, and
    title and curve rows are synchronized independently during print capture.
    """
    if not printable_tracks:
        return 0
    return max(item.widget.natural_title_header_height for item in printable_tracks) + max(
        item.widget.print_curve_header_height for item in printable_tracks
    )



def _live_tablet_plot_height(
    samples: tuple[TabletPrintDensitySample, ...], current_range: tuple[float, float],
) -> float:
    """Measure the shared live depth viewport, not the expanded print legend.

    Only settled plots with the same camera range and graph height can
    establish a common automatic density. Invalid geometry must not silently
    substitute a guessed interval.
    """
    lower, upper = sorted(current_range)
    tolerance = max(1e-9, (upper - lower) * 1e-6)
    heights: list[float] = []
    for sample in samples:
        height, start, end = sample.plot_height, sample.start, sample.end
        if (
            not all(isfinite(value) for value in (height, start, end, lower, upper))
            or height <= 1.0
            or upper <= lower
            or abs(start - lower) > tolerance
            or abs(end - upper) > tolerance
        ):
            raise ValueError("Automatic print density requires a valid shared live plot range")
        heights.append(height)
    if not heights or max(heights) - min(heights) > 1.0:
        raise ValueError("Automatic print density requires a valid shared live plot height")
    return min(heights)


def _measured_linked_fit_graph_frame(printable_tracks) -> int:
    """Exclude the actual fixed Qt frame/axis pixels from linked Fit density."""
    losses: list[float] = []
    for item in printable_tracks:
        if item.plot is None:
            return 0
        plot_height = float(item.plot.getViewBox().height())
        # The plot's settled top is authoritative even if a compact working
        # header scroll area is constrained by the viewport. Its frame top is
        # not included in the semantic print-title/curve-header bands.
        loss = float(
            item.widget.height() - item.plot.geometry().top()
            + item.widget.contentsRect().top()
        ) - plot_height
        if not isfinite(loss) or plot_height <= 1.0 or loss < 0.0:
            return 0
        losses.append(loss)
    if not losses or max(losses) - min(losses) > 1.0:
        return 0
    return round(max(losses))


def build_document_plan(
    widget: QWidget,
    job: PrintJobSettings,
    *,
    context: PrintDocumentContext | None = None,
) -> PrintDocumentPlan:
    # A linked variant is an explicit print contract; callers outside the
    # print center must not produce a mixed-language or mismatched sheet.
    if context is not None and context.header_template is not None:
        props = context.header_template.properties
        selected_language = props.get("preferred_language")
        selected_orientation = props.get("preferred_orientation")
        if props.get("form_family_id") and (
            (selected_language in ("ru", "kk", "en")
             and (job.output_language or context.language).value != selected_language)
            or (selected_orientation in ("portrait", "landscape")
                and job.page.orientation.value != selected_orientation)
        ):
            language = job.output_language or context.language
            raise ValueError({
                AppLanguage.RU: "Язык или ориентация печати не соответствует связанной шапке.",
                AppLanguage.KK: "Баспа тілі немесе бағыты байланысқан тақырыпқа сәйкес келмейді.",
                AppLanguage.EN: "Print language or orientation does not match the linked header.",
            }[language])
    source_width, source_height = printable_content_dimensions(widget, job)
    target_content_height: int | None = None
    tablet_page_aspect_ratio: float | None = None
    resolved_units_per_page: float | None = None
    tablet_header_height_px: int | None = None
    first_page_target_content_height_px: int | None = None
    first_page_units_per_page: float | None = None
    pagination = job.pagination
    requested_vertical_overlap = pagination.overlap
    preferred_breaks: tuple[float, ...] = ()
    separate_passport_page = False
    separate_legend_rows: tuple[tuple[int, int], ...] = ()
    fixed_fit_layout_body_height_px: int | None = None
    fit_graph_frame_loss_px = 0

    if isinstance(widget, TabletView):
        if job.page.scale_mode is PrintScaleMode.ACTUAL_SIZE and widget.printable_tracks():
            tracks = _selected_tablet_tracks(widget, job)
            layout = original_column_layout([item.definition for item in tracks])
            cursor = 0.0
            boundaries: list[float] = []
            for width in layout.widths[:-1]:
                cursor += width + layout.spacing
                boundaries.append(cursor)
            preferred_breaks = tuple(boundaries)
        full_range = widget.printable_vertical_range()
        if full_range is not None:
            media = job.page.media_dimensions(source_width, source_height)
            # A fixed sheet must leave room for the ordinary service bands
            # and at least the existing minimum useful graph height. The
            # Fit aspect on a shorter band can request enormous source
            # rasters while producing only a sliver of visible graph.
            # Roll length is content-derived and is settled later.
            minimum_body_mm = _MIN_FIRST_PAGE_GRAPH_HEIGHT_PX * 25.4 / REFERENCE_PRINT_DPI
            if not media.is_roll and printable_tablet_body_height_mm(media.content_height_mm) < minimum_body_mm:
                language = job.output_language or (context.language if context is not None else AppLanguage.RU)
                raise ValueError({
                    AppLanguage.RU: (
                        "Высота области печати недостаточна для графика; "
                        "выберите более высокий лист или уменьшите поля"
                    ),
                    AppLanguage.KK: (
                        "Баспа аймағының биіктігі графикке жеткіліксіз; "
                        "биігірек парақты таңдаңыз немесе жиектерді азайтыңыз"
                    ),
                    AppLanguage.EN: (
                        "Printable area is too short for the graph; "
                        "choose taller media or reduce the margins"
                    ),
                }[language])
        use_auto_density = (
            pagination.auto_units_per_page
            and pagination.range_mode is not PrintRangeMode.CURRENT
        )
        if (
            job.page.scale_mode is PrintScaleMode.FIT
            and full_range is not None
        ):
            printable_tracks = _selected_tablet_tracks(widget, job)
            selected_definitions = [item.definition for item in printable_tracks]
            auto_source_width = original_column_layout(selected_definitions).total_width
            header_height = _selected_tablet_print_header_height(printable_tracks)
            domain_span = abs(float(full_range[1]) - float(full_range[0]))
            current_range = widget.visible_depth_range or full_range
            visible_span = abs(float(current_range[1]) - float(current_range[0]))
            if use_auto_density:
                current_span = visible_span
                if widget.vertical_axis_is_time:
                    current_span = max(
                        current_span,
                        recommended_initial_span(
                            domain_span,
                            is_time=True,
                            unit=widget.printable_vertical_unit,
                        ),
                    )
            elif pagination.range_mode is PrintRangeMode.CURRENT:
                current_span = max(visible_span, 1e-9)
            else:
                current_span = max(float(pagination.units_per_page), 1e-9)
            media = job.page.media_dimensions(source_width, source_height)
            full_header_band_mm = _planned_full_header_band_height_mm(
                context,
                content_width_mm=media.content_width_mm,
                content_height_mm=media.content_height_mm,
            )
            regular_header_band_mm = (
                full_header_band_mm
                if full_header_band_mm is not None
                and job.header_placement is PrintHeaderPlacement.EVERY_PAGE
                else PRINT_SIMPLE_HEADER_MM
            )
            first_header_band_mm = full_header_band_mm or PRINT_SIMPLE_HEADER_MM
            selected_ids = {item.definition.track_id for item in printable_tracks}
            density_samples = (
                tuple(s for s in widget.print_density_samples() if s.track_id in selected_ids)
                if use_auto_density else ()
            )
            live_source_height = max(
                (s.track_height for s in density_samples), default=source_height,
            )
            # The expanded print legend can exceed the compact screen height.
            # Manual intervals need no screen estimate; automatic intervals
            # use the actual shared live plot independently of that legend.
            if (
                job.header_placement is PrintHeaderPlacement.FIRST_PAGE
                and not media.is_roll
                and header_height >= live_source_height
            ):
                regular_body_height_mm = printable_tablet_body_height_mm(
                    media.content_height_mm, header_band_mm=regular_header_band_mm,
                )
                fit_aspect = media.content_width_mm / regular_body_height_mm
                fit_layout_body = max(1, floor(auto_source_width / fit_aspect))
                fit_layout = (
                    adaptive_column_layout(
                        selected_definitions, page_aspect_ratio=fit_aspect,
                        content_height=fit_layout_body,
                    )
                    if job.page.effective_fit_form_columns
                    else original_column_layout(selected_definitions)
                )
                fit_body_capacity = floor(fit_layout.total_width / fit_aspect)
                # Measure the wrapping at the same immutable Fit widths
                # that capture uses, not at the current interactive widths.
                title_band = max(
                    item.widget.title_header_height_for_width(width)
                    for item, width in zip(printable_tracks, fit_layout.widths, strict=True)
                )
                row_count = max(item.widget.print_curve_header_row_count for item in printable_tracks)
                row_capacity = (fit_body_capacity - title_band - CURVE_HEADER_BOTTOM_CLEARANCE - 8) // CURVE_HEADER_PRINT_ROW_HEIGHT
                if row_count <= 0 or row_capacity <= 0 or fit_body_capacity <= 2:
                    raise ValueError("Print column legend cannot fit a complete row; choose larger media")
                separate_legend_rows = tuple(
                    (start, min(row_count, start + row_capacity))
                    for start in range(0, row_count, row_capacity)
                )
                # The same adaptive layout basis is used for every legend
                # slice and graph, regardless of each slice's measured header.
                fixed_fit_layout_body_height_px = fit_layout_body
                separate_passport_page = full_header_band_mm is not None
                target_content_height = header_height + fit_body_capacity - 2
                first_page_target_content_height_px = target_content_height
                tablet_header_height_px = header_height
                tablet_page_aspect_ratio = fit_aspect
                resolved_units_per_page = (
                    current_span * (fit_body_capacity - 2)
                    / _live_tablet_plot_height(density_samples, current_range)
                    if use_auto_density
                    else current_span
                )
                first_page_units_per_page = resolved_units_per_page
            else:
                auto_geometry = automatic_tablet_page_geometry(
                    # Selected columns determine the automatic density. The live
                    # TabletView width can still include columns excluded from this job.
                    source_width_px=auto_source_width,
                    source_content_height_px=source_height,
                    header_height_px=header_height,
                    current_span=current_span,
                    content_width_mm=media.content_width_mm,
                    content_height_mm=media.content_height_mm,
                    header_band_mm=regular_header_band_mm,
                )
                resolved_units_per_page = (
                    auto_geometry.units_per_page
                    if use_auto_density
                    else current_span
                )
                target_content_height = auto_geometry.target_content_height_px
                tablet_page_aspect_ratio = auto_geometry.page_aspect_ratio
                tablet_header_height_px = header_height
                regular_body_height_mm = printable_tablet_body_height_mm(
                    media.content_height_mm,
                    header_band_mm=regular_header_band_mm,
                )
                first_body_height_mm = printable_tablet_body_height_mm(
                    media.content_height_mm,
                    header_band_mm=first_header_band_mm,
                )
                canonical_body_height = max(1, target_content_height - header_height)
                # Keep the old independent/unlinked export workflow unchanged.
                # A linked form owns a settled graph layout, so measure its
                # non-data pixels before distributing the selected interval.
                if (
                    context is not None and context.header_template is not None
                    and context.header_template.properties.get("form_family_id")
                ):
                    fit_graph_frame_loss_px = _measured_linked_fit_graph_frame(printable_tracks)
                    if fit_graph_frame_loss_px >= canonical_body_height:
                        fit_graph_frame_loss_px = 0
                first_physical_ratio = min(
                    1.0,
                    first_body_height_mm / regular_body_height_mm,
                )
                first_logical_capacity = round(
                    canonical_body_height * first_physical_ratio
                )
                if (
                    (
                        first_logical_capacity <= header_height + fit_graph_frame_loss_px < canonical_body_height
                        or first_logical_capacity - header_height - fit_graph_frame_loss_px
                        < _MIN_FIRST_PAGE_GRAPH_HEIGHT_PX
                        <= canonical_body_height - header_height - fit_graph_frame_loss_px
                    )
                    and full_header_band_mm is not None
                    and full_header_band_mm > PRINT_SIMPLE_HEADER_MM
                    and job.header_placement is PrintHeaderPlacement.FIRST_PAGE
                    and not media.is_roll
                ):
                    # The passport, rather than the legend alone, prevents the
                    # first graph from retaining the regular Fit density. Move it
                    # to a cover and budget the first legend on the regular band.
                    separate_passport_page = True
                    first_body_height_mm = regular_body_height_mm
                    first_logical_capacity = canonical_body_height
                if first_logical_capacity <= header_height + fit_graph_frame_loss_px:
                    fit_graph_frame_loss_px = 0
                    # A tall document passport plus a dense curve header cannot keep
                    # the continuation-page engineering scale on the first sheet.
                    # Do not abort preview/export: keep the requested interval and
                    # let the page renderer uniformly shrink this first tablet only.
                    first_page_units_per_page = resolved_units_per_page
                    first_page_target_content_height_px = target_content_height
                else:
                    first_geometry = automatic_tablet_first_page_geometry(
                        canonical_content_height_px=target_content_height,
                        column_header_height_px=header_height,
                        regular_units_per_page=resolved_units_per_page,
                        regular_body_height_mm=regular_body_height_mm,
                        first_body_height_mm=first_body_height_mm,
                        graph_frame_loss_px=fit_graph_frame_loss_px,
                    )
                    first_page_units_per_page = first_geometry.units_per_page
                    first_page_target_content_height_px = (
                        first_geometry.target_content_height_px
                    )
            if use_auto_density:
                capacity_span = domain_span
                if (
                    fixed_fit_layout_body_height_px is not None
                    and pagination.range_mode is PrintRangeMode.CUSTOM
                ):
                    # The page-count safeguard must use the requested domain
                    # for a fixed Fit layout. Otherwise zooming into a tiny
                    # selected interval still uses the full well's page limit,
                    # silently coarsening the selected depth density.
                    selected = build_page_slices(
                        pagination=replace(
                            pagination, units_per_page=max(domain_span, 1e-9),
                            auto_units_per_page=False, overlap=0.0,
                        ),
                        current_range=current_range, full_range=full_range,
                    )
                    assert len(selected) == 1
                    assert selected[0].start is not None and selected[0].end is not None
                    capacity_span = max(1e-9, selected[0].end - selected[0].start)
                (
                    first_page_units_per_page,
                    resolved_units_per_page,
                ) = bounded_automatic_page_capacities(
                    capacity_span,
                    first_units_per_page=first_page_units_per_page,
                    regular_units_per_page=resolved_units_per_page,
                )
            pagination = replace(
                pagination,
                units_per_page=max(min(resolved_units_per_page, domain_span), 1e-9),
                auto_units_per_page=False,
                overlap=0.0,
            )

        if job.page.scale_mode is PrintScaleMode.ACTUAL_SIZE and full_range is not None:
            # At 100%, column widths remain physical, but graph height belongs
            # to the paper, never to the operator's short screen viewport.
            # Dense legends can occupy almost all of that viewport.
            printable_tracks = _selected_tablet_tracks(widget, job)
            header_height = _selected_tablet_print_header_height(printable_tracks)
            media = job.page.media_dimensions(source_width, source_height)
            full_band = _planned_full_header_band_height_mm(
                context,
                content_width_mm=media.content_width_mm,
                content_height_mm=media.content_height_mm,
            )
            regular_band = (
                full_band if full_band is not None
                and job.header_placement is PrintHeaderPlacement.EVERY_PAGE
                else PRINT_SIMPLE_HEADER_MM
            )
            regular_height_px = printable_tablet_body_height_mm(
                media.content_height_mm, header_band_mm=regular_band,
            ) * REFERENCE_PRINT_DPI / 25.4
            regular_height = round(regular_height_px)
            regular_total = floor(regular_height_px)
            first_height = floor(printable_tablet_body_height_mm(
                media.content_height_mm, header_band_mm=full_band or PRINT_SIMPLE_HEADER_MM,
            ) * REFERENCE_PRINT_DPI / 25.4)
            target_content_height = header_height + max(1, regular_height)
            tablet_header_height_px = header_height
            resolved_units_per_page = (
                abs(float((widget.visible_depth_range or full_range)[1])
                    - float((widget.visible_depth_range or full_range)[0]))
                if pagination.range_mode is PrintRangeMode.CURRENT
                else float(pagination.units_per_page)
            )
            # The first sheet includes the column legend. Unlike later
            # single-width sheets, its entire capture must fit on paper at 100%.
            # Increasing the viewport beyond that band silently clips data.
            first_graph_height = first_height - header_height
            regular_graph_height = regular_total - header_height
            needs_cover = (
                first_graph_height <= 1 < regular_graph_height
                or first_graph_height < _MIN_FIRST_PAGE_GRAPH_HEIGHT_PX <= regular_graph_height
            )
            if (
                regular_graph_height < _MIN_FIRST_PAGE_GRAPH_HEIGHT_PX
                and job.header_placement is PrintHeaderPlacement.FIRST_PAGE
                and not media.is_roll
            ):
                # The column legend itself is too tall even without a passport.
                # Keep complete legend rows on dedicated sheets for every
                # horizontal strip. Every graph uses the full paper band,
                # retaining the physical column widths and shared depth density.
                original_layout = original_column_layout([item.definition for item in printable_tracks])
                title_band = max(
                    item.widget.title_header_height_for_width(width)
                    for item, width in zip(printable_tracks, original_layout.widths, strict=True)
                )
                row_count = max(item.widget.print_curve_header_row_count for item in printable_tracks)
                # Allow for settled widget frames, layout and raster rounding.
                row_capacity = (regular_total - title_band - CURVE_HEADER_BOTTOM_CLEARANCE - 8) // CURVE_HEADER_PRINT_ROW_HEIGHT
                if row_count <= 0 or row_capacity <= 0:
                    raise ValueError("Print column legend cannot fit a complete row; choose larger media")
                separate_legend_rows = tuple(
                    (start, min(row_count, start + row_capacity))
                    for start in range(0, row_count, row_capacity)
                )
                separate_passport_page = full_band is not None
                first_height = target_content_height
            elif (
                needs_cover
                and full_band is not None
                and job.header_placement is PrintHeaderPlacement.FIRST_PAGE
                and not media.is_roll
            ):
                # The legend leaves usable room without the passport. Keep the
                # passport on a separate cover and give the graph that room.
                separate_passport_page = True
                first_height = regular_total
            elif first_height <= header_height + 1:
                raise ValueError(
                    "Print column legends leave no room for the graph; "
                    "choose larger media or Fit"
                )
            first_page_target_content_height_px = first_height
            first_page_units_per_page = resolved_units_per_page
            if (
                not separate_legend_rows
                and source_width * 25.4 / REFERENCE_PRINT_DPI > media.content_width_mm
            ):
                # Every ordinary split sheet needs its own curve legend. Reserve its
                # height on all sheets and use one body density for the first
                # depth group and the following groups. Do not add header
                # pixels to the printable paper height.
                first_total = first_height
                if min(regular_total, first_total) <= header_height + 1:
                    raise ValueError("Print column legends leave no room for the graph; choose larger media")
                target_content_height = regular_total
                first_page_target_content_height_px = first_total
                if pagination.range_mode is PrintRangeMode.CURRENT:
                    target_content_height = first_total
                else:
                    first_page_units_per_page = resolved_units_per_page * (
                        (first_total - header_height) / (regular_total - header_height)
                    )

        if (
            first_page_units_per_page is not None
            and resolved_units_per_page is not None
        ):
            try:
                vertical_pages = _build_automatic_page_slices(
                    pagination=pagination,
                    current_range=widget.visible_depth_range,
                    full_range=full_range,
                    first_units_per_page=first_page_units_per_page,
                    regular_units_per_page=resolved_units_per_page,
                    preserve_capacity=use_auto_density and fixed_fit_layout_body_height_px is not None,
                    requested_overlap=requested_vertical_overlap,
                )
            except VerticalPageOverlapError as exc:
                language = job.output_language or (
                    context.language if context is not None else AppLanguage.RU
                )
                raise ValueError(_vertical_overlap_error_message(language, exc.page_count)) from exc
        else:
            vertical_pages = build_page_slices(
                pagination=pagination,
                current_range=widget.visible_depth_range,
                full_range=full_range,
            )
        if (
            use_auto_density
            and fixed_fit_layout_body_height_px is not None
            and target_content_height is not None
            and tablet_header_height_px is not None
            and resolved_units_per_page is not None
        ):
            # The common Fit width and measured density are intentional.
            # A tiny selected range can map to just a few raster rows,
            # consumed by plot frames/axes. Refuse before creating any PDF
            # sheets rather than silently enlarging the selected interval.
            body_height = target_content_height - tablet_header_height_px
            for vertical in vertical_pages:
                if vertical.start is None or vertical.end is None:
                    continue
                span = abs(vertical.end - vertical.start)
                graph_height = round(body_height * min(1.0, span / resolved_units_per_page))
                if graph_height < _MIN_AUTOMATIC_FIXED_FIT_GRAPH_HEIGHT_PX:
                    language = job.output_language or (
                        context.language if context is not None else AppLanguage.RU
                    )
                    raise ValueError({
                        AppLanguage.RU: (
                            "График Auto Fit слишком короткий при текущем масштабе; "
                            "приблизьте выбранный диапазон или задайте интервал страницы вручную"
                        ),
                        AppLanguage.KK: (
                            "Ағымдағы масштабта Auto Fit графигі тым қысқа; "
                            "таңдалған аралықты үлкейтіңіз немесе бет аралығын қолмен белгілеңіз"
                        ),
                        AppLanguage.EN: (
                            "Automatic Fit graph is too short at the current zoom; "
                            "zoom into the selected range or set a manual page interval"
                        ),
                    }[language])
        axis_label = widget.printable_vertical_label
        axis_unit = widget.printable_vertical_unit
    else:
        vertical_pages = (PrintPageSlice(None, None, 1, 1),)
        axis_label = ""
        axis_unit = ""

    media = job.page.media_dimensions(
        source_width,
        target_content_height or source_height,
    )
    continuations = build_horizontal_continuations(
        source_width_px=float(source_width),
        available_width_mm=media.content_width_mm,
        scale_mode=job.page.scale_mode,
        overlap_mm=(
            job.page.continuation_overlap_mm
            if job.page.scale_mode is PrintScaleMode.ACTUAL_SIZE
            else 0.0
        ),
        preferred_breaks_px=preferred_breaks,
    )
    add_column_header_pages = (
        isinstance(widget, TabletView)
        and bool(widget.printable_tracks())
        and job.repeat_column_header_at_bottom
    )
    total = len(vertical_pages) * len(continuations) + int(separate_passport_page)
    separated_legend_page_count = len(separate_legend_rows) * len(continuations)
    total += separated_legend_page_count
    if add_column_header_pages:
        total += separated_legend_page_count if separate_legend_rows else len(continuations)
    appendix: RockAppendixPlan | None = None
    if job.include_rock_description_appendix:
        if not isinstance(widget, TabletView) or not widget.supports_rock_description_appendix():
            raise ValueError("Full rock descriptions require a tablet on the original metre MD axis")
        if not any(item.definition.kind is TrackKind.TEXT
                   for item in _selected_tablet_tracks(widget, job)):
            raise ValueError("Select a rock-description column before adding the full-text appendix")
        starts = [page.start for page in vertical_pages if page.start is not None]
        ends = [page.end for page in vertical_pages if page.end is not None]
        if not starts or not ends or min(starts) >= max(ends):
            raise ValueError("A nonempty print depth range is required for the appendix")
        language = job.output_language or (context.language if context else AppLanguage.RU)
        entries = widget.printable_rock_description_entries(min(starts), max(ends), language)
        if job.strict_unicode:
            report = preflight_texts([text for entry in entries for text in (entry.text, entry.record_id)])
            if not report.ok:
                raise UnicodePrintError(report.error_message(language=language))
        appendix = build_rock_appendix_plan(
            entries, width_mm=media.content_width_mm,
            height_mm=media.content_height_mm, language=language,
        )
        total += len(appendix.pages)
    if requested_vertical_overlap > 0.0 and total > MAX_PRINT_PAGE_COUNT:
        language = job.output_language or (context.language if context else AppLanguage.RU)
        raise ValueError(_vertical_overlap_error_message(language, total))
    validate_print_page_count(total)
    pages: list[PrintDocumentPage] = []
    index = 1
    if separate_passport_page:
        pages.append(PrintDocumentPage(
            PrintPageSlice(None, None, 1, 1), continuations[0], index, total,
            is_passport_page=True,
        ))
        index += 1
    if separate_legend_rows:
        for rows in separate_legend_rows:
            for continuation in continuations:
                pages.append(PrintDocumentPage(
                    PrintPageSlice(None, None, 1, 1), continuation, index, total,
                    is_column_header_page=True, column_header_rows=rows,
                ))
                index += 1
    for vertical in vertical_pages:
        for continuation in continuations:
            graph_page = PrintDocumentPage(vertical, continuation, index, total)
            if separate_legend_rows:
                graph_page = replace(graph_page, suppress_column_header=True)
            pages.append(graph_page)
            index += 1
    if add_column_header_pages and separate_legend_rows:
        for rows in separate_legend_rows:
            for continuation in continuations:
                pages.append(PrintDocumentPage(
                    PrintPageSlice(None, None, 1, 1), continuation, index, total,
                    is_column_header_page=True, column_header_rows=rows,
                ))
                index += 1
    elif add_column_header_pages:
        header_slice = PrintPageSlice(
            None,
            None,
            len(vertical_pages) + 1,
            len(vertical_pages) + 1,
        )
        for continuation in continuations:
            pages.append(
                PrintDocumentPage(
                    header_slice,
                    continuation,
                    index,
                    total,
                    is_column_header_page=True,
                )
            )
            index += 1
    if appendix is not None:
        appendix_slice = PrintPageSlice(None, None, len(vertical_pages) + 1, len(vertical_pages) + 1)
        for appendix_index in range(len(appendix.pages)):
            pages.append(PrintDocumentPage(
                appendix_slice, continuations[0], index, total,
                rock_appendix_index=appendix_index,
            ))
            index += 1
    return PrintDocumentPlan(
        pages=tuple(pages),
        axis_label=axis_label,
        axis_unit=axis_unit,
        source_width_px=source_width,
        source_height_px=source_height,
        target_content_height_px=target_content_height,
        tablet_page_aspect_ratio=tablet_page_aspect_ratio,
        resolved_units_per_page=resolved_units_per_page,
        tablet_header_height_px=tablet_header_height_px,
        first_page_target_content_height_px=first_page_target_content_height_px,
        first_page_units_per_page=first_page_units_per_page,
        rock_appendix=appendix,
        separated_legend_row_count=separate_legend_rows[-1][1] if separate_legend_rows else None,
        fixed_fit_layout_body_height_px=fixed_fit_layout_body_height_px,
        fit_graph_frame_loss_px=fit_graph_frame_loss_px,
    )


def _vertical_overlap_error_message(language: AppLanguage, page_count: int | None) -> str:
    if page_count is not None:
        return {
            AppLanguage.RU: (
                f"Перекрытие требует {page_count} листов, безопасный предел — {MAX_PRINT_PAGE_COUNT}. "
                "Уменьшите перекрытие или увеличьте интервал страницы."
            ),
            AppLanguage.KK: (
                f"Қабаттасу {page_count} парақты қажет етеді, қауіпсіз шегі — {MAX_PRINT_PAGE_COUNT}. "
                "Қабаттасуды азайтыңыз немесе бет аралығын ұлғайтыңыз."
            ),
            AppLanguage.EN: (
                f"The overlap requires {page_count} sheets, exceeding the safe limit of {MAX_PRINT_PAGE_COUNT}. "
                "Reduce the overlap or increase the page interval."
            ),
        }[language]
    return {
        AppLanguage.RU: (
            "Заданное вертикальное перекрытие не оставляет места для нового интервала "
            "на листе. Уменьшите перекрытие или увеличьте интервал страницы."
        ),
        AppLanguage.KK: (
            "Берілген тік қабаттасу парақта жаңа аралыққа орын қалдырмайды. "
            "Қабаттасуды азайтыңыз немесе бет аралығын ұлғайтыңыз."
        ),
        AppLanguage.EN: (
            "The requested vertical overlap leaves no room for new data on a sheet. "
            "Reduce the overlap or increase the page interval."
        ),
    }[language]


def _planned_full_header_band_height_mm(
    context: PrintDocumentContext | None,
    *,
    content_width_mm: float,
    content_height_mm: float,
) -> float | None:
    if (
        context is None
        or context.header_template is None
        or context.session is None
    ):
        return None
    return masterlog_header_band_mm(context.header_template, content_width_mm, content_height_mm)


def _build_automatic_page_slices(
    *,
    pagination: PrintPaginationSettings,
    current_range: tuple[float, float] | None,
    full_range: tuple[float, float] | None,
    first_units_per_page: float,
    regular_units_per_page: float,
    last_units_per_page: float | None = None,
    single_units_per_page: float | None = None,
    preserve_capacity: bool = False,
    requested_overlap: float | None = None,
) -> tuple[PrintPageSlice, ...]:
    if full_range is None:
        return (PrintPageSlice(None, None, 1, 1),)
    domain_span = abs(float(full_range[1]) - float(full_range[0]))
    selector = replace(
        pagination,
        units_per_page=max(
            domain_span,
            first_units_per_page,
            regular_units_per_page,
            1e-9,
        ),
        auto_units_per_page=False,
        overlap=0.0,
    )
    selected = build_page_slices(
        pagination=selector,
        current_range=current_range,
        full_range=full_range,
    )
    if not selected or not selected[0].has_vertical_range:
        return selected
    assert selected[0].start is not None and selected[0].end is not None
    start = float(selected[0].start)
    end = float(selected[0].end)
    if end <= start:
        return (PrintPageSlice(start, end, 1, 1),)

    overlap = pagination.overlap if requested_overlap is None else requested_overlap
    if overlap > 0.0 and pagination.range_mode is not PrintRangeMode.CURRENT:
        raw = list(overlapping_page_ranges(
            start, end,
            first_units_per_page=max(first_units_per_page, 1e-9),
            regular_units_per_page=max(regular_units_per_page, 1e-9),
            overlap=overlap,
            last_units_per_page=last_units_per_page,
            single_units_per_page=single_units_per_page,
        ))
    elif last_units_per_page is not None and single_units_per_page is not None:
        raw = list(
            reserved_ending_page_ranges(
                start,
                end,
                first_units_per_page=max(first_units_per_page, 1e-9),
                regular_units_per_page=max(regular_units_per_page, 1e-9),
                last_units_per_page=max(last_units_per_page, 1e-9),
                single_units_per_page=max(single_units_per_page, 0.0),
            )
        )
    else:
        raw = list(
            balanced_automatic_page_ranges(
                start,
                end,
                first_units_per_page=max(first_units_per_page, 1e-9),
                regular_units_per_page=max(regular_units_per_page, 1e-9),
                preserve_capacity=preserve_capacity,
            )
        )
    total = len(raw)
    return tuple(
        PrintPageSlice(page_start, page_end, index + 1, total)
        for index, (page_start, page_end) in enumerate(raw)
    )


def _is_document_graph_page(page: PrintDocumentPage) -> bool:
    return (
        not page.is_passport_page
        and not page.is_column_header_page
        and page.rock_appendix_index is None
        and page.has_vertical_range
    )


def _require_depth_probe_widget(widget: QWidget) -> None:
    if (
        not isinstance(widget, TabletView)
        or widget.vertical_axis_is_time
        or not widget.printable_tracks()
        or widget.printable_vertical_range() is None
    ):
        raise ValueError("Document depth probe requires a tablet with a depth range")


@dataclass(frozen=True, slots=True)
class VerifiedDepthTrack:
    track_index: int
    track_id: str
    maximum_error_mm: float
    samples_mm: tuple[tuple[float, float], ...]


def physical_depth_verification_probe(
    widget: TabletView,
    page: PrintDocumentPage,
    document_plan: PrintDocumentPlan,
    physical_plan: PhysicalDepthPlan,
    *,
    device_dpi_y: float,
    tolerance_mm: float,
    receive: Callable[[PrintDocumentPage, tuple[VerifiedDepthTrack, ...]], None],
) -> PageDepthCoordinateProbe:
    """Verify one submitted graph page against an independent physical plan.

    This does not change page geometry or certify an entire document or printer.
    A caller must invoke it for every graph page it intends to verify.
    """
    _require_depth_probe_widget(widget)
    validate_physical_depth_axis(
        physical_plan, axis_type=widget.printable_depth_axis_type,
        depth_unit=widget.printable_vertical_unit,
    )
    validate_physical_depth_axis(
        physical_plan, axis_type=widget.printable_depth_axis_type,
        depth_unit=document_plan.axis_unit,
    )
    if (
        not _is_document_graph_page(page)
        or not 1 <= page.index <= document_plan.page_count
        or document_plan.pages[page.index - 1] != page
        or page.vertical.total != len(physical_plan.pages)
        or not 1 <= page.vertical.index <= len(physical_plan.pages)
    ):
        raise ValueError("Document graph page does not match the physical depth plan")
    physical_page = physical_plan.pages[page.vertical.index - 1]
    if (page.start, page.end) != (physical_page.top_depth, physical_page.bottom_depth):
        raise ValueError("Document interval differs from the physical depth plan")
    if (
        isinstance(tolerance_mm, bool)
        or not isinstance(tolerance_mm, (float, int))
        or not isfinite(tolerance_mm)
        or not 0.0 < tolerance_mm < physical_page.graph_height_mm / 4.0
    ):
        raise ValueError("Physical depth verification requires a positive, sufficiently fine tolerance")
    if not callable(receive):
        raise ValueError("Physical depth verification requires a receiver")
    top, bottom = physical_page.top_depth, physical_page.bottom_depth
    midpoint = top + (bottom - top) / 2.0
    if not top < midpoint < bottom:
        raise ValueError("Physical depth page has no representable interior sample")
    values = (top, midpoint, bottom)

    def verify(coordinates: tuple[PageDepthCoordinates, ...]) -> None:
        if (
            not coordinates
            or len({item.track_index for item in coordinates}) != len(coordinates)
            or len({item.track_id for item in coordinates}) != len(coordinates)
        ):
            raise ValueError("Missing or duplicate graph column measurements")
        results = []
        for item in coordinates:
            if tuple(depth for depth, _ in item.samples_mm) != values:
                raise ValueError("Measured depths differ from the verification request")
            error = validate_physical_depth_coordinates(
                physical_plan, page_index=page.vertical.index,
                samples=item.samples_mm, tolerance_mm=tolerance_mm,
            )
            results.append(VerifiedDepthTrack(item.track_index, item.track_id, error, item.samples_mm))
        # Each individual graph can have the correct slope but still be shifted
        # relative to its neighbours on the same physical sheet.
        for sample_index in range(len(values)):
            ordinates = [item.samples_mm[sample_index][1] for item in coordinates]
            if max(ordinates) - min(ordinates) > tolerance_mm:
                raise ValueError("Measured depth coordinates are not aligned across graph columns")
        receive(page, tuple(results))

    return PageDepthCoordinateProbe(values, device_dpi_y, verify)


def paint_document_pages(
    widget: QWidget,
    painter: QPainter,
    page_device,
    page_rect: QRectF,
    *,
    job: PrintJobSettings,
    context: PrintDocumentContext,
    high_quality: bool = True,
    first_page: int | None = None,
    last_page: int | None = None,
    depth_probe_factory: Callable[[PrintDocumentPage, PrintDocumentPlan], PageDepthCoordinateProbe] | None = None,
) -> PrintDocumentPlan:
    """Paint selected sheets, optionally measuring each actual graph page.

    The factory receives original document page metadata, including the vertical
    interval and horizontal continuation. It must supply the explicit samples
    and DPI in device coordinates. It is never called for passport, legend or
    appendix sheets. Default output and range restoration are unchanged.
    """
    if depth_probe_factory is not None:
        _require_depth_probe_widget(widget)
    plan = build_document_plan(widget, job, context=context)
    _paint_document_plan(
        widget, painter, page_device, page_rect, plan=plan, job=job, context=context,
        high_quality=high_quality, first_page=first_page, last_page=last_page,
        depth_probe_factory=depth_probe_factory,
    )
    return plan


def _paint_document_plan(
    widget: QWidget,
    painter: QPainter,
    page_device,
    page_rect: QRectF,
    *,
    plan: PrintDocumentPlan,
    job: PrintJobSettings,
    context: PrintDocumentContext,
    high_quality: bool,
    first_page: int | None = None,
    last_page: int | None = None,
    depth_probe_factory: Callable[[PrintDocumentPage, PrintDocumentPlan], PageDepthCoordinateProbe] | None = None,
) -> None:
    """Paint an already resolved plan without repeating planning or range changes."""
    selected = tuple(
        page
        for page in plan.pages
        if (first_page is None or page.index >= first_page)
        and (last_page is None or page.index <= last_page)
    )
    if not selected:
        raise ValueError("Выбранный диапазон страниц не содержит страниц для печати")

    with _preserve_tablet_range(widget):
        for output_index, page in enumerate(selected):
            if output_index > 0 and not page_device.newPage():
                raise RuntimeError("Принтер/PDF не смог создать следующую страницу")
            _apply_page_range(widget, page)
            depth_probe = None
            if depth_probe_factory is not None and _is_document_graph_page(page):
                depth_probe = depth_probe_factory(page, plan)
                if not isinstance(depth_probe, PageDepthCoordinateProbe):
                    raise ValueError("Depth probe factory must return a page probe")
            paint_document_page(
                widget,
                painter,
                page_rect,
                page=page,
                plan=plan,
                job=job,
                context=context,
                high_quality=high_quality,
                depth_probe=depth_probe,
            )


@dataclass(frozen=True, slots=True)
class VerifiedDepthSheet:
    page: PrintDocumentPage
    tracks: tuple[VerifiedDepthTrack, ...]


@dataclass(frozen=True, slots=True)
class VerifiedDepthDocument:
    document_plan: PrintDocumentPlan
    physical_plan: PhysicalDepthPlan
    sheets: tuple[VerifiedDepthSheet, ...]
    tolerance_mm: float

    @property
    def maximum_error_mm(self) -> float:
        return max(track.maximum_error_mm for sheet in self.sheets for track in sheet.tracks)


def _physical_document_graph_pages(
    plan: PrintDocumentPlan, physical: PhysicalDepthPlan,
) -> tuple[PrintDocumentPage, ...]:
    if any(page.index != index or page.total != plan.page_count
           for index, page in enumerate(plan.pages, 1)):
        raise ValueError("Invalid document page numbering")
    graph_pages = tuple(page for page in plan.pages if _is_document_graph_page(page))
    if not graph_pages or not physical.pages:
        raise ValueError("Physical depth verification requires graph pages")
    continuations = tuple(page.continuation for page in graph_pages if page.vertical.index == 1)
    if (
        not continuations
        or tuple(part.index for part in continuations) != tuple(range(1, len(continuations) + 1))
        or any(part.total != len(continuations) for part in continuations)
    ):
        raise ValueError("Incomplete horizontal continuations in the physical document")
    # Check cardinality before traversing the interval/continuation product.
    mismatch = "Document graph pages do not completely match the physical depth plan"
    if len(graph_pages) != len(physical.pages) * len(continuations):
        raise ValueError(mismatch)
    for offset, page in enumerate(graph_pages):
        row, column = divmod(offset, len(continuations))
        expected = physical.pages[row]
        if (
            page.vertical.index != expected.index
            or page.vertical.total != expected.total
            or page.start != expected.top_depth
            or page.end != expected.bottom_depth
            or page.continuation != continuations[column]
        ):
            raise ValueError(mismatch)
    return graph_pages


def paint_verified_document_pages(
    widget: TabletView,
    painter: QPainter,
    page_device,
    page_rect: QRectF,
    *,
    job: PrintJobSettings,
    context: PrintDocumentContext,
    physical_plan: PhysicalDepthPlan,
    device_dpi_y: float,
    tolerance_mm: float,
    high_quality: bool = True,
) -> VerifiedDepthDocument:
    """Render the full document and verify every submitted graph sheet.

    The existing renderer determines actual geometry; the independent physical
    plan is a verification requirement, not a request to change that geometry.
    No result is returned after incomplete or failed rendering, and subset
    printing cannot be used as evidence of the whole document. Device finalization
    and calibration remain the caller's responsibility.
    """
    _require_depth_probe_widget(widget)
    # Reject invalid independent geometry before any page is submitted, including
    # a separate passport that would be painted before the first graph probe.
    validate_physical_depth_plan(physical_plan)
    plan = build_document_plan(widget, job, context=context)
    expected = _physical_document_graph_pages(plan, physical_plan)
    evidence: list[VerifiedDepthSheet] = []
    group_bounds: dict[int, tuple[tuple[float, float], ...]] = {}

    def receive(page: PrintDocumentPage, tracks: tuple[VerifiedDepthTrack, ...]) -> None:
        if len(evidence) >= len(expected) or page != expected[len(evidence)]:
            raise ValueError("Unexpected or duplicate verified graph sheet")
        # Compare the full envelope across all columns and horizontal parts of
        # one vertical interval; checking only one reference column could hide
        # shifts on opposite sides of that reference.
        bounds = tuple(
            (min(track.samples_mm[i][1] for track in tracks),
             max(track.samples_mm[i][1] for track in tracks))
            for i in range(len(tracks[0].samples_mm))
        )
        previous = group_bounds.get(page.vertical.index)
        if previous is not None:
            bounds = tuple((min(a, c), max(b, d))
                           for (a, b), (c, d) in zip(previous, bounds, strict=True))
        if any(upper - lower > tolerance_mm for lower, upper in bounds):
            raise ValueError("Depth coordinates differ between horizontal continuations")
        group_bounds[page.vertical.index] = bounds
        evidence.append(VerifiedDepthSheet(page, tracks))

    # Resolve every graph probe before submitting the first sheet. A wrong axis,
    # invalid device DPI or too-coarse tolerance on a short final interval must
    # not discover the invalid request only after earlier sheets were rendered.
    probes = {
        page.index: physical_depth_verification_probe(
            widget, page, plan, physical_plan, device_dpi_y=device_dpi_y,
            tolerance_mm=tolerance_mm, receive=receive,
        )
        for page in expected
    }

    def make_probe(page: PrintDocumentPage, document: PrintDocumentPlan) -> PageDepthCoordinateProbe:
        if document is not plan or len(evidence) >= len(expected) or page != expected[len(evidence)]:
            raise ValueError("Missing or out-of-order graph sheet measurements")
        # Keep the live-axis check at actual submission as well; a detached PDF
        # clone is stable, but other diagnostic callers may own a live tablet.
        _require_depth_probe_widget(widget)
        validate_physical_depth_axis(
            physical_plan, axis_type=widget.printable_depth_axis_type,
            depth_unit=widget.printable_vertical_unit,
        )
        return probes[page.index]

    _paint_document_plan(
        widget, painter, page_device, page_rect, plan=plan, job=job, context=context,
        high_quality=high_quality, depth_probe_factory=make_probe,
    )
    if tuple(sheet.page for sheet in evidence) != expected:
        raise ValueError("Incomplete physical depth document measurements")
    return VerifiedDepthDocument(plan, physical_plan, tuple(evidence), tolerance_mm)


def _page_target_content_height(
    plan: PrintDocumentPlan,
    page: PrintDocumentPage,
) -> int | None:
    """Return a page-specific hidden viewport without changing widths."""

    target = plan.target_content_height_px
    if page.is_column_header_page:
        return target
    regular_units = plan.resolved_units_per_page
    if (
        target is None
        or regular_units is None
        or regular_units <= 0.0
        or not page.has_vertical_range
    ):
        return target

    header_height = max(0, int(plan.tablet_header_height_px or 0))
    capacity = regular_units
    page_target = target
    if (
        page.vertical.index == 1
        and plan.first_page_target_content_height_px is not None
        and plan.first_page_units_per_page is not None
    ):
        page_target = plan.first_page_target_content_height_px
        capacity = plan.first_page_units_per_page

    assert page.start is not None and page.end is not None
    page_span = abs(float(page.end) - float(page.start))
    if page_span <= 0.0 or page_span >= capacity * 0.999:
        return page_target
    body_height = max(1, int(page_target) - header_height)
    frame_loss = min(plan.fit_graph_frame_loss_px, body_height - 1)
    partial_body_height = frame_loss + max(
        1, round((body_height - frame_loss) * page_span / capacity),
    )
    return header_height + partial_body_height


def paint_document_page(
    widget: QWidget,
    painter: QPainter,
    page_rect: QRectF,
    *,
    page: PrintDocumentPage,
    plan: PrintDocumentPlan,
    job: PrintJobSettings,
    context: PrintDocumentContext,
    high_quality: bool = True,
    depth_probe: PageDepthCoordinateProbe | None = None,
) -> None:
    if depth_probe is not None:
        _require_depth_probe_widget(widget)
        if not _is_document_graph_page(page):
            raise ValueError("Depth probe requires a document graph page")
        assert page.start is not None and page.end is not None
        if not page.start <= depth_probe.values[0] < depth_probe.values[-1] <= page.end:
            raise ValueError("Depth probe samples must lie within the planned page interval")
    if page_rect.width() <= 0 or page_rect.height() <= 0:
        raise ValueError("Недопустимая область страницы")

    localizer = Localizer.create(context.language)
    if page.rock_appendix_index is not None:
        if plan.rock_appendix is None:
            raise ValueError("Missing planned full-text appendix")
        appendix_footer_text = (
            localizer.text("print_center.page_number", page=page.index, total=page.total)
            if job.pagination.show_page_numbers else ""
        )
        paint_rock_appendix_page(painter, page_rect, plan.rock_appendix,
                                 page.rock_appendix_index, footer=appendix_footer_text)
        return
    if plan.separated_legend_row_count is not None:
        if (
            not isinstance(widget, TabletView)
            or max((item.widget.print_curve_header_row_count
                    for item in _selected_tablet_tracks(widget, job)), default=0)
            != plan.separated_legend_row_count
        ):
            raise ValueError("Column legend rows changed since print planning")
    simple_header_height, footer_height = _band_heights(painter, page_rect)
    vertical_gap = _vertical_gap_height(painter)
    if page.is_passport_page:
        if context.header_template is None or context.session is None:
            raise ValueError("Missing planned Masterlog passport")
        footer = QRectF(
            page_rect.left(), page_rect.bottom() - footer_height,
            page_rect.width(), footer_height,
        )
        cover = QRectF(
            page_rect.left(), page_rect.top(), page_rect.width(),
            max(1.0, footer.top() - page_rect.top() - vertical_gap / 2.0),
        )
        painter.save()
        try:
            painter.fillRect(page_rect, Qt.GlobalColor.white)
            paint_masterlog_header(
                painter, cover,
                _print_header_template(
                    context.header_template, unfixed_vertical_scale=True,
                    language=context.language,
                ),
                context.session, language=context.language,
            )
            _paint_footer(
                painter, footer, page=page,
                show_page_numbers=job.pagination.show_page_numbers,
                localizer=localizer,
            )
        finally:
            painter.restore()
        return
    paint_full_header = _should_paint_full_header(job, page, context)
    # Reserve the same document-header band across every horizontal part of
    # the first depth group, even if the full passport is printed only once.
    reserve_full_header = paint_full_header or (
        isinstance(widget, TabletView)
        and page.continuation.total > 1
        and page.vertical.index == 1
        and not plan.pages[0].is_passport_page
        and context.session is not None
    )
    header_height = (
        _print_header_band_height(painter, page_rect, context.header_template)
        if reserve_full_header and context.header_template is not None
        else simple_header_height
    )
    header = QRectF(page_rect.left(), page_rect.top(), page_rect.width(), header_height)
    footer = QRectF(
        page_rect.left(),
        page_rect.bottom() - footer_height,
        page_rect.width(),
        footer_height,
    )
    body = QRectF(
        page_rect.left(),
        header.bottom() + vertical_gap / 2.0,
        page_rect.width(),
        max(1.0, footer.top() - header.bottom() - vertical_gap),
    )

    range_text = _page_range_text(widget, page, plan, job, localizer)
    if page.column_header_rows is not None:
        start, end = page.column_header_rows
        label = {
            AppLanguage.RU: "Легенда колонок · строки",
            AppLanguage.KK: "Бағандар аңызы · жолдар",
            AppLanguage.EN: "Column legend · rows",
        }[context.language]
        range_text = f"{label} {start + 1}–{end}"
    continuation_text = _continuation_text(page, localizer)
    right_text = " · ".join(part for part in (range_text, continuation_text) if part)

    painter.save()
    try:
        painter.fillRect(page_rect, Qt.GlobalColor.white)
        if (
            paint_full_header
            and context.header_template is not None
            and context.session is not None
        ):
            paint_masterlog_header(
                painter,
                header,
                _print_header_template(
                    context.header_template,
                    unfixed_vertical_scale=isinstance(widget, TabletView),
                    language=context.language,
                ),
                context.session,
                language=context.language,
            )
        else:
            _paint_header(
                painter,
                header,
                title=("" if isinstance(widget, TabletView) and (
                    context.header_template is not None
                    or context.title == localizer.text("tab.tablet")
                ) else context.title),
                range_text=right_text,
            )
        page_target_height = _page_target_content_height(plan, page)
        headerless_graph_body_height = (
            max(1, page_target_height - (plan.tablet_header_height_px or 0))
            if page.suppress_column_header and page_target_height is not None
            else None
        )
        paint_widget_page(
            widget,
            painter,
            body,
            fit_form_columns=job.page.effective_fit_form_columns,
            scale_mode=job.page.scale_mode,
            continuation=page.continuation,
            high_quality=high_quality,
            show_column_header=_should_paint_column_header_at_top(page),
            repeat_column_header_at_bottom=False,
            column_header_only=_should_paint_column_header_only(job, page),
            column_header_rows=page.column_header_rows,
            headerless_graph_body_height=(
                headerless_graph_body_height if page.column_header_rows is None else None
            ),
            included_track_ids=job.included_track_ids,
            included_value_annotation_ids=job.included_value_annotation_ids,
            grid_print_overrides=job.grid_print_overrides,
            target_content_height=page_target_height,
            layout_content_height=plan.target_content_height_px,
            fixed_fit_layout_body_height=plan.fixed_fit_layout_body_height_px,
            page_aspect_ratio=plan.tablet_page_aspect_ratio,
            depth_probe=depth_probe,
        )
        _paint_footer(
            painter,
            footer,
            page=page,
            show_page_numbers=job.pagination.show_page_numbers,
            localizer=localizer,
        )
    finally:
        painter.restore()


def _print_header_template(
    template: MasterlogTemplate,
    *,
    unfixed_vertical_scale: bool = False,
    language: AppLanguage = AppLanguage.RU,
) -> MasterlogTemplate:
    """Preserve authored geometry; do not publish an unverified depth scale.

    The universal tablet renderer uses interval-per-page and fit/actual WIDTH.
    Neither mode guarantees a physical vertical 1:N. A saved header field (or
    its default 1:500) must not be mistaken for a measured engineering scale.
    The source form, its saved values and the direct Masterlog renderer remain
    unchanged. This output-only label is not a physical-scale implementation.
    """

    prepared = deepcopy(template)
    if unfixed_vertical_scale:
        values = template_header_values(prepared)
        values["header.scale"] = {
            AppLanguage.RU: "Не фиксирован",
            AppLanguage.KK: "Бекітілмеген",
            AppLanguage.EN: "Not fixed",
        }[language]
        prepared.properties["header_fields"] = values
    return prepared


def _should_paint_full_header(
    job: PrintJobSettings,
    page: PrintDocumentPage,
    context: PrintDocumentContext,
) -> bool:
    if context.header_template is None or context.session is None:
        return False
    return (
        job.header_placement is PrintHeaderPlacement.EVERY_PAGE
        or page.index == 1
    )


def _should_paint_column_header_only(
    job: PrintJobSettings,
    page: PrintDocumentPage,
) -> bool:
    return page.is_column_header_page and (
        job.repeat_column_header_at_bottom or page.column_header_rows is not None
    )


def _should_paint_column_header_at_top(page: PrintDocumentPage) -> bool:
    # Split sheets may be read independently and their curves may not exist
    # on page one. Give every horizontal continuation its own local legend.
    # Preserve the existing single-width, assembled-roll header policy.
    return not page.is_column_header_page and not page.is_passport_page and not page.suppress_column_header and (
        page.vertical.index == 1 or page.continuation.total > 1
    )


def _point_rule_width(painter: QPainter, points: float) -> float:
    """Convert physical rule thickness into this document's device-pixel coordinates."""
    device = painter.device()
    dpi = float(device.logicalDpiY()) if device is not None else 72.0
    return points * dpi / 72.0


def _prepare_text_coordinates(painter: QPainter, rect: QRectF) -> tuple[QRectF, float]:
    """Share physical-point metrics and drawing; previews keep pixel coordinates."""
    device = painter.device()
    if not isinstance(device, QPagedPaintDevice):
        return rect, 1.0
    scale = device.logicalDpiY() / 72.0
    if scale <= 0:
        raise ValueError("Paged paint device DPI must be positive")
    painter.scale(scale, scale)
    return QRectF(rect.x() / scale, rect.y() / scale, rect.width() / scale, rect.height() / scale), scale


def _paint_header(painter: QPainter, rect: QRectF, *, title: str, range_text: str) -> None:
    visual = modern_oilfield_report_profile()
    painter.save()
    try:
        padding = _point_rule_width(painter, visual.layout.card_padding_pt)
        rule_width = _point_rule_width(painter, visual.layout.thin_rule_pt)
        rect, coordinate_scale = _prepare_text_coordinates(painter, rect)
        painter.setPen(QColor(visual.palette.text))
        range_font = point_coordinate_font(visual.typography.body_pt, text=range_text, paint_device=painter.device())
        range_metrics = QFontMetricsF(range_font, painter.device())
        right_width = (
            range_metrics.horizontalAdvance(range_text)
            + padding / coordinate_scale
            if range_text else 0.0
        )
        painter.setFont(
            point_coordinate_font(visual.typography.subtitle_pt, bold=True, text=f"{title} {range_text}", paint_device=painter.device())
        )
        metrics = QFontMetricsF(painter.font(), painter.device())
        title_rect = QRectF(
            rect.left(), rect.top(), max(1.0, rect.width() - right_width), rect.height()
        )
        title_text = metrics.elidedText(title, Qt.TextElideMode.ElideRight, title_rect.width())
        painter.drawText(
            title_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            title_text,
        )
        if range_text:
            painter.setFont(range_font)
            painter.drawText(
                rect,
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                range_text,
            )
        painter.setPen(QPen(QColor(visual.palette.border_strong), rule_width / coordinate_scale))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())
    finally:
        painter.restore()



def _paint_footer(
    painter: QPainter,
    rect: QRectF,
    *,
    page: PrintDocumentPage,
    show_page_numbers: bool,
    localizer: Localizer,
) -> None:
    visual = modern_oilfield_report_profile()
    painter.save()
    try:
        padding = _point_rule_width(painter, visual.layout.card_padding_pt)
        rule_width = _point_rule_width(painter, visual.layout.thin_rule_pt)
        rect, coordinate_scale = _prepare_text_coordinates(painter, rect)
        painter.setPen(QPen(QColor(visual.palette.border_strong), rule_width / coordinate_scale))
        painter.drawLine(rect.topLeft(), rect.topRight())
        painter.setPen(QColor(visual.palette.text_muted))
        page_text = (
            localizer.text("print_center.page_number", page=page.index, total=page.total)
            if show_page_numbers
            else ""
        )
        painter.setFont(
            point_coordinate_font(visual.typography.footer_pt, bold=True, text=f"{visual.brand_wordmark} {page_text}", paint_device=painter.device())
        )
        metrics = QFontMetricsF(painter.font(), painter.device())
        number_width = (
            metrics.horizontalAdvance(page_text)
            + padding / coordinate_scale
            if page_text else 0.0
        )
        brand_rect = QRectF(
            rect.left(), rect.top(), max(1.0, rect.width() - number_width), rect.height()
        )
        painter.drawText(
            brand_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            metrics.elidedText(
                visual.brand_wordmark, Qt.TextElideMode.ElideRight, brand_rect.width()
            ),
        )
        if show_page_numbers:
            painter.drawText(
                rect,
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                page_text,
            )
    finally:
        painter.restore()



def _page_range_text(
    widget: QWidget,
    page: PrintDocumentPage,
    plan: PrintDocumentPlan,
    job: PrintJobSettings,
    localizer: Localizer,
) -> str:
    if not job.pagination.show_page_range or not page.has_vertical_range:
        return ""
    assert page.start is not None and page.end is not None
    if isinstance(widget, TabletView):
        start = widget.format_vertical_value(page.start)
        end = widget.format_vertical_value(page.end)
    else:
        suffix = f" {plan.axis_unit}" if plan.axis_unit else ""
        start = f"{page.start:g}{suffix}"
        end = f"{page.end:g}{suffix}"
    label = plan.axis_label or localizer.text("print.depth")
    return localizer.text("print_center.page_range", axis=label, start=start, end=end)


def _continuation_text(page: PrintDocumentPage, localizer: Localizer) -> str:
    if page.continuation.total <= 1:
        return ""
    return localizer.text(
        "print_center.continuation",
        part=page.continuation.index,
        total=page.continuation.total,
    )


def _print_header_band_height(
    painter: QPainter, page_rect: QRectF, template: MasterlogTemplate
) -> float:
    dpi = max(72, painter.device().logicalDpiY()) if painter.device() is not None else 96
    px_per_mm = dpi / 25.4
    return masterlog_header_band_mm(
        template, page_rect.width() / px_per_mm, page_rect.height() / px_per_mm,
    ) * px_per_mm


def _vertical_gap_height(painter: QPainter) -> float:
    """Return the same physical inter-band gap used by pagination planning."""

    dpi = max(72, painter.device().logicalDpiY()) if painter.device() is not None else 96
    return PRINT_VERTICAL_GAP_MM * dpi / 25.4


def _band_heights(painter: QPainter, page_rect: QRectF) -> tuple[float, float]:
    dpi = max(72, painter.device().logicalDpiY()) if painter.device() is not None else 96
    millimeter = dpi / 25.4
    # Match printable_tablet_body_height_mm at Fit and 100%. Scaling the
    # margins with roll length consumes space already assigned to graph rows.
    # Keep the upper bounds for unusually short custom sheets.
    header = PRINT_SIMPLE_HEADER_MM * millimeter
    footer = PRINT_FOOTER_MM * millimeter
    return min(header, page_rect.height() * 0.12), min(footer, page_rect.height() * 0.10)


def _apply_page_range(widget: QWidget, page: PrintDocumentPage) -> None:
    if isinstance(widget, TabletView) and page.has_vertical_range:
        assert page.start is not None and page.end is not None
        widget.set_visible_depth(page.start, page.end)


@contextmanager
def _preserve_tablet_range(widget: QWidget) -> Iterator[None]:
    if not isinstance(widget, TabletView):
        yield
        return
    original = widget.visible_depth_range
    try:
        yield
    finally:
        if original is not None:
            widget.set_visible_depth(*original)
