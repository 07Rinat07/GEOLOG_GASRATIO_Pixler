from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any

from geoworkbench.domain.integrity_tests import IntegrityTestObservation
from geoworkbench.project.pressure_observations import (
    PressureObservationError,
    _MAX_OBSERVATIONS,
    _nonnegative,
    _parse_number,
    _pressure_csv_rows,
    _text,
    _to_mpa,
    _validate_date,
)


_TEXT_COLUMNS = (
    "test_id",
    "test_type",
    "stage",
    "datum",
    "unit",
    "basis",
    "pressure_location",
    "date",
    "quality",
    "source",
)
_COLUMNS = (*_TEXT_COLUMNS, "tvd_m", "pressure")
_RECORD_FIELDS = {*_COLUMNS, "pressure_mpa"}
_STAGES = {
    "FIT": {"TEST_MAX"},
    "LOT": {"TEST_MAX", "LOP"},
    "XLOT": {"TEST_MAX", "LOP", "FBP", "FPP", "ISIP", "FCP", "REOPENING"},
}
INTEGRITY_CONTEXT_FIELDS = ("test_type", "date", "tvd_m", "datum", "basis", "pressure_location")


class IntegrityTestError(ValueError):
    """A FIT, LOT or XLOT record cannot be imported without ambiguity."""


def _make_observation(values: dict[str, Any]) -> IntegrityTestObservation:
    text = {name: _text(values[name], name) for name in _TEXT_COLUMNS}
    text["test_type"] = text["test_type"].upper()
    text["stage"] = text["stage"].upper()
    if text["test_type"] not in _STAGES:
        raise IntegrityTestError("Неизвестный тип испытания: допустимы FIT, LOT и XLOT")
    if text["stage"] not in _STAGES[text["test_type"]]:
        raise IntegrityTestError("Стадия не предусмотрена для указанного типа испытания")
    for name, allowed in (
        ("basis", {"gauge", "absolute"}),
        ("pressure_location", {"surface", "downhole", "downhole_corrected"}),
        ("quality", {"accepted", "questionable", "rejected"}),
    ):
        text[name] = text[name].casefold()
        if text[name] not in allowed:
            raise IntegrityTestError(f"Недопустимое значение поля {name}")
    _validate_date(text["date"])
    depth = _nonnegative(values["tvd_m"], "tvd_m")
    pressure = _nonnegative(values["pressure"], "pressure")
    return IntegrityTestObservation(
        test_id=text["test_id"],
        test_type=text["test_type"],
        stage=text["stage"],
        tvd_m=depth,
        datum=text["datum"],
        pressure=pressure,
        unit=text["unit"],
        basis=text["basis"],
        pressure_location=text["pressure_location"],
        date=text["date"],
        quality=text["quality"],
        source=text["source"],
        pressure_mpa=_to_mpa(pressure, text["unit"]),
    )


def _validate_groups(rows: list[tuple[int, IntegrityTestObservation]]) -> None:
    tests: dict[str, IntegrityTestObservation] = {}
    stages: set[tuple[str, str]] = set()
    for line, observation in rows:
        first = tests.setdefault(observation.test_id, observation)
        for name in INTEGRITY_CONTEXT_FIELDS:
            if getattr(observation, name) != getattr(first, name):
                raise IntegrityTestError(
                    f"Строка {line}: поле {name} должно совпадать у стадий одного испытания"
                )
        key = (observation.test_id, observation.stage)
        if key in stages:
            raise IntegrityTestError(f"Строка {line}: повторяющаяся стадия одного испытания")
        stages.add(key)


def load_integrity_tests(path: Path) -> tuple[IntegrityTestObservation, ...]:
    """Read recorded pressure stages without deriving pressure or test stages."""
    return tuple(row for _, row in load_numbered_integrity_tests(path))


def load_numbered_integrity_tests(path: Path) -> tuple[tuple[int, IntegrityTestObservation], ...]:
    """Retain physical CSV line numbers for comparisons with saved stages."""
    numbered_rows: list[tuple[int, IntegrityTestObservation]] = []
    try:
        for line, values in _pressure_csv_rows(path, _COLUMNS):
            try:
                row: dict[str, Any] = dict(values)
                row["tvd_m"] = _parse_number(values["tvd_m"], "tvd_m")
                row["pressure"] = _parse_number(values["pressure"], "pressure")
                numbered_rows.append((line, _make_observation(row)))
            except (IntegrityTestError, PressureObservationError) as exc:
                raise IntegrityTestError(f"Строка {line}: {exc}") from exc
    except PressureObservationError as exc:
        raise IntegrityTestError(str(exc)) from exc
    _validate_groups(numbered_rows)
    return tuple(numbered_rows)


def integrity_tests_from_records(records: object) -> tuple[IntegrityTestObservation, ...]:
    """Restore a bounded list of native records, verifying stored MPa values."""
    if not isinstance(records, list) or len(records) > _MAX_OBSERVATIONS:
        raise IntegrityTestError("Некорректный список записей испытаний")
    rows: list[tuple[int, IntegrityTestObservation]] = []
    for line, record in enumerate(records, start=1):
        if not isinstance(record, dict) or set(record) != _RECORD_FIELDS:
            raise IntegrityTestError(f"Строка {line}: некорректные поля записи испытания")
        try:
            observation = _make_observation(record)
            stored_pressure = _nonnegative(record["pressure_mpa"], "pressure_mpa")
        except (IntegrityTestError, PressureObservationError) as exc:
            raise IntegrityTestError(f"Строка {line}: {exc}") from exc
        if stored_pressure != observation.pressure_mpa:
            raise IntegrityTestError(
                f"Строка {line}: pressure_mpa не соответствует исходному замеру"
            )
        rows.append((line, observation))
    _validate_groups(rows)
    return tuple(row for _, row in rows)


def validate_integrity_tests(
    observations: list[IntegrityTestObservation] | tuple[IntegrityTestObservation, ...],
) -> None:
    """Check that Well's records persist and restore without changing their meaning."""
    if (
        not isinstance(observations, (list, tuple))
        or len(observations) > _MAX_OBSERVATIONS
        or any(not isinstance(row, IntegrityTestObservation) for row in observations)
    ):
        raise IntegrityTestError("Некорректный список записей испытаний")
    restored = integrity_tests_from_records([asdict(row) for row in observations])
    if restored != tuple(observations):
        raise IntegrityTestError("Записи испытаний должны быть нормализованы перед сохранением")
