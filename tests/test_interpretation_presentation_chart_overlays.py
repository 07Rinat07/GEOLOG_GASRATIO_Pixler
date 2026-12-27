"""Both presentation writers share actual plot geometry and selected IDs."""
from dataclasses import replace

import pytest

from geoworkbench.domain.report_annotations import ReportAnnotationAnchor, ReportAnnotationKind
from geoworkbench.services.interpretation_presentation_annotations import PresentationAnnotation
from geoworkbench.services.interpretation_presentation_chart_overlays import layout_presentation_chart
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect
from geoworkbench.services.interpretation_presentation_content import PresentationAnnotationCard
from test_interpretation_presentation_chart_capture import _capture, _review


def _point(identifier, depth):
    return PresentationAnnotationCard(PresentationAnnotation(
        identifier, identifier, ReportAnnotationKind.TEXT, ReportAnnotationAnchor.DEPTH,
        depth, depth, "Point", None,
    ))


@pytest.mark.parametrize("target", ("pptx", "interactive_pdf"))
def test_overlay_uses_real_capture_objects_and_plot(qapp, target):
    session, _, source, approval = _review(target)
    capture = _capture(session, source, approval)
    assert capture.objects == approval.review.data.objects
    g = capture.geometry
    result = layout_presentation_chart(capture, PlacementRect(0, 0, g.image_width, g.image_height))
    assert tuple(o.object_id for o in result.overlays) == tuple(o.object_id for o in capture.objects)
    obj = capture.objects[0]
    overlay = result.overlays[0]
    assert overlay.kind == "interval"
    assert overlay.band is not None
    assert (overlay.band.left, overlay.band.top, overlay.band.right, overlay.band.bottom) == pytest.approx((
        g.plot_left, g.depth_y(max(obj.top_depth, g.top_depth)),
        g.plot_right, g.depth_y(min(obj.bottom_depth, g.bottom_depth)),
    ), abs=1e-10)


def test_clip_geometry_not_ids_and_keep_coincident_points(qapp):
    session, _, source, approval = _review()
    capture = _capture(session, source, approval)
    g = capture.geometry
    mid = (g.top_depth + g.bottom_depth) / 2
    interval = replace(capture.objects[0], top_depth=g.top_depth - 10, bottom_depth=g.bottom_depth + 10)
    capture = replace(capture, objects=(
        interval, _point("point-a", mid), _point("point-b", mid),
        _point("point-hidden", g.bottom_depth), _point("point-outside", g.top_depth - 1),
    ))
    crop = PlacementRect(g.plot_left + 1, g.plot_top, g.plot_right - 1, g.depth_y(mid) + 1)
    result = layout_presentation_chart(capture, PlacementRect(20, 40, 420, 340), crop=crop)
    band, point_a, point_b, hidden, outside = result.overlays
    assert band.band == result.placement.destination
    assert point_a.line == point_b.line
    assert point_a.object_id != point_b.object_id
    assert point_a.line[0][0] == result.placement.destination.left
    assert point_a.line[1][0] == result.placement.destination.right
    assert hidden.line is outside.line is None
    assert hidden.object_id == "point-hidden"
    assert interval.top_depth == g.top_depth - 10


def test_boundary_and_empty_selection(qapp):
    session, _, source, approval = _review()
    capture = _capture(session, source, approval)
    g = capture.geometry
    viewport = PlacementRect(0, 0, 960, 540)
    result = layout_presentation_chart(replace(capture, objects=()), viewport)
    assert not result.overlays
    top = _point("top", g.top_depth)
    bottom = _point("bottom", g.bottom_depth)
    touching = replace(capture.objects[0], top_depth=g.top_depth - 10, bottom_depth=g.top_depth)
    single_depth = replace(capture.objects[0], object_id="single", top_depth=g.top_depth, bottom_depth=g.top_depth)
    result = layout_presentation_chart(replace(capture, objects=(top, bottom, touching, single_depth)), viewport)
    assert result.overlays[0].line[0][1] == result.placement.map_point(g.plot_left, g.plot_top)[1]
    assert result.overlays[1].line[0][1] == result.placement.map_point(g.plot_left, g.plot_bottom)[1]
    assert result.overlays[2].band is None
    assert result.overlays[3].kind == "interval"
    assert result.overlays[3].line == result.overlays[0].line


def test_invalid_depth_and_duplicate_id_fail(qapp):
    session, _, source, approval = _review()
    capture = _capture(session, source, approval)
    viewport = PlacementRect(0, 0, 960, 540)
    with pytest.raises(ValueError, match="duplicate"):
        layout_presentation_chart(replace(capture, objects=capture.objects * 2), viewport)
    bad = _point("invalid", float("nan"))
    with pytest.raises(ValueError, match="depth"):
        layout_presentation_chart(replace(capture, objects=(bad,)), viewport)
