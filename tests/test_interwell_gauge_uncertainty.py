from math import hypot, nextafter, sqrt
from pathlib import Path

import pytest

from geoworkbench.project.interwell_pressure import (
    estimate_interwell_uncertainty,
    load_single_well_pressure,
    load_well_pressures,
)
from geoworkbench.project.pressure_observations import PressureObservationError


_SAMPLES = Path(__file__).resolve().parents[1] / "resources/samples/geomechanics"


@pytest.fixture(scope="module")
def inputs():
    return dict(
        reference=load_single_well_pressure("A", _SAMPLES / "interwell-reference.synthetic.csv"),
        control=load_single_well_pressure("B", _SAMPLES / "interwell-control.synthetic.csv"),
        monitor=load_well_pressures("C", _SAMPLES / "interwell-monitor.synthetic.csv"),
        fluid_density_kg_m3=100,
        pressure_std_kpa=3,
        depth_std_m=0,
        density_std_kg_m3=0,
    )


def test_control_error_only_affects_contrast_without_history(inputs):
    result = estimate_interwell_uncertainty(**(inputs | {"monitor": None}), control_std_kpa=4)
    assert result.comparison.residual_mpa is None
    assert result.model_std_mpa == pytest.approx(0.003)
    assert result.residual_std_mpa == pytest.approx(0.005)


def test_omitted_uncertainties_use_reference_not_control(inputs):
    default = estimate_interwell_uncertainty(**inputs)
    explicit = estimate_interwell_uncertainty(
        **inputs, control_std_kpa=3, monitor_start_std_kpa=3, monitor_end_std_kpa=3
    )
    assert default == explicit
    assert default.model_std_mpa == pytest.approx(sqrt(27) / 1000)
    assert default.residual_std_mpa == pytest.approx(0.006)
    mixed = estimate_interwell_uncertainty(**inputs, control_std_kpa=0, monitor_start_std_kpa=0)
    assert mixed.model_std_mpa == pytest.approx(sqrt(18) / 1000)
    assert mixed.model_std_mpa == mixed.residual_std_mpa


@pytest.mark.parametrize("correlation", [-1, -0.5, 0, 0.5, 1])
def test_correlation_only_changes_variance_of_monitor_difference(inputs, correlation):
    estimate = estimate_interwell_uncertainty(
        **inputs,
        control_std_kpa=4,
        monitor_start_std_kpa=5,
        monitor_end_std_kpa=7,
        monitor_correlation=correlation,
    )
    variance = 3**2 + 5**2 + 7**2 - 2 * correlation * 5 * 7
    assert estimate.model_std_mpa == pytest.approx(sqrt(variance) / 1000)
    assert estimate.residual_std_mpa == pytest.approx(sqrt(variance + 4**2) / 1000)
    assert estimate.comparison == estimate_interwell_uncertainty(**inputs).comparison


def test_large_shared_offset_cancels_and_anticorrelated_offsets_add(inputs):
    args = inputs | {"monitor_start_std_kpa": 1e308, "monitor_end_std_kpa": 1e308}
    shared = estimate_interwell_uncertainty(**args, monitor_correlation=1)
    opposite = estimate_interwell_uncertainty(**args, monitor_correlation=-1)
    assert shared.model_std_mpa == pytest.approx(0.003)
    assert opposite.model_std_mpa == pytest.approx(2e305)


def test_nearly_cancelled_monitor_terms_preserve_precision(inputs):
    correlation = nextafter(1.0, 0.0)
    estimate = estimate_interwell_uncertainty(
        **inputs, monitor_start_std_kpa=1e12, monitor_end_std_kpa=1e12,
        monitor_correlation=correlation,
    )
    expected = hypot(0.003, 1e9 * sqrt(2 * (1 - correlation)))
    assert estimate.model_std_mpa == pytest.approx(expected, rel=1e-14)


def test_one_unspecified_monitor_error_defaults_to_reference(inputs):
    result = estimate_interwell_uncertainty(
        **inputs, monitor_end_std_kpa=7, monitor_correlation=1
    )
    assert result.model_std_mpa == pytest.approx(0.005)


def test_cancelled_only_error_cannot_support_nonzero_budget(inputs):
    with pytest.raises(PressureObservationError, match="неопределённость"):
        estimate_interwell_uncertainty(
            **(inputs | {"pressure_std_kpa": 0}),
            monitor_start_std_kpa=4,
            monitor_end_std_kpa=4,
            monitor_correlation=1,
        )


@pytest.mark.parametrize(
    "field", ["control_std_kpa", "monitor_start_std_kpa", "monitor_end_std_kpa"]
)
@pytest.mark.parametrize("value", [False, -1, "1", float("inf"), float("nan"), 10**400])
def test_bad_individual_error_is_rejected(inputs, field, value):
    with pytest.raises(PressureObservationError, match=field):
        estimate_interwell_uncertainty(**inputs, **{field: value})


@pytest.mark.parametrize("value", [False, None, "0", -1.01, 1.01, float("inf"), float("nan")])
def test_bad_monitor_correlation_is_rejected(inputs, value):
    with pytest.raises(PressureObservationError, match="monitor_correlation"):
        estimate_interwell_uncertainty(**inputs, monitor_correlation=value)


@pytest.mark.parametrize(
    "extras",
    [{"monitor_start_std_kpa": 0}, {"monitor_end_std_kpa": 1}, {"monitor_correlation": -0.5}],
)
def test_monitor_parameters_require_monitor_readings(inputs, extras):
    with pytest.raises(PressureObservationError, match="наблюдения"):
        estimate_interwell_uncertainty(**(inputs | {"monitor": None} | extras))
