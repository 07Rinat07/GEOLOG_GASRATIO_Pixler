from __future__ import annotations

from geoworkbench.printing.masterlog_document_control import MasterlogDocumentControlLayout, masterlog_document_control_layout
from geoworkbench.printing.unicode_support import print_font
from geoworkbench.printing.rock_description_presentation import (
    rock_description_is_rich_text, rock_description_plain_text,
)
from geoworkbench.services.lba_standard import lba_color_code
import os
import tempfile
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from collections.abc import Sequence
from typing import Protocol

import pymupdf as fitz
import numpy as np
from PySide6.QtCore import QLineF, QMarginsF, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPageLayout,
    QPageSize,
    QPainter,
    QPainterPath,
    QPdfWriter,
    QPen,
    QTextDocument,
)
from PySide6.QtPrintSupport import QPrinter

from geoworkbench.domain.stratigraphy_presentation import (
    stratigraphy_text_angle,
    stratigraphy_text_position_fraction,
)
from geoworkbench.domain.models import (
    CurveData,
    CuttingsSample,
    Dataset,
    LithologyInterval,
    MasterlogColumnTemplate,
    MasterlogCurveStyle,
    MasterlogHeaderElement,
    MasterlogTemplate,
    StratigraphyInterval,
)
from geoworkbench.domain.localized_content import localized_text
from geoworkbench.project.lithotype_catalog_controller import (
    CatalogLithotype,
    LithotypeCatalogController,
)
from geoworkbench.project.session import ProjectSession
from geoworkbench.project.annotation_schema import (
    AnnotationAnchor,
    AnnotationKind,
    AnnotationStyle,
    annotation_from_canvas,
    annotation_matches_scope,
    annotation_scope_id_for_session,
    is_annotation_object,
)
from geoworkbench.project.stratigraphy_controller import stratigraphy_rank_order
from geoworkbench.printing.header_catalog import header_layout_orientation
from geoworkbench.printing.header_fields import resolve_header_asset_ref, resolve_header_field
from geoworkbench.printing.image_asset_rendering import draw_image_asset
from geoworkbench.printing.lba_visuals import (
    LBA_TYPE_STYLES,
    lba_intensity_name,
    normalized_lba_intensity,
    resolve_lba_type_style,
)
from geoworkbench.printing.masterlog_output import MasterlogOutputSettings
from geoworkbench.printing.report_visual_system import (
    REPORT_BRAND_WORDMARK,
    modern_oilfield_report_profile,
)
from geoworkbench.printing.text_rendering import (
    column_heading_height,
    draw_oriented_text,
)
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.services.curve_point_presentation import uses_curve_point_presentation
from geoworkbench.services.gas_curve_presentation import (
    GAS_PRINT_POINT_RADIUS_PT,
    select_gas_scatter_samples,
)
from geoworkbench.services.report_passport import ReportPassport
from geoworkbench.services.report_output_transaction import (
    ReportOverwriteConsent,
    execute_report_output_transaction,
)
from geoworkbench.services.interval_overlap_index import IntervalOverlapIndex
from geoworkbench.services.las_parameter_resolver import LasParameterResolver
from geoworkbench.tablet.annotation_layout import LayoutRect, layout_annotation
from geoworkbench.tablet.grid_geometry import (
    DEFAULT_DEPTH_GRID_MAJOR_STEP,
    DEFAULT_GRID_MAJOR_DIVISIONS,
    DEFAULT_GRID_MINOR_DIVISIONS,
    aligned_engineering_grid_lines,
    normalized_grid_lines,
)
from geoworkbench.tablet.lithology_legend import (
    LithologyLegendEntry,
    build_lithology_legend_from_ids,
)
from geoworkbench.tablet.lithology_patterns import masterlog_lithology_brush
from geoworkbench.tablet.sampling import select_visible_samples


def _set_scaled_font_mm(painter: QPainter, font: QFont, size_mm: float) -> None:
    """Set font size in the same millimetre coordinate system as the form.

    ``paint_masterlog`` scales a millimetre canvas to the output device.  A normal
    QFont point size would be scaled a second time by the painter transform and
    produce oversized, clipped text.  Convert the requested local millimetres to
    pre-transform points using the device DPI so text and column geometry scale
    together in preview, PDF, images and physical printing.
    """
    device = painter.device()
    dpi_y = float(device.logicalDpiY()) if device is not None else 96.0
    if not np.isfinite(dpi_y) or dpi_y <= 0.0:
        dpi_y = 96.0
    safe_mm = max(0.25, min(float(size_mm), 50.0))
    font.setPointSizeF(safe_mm * 72.0 / dpi_y)
    # Hinting rounds the tiny pre-transform glyphs and can erase decimal dots
    # before the millimetre canvas is enlarged for preview or PDF.
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    font.setStyleStrategy(QFont.StyleStrategy.ForceOutline)


def _set_scaled_font_points(painter: QPainter, font: QFont, size_points: float) -> None:
    """Set a conventional final point size on the scaled Masterlog canvas."""
    _set_scaled_font_mm(painter, font, float(size_points) * 25.4 / 72.0)


def _set_scaled_unicode_font_points(
    painter: QPainter, text: str, size_points: float, *,
    fit_rect: QRectF | None = None, orientation: str = "horizontal", word_wrap: bool = True,
) -> None:
    font = print_font(size_points, text=text)
    _set_scaled_font_points(painter, font, size_points)
    painter.setFont(font)
    if fit_rect is None or fit_rect.width() <= 0 or fit_rect.height() <= 0:
        return
    width, height = fit_rect.width(), fit_rect.height()
    if orientation != "horizontal":
        width, height = height, width
    measure_rect = QRectF(0, 0, width, height)
    flags = int(Qt.TextFlag.TextDontClip)
    if word_wrap:
        flags |= int(Qt.TextFlag.TextWordWrap)
    # Keep the existing mm font quantization and fit only application-owned defaults.
    for _ in range(12):
        bounds = painter.boundingRect(measure_rect, flags, text)
        factor = min(width / max(0.1, bounds.width()), height / max(0.1, bounds.height()))
        if factor >= 1 or size_points <= 3.5:
            break
        size_points = max(3.5, size_points * factor * 0.98)
        _set_scaled_font_points(painter, font, size_points)
        painter.setFont(font)


class MasterlogRenderError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class _MasterlogRenderContext:
    """Immutable per-print cache for expensive Masterlog source resolution."""

    lithotype_catalog: dict[str, CatalogLithotype]
    curve_bindings: dict[str, str]
    cuttings_index: IntervalOverlapIndex[CuttingsSample]
    lithology_index: IntervalOverlapIndex[LithologyInterval]
    stratigraphy_index: IntervalOverlapIndex[StratigraphyInterval]
    has_sample_calcimetry: bool


def _build_masterlog_render_context(
    template: MasterlogTemplate,
    session: ProjectSession,
) -> _MasterlogRenderContext:
    dataset = session.current_dataset
    well = session.current_well
    cuttings = tuple(well.cuttings) if well is not None else ()
    lithology = tuple(well.lithology) if well is not None else ()
    stratigraphy = tuple(well.stratigraphy) if well is not None else ()
    return _MasterlogRenderContext(
        lithotype_catalog={
            item.lithotype_id: item
            for item in LithotypeCatalogController(session).available()
        },
        curve_bindings=(
            masterlog_curve_bindings(template, dataset)
            if dataset is not None
            else {}
        ),
        cuttings_index=IntervalOverlapIndex.build(cuttings),
        lithology_index=IntervalOverlapIndex.build(lithology),
        stratigraphy_index=IntervalOverlapIndex.build(stratigraphy),
        has_sample_calcimetry=any(
            sample.calcite_percent is not None
            or sample.dolomite_percent is not None
            or sample.total_carbonate_percent is not None
            for sample in cuttings
        ),
    )


class PagedPaintDevice(Protocol):
    def width(self) -> int: ...
    def height(self) -> int: ...
    def pageLayout(self) -> QPageLayout: ...
    def newPage(self) -> bool: ...


MasterlogPrintDevice = QPrinter | QPdfWriter


def _masterlog_column_heading_height(template: MasterlogTemplate) -> float:
    """Return one heading height shared by pagination and every column group."""

    return column_heading_height(template.columns)


def masterlog_size_mm(
    template: MasterlogTemplate,
    session: ProjectSession | None = None,
    *,
    depth_range: tuple[float, float] | None = None,
) -> QSizeF:
    columns_width = sum(column.width_mm for column in template.columns)
    minimum_width = (
        _fixed_page_size_mm(template).width() if template.page_format.casefold() != "roll" else 0.0
    )
    width = max(25.0, columns_width, minimum_width)
    if depth_range is None and session is not None:
        depth_range = masterlog_depth_range(session)
    if depth_range is not None:
        depth_scale = _depth_scale(template)
        body_height = (
            _masterlog_column_heading_height(template)
            + (depth_range[1] - depth_range[0]) * 1000.0 / depth_scale
        )
    else:
        body_height = template.properties.get("body_height_mm", 200.0)
        if not isinstance(body_height, (int, float)) or isinstance(body_height, bool):
            body_height = 200.0
    control = masterlog_document_control_layout(template, session, depth_range, width)
    reserved = control.height_mm + control.footer_height_mm if control is not None else 0.0
    return QSizeF(width, template.header_height_mm + reserved + max(25.0, min(float(body_height), 4955.0)))


def masterlog_page_ranges(
    template: MasterlogTemplate,
    session: ProjectSession,
    settings: MasterlogOutputSettings | None = None,
    *,
    page_size_mm: QSizeF | None = None,
) -> tuple[tuple[float, float], ...]:
    available_range = masterlog_depth_range(session)
    depth_range: tuple[float, float] | None
    if settings is not None:
        if available_range is None:
            raise MasterlogRenderError("Dataset не содержит печатного глубинного интервала")
        if settings.depth_top < available_range[0] or settings.depth_bottom > available_range[1]:
            raise MasterlogRenderError("Интервал выпуска выходит за границы active dataset")
        depth_range = settings.depth_range
    else:
        depth_range = available_range
    if depth_range is None:
        return ()
    if template.page_format.casefold() == "roll":
        return (depth_range,)
    page_size = page_size_mm or _fixed_page_size_mm(template)
    depth_scale = _depth_scale(template)
    control = masterlog_document_control_layout(template, session, depth_range, page_size.width())
    reserved = control.height_mm + control.footer_height_mm if control is not None else 0.0
    plot_height_mm = (
        page_size.height()
        - template.header_height_mm
        - _masterlog_column_heading_height(template)
        - reserved
    )
    if plot_height_mm <= 0:
        raise MasterlogRenderError("Высота шапки не оставляет места для глубинных колонок")
    capacity = plot_height_mm * depth_scale / 1000.0
    top, bottom = depth_range
    ranges: list[tuple[float, float]] = []
    page_top = top
    while page_top < bottom:
        page_bottom = min(bottom, page_top + capacity)
        ranges.append((page_top, page_bottom))
        page_top = page_bottom
    return tuple(ranges)


def masterlog_column_groups(
    template: MasterlogTemplate, page_width_mm: float
) -> tuple[tuple[MasterlogColumnTemplate, ...], ...]:
    if template.page_format.casefold() == "roll" or not template.columns:
        return (tuple(template.columns),)
    groups: list[tuple[MasterlogColumnTemplate, ...]] = []
    current: list[MasterlogColumnTemplate] = []
    current_width = 0.0
    for column in template.columns:
        if column.width_mm > page_width_mm:
            raise MasterlogRenderError(f"Колонка '{column.title}' шире печатной страницы")
        if current and current_width + column.width_mm > page_width_mm:
            groups.append(tuple(current))
            current = []
            current_width = 0.0
        current.append(column)
        current_width += column.width_mm
    if current:
        groups.append(tuple(current))
    return tuple(groups)


def masterlog_page_size_mm(
    template: MasterlogTemplate,
    session: ProjectSession,
    settings: MasterlogOutputSettings | None = None,
) -> QSizeF:
    if template.page_format.casefold() == "roll":
        return masterlog_size_mm(
            template,
            session,
            depth_range=settings.depth_range if settings is not None else None,
        )
    return _fixed_page_size_mm(template)


def masterlog_depth_range(session: ProjectSession | None) -> tuple[float, float] | None:
    dataset = session.current_dataset if session is not None else None
    if dataset is None:
        return None
    try:
        values = np.asarray(dataset.active_index.values, dtype=np.float64)
    except (TypeError, ValueError):
        return None
    finite = values[np.isfinite(values)]
    if finite.size < 2:
        return None
    top, bottom = float(np.min(finite)), float(np.max(finite))
    return (top, bottom) if bottom > top else None


