from dataclasses import replace
import json
from pathlib import Path

import numpy as np
import pytest

from geoworkbench.domain.models import Dataset, DatasetIndex, DatasetKind, DepthDomain, IndexRole, IndexType
from geoworkbench.project.curve_editing_controller import CurveEditingController
from geoworkbench.project.geomechanics_controller import GeomechanicsController
from geoworkbench.project.pressure_comparison import (
    PressureEvaluationStatus,
    compare_hydrostatic_pressure,
    evaluate_hydrostatic_pressure,
)
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.curve_point_presentation import PRESSURE_OBSERVATION_PREFIX
from geoworkbench.storage.atomic_json import save_project
from geoworkbench.storage.project_codec import load_project


@pytest.fixture
def controller() -> GeomechanicsController:
    dataset = Dataset(
        "pressure-test", "Geomechanics pressures", DatasetKind.GIS, DepthDomain.MD,
        np.array([1007.0, 1012.0, 1017.0, 1022.0]),
    )
    dataset.add_index(DatasetIndex(
        "survey", "TVD", IndexType.TVD, IndexRole.DEPTH, "ft", np.array([990.0, 995.0, 1000.0, 1005.0]) / 0.3048,
    ))
    session = ProjectSession()
    session.add_dataset(dataset)
    return GeomechanicsController(session, dataset)


def _hydrostatic(
    controller: GeomechanicsController,
    *,
    basis: str | None = "absolute",
    datum: str = "RKB",
    tvd_source: str = "index:survey",
) -> None:
    controller.hydrostatic_pressure(
        tvd_source, datum=datum, basis=basis, fluid_density_kg_m3=1000.0,
        reference_tvd_m=1000.0, reference_pressure_mpa=8.0,
    )


def _import_observations(
    controller: GeomechanicsController, path: Path, *, tvd_source: str = "index:survey",
) -> None:
    path.write_text(
        "tvd_m,datum,pressure,unit,method,date,formation,phase,quality,source,basis\n"
        "990,RKB,7000,kPa,MDT,2026-01-01,Sand,water,accepted,Above reference,absolute\n"
        "1000.03,RKB,81,bar,MDT,2026-01-01,Sand,water,accepted,MDT probe,absolute\n"
        "1005,RKB,79.9,bar,RFT,2026-01-01,Sand,water,accepted,RFT probe,absolute\n"
        "1000,RKB,8000,kPa,DST,2026-01-01,Sand,water,accepted,DST interval,absolute\n"
        "1000,RKB,90,bar,RFT,2026-01-01,Sand,water,questionable,Questionable,absolute\n"
        "1030,RKB,90,bar,MDT,2026-01-01,Sand,water,rejected,Rejected,absolute\n",
        encoding="utf-8",
    )
    controller.import_formation_pressure(path, tvd_source, datum="RKB", maximum_offset_m=0.05)


@pytest.mark.parametrize("use_tvd_curve", [False, True])
def test_reports_tied_samples_and_roundtrips_without_editing_project(
    controller, tmp_path, use_tvd_curve,
) -> None:
    session = controller.session
    dataset = controller.dataset
    tvd_source = "index:survey"
    if use_tvd_curve:
        values = dataset.indexes["survey"].values.copy()
        curve = dataset.upsert_curve("TVD", values, unit="ft")
        tvd_source = f"curve:{curve.metadata.curve_id}"
    _hydrostatic(controller, datum="rkb", tvd_source=tvd_source)
    _import_observations(controller, tmp_path / "pressures.csv", tvd_source=tvd_source)
    original = {curve_id: curve.values.copy() for curve_id, curve in dataset.curves.items()}
    session.dirty = False

    result = compare_hydrostatic_pressure(dataset)

    assert result.status.value == "ready"
    assert result.basis == "absolute"
    assert result.datum.casefold() == "rkb"
    assert result.reference_tvd_m == 1000.0
    rows = {row.observation.source: row for row in result.rows}
    assert len(result.rows) == len(rows) == 4
    assert set(rows) == {"Above reference", "MDT probe", "RFT probe", "DST interval"}
    above = rows["Above reference"]
    assert above.profile_tvd_m == pytest.approx(990.0)
    assert above.observed_mpa == pytest.approx(7.0)
    assert above.calculated_mpa is None and above.residual_mpa is None
    mdt = rows["MDT probe"]
    assert mdt.observation.tvd_m == 1000.03
    assert mdt.profile_tvd_m == pytest.approx(1000.0)
    assert mdt.observed_mpa == pytest.approx(8.1)
    assert mdt.calculated_mpa == pytest.approx(8.0)
    assert mdt.residual_mpa == pytest.approx(0.1)
    assert rows["DST interval"].profile_tvd_m == mdt.profile_tvd_m
    assert rows["DST interval"].residual_mpa == pytest.approx(0.0)
    assert rows["RFT probe"].calculated_mpa == pytest.approx(8.04903325)
    assert rows["RFT probe"].residual_mpa == pytest.approx(7.99 - 8.04903325)
    assert not session.dirty
    assert dataset.curves.keys() == original.keys()
    for curve_id, values in original.items():
        np.testing.assert_array_equal(dataset.curves[curve_id].values, values)

    project_path = tmp_path / "pressure-test.geolog.json"
    save_project(session.project, project_path)
    restored = next(iter(load_project(project_path).wells.values())).datasets[dataset.dataset_id]
    assert compare_hydrostatic_pressure(restored) == result


