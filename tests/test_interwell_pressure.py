from dataclasses import replace
import json
from pathlib import Path

import pytest

from geoworkbench.project.interwell_pressure import (
    WellPressure,
    compare_interwell_pressure,
    estimate_interwell_uncertainty,
    load_single_well_pressure,
    load_well_pressures,
)
from geoworkbench.project.pressure_observations import PressureObservation, PressureObservationError
from tools.compare_interwell_pressure import main


_SAMPLES = Path(__file__).resolve().parents[1] / "resources/samples/geomechanics"


def _point(well, **changes):
    row = PressureObservation(
        1500,
        "MSL",
        15,
        "MPa",
        "MDT",
        "2024-03-01",
        "A",
        "gas",
        "accepted",
        f"Report {well}",
        "absolute",
        "calibration",
        f"{well} run",
        "Block/late",
    )
    return WellPressure(well, replace(row, **changes))


@pytest.fixture
def pair():
    return (
        _point("A"),
        _point(
            "B",
            role="evaluation",
            tvd_m=1495,
            pressure=170,
            unit="bar",
            date="2024-02-28",
            reservoir_state="Block/early",
        ),
    )


@pytest.fixture
def monitor():
    return (
        _point(
            "C", role="unspecified", pressure=18, date="2024-02-28", reservoir_state="Block/early"
        ),
        _point("C", role="unspecified", pressure=16),
    )


def test_earlier_control_is_reduced_to_deeper_datum_without_assuming_a_time_correction(pair):
    result = compare_interwell_pressure(*pair, fluid_density_kg_m3=100)
    assert result.date_offset_days == -2
    assert result.common_tvdss_m == 1500
    assert result.reference_at_depth_mpa == 15
    assert result.control_at_depth_mpa == pytest.approx(17.004903325)
    assert result.difference_mpa == pytest.approx(2.004903325)
    assert result.phase_confirmed
    assert result.temporal_change_mpa is None
    assert result.residual_mpa is None


def test_mixed_control_only_reports_a_descriptive_contrast(pair, monitor):
    anchor, gas = pair
    mixed = WellPressure(gas.well, replace(gas.observation, phase="unknown"))
    result = compare_interwell_pressure(anchor, mixed, fluid_density_kg_m3=100)
    assert not result.phase_confirmed
    assert result.temporal_change_mpa is None and result.residual_mpa is None
    with pytest.raises(PressureObservationError, match="фазу"):
        compare_interwell_pressure(anchor, mixed, fluid_density_kg_m3=100, monitor=monitor)


def test_temporal_difference_uses_independent_dates_and_reverses_with_well_order(pair, monitor):
    result = compare_interwell_pressure(*pair, fluid_density_kg_m3=100, monitor=monitor)
    assert result.temporal_change_mpa == 2
    assert result.residual_mpa == pytest.approx(0.004903325)
    a, b = pair
    reverse = compare_interwell_pressure(
        WellPressure(b.well, replace(b.observation, role="calibration")),
        WellPressure(a.well, replace(a.observation, role="evaluation")),
        fluid_density_kg_m3=100,
        monitor=monitor[::-1],
    )
    assert reverse.date_offset_days == 2
    assert reverse.difference_mpa == pytest.approx(-result.difference_mpa)
    assert reverse.temporal_change_mpa == -2
    assert reverse.residual_mpa == pytest.approx(-result.residual_mpa)


@pytest.mark.parametrize(
    "changes",
    [
        {"phase": "unknown"},
        {"phase": "oil"},
        {"quality": "questionable"},
        {"basis": "gauge"},
        {"datum": "RT"},
        {"formation": "B"},
        {"pressure": 0},
        {"reservoir_state": ""},
        {"role": "evaluation"},
        {"test_group": "B run"},
        {"source": "Report B"},
    ],
)
def test_incompatible_or_nonindependent_reference_rejected(pair, changes):
    with pytest.raises(PressureObservationError):
        compare_interwell_pressure(_point("A", **changes), pair[1], fluid_density_kg_m3=100)


def test_different_dates_alone_do_not_make_a_second_well(pair):
    with pytest.raises(PressureObservationError):
        compare_interwell_pressure(replace(pair[0], well=" b "), pair[1], fluid_density_kg_m3=100)


@pytest.mark.parametrize(
    "changes",
    [
        {"date": "2024-02-27"},
        {"date": "2024-03-01"},
        {"tvd_m": 1499},
        {"reservoir_state": "Other/early"},
        {"source": "Report A"},
        {"test_group": "B run"},
        {"phase": "water"},
        {"formation": "Other"},
        {"role": "calibration"},
    ],
)
def test_monitor_requires_exact_independent_matching_endpoints(pair, monitor, changes):
    start, end = monitor
    changed = WellPressure(start.well, replace(start.observation, **changes))
    with pytest.raises(PressureObservationError):
        compare_interwell_pressure(*pair, fluid_density_kg_m3=100, monitor=(changed, end))


def test_monitor_must_be_a_single_separate_well(pair, monitor):
    start, end = monitor
    for invalid in (
        (),
        (start,),
        (replace(start, well="D"), end),
        (replace(start, well="B"), replace(end, well="b")),
    ):
        with pytest.raises(PressureObservationError):
            compare_interwell_pressure(*pair, fluid_density_kg_m3=100, monitor=invalid)


