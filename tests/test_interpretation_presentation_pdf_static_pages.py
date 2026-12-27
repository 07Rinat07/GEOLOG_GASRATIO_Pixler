"""Verify static pages and visible link targets in the finalized PDF."""

import pymupdf as fitz

from geoworkbench.printing.interpretation_presentation_pdf_export import export_presentation_pdf
from geoworkbench.printing.interpretation_presentation_pdf_static_pages import (
    render_presentation_pdf_static_pages,
)
from geoworkbench.printing.interpretation_presentation_pdf_writer import finalize_presentation_pdf
from geoworkbench.services.interpretation_presentation_page_map import PresentationCardPagination
from test_interpretation_presentation_chart_pages import _CARD, _OVERVIEW, _build
from test_interpretation_presentation_chart_selection import _context


def test_static_pages_render_visible_navigation_and_selection(qapp):
    session, _, source, approval = _context("interactive_pdf", ("candidate:1", "candidate:0"))
    layout = _build(session, source, approval, (
        PresentationCardPagination("candidate:1", 1), PresentationCardPagination("candidate:0", 1),
    ))
    rendered = render_presentation_pdf_static_pages(layout, "Interpretation")
    result = finalize_presentation_pdf(
        rendered.pdf, layout,
        overview_rows=rendered.overview_rows, card_return_areas=rendered.card_return_areas,
    )
    with fitz.open(stream=result, filetype="pdf") as pdf:
        assert pdf.page_count == 5
        assert "Interpretation" in pdf[0].get_text()
        assert tuple(pdf[1].rect) == (0, 0, 960, 540)
        for overview, card in ((1, 3), (2, 4)):
            link, = pdf[overview].get_links()
            assert link["page"] == card
            assert f"p. {card + 1}" in pdf[overview].get_textbox(link["from"])
            link, = pdf[card].get_links()
            assert link["page"] == overview
            assert "Back to overview" in pdf[card].get_textbox(link["from"])
            assert "Card 1/1" in pdf[card].get_text()


def test_empty_selection_draws_only_title_and_overview(qapp):
    session, _, source, approval = _context("interactive_pdf", ())
    layout = _build(session, source, approval, ())
    rendered = render_presentation_pdf_static_pages(layout, "Interpretation")
    assert not rendered.overview_rows
    assert not rendered.card_return_areas
    with fitz.open(stream=rendered.pdf, filetype="pdf") as pdf:
        assert pdf.page_count == 2
        assert "No selected objects" in pdf[1].get_text()


def test_export_publishes_the_rendered_static_pages(qapp, tmp_path):
    session, _, source, approval = _context("interactive_pdf", ("candidate:1",))
    path = tmp_path / "interpretation_interactive.pdf"
    result = export_presentation_pdf(
        path, session, source.report, approval,
        get_active_confirmation=lambda: approval, report_source=source, report_name="Interpretation",
        overview_rows_per_page=1, card_paginations=(PresentationCardPagination("candidate:1", 1),),
        overview_viewport=_OVERVIEW, card_viewport=_CARD,
        render_pages=lambda layout: render_presentation_pdf_static_pages(layout, "Interpretation"),
    )
    assert result.passport_path.is_file()
    with fitz.open(path) as pdf:
        assert pdf[1].get_links()[0]["page"] == 2
        assert pdf[2].get_links()[0]["page"] == 1
        assert pdf[2].get_images()
