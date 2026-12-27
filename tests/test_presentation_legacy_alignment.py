"""Explicit current-axis consent for selected legacy authored coordinates."""
from dataclasses import FrozenInstanceError, replace

import pytest

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.models import DepthDomain, IndexType
from geoworkbench.services.hydrocarbon_interpretation import build_hydrocarbon_interpretation_report
from geoworkbench.services.interpretation_presentation_content import confirm_presentation_content
from geoworkbench.services.interpretation_presentation_legacy_alignment import (
    confirm_presentation_legacy_alignment,
    prepare_presentation_legacy_alignment,
    verified_presentation_legacy_alignment,
)
from test_interpretation_presentation_content import _context, _review


def _approved(target="pptx", domain=DepthDomain.MD, *, manual=True, annotations=("span", "point", "symbol"), language="en"):
    session, dataset, _ = _context()
    dataset.depth_domain = domain
    dataset.active_index.index_type = IndexType(domain.value)
    interval = session.current_well.interpretations["authored"].intervals[0]
    interval.top_depth, interval.bottom_depth = 99., 109.
    scope = DepthInterval(100., 105.)
    report = build_hydrocarbon_interpretation_report(session, depth_interval=scope)
    review = _review(
        session, report, target=target, language=language, depth_range=scope,
        interval_ids=("manual:0",) if manual else (),
        annotation_ids=annotations, point_requests=(),
    )
    content = confirm_presentation_content(session, report, review)
    return session, dataset, report, content, interval


def _prepare(session, report, content):
    return prepare_presentation_legacy_alignment(
        session, report, content, active_content=content, target=content.review.data.target,
    )


def _accept(session, report, content, review, **changes):
    options = dict(active_content=content, target=content.review.data.target,
                   accepted_object_ids=tuple(row.object_id for row in review.data.rows))
    options.update(changes)
    return confirm_presentation_legacy_alignment(session, report, review, **options)


def _verify(session, report, content, approval, **changes):
    options = dict(active_content=content, target=content.review.data.target,
                   confirmation=approval, active_alignment=approval)
    options.update(changes)
    return verified_presentation_legacy_alignment(session, report, content, **options)


@pytest.mark.parametrize("target", ("pptx", "interactive_pdf"))
@pytest.mark.parametrize("domain", (DepthDomain.MD, DepthDomain.TVD, DepthDomain.TVDSS))
@pytest.mark.parametrize("language", ("en", "ru", "kk"))
def test_alignment_uses_original_coordinates_without_conversion(target, domain, language):
    session, dataset, report, content, interval = _approved(target, domain, language=language)
    review = _prepare(session, report, content)
    data = review.data
    assert data.target == target and data.axis_type is IndexType(domain.value)
    assert data.axis_id == dataset.active_index_id
    assert data.depth_unit == "m" and data.historical_axis_known is False
    assert (data.well_id, data.dataset_id) == ("well", "data")
    assert data.depth_range == DepthInterval(100., 105.)
    assert [row.object_id for row in data.rows] == ["manual:0", "annotation:span", "annotation:point", "annotation:symbol"]
    assert [(row.original_top, row.original_bottom) for row in data.rows] == [
        (99., 109.), (99., 102.), (101., 101.), (101., 101.),
    ]
    assert (data.rows[0].record_id, data.rows[0].interpretation_id) == ("interval-1", "authored")
    assert [row.record_id for row in data.rows[1:]] == ["span", "point", "symbol"]
    assert content.review.data.objects[0].top_depth == 100.
    assert (interval.top_depth, interval.bottom_depth) == (99., 109.)
    with pytest.raises(ValueError, match="Active legacy alignment confirmation"):
        _verify(session, report, content, None)
    consent = _accept(session, report, content, review)
    assert _verify(session, report, content, consent) == data
    assert not session.dirty
    with pytest.raises(FrozenInstanceError):
        data.historical_axis_known = True


@pytest.mark.parametrize("accepted", ((), ("manual:0",), ("annotation:point", "manual:0"),
                                       ("manual:0", "annotation:point", "candidate:0"),
                                       ["manual:0", "annotation:point"]))
