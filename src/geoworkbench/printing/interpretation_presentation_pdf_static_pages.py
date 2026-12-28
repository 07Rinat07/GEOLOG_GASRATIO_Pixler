"""Render the static pages and visible link controls for a presentation PDF."""

from __future__ import annotations

from collections.abc import Callable, Iterable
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
from geoworkbench.printing.report_author_symbols import AUTHOR_SYMBOLS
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
from geoworkbench.services.interpretation_presentation_intervals import PresentationReportInterval

from geoworkbench.services.interpretation_presentation_legacy_alignment import (
    ConfirmedPresentationLegacyAlignment,
)
from geoworkbench.services.interpretation_presentation_page_map import (
    MAX_PRESENTATION_PAGES,
    PresentationCardPagination,
)
from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.report_output_transaction import ReportOutputTransactionResult


_PAGE_WIDTH, _PAGE_HEIGHT = 960, 540
_PANEL_LEFT, _PANEL_RIGHT = 520, 934
_ROW_TOP, _ROW_MIN_HEIGHT = 82, 48
_ROW_BOTTOM, _ROW_GAP = _PAGE_HEIGHT - 24, 3
_ROW_HORIZONTAL_PADDING, _ROW_VERTICAL_PADDING = 8, 4
_ROW_PAGE_NUMBER_LEFT = _PANEL_RIGHT - 72
_CARD_TEXT_HEIGHT = 350
_CHART_VIEWPORT = PlacementRect(24, 24, _PANEL_LEFT - 20, _PAGE_HEIGHT - 24)
_LABELS = {
    "ru": ("Обзор", "Карточка", "К обзору", "стр.", "Нет выбранных объектов"),
    "kk": ("Шолу", "Карточка", "Шолуға", "б.", "Таңдалған нысандар жоқ"),
    "en": ("Overview", "Card", "Back to overview", "p.", "No selected objects"),
}
_SOURCE_LABELS = {
    "ru": ("Источник", "кандидат по методике", "авторский интервал", "авторская отметка"),
    "kk": ("Дереккөз", "әдістеме бойынша үміткер", "авторлық аралық", "авторлық белгі"),
    "en": ("Source", "Method candidate", "Authored interval", "Authored annotation"),
}


_POINT_LABELS = {
    "ru": ("Точный отсчёт", "Нет точного отсчёта", "Неоднозначная глубина",
           "Запрошенные каналы (ключи)"),
    "kk": ("Нақты өлшем", "Нақты өлшем жоқ", "Тереңдік бірмәнді емес",
           "Сұралған арналар (кілттер)"),
    "en": ("Exact sample", "No exact sample", "Ambiguous depth", "Requested channels (keys)"),
}


def _point_details(item: PresentationAnnotationCard, language: str) -> tuple[str, ...]:
    measurements = item.measurements
    if measurements is None:
        return ()
    exact, missing, ambiguous, requested = _POINT_LABELS[language]
    if measurements.status == "exact_row":
        return (
            f"{exact}: {measurements.actual_depth} {measurements.depth_unit}",
            *(f"{value.mnemonic}: {value.value if value.value is not None else '—'} {value.unit}"
              for value in measurements.values),
        )
    # No exact/unique row means no readings. Show the reason and the original
    # channel keys rather than silently making the request look unselected.
    status = missing if measurements.status == "no_exact_row" else ambiguous
    return status, f"{requested}: {', '.join(item.requested_curve_keys)}"


