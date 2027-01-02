"""Render the static pages and visible link controls for a presentation PDF."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from math import ceil
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QPointF, QRectF, QSizeF
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPageLayout, QPageSize, QPainter, QPdfWriter

from geoworkbench.domain.models import IndexType
from geoworkbench.printing.interpretation_presentation_pdf_export import (
    RenderedPresentationPdfPages,
    export_presentation_pdf,
)
from geoworkbench.printing.interpretation_presentation_text_layout import (
    PresentationTextPage,
    paginate_presentation_text,
)
from geoworkbench.printing.interpretation_presentation_object_text import PRESENTATION_LABELS, presentation_object_text
from geoworkbench.printing.unicode_support import print_font
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation_legacy import HydrocarbonInterpretationReport
from geoworkbench.services.interpretation_presentation_candidate_source import PresentationCandidateReport
from geoworkbench.services.interpretation_presentation_chart_pages import PresentationChartPages
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect
from geoworkbench.services.interpretation_presentation_content import (
    ConfirmedPresentationContent,
    PresentationAnnotationCard,
    PresentationContentData,
)
from geoworkbench.services.interpretation_presentation_document_text import (
    PresentationNarrativeKind, presentation_narratives, presentation_title_lines,
)
from geoworkbench.services.interpretation_presentation_intervals import PresentationReportInterval
from geoworkbench.services.interpretation_presentation_document_scope import PresentationDocumentScope

from geoworkbench.services.interpretation_presentation_legacy_alignment import (
    ConfirmedPresentationLegacyAlignment,
)
from geoworkbench.services.interpretation_presentation_page_map import (
    MAX_PRESENTATION_PAGES,
    PresentationCardPagination, PresentationNarrativePagination, PresentationPageMap,
    build_presentation_page_map, validate_presentation_narrative_pages,
)
from geoworkbench.services.report_output_transaction import ReportOverwriteConsent, ReportOutputTransactionResult


_PAGE_WIDTH, _PAGE_HEIGHT = 960, 540
_PANEL_LEFT, _PANEL_RIGHT = 520, 934
_ROW_TOP, _ROW_MIN_HEIGHT = 82, 60
_ROW_BOTTOM, _ROW_GAP = _PAGE_HEIGHT - 24, 6
_ROW_HORIZONTAL_PADDING, _ROW_VERTICAL_PADDING = 12, 7
_ROW_PAGE_NUMBER_LEFT = _PANEL_RIGHT - 72
_CARD_TEXT_HEIGHT = 362
_NARRATIVE_HEADING = PlacementRect(50, 34, 910, 90)
_NARRATIVE_BODY = PlacementRect(50, 105, 910, 512)
_CHART_VIEWPORT = PlacementRect(6, 8, _PANEL_LEFT - 20, _PAGE_HEIGHT - 8)


def _draw_lines(
    painter: QPainter, page: PresentationTextPage, font: QFont, left: float, top: float, ink: str = "#172638",
) -> None:
    painter.setFont(font)
    painter.setPen(QColor(ink))
    ascent = QFontMetricsF(font, painter.device()).ascent()
    for line in page.lines:
        painter.drawText(QPointF(left, top + ascent), line.text)
        top += line.height


def _draw_card(painter: QPainter, page: PresentationTextPage, font: QFont, first: bool) -> None:
    """Space short cards by paragraph, preserving measured wraps and page breaks."""
    painter.setFont(font)
    ascent = QFontMetricsF(font, painter.device()).ascent()
    gaps = sum(bool(line.break_after) for line in page.lines[:-1])
    extra = min(14.0, max(0.0, _CARD_TEXT_HEIGHT - page.used_height) / max(1, gaps))
    y = 86.0
    paragraph = 0
    for line in page.lines:
        if first and paragraph < 2:
            painter.fillRect(QRectF(_PANEL_LEFT + 4, y, _PANEL_RIGHT - _PANEL_LEFT - 4, line.height + extra), QColor("#d9edee"))
        painter.setPen(QColor("#07595c" if first and paragraph < 2 else "#172638"))
        painter.drawText(QPointF(_PANEL_LEFT + 14, y + ascent), line.text)
        y += line.height
        if line.break_after:
            paragraph += 1
            y += extra


def _configure_writer(writer: QPdfWriter) -> None:
    writer.setResolution(72)
    writer.setPageSize(QPageSize(QSizeF(_PAGE_WIDTH, _PAGE_HEIGHT), QPageSize.Unit.Point, "16:9"))
    writer.setPageMargins(QMarginsF(), QPageLayout.Unit.Point)


def _searchable_font(size: float, *, bold: bool = False) -> QFont:
    font = print_font(size, bold=bold)
    # QPdfWriter can encode optional Latin ligatures as compatibility characters.
    # Keep the same font for measuring and drawing, with required shaping enabled.
    if hasattr(QFont, "Tag") and hasattr(font, "setFeature"):
        font.setFeature(QFont.Tag("liga"), 0)
    return font


def _body_font() -> QFont:
    return _searchable_font(13)


def _measure_overview(
    objects: Iterable[PresentationReportInterval | PresentationAnnotationCard],
    unit: str,
    axis: IndexType,
    language: str,
    writer: QPdfWriter, font: QFont,
) -> tuple[int, dict[str, PresentationTextPage]]:
    width = _ROW_PAGE_NUMBER_LEFT - _PANEL_LEFT - 2 * _ROW_HORIZONTAL_PADDING
    height = _ROW_BOTTOM - _ROW_TOP - 2 * _ROW_VERTICAL_PADDING
    summaries = {}
    row_height = _ROW_MIN_HEIGHT
    for item in objects:
        summary, _ = presentation_object_text(item, unit, axis, language)
        page, = paginate_presentation_text(
            summary, font, writer, width=width, first_page_height=height,
            continuation_height=height, max_pages=1,
        )
        summaries[item.object_id] = page
        row_height = max(row_height, ceil(page.used_height) + 2 * _ROW_VERTICAL_PADDING + _ROW_GAP)
    return row_height, summaries


def _measure_card(
    detail: str, writer: QPdfWriter, max_pages: int, font: QFont,
) -> tuple[PresentationTextPage, ...]:
    return paginate_presentation_text(
        detail, font, writer, width=_PANEL_RIGHT - _PANEL_LEFT - 28,
        first_page_height=_CARD_TEXT_HEIGHT, continuation_height=_CARD_TEXT_HEIGHT,
        max_pages=max_pages,
    )


def _measure_narratives(
    scope: PresentationDocumentScope, language: str, writer: QPdfWriter, font: QFont,
) -> dict[PresentationNarrativeKind, tuple[PresentationTextPage, ...]]:
    return {
        section.kind: paginate_presentation_text(
            section.text, font, writer, width=_NARRATIVE_BODY.width,
            first_page_height=_NARRATIVE_BODY.height, continuation_height=_NARRATIVE_BODY.height,
        ) for section in presentation_narratives(scope, language)
    }


@dataclass(frozen=True, slots=True)
class _MeasuredPdf:
    capacity: int
    row_height: int
    summaries: dict[str, PresentationTextPage]
    cards: dict[str, tuple[PresentationTextPage, ...]]
    narratives: dict[PresentationNarrativeKind, tuple[PresentationTextPage, ...]]

    @property
    def card_paginations(self) -> tuple[PresentationCardPagination, ...]:
        return tuple(PresentationCardPagination(key, len(pages)) for key, pages in self.cards.items())

    @property
    def narrative_paginations(self) -> tuple[PresentationNarrativePagination, ...]:
        return tuple(PresentationNarrativePagination(kind, len(pages)) for kind, pages in self.narratives.items())


def _measure_pdf(
    objects: tuple[PresentationReportInterval | PresentationAnnotationCard, ...],
    unit: str, axis: IndexType, language: str, scope: PresentationDocumentScope,
    writer: QPdfWriter, font: QFont,
) -> _MeasuredPdf:
    if len(objects) > MAX_PRESENTATION_PAGES - 2:
        raise ValueError("Presentation PDF page limit exceeded")
    row_height, summaries = _measure_overview(objects, unit, axis, language, writer, font)
    capacity = (_ROW_BOTTOM - _ROW_TOP + _ROW_GAP) // row_height
    if capacity < 1:
        raise ValueError("Overview label does not fit the reserved page area")
    narratives = _measure_narratives(scope, language, writer, font)
    overviews = max(1, (len(objects) + capacity - 1) // capacity)
    remaining = MAX_PRESENTATION_PAGES - 1 - overviews - sum(len(pages) for pages in narratives.values())
    if len(objects) > remaining:
        raise ValueError("Presentation PDF page limit exceeded")
    cards = {}
    for item in objects:
        if remaining < 1 or item.object_id in cards:
            raise ValueError("Invalid presentation PDF page or object count")
        _, detail = presentation_object_text(item, unit, axis, language)
        pages = _measure_card(detail, writer, remaining, font)
        cards[item.object_id] = pages
        remaining -= len(pages)
    return _MeasuredPdf(capacity, row_height, summaries, cards, narratives)


def plan_presentation_pdf_cards(data: PresentationContentData) -> tuple[PresentationCardPagination, ...]:
    """Standalone card measurement; production renders the same measurement directly."""
    if data.target != "interactive_pdf":
        raise ValueError("Interactive PDF layout required")
    buffer = QBuffer()
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
        raise RuntimeError("Cannot open presentation PDF measurement buffer")
    writer = QPdfWriter(buffer)
    _configure_writer(writer)
    try:
        return _measure_pdf(data.objects, data.depth_unit, data.axis_type, data.language,
                            data.document_scope, writer, _body_font()).card_paginations
    finally:
        del writer
        buffer.close()


@dataclass(frozen=True, slots=True)
class _RenderedPdfPlan:
    rendered: RenderedPresentationPdfPages
    page_map: PresentationPageMap
    measured: _MeasuredPdf


def export_static_presentation_pdf(
    output: str | Path,
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    confirmation: ConfirmedPresentationContent,
    *,
    get_active_confirmation: Callable[[], ConfirmedPresentationContent | None],
    report_source: PresentationCandidateReport | None,
    report_name: str,
    legacy_alignment: ConfirmedPresentationLegacyAlignment | None = None,
    get_active_legacy_alignment: Callable[[], ConfirmedPresentationLegacyAlignment | None] | None = None,
    overwrite: bool = False,
    consent: ReportOverwriteConsent | None = None,
) -> ReportOutputTransactionResult:
    """Measure, render and publish the link-navigation presentation PDF."""
    if confirmation is not get_active_confirmation():
        raise ValueError("Combined presentation confirmation is not active")
    data = confirmation.review.data
    if data.target != "interactive_pdf":
        raise ValueError("Interactive PDF layout required")

    def build_map(measured: _MeasuredPdf) -> PresentationPageMap:
        return build_presentation_page_map(data, overview_rows_per_page=measured.capacity,
            card_paginations=measured.card_paginations, narrative_paginations=measured.narrative_paginations)

    # Static PDF text/links are rendered before the chart capture, with the
    # very same QPdfWriter and body font used to measure the page plan.
    plan = _render_presentation_pdf_text(
        report_name, objects=data.objects, scope=data.document_scope, language=data.language,
        axis=data.axis_type, unit=data.depth_unit, top=data.depth_range.top_depth,
        bottom=data.depth_range.bottom_depth, build_map=build_map,
    )

    def render_captured(layout: PresentationChartPages) -> RenderedPresentationPdfPages:
        capture = layout.capture
        if (capture.target, capture.well_id, capture.dataset_id, capture.axis_id, capture.axis_type,
                capture.language, capture.objects, capture.document_scope, capture.geometry.depth_unit,
                capture.geometry.top_depth, capture.geometry.bottom_depth) != (
                data.target, data.well_id, data.dataset_id, data.axis_id, data.axis_type,
                data.language, data.objects, data.document_scope, data.depth_unit,
                data.depth_range.top_depth, data.depth_range.bottom_depth):
            raise ValueError("Captured presentation source differs from measured PDF text plan")
        if PresentationPageMap(tuple(item.page for item in layout.pages), layout.navigation) != plan.page_map:
            raise ValueError("Captured presentation page map differs from measured PDF text plan")
        _validate_static_chart_areas(layout)
        return plan.rendered

    return export_presentation_pdf(
        output, session, report, confirmation, get_active_confirmation=get_active_confirmation,
        report_source=report_source, report_name=report_name, overview_rows_per_page=plan.measured.capacity,
        card_paginations=plan.measured.card_paginations, narrative_paginations=plan.measured.narrative_paginations, overview_viewport=_CHART_VIEWPORT, card_viewport=_CHART_VIEWPORT,
        render_pages=render_captured,
        legacy_alignment=legacy_alignment, get_active_legacy_alignment=get_active_legacy_alignment,
        overwrite=overwrite, consent=consent,
    )


def _validate_static_chart_areas(layout: PresentationChartPages) -> None:
    for item in layout.pages:
        if item.chart is not None and (item.page.kind not in ("overview", "card")
                or item.chart.placement.destination.right > _PANEL_LEFT - 12):
            raise ValueError("Presentation chart overlaps the static page panel or text-only page")


def render_presentation_pdf_static_pages(
    layout: PresentationChartPages, report_name: str,
) -> RenderedPresentationPdfPages:
    """Draw a supplied independent page map, rejecting incompatible text."""
    capture = layout.capture
    if capture.target != "interactive_pdf":
        raise ValueError("Interactive PDF layout required")
    _validate_static_chart_areas(layout)
    page_map = PresentationPageMap(tuple(item.page for item in layout.pages), layout.navigation)
    return _render_presentation_pdf_text(
        report_name, objects=capture.objects, scope=capture.document_scope, language=capture.language,
        axis=capture.axis_type, unit=capture.geometry.depth_unit, top=capture.geometry.top_depth,
        bottom=capture.geometry.bottom_depth, build_map=lambda _: page_map,
    ).rendered


def _render_presentation_pdf_text(
    report_name: str, *,
    objects: tuple[PresentationReportInterval | PresentationAnnotationCard, ...],
    scope: PresentationDocumentScope, language: str, axis: IndexType, unit: str,
    top: float, bottom: float, build_map: Callable[[_MeasuredPdf], PresentationPageMap],
) -> _RenderedPdfPlan:
    """Measure once and draw the exact text using a single PDF device."""
    overview_label, card_label, return_label, page_label, empty_label = PRESENTATION_LABELS[language]
    rows: dict[str, PlacementRect] = {}
    returns: dict[int, PlacementRect] = {}

    buffer = QBuffer()
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
        raise RuntimeError("Cannot open presentation PDF buffer")
    writer = QPdfWriter(buffer)
    _configure_writer(writer)
    writer.setTitle(report_name)
    painter = QPainter()
    if not painter.begin(writer):
        raise RuntimeError("Cannot start presentation PDF painter")
    body_font = _body_font()
    heading_font = _searchable_font(18, bold=True)

    def text(value: str, font: QFont, area: PlacementRect, ink: str = "#172638") -> None:
        pages = paginate_presentation_text(
            value, font, painter.device(), width=area.width, first_page_height=area.height,
            continuation_height=area.height, max_pages=1,
        )
        if pages:
            _draw_lines(painter, pages[0], font, area.left, area.top, ink)

    try:
        measured = _measure_pdf(objects, unit, axis, language, scope, writer, body_font)
        page_map = build_map(measured)
        validate_presentation_narrative_pages(page_map.pages, scope, language)
        sections = {section.kind: section for section in presentation_narratives(scope, language)}
        links = {entry.object_id: entry for entry in page_map.navigation}
        row_height, summaries, narrative_pages = measured.row_height, measured.summaries, measured.narratives
        for index, page in enumerate(page_map.pages):
            if page.index != index or (index and not writer.newPage()):
                raise ValueError("Cannot render presentation page in planned order")

            if page.kind in ("overview", "card"):
                painter.fillRect(QRectF(_PANEL_LEFT, 20, _PANEL_RIGHT - _PANEL_LEFT, 50), QColor("#113047"))
                painter.fillRect(QRectF(_PANEL_LEFT, 20, 5, 50), QColor("#12ad9e"))
            else:
                painter.fillRect(QRectF(0, 0, 960, 8), QColor("#113047"))
                painter.fillRect(QRectF(0, 0, 170, 8), QColor("#12ad9e"))
                painter.fillRect(QRectF(50, 106 if page.kind == "title" else 92, 860, 2), QColor("#c5dedf"))
            if page.kind == "title":
                painter.fillRect(QRectF(0, 8, 960, 98), QColor("#113047"))
                text(report_name, heading_font, PlacementRect(50, 33, 910, 104), "#ffffff")
                details = presentation_title_lines(
                    scope, language=language, axis_type=axis,
                    depth_unit=unit, top_depth=top, bottom_depth=bottom,
                )
                title_text = "\n".join(details)
                # Allow short identity blocks to use the available title area.
                for size in (19, 16, 13):
                    detail_font = body_font if size == 13 else _searchable_font(size)
                    trial = paginate_presentation_text(
                        title_text, detail_font, writer, width=860, first_page_height=397,
                        continuation_height=397, max_pages=MAX_PRESENTATION_PAGES,
                    )
                    if len(trial) == 1:
                        _draw_lines(painter, trial[0], detail_font, 50, 115 + (397 - trial[0].used_height) / 3)
                        break
                else:
                    raise ValueError("Title metadata does not fit the PDF page limit")
            elif page.kind == "summary" or page.kind == "conclusion" or page.kind == "remarks":
                chunks = narrative_pages[page.kind]
                if page.section_part is None or page.section_parts != len(chunks):
                    raise ValueError("Measured narrative does not match the presentation page plan")
                text(f"{sections[page.kind].label} {page.section_part}/{page.section_parts}", heading_font,
                     _NARRATIVE_HEADING)
                _draw_lines(painter, chunks[page.section_part - 1], body_font, _NARRATIVE_BODY.left, _NARRATIVE_BODY.top)
            elif page.kind == "overview":
                text(overview_label, heading_font, PlacementRect(_PANEL_LEFT + 15, 32, _PANEL_RIGHT, 69), "#ffffff")
                if not page.object_ids:
                    text(empty_label, body_font, PlacementRect(_PANEL_LEFT, _ROW_TOP, _PANEL_RIGHT, 129))
                for row, object_id in enumerate(page.object_ids):
                    row_top = _ROW_TOP + row * row_height
                    area = PlacementRect(_PANEL_LEFT, row_top, _PANEL_RIGHT, row_top + row_height - _ROW_GAP)
                    if area.bottom > _ROW_BOTTOM:
                        raise ValueError("Too many overview rows for the presentation page")
                    painter.fillRect(QRectF(area.left, area.top, area.width, area.height), QColor("#eaf1f8"))
                    painter.fillRect(QRectF(area.left, area.top, 4, area.height), QColor("#087b79"))
                    _draw_lines(
                        painter, summaries[object_id], body_font,
                        area.left + _ROW_HORIZONTAL_PADDING, area.top + _ROW_VERTICAL_PADDING,
                    )
                    page_number = links[object_id].first_card_index + 1
                    text(f"{page_label} {page_number}", body_font, PlacementRect(
                        _ROW_PAGE_NUMBER_LEFT, area.top + _ROW_VERTICAL_PADDING,
                        area.right - _ROW_HORIZONTAL_PADDING, area.bottom - _ROW_VERTICAL_PADDING,
                    ))
                    rows[object_id] = area
                if page.object_ids and _ROW_TOP + len(page.object_ids) * row_height <= 375:
                    hint = {
                        "ru": "Нажмите строку или номер у планшета, чтобы открыть карточку. Для возврата выберите «К обзору».",
                        "kk": "Карточканы ашу үшін жолды немесе планшет жанындағы нөмірді басыңыз. Қайту үшін «Шолуға» түймесін басыңыз.",
                        "en": "Select a row or a number beside the chart to open a card. Choose Back to overview to return.",
                    }[language]
                    painter.fillRect(QRectF(_PANEL_LEFT, 398, _PANEL_RIGHT - _PANEL_LEFT, 2), QColor("#c5dedf"))
                    text(hint, body_font, PlacementRect(_PANEL_LEFT, 416, _PANEL_RIGHT, 516), "#275369")
            elif page.kind == "card":
                object_id, = page.object_ids
                if page.card_part is None or page.card_parts is None:
                    raise ValueError("Presentation card continuation is incomplete")
                pages = measured.cards[object_id]
                if len(pages) != page.card_parts:
                    raise ValueError("Measured card text does not match the presentation page plan")
                text(f"{card_label} {page.card_part}/{page.card_parts}", heading_font,
                     PlacementRect(_PANEL_LEFT + 15, 32, _PANEL_RIGHT - 95, 69), "#ffffff")
                text(f"{page_label} {index + 1}", body_font,
                     PlacementRect(_PANEL_RIGHT - 83, 36, _PANEL_RIGHT - 4, 69), "#b7eee6")
                painter.fillRect(QRectF(_PANEL_LEFT, 78, _PANEL_RIGHT - _PANEL_LEFT, 376), QColor("#f1f6f8"))
                painter.fillRect(QRectF(_PANEL_LEFT, 78, 4, 376), QColor("#087b79"))
                _draw_card(painter, pages[page.card_part - 1], body_font, page.card_part == 1)
                area = PlacementRect(_PANEL_LEFT, 466, _PANEL_RIGHT, 503)
                painter.fillRect(QRectF(area.left, area.top, area.width, area.height), QColor("#086963"))
                text(return_label, body_font,
                     PlacementRect(area.left + 8, area.top + 8, area.right - 8, area.bottom - 5), "#ffffff")
                returns[index] = area
    finally:
        painter.end()
        del writer
        buffer.close()
    return _RenderedPdfPlan(RenderedPresentationPdfPages(bytes(buffer.data().data()), rows, returns), page_map, measured)
