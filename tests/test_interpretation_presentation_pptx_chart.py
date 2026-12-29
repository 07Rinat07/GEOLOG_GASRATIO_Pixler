"""Verify the approved chart and editable overlays inside an actual OOXML package."""
from base64 import b64decode
from dataclasses import replace
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest

from geoworkbench.printing.interpretation_presentation_pptx_chart import prepare_presentation_pptx_charts
from geoworkbench.printing.interpretation_presentation_pptx_package import (
    PptxDepthLine, PptxPicture, PptxSlide, render_presentation_pptx_package,
)
from geoworkbench.services.interpretation_presentation_chart_overlays import (
    PresentationChartLayout, layout_presentation_chart,
)
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect
from geoworkbench.services.interpretation_presentation_page_map import PresentationCardPagination
from test_interpretation_presentation_chart_overlays import _point
from test_interpretation_presentation_chart_pages import _build
from test_interpretation_presentation_chart_selection import _context
from test_interpretation_presentation_pptx_package import NS


def _layout():
    session, _, source, approval = _context("pptx", ("candidate:1", "candidate:0"))
    return _build(session, source, approval, (
        PresentationCardPagination("candidate:1", 2), PresentationCardPagination("candidate:0", 1),
    ))


def _transform(node):
    transform = node.find("p:spPr/a:xfrm", NS)
    off, extent = transform
    return tuple(int(off.attrib[key]) / 12700 for key in ("x", "y")) + tuple(
        int(extent.attrib[key]) / 12700 for key in ("cx", "cy")
    )


def _link_target(archive, index, node):
    link = node.find(".//a:hlinkClick", NS)
    if link is None:
        return None
    rels = ET.fromstring(archive.read(f"ppt/slides/_rels/slide{index + 1}.xml.rels"))
    targets = {entry.attrib["Id"]: entry.attrib["Target"] for entry in rels}
    assert link.attrib["action"] == "ppaction://hlinksldjump"
    return targets[link.attrib[f"{{{NS['r']}}}id"]]


def test_actual_selected_chart_and_editable_bands_reopen(qapp):
    layout = _layout()
    charts = prepare_presentation_pptx_charts(layout)
    data = render_presentation_pptx_package(charts.slides, charts.png)
    with ZipFile(BytesIO(data)) as archive:
        assert archive.testzip() is None
        assert [name for name in archive.namelist() if name.startswith("ppt/media/")] == ["ppt/media/chart.png"]
        assert archive.read("ppt/media/chart.png") == b64decode(layout.capture.data_uri.split(",", 1)[1])
        for page in layout.pages:
            index = page.page.index
            root = ET.fromstring(archive.read(f"ppt/slides/slide{index + 1}.xml"))
            if page.chart is None:
                assert not root.findall(".//p:pic", NS)
                assert not root.findall(".//p:sp", NS)
                continue
            pic, = root.findall(".//p:pic", NS)
            box = page.chart.placement.destination
            assert _transform(pic) == pytest.approx((box.left, box.top, box.width, box.height), abs=1/12700)
            bands = [overlay for overlay in page.chart.overlays if overlay.band is not None]
            for overlay, shape in zip(bands, root.findall(".//p:sp", NS), strict=True):
                band = overlay.band
                assert _transform(shape) == pytest.approx((band.left, band.top, band.width, band.height), abs=1/12700)
                entry = next(entry for entry in layout.navigation if entry.object_id == overlay.object_id)
                target = f"slide{entry.first_card_index + 1}.xml" if page.page.kind == "overview" else None
                assert _link_target(archive, index, shape) == target
    assert charts.slides[3] == charts.slides[4]


def test_point_and_invisible_object_keep_separate_navigation(qapp):
    layout = _layout()
    g = layout.capture.geometry
    depth = (g.top_depth + g.bottom_depth) / 2
    point = _point("candidate:1", depth)
    invisible = _point("candidate:0", g.top_depth - 1)
    capture = replace(layout.capture, objects=(point, invisible))
    pages = []
    for item in layout.pages:
        if item.chart is None:
            pages.append(item)
            continue
        rendered = layout_presentation_chart(capture, item.chart.placement.destination)
        overlays = tuple(o for o in rendered.overlays if o.object_id in item.page.object_ids)
        pages.append(replace(item, chart=PresentationChartLayout(rendered.placement, overlays)))
    # The invisible selected point still owns its own overview/card pages.
    charts = prepare_presentation_pptx_charts(replace(layout, capture=capture, pages=tuple(pages)))
    picture, point_shape = charts.slides[1].shapes
    assert isinstance(picture, PptxPicture)
    assert isinstance(point_shape, PptxDepthLine)
    assert point_shape.jump_to == 3
    assert charts.slides[2].shapes == (PptxPicture("chart", pages[2].chart.placement.destination),)
    assert isinstance(charts.slides[3].shapes[1], PptxDepthLine)
    assert charts.slides[3].shapes[1].jump_to is None
    data = render_presentation_pptx_package(charts.slides, charts.png)
    with ZipFile(BytesIO(data)) as archive:
        root = ET.fromstring(archive.read("ppt/slides/slide2.xml"))
        line, = root.findall(".//p:cxnSp", NS)
        assert line.find("p:spPr/a:prstGeom", NS).attrib["prst"] == "line"
        assert _transform(line) == pytest.approx(
            (point_shape.left, point_shape.depth_y, point_shape.right - point_shape.left, 0),
            abs=1/12700,
        )
        assert _link_target(archive, 1, line) == "slide4.xml"


