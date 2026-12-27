"""Install internal links on an already rendered, staged presentation PDF."""

from __future__ import annotations

from collections.abc import Mapping
from math import isclose

import pymupdf as fitz

from geoworkbench.services.interpretation_presentation_chart_pages import PresentationChartPages
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect


def add_presentation_pdf_navigation(
    document: fitz.Document,
    layout: PresentationChartPages,
    *,
    overview_rows: Mapping[str, PlacementRect],
    card_return_areas: Mapping[int, PlacementRect],
) -> None:
    """Add overview-to-card and card-to-overview links in PDF points.

    Areas refer to the visible row or return control drawn by the caller.
    Validate the entire plan before inserting links into the staged document.
    """
    if layout.capture.target != "interactive_pdf":
        raise ValueError("Interactive PDF layout required")
    if not document.is_pdf or document.page_count != len(layout.pages):
        raise ValueError("PDF pages do not match the presentation layout")
    links = _plan_presentation_pdf_navigation(layout, overview_rows, card_return_areas)

    for source, page_links in links.items():
        if not 0 <= source < document.page_count:
            raise ValueError("Invalid PDF source page")
        page = document[source]
        if page.rotation or page.get_links():
            raise ValueError("PDF navigation requires unrotated pages without existing links")
        rect = page.rect
        bounds = PlacementRect(rect.x0, rect.y0, rect.x1, rect.y1)
        previous: list[PlacementRect] = []
        for area, target in page_links:
            if not 0 <= target < document.page_count or source == target:
                raise ValueError("Invalid PDF navigation destination")
            if bounds.intersection(area) != area:
                raise ValueError("PDF navigation area is outside its page")
            if any(other.intersection(area) is not None for other in previous):
                raise ValueError("PDF navigation areas overlap")
            previous.append(area)

    for source, page_links in links.items():
        page = document[source]
        for area, target in page_links:
            page.insert_link({
                "kind": fitz.LINK_GOTO,
                "from": fitz.Rect(area.left, area.top, area.right, area.bottom),
                "page": target,
                "to": fitz.Point(0, 0),
            })


def _plan_presentation_pdf_navigation(
    layout: PresentationChartPages,
    overview_rows: Mapping[str, PlacementRect],
    card_return_areas: Mapping[int, PlacementRect],
) -> dict[int, list[tuple[PlacementRect, int]]]:
    navigation = layout.navigation
    card_pages = {item.page.index: item.page for item in layout.pages if item.page.kind == "card"}
    if set(overview_rows) != {entry.object_id for entry in navigation}:
        raise ValueError("PDF overview link areas must match the selected objects")
    if set(card_return_areas) != card_pages.keys():
        raise ValueError("PDF return link areas must match the card pages")

    links: dict[int, list[tuple[PlacementRect, int]]] = {}
    for entry in navigation:
        links.setdefault(entry.overview_index, []).append(
            (overview_rows[entry.object_id], entry.first_card_index),
        )
    for page_index, card_page in card_pages.items():
        if card_page.return_overview_index is None:
            raise ValueError("PDF card has no overview destination")
        links[page_index] = [(card_return_areas[page_index], card_page.return_overview_index)]
    return links


def verify_presentation_pdf_navigation(
    document: fitz.Document,
    layout: PresentationChartPages,
    *,
    overview_rows: Mapping[str, PlacementRect],
    card_return_areas: Mapping[int, PlacementRect],
) -> None:
    """Check the exact internal destinations and hit areas after reopening."""
    if not document.is_pdf or document.page_count != len(layout.pages):
        raise ValueError("PDF pages do not match the presentation layout")
    expected = _plan_presentation_pdf_navigation(layout, overview_rows, card_return_areas)
    for index in range(document.page_count):
        planned_links = expected.get(index, [])
        actual_links = document[index].get_links()
        if len(actual_links) != len(planned_links):
            raise ValueError(f"Unexpected PDF link count on page {index + 1}")
        for (area, target), link in zip(planned_links, actual_links, strict=True):
            expected_rect = (area.left, area.top, area.right, area.bottom)
            if (
                link["kind"] != fitz.LINK_GOTO or link["page"] != target
                or not all(
                    isclose(actual, planned, rel_tol=0, abs_tol=0.002)
                    for actual, planned in zip(link["from"], expected_rect, strict=True)
                )
            ):
                raise ValueError(f"Unexpected PDF navigation on page {index + 1}")