def test_consent_requires_exact_tuple_of_selected_legacy_ids(accepted):
    session, _, report, content, _ = _approved(annotations=("point",))
    review = _prepare(session, report, content)
    with pytest.raises(ValueError, match="acceptance of every selected object"):
        _accept(session, report, content, review, accepted_object_ids=accepted)


def test_explicit_empty_selection_never_requires_or_accepts_legacy_consent():
    session, _, report, content, _ = _approved(manual=False, annotations=())
    review = _prepare(session, report, content)
    assert review.data.rows == ()
    assert _verify(session, report, content, None) is None
    with pytest.raises(ValueError, match="acceptance of every selected object"):
        _accept(session, report, content, review)
    session2, _, report2, content2, _ = _approved()
    other = _accept(session2, report2, content2, _prepare(session2, report2, content2))
    with pytest.raises(ValueError, match="Unexpected legacy alignment confirmation"):
        _verify(session, report, content, other)


@pytest.mark.parametrize("mutation", ("revoke", "replace", "other_content", "axis", "raw_bound", "annotation"))
def test_old_consent_cannot_authorize_changed_or_revoked_context(mutation):
    session, dataset, report, content, interval = _approved(annotations=("point",))
    review = _prepare(session, report, content)
    approval = _accept(session, report, content, review)
    options = {}
    if mutation == "revoke":
        options["active_alignment"] = None
    elif mutation == "replace":
        options["active_alignment"] = _accept(session, report, content, review)
    elif mutation == "other_content":
        content = confirm_presentation_content(session, report, content.review)
    elif mutation == "axis":
        dataset.active_index.index_type = IndexType.TVD
        dataset.depth_domain = DepthDomain.TVD
    elif mutation == "raw_bound":
        interval.top_depth = 98.
    else:
        composition = session.report_compositions["data"]
        annotations = tuple(replace(a, depth=102.) if a.annotation_id == "point" else a for a in composition.annotations)
        session.report_compositions["data"] = replace(composition, annotations=annotations)
    with pytest.raises(ValueError):
        _verify(session, report, content, approval, **options)


@pytest.mark.parametrize("change", ("historical", "coordinates", "target"))
def test_modified_review_cannot_be_confirmed(change):
    session, _, report, content, _ = _approved()
    review = _prepare(session, report, content)
    if change == "historical":
        review = replace(review, data=replace(review.data, historical_axis_known=True))
    elif change == "coordinates":
        row, *rest = review.data.rows
        review = replace(review, data=replace(review.data, rows=(replace(row, original_top=98.), *rest)))
    else:
        with pytest.raises(ValueError, match="different output target"):
            _accept(session, report, content, review, target="interactive_pdf")
        return
    with pytest.raises(ValueError, match="review changed"):
        _accept(session, report, content, review)


def test_method_candidate_only_needs_no_legacy_alignment(monkeypatch):
    from geoworkbench.services import interpretation_presentation_candidate_source

    session, _, report = _context()
    monkeypatch.setattr(interpretation_presentation_candidate_source,
                        "build_hydrocarbon_interpretation_report", lambda *a, **kw: report)
    review = _review(session, report, interval_ids=("candidate:0",),
                     annotation_ids=(), point_requests=())
    content = confirm_presentation_content(session, report, review)
    assert _prepare(session, report, content).data.rows == ()
    assert _verify(session, report, content, None) is None


def test_changed_raw_interval_after_review_rejected_at_acceptance():
    session, _, report, content, interval = _approved()
    review = _prepare(session, report, content)
    interval.top_depth = 98.
    with pytest.raises(ValueError, match="Reviewed presentation content changed"):
        _accept(session, report, content, review)


def test_annotation_only_alignment_does_not_disclose_intervals():
    session, _, report, content, _ = _approved(manual=False, annotations=("symbol",))
    review = _prepare(session, report, content)
    row, = review.data.rows
    assert row.object_id == "annotation:symbol"
    assert row.interpretation_id is None
    assert _verify(session, report, content, _accept(session, report, content, review)) == review.data
