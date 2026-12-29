"""Isolated two-card entrance experiment for manual PowerPoint 2016 acceptance.

Never used by the linked exporter. Only internally generated, verified native
slides are accepted. No template, external file or existing animation is read.
"""
from __future__ import annotations

from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from defusedxml.ElementTree import fromstring

from geoworkbench.printing.interpretation_presentation_pptx_package import (
    PptxDepthLine, PptxHighlight, PptxPicture, PptxSlide, PptxText,
)
from geoworkbench.printing.interpretation_presentation_pptx_verify import render_verified_linked_pptx

_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"


def _timing(ids: tuple[str, str]) -> bytes:
    """Start both entrance effects at zero delay on the slide timeline."""
    timing = ET.Element("p:timing")
    parallel = ET.SubElement(ET.SubElement(timing, "p:tnLst"), "p:par")
    root = ET.SubElement(parallel, "p:cTn", id="1", dur="indefinite",
                         restart="never", nodeType="tmRoot")
    children = ET.SubElement(root, "p:childTnLst")
    for index, shape_id in enumerate(ids):
        base = 2 + index * 3
        group = ET.SubElement(ET.SubElement(children, "p:par"), "p:cTn",
                              id=str(base), fill="hold", presetID="10", presetClass="entr",
                              presetSubtype="0", nodeType="withEffect")
        ET.SubElement(ET.SubElement(group, "p:stCondLst"), "p:cond", delay="0")
        effects = ET.SubElement(group, "p:childTnLst")
        visible = ET.SubElement(effects, "p:set")
        fade = ET.SubElement(effects, "p:animEffect", transition="in", filter="fade")
        for offset, effect, duration in ((1, visible, "1"), (2, fade, "400")):
            behavior = ET.SubElement(effect, "p:cBhvr")
            node = ET.SubElement(behavior, "p:cTn", id=str(base + offset), dur=duration, fill="hold")
            ET.SubElement(ET.SubElement(node, "p:stCondLst"), "p:cond", delay="0")
            ET.SubElement(ET.SubElement(behavior, "p:tgtEl"), "p:spTgt", spid=shape_id)
            if effect is visible:
                attrs = ET.SubElement(behavior, "p:attrNameLst")
                ET.SubElement(attrs, "p:attrName").text = "style.visibility"
                ET.SubElement(ET.SubElement(visible, "p:to"), "p:strVal", val="visible")
    return ET.tostring(timing, encoding="utf-8")



def _visible_card_chart(
    slide: PptxSlide, marker: PptxHighlight | PptxDepthLine, detail: PptxText, back: PptxText,
) -> PptxPicture:
    """Keep the manual experiment limited to unobscured, matching chart cards."""
    charts = [shape for shape in slide.shapes if isinstance(shape, PptxPicture)]
    if len(charts) != 1 or charts[0].name != "chart":
        raise ValueError("Entrance card requires one native chart")
    chart = charts[0]
    bounds = chart.rect
    if slide.shapes.index(chart) >= slide.shapes.index(marker):
        raise ValueError("Entrance marker must be in front of its chart")
    if isinstance(marker, PptxHighlight):
        visible = marker.opacity > 0 and bounds.intersection(marker.rect) == marker.rect
    else:
        visible = (bounds.left <= marker.left < marker.right <= bounds.right
                   and bounds.top < marker.depth_y < bounds.bottom)
    if not visible:
        raise ValueError("Entrance marker is not visible within its chart")
    if (bounds.intersection(detail.rect) is not None or bounds.intersection(back.rect) is not None
            or detail.rect.intersection(back.rect) is not None):
        raise ValueError("Entrance card text and return must not obscure the chart or each other")
    regions = (bounds, detail.rect, back.rect)
    for shape in slide.shapes:
        if shape is chart or shape is marker or shape is detail or shape is back:
            continue
        if isinstance(shape, PptxDepthLine):
            overlaps = any(region.left < shape.right and shape.left < region.right
                           and region.top <= shape.depth_y <= region.bottom for region in regions)
        else:
            overlaps = any(region.intersection(shape.rect) is not None for region in regions)
        if overlaps:
            raise ValueError("Entrance card contains overlapping additional content")
    return chart


def render_two_card_entrance_prototype(slides: tuple[PptxSlide, ...], png: bytes) -> bytes:
    """Return experimental bytes only, without publishing or issuing a passport."""
    linked = render_verified_linked_pptx(slides, png)
    cards: dict[str, tuple[str, str]] = {}
    selected: set[str] = set()
    shared_chart: PptxPicture | None = None
    for index, slide in enumerate(slides):
        texts = [s for s in slide.shapes if isinstance(s, PptxText) and s.name == "card-text"]
        if not texts:
            continue
        marks = [s for s in slide.shapes if isinstance(s, (PptxHighlight, PptxDepthLine))
                 and s.name.startswith("overlay:")]
        returns = [s for s in slide.shapes if isinstance(s, PptxText) and s.name == "return"]
        if (len(marks) != 1 or len(returns) != 1 or not texts[0].text.strip()
                or texts[0].jump_to is not None or marks[0].jump_to is not None
                or not returns[0].text.strip() or returns[0].jump_to is None
                or returns[0].jump_to >= index):
            raise ValueError("Expected one visible card marker, detail and return")
        chart = _visible_card_chart(slide, marks[0], texts[0], returns[0])
        if shared_chart is not None and chart != shared_chart:
            raise ValueError("Entrance cards must use the same chart placement")
        shared_chart = chart
        key = marks[0].name.removeprefix("overlay:")
        overview = slides[returns[0].jump_to]
        if not key or key in selected or not any(
            isinstance(s, PptxText) and s.name == f"row:{key}" and s.jump_to == index
            and s.text.strip() for s in overview.shapes
        ):
            raise ValueError("Expected distinct overview-to-card links")
        selected.add(key)
        cards[f"ppt/slides/slide{index + 1}.xml"] = (marks[0].name, texts[0].name)
    if len(cards) != 2:
        raise ValueError("Entrance prototype requires exactly two cards")

    output = BytesIO()
    with ZipFile(BytesIO(linked)) as source, ZipFile(output, "w") as target:
        for path in source.namelist():
            data = source.read(path)
            if path in cards:
                root = fromstring(data)
                ids = {node.attrib["name"]: node.attrib["id"] for node in root.iter(_P + "cNvPr")}
                marker, detail = cards[path]
                closing = b"</p:sld>"
                if not data.endswith(closing):
                    raise ValueError("Unexpected native slide serialization")
                data = data[:-len(closing)] + _timing((ids[marker], ids[detail])) + closing
                fromstring(data)
            target.writestr(ZipInfo(path), data, ZIP_DEFLATED)
    return output.getvalue()
