from io import BytesIO
from pathlib import PurePosixPath
from xml.etree import ElementTree as ET
from zipfile import ZipFile
import base64
import posixpath

import pytest

from geoworkbench.printing.interpretation_presentation_pptx_package import (
    PptxHighlight,
    PptxPicture,
    PptxSlide,
    PptxText,
    render_presentation_pptx_package,
)
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
}
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC"
)
RECT = PlacementRect(10, 20, 200, 100)


def _slides():
    return (
        PptxSlide((PptxText("overview", RECT, "Обзор & <карточка>", language="ru-RU", jump_to=1),
                   PptxPicture("chart", PlacementRect(250, 10, 550, 310)),
                   PptxHighlight("interval", PlacementRect(250, 100, 550, 115), "FF0000", 25, 1))),
        PptxSlide((PptxText("card", RECT, "Қабат\nDepth 0 & —", language="kk-KZ", jump_to=0),)),
    )


def test_package_parts_relationships_and_editable_shapes():
    data = render_presentation_pptx_package(_slides(), PNG)
    assert data == render_presentation_pptx_package(_slides(), PNG)
    with ZipFile(BytesIO(data)) as archive:
        assert archive.testzip() is None
        names = set(archive.namelist())
        assert len(names) == len(archive.namelist())
        assert archive.read("ppt/media/chart.png") == PNG
        for name in names:
            if not name.endswith((".xml", ".rels")):
                continue
            root = ET.fromstring(archive.read(name))
            if name.endswith(".rels"):
                parent = PurePosixPath(name).parent.parent
                ids = set()
                for relation in root:
                    assert "TargetMode" not in relation.attrib
                    assert relation.attrib["Id"] not in ids
                    ids.add(relation.attrib["Id"])
                    target = posixpath.normpath(str(parent / relation.attrib["Target"]))
                    assert target in names
        types = ET.fromstring(archive.read("[Content_Types].xml"))
        for element in types.findall("ct:Override", NS):
            assert element.attrib["PartName"].lstrip("/") in names
        presentation = ET.fromstring(archive.read("ppt/presentation.xml"))
        size = presentation.find("p:sldSz", NS)
        assert size is not None
        assert size.attrib == {"cx": "12192000", "cy": "6858000", "type": "screen16x9"}
        assert len(presentation.findall("p:sldIdLst/p:sldId", NS)) == 2
        for index, target, text in [(1, "slide2.xml", ["Обзор & <карточка>"]),
                                    (2, "slide1.xml", ["Қабат", "Depth 0 & —"])]:
            slide = ET.fromstring(archive.read(f"ppt/slides/slide{index}.xml"))
            assert [node.text for node in slide.findall(".//a:t", NS)] == text
            links = slide.findall(".//a:hlinkClick", NS)
            assert len(links) == (2 if index == 1 else 1)
            rels = ET.fromstring(archive.read(f"ppt/slides/_rels/slide{index}.xml.rels"))
            mapping = {rel.attrib["Id"]: rel.attrib for rel in rels}
            for link in links:
                assert link.attrib["action"] == "ppaction://hlinksldjump"
                destination = mapping[link.attrib[f"{{{NS['r']}}}id"]]
                assert destination["Target"] == target
                assert destination["Type"].endswith("/slide")
            if index == 1:
                assert len(slide.findall(".//p:pic", NS)) == 1
                assert len(slide.findall(".//p:sp", NS)) == 2
                alpha = slide.find(".//a:alpha", NS)
                assert alpha is not None and alpha.attrib["val"] == "25000"


def test_text_only_package_has_no_image():
    data = render_presentation_pptx_package((PptxSlide((PptxText("card", RECT, "English"),)),))
    with ZipFile(BytesIO(data)) as archive:
        assert "ppt/media/chart.png" not in archive.namelist()


@pytest.mark.parametrize("slides,png", [
    ((), None),
    ((PptxSlide((PptxText("a", RECT, "a", jump_to=1),)),), None),
    ((PptxSlide((PptxText("a", RECT, "a", jump_to=True),)),), None),
    ((PptxSlide((PptxText("a", RECT, "a\x00"),)),), None),
    ((PptxSlide((PptxText("a", RECT, "a", font_pt=float("nan")),)),), None),
    ((PptxSlide((PptxText("a", RECT, "a"), PptxText("a", RECT, "b"))),), None),
    ((PptxSlide((PptxPicture("a", RECT),)),), None),
    ((PptxSlide((PptxPicture("a", RECT),)),), b"not PNG"),
    ((PptxSlide((PptxText("a", RECT, "a"),)),), PNG),
    ((PptxSlide((PptxHighlight("a", RECT, "nothex"),)),), None),
    ((PptxSlide((PptxHighlight("a", RECT, "FFFFFF", -1),)),), None),
    ((PptxSlide((PptxText("a", PlacementRect(0, 0, 961, 100), "a"),)),), None),
])
def test_invalid_input_is_rejected(slides, png):
    with pytest.raises(ValueError):
        render_presentation_pptx_package(slides, png)
