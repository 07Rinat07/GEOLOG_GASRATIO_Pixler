import json
from math import sqrt
from pathlib import Path

import pytest

from geoworkbench.project.interwell_pressure import WellPressure, compare_interwell_pressure
from geoworkbench.project.pressure_observations import PressureObservation, PressureObservationError
from geoworkbench.project.pressure_series import evaluate_pressure_series
from tools.validate_pressure_series import main


_SAMPLE = (
    Path(__file__).resolve().parents[1] / "resources/samples/geomechanics/pressure-series.synthetic.csv"
)


def _file(tmp_path, text):
    path = tmp_path / "series.csv"
    path.write_text(text, encoding="utf-8-sig")
    return path


def test_only_exact_dates_are_scored_and_both_models_use_identical_controls(tmp_path):
    original = _SAMPLE.read_text(encoding="utf-8")
    header, *rows = original.splitlines()
    path = _file(tmp_path, "\n".join([header, *reversed(rows)]))
    data = path.read_bytes()
    result = evaluate_pressure_series(path, tolerance_kpa=20)
    assert path.read_bytes() == data
    assert result.reference_well == "A" and result.monitor_well == "B"
    assert result.control_well == "C" and result.reference_date == "2024-01-01"
    assert result.reservoir == "Demo" and result.tvdss_m == 1000
    assert result.unmatched == (("2024-03-01", 9930),)
    assert result.missing_dates == ("2024-03-01",)
    assert [row.date for row in result.rows] == ["2024-02-01", "2024-04-01"]
    assert [row.change_kpa for row in result.rows] == [100, -200]
    assert [row.predicted_kpa for row in result.rows] == [10100, 9800]
    assert [row.error_kpa for row in result.rows] == [20, -30]
    assert [row.within_limit for row in result.rows] == [True, False]
    assert result.corrected.count == result.baseline.count == 2
    assert result.corrected.bias_kpa == -5
    assert result.corrected.mae_kpa == 25
    assert result.corrected.max_abs_kpa == 30
    assert result.corrected.rmse_kpa == pytest.approx(sqrt(650))
    assert result.corrected.sample_std_kpa == pytest.approx(sqrt(1250))
    assert result.corrected.within_limit == 1
    assert result.baseline.within_limit == 0
    assert result.baseline.rmse_kpa == pytest.approx(sqrt(33650))
    assert result.baseline.bias_kpa == -55
    assert result.baseline.mae_kpa == 175


def test_series_equals_pair_at_common_depth_and_keeps_an_adverse_correction(tmp_path):
    def station(name, day, pressure, role):
        return WellPressure(name, PressureObservation(
            1000, "MSL", pressure, "kPa", "MDT", day, "Demo", "oil",
            "accepted", name, "absolute", role, name, "initial" if day == start else "active",
        ))

    start, end = "2024-01-01", "2024-02-01"
    pair = compare_interwell_pressure(
        station("A", start, 10000, "calibration"),
        station("C", end, 10001, "evaluation"),
        fluid_density_kg_m3=800,
        monitor=(
            station("B", end, 10500, "unspecified"),
            station("B", start, 10400, "unspecified"),
        ),
    )
    lines = _SAMPLE.read_text(encoding="utf-8").replace(",10120,", ",10001,").splitlines()
    result = evaluate_pressure_series(_file(tmp_path, "\n".join(lines[:-2])), tolerance_kpa=25)
    assert result.corrected.count == 1
    assert result.corrected.sample_std_kpa is None
    assert result.rows[0].error_kpa == pytest.approx(pair.residual_mpa * 1000)
    assert result.baseline.rmse_kpa == 1 and result.corrected.rmse_kpa == 99
    assert not result.rows[0].within_limit


def test_decimal_threshold_is_inclusive_without_tolerance_inflation(tmp_path):
    sample = _SAMPLE.read_text(encoding="utf-8").replace(",10120,", ",10100.01,")
    path = _file(tmp_path, sample)
    row = evaluate_pressure_series(path, tolerance_kpa=0.01).rows[0]
    assert row.error_kpa == 0.01 and row.within_limit
    assert not evaluate_pressure_series(path, tolerance_kpa=0.009999).rows[0].within_limit


