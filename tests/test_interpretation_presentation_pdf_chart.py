"""Verify chart geometry and navigation together on re-opened PDFs."""

from dataclasses import replace

import pymupdf as fitz
import pytest

from geoworkbench.printing.interpretation_presentation_pdf_chart import draw_presentation_pdf_charts
from geoworkbench.printing.interpretation_presentation_pdf_navigation import (
    add_presentation_pdf_navigation,
)
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect
from test_interpretation_presentation_pdf_navigation import _RETURN, _ROW, _document, _layout


def test_pdf_embeds_one_chart_and_draws_the_planned_page_highlights(qapp):
    layout = _layout()
    with _document(layout) as pdf:
        draw_presentation_pdf_charts(pdf, layout)
        add_presentation_pdf_navigation(
            pdf, layout,
            overview_rows={"candidate:1": _ROW, "candidate:0": _ROW},
            card_return_areas={3: _RETURN, 4: _RETURN, 5: _RETURN},
        )
        data = pdf.tobytes()
    with fitz.open(stream=data, filetype="pdf") as reopened:
        assert not reopened[0].get_images()
        xrefs = set()
        for item in layout.pages[1:]:
            page = reopened[item.page.index]
            chart = item.chart
            assert chart is not None
            image, = page.get_images()
            xrefs.add(image[0])
            rect, = page.get_image_rects(image[0])
            box = chart.placement.destination
            assert tuple(rect) == pytest.approx((box.left, box.top, box.right, box.bottom), abs=0.002)
            bands = [overlay.band for overlay in chart.overlays if overlay.band is not None]
            drawings = page.get_drawings()
            assert len(drawings) == len(bands)
            for drawing, band in zip(drawings, bands, strict=True):
                assert tuple(drawing["rect"]) == pytest.approx(
                    (band.left, band.top, band.right, band.bottom), abs=0.002,
                )
            assert page.get_links()[0]["kind"] == fitz.LINK_GOTO
        assert len(xrefs) == 1


def test_pdf_validates_all_chart_placements_before_drawing(qapp):
    layout = _layout()
    last = layout.pages[-1]
    assert last.chart is not None
    misplaced = replace(
        last.chart, placement=replace(last.chart.placement, destination=PlacementRect(0, 0, 1000, 590)),
    )
    invalid = replace(layout, pages=(*layout.pages[:-1], replace(last, chart=misplaced)))
    with _document(layout) as pdf:
        with pytest.raises(ValueError, match="outside an unrotated page"):
            draw_presentation_pdf_charts(pdf, invalid)
        assert all(not page.get_images() for page in pdf)
