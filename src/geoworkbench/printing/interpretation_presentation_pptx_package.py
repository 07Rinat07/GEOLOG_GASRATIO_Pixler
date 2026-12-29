"""Small dependency-free OOXML package writer for the presentation export.

This layer writes pre-laid-out slides. It does not authorize report export,
paginate text, choose chart data, or publish/replace an output file.
"""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from math import isfinite
from struct import unpack
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from geoworkbench.printing.docx_xml_characters import docx_xml_safe_text
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect

_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
_MIME = "application/vnd.openxmlformats-officedocument.presentationml."
_WIDTH, _HEIGHT = 960, 540
_EMU = 12700


@dataclass(frozen=True, slots=True)
class PptxText:
    name: str
    rect: PlacementRect
    text: str
    font_pt: float = 16
    language: str = "en-US"
    jump_to: int | None = None  # Zero-based index in the supplied slide sequence.
    fill_color: str | None = None  # Solid control background, including click area.
    line_spacing_pt: float | None = None  # Explicit paragraph spacing for measured cards.


@dataclass(frozen=True, slots=True)
class PptxPicture:
    name: str
    rect: PlacementRect


@dataclass(frozen=True, slots=True)
class PptxHighlight:
    name: str
    rect: PlacementRect
    color: str
    opacity: int = 35  # Percent; native editable shape, not baked into the PNG.
    jump_to: int | None = None


@dataclass(frozen=True, slots=True)
class PptxDepthLine:
    """Editable horizontal line with no invented interval thickness."""

    name: str
    left: float
    right: float
    depth_y: float
    color: str
    jump_to: int | None = None


PptxShape = PptxText | PptxPicture | PptxHighlight | PptxDepthLine


@dataclass(frozen=True, slots=True)
class PptxSlide:
    shapes: tuple[PptxShape, ...]


def _root(tag: str, **attrs: str) -> ET.Element:
    return ET.Element(tag, {"xmlns:p": _P, "xmlns:a": _A, "xmlns:r": _R, **attrs})


def _sub(parent: ET.Element, tag: str, **attrs: str) -> ET.Element:
    return ET.SubElement(parent, tag, attrs)


def _rels(entries: list[tuple[str, str, str]]) -> ET.Element:
    root = ET.Element("Relationships", {"xmlns": _REL})
    for rid, kind, target in entries:
        _sub(root, "Relationship", Id=rid, Type=f"{_R}/{kind}", Target=target)
    return root


def _group(root: ET.Element) -> ET.Element:
    tree = _sub(_sub(root, "p:cSld"), "p:spTree")
    nv = _sub(tree, "p:nvGrpSpPr")
    _sub(nv, "p:cNvPr", id="1", name="")
    _sub(nv, "p:cNvGrpSpPr")
    _sub(nv, "p:nvPr")
    transform = _sub(_sub(tree, "p:grpSpPr"), "a:xfrm")
    _sub(transform, "a:off", x="0", y="0")
    _sub(transform, "a:ext", cx="0", cy="0")
    _sub(transform, "a:chOff", x="0", y="0")
    _sub(transform, "a:chExt", cx="0", cy="0")
    return tree


def _geometry(parent: ET.Element, rect: PlacementRect) -> ET.Element:
    props = _sub(parent, "p:spPr")
    transform = _sub(props, "a:xfrm")
    _sub(transform, "a:off", x=str(round(rect.left * _EMU)), y=str(round(rect.top * _EMU)))
    _sub(transform, "a:ext", cx=str(round(rect.width * _EMU)), cy=str(round(rect.height * _EMU)))
    _sub(_sub(props, "a:prstGeom", prst="rect"), "a:avLst")
    return props