@pytest.mark.parametrize(("basis", "status"), [(None, "basis_unspecified"), ("gauge", "basis_mismatch")])
def test_stops_when_pressure_bases_cannot_be_compared(controller, tmp_path, basis, status) -> None:
    _hydrostatic(controller, basis=basis)
    _import_observations(controller, tmp_path / "pressures.csv")
    result = compare_hydrostatic_pressure(controller.dataset)
    assert result.status.value == status
    assert result.rows == ()


@pytest.mark.parametrize("same_datum", [False, True])
def test_requires_matching_datum_and_tvd_source(controller, tmp_path, same_datum) -> None:
    # A numerically identical TVD index remains a distinct source.
    if same_datum:
        index = controller.dataset.indexes["survey"]
        controller.dataset.add_index(replace(index, index_id="other-survey", mnemonic="OTHER_TVD"))
        _hydrostatic(controller, tvd_source="index:other-survey")
    else:
        _hydrostatic(controller, datum="MSL")
    _import_observations(controller, tmp_path / "pressures.csv")

    result = compare_hydrostatic_pressure(controller.dataset)
    assert result.status.value == "depth_mismatch"
    assert result.rows == ()


def test_reports_missing_reference_and_missing_measurements(controller) -> None:
    assert compare_hydrostatic_pressure(None).status.value == "profile_missing"
    assert compare_hydrostatic_pressure(controller.dataset).status.value == "profile_missing"
    _hydrostatic(controller)
    assert compare_hydrostatic_pressure(controller.dataset).status.value == "observations_missing"


def test_legacy_observation_provenance_has_no_evaluation_assignment(controller, tmp_path) -> None:
    _hydrostatic(controller)
    _import_observations(controller, tmp_path / "pressures.csv")
    for curve in controller.dataset.curves.values():
        provenance = curve.metadata.provenance
        if not provenance.startswith(PRESSURE_OBSERVATION_PREFIX):
            continue
        prefix, separator, record_json = provenance.partition("{")
        record = json.loads(separator + record_json)
        for line in record["inputs"]["measurements"]:
            assert "reservoir_state" not in line["observation"]
            line["observation"].pop("role")
            line["observation"].pop("test_group")
        curve.metadata = replace(curve.metadata, provenance=prefix + json.dumps(record))

    result = compare_hydrostatic_pressure(controller.dataset)
    assert result.status.value == "ready"
    assert len(result.rows) == 4
    assert all(row.observation.role == "unspecified" for row in result.rows)
    assert evaluate_hydrostatic_pressure(result).status is PressureEvaluationStatus.CALIBRATION_MISSING


def test_evaluation_keeps_a_separate_group_even_at_the_anchor_depth(controller, tmp_path) -> None:
    _hydrostatic(controller)
    path = tmp_path / "partitioned.csv"
    path.write_text(
        "tvd_m,datum,pressure,unit,method,date,formation,phase,quality,source,basis,role,test_group\n"
        "1000,RKB,80,bar,MDT,2026-01-01,Sand,water,accepted,Reference,absolute,calibration,Run A\n"
        "1005,RKB,81,bar,MDT,2026-01-01,Sand,water,accepted,Same run,absolute,evaluation,run a\n"
        "1005,RKB,81,bar,RFT,2026-01-02,Shale,water,accepted,Other rock,absolute,evaluation,Run B\n"
        "1000,RKB,81,bar,RFT,2026-01-02,Sand,water,accepted,Repeat,absolute,evaluation,Run B\n"
        "1005,RKB,81,bar,DST,2026-01-02,Sand,oil,accepted,Other fluid,absolute,evaluation,Run C\n",
        encoding="utf-8",
    )
    controller.import_formation_pressure(path, "index:survey", datum="RKB", maximum_offset_m=0)
    session = controller.session
    project_path = tmp_path / "partitioned.geolog.json"
    save_project(session.project, project_path)
    restored = next(iter(load_project(project_path).wells.values())).datasets[controller.dataset.dataset_id]
    comparison = compare_hydrostatic_pressure(restored)
    result = evaluate_hydrostatic_pressure(comparison)

    assert result.status is PressureEvaluationStatus.READY
    assert result.reservoir_state is None
    assert result.excluded_by_state == 0
    (control,) = result.rows
    assert control.observation.source == "Repeat"
    assert control.residual_mpa == pytest.approx(0.1)

    assert evaluate_hydrostatic_pressure(replace(comparison, reference_pressure_mpa=8.2)).status is (
        PressureEvaluationStatus.CALIBRATION_MISSING
    )
    anchor = next(row for row in comparison.rows if row.observation.role == "calibration")
    no_phase = replace(anchor, observation=replace(anchor.observation, phase="unknown"))
    assert evaluate_hydrostatic_pressure(replace(comparison, rows=(no_phase, control))).status is (
        PressureEvaluationStatus.PHASE_UNKNOWN
    )


