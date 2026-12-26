"""Presentation-only preservation of authored bounds outside the scoped report."""
from dataclasses import replace

import pytest

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.services.hydrocarbon_interpretation import build_hydrocarbon_interpretation_report
from geoworkbench.services.interpretation_presentation_content import confirm_presentation_content
from test_interpretation_presentation_content import _context, _review, _handoff


def _scoped(target):
    session, _, _ = _context()
    intervals = session.current_well.interpretations["authored"].intervals
    intervals[0].top_depth = 99.
    intervals[0].bottom_depth = 109.
    depth = DepthInterval(101., 105.)
    report = build_hydrocarbon_interpretation_report(session, depth_interval=depth)
    review = _review(session, report, target=target, depth_range=depth,
                     interval_ids=("manual:0",), annotation_ids=(), point_requests=())
    return session, intervals, report, review


@pytest.mark.parametrize("target", ("pptx", "interactive_pdf"))
@pytest.mark.parametrize("phase", ("confirmation", "handoff"))
@pytest.mark.parametrize("mutation", ("top", "bottom", "id"))
def test_same_clipped_projection_does_not_hide_authored_edit(target, phase, mutation):
    session, intervals, report, review = _scoped(target)
    approval = confirm_presentation_content(session, report, review) if phase == "handoff" else None
    if mutation == "top":
        intervals[0].top_depth = 98.
    elif mutation == "bottom":
        intervals[0].bottom_depth = 110.
    else:
        intervals[0].interval_id = "different-source-id"
    rebuilt = build_hydrocarbon_interpretation_report(session, depth_interval=review.data.depth_range)
    assert rebuilt.manual_intervals == report.manual_intervals
    with pytest.raises(ValueError, match="Reviewed presentation content changed"):
        if phase == "handoff":
            _handoff(session, report, approval)
        else:
            confirm_presentation_content(session, report, review)


@pytest.mark.parametrize("target", ("pptx", "interactive_pdf"))
def test_review_retains_original_bounds_and_scoped_bounds_separately(target):
    session, intervals, report, review = _scoped(target)
    approval = confirm_presentation_content(session, report, review)
    card = _handoff(session, report, approval).objects[0]
    assert (card.top_depth, card.bottom_depth) == (101., 105.)
    assert (card.authored_origin.top_depth, card.authored_origin.bottom_depth) == (99., 109.)
    assert card.authored_origin.interval_id == "interval-1"
    assert card.authored_origin.interpretation_id == "authored"
    assert not hasattr(card.authored_origin, "axis_id")
    assert (intervals[0].top_depth, intervals[0].bottom_depth) == (99., 109.)
    assert not session.dirty


def test_equal_clipped_rows_retain_distinct_original_identity_and_order():
    session, _, _ = _context()
    intervals = session.current_well.interpretations["authored"].intervals
    intervals[0].top_depth, intervals[0].bottom_depth = 99., 109.
    intervals.append(replace(intervals[0], interval_id="second", top_depth=98., bottom_depth=110.))
    depth = DepthInterval(101., 105.)
    report = build_hydrocarbon_interpretation_report(session, depth_interval=depth)
    assert report.manual_intervals[0] == report.manual_intervals[1]
    review = _review(session, report, depth_range=depth, interval_ids=("manual:1", "manual:0"),
                     annotation_ids=(), point_requests=())
    assert [item.authored_origin.interval_id for item in review.data.objects] == ["second", "interval-1"]
    intervals.reverse()
    with pytest.raises(ValueError, match="Reviewed presentation content changed"):
        confirm_presentation_content(session, report, review)


def test_ambiguous_repeated_source_id_refused():
    session, _, _ = _context()
    intervals = session.current_well.interpretations["authored"].intervals
    intervals.append(replace(intervals[0]))
    report = build_hydrocarbon_interpretation_report(session)
    with pytest.raises(ValueError, match="Ambiguous authored presentation interval identity"):
        _review(session, report, interval_ids=("manual:0",), annotation_ids=(), point_requests=())


def test_unselected_origin_does_not_enter_selected_payload():
    session, intervals, report, review = _scoped("pptx")
    # More than one raw interval can intersect the range; a separate report
    # review selects only one and must not disclose the other original bounds.
    intervals.append(replace(intervals[0], interval_id="unselected", top_depth=97., bottom_depth=108.))
    depth = review.data.depth_range
    report = build_hydrocarbon_interpretation_report(session, depth_interval=depth)
    review = _review(session, report, depth_range=depth, interval_ids=("manual:0",),
                     annotation_ids=(), point_requests=())
    approval = confirm_presentation_content(session, report, review)
    intervals[1].top_depth = 96.
    card, = _handoff(session, report, approval).objects
    assert card.authored_origin.interval_id == "interval-1"
    assert card.authored_origin.top_depth == 99.



def test_duplicate_source_id_outside_report_scope_refused():
    session, intervals, report, review = _scoped("pptx")
    intervals.append(replace(intervals[0], top_depth=120., bottom_depth=125.))
    assert build_hydrocarbon_interpretation_report(
        session, depth_interval=review.data.depth_range,
    ).manual_intervals == report.manual_intervals
    with pytest.raises(ValueError, match="Ambiguous authored presentation interval identity"):
        confirm_presentation_content(session, report, review)