def _shape(tree: ET.Element, shape: PptxShape, number: int, relations: list[tuple[str, str, str]]) -> None:
    if isinstance(shape, PptxPicture):
        pic = _sub(tree, "p:pic")
        nv = _sub(pic, "p:nvPicPr")
        _sub(nv, "p:cNvPr", id=str(number), name=shape.name)
        _sub(_sub(nv, "p:cNvPicPr"), "a:picLocks", noChangeAspect="1")
        _sub(nv, "p:nvPr")
        rid = f"rId{len(relations) + 1}"
        relations.append((rid, "image", "../media/chart.png"))
        fill = _sub(pic, "p:blipFill")
        _sub(fill, "a:blip", **{"r:embed": rid})
        _sub(_sub(fill, "a:stretch"), "a:fillRect")
        _geometry(pic, shape.rect)
        return

    is_line = isinstance(shape, PptxDepthLine)
    sp = _sub(tree, "p:cxnSp" if is_line else "p:sp")
    nv = _sub(sp, "p:nvCxnSpPr" if is_line else "p:nvSpPr")
    props = _sub(nv, "p:cNvPr", id=str(number), name=shape.name)
    if shape.jump_to is not None:
        rid = f"rId{len(relations) + 1}"
        relations.append((rid, "slide", f"slide{shape.jump_to + 1}.xml"))
        _sub(props, "a:hlinkClick", **{"r:id": rid, "action": "ppaction://hlinksldjump"})
    if isinstance(shape, PptxDepthLine):
        _sub(nv, "p:cNvCxnSpPr")
        _sub(nv, "p:nvPr")
        geometry = _sub(sp, "p:spPr")
        transform = _sub(geometry, "a:xfrm")
        _sub(transform, "a:off", x=str(round(shape.left * _EMU)),
             y=str(round(shape.depth_y * _EMU)))
        _sub(transform, "a:ext", cx=str(round((shape.right - shape.left) * _EMU)), cy="0")
        _sub(_sub(geometry, "a:prstGeom", prst="line"), "a:avLst")
        stroke = _sub(geometry, "a:ln", w=str(_EMU))
        _sub(_sub(stroke, "a:solidFill"), "a:srgbClr", val=shape.color)
        return
    _sub(nv, "p:cNvSpPr", **({"txBox": "1"} if isinstance(shape, PptxText) else {}))
    _sub(nv, "p:nvPr")
    geometry = _geometry(sp, shape.rect)
    if isinstance(shape, PptxHighlight):
        color = _sub(_sub(geometry, "a:solidFill"), "a:srgbClr", val=shape.color)
        _sub(color, "a:alpha", val=str(shape.opacity * 1000))
    elif shape.fill_color is not None:
        _sub(_sub(geometry, "a:solidFill"), "a:srgbClr", val=shape.fill_color)
    else:
        _sub(geometry, "a:noFill")
    _sub(_sub(geometry, "a:ln"), "a:noFill")
    if isinstance(shape, PptxText):
        body = _sub(sp, "p:txBody")
        _sub(body, "a:bodyPr", wrap="none", lIns="0", rIns="0", tIns="0", bIns="0")
        _sub(body, "a:lstStyle")
        for line in shape.text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            paragraph = _sub(body, "a:p")
            if shape.line_spacing_pt is not None:
                spacing = _sub(_sub(paragraph, "a:pPr"), "a:lnSpc")
                _sub(spacing, "a:spcPts", val=str(round(shape.line_spacing_pt * 100)))
            run = _sub(paragraph, "a:r")
            style = _sub(run, "a:rPr", lang=shape.language, sz=str(round(shape.font_pt * 100)))
            _sub(_sub(style, "a:solidFill"), "a:srgbClr", val="202020")
            _sub(style, "a:latin", typeface="Arial")
            _sub(run, "a:t").text = line


