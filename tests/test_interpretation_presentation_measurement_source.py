"""Exact measurement freshness for both future presentation writers."""
from dataclasses import replace

import numpy as np
import pytest

from geoworkbench.domain.models import (
    CalculationState, CurveData, CurveMetadata, Dataset, DatasetKind,
    DepthDomain, Project, Well,
)
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation import (
    build_hydrocarbon_interpretation_report,
)
from geoworkbench.services.interpretation_presentation_source import (
    PresentationSourceChanged,
    capture_presentation_measurement_source,
    validate_presentation_measurement_source,
)


def _session(*, curves=True):
    dataset = Dataset("dataset-a", "GTI", DatasetKind.GTI, DepthDomain.MD,
                      np.array([100., 101., 102., 103.]))
    if curves:
        for key, unit, values in (
            ("TG", "%", [0., 1., np.nan, 3.]),
            ("GR", "API", [10., 20., 30., 40.]),
        ):
            dataset.curves[key] = CurveData(
                CurveMetadata(key, key, key, unit, key, dataset.dataset_id),
                np.array(values, dtype=np.float64),
            )
    well = Well("well-a", "Well A", {dataset.dataset_id: dataset})
    session = ProjectSession(Project("project-a", "Project", wells={well.well_id: well}),
                             well.well_id, dataset.dataset_id)
    return session, dataset


def test_capture_preserves_manifest_and_source_arrays_including_missing_values():
    session, dataset = _session()
    report = build_hydrocarbon_interpretation_report(session)
    originals = {key: (curve.values, curve.values.copy()) for key, curve in dataset.curves.items()}
    source = capture_presentation_measurement_source(session, report)
    assert source.curve_keys == ("TG", "GR")
    assert source.depth.axis_id == dataset.active_index_id
    validate_presentation_measurement_source(session, report, source)
    for key, (array, original) in originals.items():
        assert dataset.curves[key].values is array
        np.testing.assert_array_equal(array, original)


def test_empty_manifest_does_not_invent_measurements():
    session, _ = _session(curves=False)
    report = build_hydrocarbon_interpretation_report(session)
    source = capture_presentation_measurement_source(session, report)
    assert source.curve_keys == ()
    validate_presentation_measurement_source(session, report, source)


@pytest.mark.parametrize("change", (
    "value", "unselected_value", "unit", "metadata", "version", "state",
    "curve_replacement", "array_replacement", "removed", "added", "reordered",
    "signed_zero", "nan_payload", "dtype", "shape", "axis", "report",
))
def test_every_source_change_is_rejected(change):
    session, dataset = _session()
    report = build_hydrocarbon_interpretation_report(session)
    source = capture_presentation_measurement_source(session, report)
    curve = dataset.curves["TG"]
    if change == "value":
        curve.values[1] = 1.5
    elif change == "unselected_value":
        dataset.curves["GR"].values[0] = 99.
    elif change == "unit":
        curve.metadata = replace(curve.metadata, unit="ppm")
    elif change == "metadata":
        curve.metadata = replace(curve.metadata)
    elif change == "version":
        curve.version += 1
    elif change == "state":
        curve.state = CalculationState.STALE
    elif change == "curve_replacement":
        dataset.curves["TG"] = replace(curve)
    elif change == "array_replacement":
        curve.values = curve.values.copy()
    elif change == "removed":
        del dataset.curves["GR"]
    elif change == "added":
        dataset.curves["C1"] = CurveData(
            CurveMetadata("C1", "C1", "C1", "%", "Methane", dataset.dataset_id),
            np.zeros(4),
        )
    elif change == "reordered":
        dataset.curves["TG"] = dataset.curves.pop("TG")
    elif change == "signed_zero":
        curve.values[0] = -0.
    elif change == "nan_payload":
        curve.values.view(np.uint64)[2] = np.uint64(0x7ff8000000000051)
    elif change == "dtype":
        curve.values.dtype = np.int64
    elif change == "shape":
        curve.values.shape = (2, 2)
    elif change == "axis":
        dataset.active_index.values[1] = 101.5
    else:
        report = replace(report)
    with pytest.raises(PresentationSourceChanged):
        validate_presentation_measurement_source(session, report, source)


@pytest.mark.parametrize("values", (
    np.zeros(3), np.zeros((2, 2)), np.array(["a", "b", "c", "d"]),
    np.ones(4, dtype=complex),
))
def test_capture_rejects_invalid_curve_arrays(values):
    session, dataset = _session()
    report = build_hydrocarbon_interpretation_report(session)
    dataset.curves["GR"].values = values
    with pytest.raises(PresentationSourceChanged):
        capture_presentation_measurement_source(session, report)


def test_strided_source_is_checked_without_replacing_or_normalizing_it():
    session, dataset = _session()
    backing = np.arange(8, dtype=np.float64)
    dataset.curves["GR"].values = backing[::2]
    report = build_hydrocarbon_interpretation_report(session)
    source = capture_presentation_measurement_source(session, report)
    assert not dataset.curves["GR"].values.flags.c_contiguous
    validate_presentation_measurement_source(session, report, source)
    backing[2] = 99.
    with pytest.raises(PresentationSourceChanged, match="curve values changed"):
        validate_presentation_measurement_source(session, report, source)
