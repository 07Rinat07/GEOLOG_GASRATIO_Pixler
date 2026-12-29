"""Draw the verified chart and page highlights into a staged presentation PDF."""

from __future__ import annotations

from base64 import b64decode

import pymupdf as fitz

from geoworkbench.services.interpretation_presentation_chart_pages import PresentationChartPages
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect


_HIGHLIGHT = (0.02, 0.30, 0.72)
_INTERVAL = (0.73, 0.23, 0.03)
_PNG_PREFIX = "data:image/png;base64,"


def draw_presentation_pdf_charts(document: fitz.Document, layout: PresentationChartPages) -> None:
    """Use the planned PDF-point positions and reuse one embedded chart image."""
    capture = layout.capture
    if capture.target != "interactive_pdf":
        raise ValueError("Interactive PDF layout required")
    if not document.is_pdf or document.page_count != len(layout.pages):
        raise ValueError("PDF pages do not match the chart layout")

    if not capture.data_uri.startswith(_PNG_PREFIX):
        raise ValueError("Presentation chart must be PNG")
    png = b64decode(capture.data_uri[len(_PNG_PREFIX):], validate=True)
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Presentation chart must be PNG")
    geometry = capture.geometry
    image = fitz.Pixmap(png)
    if (image.width, image.height) != (geometry.image_width, geometry.image_height):
        raise ValueError("Presentation chart image dimensions do not match the layout")
    full_image = PlacementRect(0, 0, image.width, image.height)

    for index, item in enumerate(layout.pages):
        if item.page.index != index:
            raise ValueError("PDF chart pages are out of order")
        chart = item.chart
        if chart is None:
            continue
        if chart.placement.source != full_image:
            raise ValueError("PDF chart placement requires the full image")
        pdf_page = document[index]
        bounds = pdf_page.rect
        box = chart.placement.destination
        if pdf_page.rotation or not bounds.contains(fitz.Rect(box.left, box.top, box.right, box.bottom)):
            raise ValueError("PDF chart placement is outside an unrotated page")

    xref = 0
    for index, item in enumerate(layout.pages):
        chart = item.chart
        if chart is None:
            continue
        pdf_page = document[index]
        box = chart.placement.destination
        xref = pdf_page.insert_image(
            fitz.Rect(box.left, box.top, box.right, box.bottom),
            stream=png if xref == 0 else None, xref=xref, keep_proportion=False,
        )
        for highlight in chart.overlays:
            if highlight.band is not None:
                band = highlight.band
                pdf_page.draw_rect(
                    fitz.Rect(band.left, band.top, band.right, band.bottom),
                    color=_INTERVAL, width=min(1.1, band.height / 3),
                    fill=(1, 0.58, 0.03), fill_opacity=0.34,
                )
            if highlight.line is not None:
                start, end = highlight.line
                pdf_page.draw_line(fitz.Point(*start), fitz.Point(*end), color=_HIGHLIGHT, width=2)
