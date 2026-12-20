from __future__ import annotations

import csv
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from geoworkbench.project import pressure_observations
from geoworkbench.project.pressure_observations import (
    PressureObservation,
    PressureObservationError,
    align_pressure_observations,
    load_pressure_observations,
)


_HEADER = (
    "tvd_m",
    "datum",
    "pressure",
    "unit",
    "method",
    "date",
    "formation",
    "phase",
    "quality",
    "source",
    "basis",
)
_ROW = (
    "1250.25",
    "RKB",
    "205",
    "bar",
    "MDT",
    "2026-01-16",
    "Пласт, II",
    "water",
    "accepted",
    "Полевой отчёт 14",
    "gauge",
)


def _write(path: Path, *rows: tuple[str, ...], header: tuple[str, ...] = _HEADER) -> Path:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)
    return path


def _observation(**changes: object) -> PressureObservation:
    original = PressureObservation(
        1250.25,
        "RKB",
        205.0,
        "bar",
        "MDT",
        "2026-01-16",
        "Пласт II",
        "water",
        "accepted",
        "Report 14",
        "gauge",
    )
    return replace(original, **changes)


def test_load_utf8_csv_and_align_observations_in_original_dataset_row_order(tmp_path) -> None:
    observations = load_pressure_observations(
        _write(tmp_path / "measurements.csv", _ROW[::-1], header=_HEADER[::-1])
    )

    (aligned,) = align_pressure_observations(
        observations,
        np.array([1400.0, np.nan, 1250.3, 1250.0]),
        datum="rkb",
        maximum_offset_m=0.1,
    )

    assert aligned.sample_index == 2
    assert aligned.offset_m == pytest.approx(0.05)
    assert aligned.pressure_mpa == pytest.approx(20.5)
    assert aligned.observation.formation == "Пласт, II"
    assert aligned.observation.basis == "gauge"
    assert aligned.observation.date == "2026-01-16"
    assert aligned.observation.role == "unspecified"
    assert aligned.observation.test_group == ""
    assert aligned.observation.reservoir_state is None


def test_reservoir_state_is_optional_text_and_does_not_distinguish_duplicates(tmp_path) -> None:
    path = tmp_path / "states.csv"
    header = (*_HEADER, "reservoir_state")
    (row,) = load_pressure_observations(_write(path, (*_ROW, "  Block A/2026-01 "), header=header))
    assert row.reservoir_state == "Block A/2026-01"
    (blank,) = load_pressure_observations(_write(path, (*_ROW, " "), header=header))
    assert blank.reservoir_state == ""
    for placeholder in ("UNKNOWN", "unspecified", "N/A", "NULL", "NaN", "-", "—"):
        assert _observation(reservoir_state=placeholder).reservoir_state == ""

    with pytest.raises(PressureObservationError, match="reservoir_state"):
        load_pressure_observations(_write(path, (*_ROW, "Block\x00A"), header=header))
    with pytest.raises(PressureObservationError, match="Повторяющийся"):
        load_pressure_observations(_write(
            path, (*_ROW, "Block A/2026-01"), (*_ROW, "Block A/2026-02"), header=header,
        ))


def test_declared_roles_require_test_groups_and_do_not_change_duplicate_identity(tmp_path) -> None:
    path = tmp_path / "measurements.csv"
    header = (*_HEADER, "role", "test_group")
    (row,) = load_pressure_observations(_write(path, (*_ROW, " Evaluation ", " MDT pass 2 "), header=header))
    assert row.role == "evaluation"
    assert row.test_group == "MDT pass 2"

    with pytest.raises(PressureObservationError, match="test_group"):
        load_pressure_observations(_write(path, (*_ROW, "calibration", ""), header=header))
    with pytest.raises(PressureObservationError, match="role"):
        load_pressure_observations(_write(path, (*_ROW, "holdout", "MDT pass 2"), header=header))
    with pytest.raises(PressureObservationError, match="Повторяющийся"):
        load_pressure_observations(_write(
            path, (*_ROW, "calibration", "A"), (*_ROW, "evaluation", "B"), header=header,
        ))


@pytest.mark.parametrize(
    "column,value",
    [
        ("tvd_m", "-1"),
        ("tvd_m", "1_250"),
        ("pressure", "nan"),
        ("pressure", "1e999"),
        ("unit", "kg/m3"),
        ("method", "SPP"),
        ("date", "2025-02-29"),
        ("date", "20260116"),
        ("phase", "mud"),
        ("quality", "draft"),
        ("basis", ""),
        ("formation", ""),
    ],
)
def test_invalid_row_rejects_entire_file(tmp_path, column: str, value: str) -> None:
    invalid = list(_ROW)
    invalid[_HEADER.index(column)] = value

    with pytest.raises(PressureObservationError, match="Строка 3"):
        load_pressure_observations(_write(tmp_path / "invalid.csv", _ROW, tuple(invalid)))


