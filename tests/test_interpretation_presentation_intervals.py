"""Review catalog preserves original report interval semantics and selection."""
from dataclasses import FrozenInstanceError, replace

import numpy as np
import pytest

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation import (
    build_hydrocarbon_interpretation_report,
)
from geoworkbench.services.hydrocarbon_interpretation_legacy import (
    HydrocarbonCandidateInterval, ManualInterpretationInterval,
)
from geoworkbench.services.interpretation_presentation_intervals import (
    build_presentation_interval_catalog, select_presentation_intervals,
)


def _report():
    dataset = Dataset("dataset", "GTI", DatasetKind.GTI, DepthDomain.MD,
                      np.arange(90., 121.))
    session = ProjectSession()
    session.add_dataset(dataset, "Well")
    base = build_hydrocarbon_interpretation_report(session)
    candidate = HydrocarbonCandidateInterval(
        top_depth=99.125, bottom_depth=101.25, sample_count=3,
        anomaly_strength="strong", primary_mnemonic="TG",
        max_robust_z=5.125, max_primary_value=20.0,
        fluid_hypothesis="probable_gas", interval_wetness=None,
        background_wetness=None, wetness_robust_z=None, interval_balance=None,
        interval_character=None, pixler_assessment=None, lba_assessments=(),
        gas_lba_correlation="", metrics=(("TG", 20.0),), evidence=("candidate evidence",),
    )
    manual = ManualInterpretationInterval(
        "Interpretation", 99.125, 101.25, "reservoir", "Author label", "Author comment",
    )
    return replace(
        base,
        candidates=(replace(candidate, top_depth=91., bottom_depth=93.), candidate, candidate),
        manual_intervals=(manual,),
        suppressed_candidates=(replace(candidate, fluid_hypothesis="heavy_or_residual_oil"),),
    )


def _catalog(report=None, depth_range=DepthInterval(100., 110.)):
    return build_presentation_interval_catalog(_report() if report is None else report,
                                               depth_range)


def test_original_bounds_source_status_and_ids_are_preserved_without_recalculation():
    report = _report()
    catalog = _catalog(report)
    assert catalog.dataset_id == report.dataset_id
    assert catalog.depth_axis_id == report.depth_axis_id
    assert catalog.depth_unit == report.depth_unit
    assert catalog.report_generated_at == report.generated_at
    assert [row.object_id for row in catalog.intervals] == [
        "candidate:1", "candidate:2", "manual:0",
    ]
    candidate, duplicate, manual = catalog.intervals
    assert candidate.source == duplicate.source == "method_candidate"
    assert candidate.top_depth == manual.top_depth == 99.125
    assert candidate.bottom_depth == manual.bottom_depth == 101.25
    assert candidate.fluid_hypothesis == "probable_gas"
    assert candidate.phase.value == "gas"
    assert candidate.sample_count == 3
    assert candidate.max_robust_z == 5.125
    assert candidate.primary_mnemonic == "TG"
    assert manual.source == "authored_interval"
    assert manual.label == "Author label"
    assert manual.comment == "Author comment"
    assert manual.interval_type == "reservoir"
    assert manual.interpretation_name == "Interpretation"
    assert manual.phase is None
    assert manual.sample_count is None
    assert manual.max_robust_z is None
    assert manual.fluid_hypothesis is None
    assert report.candidates[1].top_depth == 99.125
    assert report.suppressed_candidates[0].fluid_hypothesis == "heavy_or_residual_oil"
    with pytest.raises(FrozenInstanceError):
        candidate.label = "Changed"


def test_catalog_ids_are_stable_across_visible_ranges_for_same_report():
    report = _report()
    full = _catalog(report, DepthInterval(90., 120.))
    subset = _catalog(report)
    assert full.intervals[1:] == subset.intervals


def test_explicit_selection_order_and_empty_selection():
    catalog = _catalog()
    selected = select_presentation_intervals(catalog, ("manual:0", "candidate:2"))
    assert selected == (catalog.intervals[2], catalog.intervals[1])
    assert select_presentation_intervals(catalog, ()) == ()


@pytest.mark.parametrize("ids", (
    ("candidate:0",), ("candidate:1", "candidate:1"), ("manual:5",),
    ("suppressed:0",), ("",), ["candidate:1"],
))
def test_unavailable_or_invalid_selection_rejected(ids):
    with pytest.raises(ValueError):
        select_presentation_intervals(_catalog(), ids)


@pytest.mark.parametrize("score", (float("nan"), float("inf"), -float("inf")))
def test_missing_anomaly_score_is_not_invented(score):
    report = _report()
    report = replace(report, candidates=(replace(report.candidates[1], max_robust_z=score),))
    assert _catalog(report).intervals[0].max_robust_z is None


@pytest.mark.parametrize("bounds", ((101., 100.), (float("nan"), 101.), (True, 101.)))
def test_invalid_candidate_bounds_are_rejected(bounds):
    report = _report()
    candidate = replace(report.candidates[1], top_depth=bounds[0], bottom_depth=bounds[1])
    with pytest.raises(ValueError):
        _catalog(replace(report, candidates=(candidate,)))


def test_thin_and_zero_thickness_intervals_are_not_expanded():
    report = _report()
    candidate = report.candidates[1]
    report = replace(report, candidates=(
        replace(candidate, top_depth=101., bottom_depth=101.),
        replace(candidate, top_depth=102., bottom_depth=102.000001),
    ), manual_intervals=())
    first, second = _catalog(report).intervals
    assert first.top_depth == first.bottom_depth == 101.
    assert second.bottom_depth == 102.000001


@pytest.mark.parametrize("changes", (
    {"report_profile": "opus"}, {"depth_axis_id": None}, {"depth_unit": ""},
    {"analysis_depth_interval": DepthInterval(101., 110.)},
))
def test_unsupported_or_mismatched_report_context_is_rejected(changes):
    with pytest.raises(ValueError):
        _catalog(replace(_report(), **changes))


def test_empty_report_contains_no_synthetic_intervals():
    report = replace(_report(), candidates=(), manual_intervals=())
    assert _catalog(report).intervals == ()


def test_shifted_axis_and_nonmetre_units_are_preserved_not_converted():
    report = replace(_report(), depth_axis_id="shifted-md", depth_unit="ft")
    result = _catalog(report)
    assert result.depth_axis_id == "shifted-md"
    assert result.depth_unit == "ft"
    assert result.intervals[0].top_depth == 99.125
