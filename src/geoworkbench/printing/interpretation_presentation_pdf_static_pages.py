"""Render the static pages and visible link controls for a presentation PDF."""

from __future__ import annotations

from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QPointF, QRectF, QSizeF
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPageLayout, QPageSize, QPainter, QPdfWriter

from geoworkbench.printing.interpretation_presentation_pdf_export import RenderedPresentationPdfPages
from geoworkbench.printing.interpretation_presentation_text_layout import (
    PresentationTextPage,
    paginate_presentation_text,
)
from geoworkbench.services.interpretation_presentation_chart_pages import PresentationChartPages
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect
from geoworkbench.services.interpretation_presentation_content import PresentationAnnotationCard
from geoworkbench.services.interpretation_presentation_intervals import PresentationReportInterval


_PAGE_WIDTH, _PAGE_HEIGHT = 960, 540
_PANEL_LEFT, _PANEL_RIGHT = 520, 934
_ROW_TOP, _ROW_HEIGHT = 82, 48
_CARD_TEXT_HEIGHT = 350
_LABELS = {
    "ru": ("Обзор", "Карточка", "К обзору", "стр.", "Нет выбранных объектов"),
    "kk": ("Шолу", "Карточка", "Шолуға", "б.", "Таңдалған нысандар жоқ"),
    "en": ("Overview", "Card", "Back to overview", "p.", "No selected objects"),
}


def _object_text(
    item: PresentationReportInterval | PresentationAnnotationCard, unit: str,
) -> tuple[str, str]:
    details: tuple[str | None, ...]
    if isinstance(item, PresentationReportInterval):
        title = item.label or item.object_id
        depth = f"{item.top_depth} – {item.bottom_depth} {unit}"
        details = (item.interpretation_name, item.interval_type, item.primary_mnemonic,
                   item.fluid_hypothesis, item.comment)
    else:
        annotation = item.annotation
        title = annotation.kind.value
        depth = f"{annotation.top_depth} {unit}"
        if annotation.top_depth != annotation.bottom_depth:
            depth = f"{annotation.top_depth} – {annotation.bottom_depth} {unit}"
        measurements = item.measurements
        values = () if measurements is None else tuple(
            f"{value.mnemonic}: {value.value if value.value is not None else '—'} {value.unit}"
            for value in measurements.values
        )
        details = (annotation.text, *values)
    return f"{title}\n{depth}", "\n".join((title, depth, *(detail for detail in details if detail)))


def _draw_lines(
    painter: QPainter, page: PresentationTextPage, font: QFont, left: float, top: float,
) -> None:
    painter.setFont(font)
    painter.setPen(QColor("#172638"))
    ascent = QFontMetricsF(font, painter.device()).ascent()
    for line in page.lines:
        painter.drawText(QPointF(left, top + ascent), line.text)
        top += line.height


