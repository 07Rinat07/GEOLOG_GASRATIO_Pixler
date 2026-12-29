"""Measured, editable linked PowerPoint slides from a reviewed presentation."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtGui import QFont, QImage

from geoworkbench.domain.models import IndexType
from geoworkbench.printing.interpretation_presentation_object_text import PRESENTATION_LABELS, presentation_object_text
from geoworkbench.printing.interpretation_presentation_pptx_chart import prepare_presentation_pptx_charts
from geoworkbench.printing.interpretation_presentation_pptx_export import export_linked_presentation_pptx
from geoworkbench.printing.interpretation_presentation_pptx_package import PptxShape, PptxSlide, PptxText
from geoworkbench.printing.interpretation_presentation_pptx_publication import (
    PPTX_RETURN_CONTROL_NAME, presentation_pptx_overview_row_name,
)
from geoworkbench.printing.interpretation_presentation_text_layout import paginate_presentation_text
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation_legacy import HydrocarbonInterpretationReport
from geoworkbench.services.interpretation_presentation_candidate_source import PresentationCandidateReport
from geoworkbench.services.interpretation_presentation_chart_pages import PresentationChartPages
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect
from geoworkbench.services.interpretation_presentation_content import (
    ConfirmedPresentationContent, PresentationAnnotationCard, PresentationContentData,
)
from geoworkbench.services.interpretation_presentation_document_text import (
    PresentationNarrativeKind, presentation_narratives, presentation_title_lines,
)
from geoworkbench.services.interpretation_presentation_intervals import PresentationReportInterval
from geoworkbench.services.interpretation_presentation_document_scope import PresentationDocumentScope
from geoworkbench.services.interpretation_presentation_legacy_alignment import ConfirmedPresentationLegacyAlignment
from geoworkbench.services.interpretation_presentation_page_map import (
    MAX_PRESENTATION_PAGES, PresentationCardPagination, PresentationNarrativePagination,
)
from geoworkbench.services.report_output_transaction import ReportOutputTransactionResult

_PANEL = PlacementRect(520, 82, 934, 512)
_CARD = PlacementRect(520, 82, 934, 442)
_RETURN = PlacementRect(520, 466, 934, 510)
_HEADING = PlacementRect(520, 25, 934, 69)
_CHART = PlacementRect(24, 24, 500, 516)
_NARRATIVE_HEADING = PlacementRect(50, 34, 910, 90)
_NARRATIVE_BODY = PlacementRect(50, 105, 910, 512)
_BODY, _BODY_SPACING = 14, 22
_HEADING_FONT, _HEADING_SPACING = 20, 30
_GAP = 6
_FILL = "EAF1F8"
_LANG = {"ru": "ru-RU", "kk": "kk-KZ", "en": "en-US"}



def _lines(value: str, width: float, font_pt: float, spacing: float) -> tuple[str, ...]:
    # OOXML uses Arial in 72-point logical coordinates. Measure matching point
    # size and leave horizontal/vertical reserve for viewer font substitution.
    device = QImage(1, 1, QImage.Format.Format_ARGB32)
    device.setDotsPerMeterX(2835)
    device.setDotsPerMeterY(2835)
    font = QFont("Arial")
    font.setPointSizeF(font_pt)
    pages = paginate_presentation_text(
        value, font, device, width=width * 0.90, first_page_height=540,
        continuation_height=540, max_pages=MAX_PRESENTATION_PAGES,
    )
    lines = tuple(line for page in pages for line in page.lines)
    if any(line.height > spacing for line in lines):
        raise ValueError("Presentation font exceeds reserved line spacing")
    return tuple(line.text for line in lines)


def _text(
    name: str, value: str, rect: PlacementRect, language: str, *,
    font_pt: float = _BODY, spacing: float = _BODY_SPACING,
    target: int | None = None, fill: str | None = None,
) -> PptxText:
    lines = _lines(value, rect.width, font_pt, spacing)
    if (len(lines) + 0.25) * spacing > rect.height:
        raise ValueError("Presentation text does not fit the reserved slide area")
    return PptxText(name, rect, "\n".join(lines), font_pt, _LANG[language], target, fill, spacing)


@dataclass(frozen=True, slots=True)
class _MeasuredCards:
    row_height: float
    capacity: int
    summaries: dict[str, str]
    cards: dict[str, tuple[tuple[str, ...], ...]]


def _measure(
    objects: Iterable[PresentationReportInterval | PresentationAnnotationCard],
    unit: str, axis: IndexType, language: str,
) -> _MeasuredCards:
    summaries: dict[str, str] = {}
    cards: dict[str, tuple[tuple[str, ...], ...]] = {}
    row_height = 3 * _BODY_SPACING + _GAP
    label = PRESENTATION_LABELS[language][3]
    card_capacity = int(_CARD.height // _BODY_SPACING) - 1
    card_count = 0
    for obj in objects:
        if obj.object_id in summaries or len(summaries) >= MAX_PRESENTATION_PAGES - 2:
            raise ValueError("Invalid presentation object count")
        summary, detail = presentation_object_text(obj, unit, axis, language)
        summaries[obj.object_id] = summary
        # Reserve a complete final page-number line, using the maximum
        # permitted slide number rather than the yet-unassigned destination.
        summary_lines = _lines(f"{summary}\n{label} {MAX_PRESENTATION_PAGES}", _PANEL.width, _BODY, _BODY_SPACING)
        row_height = max(row_height, (len(summary_lines) + 1) * _BODY_SPACING + _GAP)
        lines = _lines(detail, _CARD.width, _BODY, _BODY_SPACING)
        cards[obj.object_id] = tuple(lines[i:i + card_capacity] for i in range(0, len(lines), card_capacity))
        card_count += len(cards[obj.object_id])
        if card_count > MAX_PRESENTATION_PAGES - 2:
            raise ValueError("Presentation PPTX page limit exceeded")
    capacity = int((_PANEL.height + _GAP) // row_height)
    if capacity < 1:
        raise ValueError("Overview label does not fit the reserved slide area")
    overviews = max(1, (len(summaries) + capacity - 1) // capacity)
    if 1 + overviews + card_count > MAX_PRESENTATION_PAGES:
        raise ValueError("Presentation PPTX page limit exceeded")
    return _MeasuredCards(row_height, capacity, summaries, cards)


def _measure_narratives(
    scope: PresentationDocumentScope, language: str,
) -> dict[PresentationNarrativeKind, tuple[tuple[str, ...], ...]]:
    capacity = int(_NARRATIVE_BODY.height // _BODY_SPACING) - 1
    result = {}
    for section in presentation_narratives(scope, language):
        lines = _lines(section.text, _NARRATIVE_BODY.width, _BODY, _BODY_SPACING)
        result[section.kind] = tuple(lines[i:i + capacity] for i in range(0, len(lines), capacity))
    return result


def plan_presentation_pptx_cards(data: PresentationContentData) -> tuple[int, tuple[PresentationCardPagination, ...]]:
    if data.target != "pptx":
        raise ValueError("PPTX layout required")
    measured = _measure(data.objects, data.depth_unit, data.axis_type, data.language)
    return measured.capacity, tuple(PresentationCardPagination(key, len(pages)) for key, pages in measured.cards.items())


def render_presentation_pptx_static_slides(layout: PresentationChartPages, report_name: str) -> tuple[PptxSlide, ...]:
    """Add native text and independent filled links to the approved chart shapes."""
    charts = prepare_presentation_pptx_charts(layout)
    capture = layout.capture
    language = capture.language
    overview, card, back, page_label, empty = PRESENTATION_LABELS[language]
    measured = _measure(capture.objects, capture.geometry.depth_unit, capture.axis_type, language)
    sections = {section.kind: section for section in presentation_narratives(capture.document_scope, language)}
    narratives = _measure_narratives(capture.document_scope, language)
    links = {entry.object_id: entry for entry in layout.navigation}
    slides = []
    for item, chart_slide in zip(layout.pages, charts.slides, strict=True):
        page = item.page
        shapes: list[PptxShape] = list(chart_slide.shapes)
        if item.chart is not None and item.chart.placement.destination.right > _PANEL.left - 12:
            raise ValueError("Presentation chart overlaps the slide panel")
        if page.kind == "title":
            shapes.append(_text("title", report_name, PlacementRect(50, 36, 910, 105), language,
                                font_pt=_HEADING_FONT, spacing=_HEADING_SPACING))
            lines = presentation_title_lines(
                capture.document_scope, language=language, axis_type=capture.axis_type,
                depth_unit=capture.geometry.depth_unit, top_depth=capture.geometry.top_depth,
                bottom_depth=capture.geometry.bottom_depth,
            )
            shapes.append(_text("document", "\n".join(lines), PlacementRect(50, 115, 910, 512), language, font_pt=12, spacing=18))
        elif page.kind == "summary" or page.kind == "conclusion" or page.kind == "remarks":
            chunks = narratives[page.kind]
            if item.chart is not None or page.section_part is None or page.section_parts != len(chunks):
                raise ValueError("Measured narrative does not match the presentation page plan")
            shapes.append(_text("section-heading", f"{sections[page.kind].label} {page.section_part}/{page.section_parts}",
                                _NARRATIVE_HEADING, language, font_pt=_HEADING_FONT, spacing=_HEADING_SPACING))
            shapes.append(PptxText("section-text", _NARRATIVE_BODY, "\n".join(chunks[page.section_part - 1]),
                                   _BODY, _LANG[language], line_spacing_pt=_BODY_SPACING))
        elif page.kind == "overview":
            shapes.append(_text("heading", overview, _HEADING, language,
                                font_pt=_HEADING_FONT, spacing=_HEADING_SPACING))
            if len(page.object_ids) > measured.capacity:
                raise ValueError("Too many overview rows for the presentation slide")
            if not page.object_ids:
                shapes.append(_text("empty", empty, _PANEL, language))
            for row, key in enumerate(page.object_ids):
                top = _PANEL.top + row * measured.row_height
                area = PlacementRect(_PANEL.left, top, _PANEL.right, top + measured.row_height - _GAP)
                target = links[key].first_card_index
                shapes.append(_text(presentation_pptx_overview_row_name(key),
                                    f"{measured.summaries[key]}\n{page_label} {target + 1}",
                                    area, language, target=target, fill=_FILL))
        elif page.kind == "card":
            key, = page.object_ids
            pages = measured.cards[key]
            if page.card_part is None or page.card_parts != len(pages):
                raise ValueError("Measured card text does not match the presentation page plan")
            shapes.append(_text("heading", f"{card} {page.card_part}/{page.card_parts}", _HEADING, language,
                                font_pt=_HEADING_FONT, spacing=_HEADING_SPACING))
            shapes.append(PptxText("card-text", _CARD, "\n".join(pages[page.card_part - 1]),
                                   _BODY, _LANG[language], line_spacing_pt=_BODY_SPACING))
            shapes.append(_text(PPTX_RETURN_CONTROL_NAME, back, _RETURN, language,
                                target=page.return_overview_index, fill=_FILL))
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
    """Plan the text, capture the exact selected chart and publish the linked slides."""
    if confirmation is not get_active_confirmation():
        raise ValueError("Combined presentation confirmation is not active")
    data = confirmation.review.data
    capacity, pagination = plan_presentation_pptx_cards(data)
    narratives = tuple(PresentationNarrativePagination(kind, len(pages))
                       for kind, pages in _measure_narratives(data.document_scope, data.language).items())
    return export_linked_presentation_pptx(
        output, session, report, confirmation, get_active_confirmation=get_active_confirmation,
        report_source=report_source, report_name=report_name, overview_rows_per_page=capacity,
        card_paginations=pagination, narrative_paginations=narratives, overview_viewport=_CHART, card_viewport=_CHART,
        render_slides=lambda layout: render_presentation_pptx_static_slides(layout, report_name),
        legacy_alignment=legacy_alignment, get_active_legacy_alignment=get_active_legacy_alignment,
        overwrite=overwrite,
    )
