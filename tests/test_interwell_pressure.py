from dataclasses import replace
import json
from pathlib import Path

import pytest

from geoworkbench.project.interwell_pressure import WellPressure, compare_interwell_pressure
from geoworkbench.project.pressure_observations import PressureObservation, PressureObservationError
from tools.compare_interwell_pressure import main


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


def test_cli_reads_standard_csv_and_never_treats_missing_history_as_zero(capsys):
    samples = Path(__file__).resolve().parents[1] / "resources/samples/geomechanics"
    reference, control, monitor = (
        samples / f"interwell-{name}.synthetic.csv" for name in ("reference", "control", "monitor")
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