def test_coincident_points_on_same_overview_keep_distinct_native_links(qapp):
    session, _, source, approval = _context("pptx", ("candidate:1", "candidate:0"))
    layout = _build(session, source, approval, (
        PresentationCardPagination("candidate:1", 1), PresentationCardPagination("candidate:0", 1),
    ), overview_rows_per_page=2)
    g = layout.capture.geometry
    depth = (g.top_depth + g.bottom_depth) / 2
    capture = replace(layout.capture, objects=(_point("candidate:1", depth), _point("candidate:0", depth)))
    pages = []
    for item in layout.pages:
        if item.chart is None:
            pages.append(item)
            continue
        chart = layout_presentation_chart(capture, item.chart.placement.destination)
        pages.append(replace(item, chart=replace(chart, overlays=tuple(
            o for o in chart.overlays if o.object_id in item.page.object_ids
        ))))
    charts = prepare_presentation_pptx_charts(replace(layout, capture=capture, pages=tuple(pages)))
    _, first, second = charts.slides[1].shapes
    assert isinstance(first, PptxDepthLine) and isinstance(second, PptxDepthLine)
    assert (first.left, first.right, first.depth_y) == (second.left, second.right, second.depth_y)
    assert first.name != second.name
    assert (first.jump_to, second.jump_to) == (2, 3)
    with ZipFile(BytesIO(render_presentation_pptx_package(charts.slides, charts.png))) as archive:
        root = ET.fromstring(archive.read("ppt/slides/slide2.xml"))
        lines = root.findall(".//p:cxnSp", NS)
        assert [_link_target(archive, 1, line) for line in lines] == ["slide3.xml", "slide4.xml"]


def test_empty_selection_retains_chart_and_no_links(qapp):
    session, _, source, approval = _context("pptx", ())
    charts = prepare_presentation_pptx_charts(_build(session, source, approval, ()))
    assert len(charts.slides) == 2
    assert not charts.slides[0].shapes
    picture, = charts.slides[1].shapes
    assert isinstance(picture, PptxPicture)


@pytest.mark.parametrize("case", ("wrong_target", "wrong_dimensions", "wrong_order", "wrong_destination",
                                 "missing_chart", "wrong_overlay", "stretched", "outside", "cropped"))
def test_reject_inconsistent_chart_page_map(qapp, case):
    layout = _layout()
    page = layout.pages[1]
    chart = page.chart
    if case == "wrong_target":
        invalid = replace(layout, capture=replace(layout.capture, target="interactive_pdf"))
    elif case == "wrong_dimensions":
        invalid = replace(layout, capture=replace(layout.capture, geometry=replace(
            layout.capture.geometry, image_width=layout.capture.geometry.image_width + 1,
        )))
    elif case == "wrong_order":
        invalid = replace(layout, pages=(layout.pages[0], layout.pages[2], layout.pages[1], *layout.pages[3:]))
    elif case == "wrong_destination":
        invalid = replace(layout, navigation=(replace(layout.navigation[0], first_card_index=4), layout.navigation[1]))
    else:
        if case == "missing_chart":
            chart = None
        elif case == "wrong_overlay":
            chart = replace(chart, overlays=())
        elif case == "stretched":
            chart = replace(chart, placement=replace(chart.placement, destination=PlacementRect(0, 0, 960, 540)))
        elif case == "outside":
            chart = replace(chart, placement=replace(chart.placement, destination=PlacementRect(0, 0, 961, 540)))
        else:
            chart = replace(chart, placement=replace(chart.placement, source=PlacementRect(1, 1, 20, 20)))
        invalid = replace(layout, pages=(layout.pages[0], replace(page, chart=chart), *layout.pages[2:]))
    with pytest.raises(ValueError):
        prepare_presentation_pptx_charts(invalid)


@pytest.mark.parametrize("line", (
    PptxDepthLine("line", 20, 10, 20, "FFFFFF"),
    PptxDepthLine("line", 10, 20, float("nan"), "FFFFFF"),
    PptxDepthLine("line", 10, 20, 20, "bad"),
    PptxDepthLine("line", 10, 20, 20, "FFFFFF", 3),
))
def test_native_line_rejects_invalid_input(line):
    with pytest.raises(ValueError):
        render_presentation_pptx_package((PptxSlide((line,)),))


@pytest.mark.parametrize("change", ("shift", "shorten", "invisible", "fake_line", "wrong_kind"))
def test_reject_in_bounds_geometry_not_from_selected_depth(qapp, change):
    layout = _layout()
    page = layout.pages[1]
    chart = page.chart
    overlay, = chart.overlays
    band = overlay.band
    assert band is not None
    box = chart.placement.destination
    if change == "shift":
        dy = min(box.bottom - band.bottom, band.height / 2)
        if dy <= 0:
            dy = -min(band.top - box.top, band.height / 2)
        assert dy != 0
        altered = replace(overlay, band=PlacementRect(band.left, band.top + dy, band.right, band.bottom + dy))
    elif change == "shorten":
        altered = replace(overlay, band=PlacementRect(band.left, band.top, band.right, (band.top + band.bottom) / 2))
    elif change == "invisible":
        altered = replace(overlay, band=None)
    elif change == "fake_line":
        altered = replace(overlay, band=None, line=((band.left, band.top), (band.right, band.top)))
    else:
        altered = replace(overlay, kind="point")
    assert altered != overlay
    invalid = replace(layout, pages=(layout.pages[0], replace(page, chart=replace(chart, overlays=(altered,))), *layout.pages[2:]))
    with pytest.raises(ValueError):
        prepare_presentation_pptx_charts(invalid)
