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

# Bound allocation even when a caller accidentally requests huge continuations.
MAX_PRESENTATION_PAGES = 1000
PresentationPageKind = Literal["title", "overview", "card"]


@dataclass(frozen=True, slots=True)
class PresentationCardPagination:
    object_id: str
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

    overview_count = max(1, (len(object_ids) + rows - 1) // rows)
    if 1 + overview_count + sum(counts) > limit:
        raise ValueError("Presentation page limit exceeded")

    pages = [PresentationPage(0, "title")]
    for overview in range(overview_count):
        start = overview * rows
        pages.append(PresentationPage(
            len(pages), "overview", tuple(object_ids[start:start + rows]),
        ))

    navigation: list[PresentationObjectNavigation] = []
    for position, (object_id, count) in enumerate(zip(object_ids, counts, strict=True)):
        overview, row = divmod(position, rows)
        overview_index = overview + 1  # Title occupies index zero.
        navigation.append(PresentationObjectNavigation(
            object_id, overview_index, row, len(pages), count,
        ))
        for part in range(1, count + 1):
            pages.append(PresentationPage(
                len(pages), "card", (object_id,), overview_index, part, count,
            ))

    return PresentationPageMap(tuple(pages), tuple(navigation))
