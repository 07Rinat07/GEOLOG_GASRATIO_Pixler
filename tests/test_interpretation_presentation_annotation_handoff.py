"""Review and publication must use the same explicitly authorized selection."""
from dataclasses import replace

import numpy as np
import pytest

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.models import (
    CurveData, CurveMetadata, Dataset, DatasetKind, DepthDomain, Project, Well,
)
from geoworkbench.domain.report_annotations import (
    ReportAnnotationAnchor, ReportAnnotationKind, ReportAnnotationRecord,
    report_annotation_scope_id,
)
from geoworkbench.domain.report_composition import InterpretationReportComposition
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation import (
    build_hydrocarbon_interpretation_report,
)
from geoworkbench.services.interpretation_presentation_annotation_handoff import (
    confirm_presentation_annotations,
    prepare_presentation_annotation_catalog_review, prepare_presentation_annotation_review,
    validate_presentation_annotation_catalog_review,
    verified_presentation_annotation_handoff,
)


def _context():
    dataset = Dataset("data", "GTI", DatasetKind.GTI, DepthDomain.MD,
                      np.array([100., 101., 102., 103.]))
    dataset.curves["TG"] = CurveData(
        CurveMetadata("TG", "TG", "TG", "%", "Total gas", "data"),
        np.array([0., 1., np.nan, 3.]),
    )
    well = Well("well", "Well A", {"data": dataset})
    session = ProjectSession(Project("project", "Project", wells={"well": well}),
                             "well", "data")
    scope = report_annotation_scope_id("well", "data", "composition")
    note = ReportAnnotationRecord(
        "point", scope, ReportAnnotationKind.CALLOUT, ReportAnnotationAnchor.DEPTH,
        text="Original", depth=101.125, text_i18n={"en": "Reviewed", "ru": "Примечание"},
    )
    interval = ReportAnnotationRecord(
        "interval", scope, ReportAnnotationKind.INTERVAL_HIGHLIGHT,
        ReportAnnotationAnchor.INTERVAL, text="Interval", top_depth=99., bottom_depth=102.,
    )
    session.report_compositions["data"] = InterpretationReportComposition(
        composition_id="composition", annotations=(note, interval),
    )
    return session, build_hydrocarbon_interpretation_report(session)


def _review(session, report, **changes):
    options = dict(target="pptx", depth_range=DepthInterval(100., 103.),
                   language="en", selected_annotation_ids=("interval", "point"))
    options.update(changes)
    return prepare_presentation_annotation_review(session, report, **options)


def _handoff(session, report, approval, **changes):
    options = dict(active_confirmation=approval, target=approval.review.target)
    options.update(changes)
    return verified_presentation_annotation_handoff(session, report, approval, **options)


@pytest.mark.parametrize("target", ("pptx", "interactive_pdf"))
def test_confirmed_projection_preserves_exact_review_and_does_not_mutate_project(target):
    session, report = _context()
    composition = session.report_compositions["data"]
    review = _review(session, report, target=target)
    approval = confirm_presentation_annotations(session, report, review)
    result = _handoff(session, report, approval)
    assert result is review.selection
    assert [row.annotation_id for row in result.objects] == ["interval", "point"]
    assert result.objects[0].top_depth == 99.
    assert result.objects[1].text == "Reviewed"
    assert result.objects[1].top_depth == 101.125
    assert session.report_compositions["data"] is composition
    assert not session.dirty


def test_empty_selection_requires_its_own_confirmation_and_contains_no_notes():
    session, report = _context()
    review = _review(session, report, selected_annotation_ids=())
    approval = confirm_presentation_annotations(session, report, review)
    assert _handoff(session, report, approval).objects == ()


@pytest.mark.parametrize("target", ("pdf", "word", "html", "excel"))
def test_existing_output_targets_are_not_presentation_approvals(target):
    session, report = _context()
    with pytest.raises(ValueError, match="Unsupported"):
        _review(session, report, target=target)