def _object_text(
    item: PresentationReportInterval | PresentationAnnotationCard,
    unit: str,
    axis: IndexType,
    language: str,
) -> tuple[str, str]:
    source_label, candidate_label, interval_label, annotation_label = _SOURCE_LABELS[language]
    details: tuple[str | None, ...]
    if isinstance(item, PresentationReportInterval):
        source = candidate_label if item.source == "method_candidate" else interval_label
        title = item.label or item.object_id
        depth = f"{item.top_depth} – {item.bottom_depth} {unit}"
        details = (item.interpretation_name, item.interval_type, item.primary_mnemonic,
                   item.fluid_hypothesis, item.comment)
    else:
        source = annotation_label
        annotation = item.annotation
        title = annotation.kind.value
        if annotation.symbol_id is not None:
            # The catalogue name distinguishes textless marks at the same depth
            # without inventing geological significance or altering coordinates.
            symbol = next(spec for spec in AUTHOR_SYMBOLS if spec.symbol_id == annotation.symbol_id)
            title = f"{title} ({symbol.label(AppLanguage(language))})"
        depth = f"{annotation.top_depth} {unit}"
        if annotation.top_depth != annotation.bottom_depth:
            depth = f"{annotation.top_depth} – {annotation.bottom_depth} {unit}"
        details = (annotation.text, *_point_details(item, language))
    card_lines = (title, f"{depth} ({axis.value.upper()})", f"{source_label}: {source}")
    return f"{title}\n{depth}", "\n".join((*card_lines, *(detail for detail in details if detail)))


def _draw_lines(
    painter: QPainter, page: PresentationTextPage, font: QFont, left: float, top: float,
) -> None:
    painter.setFont(font)
    painter.setPen(QColor("#172638"))
    ascent = QFontMetricsF(font, painter.device()).ascent()
    for line in page.lines:
        painter.drawText(QPointF(left, top + ascent), line.text)
        top += line.height


def _configure_writer(writer: QPdfWriter) -> None:
    writer.setResolution(72)
    writer.setPageSize(QPageSize(QSizeF(_PAGE_WIDTH, _PAGE_HEIGHT), QPageSize.Unit.Point, "16:9"))
    writer.setPageMargins(QMarginsF(), QPageLayout.Unit.Point)


def _body_font() -> QFont:
    return print_font(11)


def _measure_overview(
    objects: Iterable[PresentationReportInterval | PresentationAnnotationCard],
    unit: str,
    axis: IndexType,
    language: str,
    writer: QPdfWriter,
) -> tuple[int, dict[str, PresentationTextPage]]:
    font = _body_font()
    width = _ROW_PAGE_NUMBER_LEFT - _PANEL_LEFT - 2 * _ROW_HORIZONTAL_PADDING
    height = _ROW_BOTTOM - _ROW_TOP - 2 * _ROW_VERTICAL_PADDING
    summaries = {}
    row_height = _ROW_MIN_HEIGHT
    for item in objects:
        summary, _ = _object_text(item, unit, axis, language)
        page, = paginate_presentation_text(
            summary, font, writer, width=width, first_page_height=height,
            continuation_height=height, max_pages=1,
        )
        summaries[item.object_id] = page
        row_height = max(row_height, ceil(page.used_height) + 2 * _ROW_VERTICAL_PADDING + _ROW_GAP)
    return row_height, summaries


def _measure_card(
    detail: str, writer: QPdfWriter, max_pages: int,
) -> tuple[PresentationTextPage, ...]:
    return paginate_presentation_text(
        detail, _body_font(), writer, width=_PANEL_RIGHT - _PANEL_LEFT,
        first_page_height=_CARD_TEXT_HEIGHT, continuation_height=_CARD_TEXT_HEIGHT,
        max_pages=max_pages,
    )


def plan_presentation_pdf_cards(data: PresentationContentData) -> tuple[PresentationCardPagination, ...]:
    """Measure all continuations with the same PDF device as the renderer."""
    _, plans = _plan_presentation_pdf(data)
    return plans


