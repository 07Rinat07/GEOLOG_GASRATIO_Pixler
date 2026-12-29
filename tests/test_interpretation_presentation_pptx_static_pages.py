"""Native PPTX cards and list links from the confirmed text/page map."""
from dataclasses import replace
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest

from geoworkbench.printing.interpretation_presentation_pptx_chart import prepare_presentation_pptx_charts
from geoworkbench.printing.interpretation_presentation_pptx_package import PptxText
from geoworkbench.printing.interpretation_presentation_pptx_static_pages import (
    export_static_presentation_pptx, plan_presentation_pptx_cards, render_presentation_pptx_static_pages,
)
from geoworkbench.printing.interpretation_presentation_pptx_verify import render_verified_linked_pptx
from geoworkbench.services.report_passport import load_report_passport
from test_interpretation_presentation_chart_pages import _build
from test_interpretation_presentation_chart_selection import _context
from test_interpretation_presentation_pptx_package import NS


def _text(slide):
    return [shape.text for shape in slide.shapes if isinstance(shape, PptxText)]


@pytest.mark.parametrize(("language", "source", "back"), (
    ("ru", "Источник: кандидат по методике", "К обзору"),
    ("kk", "Дереккөз: әдістеме бойынша үміткер", "Шолуға"),
    ("en", "Source: Method candidate", "Back to overview"),
))
def test_native_cards_have_localized_exact_depth_and_navigation(qapp, language, source, back):
    session, _, candidate, approval = _context("pptx", ("candidate:1", "candidate:0"))
    data = replace(approval.review.data, language=language)
    capacity, pagination = plan_presentation_pptx_cards(data)
    layout = _build(session, candidate, approval, pagination, overview_rows_per_page=capacity)
    layout = replace(layout, capture=replace(layout.capture, language=language))
    slides = render_presentation_pptx_static_pages(layout, "Геология")
    charts = prepare_presentation_pptx_charts(layout)
    raw = render_verified_linked_pptx(slides, charts.png)
    assert "Геология" in _text(slides[0])
    with ZipFile(BytesIO(raw)) as archive:
        for entry in layout.navigation:
            first = slides[entry.first_card_index]
            assert source in _text(first)
            assert any("(MD)" in text for text in _text(first))
            assert back in _text(first)
            assert any(isinstance(shape, PptxText) and shape.jump_to == entry.first_card_index
                       for shape in slides[entry.overview_index].shapes)
            for index in range(entry.first_card_index, entry.first_card_index + entry.card_page_count):
                root = ET.fromstring(archive.read(f"ppt/slides/slide{index+1}.xml"))
                assert any(node.text == back for node in root.findall(".//a:t", NS))
                assert any(isinstance(shape, PptxText) and shape.text == back
                           and shape.jump_to == entry.overview_index for shape in slides[index].shapes)


def test_long_card_preserves_every_line_and_all_return_controls(qapp):
    session, _, source, approval = _context("pptx", ("candidate:1",))
    data = approval.review.data
    remarks = [f"Remark-{i:03d}" for i in range(65)]
    obj = replace(data.objects[0], comment="\n".join(remarks))
    capacity, pagination = plan_presentation_pptx_cards(replace(data, objects=(obj,)))
    assert pagination[0].page_count > 1
    layout = _build(session, source, approval, pagination, overview_rows_per_page=capacity)
    layout = replace(layout, capture=replace(layout.capture, objects=(obj,)))
    slides = render_presentation_pptx_static_pages(layout, "Interpretation")
    assert [line for slide in slides[2:] for line in _text(slide) if line.startswith("Remark-")] == remarks
    assert all(any(isinstance(s, PptxText) and s.text == "Back to overview" and s.jump_to == 1
                   for s in slide.shapes) for slide in slides[2:])
    render_verified_linked_pptx(slides, prepare_presentation_pptx_charts(layout).png)


@pytest.mark.parametrize("empty", (False, True))
def test_end_to_end_static_export_publishes_verified_pptx(qapp, tmp_path, empty):
    session, _, source, approval = _context("pptx", () if empty else ("candidate:1",))
    path = tmp_path / "interpretation.pptx"
    result = export_static_presentation_pptx(
        path, session, source.report, approval, get_active_confirmation=lambda: approval,
        report_source=source, report_name="Interpretation",
    )
    assert load_report_passport(result.passport_path)["render"]["output_format"] == "pptx"
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        root = ET.fromstring(archive.read("ppt/presentation.xml"))
        assert len(root.findall("p:sldIdLst/p:sldId", NS)) == (2 if empty else 3)
        overview = ET.fromstring(archive.read("ppt/slides/slide2.xml"))
        if empty:
            assert "No selected objects" in [e.text for e in overview.findall(".//a:t", NS)]
        else:
            assert overview.findall(".//a:hlinkClick", NS)


def test_wrong_target_cannot_be_rendered_as_pptx(qapp):
    _, _, _, approval = _context("interactive_pdf")
    with pytest.raises(ValueError, match="PPTX"):
        plan_presentation_pptx_cards(approval.review.data)


def test_long_overview_labels_do_not_overlap_and_keep_all_links(qapp):
    session, _, source, approval = _context("pptx", ("candidate:1", "candidate:0"))
    data = approval.review.data
    words = [f"Интервал-{i:02d}" for i in range(16)]
    items = (replace(data.objects[0], label=" ".join(words)),
             replace(data.objects[1], label="Короткий интервал"))
    capacity, pagination = plan_presentation_pptx_cards(replace(data, objects=items))
    layout = _build(session, source, approval, pagination, overview_rows_per_page=capacity)
    layout = replace(layout, capture=replace(layout.capture, objects=items))
    slides = render_presentation_pptx_static_pages(layout, "Interpretation")
    collected = []
    for entry in layout.navigation:
        slide = slides[entry.overview_index]
        row = next(s for s in slide.shapes if s.name == f"row-background:{entry.overview_row}")
        control, = [s for s in slide.shapes if isinstance(s, PptxText)
                     and s.name == f"row:{entry.object_id}"]
        assert control.jump_to == entry.first_card_index
        assert row.rect.intersection(control.rect) == control.rect
        assert row.jump_to is None
        assert len([s for s in slide.shapes if isinstance(s, PptxText)
                    and s.jump_to == entry.first_card_index]) == 1
        if entry.object_id == items[0].object_id:
            collected = control.text.split()
    assert [word for word in collected if word.startswith("Интервал-")] == words
    render_verified_linked_pptx(slides, prepare_presentation_pptx_charts(layout).png)
