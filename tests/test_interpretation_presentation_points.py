"""Exact original rows, not inferred values, for presentation point review."""
from dataclasses import FrozenInstanceError, replace

import numpy as np
import pytest

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.models import (
    CalculationState, CurveData, CurveMetadata, Dataset, DatasetIndex,
    DatasetKind, DepthDomain, IndexRole, IndexType, Project, Well,
)
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation import (
    build_hydrocarbon_interpretation_report,
)
from geoworkbench.services.interpretation_presentation_points import (
    point_measurement_details, presentation_point_curve_choices, review_presentation_point_measurements,
)
from geoworkbench.services.interpretation_presentation_source import (
    PresentationSourceChanged, capture_presentation_measurement_source,
)


def _context(depths=(100., 101., 102., 110.), domain=DepthDomain.MD):
    dataset = Dataset("data", "GTI", DatasetKind.GTI, domain,
                      np.array(depths, dtype=np.float64))
    for key, unit, values in (
        ("TG", "%", [2., 0., np.nan, 5.]),
        ("GR", "API", [20., 35., 40., np.inf]),
    ):
        dataset.curves[key] = CurveData(
            CurveMetadata(key, key, key, unit, key, "data"),
            np.array(values, dtype=np.float64),
        )
    well = Well("well", "Well A", {"data": dataset})
    session = ProjectSession(Project("project", "Project", wells={"well": well}),
                             "well", "data")
    return session, dataset


def _capture(session):
    report = build_hydrocarbon_interpretation_report(session)
    return report, capture_presentation_measurement_source(session, report)


def _review(session, report, source, **changes):
    options = dict(depth_axis_id=source.depth.axis_id,
                   depth_unit=source.depth.depth_unit,
                   requested_depth=101., curve_keys=("GR", "TG"))
    options.update(changes)
    return review_presentation_point_measurements(session, report, source, **options)


def test_exact_row_preserves_source_keys_units_zero_and_order():
    session, dataset = _context()
    original = dataset.curves["TG"].values.copy()
    report, source = _capture(session)
    result = _review(session, report, source)
    assert result.status == "exact_row"
    assert result.requested_depth == result.actual_depth == 101.
    assert result.row_index == 1
    assert result.well_id == "well"
    assert result.dataset_id == "data"
    assert result.axis_id == dataset.active_index_id
    assert result.axis_type is IndexType.MD
    assert [(item.curve_key, item.unit, item.value) for item in result.values] == [
        ("GR", "API", 35.), ("TG", "%", 0.),
    ]
    assert result.values[0].curve_id == "GR"
    assert result.values[0].source_dataset_id == "data"
    assert result.values[0].provenance == "source"
    np.testing.assert_array_equal(dataset.curves["TG"].values, original)
    with pytest.raises(FrozenInstanceError):
        result.values[0].value = 5.


@pytest.mark.parametrize("depth", (99., 100.4, 105., 111.))
def test_no_nearest_row_or_gap_interpolation(depth):
    session, _ = _context()
    report, source = _capture(session)
    result = _review(session, report, source, requested_depth=depth)
    assert result.status == "no_exact_row"
    assert result.actual_depth is None
    assert result.row_index is None
    assert result.values == ()


@pytest.mark.parametrize("depth,missing_key", ((102., "TG"), (110., "GR")))
def test_nonfinite_value_at_exact_row_is_missing_not_zero(depth, missing_key):
    session, _ = _context()
    report, source = _capture(session)
    result = _review(session, report, source, requested_depth=depth)
    assert result.status == "exact_row"
    assert result.actual_depth == depth
    assert next(item.value for item in result.values if item.curve_key == missing_key) is None


def test_duplicate_depth_is_ambiguous_even_if_selected_values_agree():
    session, dataset = _context(depths=(100., 101., 101., 110.))
    dataset.curves["TG"].values[2] = 0.
    report, source = _capture(session)
    result = _review(session, report, source, curve_keys=("TG",))
    assert result.status == "ambiguous_depth"
    assert result.row_index is None
    assert result.values == ()


@pytest.mark.parametrize("domain", (DepthDomain.MD, DepthDomain.TVD, DepthDomain.TVDSS))
def test_descending_axis_preserves_original_row_and_axis_type(domain):
    session, _ = _context(depths=(110., 102., 101., 100.), domain=domain)
    report, source = _capture(session)
    result = _review(session, report, source)
    assert result.axis_type.value == domain.value
    assert result.row_index == 2
    assert result.values[0].value == 40.
    assert result.values[1].value is None