@pytest.mark.parametrize("limit", [0, -1, True, "25", None, float("inf"), float("nan")])
def test_invalid_threshold_rejected_before_loading(tmp_path, limit):
    with pytest.raises(PressureObservationError, match="допуск|tolerance"):
        evaluate_pressure_series(tmp_path / "not-opened.csv", tolerance_kpa=limit)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("pressure_abs_kpa", "pressure_gauge_kpa"),
        ("reference,A", "unknown,A"),
        ("control,C", "control, b "),
        ("monitor,B,2024-04-01", "monitor,D,2024-04-01"),
        ("reference,A", "reference,c"),
        ("reference,A", "reference,UNKNOWN"),
        ("Demo", "n/a"),
        ("A-01", " b-01 "),
        ("A-01", "unspecified"),
        ("C-02", ""),
        ("2024-03-01", "2024-02-30"),
        ("control,C,2024-02-01", "control,C,2024-01-01"),
        ("control,C,2024-02-01", "control,C,2023-12-31"),
        ("monitor,B,2024-01-01", "monitor,B,2023-12-31"),
        ("active,1000,10120", "initial,1000,10120"),
        ("initial,1000,10400", "late,1000,10400"),
        ("active,1000,9930", "unknown,1000,9930"),
        ("Demo,active,1000,9770", "Other,active,1000,9770"),
        ("1000,9930", "1001,9930"),
        ("1000,10400", "-1,10400"),
        ("10000,A-01", "0,A-01"),
        (",10500,", ",400,"),
        (",9770,", ",1e999,"),
        (",9930,", ",NaN,"),
        (",10120,", ",-1,"),
        (",10120,", ",=1+1,"),
    ],
)
def test_malformed_or_incompatible_series_never_scores_a_subset(tmp_path, old, new):
    original = _SAMPLE.read_text(encoding="utf-8")
    assert old in original
    with pytest.raises(PressureObservationError):
        evaluate_pressure_series(_file(tmp_path, original.replace(old, new)), tolerance_kpa=25)


@pytest.mark.parametrize("role", ["reference", "monitor", "control"])
def test_ambiguous_or_absent_role_fails(tmp_path, role):
    lines = _SAMPLE.read_text(encoding="utf-8").splitlines()
    other_source = next(line for line in lines if line.startswith(role)).rsplit(",", 1)[0]
    for batch in (
        [*lines, other_source + ",other"],
        [line for line in lines if not line.startswith(role)],
    ):
        with pytest.raises(PressureObservationError):
            evaluate_pressure_series(_file(tmp_path, "\n".join(batch)), tolerance_kpa=25)


def test_monitor_must_cover_at_least_one_control(tmp_path):
    lines = _SAMPLE.read_text(encoding="utf-8").splitlines()
    text = "\n".join(line for line in lines if not line.startswith("monitor") or "B-01" in line)
    with pytest.raises(PressureObservationError, match="даты контроля"):
        evaluate_pressure_series(_file(tmp_path, text), tolerance_kpa=25)


def test_pressure_overflow_does_not_generate_an_infinite_prediction_or_metrics(tmp_path):
    text = _SAMPLE.read_text(encoding="utf-8")
    for values in (
        text.replace(",10000,", ",1e308,").replace(",10500,", ",1e308,"),
        text.replace(",10120,", ",1e308,").replace(",9770,", ",1e308,"),
    ):
        with pytest.raises(PressureObservationError):
            evaluate_pressure_series(_file(tmp_path, values), tolerance_kpa=25)


def test_pressure_series_cli_reports_missing_dates_and_rejects_bad_limits(capsys):
    main([str(_SAMPLE), "--tolerance-kpa", "25"])
    report = json.loads(capsys.readouterr().out)
    assert report["unmatched"] == [["2024-03-01", 9930]]
    assert report["corrected"]["within_limit"] == 1
    assert report["baseline"]["count"] == 2
    with pytest.raises(SystemExit, match="2"):
        main([str(_SAMPLE), "--tolerance-kpa", "nan"])
    assert not capsys.readouterr().out


