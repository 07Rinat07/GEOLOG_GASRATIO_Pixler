from __future__ import annotations

import csv
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from geoworkbench.domain.integrity_tests import IntegrityTestObservation
from geoworkbench.project.integrity_tests import (
    IntegrityTestError,
    integrity_tests_from_records,
    load_integrity_tests,
    validate_integrity_tests,
)


_HEADER = (
    "test_id",
    "test_type",
    "stage",
    "tvd_m",
    "datum",
    "pressure",
    "unit",
    "basis",
    "pressure_location",
    "date",
    "quality",
    "source",
)
_XLOT = dict(
    zip(
        _HEADER,
        (
            "X-1",
            "XLOT",
            "FCP",
            "1200.25",
            "RKB",
            "235",
            "bar",
            "gauge",
            "downhole_corrected",
            "2026-02-28",
            "accepted",
            "Полевой отчёт, табл. 4",
        ),
        strict=True,
    )
)


def test_documented_synthetic_sample_imports_with_all_distinct_stages() -> None:
    sample = Path(__file__).resolve().parents[1] / "resources/samples/geomechanics/integrity-tests.synthetic.csv"
    records = load_integrity_tests(sample)

    assert [(record.test_type, record.stage) for record in records] == [
        ("FIT", "TEST_MAX"), ("LOT", "LOP"), ("XLOT", "ISIP"), ("XLOT", "FCP"),
        ("XLOT", "REOPENING"),
    ]
    assert [record.pressure_mpa for record in records] == pytest.approx([4.5, 7.3, 22.8, 21.5, 22.9])
    assert records[0].pressure_location == "surface"
    assert records[1].quality == "questionable"


def _write(path: Path, *rows: dict[str, str]) -> Path:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=_HEADER)
        writer.writeheader()
        writer.writerows(rows)
    return path


def test_import_preserves_recorded_stages_pressure_bases_and_locations(tmp_path) -> None:
    path = _write(
        tmp_path / "integrity.csv",
        _XLOT
        | {
            "test_id": "F1",
            "test_type": "fit",
            "stage": "test_max",
            "pressure_location": "surface",
            "basis": "absolute",
            "pressure": "250",
        },
        _XLOT
        | {
            "test_id": "L1",
            "test_type": "LOT",
            "stage": "LOP",
            "pressure_location": "downhole",
            "quality": "questionable",
        },
        _XLOT | {"stage": "ISIP", "pressure": "24000", "unit": "kPa"},
        _XLOT,
    )

    rows = load_integrity_tests(path)

    assert all(isinstance(row, IntegrityTestObservation) for row in rows)
    assert [(row.test_type, row.stage) for row in rows] == [
        ("FIT", "TEST_MAX"),
        ("LOT", "LOP"),
        ("XLOT", "ISIP"),
        ("XLOT", "FCP"),
    ]
    assert rows[0].basis == "absolute"
    assert rows[0].pressure_location == "surface"
    assert rows[1].quality == "questionable"
    assert rows[2].pressure_location == "downhole_corrected"
    assert rows[2].unit == "kPa"
    assert rows[2].pressure == 24_000.0
    assert [row.pressure_mpa for row in rows] == pytest.approx([25.0, 23.5, 24.0, 23.5])
    assert rows[3].source == "Полевой отчёт, табл. 4"


@pytest.mark.parametrize(
    "changes,error",
    [
        ({"test_type": "FIT"}, "Стадия"),
        ({"test_type": "LOT", "stage": "FPP"}, "Стадия"),
        ({"test_type": "LOT", "stage": "REOPENING"}, "Стадия"),
        ({"test_type": "DST"}, "тип испытания"),
        ({"pressure_location": "unclassified"}, "pressure_location"),
        ({"quality": "confirmed"}, "quality"),
        ({"date": "2026-02-29"}, "дата"),
        ({"unit": "m"}, "единицу давления"),
        ({"test_type": "LOT", "stage": "LOP", "unit": "g/cm3", "pressure": "1.45"}, "единицу давления"),
        ({"tvd_m": "-1"}, "tvd_m"),
        ({"source": ""}, "source"),
    ],
)
def test_import_rejects_invalid_type_stage_and_metadata(tmp_path, changes, error) -> None:
    with pytest.raises(IntegrityTestError, match=error):
        load_integrity_tests(_write(tmp_path / "invalid.csv", _XLOT | changes))


@pytest.mark.parametrize(
    "field,value",
    [
        ("test_type", "LOT"),
        ("tvd_m", "1250.25"),
        ("datum", "GL"),
        ("date", "2026-02-27"),
        ("basis", "absolute"),
        ("pressure_location", "surface"),
    ],
)
def test_stages_of_one_test_must_share_context(tmp_path, field, value) -> None:
    other_stage = _XLOT | {"stage": "TEST_MAX", field: value}

    with pytest.raises(IntegrityTestError, match=rf"Строка 3: поле {field}"):
        load_integrity_tests(_write(tmp_path / "inconsistent.csv", _XLOT, other_stage))


def test_duplicate_stage_and_malformed_csv_report_integrity_error(tmp_path) -> None:
    path = tmp_path / "invalid.csv"
    with pytest.raises(IntegrityTestError, match="повторяющаяся стадия"):
        load_integrity_tests(_write(path, _XLOT, _XLOT | {"pressure": "237"}))
    path.write_bytes(",".join(_HEADER).encode() + b'\n"unterminated')
    with pytest.raises(IntegrityTestError, match="Некорректный CSV"):
        load_integrity_tests(path)


def test_project_records_validate_candidate_and_reject_tampered_normalized_value(tmp_path) -> None:
    observations = load_integrity_tests(_write(tmp_path / "integrity.csv", _XLOT))
    record = asdict(observations[0])

    validate_integrity_tests(list(observations))
    assert integrity_tests_from_records([record]) == observations
    assert integrity_tests_from_records([]) == ()
    with pytest.raises(IntegrityTestError, match="pressure_mpa не соответствует"):
        integrity_tests_from_records([record | {"pressure_mpa": 23.6}])
    with pytest.raises(IntegrityTestError, match="некорректные поля"):
        integrity_tests_from_records([record | {"arbitrary": True}])
    with pytest.raises(IntegrityTestError, match="конечным неотрицательным"):
        integrity_tests_from_records([record | {"pressure": 10**400}])
    with pytest.raises(IntegrityTestError, match="повторяющаяся стадия"):
        integrity_tests_from_records([record, record])
    with pytest.raises(IntegrityTestError, match="нормализованы"):
        validate_integrity_tests((replace(observations[0], stage="fcp"),))