def test_shifted_axis_and_feet_do_not_get_relabelled_as_md_metres():
    session, dataset = _context()
    dataset.add_index(DatasetIndex("shifted", "MD_LAG", IndexType.MD, IndexRole.DEPTH,
                                   "ft", np.array([200., 201., 202., 210.])), make_active=True)
    report, source = _capture(session)
    result = _review(session, report, source, requested_depth=201.)
    assert result.axis_id == "shifted"
    assert result.depth_unit == "ft"
    assert result.actual_depth == 201.
    assert result.row_index == 1


@pytest.mark.parametrize("changes", (
    {"depth_axis_id": "other"}, {"depth_unit": "ft"},
    {"curve_keys": ("TG", "TG")}, {"curve_keys": ("absent",)},
    {"curve_keys": ["TG"]}, {"requested_depth": True},
    {"requested_depth": np.array(101.)}, {"requested_depth": float("nan")},
))
def test_invalid_request_is_rejected(changes):
    session, _ = _context()
    report, source = _capture(session)
    with pytest.raises(ValueError):
        _review(session, report, source, **changes)


@pytest.mark.parametrize("change", ("stale", "frozen", "unit", "foreign"))
def test_unverified_source_is_rejected_before_reading(change):
    session, dataset = _context()
    curve = dataset.curves["GR"]
    if change == "stale":
        curve.state = CalculationState.STALE
    elif change == "frozen":
        curve.state = CalculationState.FROZEN
    elif change == "unit":
        curve.metadata = replace(curve.metadata, unit=None)
    else:
        curve.metadata = replace(curve.metadata, source_dataset_id="other")
    report, source = _capture(session)
    assert [choice.curve_key for choice in presentation_point_curve_choices(session, report, source)] == ["TG"]
    with pytest.raises(ValueError, match="verified source"):
        _review(session, report, source)


def test_source_change_since_capture_is_rejected():
    session, dataset = _context()
    report, source = _capture(session)
    dataset.curves["GR"].values[1] = 999.
    with pytest.raises(PresentationSourceChanged):
        _review(session, report, source)


def test_outside_analysis_interval_rejected():
    session, _ = _context()
    report = build_hydrocarbon_interpretation_report(
        session, depth_interval=DepthInterval(101., 110.),
    )
    source = capture_presentation_measurement_source(session, report)
    with pytest.raises(ValueError, match="outside"):
        _review(session, report, source, requested_depth=100.)


def test_integer_source_reading_retains_precision():
    session, dataset = _context()
    value = 2**53 + 1
    dataset.curves["GR"].values = np.array([0, value, 2, 3], dtype=np.int64)
    report, source = _capture(session)
    result = _review(session, report, source)
    assert type(result.values[0].value) is int
    assert result.values[0].value == value


def test_empty_curve_selection_does_not_read_other_channels():
    session, _ = _context()
    report, source = _capture(session)
    result = _review(session, report, source, curve_keys=())
    assert result.status == "exact_row"
    assert result.values == ()

@pytest.mark.parametrize("domain", (DepthDomain.MD, DepthDomain.TVD, DepthDomain.TVDSS))
def test_point_choice_catalog_preserves_keys_and_reports_ambiguity_without_values(domain):
    session, dataset = _context(depths=(100., 101., 101., 110.), domain=domain)
    old = dataset.curves["GR"]
    dataset.curves["GR-second"] = CurveData(replace(old.metadata, curve_id="second"), old.values.copy())
    report, source = _capture(session)
    choices = presentation_point_curve_choices(session, report, source)
    assert [(choice.curve_key, choice.mnemonic, choice.unit) for choice in choices] == [
        ("TG", "TG", "%"), ("GR", "GR", "API"), ("GR-second", "GR", "API"),
    ]
    result = _review(session, report, source, curve_keys=("GR-second",))
    assert point_measurement_details(result, ("GR-second",), "en") == (
        "Ambiguous depth", "Requested channels (keys): GR-second",
    )
    dataset.curves["GR-second"].values[0] = 100.
    with pytest.raises(PresentationSourceChanged):
        presentation_point_curve_choices(session, report, source)