def _theme() -> ET.Element:
    theme = _root("a:theme", name="Geoworkbench")
    elements = _sub(theme, "a:themeElements")
    colors = _sub(elements, "a:clrScheme", name="Geoworkbench")
    for name, value in (
        ("dk1", "000000"), ("lt1", "FFFFFF"), ("dk2", "202020"), ("lt2", "F4F4F4"),
        ("accent1", "396C98"), ("accent2", "B54A41"), ("accent3", "50855B"),
        ("accent4", "7463A1"), ("accent5", "2F8298"), ("accent6", "C38B3C"),
        ("hlink", "165EA5"), ("folHlink", "745398"),
    ):
        _sub(_sub(colors, f"a:{name}"), "a:srgbClr", val=value)
    fonts = _sub(elements, "a:fontScheme", name="Arial")
    for tag in ("majorFont", "minorFont"):
        font = _sub(fonts, f"a:{tag}")
        _sub(font, "a:latin", typeface="Arial")
        _sub(font, "a:ea", typeface="")
        _sub(font, "a:cs", typeface="")
    styles = _sub(elements, "a:fmtScheme", name="Geoworkbench")
    fills = _sub(styles, "a:fillStyleLst")
    for _ in range(3):
        _sub(_sub(fills, "a:solidFill"), "a:schemeClr", val="phClr")
    lines = _sub(styles, "a:lnStyleLst")
    for width in (9525, 25400, 38100):
        line = _sub(lines, "a:ln", w=str(width))
        _sub(_sub(line, "a:solidFill"), "a:schemeClr", val="phClr")
    effects = _sub(styles, "a:effectStyleLst")
    for _ in range(3):
        _sub(_sub(effects, "a:effectStyle"), "a:effectLst")
    background = _sub(styles, "a:bgFillStyleLst")
    for _ in range(3):
        _sub(_sub(background, "a:solidFill"), "a:schemeClr", val="phClr")
    return theme


