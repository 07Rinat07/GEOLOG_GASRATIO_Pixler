"""Complete the staged link-based presentation PDF before publication."""

from __future__ import annotations

from collections.abc import Mapping

import pymupdf as fitz

from geoworkbench.printing.interpretation_presentation_pdf_chart import draw_presentation_pdf_charts
from geoworkbench.printing.interpretation_presentation_pdf_markers import draw_overview_markers
from geoworkbench.printing.interpretation_presentation_pdf_navigation import (
    add_presentation_pdf_navigation,
    verify_presentation_pdf_navigation,
)
from geoworkbench.services.interpretation_presentation_chart_pages import PresentationChartPages
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect
from geoworkbench.services.interpretation_presentation_page_map import validate_presentation_narrative_pages


def finalize_presentation_pdf(
    rendered_pdf: bytes,
    layout: PresentationChartPages,
    *,
    overview_rows: Mapping[str, PlacementRect],
    card_return_areas: Mapping[int, PlacementRect],
) -> bytes:
    """Finish an internally rendered PDF whose navigation controls are drawn.

    Return the validated bytes for staging. The caller owns the output
    transaction and the final check that the report approval is still active.
    """
    validate_presentation_narrative_pages(tuple(item.page for item in layout.pages),
                                          layout.capture.document_scope, layout.capture.language)
    if any(item.chart is not None for item in layout.pages if item.page.kind in ("title", "summary", "conclusion", "remarks")):
        raise ValueError("PDF text-only page must not include the chart")
    with fitz.open(stream=rendered_pdf, filetype="pdf") as document:
        draw_presentation_pdf_charts(document, layout)
        markers = draw_overview_markers(document, layout, overview_rows)
        add_presentation_pdf_navigation(
            document, layout, overview_rows=overview_rows, card_return_areas=card_return_areas, marker_areas=markers,
        )
        result = document.tobytes(garbage=3, deflate=True)
    with fitz.open(stream=result, filetype="pdf") as reopened:
        verify_presentation_pdf_navigation(
            reopened, layout, overview_rows=overview_rows, card_return_areas=card_return_areas, marker_areas=markers,
        )
    return result