def test_time_correction_cannot_reduce_absolute_pressure_to_zero(pair, monitor):
    early, late = monitor
    early = WellPressure(early.well, replace(early.observation, pressure=1))
    with pytest.raises(PressureObservationError, match="поправка"):
        compare_interwell_pressure(*pair, fluid_density_kg_m3=100, monitor=(early, late))


@pytest.mark.parametrize("density", [True, 0, -1, float("inf"), float("nan")])
def test_invalid_density_cannot_produce_a_pressure_difference(pair, density):
    with pytest.raises(ValueError):
        compare_interwell_pressure(*pair, fluid_density_kg_m3=density)


def test_well_loaders_share_csv_validation_and_require_single_pair_stations():
    control = load_single_well_pressure(" B ", _SAMPLES / "interwell-control.synthetic.csv")
    assert control.well == "B"
    assert control.pressure_mpa == pytest.approx(17)
    history = _SAMPLES / "interwell-monitor.synthetic.csv"
    assert [row.pressure_mpa for row in load_well_pressures("C", str(history))] == [18, 16]
    with pytest.raises(PressureObservationError, match="ровно один"):
        load_single_well_pressure("C", history)


@pytest.fixture
def std_inputs():
    return dict(fluid_density_kg_m3=100, pressure_std_kpa=10, depth_std_m=1, density_std_kg_m3=10)


def test_uncertainty_combines_both_depths_one_density_and_independent_pressures(
    pair, monitor, std_inputs
):
    # Variance in kPa²: 2 * 0.980665² + 0.4903325² + 100 per pressure reading.
    contrast = estimate_interwell_uncertainty(*pair, **std_inputs)
    assert contrast.model_std_mpa == pytest.approx(0.010107612658)
    assert contrast.residual_std_mpa == pytest.approx(0.014218432883)
    corrected = estimate_interwell_uncertainty(*pair, monitor=monitor, **std_inputs)
    assert corrected.model_std_mpa == pytest.approx(0.017382860341)
    assert corrected.residual_std_mpa == pytest.approx(0.020054022879)


def test_zero_monitor_change_still_contributes_two_measurement_errors(pair, monitor):
    early, late = monitor
    early = WellPressure(early.well, replace(early.observation, pressure=late.pressure_mpa))
    result = estimate_interwell_uncertainty(
        *pair, monitor=(early, late), fluid_density_kg_m3=100,
        pressure_std_kpa=10, depth_std_m=0, density_std_kg_m3=0,
    )
    assert result.model_std_mpa == pytest.approx(0.017320508076)
    assert result.residual_std_mpa == pytest.approx(0.020)


def test_uncertainty_rejects_unmatched_monitor_dates(pair, monitor, std_inputs):
    early, late = monitor
    early = WellPressure(early.well, replace(early.observation, date="2024-02-27"))
    with pytest.raises(PressureObservationError, match="обе даты"):
        estimate_interwell_uncertainty(*pair, monitor=(early, late), **std_inputs)


@pytest.mark.parametrize(
    "changes",
    [
        {"pressure_std_kpa": -1},
        {"pressure_std_kpa": float("inf")},
        {"depth_std_m": True},
        {"depth_std_m": float("nan")},
        {"density_std_kg_m3": -1},
        {"density_std_kg_m3": "10"},
        {"fluid_density_kg_m3": 1e308, "depth_std_m": 1e308},
        {"pressure_std_kpa": 0, "depth_std_m": 0, "density_std_kg_m3": 0},
    ],
)
def test_invalid_uncertainty_budget_rejected(pair, std_inputs, changes):
    with pytest.raises(PressureObservationError):
        estimate_interwell_uncertainty(*pair, **(std_inputs | changes))


def test_common_density_uncertainty_cancels_for_equal_depths(pair):
    reference, control = pair
    control = WellPressure(control.well, replace(control.observation, tvd_m=1500))
    with pytest.raises(PressureObservationError, match="неопределённость"):
        estimate_interwell_uncertainty(
            reference, control, fluid_density_kg_m3=100,
            pressure_std_kpa=0, depth_std_m=0, density_std_kg_m3=10,
        )


def test_large_finite_pressure_std_is_combined_without_squaring_overflow(pair):
    result = estimate_interwell_uncertainty(
        *pair, fluid_density_kg_m3=100, pressure_std_kpa=1e203, depth_std_m=0, density_std_kg_m3=0,
    )
    assert result.model_std_mpa == pytest.approx(1e200)
    assert result.residual_std_mpa == pytest.approx(1.414213562373095e200)


def test_cli_reads_standard_csv_and_never_treats_missing_history_as_zero(capsys):
    reference, control, monitor = (
        _SAMPLES / f"interwell-{name}.synthetic.csv" for name in ("reference", "control", "monitor")
    )
    args = [
        "--reference",
        "A",
        str(reference),
        "--control",
        "B",
        str(control),
        "--density-kg-m3",
        "100",
    ]
    main(args)
    report = json.loads(capsys.readouterr().out)
    assert report["control"]["well"] == "B"
    assert report["control_minus_reference_mpa"] == pytest.approx(2.004903325)
    assert report["residual_mpa"] is None
    main([*args, "--monitor", "C", str(monitor)])
    assert json.loads(capsys.readouterr().out)["residual_mpa"] == pytest.approx(0.004903325)
    with pytest.raises(SystemExit, match="2"):
        main(["--reference", "A", str(monitor), *args[3:]])