def paint_masterlog(
    painter: QPainter,
    target: QRectF,
    template: MasterlogTemplate,
    session: ProjectSession,
    *,
    depth_range: tuple[float, float] | None = None,
    canvas_size_mm: QSizeF | None = None,
    page_label: str | None = None,
    columns: Sequence[MasterlogColumnTemplate] | None = None,
    language: AppLanguage = AppLanguage.RU,
    _render_context: _MasterlogRenderContext | None = None,
    _document_control: MasterlogDocumentControlLayout | None = None,
) -> None:
    effective_range = depth_range or masterlog_depth_range(session)
    size = canvas_size_mm or masterlog_size_mm(template, session, depth_range=effective_range)
    control = _document_control or masterlog_document_control_layout(template, session, effective_range, size.width(), language)
    header_bottom = template.header_height_mm + (control.height_mm if control is not None else 0.0)
    column_size = size
    if control is not None:
        column_bottom = size.height() - control.footer_height_mm
        if column_bottom <= header_bottom + _masterlog_column_heading_height(template):
            raise MasterlogRenderError("Шапка и реквизиты не оставляют места для глубинных колонок")
        if effective_range is not None:
            desired_bottom = header_bottom + _masterlog_column_heading_height(template) + (
                (effective_range[1] - effective_range[0]) * 1000 / _depth_scale(template)
            )
            column_bottom = min(column_bottom, desired_bottom)
        column_size = QSizeF(size.width(), column_bottom)
    scale = min(target.width() / size.width(), target.height() / size.height())
    painter.save()
    painter.translate(
        target.x() + (target.width() - size.width() * scale) / 2.0,
        target.y() + (target.height() - size.height() * scale) / 2.0,
    )
    painter.scale(scale, scale)
    visual = modern_oilfield_report_profile()
    painter.fillRect(QRectF(0.0, 0.0, size.width(), size.height()), QColor(visual.palette.page))
    painter.setPen(QPen(QColor(visual.palette.border_strong), visual.layout.thin_rule_pt * 25.4 / 72.0))
    painter.drawRect(QRectF(0.0, 0.0, size.width(), size.height()))
    painter.drawLine(
        QLineF(0.0, template.header_height_mm, size.width(), template.header_height_mm)
    )
    render_context = _render_context or _build_masterlog_render_context(
        template,
        session,
    )
    lithotype_catalog = render_context.lithotype_catalog
    for element in template.header_elements:
        _paint_header_element(
            painter,
            element,
            session,
            template,
            effective_range,
            language,
            lithotype_catalog,
        )
    if control is not None:
        _paint_masterlog_document_control(painter, template.header_height_mm, size.width(), control)
    _paint_columns(
        painter,
        template,
        column_size,
        session,
        effective_range,
        columns if columns is not None else template.columns,
        language,
        render_context,
        header_bottom_mm=header_bottom,
    )
    if control is not None:
        _paint_masterlog_control_footer(painter, size, control, page_label or "")
    elif page_label:
        visual = modern_oilfield_report_profile()
        font = print_font(visual.typography.footer_pt, text=f"{REPORT_BRAND_WORDMARK} {page_label}")
        _set_scaled_font_points(painter, font, visual.typography.footer_pt)
        # Keep footer text as a real PDF text object so the canonical brand and
        # page label remain searchable/copyable. The rest of the Masterlog may
        # still use outline rendering for geometry stability at print scale.
        font.setStyleStrategy(QFont.StyleStrategy.PreferDefault)
        painter.setPen(QColor(visual.palette.text_muted))
        footer_y = size.height() - 5.0
        footer_width = max(1.0, size.width() - 4.0)
        brand_width = footer_width * 0.64
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(
            QRectF(2.0, footer_y, brand_width, 4.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            REPORT_BRAND_WORDMARK,
        )
        font.setBold(False)
        painter.setFont(font)
        painter.drawText(
            QRectF(
                2.0 + brand_width,
                footer_y,
                max(1.0, footer_width - brand_width),
                4.0,
            ),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            page_label,
        )
    painter.restore()


def _masterlog_control_font(
    painter: QPainter, *, text: str = "", bold: bool = False, point_size: float | None = None,
) -> QFont:
    # Document-control text must use the validated print family stack rather
    # than the platform/UI default font selected by earlier dialogs.
    font = print_font(text=text, bold=bold)
    size = modern_oilfield_report_profile().typography.table_pt if point_size is None else point_size
    _set_scaled_font_points(painter, font, size)
    font.setBold(bold)
    font.setStyleStrategy(QFont.StyleStrategy.PreferDefault)
    painter.setFont(font)
    return font


def _draw_control_text(
    painter: QPainter, rect: QRectF, text: str, *, right: bool = False, bold: bool = False,
    point_size: float | None = None,
) -> None:
    _masterlog_control_font(painter, text=text, bold=bold, point_size=point_size)
    metrics = QFontMetricsF(painter.font(), painter.device())
    text = metrics.elidedText(" ".join(text.split()), Qt.TextElideMode.ElideRight, max(0.0, rect.width()))
    painter.drawText(rect, (Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft)
                     | Qt.AlignmentFlag.AlignVCenter, text)


def _paint_masterlog_document_control(
    painter: QPainter, top_mm: float, width_mm: float, control: MasterlogDocumentControlLayout,
) -> None:
    painter.save()
    visual = modern_oilfield_report_profile()
    region = QRectF(0, top_mm, width_mm, control.height_mm)
    painter.setClipRect(region, Qt.ClipOperation.IntersectClip)
    painter.fillRect(region, QColor(visual.palette.accent_soft))
    painter.setPen(QColor(visual.palette.accent))
    _draw_control_text(painter, QRectF(2, top_mm, max(0.0, width_mm - 4), control.brand_height_mm), visual.brand_wordmark, bold=True)
    painter.setPen(QColor(visual.palette.text))
    cell_width = max(0.0, (width_mm - 4) / control.columns)
    for index, (label, value) in enumerate(control.rows):
        row, column = divmod(index, control.columns)
        rect = QRectF(2 + column * cell_width, top_mm + control.brand_height_mm + row * control.row_height_mm,
                      max(0.0, cell_width - 2), control.row_height_mm)
        _draw_control_text(painter, rect, f"{label}: {value}" if label else value)
    painter.restore()


def _paint_masterlog_control_footer(
    painter: QPainter, size: QSizeF, control: MasterlogDocumentControlLayout, page_label: str,
) -> None:
    painter.save()
    visual = modern_oilfield_report_profile()
    top = size.height() - control.footer_height_mm
    region = QRectF(0, top, size.width(), control.footer_height_mm)
    painter.setClipRect(region, Qt.ClipOperation.IntersectClip)
    painter.fillRect(region, QColor(visual.palette.page))
    painter.setPen(QPen(QColor(visual.palette.border), visual.layout.thin_rule_pt * 25.4 / 72))
    painter.drawLine(QLineF(0, top, size.width(), top))
    painter.setPen(QColor(visual.palette.text_muted))
    _masterlog_control_font(painter, text=page_label, point_size=visual.typography.footer_pt)
    width = max(0.0, size.width() - 4)
    metrics = QFontMetricsF(painter.font(), painter.device())
    page_width = min(width * 0.4, metrics.horizontalAdvance(page_label) + 2) if page_label else 0
    _draw_control_text(painter, QRectF(2, top + 0.5, max(0.0, width - page_width - 2), 4), visual.brand_wordmark,
                       point_size=visual.typography.footer_pt)
    _draw_control_text(painter, QRectF(2 + width - page_width, top + 0.5, page_width, 4), page_label, right=True,
                       point_size=visual.typography.footer_pt)
    painter.restore()


def masterlog_header_page_size_mm(template: MasterlogTemplate) -> QSizeF:
    """Use the effective catalog orientation even for legacy page flags."""
    if template.page_format.casefold() == "roll":
        # The catalog has no depth range to determine a final roll length.
        return QSizeF(_custom_page_size_mm(template).width(), max(297.0, template.header_height_mm + 180.0))
    size = _fixed_page_size_mm(template)
    authored_landscape = _page_orientation(template) is QPageLayout.Orientation.Landscape
    effective_landscape = header_layout_orientation(template) == "landscape"
    return size if authored_landscape == effective_landscape else size.transposed()


def masterlog_header_band_mm(
    template: MasterlogTemplate, content_width_mm: float, content_height_mm: float,
) -> float:
    """Reserve the same band in page preview, pagination and the print painter."""
    size = masterlog_header_size_mm(template)
    proportional = content_width_mm * size.height() / size.width()
    minimum = min(content_height_mm * 0.08, 15.0)
    return max(minimum, min(proportional, content_height_mm * 0.34))


def masterlog_header_size_mm(template: MasterlogTemplate) -> QSizeF:
    element_right = max(
        (element.x_mm + element.width_mm for element in template.header_elements),
        default=0.0,
    )
    if template.page_format.casefold() == "roll":
        page_width = 0.0
    else:
        page_width = masterlog_header_page_size_mm(template).width()
    element_bottom = max(
        (element.y_mm + element.height_mm for element in template.header_elements),
        default=0.0,
    )
    # Preview already expands an undersized header. Count the same actual
    # bounds before PDF layout so an element cannot bleed into the graph.
    header_height = float(template.header_height_mm)
    if element_bottom > header_height + 1e-6:
        header_height = element_bottom + 2.0
    return QSizeF(
        max(25.0, float(element_right), float(page_width)),
        max(5.0, header_height),
    )


def paint_masterlog_header(
    painter: QPainter,
    target: QRectF,
    template: MasterlogTemplate,
    session: ProjectSession,
    *,
    language: AppLanguage = AppLanguage.RU,
) -> None:
    """Paint only the reusable print-header layer into an arbitrary page band."""

    if target.width() <= 0 or target.height() <= 0:
        raise MasterlogRenderError("Область печатной шапки имеет неверный размер")
    size = masterlog_header_size_mm(template)
    scale = min(target.width() / size.width(), target.height() / size.height())
    lithotype_catalog = {
        item.lithotype_id: item for item in LithotypeCatalogController(session).available()
    }
    painter.save()
    try:
        painter.translate(
            target.left() + (target.width() - size.width() * scale) / 2.0,
            target.top() + (target.height() - size.height() * scale) / 2.0,
        )
        painter.scale(scale, scale)
        canvas = QRectF(0.0, 0.0, size.width(), size.height())
        visual = modern_oilfield_report_profile()
        painter.fillRect(canvas, QColor(visual.palette.page))
        painter.setPen(QPen(QColor(visual.palette.border_strong), visual.layout.thin_rule_pt * 25.4 / 72.0))
        painter.drawRect(canvas)
        depth_range = masterlog_depth_range(session)
        for element in template.header_elements:
            _paint_header_element(
                painter,
                element,
                session,
                template,
                depth_range,
                language,
                lithotype_catalog,
            )
    finally:
        painter.restore()


def export_masterlog_pdf(
    template: MasterlogTemplate,
    session: ProjectSession,
    target: str | Path,
    *,
    overwrite: bool = False,
    settings: MasterlogOutputSettings | None = None,
    passport: ReportPassport | None = None,
    consent: ReportOverwriteConsent | None = None,
) -> Path:
    destination = Path(target)
    if destination.suffix.casefold() != ".pdf":
        raise MasterlogRenderError("Masterlog PDF должен иметь расширение .pdf")
    if passport is not None:
        try:
            transaction = execute_report_output_transaction(
                destination,
                lambda staged: export_masterlog_pdf(
                    template,
                    session,
                    staged,
                    overwrite=False,
                    settings=settings,
                    passport=None,
                ),
                passport,
                overwrite=overwrite,
                single_file_only=True,
                consent=consent,
            )
        except (FileExistsError, MasterlogRenderError):
            raise
        except Exception as exc:
            raise MasterlogRenderError(
                f"Не удалось зафиксировать masterlog PDF и Report Passport: {destination}"
            ) from exc
        return transaction.primary_path
    if consent is not None:
        raise ValueError("Report consent requires a signed Masterlog PDF")
    if destination.exists() and not overwrite:
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    os.close(descriptor)
    temporary = Path(name)
    painter: QPainter | None = None
    try:
        writer = QPdfWriter(str(temporary))
        writer.setPageSize(_page_size(template, session, settings))
        writer.setPageOrientation(_page_orientation(template))
        writer.setPageMargins(QMarginsF(0.0, 0.0, 0.0, 0.0), QPageLayout.Unit.Millimeter)
        writer.setResolution(300)
        writer.setTitle(template.name)
        writer.setCreator(REPORT_BRAND_WORDMARK)
        painter = QPainter()
        if not painter.begin(writer):
            raise MasterlogRenderError("Не удалось запустить masterlog PDF renderer")
        paint_masterlog_pages(painter, writer, template, session, settings=settings)
        if not painter.end():
            raise MasterlogRenderError("Не удалось завершить masterlog PDF renderer")
        if not temporary.exists() or temporary.stat().st_size == 0:
            raise MasterlogRenderError("Не удалось сформировать masterlog PDF")
        _add_masterlog_searchable_text_layer(temporary)
        os.replace(temporary, destination)
    except Exception as exc:
        temporary.unlink(missing_ok=True)
        if isinstance(exc, (FileExistsError, MasterlogRenderError)):
            raise
        raise MasterlogRenderError(
            f"Не удалось экспортировать masterlog PDF: {destination}"
        ) from exc
    finally:
        if painter is not None and painter.isActive():
            painter.end()
    return destination


def _add_masterlog_searchable_text_layer(path: Path) -> None:
    """Add an invisible searchable brand layer without changing visual output."""

    descriptor, name = tempfile.mkstemp(
        prefix=f".{path.name}.text-",
        suffix=".pdf",
        dir=path.parent,
    )
    os.close(descriptor)
    searchable = Path(name)
    try:
        with fitz.open(path) as document:
            if document.page_count < 1:
                raise MasterlogRenderError("Masterlog PDF не содержит страниц")
            for page in document:
                page.insert_text(
                    fitz.Point(12.0, 12.0),
                    REPORT_BRAND_WORDMARK,
                    fontsize=1.0,
                    render_mode=3,
                    overlay=True,
                )
            document.save(searchable, garbage=0, deflate=True)
        if not searchable.exists() or searchable.stat().st_size == 0:
            raise MasterlogRenderError(
                "Не удалось сформировать searchable text layer masterlog PDF"
            )
        os.replace(searchable, path)
    finally:
        searchable.unlink(missing_ok=True)


def configure_masterlog_printer(
    printer: QPrinter,
    template: MasterlogTemplate,
    session: ProjectSession,
    settings: MasterlogOutputSettings | None = None,
) -> None:
    printer.setPageSize(_page_size(template, session, settings))
    printer.setPageOrientation(_page_orientation(template))
    printer.setPageMargins(QMarginsF(0.0, 0.0, 0.0, 0.0), QPageLayout.Unit.Millimeter)
    printer.setFullPage(True)


def render_masterlog_to_printer(
    printer: MasterlogPrintDevice,
    template: MasterlogTemplate,
    session: ProjectSession,
    settings: MasterlogOutputSettings | None = None,
) -> None:
    painter = QPainter()
    if not painter.begin(printer):
        raise MasterlogRenderError("Не удалось запустить системный masterlog renderer")
    try:
        paint_masterlog_pages(painter, printer, template, session, settings=settings)
    finally:
        if painter.isActive() and not painter.end():
            raise MasterlogRenderError("Не удалось завершить системный masterlog renderer")


def paint_masterlog_pages(
    painter: QPainter,
    device: PagedPaintDevice,
    template: MasterlogTemplate,
    session: ProjectSession,
    *,
    settings: MasterlogOutputSettings | None = None,
) -> None:
    target_rect, page_size_mm = _masterlog_device_page_geometry(device)
    page_ranges = masterlog_page_ranges(
        template,
        session,
        settings,
        page_size_mm=page_size_mm,
    )
    segments: tuple[tuple[float, float] | None, ...] = page_ranges or (None,)
    groups = masterlog_column_groups(template, page_size_mm.width())
    pages = tuple((group, segment) for group in groups for segment in segments)
    language = settings.language if settings is not None else AppLanguage.RU
    localizer = Localizer.create(language)
    # Curve semantic resolution and lithotype catalog construction are invariant
    # across all pages of one print job.  Build them once instead of repeating
    # the same O(curves × aliases) work for every depth page and column group.
    render_context = _build_masterlog_render_context(template, session)
    control = masterlog_document_control_layout(
        template, session, settings.depth_range if settings is not None else masterlog_depth_range(session),
        page_size_mm.width(), language,
    )
    for page_index, (columns, page_range) in enumerate(pages):
        if page_index and not device.newPage():
            raise MasterlogRenderError("Не удалось создать следующую страницу masterlog")
        paint_masterlog(
            painter,
            target_rect,
            template,
            session,
            depth_range=page_range,
            canvas_size_mm=page_size_mm,
            page_label=localizer.text(
                "masterlog_output.page", page=page_index + 1, pages=len(pages)
            ),
            columns=columns,
            language=language,
            _render_context=render_context,
            _document_control=control,
        )


def _masterlog_device_page_geometry(
    device: PagedPaintDevice,
) -> tuple[QRectF, QSizeF]:
    """Return matching pixel/mm printable geometry so depth scale stays physical."""

    target = _masterlog_device_target_rect(device)
    full_size_mm = device.pageLayout().fullRect(QPageLayout.Unit.Millimeter).size()
    try:
        resolution_getter = getattr(device, "resolution", None)
        resolution = int(resolution_getter()) if callable(resolution_getter) else 0
        has_printable_inset = (
            abs(target.x()) > 0.5
            or abs(target.y()) > 0.5
            or abs(target.width() - float(device.width())) > 0.5
            or abs(target.height() - float(device.height())) > 0.5
        )
        if (
            resolution > 0
            and has_printable_inset
            and target.width() > 0
            and target.height() > 0
        ):
            millimeters_per_pixel = 25.4 / resolution
            printable_size = QSizeF(
                target.width() * millimeters_per_pixel,
                target.height() * millimeters_per_pixel,
            )
            if printable_size.width() > 0 and printable_size.height() > 0:
                return target, printable_size
    except (AttributeError, TypeError, ValueError):
        pass
    return target, full_size_mm


def _masterlog_device_target_rect(device: PagedPaintDevice) -> QRectF:
    """Use the real printable area for printers, with a PDF/test fallback."""

    try:
        resolution_getter = getattr(device, "resolution", None)
        resolution = (
            int(resolution_getter())
            if callable(resolution_getter)
            else 0
        )
        if resolution > 0:
            paint_rect = device.pageLayout().paintRectPixels(resolution)
            if paint_rect.width() > 0 and paint_rect.height() > 0:
                return QRectF(
                    float(paint_rect.x()),
                    float(paint_rect.y()),
                    float(paint_rect.width()),
                    float(paint_rect.height()),
                )
    except (AttributeError, TypeError, ValueError):
        pass
    return QRectF(0.0, 0.0, float(device.width()), float(device.height()))


def _page_size(
    template: MasterlogTemplate,
    session: ProjectSession,
    settings: MasterlogOutputSettings | None = None,
) -> QPageSize:
    fixed_ids = {
        "A0": QPageSize.PageSizeId.A0, "A1": QPageSize.PageSizeId.A1,
        "A2": QPageSize.PageSizeId.A2, "A3": QPageSize.PageSizeId.A3,
        "A4": QPageSize.PageSizeId.A4, "LETTER": QPageSize.PageSizeId.Letter,
        "LEGAL": QPageSize.PageSizeId.Legal,
    }
    page_id = fixed_ids.get(template.page_format.upper())
    if page_id is not None:
        return QPageSize(page_id)
    if template.page_format.casefold() == "custom":
        return QPageSize(
            _custom_page_size_mm(template),
            QPageSize.Unit.Millimeter,
            "Masterlog custom",
        )
    size = masterlog_size_mm(
        template,
        session,
        depth_range=settings.depth_range if settings is not None else None,
    )
    return QPageSize(size, QPageSize.Unit.Millimeter, "Masterlog roll")


def _fixed_page_size_mm(template: MasterlogTemplate) -> QSizeF:
    fixed = {
        "A0": QSizeF(841.0, 1189.0), "A1": QSizeF(594.0, 841.0),
        "A2": QSizeF(420.0, 594.0), "A3": QSizeF(297.0, 420.0),
        "A4": QSizeF(210.0, 297.0), "LETTER": QSizeF(215.9, 279.4),
        "LEGAL": QSizeF(215.9, 355.6),
    }
    if template.page_format.casefold() == "custom":
        size = _custom_page_size_mm(template)
    else:
        size = fixed.get(template.page_format.upper(), QSizeF(210.0, 297.0))
    if _page_orientation(template) is QPageLayout.Orientation.Landscape:
        return QSizeF(size.height(), size.width())
    return size


def _custom_page_size_mm(template: MasterlogTemplate) -> QSizeF:
    width = template.properties.get("custom_width_mm", 210.0)
    height = template.properties.get("custom_height_mm", 297.0)
    valid_width = (
        float(width)
        if isinstance(width, (int, float))
        and not isinstance(width, bool)
        and 25.0 <= float(width) <= 5000.0
        else 210.0
    )
    valid_height = (
        float(height)
        if isinstance(height, (int, float))
        and not isinstance(height, bool)
        and 25.0 <= float(height) <= 5000.0
        else 297.0
    )
    return QSizeF(valid_width, valid_height)


def _page_orientation(template: MasterlogTemplate) -> QPageLayout.Orientation:
    if template.page_format.casefold() == "roll":
        return QPageLayout.Orientation.Portrait
    return (
        QPageLayout.Orientation.Landscape
        if template.properties.get("orientation") == "landscape"
        else QPageLayout.Orientation.Portrait
    )


def _depth_scale(template: MasterlogTemplate) -> int:
    return (
        template.depth_scale
        if isinstance(template.depth_scale, int)
        and not isinstance(template.depth_scale, bool)
        and template.depth_scale > 0
        else 500
    )


def _paint_header_element(
    painter: QPainter,
    element: MasterlogHeaderElement,
    session: ProjectSession,
    template: MasterlogTemplate,
    depth_range: tuple[float, float] | None,
    language: AppLanguage,
    lithotype_catalog: dict[str, CatalogLithotype],
) -> None:
    visual = modern_oilfield_report_profile()
    rect = QRectF(element.x_mm, element.y_mm, element.width_mm, element.height_mm)
    if element.element_type == "line":
        painter.setPen(_pen(element.properties, visual.palette.border_strong, visual.layout.strong_rule_pt * 25.4 / 72.0))
        painter.drawLine(rect.topLeft(), rect.bottomRight())
        return
    if element.element_type == "image":
        asset_ref = resolve_header_asset_ref(session, element)
        if asset_ref == "":
            return
        asset = session.image_assets.get(asset_ref) if isinstance(asset_ref, str) else None
        if asset is None and isinstance(asset_ref, str):
            from geoworkbench.printing.masterlog_header_forms import default_header_asset

            asset = default_header_asset(asset_ref)
        if asset is not None:
            if element.properties.get("background") and isinstance(
                element.properties.get("background"), str
            ):
                background = QColor(str(element.properties["background"]))
                if background.isValid():
                    painter.fillRect(rect, background)
            draw_image_asset(
                painter,
                rect,
                asset,
                mode=str(element.properties.get("mode", "fit")),
                rotation=float(element.properties.get("rotation", 0.0)),
                opacity=float(element.properties.get("opacity", 1.0)),
            )
            if element.properties.get("frame") is True:
                painter.setPen(
                    QPen(_color(element.properties.get("frame_color"), visual.palette.border), visual.layout.strong_rule_pt * 25.4 / 72.0)
                )
                painter.drawRect(rect)
        else:
            _paint_image_placeholder(painter, rect, element.properties, language)
        return
    if element.element_type == "lithotype_swatch":
        _paint_lithotype_swatch(
            painter,
            rect,
            element.properties,
            language,
            lithotype_catalog,
        )
        return
    if element.element_type == "lithology_legend":
        entries = _masterlog_lithology_legend_entries(
            session,
            depth_range,
            language,
            element.properties.get("scope"),
            lithotype_catalog,
            element.properties.get("selected_lithotype_ids"),
        )
        _paint_lithology_legend(painter, rect, entries, element.properties, language)
        return
    if element.element_type == "lba_legend":
        _paint_lba_legend(painter, rect, element.properties, language)
        return
    text = _header_text(element, session, template, language)
    color = _color(element.properties.get("color"), visual.palette.text)
    raw_background = element.properties.get("background")
    if isinstance(raw_background, str) and QColor(raw_background).isValid():
        painter.fillRect(rect, QColor(raw_background))
    if element.properties.get("frame") is True:
        painter.setPen(QPen(_color(element.properties.get("frame_color"), visual.palette.border_strong), visual.layout.strong_rule_pt * 25.4 / 72.0))
        painter.drawRect(rect)
    default_size = visual.typography.body_pt * 25.4 / 72.0
    size = element.properties.get("font_size_mm", default_size)
    font_size = (
        float(size) if isinstance(size, (int, float)) and not isinstance(size, bool) else default_size
    )
    font = print_font(visual.typography.body_pt, text=text, bold=element.properties.get("bold") is True)
    _set_scaled_font_mm(painter, font, max(1.0, min(font_size, 50.0)))
    painter.setFont(font)
    painter.setPen(color)
    alignment_name = element.properties.get("alignment", "left")
    horizontal = {
        "center": Qt.AlignmentFlag.AlignHCenter,
        "right": Qt.AlignmentFlag.AlignRight,
    }.get(alignment_name, Qt.AlignmentFlag.AlignLeft)
    draw_oriented_text(
        painter,
        rect.adjusted(0.3, 0.1, -0.3, -0.1),
        text,
        orientation=str(element.properties.get("text_orientation", "horizontal")),
        position=str(element.properties.get("text_position", "center")),
        horizontal_alignment=horizontal,
        word_wrap=element.properties.get("word_wrap") is not False,
        padding_x=0.5,
        padding_y=0.1,
    )


def _paint_image_placeholder(
    painter: QPainter,
    rect: QRectF,
    properties: dict[str, object],
    language: AppLanguage,
) -> None:
    """Paint an editable empty image slot instead of silently leaving a hole."""

    visual = modern_oilfield_report_profile()
    painter.save()
    try:
        background_value = properties.get("background", visual.palette.accent_soft)
        background = QColor(str(background_value))
        painter.fillRect(rect, background if background.isValid() else QColor(visual.palette.accent_soft))
        frame_color = _color(properties.get("frame_color"), visual.palette.border)
        painter.setPen(QPen(frame_color, visual.layout.strong_rule_pt * 25.4 / 72.0, Qt.PenStyle.DashLine))
        painter.drawRect(rect)
        painter.drawLine(rect.topLeft(), rect.bottomRight())
        painter.drawLine(rect.topRight(), rect.bottomLeft())
        localized_key = {
            AppLanguage.RU: "placeholder_text_ru",
            AppLanguage.KK: "placeholder_text_kk",
            AppLanguage.EN: "placeholder_text_en",
        }[language]
        raw_text = properties.get(localized_key) or properties.get("placeholder_text")
        placeholder = str(raw_text).strip() if raw_text is not None else ""
        if not placeholder:
            placeholder = {
                AppLanguage.RU: "Загрузить логотип",
                AppLanguage.KK: "Логотипті жүктеу",
                AppLanguage.EN: "Load logo",
            }[language]
        font = print_font(visual.typography.caption_pt, text=placeholder, bold=True)
        default_size = visual.typography.caption_pt * 25.4 / 72.0
        size = properties.get("placeholder_font_size_mm", default_size)
        font_size = (
            float(size)
            if isinstance(size, (int, float)) and not isinstance(size, bool)
            else default_size
        )
        _set_scaled_font_mm(painter, font, max(1.0, min(font_size, 12.0)))
        painter.setFont(font)
        painter.setPen(frame_color)
        painter.drawText(
            rect.adjusted(1.0, 1.0, -1.0, -1.0),
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            placeholder,
        )
    finally:
        painter.restore()


def _paint_lithotype_swatch(
    painter: QPainter,
    rect: QRectF,
    properties: dict[str, object],
    language: AppLanguage,
    catalog: dict[str, CatalogLithotype],
) -> None:
    lithotype_id = properties.get("lithotype_id")
    lithotype = catalog.get(lithotype_id) if isinstance(lithotype_id, str) else None
    visual = modern_oilfield_report_profile()
    if lithotype is None:
        painter.save()
        try:
            painter.setPen(QPen(QColor(visual.palette.critical), visual.layout.strong_rule_pt * 25.4 / 72.0, Qt.PenStyle.DashLine))
            painter.drawRect(rect)
            painter.drawLine(rect.topLeft(), rect.bottomRight())
            painter.drawLine(rect.topRight(), rect.bottomLeft())
        finally:
            painter.restore()
        return
    background = properties.get("background")
    if isinstance(background, str) and QColor(background).isValid():
        painter.fillRect(rect, QColor(background))
    mode = str(properties.get("display_mode", "pattern_code_name"))
    pattern_width = (
        rect.width()
        if mode == "pattern_only"
        else min(rect.width() * 0.38, max(5.0, rect.height() * 1.4))
    )
    pattern_rect = QRectF(rect.left(), rect.top(), pattern_width, rect.height()).adjusted(
        0.25, 0.25, -0.25, -0.25
    )
    painter.fillRect(
        pattern_rect,
        masterlog_lithology_brush(painter, lithotype.color, lithotype.pattern_key),
    )
    painter.setPen(QPen(QColor(visual.palette.border), visual.layout.thin_rule_pt * 25.4 / 72.0))
    painter.drawRect(pattern_rect)
    if mode != "pattern_only":
        name = lithotype.localized_name(language.value)
        text = f"{lithotype.code} — {name}" if mode == "pattern_code_name" else name
        size = properties.get("font_size_mm", 3.5)
        font_size = (
            float(size)
            if isinstance(size, (int, float)) and not isinstance(size, bool)
            else 3.5
        )
        font = print_font(text=text, bold=properties.get("bold") is True)
        _set_scaled_font_mm(painter, font, max(1.0, min(font_size, 50.0)))
        painter.setFont(font)
        painter.setPen(_color(properties.get("color"), visual.palette.text))
        raw_alignment = properties.get("alignment", "left")
        alignment_name = raw_alignment if isinstance(raw_alignment, str) else "left"
        horizontal = {
            "center": Qt.AlignmentFlag.AlignHCenter,
            "right": Qt.AlignmentFlag.AlignRight,
        }.get(alignment_name, Qt.AlignmentFlag.AlignLeft)
        text_rect = QRectF(
            rect.left() + pattern_width + 0.4,
            rect.top(),
            max(0.0, rect.width() - pattern_width - 0.4),
            rect.height(),
        )
        draw_oriented_text(
            painter,
            text_rect,
            text,
            orientation=str(properties.get("text_orientation", "horizontal")),
            position=str(properties.get("text_position", "center")),
            horizontal_alignment=horizontal,
            padding_x=0.35,
            padding_y=0.15,
        )
    if properties.get("frame") is True:
        painter.setPen(QPen(_color(properties.get("frame_color"), visual.palette.border_strong), visual.layout.strong_rule_pt * 25.4 / 72.0))
        painter.drawRect(rect)


def masterlog_lithology_legend_entries(
    session: ProjectSession,
    depth_range: tuple[float, float] | None,
    language: AppLanguage,
    scope: str = "used",
) -> tuple[LithologyLegendEntry, ...]:
    catalog = {item.lithotype_id: item for item in LithotypeCatalogController(session).available()}
    return _masterlog_lithology_legend_entries(
        session,
        depth_range,
        language,
        scope,
        catalog,
        None,
    )


def _masterlog_lithology_legend_entries(
    session: ProjectSession,
    depth_range: tuple[float, float] | None,
    language: AppLanguage,
    scope: object,
    catalog: dict[str, CatalogLithotype],
    selected_lithotype_ids: object = None,
) -> tuple[LithologyLegendEntry, ...]:
    selected_scope = (
        scope
        if isinstance(scope, str) and scope in {"used", "all", "manual", "used_manual"}
        else "used"
    )
    raw_manual_ids = (
        selected_lithotype_ids
        if isinstance(selected_lithotype_ids, (list, tuple))
        else ()
    )
    manual_ids = [str(value) for value in raw_manual_ids if isinstance(value, str)]
    unknown_names = {
        AppLanguage.RU: "Неизвестный литотип",
        AppLanguage.KK: "Белгісіз литотип",
        AppLanguage.EN: "Unknown lithotype",
    }
    unknown_descriptions: dict[str, str] = {}
    if selected_scope == "all":
        lithotype_ids = list(catalog)
    elif selected_scope == "manual":
        lithotype_ids = manual_ids
    else:
        events: list[tuple[float, int, str]] = []
        well = session.current_well
        if well is not None:
            top = depth_range[0] if depth_range is not None else float("-inf")
            bottom = depth_range[1] if depth_range is not None else float("inf")
            for interval in well.lithology:
                if interval.bottom_depth < top or interval.top_depth > bottom:
                    continue
                events.append((interval.top_depth, 0, interval.lithotype_id))
                interval_description = localized_text(
                    interval.description_i18n,
                    language,
                    legacy=interval.description,
                )
                if interval_description:
                    unknown_descriptions.setdefault(
                        interval.lithotype_id, interval_description.strip()
                    )
            for sample in well.cuttings:
                if sample.bottom_depth < top or sample.top_depth > bottom:
                    continue
                for component_index, component in enumerate(sample.components, start=1):
                    events.append((sample.top_depth, component_index, component.lithotype_id))
        lithotype_ids = []
        seen: set[str] = set()
        for _, _, lithotype_id in sorted(events):
            if lithotype_id not in seen:
                seen.add(lithotype_id)
                lithotype_ids.append(lithotype_id)
        if selected_scope == "used_manual":
            for lithotype_id in manual_ids:
                if lithotype_id not in seen:
                    seen.add(lithotype_id)
                    lithotype_ids.append(lithotype_id)

    return build_lithology_legend_from_ids(
        lithotype_ids,
        catalog.values(),
        name_resolver=lambda definition: definition.localized_name(language.value),
        unknown_name=unknown_names[language],
        unknown_descriptions=unknown_descriptions,
    )


def _paint_lithology_legend(
    painter: QPainter,
    rect: QRectF,
    entries: tuple[LithologyLegendEntry, ...],
    properties: dict[str, object],
    language: AppLanguage,
) -> None:
    visual = modern_oilfield_report_profile()
    raw_columns = properties.get("columns", 4)
    columns = (
        raw_columns if isinstance(raw_columns, int) and not isinstance(raw_columns, bool) else 4
    )
    columns = max(1, min(columns, 12, max(1, len(entries))))
    default_size = visual.typography.table_pt * 25.4 / 72.0
    raw_size = properties.get("font_size_mm", default_size)
    font_size = (
        float(raw_size)
        if isinstance(raw_size, (int, float)) and not isinstance(raw_size, bool)
        else default_size
    )
    font_size = max(1.0, min(font_size, 8.0))
    show_code = properties.get("show_code", True)
    show_code = show_code if isinstance(show_code, bool) else True
    color = _color(properties.get("color"), visual.palette.text)
    titles = {
        AppLanguage.RU: "ЛИТОЛОГИЧЕСКАЯ ЛЕГЕНДА",
        AppLanguage.KK: "ЛИТОЛОГИЯЛЫҚ ШАРТТЫ БЕЛГІЛЕР",
        AppLanguage.EN: "LITHOLOGICAL LEGEND",
    }
    empty_texts = {
        AppLanguage.RU: "В выбранном интервале нет литологии",
        AppLanguage.KK: "Таңдалған аралықта литология жоқ",
        AppLanguage.EN: "No lithology in the selected interval",
    }
    title_height = min(4.0, max(2.0, rect.height() * 0.18))
    content = rect.adjusted(0.0, title_height, 0.0, 0.0)
    painter.save()
    painter.setClipRect(rect)
    painter.setPen(QPen(QColor(visual.palette.border), visual.layout.thin_rule_pt * 25.4 / 72.0))
    painter.drawRect(rect)
    title_font = print_font(visual.typography.table_pt, text=titles[language], bold=True)
    _set_scaled_font_mm(painter, title_font, min(3.2, font_size + 0.4))
    title_font.setStyleStrategy(QFont.StyleStrategy.PreferDefault)
    painter.setFont(title_font)
    painter.setPen(color)
    painter.drawText(
        QRectF(rect.left() + 0.8, rect.top(), rect.width() - 1.6, title_height),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        titles[language],
    )
    if not entries:
        empty_font = print_font(visual.typography.table_pt, text=empty_texts[language])
        _set_scaled_font_mm(painter, empty_font, font_size)
        empty_font.setStyleStrategy(QFont.StyleStrategy.PreferDefault)
        painter.setFont(empty_font)
        painter.drawText(
            content.adjusted(0.8, 0.0, -0.8, 0.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            empty_texts[language],
        )
        painter.restore()
        return
    rows = (len(entries) + columns - 1) // columns
    cell_width = content.width() / columns
    cell_height = content.height() / rows
    legend_text = " ".join(f"{entry.code} — {entry.name}" for entry in entries)
    font = print_font(visual.typography.table_pt, text=legend_text)
    _set_scaled_font_mm(painter, font, font_size)
    font.setStyleStrategy(QFont.StyleStrategy.PreferDefault)
    painter.setFont(font)
    for index, entry in enumerate(entries):
        row, column = divmod(index, columns)
        cell = QRectF(
            content.left() + column * cell_width,
            content.top() + row * cell_height,
            cell_width,
            cell_height,
        )
        swatch_width = min(8.0, max(3.0, cell_width * 0.2))
        swatch = cell.adjusted(0.5, 0.5, -(cell.width() - swatch_width), -0.5)
        painter.fillRect(swatch, masterlog_lithology_brush(painter, entry.color, entry.pattern_key))
        painter.setPen(QPen(QColor(visual.palette.border_strong), visual.layout.thin_rule_pt * 25.4 / 72.0))
        painter.drawRect(swatch)
        label = f"{entry.code} — {entry.name}" if show_code else entry.name
        painter.setPen(color)
        painter.drawText(
            cell.adjusted(swatch_width + 1.2, 0.0, -0.5, 0.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            label,
        )
    painter.restore()



def _paint_lba_intensity_symbol(
    painter: QPainter,
    center_x: float,
    center_y: float,
    diameter: float,
    color: QColor,
    intensity: int | None,
) -> None:
    """Paint the conventional LBA point/ring symbol used by masterlogs."""

    resolved = normalized_lba_intensity(intensity)
    diameter = max(1.2, float(diameter))
    radius = diameter / 2.0
    symbol_rect = QRectF(center_x - radius, center_y - radius, diameter, diameter)
    painter.save()
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if resolved == 1:
        dot = max(0.8, diameter * 0.24)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QRectF(center_x - dot / 2.0, center_y - dot / 2.0, dot, dot))
    elif resolved == 2:
        painter.setPen(QPen(color, max(0.25, diameter * 0.07), Qt.PenStyle.DashLine))
        painter.drawEllipse(symbol_rect)
    elif resolved == 3:
        painter.setPen(QPen(color, max(0.25, diameter * 0.07)))
        painter.drawEllipse(symbol_rect)
    elif resolved == 4:
        painter.setPen(QPen(color, max(0.5, diameter * 0.16)))
        painter.drawEllipse(symbol_rect.adjusted(0.2, 0.2, -0.2, -0.2))
    elif resolved == 5:
        painter.setPen(QPen(color.darker(130), max(0.2, diameter * 0.05)))
        painter.setBrush(color)
        painter.drawEllipse(symbol_rect)
    else:
        painter.setPen(QPen(color, max(0.25, diameter * 0.07)))
        painter.drawEllipse(symbol_rect)
        painter.drawLine(symbol_rect.topLeft(), symbol_rect.bottomRight())
        painter.drawLine(symbol_rect.topRight(), symbol_rect.bottomLeft())
    painter.restore()


def _paint_lba_legend(
    painter: QPainter,
    rect: QRectF,
    properties: dict[str, object],
    language: AppLanguage,
) -> None:
    visual = modern_oilfield_report_profile()
    titles = {
        AppLanguage.RU: "ЛЮМИНЕСЦЕНТНО-БИТУМИНОЛОГИЧЕСКИЙ АНАЛИЗ (ЛБА)",
        AppLanguage.KK: "ЛЮМИНЕСЦЕНТТІ-БИТУМНОЛОГИЯЛЫҚ ТАЛДАУ (ЛБА)",
        AppLanguage.EN: "LUMINESCENT-BITUMEN ANALYSIS (LBA)",
    }
    type_titles = {
        AppLanguage.RU: "Тип битумоида",
        AppLanguage.KK: "Битумоид түрі",
        AppLanguage.EN: "Bitumen type",
    }
    intensity_titles = {
        AppLanguage.RU: "ЛБА: люминесцирующее пятно",
        AppLanguage.KK: "ЛБА: люминесценттік дақ",
        AppLanguage.EN: "LBA fluorescence spot",
    }
    default_size = visual.typography.table_pt * 25.4 / 72.0
    raw_size = properties.get("font_size_mm", default_size)
    font_size = (
        float(raw_size)
        if isinstance(raw_size, (int, float)) and not isinstance(raw_size, bool)
        else default_size
    )
    color = _color(properties.get("color"), visual.palette.text)
    title_height = min(5.0, max(2.5, rect.height() * 0.18))
    body = rect.adjusted(0.8, title_height + 0.4, -0.8, -0.6)
    left = QRectF(body.left(), body.top(), body.width() * 0.58, body.height())
    right = QRectF(left.right() + 0.5, body.top(), body.right() - left.right() - 0.5, body.height())

    painter.save()
    painter.setClipRect(rect)
    painter.setPen(QPen(QColor(visual.palette.border), visual.layout.thin_rule_pt * 25.4 / 72.0))
    painter.drawRect(rect)
    title_font = print_font(visual.typography.table_pt, text=titles[language], bold=True)
    _set_scaled_font_mm(painter, title_font, min(3.2, font_size + 0.5))
    title_font.setStyleStrategy(QFont.StyleStrategy.PreferDefault)
    painter.setFont(title_font)
    painter.setPen(color)
    painter.drawText(
        QRectF(rect.left() + 0.8, rect.top(), rect.width() - 1.6, title_height),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        titles[language],
    )

    legend_text = " ".join((
        type_titles[language], intensity_titles[language],
        *(f"{style.code} - {style.localized_name(language)}" for style in LBA_TYPE_STYLES),
        *(f"{intensity} - {lba_intensity_name(intensity, language)}" for intensity in range(1, 6)),
    ))
    body_font = print_font(visual.typography.table_pt, text=legend_text)
    _set_scaled_font_mm(painter, body_font, max(1.0, min(font_size, 8.0)))
    body_font.setStyleStrategy(QFont.StyleStrategy.PreferDefault)
    painter.setFont(body_font)
    heading_height = min(3.5, body.height() * 0.16)
    painter.drawText(
        QRectF(left.left(), left.top(), left.width(), heading_height),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        type_titles[language],
    )
    painter.drawText(
        QRectF(right.left(), right.top(), right.width(), heading_height),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        intensity_titles[language],
    )

    type_area = left.adjusted(0.0, heading_height, 0.0, 0.0)
    type_row_height = type_area.height() / len(LBA_TYPE_STYLES)
    for index, style in enumerate(LBA_TYPE_STYLES):
        row = QRectF(
            type_area.left(),
            type_area.top() + index * type_row_height,
            type_area.width(),
            type_row_height,
        )
        swatch = QRectF(
            row.left() + 0.4,
            row.top() + max(0.2, row.height() * 0.15),
            min(8.0, row.width() * 0.18),
            max(0.8, row.height() * 0.7),
        )
        painter.fillRect(swatch, QColor(style.color))
        painter.setPen(QPen(QColor(visual.palette.border_strong), visual.layout.thin_rule_pt * 25.4 / 72.0))
        painter.drawRect(swatch)
        painter.setPen(color)
        painter.drawText(
            QRectF(swatch.right() + 1.0, row.top(), row.right() - swatch.right() - 1.0, row.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap,
            f"{style.code} - {style.localized_name(language)}",
        )

    intensity_area = right.adjusted(0.0, heading_height, 0.0, 0.0)
    intensity_row_height = intensity_area.height() / 5.0
    for intensity in range(1, 6):
        row = QRectF(
            intensity_area.left(),
            intensity_area.top() + (intensity - 1) * intensity_row_height,
            intensity_area.width(),
            intensity_row_height,
        )
        symbol_diameter = min(row.height() * 0.72, 5.0)
        _paint_lba_intensity_symbol(
            painter,
            row.left() + symbol_diameter / 2.0 + 0.4,
            row.center().y(),
            symbol_diameter,
            QColor("#92400e"),
            intensity,
        )
        painter.setPen(color)
        painter.drawText(
            QRectF(
                row.left() + symbol_diameter + 1.2,
                row.top(),
                max(0.1, row.width() - symbol_diameter - 1.2),
                row.height(),
            ),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap,
            f"{intensity} - {lba_intensity_name(intensity, language)}",
        )
    painter.restore()

def _paint_columns(
    painter: QPainter,
    template: MasterlogTemplate,
    size: QSizeF,
    session: ProjectSession,
    depth_range: tuple[float, float] | None,
    columns: Sequence[MasterlogColumnTemplate],
    language: AppLanguage,
    render_context: _MasterlogRenderContext,
    *,
    header_bottom_mm: float | None = None,
) -> None:
    columns_width = sum(column.width_mm for column in columns)
    # Factory A4 forms reserve symmetric 5 mm side margins. Center the column
    # block in the same page box used by its paired header; starting at x=0 made
    # a 200 mm portrait form sit left of a header designed for x=5..205 mm.
    x = max(0.0, (float(size.width()) - columns_width) / 2.0)
    top = template.header_height_mm if header_bottom_mm is None else header_bottom_mm
    # Pagination is shared by all horizontal column groups, so every group must
    # reserve the same (maximum) heading band to keep the physical depth scale exact.
    header_height = _masterlog_column_heading_height(template)
    dataset = session.current_dataset
    lithotype_catalog = render_context.lithotype_catalog
    bindings = render_context.curve_bindings
    if depth_range is None:
        visible_cuttings: tuple[CuttingsSample, ...] = ()
        visible_lithology: tuple[LithologyInterval, ...] = ()
        visible_stratigraphy: tuple[StratigraphyInterval, ...] = ()
    else:
        visible_cuttings = render_context.cuttings_index.overlapping(*depth_range)
        visible_lithology = render_context.lithology_index.overlapping(*depth_range)
        visible_stratigraphy = render_context.stratigraphy_index.overlapping(*depth_range)
    visual = modern_oilfield_report_profile()
    annotation_columns: list[tuple[MasterlogColumnTemplate, QRectF]] = []
    for column in columns:
        rect = QRectF(x, top, column.width_mm, size.height() - top)
        painter.setPen(QPen(QColor(visual.palette.border_strong), visual.layout.thin_rule_pt * 25.4 / 72.0))
        painter.drawRect(rect)
        painter.drawLine(QLineF(x, top + header_height, x + column.width_mm, top + header_height))
        _paint_column_heading(
            painter,
            QRectF(x + 0.5, top + 0.25, column.width_mm - 1.0, header_height - 0.5),
            column,
            dataset,
            bindings,
        )
        plot_rect = QRectF(
            x + 0.5,
            top + header_height,
            max(0.1, column.width_mm - 1.0),
            max(0.1, size.height() - top - header_height),
        )
        if depth_range is not None and dataset is not None:
            _paint_column_grid(painter, plot_rect, column, depth_range)
            if column.column_type == "depth":
                _paint_depth_axis(painter, plot_rect, depth_range)
            elif column.column_type == "stratigraphy":
                _paint_stratigraphy_column(
                    painter,
                    plot_rect,
                    session,
                    depth_range,
                    language,
                    intervals=visible_stratigraphy,
                )
            elif column.column_type == "lithology":
                _paint_lithology_column(
                    painter,
                    plot_rect,
                    column,
                    session,
                    depth_range,
                    lithotype_catalog,
                    intervals=visible_lithology,
                )
            elif column.column_type == "cuttings":
                _paint_cuttings_column(
                    painter,
                    plot_rect,
                    column,
                    session,
                    depth_range,
                    lithotype_catalog,
                    samples=visible_cuttings,
                )
            elif column.column_type == "cuttings_description":
                _paint_cuttings_descriptions(
                    painter,
                    plot_rect,
                    session,
                    depth_range,
                    language,
                    samples=visible_cuttings,
                    show_borders=bool(
                        column.properties.get("show_description_borders", True)
                    ),
                )
            elif column.column_type == "analysis_interpretation":
                _paint_sample_interpretations(
                    painter,
                    plot_rect,
                    session,
                    depth_range,
                    language,
                    samples=visible_cuttings,
                    show_borders=bool(
                        column.properties.get("show_description_borders", True)
                    ),
                )
            elif column.column_type == "calcimetry":
                _paint_calcimetry_column(
                    painter,
                    plot_rect,
                    column,
                    dataset,
                    session,
                    depth_range,
                    bindings,
                    samples=visible_cuttings,
                    has_sample_calcimetry=render_context.has_sample_calcimetry,
                )
            elif column.column_type == "lba":
                _paint_lba_column(
                    painter,
                    plot_rect,
                    column,
                    session,
                    depth_range,
                    language,
                    samples=visible_cuttings,
                )
            elif column.column_type in {"text", "description"}:
                _paint_lithology_descriptions(
                    painter,
                    plot_rect,
                    session,
                    depth_range,
                    language,
                    lithotype_catalog,
                    intervals=visible_lithology,
                    show_borders=bool(
                        column.properties.get("show_description_borders", True)
                    ),
                )
            else:
                _paint_curve_column(painter, plot_rect, column, dataset, depth_range, bindings)
            _paint_depth_symbols(painter, plot_rect, template, column, session, depth_range)
            _paint_inspection_callouts(painter, plot_rect, template, column, session, depth_range)
            annotation_columns.append((column, plot_rect))
        x += column.width_mm
    if depth_range is not None and dataset is not None and annotation_columns:
        # User-authored annotations are one page-wide top layer. Drawing them
        # after all columns allows the same free cross-column placement seen on
        # the F4 canvas and prevents per-column duplication/clipping.
        _paint_annotations(
            painter, annotation_columns, session, depth_range, bindings, language
        )


def _paint_column_grid(
    painter: QPainter,
    rect: QRectF,
    column: MasterlogColumnTemplate,
    depth_range: tuple[float, float] | None = None,
) -> None:
    if not column.grid_print or (not column.grid_x and not column.grid_y):
        return
    visual = modern_oilfield_report_profile()
    major_width = visual.layout.thin_rule_pt * 25.4 / 72.0
    major_color = QColor(visual.palette.border_strong)
    major_color.setAlphaF(column.grid_alpha)
    minor_color = QColor(visual.palette.border)
    minor_color.setAlphaF(column.grid_alpha * 0.45)
    normalized_lines = normalized_grid_lines(
        column.grid_major_divisions,
        column.grid_minor_divisions,
    )
    painter.save()
    painter.setClipRect(rect)

    if column.grid_x:
        for line in normalized_lines:
            position = rect.left() + rect.width() * line.fraction
            painter.setPen(
                QPen(
                    major_color if line.major else minor_color,
                    major_width if line.major else major_width / 2.0,
                )
            )
            painter.drawLine(QLineF(position, rect.top(), position, rect.bottom()))
    if column.grid_y:
        if depth_range is None:
            y_lines = normalized_grid_lines(
                DEFAULT_GRID_MAJOR_DIVISIONS,
                DEFAULT_GRID_MINOR_DIVISIONS,
            )
            horizontal_lines = tuple(
                (rect.top() + rect.height() * line.fraction, line.major)
                for line in y_lines
            )
        else:
            horizontal_lines = tuple(
                (
                    _depth_value_to_y(rect, depth_range, value),
                    major,
                )
                for value, major in _aligned_depth_grid_values(
                    depth_range,
                    DEFAULT_GRID_MINOR_DIVISIONS,
                )
            )
        for position, major in horizontal_lines:
            painter.setPen(
                QPen(
                    major_color if major else minor_color,
                    major_width if major else major_width / 2.0,
                )
            )
            painter.drawLine(QLineF(rect.left(), position, rect.right(), position))
    painter.restore()


def _aligned_depth_grid_values(
    depth_range: tuple[float, float],
    minor_divisions: int,
) -> tuple[tuple[float, bool], ...]:
    """Return zero-aligned 5 m depth lines with optional minor subdivisions."""

    top, bottom = depth_range
    return tuple(
        (line.value, line.major)
        for line in aligned_engineering_grid_lines(
            top,
            bottom,
            DEFAULT_DEPTH_GRID_MAJOR_STEP,
            minor_divisions,
        )
    )


def _depth_value_to_y(
    rect: QRectF,
    depth_range: tuple[float, float],
    value: float,
) -> float:
    top, bottom = depth_range
    span = float(bottom) - float(top)
    if not isfinite(span) or span == 0.0:
        return rect.top()
    return rect.top() + rect.height() * ((float(value) - float(top)) / span)


def _paint_column_heading(
    painter: QPainter,
    rect: QRectF,
    column: MasterlogColumnTemplate,
    dataset: Dataset | None,
    bindings: dict[str, str],
) -> None:
    visual = modern_oilfield_report_profile()
    painter.setPen(QColor(visual.palette.text))
    # Special Masterlog lanes have a vertical engineering caption by default.
    # A persisted per-column direction (including horizontal) always wins.
    compact_heading = column.column_type in {
        "depth", "stratigraphy", "lithology", "cuttings", "calcimetry", "lba",
    }
    default_orientation = "vertical_bottom_to_top" if compact_heading else "horizontal"
    orientation = str(column.properties.get("title_orientation", default_orientation))
    position = str(column.properties.get("title_position", "center"))
    # Vertical headings retain the existing taller lane above the legend.
    title_height = (rect.height() * 0.62 if orientation != "horizontal"
                    else min(4.2, rect.height() * 0.38))
    title_area = (QRectF(rect.left(), rect.top(), rect.width(), title_height)
                  if column.show_legend and column.curve_mnemonics else rect)
    _set_scaled_unicode_font_points(painter, column.title, visual.typography.table_pt,
                                    fit_rect=title_area.adjusted(0.5, 0.2, -0.5, -0.2), orientation=orientation)
    if not column.show_legend or not column.curve_mnemonics:
        draw_oriented_text(
            painter,
            rect,
            column.title,
            orientation=orientation,
            position=position,
            padding_x=0.5,
            padding_y=0.2,
        )
        return
    draw_oriented_text(
        painter,
        QRectF(rect.left() + 0.5, rect.top(), rect.width() - 1.0, title_height),
        column.title,
        orientation=orientation,
        position=position,
        padding_x=0.2,
        padding_y=0.1,
    )
    legend_rect = QRectF(
        rect.left() + 0.25,
        rect.top() + title_height,
        rect.width() - 0.5,
        max(0.1, rect.height() - title_height),
    )
    count = len(column.curve_mnemonics)
    rows = 2 if count > 4 else 1
    columns = (count + rows - 1) // rows
    cell_width = legend_rect.width() / max(1, columns)
    cell_height = legend_rect.height() / rows
    for index, mnemonic in enumerate(column.curve_mnemonics):
        row, column_index = divmod(index, columns)
        cell = QRectF(
            legend_rect.left() + column_index * cell_width,
            legend_rect.top() + row * cell_height,
            cell_width,
            cell_height,
        )
        style = masterlog_curve_style(column, mnemonic, index)
        color = _color(style.color, column.line_color)
        curve = _mapped_curve(dataset, mnemonic, bindings) if dataset is not None else None
        label = mnemonic
        value_range = curve_display_range(column, dataset, mnemonic, bindings) if curve is not None else None
        if value_range is not None:
            label += f" {value_range[0]:g}–{value_range[1]:g}"
        if curve is not None and curve.metadata.unit:
            unit = curve.metadata.unit.strip()
            if unit:
                label += f" ({unit})"
        label_padding = min(0.2, max(0.0, cell.width() * 0.05))
        label_rect = cell.adjusted(label_padding, 0.0, -label_padding, 0.0)
        if curve is not None:
            # Use a separate bounded lane: the key never covers its label or
            # extends into the adjacent legend cell on narrow/vertical forms.
            sample_width = min(6.0, max(0.0, cell.width() * 0.18))
            sample_left = cell.left() + label_padding
            sample_y = cell.center().y()
            painter.save()
            try:
                painter.setClipRect(QRectF(sample_left, cell.top(), sample_width, cell.height()),
                                    Qt.ClipOperation.IntersectClip)
                if _curve_uses_point_presentation(mnemonic, curve):
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(color)
                    radius = min(GAS_PRINT_POINT_RADIUS_PT * 25.4 / 72.0,
                                 sample_width / 8.0, max(0.01, cell.height() / 4.0))
                    for fraction in (0.2, 0.5, 0.8):
                        center = sample_left + sample_width * fraction
                        painter.drawEllipse(QRectF(center - radius, sample_y - radius,
                                                  radius * 2.0, radius * 2.0))
                else:
                    painter.setPen(QPen(color, style.width, _MASTERLOG_CURVE_PEN_STYLES[style.line_style]))
                    painter.drawLine(QLineF(sample_left, sample_y, sample_left + sample_width, sample_y))
            finally:
                painter.restore()
            label_rect.setLeft(sample_left + sample_width + min(0.4, max(0.0, cell.width() * 0.05)))
        painter.setPen(color)
        _set_scaled_unicode_font_points(painter, label, visual.typography.caption_pt, fit_rect=label_rect)
        painter.drawText(
            label_rect,
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            label,
        )



def _paint_inspection_callouts(
    painter: QPainter,
    rect: QRectF,
    template: MasterlogTemplate,
    column: MasterlogColumnTemplate,
    session: ProjectSession,
    depth_range: tuple[float, float],
) -> None:
    well = session.current_well
    if well is None:
        return
    visual = modern_oilfield_report_profile()
    top, bottom = depth_range
    painter.save()
    painter.setClipRect(rect)
    for item in well.canvas_objects:
        if (
            item.object_type != "masterlog_inspection"
            or item.track_id != column.column_id
            or item.properties.get("template_id") != template.template_id
            or item.top_depth is None
            or not top <= item.top_depth <= bottom
        ):
            continue
        y = rect.top() + (item.top_depth - top) / (bottom - top) * rect.height()
        painter.setPen(QPen(QColor(visual.palette.critical), visual.layout.strong_rule_pt * 25.4 / 72.0))
        painter.drawLine(QLineF(rect.left(), y, rect.right(), y))
        if item.bottom_depth is not None:
            y_bottom = (
                rect.top() + (min(item.bottom_depth, bottom) - top) / (bottom - top) * rect.height()
            )
            painter.drawRect(QRectF(rect.left(), y, rect.width(), max(0.2, y_bottom - y)))
        text = item.properties.get("text")
        if not isinstance(text, str) or not text:
            continue
        text_height = min(18.0, max(6.0, 3.5 * len(text.splitlines())))
        text_rect = QRectF(
            rect.left() + 1.0,
            min(max(rect.top(), y + 0.5), rect.bottom() - text_height),
            rect.width() - 2.0,
            text_height,
        )
        background = QColor(visual.palette.page)
        background.setAlpha(225)
        painter.fillRect(text_rect, background)
        painter.setPen(QPen(QColor(visual.palette.critical), visual.layout.thin_rule_pt * 25.4 / 72.0))
        painter.drawRect(text_rect)
        painter.setPen(QColor(visual.palette.text))
        _set_scaled_unicode_font_points(painter, text, visual.typography.caption_pt,
                                        fit_rect=text_rect.adjusted(0.6, 0.3, -0.6, -0.3))
        painter.drawText(
            text_rect.adjusted(0.6, 0.3, -0.6, -0.3),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
            text,
        )
    painter.restore()


def visible_lithology_intervals(
    intervals: Sequence[LithologyInterval], depth_range: tuple[float, float]
) -> tuple[LithologyInterval, ...]:
    top, bottom = depth_range
    return tuple(
        interval
        for interval in intervals
        if interval.bottom_depth >= top and interval.top_depth <= bottom
    )


def _interval_rect(
    rect: QRectF,
    interval: LithologyInterval,
    depth_range: tuple[float, float],
) -> QRectF:
    top, bottom = depth_range
    visible_top = max(top, interval.top_depth)
    visible_bottom = min(bottom, interval.bottom_depth)
    y_top = rect.top() + (visible_top - top) / (bottom - top) * rect.height()
    y_bottom = rect.top() + (visible_bottom - top) / (bottom - top) * rect.height()
    return QRectF(rect.left(), y_top, rect.width(), max(0.0, y_bottom - y_top))


def _paint_lithology_column(
    painter: QPainter,
    rect: QRectF,
    column: MasterlogColumnTemplate,
    session: ProjectSession,
    depth_range: tuple[float, float],
    lithotype_catalog: dict[str, CatalogLithotype],
    *,
    intervals: Sequence[LithologyInterval] | None = None,
) -> None:
    visual = modern_oilfield_report_profile()
    well = session.current_well
    if well is None:
        return
    painter.save()
    painter.setClipRect(rect)
    visible_intervals = (
        tuple(intervals)
        if intervals is not None
        else visible_lithology_intervals(well.lithology, depth_range)
    )
    for interval in visible_intervals:
        interval_rect = _interval_rect(rect, interval, depth_range)
        definition = lithotype_catalog.get(interval.lithotype_id)
        color = definition.color if definition is not None else "#b0b0b0"
        pattern = definition.pattern_key if definition is not None else "solid"
        painter.fillRect(interval_rect, masterlog_lithology_brush(painter, color, pattern))
        painter.setPen(QPen(QColor(visual.palette.border_strong), visual.layout.thin_rule_pt * 25.4 / 72.0))
        painter.drawRect(interval_rect)
        if (
            interval_rect.height() >= 4.0
            and bool(column.properties.get("show_interval_labels", False))
        ):
            label = definition.code if definition is not None else interval.lithotype_id
            painter.setPen(QColor(visual.palette.text))
            painter.drawText(
                interval_rect.adjusted(0.5, 0.25, -0.5, -0.25),
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                label,
            )
    painter.restore()


def _paint_stratigraphy_label(
    painter: QPainter,
    interval_rect: QRectF,
    text: str,
    *,
    orientation: str,
    position: str,
) -> None:
    # Validate through the same presentation helpers used by the screen renderer.
    if not isfinite(stratigraphy_text_angle(orientation)):
        return
    if not 0.0 <= stratigraphy_text_position_fraction(position) <= 1.0:
        return
    draw_oriented_text(
        painter,
        interval_rect,
        text,
        orientation=orientation,
        position=position,
        horizontal_alignment=Qt.AlignmentFlag.AlignHCenter,
        word_wrap=True,
        padding_x=0.4,
        padding_y=0.2,
    )


def _paint_stratigraphy_column(
    painter: QPainter,
    rect: QRectF,
    session: ProjectSession,
    depth_range: tuple[float, float],
    language: AppLanguage = AppLanguage.RU,
    *,
    intervals: Sequence[StratigraphyInterval] | None = None,
) -> None:
    visual = modern_oilfield_report_profile()
    well = session.current_well
    if well is None:
        return
    visible = list(intervals) if intervals is not None else [
        item
        for item in well.stratigraphy
        if item.bottom_depth >= depth_range[0] and item.top_depth <= depth_range[1]
    ]
    ranks = sorted({item.rank or "" for item in visible}, key=stratigraphy_rank_order)
    if not ranks:
        return
    lane_width = rect.width() / len(ranks)
    lanes = {rank: index for index, rank in enumerate(ranks)}
    top, bottom = depth_range
    painter.save()
    painter.setClipRect(rect)
    for interval in visible:
        lane = lanes[interval.rank or ""]
        y_top = rect.top() + (max(top, interval.top_depth) - top) / (bottom - top) * rect.height()
        y_bottom = (
            rect.top() + (min(bottom, interval.bottom_depth) - top) / (bottom - top) * rect.height()
        )
        interval_rect = QRectF(
            rect.left() + lane * lane_width,
            y_top,
            lane_width,
            max(0.2, y_bottom - y_top),
        )
        color = QColor(interval.color)
        if not color.isValid():
            color = QColor("#dbeafe")
        painter.fillRect(interval_rect, color)
        painter.setPen(QPen(QColor(visual.palette.border_strong), visual.layout.thin_rule_pt * 25.4 / 72.0))
        painter.drawRect(interval_rect)
        if interval_rect.height() >= 3.0:
            interval_name = localized_text(
                interval.name_i18n, language, legacy=interval.name
            )
            text = "\n".join(value for value in (interval.code, interval_name) if value)
            _set_scaled_unicode_font_points(painter, text, visual.typography.caption_pt,
                                            fit_rect=interval_rect.adjusted(0.5, 0.2, -0.5, -0.2),
                                            orientation=interval.text_orientation)
            painter.setPen(QColor(visual.palette.text))
            _paint_stratigraphy_label(
                painter,
                interval_rect,
                text,
                orientation=interval.text_orientation,
                position=interval.text_position,
            )
    painter.restore()


def _paint_cuttings_column(
    painter: QPainter,
    rect: QRectF,
    column: MasterlogColumnTemplate,
    session: ProjectSession,
    depth_range: tuple[float, float],
    lithotype_catalog: dict[str, CatalogLithotype],
    *,
    samples: Sequence[CuttingsSample] | None = None,
) -> None:
    visual = modern_oilfield_report_profile()
    well = session.current_well
    if well is None:
        return
    top, bottom = depth_range
    painter.save()
    painter.setClipRect(rect)
    source_samples = samples if samples is not None else well.cuttings
    for sample in source_samples:
        if sample.bottom_depth < top or sample.top_depth > bottom:
            continue
        visible_top = max(top, sample.top_depth)
        visible_bottom = min(bottom, sample.bottom_depth)
        y_top = rect.top() + (visible_top - top) / (bottom - top) * rect.height()
        y_bottom = rect.top() + (visible_bottom - top) / (bottom - top) * rect.height()
        x = rect.left()
        for component in sample.components:
            width = rect.width() * component.percentage / 100.0
            definition = lithotype_catalog.get(component.lithotype_id)
            color = definition.color if definition is not None else "#b0b0b0"
            pattern = definition.pattern_key if definition is not None else "solid"
            component_rect = QRectF(x, y_top, width, max(0.1, y_bottom - y_top))
            painter.fillRect(component_rect, masterlog_lithology_brush(painter, color, pattern))
            painter.setPen(QPen(QColor(visual.palette.border_strong), visual.layout.thin_rule_pt * 25.4 / 72.0))
            painter.drawRect(component_rect)
            if (
                component_rect.width() >= 8
                and component_rect.height() >= 4
                and bool(column.properties.get("show_interval_labels", False))
            ):
                code = definition.code if definition is not None else component.lithotype_id
                painter.setPen(QColor(visual.palette.text))
                painter.drawText(
                    component_rect,
                    Qt.AlignmentFlag.AlignCenter,
                    f"{code} {component.percentage:g}%",
                )
            x += width
    painter.restore()


def _paint_calcimetry_column(
    painter: QPainter,
    rect: QRectF,
    column: MasterlogColumnTemplate,
    dataset: Dataset,
    session: ProjectSession,
    depth_range: tuple[float, float],
    bindings: dict[str, str],
    *,
    samples: Sequence[CuttingsSample] | None = None,
    has_sample_calcimetry: bool | None = None,
) -> None:
    visual = modern_oilfield_report_profile()
    # Some providers store calcite/dolomite as LAS curves, while other jobs keep
    # them as discrete cuttings-sample analyses.  LAS geology import materializes
    # recognized calcimetry curves into factual sample intervals.  Once those
    # intervals exist they are the authoritative representation and the original
    # continuous LAS curves must not be painted underneath them a second time.
    # This mirrors TabletView and prevents duplicate/phantom "total carbonate"
    # traces in Masterlog/PDF output.
    well = session.current_well
    if well is None:
        if column.curve_mnemonics:
            _paint_curve_column(painter, rect, column, dataset, depth_range, bindings)
        return
    source_samples = samples if samples is not None else well.cuttings
    if has_sample_calcimetry is None:
        has_sample_calcimetry = any(
            sample.calcite_percent is not None
            or sample.dolomite_percent is not None
            or sample.total_carbonate_percent is not None
            for sample in well.cuttings
        )
    if column.curve_mnemonics and not has_sample_calcimetry:
        _paint_curve_column(painter, rect, column, dataset, depth_range, bindings)
    top, bottom = depth_range
    show_total = column.properties.get("calcimetry_show_total", True) is not False
    painter.save()
    painter.setClipRect(rect)
    for sample in source_samples:
        if sample.bottom_depth < top or sample.top_depth > bottom:
            continue
        if (
            sample.calcite_percent is None
            and sample.dolomite_percent is None
            and (sample.total_carbonate_percent is None or not show_total)
        ):
            continue
        y_top = rect.top() + (max(top, sample.top_depth) - top) / (bottom - top) * rect.height()
        y_bottom = (
            rect.top() + (min(bottom, sample.bottom_depth) - top) / (bottom - top) * rect.height()
        )
        height = max(0.2, y_bottom - y_top)
        calcite = sample.calcite_percent
        dolomite = sample.dolomite_percent
        total = sample.total_carbonate_percent if show_total else None
        residue = sample.insoluble_residue_percent
        left = rect.left()
        components = (
            ((total, "#14b8a6"), (residue, "#d1d5db"))
            if calcite is None and dolomite is None
            else ((calcite, "#22d3ee"), (dolomite, "#a78bfa"), (residue, "#d1d5db"))
        )
        orientation = str(column.properties.get(
            "calcimetry_label_orientation", "vertical_bottom_to_top",
        ))
        captions: list[tuple[QRectF, str]] = []
        for value, color in components:
            if value is None:
                continue
            numeric = min(100.0, max(0.0, float(value)))
            if numeric > 0.0:
                width = rect.width() * numeric / 100.0
                cell = QRectF(left, y_top, width, height)
                fill = QColor(color)
                fill.setAlpha(150)
                painter.fillRect(cell, fill)
                if cell.right() <= rect.right() + 1e-9:
                    captions.append((cell, f"{value:g}"))
                left += width
            else:
                painter.setPen(QPen(QColor(color), 0.7))
                painter.drawLine(QLineF(left, y_top, left, y_bottom))
        painter.setPen(QPen(QColor(visual.palette.border_strong), visual.layout.thin_rule_pt * 25.4 / 72.0))
        painter.drawRect(QRectF(rect.left(), y_top, rect.width(), height))
        # Draw only readable numbers in their own coloured cells. Use a
        # physical print font and test available space after rotation.
        painter.setPen(QColor(visual.palette.text))
        for cell, caption in captions:
            available_width = cell.width() - 0.6
            available_height = cell.height() - 0.6
            if orientation != "horizontal":
                available_width, available_height = available_height, available_width
            if available_width <= 0.0 or available_height <= 0.0:
                continue
            _set_scaled_unicode_font_points(painter, caption, visual.typography.caption_pt)
            bounds = painter.boundingRect(
                QRectF(0, 0, available_width, available_height),
                int(Qt.TextFlag.TextSingleLine | Qt.TextFlag.TextDontClip),
                caption,
            )
            if bounds.width() <= available_width and bounds.height() <= available_height:
                draw_oriented_text(
                    painter, cell, caption, orientation=orientation,
                    word_wrap=False, padding_x=0.3, padding_y=0.3,
                )
    painter.restore()


def _paint_lba_column(
    painter: QPainter,
    rect: QRectF,
    column: MasterlogColumnTemplate,
    session: ProjectSession,
    depth_range: tuple[float, float],
    language: AppLanguage = AppLanguage.RU,
    *,
    samples: Sequence[CuttingsSample] | None = None,
) -> None:
    visual = modern_oilfield_report_profile()
    well = session.current_well
    if well is None:
        return
    top, bottom = depth_range
    painter.save()
    painter.setClipRect(rect)
    source_samples = samples if samples is not None else well.cuttings
    for sample in source_samples:
        if sample.bottom_depth < top or sample.top_depth > bottom:
            continue
        intensity = normalized_lba_intensity(sample.lba_intensity)
        style = resolve_lba_type_style(sample.lba_type_id)
        has_lba = any(
            value not in (None, "")
            for value in (
                sample.lba_type_id,
                sample.lba_intensity,
                lba_color_code(sample.lba_color),
                sample.lba_distribution,
                sample.lba_cut,
                localized_text(
                    sample.lba_description_i18n,
                    language,
                    legacy=sample.lba_description,
                ),
            )
        )
        if not has_lba:
            continue
        y_top = rect.top() + (max(top, sample.top_depth) - top) / (bottom - top) * rect.height()
        y_bottom = (
            rect.top() + (min(bottom, sample.bottom_depth) - top) / (bottom - top) * rect.height()
        )
        sample_rect = QRectF(rect.left(), y_top, rect.width(), max(0.2, y_bottom - y_top))
        painter.setPen(QPen(QColor(visual.palette.border), visual.layout.thin_rule_pt * 25.4 / 72.0))
        painter.drawRect(sample_rect)
        lane_width = sample_rect.width() / 3.0
        for lane in (1, 2):
            painter.drawLine(
                QLineF(
                    sample_rect.left() + lane * lane_width,
                    sample_rect.top(),
                    sample_rect.left() + lane * lane_width,
                    sample_rect.bottom(),
                )
            )
        symbol_rect = QRectF(
            sample_rect.left(), sample_rect.top(), lane_width, sample_rect.height()
        )
        symbol_diameter = min(
            max(2.0, symbol_rect.height() * 0.72),
            max(2.0, symbol_rect.width() * 0.72),
            6.5,
        )
        _paint_lba_intensity_symbol(
            painter,
            symbol_rect.center().x(),
            symbol_rect.center().y(),
            symbol_diameter,
            QColor(style.color),
            intensity,
        )
        orientation = str(
            column.properties.get(
                "lba_label_orientation", "vertical_bottom_to_top"
            )
        )
        color_code = lba_color_code(sample.lba_color) or ""
        if sample_rect.height() >= 4.0 and color_code:
            _set_scaled_unicode_font_points(painter, color_code, visual.typography.caption_pt,
                                            fit_rect=QRectF(0, 0, lane_width - 0.4, sample_rect.height() - 0.4),
                                            orientation=orientation)
            painter.setPen(QColor(visual.palette.text))
            draw_oriented_text(
                painter,
                QRectF(
                    sample_rect.left() + lane_width,
                    sample_rect.top(),
                    lane_width,
                    sample_rect.height(),
                ),
                color_code,
                orientation=orientation,
                position="center",
                padding_x=0.2,
                padding_y=0.2,
            )
        if sample_rect.height() >= 4.0:
            _set_scaled_unicode_font_points(painter, style.code, visual.typography.caption_pt,
                                            fit_rect=QRectF(0, 0, lane_width - 0.4, sample_rect.height() - 0.4),
                                            orientation=orientation)
            painter.setPen(QColor(visual.palette.text))
            draw_oriented_text(
                painter,
                QRectF(
                    sample_rect.left() + lane_width * 2.0,
                    sample_rect.top(),
                    lane_width,
                    sample_rect.height(),
                ),
                style.code,
                orientation=orientation,
                position="center",
                padding_x=0.2,
                padding_y=0.2,
            )
    painter.restore()


def _paint_uniform_rock_description(
    painter: QPainter, rect: QRectF, description: str, color: QColor,
    *, point_size: float, word_wrap: bool = True, rich: bool = True,
) -> None:
    """Print readable plain text at one physical size, clipped per interval."""
    text = rock_description_plain_text(description, rich=rich)
    if not text:
        return
    painter.save()
    try:
        # Work in physical points inside the millimetre page transform.
        # A 9 pt font in a millimetre canvas has a nominal local pixel
        # size of 3.175, which Qt quantizes to 3 (about 8.5 physical pt).
        # A point canvas gives an exact integer local pixel size of 9.
        content_rect = rect.adjusted(0.6, 0.3, -0.6, -0.3)
        if content_rect.width() <= 0 or content_rect.height() <= 0:
            return
        painter.setClipRect(content_rect, Qt.ClipOperation.IntersectClip)
        painter.translate(content_rect.topLeft())
        painter.scale(25.4 / 72.0, 25.4 / 72.0)
        point_rect = QRectF(
            0, 0, content_rect.width() * 72.0 / 25.4,
            content_rect.height() * 72.0 / 25.4,
        )
        font = print_font(point_size, text=text)
        font.setPixelSize(max(1, round(point_size)))
        font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        font.setStyleStrategy(QFont.StyleStrategy.ForceOutline)
        font.setWeight(QFont.Weight.Normal)
        font.setItalic(False)
        font.setUnderline(False)
        font.setStrikeOut(False)
        painter.setFont(font)
        painter.setPen(color)
        _draw_fitted_interval_text(
            painter, point_rect, text,
            alignment=Qt.AlignmentFlag.AlignLeft,
            maximum_point_size=point_size,
            minimum_point_size=point_size,
            word_wrap=word_wrap,
            point_coordinates=True,
        )
    finally:
        painter.restore()


def _paint_lithology_descriptions(
    painter: QPainter,
    rect: QRectF,
    session: ProjectSession,
    depth_range: tuple[float, float],
    language: AppLanguage,
    lithotype_catalog: dict[str, CatalogLithotype],
    *,
    intervals: Sequence[LithologyInterval] | None = None,
    show_borders: bool = True,
) -> None:
    visual = modern_oilfield_report_profile()
    well = session.current_well
    if well is None:
        return
    painter.save()
    painter.setClipRect(rect)
    visible_intervals = (
        tuple(intervals)
        if intervals is not None
        else visible_lithology_intervals(well.lithology, depth_range)
    )
    for interval in visible_intervals:
        interval_rect = _interval_rect(rect, interval, depth_range)
        definition = lithotype_catalog.get(interval.lithotype_id)
        name = (
            _lithotype_name(definition, language)
            if definition is not None
            else interval.lithotype_id
        )
        description = localized_text(
            interval.description_i18n,
            language,
            legacy=interval.description,
        ).strip() or name
        if show_borders:
            painter.setPen(QPen(QColor(visual.palette.border), visual.layout.thin_rule_pt * 25.4 / 72.0))
            painter.drawRect(interval_rect)
        if interval_rect.height() >= 3.0:
            _paint_uniform_rock_description(
                painter, interval_rect, description, QColor(visual.palette.text),
                point_size=visual.typography.rock_description_pt, rich=False,
            )
    painter.restore()


def _paint_cuttings_descriptions(
    painter: QPainter,
    rect: QRectF,
    session: ProjectSession,
    depth_range: tuple[float, float],
    language: AppLanguage = AppLanguage.RU,
    *,
    samples: Sequence[CuttingsSample] | None = None,
    show_borders: bool = True,
) -> None:
    visual = modern_oilfield_report_profile()
    well = session.current_well
    if well is None:
        return
    top, bottom = depth_range
    painter.save()
    painter.setClipRect(rect)
    source_samples = samples if samples is not None else well.cuttings
    for sample in source_samples:
        description = localized_text(
            sample.description_i18n,
            language,
            legacy=sample.description,
        )
        if not description or sample.bottom_depth < top or sample.top_depth > bottom:
            continue
        y_top = rect.top() + (max(top, sample.top_depth) - top) / (bottom - top) * rect.height()
        y_bottom = (
            rect.top() + (min(bottom, sample.bottom_depth) - top) / (bottom - top) * rect.height()
        )
        sample_rect = QRectF(rect.left(), y_top, rect.width(), max(0.2, y_bottom - y_top))
        if show_borders:
            painter.setPen(QPen(QColor(visual.palette.border), visual.layout.thin_rule_pt * 25.4 / 72.0))
            painter.drawRect(sample_rect)
        if sample_rect.height() >= 3.0:
            _paint_uniform_rock_description(
                painter, sample_rect, description, QColor(visual.palette.text),
                point_size=visual.typography.rock_description_pt,
                word_wrap=sample.description_word_wrap,
            )
    painter.restore()


def _paint_sample_interpretations(
    painter: QPainter,
    rect: QRectF,
    session: ProjectSession,
    depth_range: tuple[float, float],
    language: AppLanguage = AppLanguage.RU,
    *,
    samples: Sequence[CuttingsSample] | None = None,
    show_borders: bool = True,
) -> None:
    visual = modern_oilfield_report_profile()
    well = session.current_well
    if well is None:
        return
    top, bottom = depth_range
    painter.save()
    painter.setClipRect(rect)
    source_samples = samples if samples is not None else well.cuttings
    for sample in source_samples:
        raw_description = localized_text(
            sample.description_i18n,
            language,
            legacy=sample.description,
        )
        description = _rich_text_to_plain(raw_description)
        conclusion = localized_text(
            sample.analysis_interpretation_i18n,
            language,
            legacy=sample.analysis_interpretation,
        ).strip()
        text = "\n".join(part for part in (description, conclusion) if part)
        if not text or sample.bottom_depth < top or sample.top_depth > bottom:
            continue
        y_top = rect.top() + (max(top, sample.top_depth) - top) / (bottom - top) * rect.height()
        y_bottom = (
            rect.top() + (min(bottom, sample.bottom_depth) - top) / (bottom - top) * rect.height()
        )
        sample_rect = QRectF(rect.left(), y_top, rect.width(), max(0.2, y_bottom - y_top))
        painter.fillRect(sample_rect, QColor(visual.palette.table_alt))
        if show_borders:
            painter.setPen(QPen(QColor(visual.palette.border_strong), visual.layout.thin_rule_pt * 25.4 / 72.0))
            painter.drawRect(sample_rect)
        if sample_rect.height() >= 3.0:
            _set_scaled_unicode_font_points(painter, text, visual.typography.body_pt)
            painter.setPen(QColor(visual.palette.text))
            _draw_fitted_interval_text(
                painter,
                sample_rect.adjusted(0.5, 0.25, -0.5, -0.25),
                text,
                alignment=_rich_text_alignment(raw_description),
                maximum_point_size=visual.typography.body_pt,
                word_wrap=sample.description_word_wrap,
            )
    painter.restore()


def _rich_text_to_plain(value: str | None) -> str:
    return rock_description_plain_text(value)


def _rich_text_alignment(value: str | None) -> Qt.AlignmentFlag:
    text = (value or "").strip()
    if not rock_description_is_rich_text(text):
        return Qt.AlignmentFlag.AlignLeft
    document = QTextDocument()
    document.setHtml(text)
    alignment = document.firstBlock().blockFormat().alignment()
    if alignment & Qt.AlignmentFlag.AlignRight:
        return Qt.AlignmentFlag.AlignRight
    if alignment & Qt.AlignmentFlag.AlignHCenter:
        return Qt.AlignmentFlag.AlignHCenter
    return Qt.AlignmentFlag.AlignLeft


def _draw_fitted_interval_text(
    painter: QPainter,
    rect: QRectF,
    text: str,
    *,
    alignment: Qt.AlignmentFlag,
    maximum_point_size: float,
    minimum_point_size: float = 3.5,
    word_wrap: bool = True,
    point_coordinates: bool = False,
) -> None:
    """Wrap, shrink and finally elide text without painting outside ``rect``.

    Fixed-size descriptions use a physical-point canvas to avoid rounding a
    9 pt glyph to three pre-transform millimetre pixels.
    """

    content = text.strip()
    if not content or rect.width() <= 0 or rect.height() <= 0:
        return
    painter.save()
    try:
        flags = alignment | Qt.AlignmentFlag.AlignTop
        if word_wrap:
            flags |= Qt.TextFlag.TextWordWrap
        measure_flags = flags | Qt.TextFlag.TextDontClip
        base_font = QFont(painter.font())

        def fits(candidate: str, point_size: float) -> bool:
            font = QFont(base_font)
            if point_coordinates:
                font.setPixelSize(max(1, round(point_size)))
            else:
                _set_scaled_font_points(painter, font, point_size)
            painter.setFont(font)
            bounds = painter.boundingRect(rect, int(measure_flags), candidate)
            return bounds.width() <= rect.width() + 0.1 and bounds.height() <= rect.height() + 0.1

        selected_size = float(maximum_point_size)
        while selected_size > minimum_point_size and not fits(content, selected_size):
            selected_size = max(minimum_point_size, selected_size - 0.5)

        rendered_text = content
        if not fits(rendered_text, selected_size):
            low, high = 1, len(content)
            best = 0
            while low <= high:
                middle = (low + high) // 2
                candidate = content[:middle].rstrip() + ("…" if middle < len(content) else "")
                if fits(candidate, selected_size):
                    best = middle
                    low = middle + 1
                else:
                    high = middle - 1
            if best <= 0:
                return
            rendered_text = content[:best].rstrip()
            if best < len(content):
                rendered_text += "…"

        painter.setClipRect(rect, Qt.ClipOperation.IntersectClip)
        painter.drawText(rect, int(flags), rendered_text)
    finally:
        painter.restore()


def _lithotype_name(definition: CatalogLithotype, language: AppLanguage) -> str:
    if language is AppLanguage.EN:
        return definition.name_en
    if language is AppLanguage.KK:
        return definition.name_kk or definition.name_ru
    return definition.name_ru



def _paint_annotations(
    painter: QPainter,
    column_rects: Sequence[tuple[MasterlogColumnTemplate, QRectF]],
    session: ProjectSession,
    depth_range: tuple[float, float],
    bindings: dict[str, str],
    language: AppLanguage = AppLanguage.RU,
) -> None:
    """Paint one page-wide annotation layer after every Masterlog column."""

    well = session.current_well
    if well is None or not column_rects:
        return
    depth_top, depth_bottom = depth_range
    if depth_bottom <= depth_top:
        return

    owner_by_id = {column.column_id: (column, rect) for column, rect in column_rects}
    default_owner = next(
        (
            item
            for item in column_rects
            if item[0].column_type != "depth"
        ),
        column_rects[0],
    )
    full_rect = QRectF(column_rects[0][1])
    for _column, rect in column_rects[1:]:
        full_rect = full_rect.united(rect)

    px_to_mm = 25.4 / 96.0
    pen_styles = {
        "solid": Qt.PenStyle.SolidLine,
        "dash": Qt.PenStyle.DashLine,
        "dot": Qt.PenStyle.DotLine,
    }
    painter.save()
    painter.setClipRect(full_rect)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    active_scope_id = annotation_scope_id_for_session(session)
    for item in well.canvas_objects:
        if not is_annotation_object(item):
            continue
        record = annotation_from_canvas(item)
        if not annotation_matches_scope(record, active_scope_id):
            continue
        if not record.visible or not record.print_enabled:
            continue
        annotation_text = localized_text(
            record.text_i18n, language, legacy=record.text
        )
        owner = owner_by_id.get(record.track_id or "", default_owner)
        column, rect = owner
        if record.depth is None or not isfinite(record.depth):
            continue
        depth = float(record.depth)
        if depth < depth_top or depth > depth_bottom:
            continue

        anchor_y = rect.top() + (depth - depth_top) / (depth_bottom - depth_top) * rect.height()
        anchor_x = rect.left() + rect.width() * min(1.0, max(0.0, record.x_fraction))
        if record.anchor is AnnotationAnchor.CURVE and record.parameter_mnemonic:
            curve_x = _parameter_symbol_x(
                rect,
                column,
                session.current_dataset,
                record.parameter_mnemonic,
                depth,
                bindings,
            )
            if curve_x is not None:
                anchor_x = curve_x

        resolved_layout = layout_annotation(
            record,
            anchor_x=anchor_x,
            anchor_y=anchor_y,
            bounds=LayoutRect(
                full_rect.left(),
                full_rect.top(),
                full_rect.width(),
                full_rect.height(),
            ),
            pixel_scale=px_to_mm,
            visible_margin=4.0,
            max_width=full_rect.width(),
            max_height=full_rect.height(),
        )
        box_geometry = resolved_layout.box
        box = QRectF(
            box_geometry.left,
            box_geometry.top,
            box_geometry.width,
            box_geometry.height,
        )
        style = record.style

        painter.save()
        if resolved_layout.leader_endpoint is not None:
            endpoint = QPointF(
                resolved_layout.leader_endpoint.x,
                resolved_layout.leader_endpoint.y,
            )
            leader = QPen(
                _color(style.leader_color, "#2563eb"),
                max(0.1, style.leader_width * px_to_mm),
                pen_styles.get(style.leader_style, Qt.PenStyle.SolidLine),
            )
            leader.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(leader)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawLine(QLineF(QPointF(anchor_x, anchor_y), endpoint))
            _paint_annotation_arrow(
                painter,
                QPointF(anchor_x, anchor_y),
                endpoint,
                style.arrow_style,
                _color(style.leader_color, "#2563eb"),
                max(1.4, 2.2 + style.leader_width * 0.55),
            )

        if style.rotation:
            painter.translate(box.center())
            painter.rotate(style.rotation)
            painter.translate(-box.center())
        radius = max(0.0, style.corner_radius * px_to_mm)
        if style.shadow:
            shadow = QColor("#0f172a")
            shadow.setAlpha(min(110, int(30 + style.shadow_blur * 5)))
            shadow_box = box.translated(
                style.shadow_offset_x * px_to_mm,
                style.shadow_offset_y * px_to_mm,
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(shadow)
            painter.drawRoundedRect(shadow_box, radius, radius)

        fill = _color(style.fill_color, "#ffffff")
        fill.setAlphaF(min(1.0, max(0.0, style.fill_opacity)))
        border = QPen(
            _color(style.border_color, "#2563eb"),
            max(0.0, style.border_width * px_to_mm),
            pen_styles.get(style.border_style, Qt.PenStyle.SolidLine),
        )
        painter.setPen(border if style.border_width > 0 else Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(box, radius, radius)

        padding = max(0.0, style.padding * px_to_mm)
        content = box.adjusted(padding, padding, -padding, -padding)
        asset = session.image_assets.get(record.asset_ref) if record.asset_ref else None
        if record.kind in {AnnotationKind.IMAGE, AnnotationKind.SYMBOL} and asset is not None:
            caption_height = 0.0
            if annotation_text:
                caption_height = min(content.height() * 0.35, max(4.0, style.font_size * 0.45))
            image_rect = content.adjusted(0.0, 0.0, 0.0, -caption_height)
            draw_image_asset(painter, image_rect, asset)
            if caption_height > 0:
                caption = QRectF(
                    content.left(),
                    content.bottom() - caption_height,
                    content.width(),
                    caption_height,
                )
                _paint_annotation_text(painter, caption, annotation_text, style)
        else:
            _paint_annotation_text(painter, content, annotation_text, style)
        painter.restore()

    painter.restore()


def _paint_annotation_text(
    painter: QPainter,
    rect: QRectF,
    text: str,
    style: AnnotationStyle,
) -> None:
    font = QFont(style.font_family)
    _set_scaled_font_points(painter, font, style.font_size)
    font.setBold(style.bold)
    font.setItalic(style.italic)
    font.setUnderline(style.underline)
    painter.setFont(font)
    painter.setPen(_color(style.text_color, "#0f172a"))
    flags = Qt.TextFlag.TextWordWrap
    flags |= {
        "left": Qt.AlignmentFlag.AlignLeft,
        "center": Qt.AlignmentFlag.AlignHCenter,
        "right": Qt.AlignmentFlag.AlignRight,
    }.get(style.alignment, Qt.AlignmentFlag.AlignLeft)
    flags |= {
        "top": Qt.AlignmentFlag.AlignTop,
        "center": Qt.AlignmentFlag.AlignVCenter,
        "bottom": Qt.AlignmentFlag.AlignBottom,
    }.get(style.vertical_alignment, Qt.AlignmentFlag.AlignTop)
    painter.drawText(rect, int(flags), text)


def _paint_annotation_arrow(
    painter: QPainter,
    anchor: QPointF,
    endpoint: QPointF,
    arrow_style: str,
    color: QColor,
    size: float,
) -> None:
    if arrow_style == "none":
        return
    vector = endpoint - anchor
    length = (vector.x() ** 2 + vector.y() ** 2) ** 0.5
    if length <= 1e-9:
        return
    ux, uy = vector.x() / length, vector.y() / length
    px, py = -uy, ux
    first = QPointF(
        anchor.x() + ux * size + px * size * 0.55,
        anchor.y() + uy * size + py * size * 0.55,
    )
    second = QPointF(
        anchor.x() + ux * size - px * size * 0.55,
        anchor.y() + uy * size - py * size * 0.55,
    )
    painter.save()
    painter.setPen(QPen(color, max(0.1, size * 0.12)))
    if arrow_style == "circle":
        painter.setBrush(color)
        painter.drawEllipse(anchor, size * 0.35, size * 0.35)
    elif arrow_style == "open":
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawLine(QLineF(anchor, first))
        painter.drawLine(QLineF(anchor, second))
    else:
        painter.setBrush(color)
        path = QPainterPath(anchor)
        path.lineTo(first)
        path.lineTo(second)
        path.closeSubpath()
        painter.drawPath(path)
    painter.restore()

def _paint_depth_symbols(
    painter: QPainter,
    rect: QRectF,
    template: MasterlogTemplate,
    column: MasterlogColumnTemplate,
    session: ProjectSession,
    depth_range: tuple[float, float],
) -> None:
    visual = modern_oilfield_report_profile()
    well = session.current_well
    if well is None:
        return
    top, bottom = depth_range
    if bottom <= top:
        return
    painter.save()
    painter.setClipRect(rect)
    for item in well.canvas_objects:
        if (
            item.object_type != "masterlog_symbol"
            or item.anchor_type not in {"depth", "interval", "parameter", "time"}
            or item.track_id != column.column_id
            or item.properties.get("template_id") != template.template_id
        ):
            continue
        symbol_top = item.top_depth if item.top_depth is not None else item.y
        symbol_bottom = (
            item.bottom_depth
            if item.anchor_type == "interval" and item.bottom_depth is not None
            else symbol_top
        )
        if (
            not isinstance(symbol_top, (int, float))
            or isinstance(symbol_top, bool)
            or not isinstance(symbol_bottom, (int, float))
            or isinstance(symbol_bottom, bool)
            or not isfinite(float(symbol_top))
            or not isfinite(float(symbol_bottom))
            or float(symbol_bottom) < top
            or float(symbol_top) > bottom
            or float(symbol_bottom) < float(symbol_top)
        ):
            continue
        asset_ref = item.properties.get("asset_ref")
        asset = session.image_assets.get(asset_ref) if isinstance(asset_ref, str) else None
        if asset is None:
            continue
        if (
            not isinstance(item.width, (int, float))
            or isinstance(item.width, bool)
            or not isinstance(item.height, (int, float))
            or isinstance(item.height, bool)
            or not isfinite(float(item.width))
            or not isfinite(float(item.height))
        ):
            continue
        width = min(max(float(item.width), 1.0), rect.width())
        y_top = rect.top() + (max(float(symbol_top), top) - top) / (bottom - top) * rect.height()
        if item.anchor_type == "interval":
            y_bottom = (
                rect.top()
                + (min(float(symbol_bottom), bottom) - top) / (bottom - top) * rect.height()
            )
            height = max(y_bottom - y_top, 0.1)
            y = (y_top + y_bottom) / 2.0
        else:
            height = min(max(float(item.height), 1.0), rect.height())
            y = y_top
        center_x = rect.center().x()
        if item.anchor_type == "parameter":
            parameter_x = _parameter_symbol_x(
                rect,
                column,
                session.current_dataset,
                item.parameter_mnemonic,
                float(symbol_top),
            )
            if parameter_x is None:
                continue
            center_x = parameter_x
        offset_x = (
            float(item.x)
            if isinstance(item.x, (int, float)) and not isinstance(item.x, bool) and isfinite(float(item.x))
            else 0.0
        )
        raw_offset_y = item.properties.get("offset_y_mm", 0.0)
        offset_y = (
            float(raw_offset_y)
            if isinstance(raw_offset_y, (int, float))
            and not isinstance(raw_offset_y, bool)
            and isfinite(float(raw_offset_y))
            else 0.0
        )
        center_x += offset_x
        y += offset_y
        symbol_rect = QRectF(center_x - width / 2.0, y - height / 2.0, width, height)
        if not draw_image_asset(painter, symbol_rect, asset):
            continue
        label = item.properties.get("label")
        if isinstance(label, str) and label:
            painter.setPen(QColor(visual.palette.text))
            _set_scaled_unicode_font_points(painter, label, visual.typography.caption_pt,
                fit_rect=QRectF(symbol_rect.right() + 0.5, y - 2.5, rect.right() - symbol_rect.right(), 5.0),
                word_wrap=False)
            painter.drawText(
                QRectF(symbol_rect.right() + 0.5, y - 2.5, rect.right() - symbol_rect.right(), 5.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                label,
            )
    painter.restore()


def _paint_depth_axis(painter: QPainter, rect: QRectF, depth_range: tuple[float, float]) -> None:
    """Paint depth labels; horizontal grid lines are owned by ``_paint_column_grid``."""

    visual = modern_oilfield_report_profile()
    painter.save()
    painter.setPen(QColor(visual.palette.text))
    for depth, _major in _aligned_depth_grid_values(depth_range, 1):
        label = f"{depth:g}"
        _set_scaled_unicode_font_points(painter, label, visual.typography.table_pt)
        y = _depth_value_to_y(rect, depth_range, depth)
        painter.drawText(
            QRectF(rect.left() + 0.5, y - 2.0, rect.width() - 1.0, 4.0),
            Qt.AlignmentFlag.AlignCenter,
            label,
        )
    painter.restore()


def masterlog_curve_bindings(template: MasterlogTemplate, dataset: Dataset) -> dict[str, str]:
    """Return explicit and safe automatic curve mappings for one Masterlog.

    A field LAS often uses vendor mnemonics such as ``S106`` or ``S202``.
    Saved user mappings always win; missing mappings are filled by the common
    semantic LAS resolver from mnemonic, description and unit evidence.
    Ambiguous parameters are intentionally left unresolved instead of choosing
    a random channel.
    """
    bindings: dict[str, str] = {}
    profiles = template.properties.get("dataset_curve_bindings", {})
    if isinstance(profiles, dict):
        raw = profiles.get(dataset.dataset_id, {})
        if isinstance(raw, dict):
            bindings.update(
                {
                    str(mnemonic): str(curve_id)
                    for mnemonic, curve_id in raw.items()
                    if isinstance(mnemonic, str)
                    and isinstance(curve_id, str)
                    and curve_id in dataset.curves
                }
            )

    targets = {
        mnemonic.strip().upper()
        for column in template.columns
        for mnemonic in column.curve_mnemonics
        if mnemonic.strip()
    }
    if targets:
        resolution = LasParameterResolver().resolve_dataset(
            dataset, targets=targets, minimum_confidence=0.65
        )
        for canonical, match in resolution.matches.items():
            bindings.setdefault(canonical, match.curve_id)
    return bindings


def _mapped_curve(dataset: Dataset, mnemonic: str, bindings: dict[str, str]) -> CurveData | None:
    curve_id = bindings.get(mnemonic)
    return (
        dataset.curves.get(curve_id)
        if curve_id is not None
        else dataset.curve_by_mnemonic(mnemonic)
    )


_MASTERLOG_CURVE_PEN_STYLES = {
    "solid": Qt.PenStyle.SolidLine,
    "dash": Qt.PenStyle.DashLine,
    "dot": Qt.PenStyle.DotLine,
    "dash_dot": Qt.PenStyle.DashDotLine,
}


_MASTERLOG_CURVE_PALETTE = (
    "#2563eb",
    "#dc2626",
    "#16a34a",
    "#9333ea",
    "#ea580c",
    "#0891b2",
    "#be185d",
    "#4f46e5",
)


def masterlog_curve_style(
    column: MasterlogColumnTemplate,
    mnemonic: str,
    curve_index: int,
) -> MasterlogCurveStyle:
    saved = column.curve_styles.get(mnemonic)
    if saved is not None:
        return saved
    color = (
        column.line_color
        if curve_index == 0
        else _MASTERLOG_CURVE_PALETTE[curve_index % len(_MASTERLOG_CURVE_PALETTE)]
    )
    return MasterlogCurveStyle(color, column.line_width, column.line_style)


def curve_x_range(
    column: MasterlogColumnTemplate,
    dataset: Dataset,
    bindings: dict[str, str] | None = None,
) -> tuple[float, float] | None:
    if column.x_min is not None and column.x_max is not None:
        return float(column.x_min), float(column.x_max)
    chunks: list[np.ndarray] = []
    for mnemonic in column.curve_mnemonics:
        curve = _mapped_curve(dataset, mnemonic, bindings or {})
        if curve is None:
            continue
        values = np.asarray(curve.values, dtype=np.float64)
        valid = np.isfinite(values)
        if column.x_scale == "logarithmic":
            valid &= values > 0
        if np.any(valid):
            chunks.append(values[valid])
    if not chunks:
        return None
    minimum = min(float(np.min(chunk)) for chunk in chunks)
    maximum = max(float(np.max(chunk)) for chunk in chunks)
    if maximum <= minimum:
        if column.x_scale == "logarithmic" and minimum > 0:
            return minimum / 1.1, maximum * 1.1
        padding = max(abs(minimum) * 0.05, 1.0)
        return minimum - padding, maximum + padding
    return minimum, maximum


def curve_display_range(
    column: MasterlogColumnTemplate,
    dataset: Dataset | None,
    mnemonic: str,
    bindings: dict[str, str] | None = None,
) -> tuple[float, float] | None:
    style = column.curve_styles.get(mnemonic)
    if style is not None and style.x_min is not None and style.x_max is not None:
        return float(style.x_min), float(style.x_max)
    if dataset is None:
        if column.x_min is not None and column.x_max is not None:
            return float(column.x_min), float(column.x_max)
        return None
    return curve_x_range(column, dataset, bindings)


def _parameter_symbol_x(
    rect: QRectF,
    column: MasterlogColumnTemplate,
    dataset: Dataset | None,
    mnemonic: str | None,
    depth: float,
    bindings: dict[str, str] | None = None,
) -> float | None:
    if dataset is None or not mnemonic or mnemonic not in column.curve_mnemonics:
        return None
    curve = _mapped_curve(dataset, mnemonic, bindings or {})
    x_range = curve_display_range(column, dataset, mnemonic, bindings)
    if curve is None or x_range is None:
        return None
    depths = np.asarray(dataset.active_index.values, dtype=np.float64)
    values = np.asarray(curve.values, dtype=np.float64)
    if depths.shape != values.shape:
        return None
    valid = np.isfinite(depths) & np.isfinite(values)
    if column.x_scale == "logarithmic":
        valid &= values > 0
    if not np.any(valid):
        return None
    indexes = np.flatnonzero(valid)
    nearest = int(indexes[np.argmin(np.abs(depths[indexes] - depth))])
    value = float(values[nearest])
    minimum, maximum = x_range
    if column.x_scale == "logarithmic":
        if value <= 0 or minimum <= 0 or maximum <= 0:
            return None
        value, minimum, maximum = map(float, np.log10((value, minimum, maximum)))
    if maximum <= minimum:
        return None
    fraction = min(1.0, max(0.0, (value - minimum) / (maximum - minimum)))
    return rect.left() + rect.width() * fraction


def _curve_uses_point_presentation(mnemonic: str, curve: CurveData) -> bool:
    return uses_curve_point_presentation(
        (mnemonic, curve.metadata.original_mnemonic, curve.metadata.canonical_mnemonic)
    )


def _paint_curve_column(
    painter: QPainter,
    rect: QRectF,
    column: MasterlogColumnTemplate,
    dataset: Dataset,
    depth_range: tuple[float, float],
    bindings: dict[str, str],
) -> None:
    """Paint curves without bridging LAS NULL intervals.

    Screen and printed output use the same gap-preserving sampler.  Numeric zero
    remains a real point on a linear track; missing values stay NaN and terminate
    the current QPainterPath segment.
    """
    depth = np.asarray(dataset.active_index.values, dtype=np.float64)
    top, bottom = depth_range
    painter.save()
    painter.setClipRect(rect)
    for curve_index, mnemonic in enumerate(column.curve_mnemonics):
        curve = _mapped_curve(dataset, mnemonic, bindings)
        if curve is None:
            continue
        x_range = curve_display_range(column, dataset, mnemonic, bindings)
        if x_range is None:
            continue
        minimum, maximum = x_range
        logarithmic = column.x_scale == "logarithmic"
        if logarithmic:
            if minimum <= 0 or maximum <= 0:
                continue
            minimum, maximum = float(np.log10(minimum)), float(np.log10(maximum))
        source_values = np.asarray(curve.values, dtype=np.float64)
        if source_values.shape != depth.shape:
            continue
        point_series = _curve_uses_point_presentation(mnemonic, curve)
        if point_series:
            # Masterlog coordinates are millimetric; keep roughly one scatter
            # observation per 0.6 mm of vertical output, with a hard ceiling.
            point_budget = max(64, min(800, int(max(rect.height(), 1.0) / 0.6)))
            values, sampled_depth = select_gas_scatter_samples(
                depth,
                source_values,
                top,
                bottom,
                max_points=point_budget,
                positive_values_only=logarithmic,
            )
        else:
            values, sampled_depth = select_visible_samples(
                depth,
                source_values,
                top,
                bottom,
                max_points=5000,
                positive_values_only=logarithmic,
            )
        if not values.size:
            continue
        if logarithmic:
            transformed = np.full(values.shape, np.nan, dtype=np.float64)
            valid = np.isfinite(values) & (values > 0.0)
            transformed[valid] = np.log10(values[valid])
            values = transformed

        curve_style = masterlog_curve_style(column, mnemonic, curve_index)
        color = _color(curve_style.color, column.line_color)
        if point_series:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            radius = GAS_PRINT_POINT_RADIUS_PT * 25.4 / 72.0
            for value, depth_value in zip(values, sampled_depth, strict=True):
                if not np.isfinite(value) or not np.isfinite(depth_value):
                    continue
                x_fraction = min(
                    1.0,
                    max(0.0, (float(value) - minimum) / (maximum - minimum)),
                )
                y_fraction = (float(depth_value) - top) / (bottom - top)
                point_x = rect.left() + rect.width() * x_fraction
                point_y = rect.top() + rect.height() * y_fraction
                painter.drawEllipse(
                    QRectF(
                        point_x - radius,
                        point_y - radius,
                        radius * 2.0,
                        radius * 2.0,
                    )
                )
            painter.setBrush(Qt.BrushStyle.NoBrush)
            continue

        painter.setPen(
            QPen(
                color,
                curve_style.width,
                _MASTERLOG_CURVE_PEN_STYLES[curve_style.line_style],
            )
        )
        path = QPainterPath()
        drawing = False
        for value, depth_value in zip(values, sampled_depth, strict=True):
            if not np.isfinite(value) or not np.isfinite(depth_value):
                drawing = False
                continue
            x_fraction = min(1.0, max(0.0, (float(value) - minimum) / (maximum - minimum)))
            y_fraction = (float(depth_value) - top) / (bottom - top)
            point_x = rect.left() + rect.width() * x_fraction
            point_y = rect.top() + rect.height() * y_fraction
            if drawing:
                path.lineTo(point_x, point_y)
            else:
                path.moveTo(point_x, point_y)
                drawing = True
        painter.drawPath(path)
    painter.restore()


def _header_text(
    element: MasterlogHeaderElement,
    session: ProjectSession,
    template: MasterlogTemplate,
    language: AppLanguage = AppLanguage.RU,
) -> str:
    if element.element_type == "text":
        localized_key = {
            AppLanguage.RU: "text_ru",
            AppLanguage.KK: "text_kk",
            AppLanguage.EN: "text_en",
        }[language]
        value = element.properties.get(localized_key, element.properties.get("text"))
        return str(value) if isinstance(value, (str, int, float)) else ""
    field = element.properties.get("field")
    if not isinstance(field, str):
        return "{field}"
    resolved = resolve_header_field(session, field, template, language)
    if resolved is not None:
        return resolved
    missing_text = element.properties.get("missing_text")
    return str(missing_text) if isinstance(missing_text, str) else "{" + field + "}"


def _color(value: object, fallback: str) -> QColor:
    color = QColor(value) if isinstance(value, str) else QColor(fallback)
    return color if color.isValid() else QColor(fallback)


def _pen(properties: dict[str, object], fallback: str, fallback_width: float) -> QPen:
    width = properties.get("width", fallback_width)
    normalized = (
        float(width)
        if isinstance(width, (int, float))
        and not isinstance(width, bool)
        and 0.1 <= float(width) <= 20.0
        else fallback_width
    )
    return QPen(_color(properties.get("color"), fallback), normalized)