def render_presentation_pdf_static_pages(
    layout: PresentationChartPages, report_name: str,
) -> RenderedPresentationPdfPages:
    """Draw a 16:9 title, overview rows and paginated cards in PDF points.

    The existing page plan fixes the number of card continuations. Refuse a
    layout whose measured text or chart does not fit the reserved regions.
    """
    if layout.capture.target != "interactive_pdf":
        raise ValueError("Interactive PDF layout required")
    overview_label, card_label, return_label, page_label, empty_label = _LABELS[layout.capture.language]
    objects = {item.object_id: item for item in layout.capture.objects}
    links = {entry.object_id: entry for entry in layout.navigation}
    rows: dict[str, PlacementRect] = {}
    returns: dict[int, PlacementRect] = {}
    card_content: dict[str, tuple[PresentationTextPage, ...]] = {}

    buffer = QBuffer()
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
        raise RuntimeError("Cannot open presentation PDF buffer")
    writer = QPdfWriter(buffer)
    writer.setResolution(72)
    writer.setPageSize(QPageSize(QSizeF(_PAGE_WIDTH, _PAGE_HEIGHT), QPageSize.Unit.Point, "16:9"))
    writer.setPageMargins(QMarginsF(), QPageLayout.Unit.Point)
    writer.setTitle(report_name)
    painter = QPainter()
    if not painter.begin(writer):
        raise RuntimeError("Cannot start presentation PDF painter")
    body_font = QFont("Sans Serif", 11)
    heading_font = QFont("Sans Serif", 18)

    def text(value: str, font: QFont, area: PlacementRect) -> None:
        pages = paginate_presentation_text(
            value, font, painter.device(), width=area.width, first_page_height=area.height,
            continuation_height=area.height, max_pages=1,
        )
        if pages:
            _draw_lines(painter, pages[0], font, area.left, area.top)

    try:
        for index, item in enumerate(layout.pages):
            if item.page.index != index or (index and not writer.newPage()):
                raise ValueError("Cannot render presentation page in planned order")
            page = item.page
            if item.chart is not None and item.chart.placement.destination.right > _PANEL_LEFT - 12:
                raise ValueError("Presentation chart overlaps the static page panel")

            if page.kind == "title":
                text(report_name, heading_font, PlacementRect(50, 160, 910, 400))
            elif page.kind == "overview":
                text(overview_label, heading_font, PlacementRect(_PANEL_LEFT, 26, _PANEL_RIGHT, 69))
                if not page.object_ids:
                    text(empty_label, body_font, PlacementRect(_PANEL_LEFT, _ROW_TOP, _PANEL_RIGHT, 129))
                for row, object_id in enumerate(page.object_ids):
                    top = _ROW_TOP + row * _ROW_HEIGHT
                    area = PlacementRect(_PANEL_LEFT, top, _PANEL_RIGHT, top + _ROW_HEIGHT - 3)
                    if area.bottom > _PAGE_HEIGHT - 24:
                        raise ValueError("Too many overview rows for the presentation page")
                    summary, _ = _object_text(objects[object_id], layout.capture.geometry.depth_unit)
                    painter.fillRect(QRectF(area.left, area.top, area.width, area.height), QColor("#eaf1f8"))
                    page_number = links[object_id].first_card_index + 1
                    text(f"{summary}  ·  {page_label} {page_number}", body_font,
                         PlacementRect(area.left + 8, area.top + 4, area.right - 8, area.bottom - 4))
                    rows[object_id] = area
            elif page.kind == "card":
                object_id, = page.object_ids
                _, detail = _object_text(objects[object_id], layout.capture.geometry.depth_unit)
                if page.card_part is None or page.card_parts is None:
                    raise ValueError("Presentation card continuation is incomplete")
                if object_id not in card_content:
                    card_content[object_id] = paginate_presentation_text(
                        detail, body_font, writer, width=_PANEL_RIGHT - _PANEL_LEFT,
                        first_page_height=_CARD_TEXT_HEIGHT, continuation_height=_CARD_TEXT_HEIGHT,
                        max_pages=page.card_parts,
                    )
                pages = card_content[object_id]
                if len(pages) != page.card_parts:
                    raise ValueError("Measured card text does not match the presentation page plan")
                text(f"{card_label} {page.card_part}/{page.card_parts}", heading_font,
                     PlacementRect(_PANEL_LEFT, 26, _PANEL_RIGHT, 69))
                _draw_lines(painter, pages[page.card_part - 1], body_font, _PANEL_LEFT, _ROW_TOP)
                area = PlacementRect(_PANEL_LEFT, 466, _PANEL_RIGHT, 503)
                painter.fillRect(QRectF(area.left, area.top, area.width, area.height), QColor("#eaf1f8"))
                text(return_label, body_font,
                     PlacementRect(area.left + 8, area.top + 8, area.right - 8, area.bottom - 5))
                returns[index] = area
    finally:
        painter.end()
        del writer
        buffer.close()
    return RenderedPresentationPdfPages(buffer.data().data(), rows, returns)
