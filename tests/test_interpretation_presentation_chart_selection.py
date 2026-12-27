"""Selected candidates and approved range must survive the ordinary chart renderer."""
from dataclasses import replace

import pytest

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.gas_context_events import GasContextEvent, GasContextEventType
from geoworkbench.printing.hydrocarbon_interpretation_chart import (
    hydrocarbon_interpretation_chart_data_uri,
)
from geoworkbench.services.interpretation_presentation_candidate_source import (
    build_presentation_candidate_report,
)
from geoworkbench.services.interpretation_presentation_content import (
    confirm_presentation_content,
    prepare_presentation_content_review,
)
from geoworkbench.services.localization import AppLanguage
from test_hydrocarbon_interpretation import _session


def _context(target="pptx", selected=("candidate:1",)):
    session = _session()
    dataset = session.current_dataset
    assert dataset is not None
    dataset.curves["C1_NORM"].values[70:73] = (85., 120., 95.)
    source = build_presentation_candidate_report(
        session, threshold=3., depth_interval=DepthInterval(1010., 1090.),
    )
    report = source.report
    assert len(report.candidates) == 2
    review = prepare_presentation_content_review(
        session, report, target=target, depth_range=DepthInterval(1030., 1080.),
        language="en", interval_ids=selected, annotation_ids=(), candidate_report=source,
    )
    approval = confirm_presentation_content(session, report, review)
    return session, dataset, source, approval


def _projection(session, source, approval, **kwargs):
    from geoworkbench.services.interpretation_presentation_chart_selection import (
        prepare_presentation_chart_report,
    )

    options = dict(active_confirmation=approval, target=approval.review.data.target,
                   report_source=source)
    options.update(kwargs)
    return prepare_presentation_chart_report(session, source.report, approval, **options)


@pytest.mark.parametrize("target", ("pptx", "interactive_pdf"))
@pytest.mark.parametrize("selected", ((), ("candidate:1",), ("candidate:1", "candidate:0")))
def test_chart_projection_keeps_only_selected_candidates_and_exact_range(target, selected):
    session, _, source, approval = _context(target, selected)
    original = source.report
    projected = _projection(session, source, approval)
    assert projected.analysis_depth_interval == DepthInterval(1030., 1080.)
    assert projected.candidates == tuple(
        original.candidates[int(item.split(":")[1])] for item in selected
    )
    assert projected.manual_intervals == projected.suppressed_candidates == ()
    assert projected.gas_context_events == projected.gas_context_audit == ()
    assert len(original.candidates) == 2
    assert original.analysis_depth_interval == DepthInterval(1010., 1090.)
    assert original.manual_intervals


@pytest.mark.parametrize("language", tuple(AppLanguage))
def test_chart_projection_excludes_unselected_candidate_from_real_png(qapp, language):
    session, dataset, source, approval = _context()
    original = source.report
    projected = _projection(session, source, approval)
    # Reference: the existing renderer draws the report's candidate overlays.
    # A selected projection must not show the other candidate or its legend.
    expected = hydrocarbon_interpretation_chart_data_uri(
        replace(original, candidates=(original.candidates[1],),
                analysis_depth_interval=DepthInterval(1030., 1080.)),
        dataset, language,
    )
    actual = hydrocarbon_interpretation_chart_data_uri(projected, dataset, language)
    excluded = hydrocarbon_interpretation_chart_data_uri(
        replace(projected, candidates=original.candidates), dataset, language,
    )
    assert actual.startswith("data:image/png;base64,")
    assert actual == expected
    assert actual != excluded
    # A range argument does not override a scoped report's analysis range.
    assert actual != hydrocarbon_interpretation_chart_data_uri(
        replace(projected, analysis_depth_interval=original.analysis_depth_interval),
        dataset, language,
    )


@pytest.mark.parametrize("selected", ((), ("candidate:1",)))
def test_chart_projection_requires_real_report_source_even_when_empty(selected):
    session, _, source, approval = _context(selected=selected)
    with pytest.raises(ValueError, match="requires a report built with its source"):
        _projection(session, source, approval, report_source=None)


