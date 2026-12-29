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


@pytest.mark.parametrize("mutation", (
    "rotated", "flipped", "font_size", "language", "bold", "typeface",
    "wrap", "paragraph_override", "hidden_slide", "hidden_shape",
))
def test_reject_unplanned_presentation_formatting(mutation):
    slides = _fixture()
    data = render_presentation_pptx_package(slides, PNG)

    def mutate(root):
        if mutation in {"rotated", "flipped"}:
            xfrm = root.find(".//p:cxnSp/p:spPr/a:xfrm", NS)
            xfrm.set("rot" if mutation == "rotated" else "flipV",
                     "5400000" if mutation == "rotated" else "1")
        elif mutation in {"font_size", "language", "bold"}:
            props = root.find(".//a:rPr", NS)
            key, value = {"font_size": ("sz", "40000"), "language": ("lang", "en-US"),
                          "bold": ("b", "1")}[mutation]
            props.set(key, value)
        elif mutation == "typeface":
            root.find(".//a:rPr/a:latin", NS).set("typeface", "Courier New")
        elif mutation == "wrap":
            root.find(".//a:bodyPr", NS).set("wrap", "square")
        elif mutation == "paragraph_override":
            paragraph = root.find(".//a:p", NS)
            paragraph.insert(0, ET.Element("{" + NS["a"] + "}pPr", marL="1000000"))
        elif mutation == "hidden_slide":
            root.set("show", "0")
        else:
            root.find(".//p:cxnSp/p:nvCxnSpPr/p:cNvPr", NS).set("hidden", "1")

    with pytest.raises(ValueError):
        verify_linked_presentation_pptx(_changed(data, "ppt/slides/slide1.xml", mutate), slides, PNG)


def test_picture_plan_cannot_accept_missing_chart_media():
    slides = _fixture()
    original = render_presentation_pptx_package(slides, PNG)
    output = BytesIO()
    with ZipFile(BytesIO(original)) as source, ZipFile(output, "w") as target:
        for name in source.namelist():
            if name == "ppt/media/chart.png":
                continue
            content = source.read(name)
            if name == "[Content_Types].xml":
                types = ET.fromstring(content)
                types.remove(next(node for node in types if node.get("Extension") == "png"))
                content = ET.tostring(types)
            target.writestr(name, content)
    with pytest.raises(ValueError):
        verify_linked_presentation_pptx(output.getvalue(), slides, None)


@pytest.mark.parametrize("mutation", ("cropped_image", "image_stretch", "line_width", "shape_effect", "text_fill", "group_transform", "shape_metadata"))
def test_reject_unplanned_image_crop_and_shape_style(mutation):
    slides = _fixture()
    data = render_presentation_pptx_package(slides, PNG)

    def mutate(root):
        if mutation == "cropped_image":
            fill = root.find(".//p:pic/p:blipFill", NS)
            fill.insert(1, ET.Element("{" + NS["a"] + "}srcRect", t="10000"))
        elif mutation == "image_stretch":
            root.find(".//p:pic/p:blipFill/a:stretch/a:fillRect", NS).set("l", "10000")
        elif mutation == "line_width":
            root.find(".//p:cxnSp/p:spPr/a:ln", NS).set("w", "127000")
        elif mutation == "shape_effect":
            ET.SubElement(root.find(".//p:cxnSp/p:spPr", NS), "{" + NS["a"] + "}effectLst")
        elif mutation == "group_transform":
            root.find(".//p:grpSpPr/a:xfrm/a:off", NS).set("y", "127000")
        elif mutation == "shape_metadata":
            root.find(".//p:nvCxnSpPr/p:cNvPr", NS).set("descr", "Unexpected data")
        else:
            fill = root.find(".//p:sp/p:spPr/a:noFill", NS)
            fill.tag = "{" + NS["a"] + "}solidFill"
            ET.SubElement(fill, "{" + NS["a"] + "}srgbClr", val="000000")

    with pytest.raises(ValueError):
        verify_linked_presentation_pptx(_changed(data, "ppt/slides/slide1.xml", mutate), slides, PNG)


@pytest.mark.parametrize("part", (
    "ppt/slides/slide1.xml", "ppt/slideMasters/slideMaster1.xml", "ppt/slideLayouts/slideLayout1.xml",
))
def test_reject_unplanned_background_in_slide_or_template(part):
    slides = _fixture()
    data = render_presentation_pptx_package(slides, PNG)

    def add_background(root):
        common = root.find("p:cSld", NS)
        bg = ET.Element("{" + NS["p"] + "}bg")
        props = ET.SubElement(bg, "{" + NS["p"] + "}bgPr")
        fill = ET.SubElement(props, "{" + NS["a"] + "}solidFill")
        ET.SubElement(fill, "{" + NS["a"] + "}srgbClr", val="202020")
        common.insert(0, bg)

    with pytest.raises(ValueError):
        verify_linked_presentation_pptx(_changed(data, part, add_background), slides, PNG)


@pytest.mark.parametrize("mutation", ("theme_white", "theme_font", "master_color_map", "slide_color_override",
                                        "theme_background_style", "custom_show_range", "hidden_layout"))
def test_reject_unplanned_template_and_show_configuration(mutation):
    slides = _fixture()
    data = render_presentation_pptx_package(slides, PNG)
    part = "ppt/theme/theme1.xml"

    def mutate(root):
        if mutation == "theme_white":
            root.find(".//a:lt1/a:srgbClr", NS).set("val", "202020")
        elif mutation == "theme_font":
            root.find(".//a:majorFont/a:latin", NS).set("typeface", "Unexpected")
        elif mutation == "master_color_map":
            root.find("p:clrMap", NS).set("bg1", "dk2")
        elif mutation == "slide_color_override":
            mapping = root.find("p:clrMapOvr", NS)
            mapping[0].tag = "{" + NS["a"] + "}overrideClrMapping"
            mapping[0].set("bg1", "dk2")
        elif mutation == "theme_background_style":
            root.find(".//a:bgFillStyleLst/a:solidFill/a:schemeClr", NS).set("val", "dk2")
        elif mutation == "custom_show_range":
            show = ET.SubElement(root, "{" + NS["p"] + "}showPr")
            ET.SubElement(show, "{" + NS["p"] + "}sldRg", st="1", end="1")
        else:
            root.set("showMasterSp", "0")

    if mutation == "master_color_map":
        part = "ppt/slideMasters/slideMaster1.xml"
    elif mutation == "slide_color_override":
        part = "ppt/slides/slide1.xml"
    elif mutation == "custom_show_range":
        part = "ppt/presentation.xml"
    elif mutation == "hidden_layout":
        part = "ppt/slideLayouts/slideLayout1.xml"
    with pytest.raises(ValueError):
        verify_linked_presentation_pptx(_changed(data, part, mutate), slides, PNG)
