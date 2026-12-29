"""Format-independent navigation plan for selected presentation content.

The layout caller supplies measured overview capacity and card page counts.
This service only fixes page order and links; it does not measure text, render
a chart, authorize data or replace the verified content handoff.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from geoworkbench.services.interpretation_presentation_content import (
    PresentationAnnotationCard,
    PresentationContentData,
)
from geoworkbench.services.interpretation_presentation_intervals import PresentationReportInterval
from geoworkbench.services.interpretation_presentation_document_text import (
    PresentationNarrativeKind, presentation_narratives,
)
from geoworkbench.services.interpretation_presentation_document_scope import PresentationDocumentScope

# Bound allocation even when a caller accidentally requests huge continuations.
MAX_PRESENTATION_PAGES = 1000
PresentationPageKind = Literal["title", "overview", "card", "summary", "conclusion", "remarks"]


@dataclass(frozen=True, slots=True)
class PresentationCardPagination:
    object_id: str
    page_count: int


@dataclass(frozen=True, slots=True)
class PresentationNarrativePagination:
    kind: PresentationNarrativeKind
    page_count: int


@dataclass(frozen=True, slots=True)
class PresentationPage:
    """Indices are zero-based in both formats, displayed numbers are one-based."""

    index: int
    kind: PresentationPageKind
    object_ids: tuple[str, ...] = ()
    return_overview_index: int | None = None
    card_part: int | None = None
    card_parts: int | None = None
    section_part: int | None = None
    section_parts: int | None = None

    @property
    def page_number(self) -> int:
        return self.index + 1


@dataclass(frozen=True, slots=True)
class PresentationObjectNavigation:
    object_id: str
    overview_index: int
    overview_row: int
    first_card_index: int
    card_page_count: int


@dataclass(frozen=True, slots=True)
class PresentationPageMap:
    pages: tuple[PresentationPage, ...]
    navigation: tuple[PresentationObjectNavigation, ...]


def _bounded_count(value: int, label: str) -> int:
    if type(value) is not int or not 1 <= value <= MAX_PRESENTATION_PAGES:
        raise ValueError(f"{label} must be a positive bounded integer")
    return value


def build_presentation_page_map(
    data: PresentationContentData,
    *,
    overview_rows_per_page: int,
    card_paginations: tuple[PresentationCardPagination, ...],
    narrative_paginations: tuple[PresentationNarrativePagination, ...] = (),
    page_limit: int = MAX_PRESENTATION_PAGES,
) -> PresentationPageMap:
    """Plan title, overview page(s), and all card pages, in selected order.

    Counts come from the layout caller, not a guess based on text length.
    Request/measurement mismatches fail closed; rows and continuation pages
    must not vanish to fit a limit. The result is identical for the same
    objects and counts in PPTX and interactive PDF.
    """
    rows = _bounded_count(overview_rows_per_page, "Overview capacity")
    limit = _bounded_count(page_limit, "Page limit")
    if not isinstance(data, PresentationContentData) or not isinstance(data.objects, tuple):
        raise ValueError("Selected presentation content required")
    if len(data.objects) + 2 > limit:
        raise ValueError("Presentation page limit exceeded")
    if not isinstance(card_paginations, tuple) or len(card_paginations) != len(data.objects):
        raise ValueError("Card pagination must cover every selected object once")

    object_ids: list[str] = []
    counts: list[int] = []
    for obj, spec in zip(data.objects, card_paginations, strict=True):
        if not isinstance(obj, (PresentationReportInterval, PresentationAnnotationCard)):
            raise ValueError("Unsupported presentation object")
        object_id = obj.object_id
        if not isinstance(object_id, str) or not object_id.strip():
            raise ValueError("Invalid presentation object ID")
        if not isinstance(spec, PresentationCardPagination) or spec.object_id != object_id:
            raise ValueError("Card pagination must match selected object order")
        object_ids.append(object_id)
        counts.append(_bounded_count(spec.page_count, "Card page count"))
    if len(set(object_ids)) != len(object_ids):
        raise ValueError("Ambiguous presentation object ID")

    narratives = presentation_narratives(data.document_scope, data.language)
    if (
        not isinstance(narrative_paginations, tuple) or len(narrative_paginations) != len(narratives)
        or any(not isinstance(spec, PresentationNarrativePagination) or spec.kind != section.kind
               for spec, section in zip(narrative_paginations, narratives, strict=True))
    ):
        raise ValueError("Narrative pagination must cover only the visible reviewed sections in order")
    section_counts = {spec.kind: _bounded_count(spec.page_count, "Narrative page count")
                      for spec in narrative_paginations}
    overview_count = max(1, (len(object_ids) + rows - 1) // rows)
    if 1 + overview_count + sum(counts) + sum(section_counts.values()) > limit:
        raise ValueError("Presentation page limit exceeded")

    pages = [PresentationPage(0, "title")]

    def append_section(kind: PresentationNarrativeKind) -> None:
        count = section_counts.get(kind, 0)
        for part in range(1, count + 1):
            pages.append(PresentationPage(len(pages), kind, section_part=part, section_parts=count))

    append_section("summary")
    first_overview = len(pages)
    for overview in range(overview_count):
        start = overview * rows
        pages.append(PresentationPage(
            len(pages), "overview", tuple(object_ids[start:start + rows]),
        ))

    navigation: list[PresentationObjectNavigation] = []
    for position, (object_id, count) in enumerate(zip(object_ids, counts, strict=True)):
        overview, row = divmod(position, rows)
        overview_index = overview + first_overview
        navigation.append(PresentationObjectNavigation(
            object_id, overview_index, row, len(pages), count,
        ))
        for part in range(1, count + 1):
            pages.append(PresentationPage(
                len(pages), "card", (object_id,), overview_index, part, count,
            ))

    append_section("conclusion")
    append_section("remarks")
    return PresentationPageMap(tuple(pages), tuple(navigation))


def validate_presentation_narrative_pages(
    pages: tuple[PresentationPage, ...], scope: PresentationDocumentScope, language: str,
) -> tuple[int, int]:
    """Validate section placement/parts and return the actual overview/card span.

    This independent check protects final-renderer entry points from malformed
    page maps as well as from page-map construction mistakes.
    """
    expected = {section.kind for section in presentation_narratives(scope, language)}
    if not 2 <= len(pages) <= MAX_PRESENTATION_PAGES or pages[0].kind != "title" or tuple(p.index for p in pages) != tuple(range(len(pages))):
        raise ValueError("Invalid presentation page order")
    pos = 1

    def consume(kind: PresentationNarrativeKind) -> None:
        nonlocal pos
        if kind not in expected:
            return
        if pos >= len(pages) or pages[pos].kind != kind:
            raise ValueError("Missing reviewed presentation narrative")
        count = pages[pos].section_parts
        if type(count) is not int or not 1 <= count <= MAX_PRESENTATION_PAGES or pos + count > len(pages):
            raise ValueError("Invalid presentation narrative continuation")
        for part, page in enumerate(pages[pos:pos + count], start=1):
            if page != PresentationPage(page.index, kind, section_part=part, section_parts=count):
                raise ValueError("Invalid presentation narrative page")
        pos += count

    consume("summary")
    first = pos
    while pos < len(pages) and pages[pos].kind == "overview":
        pos += 1
    if pos == first:
        raise ValueError("Presentation requires an overview")
    while pos < len(pages) and pages[pos].kind == "card":
        pos += 1
    end = pos
    consume("conclusion")
    consume("remarks")
    if pos != len(pages) or any(p.section_part is not None or p.section_parts is not None for p in pages[:1] + pages[first:end]):
        raise ValueError("Unexpected presentation narrative page")
    return first, end