def test_target_mismatch_revocation_and_replacement_fail_closed():
    session, report = _context()
    review = _review(session, report)
    approval = confirm_presentation_annotations(session, report, review)
    with pytest.raises(ValueError, match="different output"):
        _handoff(session, report, approval, target="interactive_pdf")
    with pytest.raises(ValueError, match="not active"):
        _handoff(session, report, approval, active_confirmation=None)
    replacement = confirm_presentation_annotations(session, report, review)
    with pytest.raises(ValueError, match="not active"):
        _handoff(session, report, approval, active_confirmation=replacement)
    assert _handoff(session, report, replacement) is review.selection


@pytest.mark.parametrize("phase", ("before_confirmation", "after_confirmation"))
@pytest.mark.parametrize("change", (
    "text", "translation", "other_language", "depth", "hidden", "nonprinting",
    "removed", "composition", "curve", "axis", "report",
))
def test_review_cannot_authorize_changed_inputs(phase, change):
    session, report = _context()
    review = _review(session, report)
    approval = None
    if phase == "after_confirmation":
        approval = confirm_presentation_annotations(session, report, review)
    composition = session.report_compositions["data"]
    note, interval = composition.annotations
    if change == "translation":
        note.text_i18n["en"] = "Changed"
    elif change == "other_language":
        note.text_i18n["ru"] = "Изменено"
    elif change in ("text", "depth", "hidden", "nonprinting"):
        fields = {
            "text": {"text": "Edited"}, "depth": {"depth": 101.5},
            "hidden": {"visible": False}, "nonprinting": {"print_enabled": False},
        }
        session.report_compositions["data"] = replace(
            composition, annotations=(replace(note, **fields[change]), interval),
        )
    elif change == "removed":
        session.report_compositions["data"] = replace(composition, annotations=(interval,))
    elif change == "composition":
        session.report_compositions["data"] = replace(composition, composition_id="other")
    elif change == "curve":
        session.current_dataset.curves["TG"].values[1] = 2.
    elif change == "axis":
        session.current_dataset.active_index.values[1] = 101.5
    else:
        report = replace(report)
    with pytest.raises(ValueError):
        if approval is None:
            confirm_presentation_annotations(session, report, review)
        else:
            _handoff(session, report, approval)


@pytest.mark.parametrize("bounds", ((99., 103.), (100., 104.), (100., 100.), (100.1, 100.9)))
def test_review_rejects_invalid_or_unsampled_range(bounds):
    session, report = _context()
    with pytest.raises(ValueError):
        _review(session, report, depth_range=DepthInterval(*bounds))


def test_presentation_cannot_expand_report_analysis_interval():
    session, _ = _context()
    report = build_hydrocarbon_interpretation_report(
        session, depth_interval=DepthInterval(101., 103.),
    )
    with pytest.raises(ValueError, match="exceeds"):
        _review(session, report)
    review = _review(session, report, depth_range=DepthInterval(101., 103.))
    approval = confirm_presentation_annotations(session, report, review)
    assert _handoff(session, report, approval).depth_range == DepthInterval(101., 103.)

def test_catalog_is_not_an_approval_and_detects_changes_to_displayed_records():
    session, report = _context()
    catalog = prepare_presentation_annotation_catalog_review(
        session, report, target="interactive_pdf", depth_range=DepthInterval(100., 103.), language="en",
    )
    assert [row.annotation_id for row in catalog.selection.objects] == ["point", "interval"]
    with pytest.raises(ValueError, match="Prepared presentation annotation review"):
        confirm_presentation_annotations(session, report, catalog)
    validate_presentation_annotation_catalog_review(session, report, catalog)
    composition = session.report_compositions["data"]
    note, interval = composition.annotations
    session.report_compositions["data"] = replace(
        composition, annotations=(replace(note, text_i18n={"en": "Reviewed", "ru": "New translation"}), interval),
    )
    with pytest.raises(ValueError, match="annotations changed"):
        validate_presentation_annotation_catalog_review(session, report, catalog)
