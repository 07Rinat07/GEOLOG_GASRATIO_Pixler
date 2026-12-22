"""Use the real report builder to check inputs that predate review."""
from dataclasses import replace

import pytest

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.models import CuttingsSample
from geoworkbench.services import interpretation_presentation_candidate_source as candidate_source
from geoworkbench.services.hydrocarbon_interpretation import build_hydrocarbon_interpretation_report
from geoworkbench.services.interpretation_presentation_content import (
    confirm_presentation_content,
    prepare_presentation_content_review,
    verified_presentation_content_handoff,
)
from test_hydrocarbon_interpretation import _session


def _review(session, report, target, interval_ids=("candidate:0",), source=None):
    return prepare_presentation_content_review(
        session, report, target=target, depth_range=DepthInterval(1000., 1099.),
        language="en", interval_ids=interval_ids, annotation_ids=(), candidate_report=source,
    )


@pytest.mark.parametrize("target", ("pptx", "interactive_pdf"))
def test_stale_gas_candidate_rejected_before_capture(target):
    session = _session()
    source = candidate_source.build_presentation_candidate_report(session, threshold=3.)
    report = source.report
    assert len(report.candidates) == 1
    session.current_dataset.curves["C1_NORM"].values[40:43] = 1.
    assert build_hydrocarbon_interpretation_report(session, threshold=3.).candidates == ()
    with pytest.raises(ValueError, match="gas candidate changed"):
        _review(session, report, target, source=source)
    assert _review(session, report, target, interval_ids=()).data.objects == ()


@pytest.mark.parametrize("target", ("pptx", "interactive_pdf"))
def test_fresh_gas_candidate_can_be_confirmed_and_only_with_its_report(target):
    session = _session()
    source = candidate_source.build_presentation_candidate_report(session, threshold=3.)
    for report, proof in ((source.report, None), (replace(source.report), source)):
        with pytest.raises(ValueError, match="requires a report built with its source"):
            _review(session, report, target, source=proof)
    review = _review(session, source.report, target, source=source)
    approval = confirm_presentation_content(session, source.report, review)
    data = verified_presentation_content_handoff(
        session, source.report, approval, active_confirmation=approval, target=target,
    )
    assert data.objects[0].object_id == "candidate:0"
    assert data.objects[0].source == "method_candidate"


@pytest.mark.parametrize("stage", ("prepare", "confirm", "handoff"))
def test_non_curve_lba_change_also_invalidates_candidate(stage):
    session = _session()
    sample = CuttingsSample("lba", 1040., 1042., lba_group=2, lba_intensity=2)
    session.current_well.cuttings.append(sample)
    source = candidate_source.build_presentation_candidate_report(session, threshold=3.)
    if stage != "prepare":
        review = _review(session, source.report, "pptx", source=source)
        if stage == "handoff":
            approval = confirm_presentation_content(session, source.report, review)
    sample.lba_intensity = 3
    with pytest.raises(ValueError, match="gas candidate changed"):
        if stage == "prepare":
            _review(session, source.report, "pptx", source=source)
        elif stage == "confirm":
            confirm_presentation_content(session, source.report, review)
        else:
            verified_presentation_content_handoff(
                session, source.report, approval, active_confirmation=approval, target="pptx",
            )


def test_edit_during_report_build_cannot_be_bound(monkeypatch):
    session = _session()
    builder = candidate_source.build_hydrocarbon_interpretation_report

    def build(*args, **kwargs):
        report = builder(*args, **kwargs)
        session.current_dataset.curves["C1_NORM"].values[40] = 1.
        return report

    monkeypatch.setattr(candidate_source, "build_hydrocarbon_interpretation_report", build)
    with pytest.raises(ValueError, match="gas candidate changed"):
        candidate_source.build_presentation_candidate_report(session, threshold=3.)


def test_scoped_candidate_stays_scoped():
    session = _session()
    scope = DepthInterval(1010., 1080.)
    source = candidate_source.build_presentation_candidate_report(
        session, threshold=3., depth_interval=scope,
    )
    assert source.report.analysis_depth_interval == scope
    review = prepare_presentation_content_review(
        session, source.report, target="pptx", depth_range=scope, language="en",
        interval_ids=("candidate:0",), annotation_ids=(), candidate_report=source,
    )
    assert review.data.depth_range == scope
    assert review.data.objects[0].object_id == "candidate:0"
