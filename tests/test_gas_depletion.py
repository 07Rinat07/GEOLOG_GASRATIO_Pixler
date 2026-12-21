import pytest

from geoworkbench.project.gas_depletion import calculate_gas_depletion
from geoworkbench.project.pressure_observations import PressureObservationError


def _calculate(**overrides):
    return calculate_gas_depletion(**({
        "initial_pressure_mpa": 20,
        "produced_million_m3": 25,
        "gas_million_m3": 100,
        "pvt": [(2, 0.9), (12, 0.9), (22, 0.9)],
    } | overrides))


def test_constant_z_and_different_gauge_limits_propagate_with_correct_sign():
    result = _calculate(control_pressure_mpa=14, initial_error_kpa=100, control_error_kpa=50)
    assert result.pressure_mpa == pytest.approx(15)
    assert result.drawdown_mpa == pytest.approx(5)
    assert result.pressure_bounds_mpa == pytest.approx((14.925, 15.075))
    assert result.control_minus_model_mpa == pytest.approx(-1)
    assert result.difference_bounds_mpa == pytest.approx((-1.125, -0.875))
    assert result.implied_gas_million_m3 == pytest.approx(25 / 0.3)
    assert _calculate(control_pressure_mpa=19).pressure_mpa == result.pressure_mpa


def test_no_production_and_unknown_instrument_bounds():
    result = _calculate(produced_million_m3=0, control_pressure_mpa=19)
    assert result.pressure_mpa == 20 and result.drawdown_mpa == 0
    assert result.pressure_bounds_mpa is result.difference_bounds_mpa is None
    assert result.implied_gas_million_m3 is None
    no_control = _calculate(initial_error_kpa=20)
    assert no_control.control_minus_model_mpa is no_control.implied_gas_million_m3 is None
    assert no_control.pressure_bounds_mpa == pytest.approx((14.985, 15.015))


def test_invert_linear_z_across_multiple_segments_and_propagate_limits():
    # Z(20) = 0.9 and Z(8) = 0.96. Remaining fraction = (8/0.96) / (20/0.9).
    pvt = [(4, 1.0), (12, 0.92), (16, 0.88), (24, 0.92)]
    result = _calculate(pvt=pvt, produced_million_m3=62.5, control_pressure_mpa=8,
                        initial_error_kpa=1000)
    assert result.pressure_mpa == pytest.approx(8)
    assert result.implied_gas_million_m3 == pytest.approx(100)
    for start, end in zip((19, 21), result.pressure_bounds_mpa, strict=True):
        assert end / (1.04 - 0.01 * end) == pytest.approx(0.375 * start / (0.8 + 0.005 * start))


@pytest.mark.parametrize("control", [20, 25, 1])
def test_no_inversion_for_recovery_or_control_outside_pvt(control):
    report = _calculate(control_pressure_mpa=control)
    assert report.implied_gas_million_m3 is None
    assert report.control_minus_model_mpa == pytest.approx(control - 15)
    assert report.difference_bounds_mpa is None


def test_pvt_endpoints_included():
    result = _calculate(pvt=[(5, 1), (20, 1)], produced_million_m3=75)
    assert result.pressure_mpa == 5


@pytest.mark.parametrize("inputs", [
    {"produced_million_m3": -1}, {"produced_million_m3": 101}, {"produced_million_m3": 100},
    {"gas_million_m3": 0}, {"gas_million_m3": float("inf")}, {"initial_pressure_mpa": True},
    {"initial_pressure_mpa": 0}, {"initial_pressure_mpa": 23}, {"control_pressure_mpa": -1},
    {"control_pressure_mpa": float("nan")}, {"initial_error_kpa": -1},
    {"initial_error_kpa": 0}, {"initial_error_kpa": 2100}, {"control_error_kpa": 10},
    {"control_pressure_mpa": 10, "control_error_kpa": 20},
    {"control_pressure_mpa": 1, "initial_error_kpa": 100, "control_error_kpa": 1000},
    {"pvt": []}, {"pvt": [(1, 1)]}, {"pvt": None}, {"pvt": [(i, 1) for i in range(1, 502)]},
    {"pvt": [(12, 1), (12, 1)]}, {"pvt": [(22, 1), (2, 1)]},
    {"pvt": [(10, 1), (20, 2)]}, {"pvt": [(10, 1), (20, 3)]},
    {"pvt": [(10, 1), (20, 0)]}, {"pvt": [(10, 1), (20, float("inf"))]},
    {"pvt": [(10, 1), (20,)]}, {"pvt": [(10, 1), (20, 1e-320)]},
    {"pvt": [(15, 1), (22, 1)], "initial_error_kpa": 1},
    {"pvt": [(16, 1), (22, 1)]},
])
def test_invalid_or_uncovered_cases_fail_without_extrapolation(inputs):
    with pytest.raises(PressureObservationError):
        _calculate(**inputs)