def test_holdout_keeps_anchor_and_scores_only_later_controls(tmp_path):
    header, *rows = _SAMPLE.read_text(encoding="utf-8").splitlines()
    path = _file(tmp_path, "\n".join([header, *reversed(rows)]))
    result = evaluate_pressure_series(path, tolerance_kpa=25, holdout_from="2024-03-01")
    assert result.holdout_from == "2024-03-01"
    assert result.excluded_dates == ("2024-02-01",)
    assert result.unmatched == (("2024-03-01", 9930),)
    assert [row.date for row in result.rows] == ["2024-04-01"]
    assert result.rows[0].predicted_kpa == 9800
    assert result.corrected.count == result.baseline.count == 1
    assert result.corrected.bias_kpa == -30 and result.corrected.within_limit == 0
    assert result.corrected.sample_std_kpa is None
    assert result.baseline.rmse_kpa == 230
    # Changing earlier controls cannot change either score or the reference.
    path.write_text(path.read_text(encoding="utf-8").replace(",10120,", ",5000,"), encoding="utf-8")
    assert evaluate_pressure_series(path, tolerance_kpa=25, holdout_from="2024-03-01") == result


@pytest.mark.parametrize("day", ["", "2024-2-01", "2024-02-30", "2024-01-01", "2023-12-01",
                                 "2024-05-01", True, 20240201])
def test_holdout_invalid_or_empty_period_never_falls_back_to_full_series(day):
    with pytest.raises(PressureObservationError):
        evaluate_pressure_series(_SAMPLE, tolerance_kpa=25, holdout_from=day)


def test_holdout_requires_a_matched_date_in_the_period_and_validates_all_rows(tmp_path):
    sample = _SAMPLE.read_text(encoding="utf-8")
    lines = [line for line in sample.splitlines() if not line.endswith(",B-04")]
    with pytest.raises(PressureObservationError, match="дат"):
        evaluate_pressure_series(
            _file(tmp_path, "\n".join(lines)), tolerance_kpa=25, holdout_from="2024-03-01"
        )
    bad = sample.replace("active,1000,10120", "initial,1000,10120")
    with pytest.raises(PressureObservationError, match="2024-02-01"):
        evaluate_pressure_series(_file(tmp_path, bad), tolerance_kpa=25, holdout_from="2024-03-01")


def test_holdout_cli_includes_boundary_and_accounts_for_earlier_unmatched_dates(capsys):
    args = [str(_SAMPLE), "--tolerance-kpa", "30"]
    main([*args, "--holdout-from", "2024-04-01"])
    report = json.loads(capsys.readouterr().out)
    assert report["holdout_from"] == "2024-04-01"
    assert report["excluded_dates"] == ["2024-02-01", "2024-03-01"]
    assert report["unmatched"] == []
    assert report["corrected"]["within_limit"] == 1
    main(args)
    default = json.loads(capsys.readouterr().out)
    assert "holdout_from" not in default and "excluded_dates" not in default
    assert default["corrected"]["count"] == 2
    assert "response" not in default


def test_response_uses_consecutive_controls_only_and_respects_holdout(tmp_path, capsys):
    sample = _SAMPLE.read_text(encoding="utf-8")
    path = _file(tmp_path, sample.rstrip() + "\nmonitor,B,2024-03-01,Demo,active,1000,10550,B-03")
    original = evaluate_pressure_series(path, tolerance_kpa=25)
    result = evaluate_pressure_series(path, tolerance_kpa=25, response_limits_kpa=(5, 10))
    assert result.corrected == original.corrected and result.baseline == original.baseline
    assert [x.direction for x in result.response.intervals] == ["opposite", "same"]
    first, second = result.response.intervals
    assert (first.monitor_delta_kpa, first.control_delta_kpa) == (50, -190)
    assert (second.monitor_delta_kpa, second.control_delta_kpa) == (-350, -160)
    main([str(path), "--tolerance-kpa", "25", "--holdout-from", "2024-03-01",
          "--response-limits-kpa", "5", "80"])
    response = json.loads(capsys.readouterr().out)["response"]
    assert response["intervals"] == [dict(start="2024-03-01", end="2024-04-01",
        monitor_delta_kpa=-350, control_delta_kpa=-160, direction="unresolved")]
    assert evaluate_pressure_series(
        _SAMPLE, tolerance_kpa=25, response_limits_kpa=(5, 10)
    ).response.intervals == ()


@pytest.mark.parametrize("limits", [(0, 1), (1, -1), (True, 1), (1,), (1, float("nan"))])
def test_invalid_response_bounds_fail(limits):
    with pytest.raises(PressureObservationError):
        evaluate_pressure_series(_SAMPLE, tolerance_kpa=25, response_limits_kpa=limits)