def _plan_presentation_pdf(
    data: PresentationContentData,
) -> tuple[int, tuple[PresentationCardPagination, ...]]:
    if data.target != "interactive_pdf":
        raise ValueError("Interactive PDF layout required")
    if len(data.objects) > MAX_PRESENTATION_PAGES - 2:
        raise ValueError("Presentation PDF page limit exceeded")
    buffer = QBuffer()
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
        raise RuntimeError("Cannot open presentation PDF measurement buffer")
    writer = QPdfWriter(buffer)
    _configure_writer(writer)
    plans = []
    try:
        row_height, _ = _measure_overview(
            data.objects, data.depth_unit, data.axis_type, data.language, writer,
        )
        capacity = (_ROW_BOTTOM - _ROW_TOP + _ROW_GAP) // row_height
        overviews = max(1, (len(data.objects) + capacity - 1) // capacity)
        remaining = MAX_PRESENTATION_PAGES - 1 - overviews
        if len(data.objects) > remaining:
            raise ValueError("Presentation PDF page limit exceeded")
        for item in data.objects:
            if remaining < 1:
                raise ValueError("Presentation PDF page limit exceeded")
            _, detail = _object_text(item, data.depth_unit, data.axis_type, data.language)
            pages = _measure_card(detail, writer, remaining)
            plans.append(PresentationCardPagination(item.object_id, len(pages)))
            remaining -= len(pages)
        return capacity, tuple(plans)
    finally:
        del writer
        buffer.close()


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
) -> ReportOutputTransactionResult:
    """Measure, render and publish the link-navigation presentation PDF."""
    if confirmation is not get_active_confirmation():
        raise ValueError("Combined presentation confirmation is not active")
    overview_capacity, pagination = _plan_presentation_pdf(confirmation.review.data)
    return export_presentation_pdf(
        output, session, report, confirmation, get_active_confirmation=get_active_confirmation,
        report_source=report_source, report_name=report_name, overview_rows_per_page=overview_capacity,
        card_paginations=pagination, overview_viewport=_CHART_VIEWPORT, card_viewport=_CHART_VIEWPORT,
        render_pages=lambda layout: render_presentation_pdf_static_pages(layout, report_name),
        legacy_alignment=legacy_alignment, get_active_legacy_alignment=get_active_legacy_alignment,
        overwrite=overwrite,
    )


def render_presentation_pdf_static_pages(
    layout: PresentationChartPages, report_name: str,
) -> RenderedPresentationPdfPages:
    """Draw a 16:9 title, overview rows and paginated cards in PDF points.

    The existing page plan fixes the number of card continuations. Refuse a
    layout whose measured text or chart does not fit the reserved regions.
    """
    if layout.capture.target != "interactive_pdf":
        raise ValueError("Interactive PDF layout required")
    capture = layout.capture
    overview_label, card_label, return_label, page_label, empty_label = _LABELS[capture.language]
    objects = {item.object_id: item for item in layout.capture.objects}
    links = {entry.object_id: entry for entry in layout.navigation}
    rows: dict[str, PlacementRect] = {}
    returns: dict[int, PlacementRect] = {}
    card_content: dict[str, tuple[PresentationTextPage, ...]] = {}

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
    heading_font = print_font(18)

    def text(value: str, font: QFont, area: PlacementRect) -> None:
        pages = paginate_presentation_text(
            value, font, painter.device(), width=area.width, first_page_height=area.height,
            continuation_height=area.height, max_pages=1,
        )
        if pages:
            _draw_lines(painter, pages[0], font, area.left, area.top)

    try:
        row_height, summaries = _measure_overview(
            objects.values(), capture.geometry.depth_unit, capture.axis_type, capture.language, writer,
        )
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
                    top = _ROW_TOP + row * row_height
                    area = PlacementRect(_PANEL_LEFT, top, _PANEL_RIGHT, top + row_height - _ROW_GAP)
                    if area.bottom > _ROW_BOTTOM:
                        raise ValueError("Too many overview rows for the presentation page")
                    painter.fillRect(QRectF(area.left, area.top, area.width, area.height), QColor("#eaf1f8"))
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
            elif page.kind == "card":
                object_id, = page.object_ids
                _, detail = _object_text(
                    objects[object_id], capture.geometry.depth_unit, capture.axis_type, capture.language,
                )
                if page.card_part is None or page.card_parts is None:
                    raise ValueError("Presentation card continuation is incomplete")
                if object_id not in card_content:
                    card_content[object_id] = _measure_card(detail, writer, page.card_parts)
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
