"""Measured native 16:9 PPTX text, list controls and paginated cards."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from math import ceil
from pathlib import Path

from PySide6.QtGui import QFont, QImage

from geoworkbench.domain.models import IndexType
from geoworkbench.printing.interpretation_presentation_card_text import (
    PRESENTATION_LABELS, presentation_object_text,
)
from geoworkbench.printing.interpretation_presentation_pptx_chart import prepare_presentation_pptx_charts
from geoworkbench.printing.interpretation_presentation_pptx_export import export_linked_presentation_pptx
from geoworkbench.printing.interpretation_presentation_pptx_package import PptxHighlight, PptxShape, PptxSlide, PptxText
from geoworkbench.printing.interpretation_presentation_text_layout import PresentationTextPage, paginate_presentation_text
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation_legacy import HydrocarbonInterpretationReport
from geoworkbench.services.interpretation_presentation_candidate_source import PresentationCandidateReport
from geoworkbench.services.interpretation_presentation_chart_pages import PresentationChartPages
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect
from geoworkbench.services.interpretation_presentation_content import (
    ConfirmedPresentationContent, PresentationAnnotationCard, PresentationContentData,
)
from geoworkbench.services.interpretation_presentation_intervals import PresentationReportInterval
from geoworkbench.services.interpretation_presentation_legacy_alignment import ConfirmedPresentationLegacyAlignment
from geoworkbench.services.interpretation_presentation_page_map import MAX_PRESENTATION_PAGES, PresentationCardPagination
from geoworkbench.services.report_output_transaction import ReportOutputTransactionResult

_CHART = PlacementRect(24, 24, 500, 516)
_PANEL_LEFT, _PANEL_RIGHT = 520, 934
_TOP, _BOTTOM, _GAP = 82, 516, 4
_SUMMARY_RIGHT = 850
_BODY, _HEADING = 11, 18
_LANG = {"ru": "ru-RU", "kk": "kk-KZ", "en": "en-US"}


@dataclass(frozen=True, slots=True)
class _TextPlan:
    row_height: int
    capacity: int
    summaries: dict[str, PresentationTextPage]
    cards: dict[str, tuple[PresentationTextPage, ...]]
    pagination: tuple[PresentationCardPagination, ...]


def _device() -> QImage:
    # Logical slide points are measured at 72 DPI, independently of screen DPI.
    image = QImage(1, 1, QImage.Format.Format_ARGB32)
    image.setDotsPerMeterX(2835)
    image.setDotsPerMeterY(2835)
    return image


def _measure(text: str, device: QImage, width: float, height: float, size: int,
             max_pages: int = 1) -> tuple[PresentationTextPage, ...]:
    # The OOXML writer uses Arial. A width reserve protects against small
    # metric differences in viewers; manual PowerPoint acceptance is separate.
    return paginate_presentation_text(
        text, QFont("Arial", size), device, width=width * 0.90,
        first_page_height=height, continuation_height=height, max_pages=max_pages,
    )


def _plan(objects: tuple[PresentationReportInterval | PresentationAnnotationCard, ...],
          unit: str, axis: IndexType, language: str, device: QImage) -> _TextPlan:
    if len(objects) > MAX_PRESENTATION_PAGES - 2:
        raise ValueError("PPTX page limit exceeded")
    summaries: dict[str, PresentationTextPage] = {}
    details: dict[str, str] = {}
    row_height = 48
    for item in objects:
        if item.object_id in summaries:
            raise ValueError("Duplicate PPTX object")
        summary, detail = presentation_object_text(item, unit, axis, language)
        page, = _measure(summary, device, _SUMMARY_RIGHT - _PANEL_LEFT - 16,
                         _BOTTOM - _TOP - 12, _BODY)
        summaries[item.object_id] = page
        details[item.object_id] = detail
        row_height = max(row_height, ceil(page.used_height) + 12)
    capacity = (_BOTTOM - _TOP + _GAP) // row_height
    if capacity < 1:
        raise ValueError("PPTX overview row does not fit")
    remaining = MAX_PRESENTATION_PAGES - 1 - max(1, (len(objects) + capacity - 1) // capacity)
    cards = {}
    pagination = []
    for obj in objects:
        if remaining < 1:
            raise ValueError("PPTX page limit exceeded")
        pages = _measure(details[obj.object_id], device, _PANEL_RIGHT - _PANEL_LEFT,
                         350, _BODY, remaining)
        cards[obj.object_id] = pages
        pagination.append(PresentationCardPagination(obj.object_id, len(pages)))
        remaining -= len(pages)
    return _TextPlan(row_height, capacity, summaries, cards, tuple(pagination))


def plan_presentation_pptx_cards(data: PresentationContentData) -> tuple[int, tuple[PresentationCardPagination, ...]]:
    if data.target != "pptx":
        raise ValueError("PPTX content required")
    plan = _plan(data.objects, data.depth_unit, data.axis_type, data.language, _device())
    return plan.capacity, plan.pagination


def render_presentation_pptx_static_pages(layout: PresentationChartPages, report_name: str) -> tuple[PptxSlide, ...]:
    """Render all approved text, keeping each measured line editable."""
    charts = prepare_presentation_pptx_charts(layout)
    capture = layout.capture
    language = _LANG[capture.language]
    overview, card, back, page_label, empty = PRESENTATION_LABELS[capture.language]
    device = _device()
    plan = _plan(capture.objects, capture.geometry.depth_unit, capture.axis_type, capture.language, device)
    navigation = {entry.object_id: entry for entry in layout.navigation}
    slides = []
    for item, chart_slide in zip(layout.pages, charts.slides, strict=True):
        page = item.page
        shapes: list[PptxShape] = list(chart_slide.shapes)

        def lines(content: PresentationTextPage, name: str, area: PlacementRect, size: int,
                  jump: int | None = None) -> None:
            if content.used_height > area.height:
                raise ValueError("Measured PPTX text does not fit")
            top = area.top
            for i, line in enumerate(content.lines):
                if line.text.strip():
                    shapes.append(PptxText(f"{name}:{i}", PlacementRect(
                        area.left, top, area.right, top + line.height,
                    ), line.text, size, language, jump))
                top += line.height

        def text(value: str, name: str, area: PlacementRect, size: int, jump: int | None = None) -> None:
            measured = _measure(value, device, area.width, area.height, size)
            if measured:
                lines(measured[0], name, area, size, jump)

        def heading(value: str) -> None:
            text(value, "heading", PlacementRect(_PANEL_LEFT, 26, _PANEL_RIGHT, 69), _HEADING)

        if item.chart is not None and item.chart.placement.destination.right > _PANEL_LEFT - 12:
            raise ValueError("PPTX chart overlaps the text panel")
        if page.kind == "title":
            text(report_name, "title", PlacementRect(50, 145, 910, 340), 24)
            g = capture.geometry
            text(f"{g.top_depth} – {g.bottom_depth} {g.depth_unit} ({capture.axis_type.value.upper()})",
                 "range", PlacementRect(50, 355, 910, 410), _HEADING)
        elif page.kind == "overview":
            heading(overview)
            if not page.object_ids:
                text(empty, "empty", PlacementRect(_PANEL_LEFT, _TOP, _PANEL_RIGHT, 129), _BODY)
            for row, key in enumerate(page.object_ids):
                top = _TOP + row * plan.row_height
                area = PlacementRect(_PANEL_LEFT, top, _PANEL_RIGHT, top + plan.row_height - _GAP)
                if area.bottom > _BOTTOM:
                    raise ValueError("PPTX overview rows exceed the panel")
                target = navigation[key].first_card_index
                # Exactly one independent linked text control per stable object.
                # A preceding background is decorative, not a second hit target.
                shapes.append(PptxHighlight(f"row-background:{row}", area, "EAF1F8", 100))
                summary = plan.summaries[key]
                control_area = PlacementRect(
                    area.left + 8, area.top + 4, _SUMMARY_RIGHT - 8, area.bottom - 4,
                )
                if summary.used_height > control_area.height:
                    raise ValueError("Measured PPTX overview control does not fit")
                shapes.append(PptxText(f"row:{key}", control_area,
                                       "\n".join(line.text for line in summary.lines),
                                       _BODY, language, target))
                text(f"{page_label} {target + 1}", f"number:{row}", PlacementRect(
                    _SUMMARY_RIGHT, area.top + 4, area.right - 8, area.bottom - 4,
                ), _BODY)
        elif page.kind == "card":
            key, = page.object_ids
            chunks = plan.cards[key]
            if page.card_part is None or page.card_parts != len(chunks) or page.return_overview_index is None:
                raise ValueError("PPTX card pagination does not match measured content")
            heading(f"{card} {page.card_part}/{page.card_parts}")
            lines(chunks[page.card_part - 1], "detail", PlacementRect(
                _PANEL_LEFT, _TOP, _PANEL_RIGHT, _TOP + 350,
            ), _BODY)
            area = PlacementRect(_PANEL_LEFT, 466, _PANEL_RIGHT, 503)
            shapes.append(PptxHighlight("return-background", area, "EAF1F8", 100))
            control_area = PlacementRect(area.left + 8, area.top + 8, area.right - 8, area.bottom - 5)
            _measure(back, device, control_area.width, control_area.height, _BODY)
            shapes.append(PptxText("return", control_area, back, _BODY, language, page.return_overview_index))
        slides.append(PptxSlide(tuple(shapes)))
    return tuple(slides)


def export_static_presentation_pptx(
    output: str | Path, session: ProjectSession, report: HydrocarbonInterpretationReport,
    confirmation: ConfirmedPresentationContent, *,
    get_active_confirmation: Callable[[], ConfirmedPresentationContent | None],
    report_source: PresentationCandidateReport | None, report_name: str,
    legacy_alignment: ConfirmedPresentationLegacyAlignment | None = None,
    get_active_legacy_alignment: Callable[[], ConfirmedPresentationLegacyAlignment | None] | None = None,
    overwrite: bool = False,
) -> ReportOutputTransactionResult:
    if confirmation is not get_active_confirmation():
        raise ValueError("Combined presentation confirmation is not active")
    capacity, pagination = plan_presentation_pptx_cards(confirmation.review.data)
    return export_linked_presentation_pptx(
        output, session, report, confirmation, get_active_confirmation=get_active_confirmation,
        report_source=report_source, report_name=report_name, overview_rows_per_page=capacity,
        card_paginations=pagination, overview_viewport=_CHART, card_viewport=_CHART,
        render_slides=lambda layout: render_presentation_pptx_static_pages(layout, report_name),
        legacy_alignment=legacy_alignment, get_active_legacy_alignment=get_active_legacy_alignment,
        overwrite=overwrite,
    )