def test_duplicates_and_inconsistent_pressure_reference_are_rejected(tmp_path) -> None:
    path = tmp_path / "duplicate.csv"
    with pytest.raises(PressureObservationError, match="Повторяющийся"):
        load_pressure_observations(_write(path, _ROW, _ROW))
    with pytest.raises(PressureObservationError, match="один тип"):
        load_pressure_observations(_write(path, _ROW, (*_ROW[:-1], "absolute")))


def test_loader_rejects_malformed_rows_headers_encoding_and_bounds(tmp_path, monkeypatch) -> None:
    path = tmp_path / "invalid.csv"
    with pytest.raises(PressureObservationError, match="неверные столбцы"):
        load_pressure_observations(_write(path, _ROW, header=(*_HEADER[:-1], "source")))
    with pytest.raises(PressureObservationError, match="Количество полей"):
        load_pressure_observations(_write(path, _ROW[:-1]))
    path.write_bytes(",".join(_HEADER).encode() + b'\n"unterminated')
    with pytest.raises(PressureObservationError, match="Некорректный CSV"):
        load_pressure_observations(path)
    path.write_bytes(b"\xff\xff")
    with pytest.raises(PressureObservationError, match="UTF-8"):
        load_pressure_observations(path)
    monkeypatch.setattr(pressure_observations, "_MAX_FILE_BYTES", 3)
    with pytest.raises(PressureObservationError, match="допустимый размер"):
        load_pressure_observations(_write(path, _ROW))


def test_loader_enforces_record_limit_before_alignment(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(pressure_observations, "_MAX_OBSERVATIONS", 1)

    with pytest.raises(PressureObservationError, match="не более"):
        load_pressure_observations(_write(tmp_path / "oversized.csv", _ROW, _ROW))


@pytest.mark.parametrize("tvd", [[1250.25, 1250.25], [1250.0, 1250.5]])
def test_accepted_observation_rejects_duplicate_depth_and_equidistant_ties(tvd) -> None:
    with pytest.raises(PressureObservationError, match="неоднозначна"):
        align_pressure_observations(
            (_observation(),),
            np.array(tvd),
            datum="RKB",
            maximum_offset_m=0.25,
        )


def test_accepted_rows_require_matching_datum_and_tolerance() -> None:
    with pytest.raises(PressureObservationError, match="отсчёта замера отличается"):
        align_pressure_observations(
            (_observation(),),
            np.array([1250.25]),
            datum="MSL",
            maximum_offset_m=0.0,
        )
    with pytest.raises(PressureObservationError, match="в заданном допуске"):
        align_pressure_observations(
            (_observation(),),
            np.array([1250.2]),
            datum="RKB",
            maximum_offset_m=0.0,
        )


def test_nonaccepted_rows_are_retained_without_requiring_a_depth_match() -> None:
    questionable = _observation(quality="questionable", tvd_m=1250.3)
    rejected = _observation(quality="rejected", datum="MSL")
    accepted = _observation()

    aligned = align_pressure_observations(
        (questionable, rejected, accepted),
        np.array([1250.25]),
        datum="RKB",
        maximum_offset_m=0.0,
    )

    assert [record.observation.quality for record in aligned] == [
        "questionable",
        "rejected",
        "accepted",
    ]
    assert [record.sample_index for record in aligned] == [None, None, 0]
    assert [record.offset_m for record in aligned] == [None, None, 0.0]


def test_distinct_methods_can_share_sample_but_duplicate_method_is_rejected() -> None:
    first = _observation()
    second = _observation(method="DST", pressure=20.6, unit="MPa")
    third = _observation(date="2026-02-09", pressure=207.0)
    axis = np.array([1250.25])

    aligned = align_pressure_observations((first, second), axis, datum="RKB", maximum_offset_m=0.0)

    assert [record.sample_index for record in aligned] == [0, 0]
    assert [record.pressure_mpa for record in aligned] == pytest.approx([20.5, 20.6])
    with pytest.raises(PressureObservationError, match="два принятых замера"):
        align_pressure_observations((first, third), axis, datum="RKB", maximum_offset_m=0.0)