def test_evaluation_matches_reservoir_state_only_after_group_and_fluid_checks(
    controller, tmp_path,
) -> None:
    _hydrostatic(controller)
    path = tmp_path / "states.csv"
    path.write_text(
        "tvd_m,datum,pressure,unit,method,date,formation,phase,quality,source,basis,"
        "role,test_group,reservoir_state\n"
        "1000,RKB,80,bar,MDT,2026-01-02,Sand,gas,accepted,Anchor,absolute,calibration,A, Block/Jan \n"
        "1005,RKB,81,bar,MDT,2026-01-01,Sand,gas,accepted,Control,absolute,evaluation,B,block/jan\n"
        "1005,RKB,71,bar,RFT,2026-02-01,Sand,gas,accepted,Later,absolute,evaluation,C,Block/Feb\n"
        "1005,RKB,82,bar,DST,2026-01-01,Sand,gas,accepted,Unclear,absolute,evaluation,D,\n"
        "1000,RKB,81,bar,RFT,2026-01-02,Sand,gas,accepted,Same run,absolute,evaluation,A,Block/Jan\n"
        "1000,RKB,81,bar,DST,2026-01-01,Sand,unknown,accepted,No phase,absolute,evaluation,B,\n",
        encoding="utf-8",
    )
    controller.import_formation_pressure(path, "index:survey", datum="RKB", maximum_offset_m=0)
    project_path = tmp_path / "states.geolog.json"
    save_project(controller.session.project, project_path)
    well = next(iter(load_project(project_path).wells.values()))
    comparison = compare_hydrostatic_pressure(well.datasets[controller.dataset.dataset_id])
    assert len(comparison.rows) == 6

    result = evaluate_hydrostatic_pressure(comparison)
    assert result.status is PressureEvaluationStatus.READY
    assert result.reservoir_state == "Block/Jan"
    assert result.excluded_by_state == 2
    (control,) = result.rows
    assert control.observation.source == "Control"
    assert control.residual_mpa == pytest.approx(8.1 - 8.04903325)


@pytest.mark.parametrize(
    ("reference", "control", "expected_state"),
    [
        (None, "Early", ""),
        ("Early", None, "Early"),
        ("", "", ""),
        ("Unknown", "unknown", ""),
        ("Early", "Late", "Early"),
    ],
)
def test_evaluation_requires_explicit_matching_states_if_either_series_has_the_column(
    controller, tmp_path, reference, control, expected_state,
) -> None:
    _hydrostatic(controller)
    header = (
        "tvd_m,datum,pressure,unit,method,date,formation,phase,quality,source,basis,role,test_group"
    )
    for state, row in (
        (reference, "1000,RKB,80,bar,MDT,2026-01-01,Sand,gas,accepted,Anchor,absolute,calibration,A"),
        (control, "1005,RKB,81,bar,RFT,2026-01-01,Sand,gas,accepted,Control,absolute,evaluation,B"),
    ):
        path = tmp_path / "series.csv"
        content = (
            f"{header}\n{row}\n" if state is None else f"{header},reservoir_state\n{row},{state}\n"
        )
        path.write_text(content, encoding="utf-8")
        controller.import_formation_pressure(path, "index:survey", datum="RKB", maximum_offset_m=0)

    comparison = compare_hydrostatic_pressure(controller.dataset)
    assert len(comparison.rows) == 2
    result = evaluate_hydrostatic_pressure(comparison)
    assert result.status is PressureEvaluationStatus.RESERVOIR_STATE_UNVERIFIED
    assert result.reservoir_state == expected_state
    assert result.excluded_by_state == 1
    assert result.rows == ()


def test_rejects_manually_edited_reference(controller, tmp_path) -> None:
    _hydrostatic(controller)
    _import_observations(controller, tmp_path / "pressures.csv")
    curve = controller.dataset.curve_by_mnemonic("GEO_PH")
    assert curve is not None
    CurveEditingController(controller.session).edit_curve(
        curve.metadata.curve_id, np.array([2], dtype=np.int64), np.array([20.0]),
    )

    result = compare_hydrostatic_pressure(controller.dataset)
    assert result.status.value == "profile_unverified"
    assert result.rows == ()


@pytest.mark.parametrize("duplicate_method", [False, True])
def test_rejects_tampered_or_ambiguous_observed_curve(controller, tmp_path, duplicate_method) -> None:
    _hydrostatic(controller)
    _import_observations(controller, tmp_path / "pressures.csv")
    dataset = controller.dataset
    curve = dataset.curve_by_mnemonic("GEO_POBS_MDT")
    assert curve is not None
    if duplicate_method:
        copy = dataset.upsert_curve(
            "ALIAS", curve.values.copy(), unit="MPa", provenance=curve.metadata.provenance,
        )
        copy.metadata = replace(copy.metadata, canonical_mnemonic="GEO_POBS_MDT")
    else:
        curve.values[2] = 20.0

    result = compare_hydrostatic_pressure(dataset)
    assert result.status.value == "observations_unverified"
    assert result.rows == ()
