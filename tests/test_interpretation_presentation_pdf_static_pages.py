"""Verify static pages and visible link targets in the finalized PDF."""

from dataclasses import replace

import pymupdf as fitz
import pytest

from geoworkbench.printing.interpretation_presentation_pdf_static_pages import (
    export_static_presentation_pdf,
    plan_presentation_pdf_cards,
    render_presentation_pdf_static_pages,
)
from geoworkbench.printing.interpretation_presentation_pdf_writer import finalize_presentation_pdf
from geoworkbench.services.interpretation_presentation_page_map import PresentationCardPagination
from test_interpretation_presentation_chart_pages import _build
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
    result = export_static_presentation_pdf(
        path, session, source.report, approval,
        get_active_confirmation=lambda: approval, report_source=source, report_name="Interpretation",
    )
    assert result.passport_path.is_file()
    with fitz.open(path) as pdf:
        assert pdf[1].get_links()[0]["page"] == 2
        assert pdf[2].get_links()[0]["page"] == 1
        assert pdf[2].get_images()


def test_planned_continuations_preserve_long_text_and_return_links(qapp):
    session, _, source, approval = _context("interactive_pdf", ("candidate:1",))
    data = approval.review.data
    lines = [f"Remark-{number:03d}" for number in range(65)]
    item = replace(data.objects[0], comment="\n".join(lines))
    plans = plan_presentation_pdf_cards(replace(data, objects=(item,)))
    assert plans[0].page_count > 1
    layout = _build(session, source, approval, plans)
    layout = replace(layout, capture=replace(layout.capture, objects=(item,)))
    rendered = render_presentation_pdf_static_pages(layout, "Interpretation")
    output = finalize_presentation_pdf(
        rendered.pdf, layout, overview_rows=rendered.overview_rows,
        card_return_areas=rendered.card_return_areas,
    )
    with fitz.open(stream=output, filetype="pdf") as pdf:
        assert pdf.page_count == plans[0].page_count + 2
        found = []
        for index in range(2, pdf.page_count):
            found.extend(line for line in pdf[index].get_text().splitlines() if line.startswith("Remark-"))
            assert pdf[index].get_links()[0]["page"] == 1
        assert found == lines


def test_overview_wraps_long_label_inside_its_own_link(qapp):
    session, _, source, approval = _context("interactive_pdf", ("candidate:1", "candidate:0"))
    data = approval.review.data
    title_words = [f"Интервал-{index:02d}" for index in range(16)]
    long_item = replace(data.objects[0], label=" ".join(title_words))
    short_item = replace(data.objects[1], label="Короткий интервал")
    objects = (long_item, short_item)
    plans = plan_presentation_pdf_cards(replace(data, objects=objects))
    layout = _build(session, source, approval, plans, overview_rows_per_page=2)
    layout = replace(layout, capture=replace(layout.capture, objects=objects))
    rendered = render_presentation_pdf_static_pages(layout, "Interpretation")
    output = finalize_presentation_pdf(
        rendered.pdf, layout,
        overview_rows=rendered.overview_rows, card_return_areas=rendered.card_return_areas,
    )
    with fitz.open(stream=output, filetype="pdf") as pdf:
        overview = pdf[1]
        first, second = sorted(overview.get_links(), key=lambda link: link["from"].y0)
        first_text = overview.get_textbox(first["from"])
        assert [word for word in first_text.split() if word.startswith("Интервал-")] == title_words
        assert first["from"].y1 < second["from"].y0
        assert "Короткий интервал" in overview.get_textbox(second["from"])
        for link, entry in zip((first, second), layout.navigation, strict=True):
            assert link["page"] == entry.first_card_index
            assert f"p. {entry.first_card_index + 1}" in overview.get_textbox(link["from"])
            assert pdf[entry.first_card_index].get_links()[0]["page"] == 1


@pytest.mark.parametrize(("language", "source_text"), (
    ("ru", "Источник: кандидат по методике"),
    ("kk", "Дереккөз: әдістеме бойынша үміткер"),
    ("en", "Source: Method candidate"),
))
def test_candidate_card_displays_depth_axis_and_source(qapp, language, source_text):
    session, _, source, approval = _context("interactive_pdf", ("candidate:1",))
    layout = _build(session, source, approval, (PresentationCardPagination("candidate:1", 1),))
    layout = replace(layout, capture=replace(layout.capture, language=language))
    rendered = render_presentation_pdf_static_pages(layout, "Interpretation")
    with fitz.open(stream=rendered.pdf, filetype="pdf") as pdf:
        card_text = pdf[2].get_text()
        assert source_text in card_text
        assert "(MD)" in card_text