def test_chart_projection_rejects_revoked_wrong_target_and_changed_source():
    session, dataset, source, approval = _context(selected=())
    with pytest.raises(ValueError, match="not active"):
        _projection(session, source, approval, active_confirmation=None)
    with pytest.raises(ValueError, match="different output target"):
        _projection(session, source, approval, target="interactive_pdf")
    other = build_presentation_candidate_report(session, threshold=3.)
    with pytest.raises(ValueError, match="requires a report built with its source"):
        _projection(session, source, approval, report_source=other)
    dataset.curves["C1_NORM"].values[40:43] = 1.
    with pytest.raises(ValueError, match="gas candidate changed"):
        _projection(session, source, approval)


@pytest.mark.parametrize("target", ("pptx", "interactive_pdf"))
def test_chart_projection_rejects_stale_report_before_empty_review(target):
    session, dataset, source, _ = _context(target, selected=())
    # The object-only review allows an empty choice, but a chart will
    # consume the report and underlying curves even without any cards.
    dataset.curves["C1_NORM"].values[40:43] = 1.
    review = prepare_presentation_content_review(
        session, source.report, target=target, depth_range=DepthInterval(1030., 1080.),
        language="en", interval_ids=(), annotation_ids=(),
    )
    approval = confirm_presentation_content(session, source.report, review)
    with pytest.raises(ValueError, match="gas candidate changed"):
        _projection(session, source, approval)



def test_chart_projection_refuses_to_hide_unreviewed_gas_context():
    session = _session()
    dataset, well = session.current_dataset, session.current_well
    assert dataset is not None and well is not None
    well.gas_context_events.append(GasContextEvent(
        "connection", GasContextEventType.CONNECTION_GAS, 1039., 1043.,
        depth_domain=dataset.depth_domain,
    ))
    source = build_presentation_candidate_report(session, threshold=3.)
    assert source.report.suppressed_candidates
    assert source.report.gas_context_events
    review = prepare_presentation_content_review(
        session, source.report, target="pptx", depth_range=DepthInterval(1030., 1080.),
        language="en", interval_ids=(), annotation_ids=(),
    )
    approval = confirm_presentation_content(session, source.report, review)
    with pytest.raises(ValueError, match="gas context requires separate review"):
        _projection(session, source, approval)


@pytest.mark.parametrize("target", ("pptx", "interactive_pdf"))
@pytest.mark.parametrize("ids, annotations", (
    (("manual:0",), ()), ((), ("point",)), (("manual:0",), ("span", "symbol")),
))
def test_chart_projection_requires_active_legacy_axis_consent(target, ids, annotations):
    from geoworkbench.services.interpretation_presentation_legacy_alignment import (
        confirm_presentation_legacy_alignment, prepare_presentation_legacy_alignment,
    )
    from test_interpretation_presentation_content import _context as legacy_context

    session, _, _ = legacy_context()
    scope = DepthInterval(100., 105.)
    source = build_presentation_candidate_report(session, depth_interval=scope)
    report = source.report
    review = prepare_presentation_content_review(
        session, report, target=target, depth_range=scope, language="en",
        interval_ids=ids, annotation_ids=annotations, candidate_report=source,
    )
    content = confirm_presentation_content(session, report, review)
    with pytest.raises(ValueError, match="Active legacy alignment confirmation"):
        _projection(session, source, content)
    alignment_review = prepare_presentation_legacy_alignment(
        session, report, content, active_content=content, target=target,
    )
    consent = confirm_presentation_legacy_alignment(
        session, report, alignment_review, active_content=content, target=target,
        accepted_object_ids=tuple(row.object_id for row in alignment_review.data.rows),
    )
    projected = _projection(session, source, content, legacy_alignment=consent,
                            active_legacy_alignment=consent)
    assert projected.analysis_depth_interval == scope
    assert projected.manual_intervals == ()
    assert not session.dirty
    with pytest.raises(ValueError, match="Active legacy alignment confirmation"):
        _projection(session, source, content, legacy_alignment=consent,
                    active_legacy_alignment=None)
    renewed = confirm_presentation_content(session, report, review)
    with pytest.raises(ValueError, match="Active legacy alignment confirmation"):
        _projection(session, source, renewed, legacy_alignment=consent,
                    active_legacy_alignment=consent)
