"""Complete the staged link-based presentation PDF before publication."""

from __future__ import annotations

from collections.abc import Mapping

import pymupdf as fitz

from geoworkbench.printing.interpretation_presentation_pdf_chart import draw_presentation_pdf_charts
from geoworkbench.printing.interpretation_presentation_pdf_navigation import (
    add_presentation_pdf_navigation,
    verify_presentation_pdf_navigation,
)
from geoworkbench.services.interpretation_presentation_chart_pages import PresentationChartPages
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect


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
    with fitz.open(stream=rendered_pdf, filetype="pdf") as document:
        draw_presentation_pdf_charts(document, layout)
        add_presentation_pdf_navigation(
            document, layout, overview_rows=overview_rows, card_return_areas=card_return_areas,
        )
        result = document.tobytes(garbage=3, deflate=True)
    with fitz.open(stream=result, filetype="pdf") as reopened:
        verify_presentation_pdf_navigation(
            reopened, layout, overview_rows=overview_rows, card_return_areas=card_return_areas,
        )
    return result
