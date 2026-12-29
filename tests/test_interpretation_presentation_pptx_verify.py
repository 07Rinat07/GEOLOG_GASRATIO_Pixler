from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest

from geoworkbench.printing.interpretation_presentation_pptx_package import (
    PptxDepthLine, PptxSlide, PptxText, render_presentation_pptx_package,
)
from geoworkbench.printing.interpretation_presentation_pptx_verify import (
    render_verified_linked_pptx, verify_linked_presentation_pptx,
)
from test_interpretation_presentation_pptx_package import NS, PNG, RECT, _slides


def _fixture():
    overview, card = _slides()
    return (PptxSlide((*overview.shapes, PptxDepthLine("point", 250, 550, 125, "123456", 1))), card)


def test_reopen_real_native_package_and_archive_without_picture():
    slides = _fixture()
    data = render_verified_linked_pptx(slides, PNG)
    assert data == render_presentation_pptx_package(slides, PNG)
    plain = (PptxSlide((PptxText("text", RECT, "action /JS https://example.test\n\n"),)),)
    verify_linked_presentation_pptx(render_verified_linked_pptx(plain), plain, None)


def _changed(data, part, mutate):
    output = BytesIO()
    with ZipFile(BytesIO(data)) as original, ZipFile(output, "w") as archive:
        for name in original.namelist():
            content = original.read(name)
            if name == part:
                root = ET.fromstring(content)
                mutate(root)
                content = ET.tostring(root)
            archive.writestr(name, content)
    return output.getvalue()


@pytest.mark.parametrize("attack", (
    "shift", "swap_links", "missing_link", "external_master", "action", "animation",
    "chart_external", "alter_text", "alter_shape_type", "wrong_order", "wrong_size", "wrong_kind",
    "hidden_master_action", "hidden_master_shape", "hidden_master_text", "hidden_slide_text",
))
def test_reject_modified_real_ooxml_before_publication(attack):
    slides = _fixture()
    data = render_presentation_pptx_package(slides, PNG)
    part = "ppt/slides/slide1.xml"

    def mutate(root):
        if attack == "shift":
            root.find(".//p:cxnSp/p:spPr/a:xfrm/a:off", NS).set("y", "1590000")
        elif attack == "swap_links":
            root.find(".//a:hlinkClick", NS).set("{" + NS["r"] + "}id", "rId1")
        elif attack == "missing_link":
            parent = root.find(".//p:sp/p:nvSpPr/p:cNvPr", NS)
            parent.remove(parent.find("a:hlinkClick", NS))
        elif attack == "external_master":
            root[0].set("TargetMode", "External")
            root[0].set("Target", "https://example.test/other")
        elif attack == "action":
            root.find(".//a:hlinkClick", NS).set("action", "ppaction://program")
        elif attack == "animation":
            ET.SubElement(root, "{" + NS["p"] + "}timing")
        elif attack == "chart_external":
            root.find(".//a:blip", NS).set("{" + NS["r"] + "}link", "rId2")
        elif attack == "alter_text":
            root.find(".//a:t", NS).text = "Unreviewed"
        elif attack == "alter_shape_type":
            node = root.find(".//p:cxnSp/p:spPr/a:prstGeom", NS)
            node.set("prst", "rect")
        elif attack == "wrong_order":
            ids = root.find("p:sldIdLst", NS)
            ids[:] = list(reversed(ids))
        elif attack == "wrong_size":
            root.find("p:sldSz", NS).set("cx", "12192001")
        elif attack == "wrong_kind":
            root[0].set("ContentType", "application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml")
        elif attack == "hidden_master_action":
            ET.SubElement(root, "{" + NS["a"] + "}hlinkClick", action="ppaction://program")
        elif attack == "hidden_master_shape":
            ET.SubElement(root.find("p:cSld/p:spTree", NS), "{" + NS["p"] + "}sp")
        elif attack in {"hidden_master_text", "hidden_slide_text"}:
            ET.SubElement(root, "{" + NS["a"] + "}t").text = "Unreviewed"

    if attack == "external_master":
        part = "ppt/slideMasters/_rels/slideMaster1.xml.rels"
    elif attack in {"wrong_order", "wrong_size"}:
        part = "ppt/presentation.xml"
    elif attack == "wrong_kind":
        part = "[Content_Types].xml"
    elif attack.startswith("hidden_master"):
        part = "ppt/slideMasters/slideMaster1.xml"
    with pytest.raises(ValueError):
        verify_linked_presentation_pptx(_changed(data, part, mutate), slides, PNG)


@pytest.mark.parametrize("attack", ("extra_part", "chart_changed", "dtd", "missing_part"))
def test_reject_modified_archive_parts(attack):
    slides = _fixture()
    original = render_presentation_pptx_package(slides, PNG)
    output = BytesIO()
    with ZipFile(BytesIO(original)) as source, ZipFile(output, "w") as target:
        for name in source.namelist():
            content = source.read(name)
            if attack == "missing_part" and name == "ppt/theme/theme1.xml":
                continue
            if attack == "chart_changed" and name == "ppt/media/chart.png":
                content += b"changed"
            if attack == "dtd" and name == "ppt/slides/slide1.xml":
                content = content.replace(b"?>", b"?><!DOCTYPE p:sld [<!ENTITY x 'unsafe'>]>", 1)
            target.writestr(name, content)
        if attack == "extra_part":
            target.writestr("ppt/embeddings/source.xlsx", b"not reviewed")
    with pytest.raises(ValueError):
        verify_linked_presentation_pptx(output.getvalue(), slides, PNG)


def test_reopen_approved_chart_at_actual_pptx_boundary(qapp):
    from geoworkbench.printing.interpretation_presentation_pptx_chart import prepare_presentation_pptx_charts
    from test_interpretation_presentation_pptx_chart import _layout

    chart = prepare_presentation_pptx_charts(_layout())
    result = render_verified_linked_pptx(chart.slides, chart.png)
    verify_linked_presentation_pptx(result, chart.slides, chart.png)


def test_verified_renderer_refuses_modified_final_bytes(monkeypatch):
    from geoworkbench.printing import interpretation_presentation_pptx_verify as verifier

    slides = _fixture()
    output = render_presentation_pptx_package(slides, PNG)
    modified = _changed(output, "ppt/slides/slide1.xml",
                        lambda root: root.find(".//a:t", NS).__setattr__("text", "Unreviewed"))
    monkeypatch.setattr(verifier, "render_presentation_pptx_package", lambda *_: modified)
    with pytest.raises(ValueError):
        verifier.render_verified_linked_pptx(slides, PNG)
