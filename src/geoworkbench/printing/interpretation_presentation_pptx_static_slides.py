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
    PresentationPageMap, build_presentation_page_map,
)
from geoworkbench.services.report_output_transaction import ReportOverwriteConsent, ReportOutputTransactionResult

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


def _render_presentation_pptx_text(
    page_map: PresentationPageMap, report_name: str, *,
    scope: PresentationDocumentScope, language: str, axis: IndexType, unit: str,
    top: float, bottom: float, measured: _MeasuredCards,
    narratives: dict[PresentationNarrativeKind, tuple[tuple[str, ...], ...]],
) -> tuple[PptxSlide, ...]:
    """Freeze all native text before capture can change Qt font resolution."""
    overview, card, back, page_label, empty = PRESENTATION_LABELS[language]
    sections = {section.kind: section for section in presentation_narratives(scope, language)}
    links = {entry.object_id: entry for entry in page_map.navigation}
    slides = []
    for page in page_map.pages:
        shapes: list[PptxShape] = []
        if page.kind == "title":
            shapes.append(_text("title", report_name, PlacementRect(50, 36, 910, 105), language,
                                font_pt=_HEADING_FONT, spacing=_HEADING_SPACING))
            lines = presentation_title_lines(
                scope, language=language, axis_type=axis,
                depth_unit=unit, top_depth=top, bottom_depth=bottom,
            )
            shapes.append(_text("document", "\n".join(lines), PlacementRect(50, 115, 910, 512), language, font_pt=12, spacing=18))
        elif page.kind == "summary" or page.kind == "conclusion" or page.kind == "remarks":
            chunks = narratives[page.kind]
            if page.section_part is None or page.section_parts != len(chunks):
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
                row_top = _PANEL.top + row * measured.row_height
                area = PlacementRect(_PANEL.left, row_top, _PANEL.right, row_top + measured.row_height - _GAP)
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



def _combine_presentation_pptx_text(
    layout: PresentationChartPages, page_map: PresentationPageMap, text_slides: tuple[PptxSlide, ...],
) -> tuple[PptxSlide, ...]:
    captured_map = PresentationPageMap(tuple(item.page for item in layout.pages), layout.navigation)
    if captured_map != page_map:
        raise ValueError("Captured presentation page map differs from measured text plan")
    charts = prepare_presentation_pptx_charts(layout)
    slides = []
    for item, chart_slide, text_slide in zip(layout.pages, charts.slides, text_slides, strict=True):
        if item.chart is not None and (
            item.page.kind not in ("overview", "card")
            or item.chart.placement.destination.right > _PANEL.left - 12
        ):
            raise ValueError("Presentation chart overlaps the slide panel or text-only page")
        slides.append(PptxSlide((*chart_slide.shapes, *text_slide.shapes)))
    return tuple(slides)


def render_presentation_pptx_static_slides(layout: PresentationChartPages, report_name: str) -> tuple[PptxSlide, ...]:
    """Render a supplied page map; reject incompatible independently measured text."""
    capture = layout.capture
    page_map = PresentationPageMap(tuple(item.page for item in layout.pages), layout.navigation)
    measured = _measure(capture.objects, capture.geometry.depth_unit, capture.axis_type, capture.language)
    narratives = _measure_narratives(capture.document_scope, capture.language)
    text = _render_presentation_pptx_text(
        page_map, report_name, scope=capture.document_scope, language=capture.language,
        axis=capture.axis_type, unit=capture.geometry.depth_unit,
        top=capture.geometry.top_depth, bottom=capture.geometry.bottom_depth,
        measured=measured, narratives=narratives,
    )
    return _combine_presentation_pptx_text(layout, page_map, text)


def export_static_presentation_pptx(
    output: str | Path, session: ProjectSession, report: HydrocarbonInterpretationReport,
    confirmation: ConfirmedPresentationContent, *,
    get_active_confirmation: Callable[[], ConfirmedPresentationContent | None],
    report_source: PresentationCandidateReport | None, report_name: str,
    legacy_alignment: ConfirmedPresentationLegacyAlignment | None = None,
    get_active_legacy_alignment: Callable[[], ConfirmedPresentationLegacyAlignment | None] | None = None,
    overwrite: bool = False,
    consent: ReportOverwriteConsent | None = None,
) -> ReportOutputTransactionResult:
    """Plan the text, capture the exact selected chart and publish the linked slides."""
    if confirmation is not get_active_confirmation():
        raise ValueError("Combined presentation confirmation is not active")
    data = confirmation.review.data
    if data.target != "pptx":
        raise ValueError("PPTX layout required")
    measured = _measure(data.objects, data.depth_unit, data.axis_type, data.language)
    narrative_text = _measure_narratives(data.document_scope, data.language)
    pagination = tuple(PresentationCardPagination(key, len(pages)) for key, pages in measured.cards.items())
    narratives = tuple(PresentationNarrativePagination(kind, len(pages)) for kind, pages in narrative_text.items())
    page_map = build_presentation_page_map(
        data, overview_rows_per_page=measured.capacity, card_paginations=pagination,
        narrative_paginations=narratives,
    )
    # Export uses exactly the same wrapped lines, paragraph spacing and link
    # geometry that determined the page map. Qt can resolve fonts differently
    # after a chart has been painted; a second measurement is not equivalent.
    text_slides = _render_presentation_pptx_text(
        page_map, report_name, scope=data.document_scope, language=data.language,
        axis=data.axis_type, unit=data.depth_unit, top=data.depth_range.top_depth,
        bottom=data.depth_range.bottom_depth, measured=measured, narratives=narrative_text,
    )

    def render_captured(layout: PresentationChartPages) -> tuple[PptxSlide, ...]:
        capture = layout.capture
        if (capture.target, capture.well_id, capture.dataset_id, capture.axis_id, capture.axis_type,
                capture.language, capture.objects, capture.document_scope, capture.geometry.depth_unit,
                capture.geometry.top_depth, capture.geometry.bottom_depth) != (
                data.target, data.well_id, data.dataset_id, data.axis_id, data.axis_type,
                data.language, data.objects, data.document_scope, data.depth_unit,
                data.depth_range.top_depth, data.depth_range.bottom_depth):
            raise ValueError("Captured presentation source differs from measured text plan")
        return _combine_presentation_pptx_text(layout, page_map, text_slides)

    return export_linked_presentation_pptx(
        output, session, report, confirmation, get_active_confirmation=get_active_confirmation,
        report_source=report_source, report_name=report_name, overview_rows_per_page=measured.capacity,
        card_paginations=pagination, narrative_paginations=narratives, overview_viewport=_CHART, card_viewport=_CHART,
        render_slides=render_captured,
        legacy_alignment=legacy_alignment, get_active_legacy_alignment=get_active_legacy_alignment,
        overwrite=overwrite, consent=consent,
    )
