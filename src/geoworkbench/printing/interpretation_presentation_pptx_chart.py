"""Translate the approved chart-page map into editable PowerPoint shapes.

This stage does not choose content or authorize publication. Its caller must
add the visible text/navigation controls, validate live consent, and publish
transactionally. Overlapping highlights are not a substitute for list links.
"""
from __future__ import annotations

from base64 import b64decode
from dataclasses import dataclass
from math import isclose

import pymupdf as fitz

from geoworkbench.printing.interpretation_presentation_pptx_package import (
    PptxDepthLine, PptxHighlight, PptxPicture, PptxShape, PptxSlide,
)
from geoworkbench.services.interpretation_presentation_chart_overlays import (
    project_presentation_chart_overlays,
)
from geoworkbench.services.interpretation_presentation_chart_pages import PresentationChartPages
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect
from geoworkbench.services.interpretation_presentation_page_map import (MAX_PRESENTATION_PAGES, validate_presentation_narrative_pages)

_PNG_PREFIX = "data:image/png;base64,"
_HIGHLIGHT_COLOR = "1F59B3"
_SLIDE = PlacementRect(0, 0, 960, 540)


@dataclass(frozen=True, slots=True)
class PresentationPptxCharts:
    png: bytes
    slides: tuple[PptxSlide, ...]


def _validate_page_map(layout: PresentationChartPages) -> None:
    """Require all approved objects and every planned continuation exactly once."""
    pages = tuple(item.page for item in layout.pages)
    ids = tuple(obj.object_id for obj in layout.capture.objects)
    if not 2 <= len(pages) <= MAX_PRESENTATION_PAGES or len(set(ids)) != len(ids):
        raise ValueError("Invalid PPTX page or object count")
    if any(page.index != index for index, page in enumerate(pages)):
        raise ValueError("PPTX pages are not in planned order")
    if pages[0].kind != "title" or pages[0].object_ids:
        raise ValueError("PPTX requires an empty title page")
    if tuple(entry.object_id for entry in layout.navigation) != ids:
        raise ValueError("PPTX navigation does not match the selected objects")
    first_overview, cards_end = validate_presentation_narrative_pages(pages, layout.capture.document_scope, layout.capture.language)
    overview_pages = tuple(page for page in pages if page.kind == "overview")
    if not overview_pages or tuple(obj for page in overview_pages for obj in page.object_ids) != ids:
        raise ValueError("PPTX overviews do not match the selected objects")
    if tuple(page.index for page in overview_pages) != tuple(range(first_overview, first_overview + len(overview_pages))):
        raise ValueError("PPTX overviews are not consecutive")
    if any(not page.object_ids for page in overview_pages) and (ids or len(overview_pages) != 1):
        raise ValueError("Unexpected empty PPTX overview")
    next_card = first_overview + len(overview_pages)
    for entry in layout.navigation:
        if not (
            first_overview <= entry.overview_index < first_overview + len(overview_pages)
            and 0 <= entry.overview_row < len(pages[entry.overview_index].object_ids)
            and pages[entry.overview_index].object_ids[entry.overview_row] == entry.object_id
            and entry.first_card_index == next_card
            and 1 <= entry.card_page_count <= cards_end - next_card
        ):
            raise ValueError("Invalid PPTX navigation destination")
        for part in range(1, entry.card_page_count + 1):
            card = pages[next_card]
            if (
                card.kind != "card" or card.object_ids != (entry.object_id,)
                or card.card_part != part or card.card_parts != entry.card_page_count
                or card.return_overview_index != entry.overview_index
            ):
                raise ValueError("PPTX card does not match its planned destination")
            next_card += 1
    if next_card != cards_end:
        raise ValueError("Unexpected PPTX card pages")


def prepare_presentation_pptx_charts(layout: PresentationChartPages) -> PresentationPptxCharts:
    """Preserve exact pixel placement, selected overlays and internal targets."""
    capture = layout.capture
    if capture.target != "pptx":
        raise ValueError("PPTX chart layout required")
    _validate_page_map(layout)
    if not capture.data_uri.startswith(_PNG_PREFIX):
        raise ValueError("Presentation chart must be PNG")
    png = b64decode(capture.data_uri[len(_PNG_PREFIX):], validate=True)
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Presentation chart must be PNG")
    image = fitz.Pixmap(png)
    g = capture.geometry
    if (image.width, image.height) != (g.image_width, g.image_height):
        raise ValueError("Presentation chart image dimensions do not match the layout")
    full_image = PlacementRect(0, 0, image.width, image.height)
    links = {entry.object_id: entry.first_card_index for entry in layout.navigation}
    slides = []
    for item in layout.pages:
        page, chart = item.page, item.chart
        if page.kind in ("title", "summary", "conclusion", "remarks"):
            if chart is not None:
                raise ValueError("PPTX text-only page must not include the chart")
            slides.append(PptxSlide(()))
            continue
        if chart is None or chart.placement.source != full_image:
            raise ValueError("PPTX chart placement requires the full image")
        box = chart.placement.destination
        if _SLIDE.intersection(box) != box:
            raise ValueError("PPTX chart is outside the slide")
        if not isclose(box.width / image.width, box.height / image.height, rel_tol=1e-10):
            raise ValueError("PPTX chart must preserve image proportions")
        # A valid in-bounds rectangle is not sufficient: the visible geometry
        # must come from exactly the selected depths and the same image transform.
        expected = {o.object_id: o for o in project_presentation_chart_overlays(capture, chart.placement)}
        if chart.overlays != tuple(expected[object_id] for object_id in page.object_ids):
            raise ValueError("PPTX overlays do not match the approved depth geometry")
        shapes: list[PptxShape] = [PptxPicture("chart", box)]
        for overlay in chart.overlays:
            target = links[overlay.object_id] if page.kind == "overview" else None
            name = f"overlay:{overlay.object_id}"
            if overlay.band is not None:
                if overlay.line is not None or box.intersection(overlay.band) != overlay.band:
                    raise ValueError("Invalid PPTX highlight band")
                shapes.append(PptxHighlight(name, overlay.band, _HIGHLIGHT_COLOR, 20, target))
            elif overlay.line is not None:
                (left, y), (right, end_y) = overlay.line
                if not (box.left <= left < right <= box.right and box.top <= y <= box.bottom and y == end_y):
                    raise ValueError("Invalid PPTX depth line")
                shapes.append(PptxDepthLine(name, left, right, y, _HIGHLIGHT_COLOR, target))
            # Invisible objects have no chart shape. Their navigation survives in
            # the page map and must be rendered by the separate overview list.
        slides.append(PptxSlide(tuple(shapes)))
    return PresentationPptxCharts(png, tuple(slides))