def _validate(slides: tuple[PptxSlide, ...], png: bytes | None) -> None:
    if not slides or len(slides) > 2**31 - 256:
        raise ValueError("Invalid slide count")
    uses_picture = False
    for slide in slides:
        names: set[str] = set()
        for shape in slide.shapes:
            if not shape.name or shape.name in names or docx_xml_safe_text(shape.name) != shape.name:
                raise ValueError("Invalid or duplicate shape name")
            names.add(shape.name)
            if isinstance(shape, PptxDepthLine):
                if not (0 <= shape.left < shape.right <= _WIDTH and 0 <= shape.depth_y <= _HEIGHT):
                    raise ValueError("Depth line outside slide")
                if round((shape.right - shape.left) * _EMU) <= 0:
                    raise ValueError("Depth line too small")
            else:
                rect = shape.rect
                if not (0 <= rect.left < rect.right <= _WIDTH and 0 <= rect.top < rect.bottom <= _HEIGHT):
                    raise ValueError("Shape outside slide")
                if min(round(rect.width * _EMU), round(rect.height * _EMU)) <= 0:
                    raise ValueError("Shape too small")
            if isinstance(shape, PptxPicture):
                uses_picture = True
                continue
            if shape.jump_to is not None and (
                type(shape.jump_to) is not int or not 0 <= shape.jump_to < len(slides)
            ):
                raise ValueError("Invalid internal slide target")
            if isinstance(shape, PptxText):
                if (docx_xml_safe_text(shape.text) != shape.text
                        or not isfinite(shape.font_pt) or not 1 <= shape.font_pt <= 400
                        or shape.language not in ("ru-RU", "kk-KZ", "en-US")):
                    raise ValueError("Invalid text properties")
                if shape.fill_color is not None and (
                    len(shape.fill_color) != 6 or any(c not in "0123456789abcdefABCDEF" for c in shape.fill_color)
                ):
                    raise ValueError("Invalid text fill color")
                if shape.line_spacing_pt is not None and (
                    not isfinite(shape.line_spacing_pt) or not shape.font_pt <= shape.line_spacing_pt <= 400
                ):
                    raise ValueError("Invalid text line spacing")
            else:
                if len(shape.color) != 6 or any(c not in "0123456789abcdefABCDEF" for c in shape.color):
                    raise ValueError("Invalid highlight color")
                if isinstance(shape, PptxHighlight) and (
                    type(shape.opacity) is not int or not 0 <= shape.opacity <= 100
                ):
                    raise ValueError("Invalid highlight opacity")
    if uses_picture != (png is not None):
        raise ValueError("Picture requires exactly one shared PNG")
    if png is not None:
        # The capture layer already decodes the PNG; here reject a wrong media type
        # or truncated header without decoding a second time.
        if len(png) < 33 or png[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
            raise ValueError("Invalid PNG header")
        if not all(unpack(">II", png[16:24])):
            raise ValueError("Invalid PNG size")


def render_presentation_pptx_package(slides: tuple[PptxSlide, ...], png: bytes | None = None) -> bytes:
    """Write a 16:9 PPTX with native text, highlights and internal slide links.

    The caller must supply an already decoded/verified full chart PNG and
    precomputed slide geometry and text layout. No external link is emitted.
    """
    _validate(slides, png)
    parts: dict[str, ET.Element] = {}
    types = ET.Element("Types", {"xmlns": _CT})
    _sub(types, "Default", Extension="rels", ContentType="application/vnd.openxmlformats-package.relationships+xml")
    _sub(types, "Default", Extension="xml", ContentType="application/xml")
    if png is not None:
        _sub(types, "Default", Extension="png", ContentType="image/png")

    def add(path: str, kind: str, root: ET.Element) -> None:
        parts[path] = root
        mime = "application/vnd.openxmlformats-officedocument.theme+xml" if kind == "theme" else f"{_MIME}{kind}+xml"
        _sub(types, "Override", PartName=f"/{path}", ContentType=mime)

    parts["_rels/.rels"] = _rels([("rId1", "officeDocument", "ppt/presentation.xml")])
    presentation = _root("p:presentation")
    _sub(_sub(presentation, "p:sldMasterIdLst"), "p:sldMasterId", id="2147483648", **{"r:id": "rId1"})
    ids = _sub(presentation, "p:sldIdLst")
    pres_rels = [("rId1", "slideMaster", "slideMasters/slideMaster1.xml")]
    for i in range(len(slides)):
        rid = f"rId{i + 2}"
        _sub(ids, "p:sldId", id=str(256 + i), **{"r:id": rid})
        pres_rels.append((rid, "slide", f"slides/slide{i + 1}.xml"))
    _sub(presentation, "p:sldSz", cx=str(_WIDTH * _EMU), cy=str(_HEIGHT * _EMU), type="screen16x9")
    _sub(presentation, "p:notesSz", cx="6858000", cy="9144000")
    add("ppt/presentation.xml", "presentation.main", presentation)
    parts["ppt/_rels/presentation.xml.rels"] = _rels(pres_rels)

    master = _root("p:sldMaster")
    _group(master)
    _sub(master, "p:clrMap", bg1="lt1", tx1="dk1", bg2="lt2", tx2="dk2",
         accent1="accent1", accent2="accent2", accent3="accent3", accent4="accent4",
         accent5="accent5", accent6="accent6", hlink="hlink", folHlink="folHlink")
    _sub(_sub(master, "p:sldLayoutIdLst"), "p:sldLayoutId", id="2147483649", **{"r:id": "rId1"})
    add("ppt/slideMasters/slideMaster1.xml", "slideMaster", master)
    parts["ppt/slideMasters/_rels/slideMaster1.xml.rels"] = _rels([
        ("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"),
        ("rId2", "theme", "../theme/theme1.xml"),
    ])
    layout = _root("p:sldLayout", type="blank", preserve="1")
    _group(layout)
    _sub(_sub(layout, "p:clrMapOvr"), "a:masterClrMapping")
    add("ppt/slideLayouts/slideLayout1.xml", "slideLayout", layout)
    parts["ppt/slideLayouts/_rels/slideLayout1.xml.rels"] = _rels([
        ("rId1", "slideMaster", "../slideMasters/slideMaster1.xml"),
    ])
    add("ppt/theme/theme1.xml", "theme", _theme())

    for i, slide in enumerate(slides, 1):
        root = _root("p:sld")
        tree = _group(root)
        relations = [("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml")]
        for number, shape in enumerate(slide.shapes, 2):
            _shape(tree, shape, number, relations)
        _sub(_sub(root, "p:clrMapOvr"), "a:masterClrMapping")
        add(f"ppt/slides/slide{i}.xml", "slide", root)
        parts[f"ppt/slides/_rels/slide{i}.xml.rels"] = _rels(relations)
    parts["[Content_Types].xml"] = types
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for path, root in parts.items():
            archive.writestr(ZipInfo(path), ET.tostring(root, encoding="utf-8", xml_declaration=True), ZIP_DEFLATED)
        if png is not None:
            archive.writestr(ZipInfo("ppt/media/chart.png"), png, ZIP_DEFLATED)
    return output.getvalue()
