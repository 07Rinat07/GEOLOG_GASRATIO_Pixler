from dataclasses import replace
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest

from geoworkbench.printing.interpretation_presentation_pptx_entrance import render_two_card_entrance_prototype
from geoworkbench.printing.interpretation_presentation_pptx_package import (
    PptxDepthLine, PptxHighlight, PptxPicture, PptxSlide, PptxText,
)
from geoworkbench.printing.interpretation_presentation_pptx_verify import (
    render_verified_linked_pptx, verify_linked_presentation_pptx,
)
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect
from test_interpretation_presentation_pptx_package import NS, PNG


def _slides():
    box = PlacementRect(500, 80, 900, 130)
    return_box = PlacementRect(500, 420, 900, 470)
    chart = PptxPicture("chart", PlacementRect(30, 30, 440, 440))
    back = PptxText("return", return_box, "К обзору", jump_to=0)
    return (
        PptxSlide((PptxText("row:a", box, "Интервал", jump_to=1),
                   PptxText("row:b", return_box, "Точка", jump_to=2))),
        PptxSlide((chart, PptxHighlight("overlay:a", PlacementRect(45, 90, 420, 120), "2266BB"),
                   PptxText("card-text", box, "Интервал 101–102 м"), back)),
        PptxSlide((chart, back, PptxDepthLine("overlay:b", 45, 420, 150, "2266BB"),
                   PptxText("card-text", box, "Точка 103 м"))),
    )


def test_entrance_only_changes_card_timing_and_keeps_linked_verifier_strict():
    slides = _slides()
    static = render_verified_linked_pptx(slides, PNG)
    animated = render_two_card_entrance_prototype(slides, PNG)
    with pytest.raises(ValueError):
        verify_linked_presentation_pptx(animated, slides, PNG)
    with ZipFile(BytesIO(static)) as before, ZipFile(BytesIO(animated)) as after:
        assert before.namelist() == after.namelist()
        changed = [name for name in before.namelist() if before.read(name) != after.read(name)]
        assert changed == ["ppt/slides/slide2.xml", "ppt/slides/slide3.xml"]
        for path, key in zip(changed, ("a", "b"), strict=True):
            slide = ET.fromstring(after.read(path))
            ids = {node.get("name"): node.get("id") for node in slide.findall(".//p:cNvPr", NS)}
            timing, = slide.findall("p:timing", NS)
            nodes = timing.findall(".//p:cTn", NS)
            assert len({n.get("id") for n in nodes}) == len(nodes) == 7
            assert all(cond.attrib == {"delay": "0"} for cond in timing.findall(".//p:cond", NS))
            effects = timing.findall(".//p:animEffect", NS)
            assert len(effects) == 2
            assert all(e.attrib == {"transition": "in", "filter": "fade"} for e in effects)
            for kind in ("animEffect", "set"):
                assert [n.get("spid") for n in timing.findall(f".//p:{kind}//p:spTgt", NS)] == [
                    ids[f"overlay:{key}"], ids["card-text"],
                ]
            slide.remove(timing)
            assert ET.tostring(slide) == ET.tostring(ET.fromstring(before.read(path)))


@pytest.mark.parametrize("case", ("no_marker", "wrong_row", "wrong_return", "no_detail"))
def test_entrance_refuses_incomplete_or_misdirected_card(case):
    overview, first, last = _slides()
    chart, back, mark, detail = last.shapes
    if case == "no_marker":
        last = PptxSlide((chart, back, detail))
    elif case == "wrong_row":
        last = PptxSlide((chart, back, replace(mark, name="overlay:c"), detail))
    elif case == "wrong_return":
        last = PptxSlide((chart, replace(back, jump_to=1), mark, detail))
    else:
        last = PptxSlide((chart, back, mark))
    with pytest.raises(ValueError):
        render_two_card_entrance_prototype((overview, first, last), PNG)


@pytest.mark.parametrize("case", (
    "invisible_marker", "no_chart", "marker_behind_chart", "marker_outside_chart",
    "different_chart", "opaque_cover", "detail_behind_chart",
))
def test_entrance_requires_visible_marker_detail_and_same_chart(case):
    overview, first, last = _slides()
    chart, mark, detail, back = first.shapes
    if case == "invisible_marker":
        shapes = (chart, replace(mark, opacity=0), detail, back)
    elif case == "no_chart":
        shapes = (mark, detail, back)
    elif case == "marker_behind_chart":
        shapes = (mark, chart, detail, back)
    elif case == "marker_outside_chart":
        shapes = (chart, replace(mark, rect=PlacementRect(450, 90, 480, 120)), detail, back)
    elif case == "different_chart":
        shapes = (replace(chart, rect=PlacementRect(25, 30, 440, 440)), mark, detail, back)
    elif case == "opaque_cover":
        shapes = (chart, mark, detail, back, PptxHighlight("cover", mark.rect, "FFFFFF", opacity=100))
    else:
        shapes = (replace(detail, rect=PlacementRect(50, 90, 400, 130)), chart, mark, back)
    with pytest.raises(ValueError):
        render_two_card_entrance_prototype((overview, PptxSlide(shapes), last), PNG)


def test_entrance_allows_independent_card_title_and_visible_depth_line():
    overview, first, last = _slides()
    title = PptxText("title", PlacementRect(500, 15, 900, 55), "Синтетический пример")
    first = PptxSlide((*first.shapes, title))
    last = PptxSlide((*last.shapes, title))
    assert render_two_card_entrance_prototype((overview, first, last), PNG)
