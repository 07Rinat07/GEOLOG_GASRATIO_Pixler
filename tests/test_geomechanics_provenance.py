from dataclasses import replace
import json

import numpy as np
import pytest

from geoworkbench.domain.models import (
    CalculationState,
    Dataset,
    DatasetIndex,
    DatasetKind,
    DepthDomain,
    IndexRole,
    IndexType,
)
from geoworkbench.project.geomechanics_controller import GeomechanicsController
from geoworkbench.project.nct_controller import NctCalculationController
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.geomechanics_provenance import (
    GeomechanicsProvenanceStatus as Status,
    geomechanics_provenance_status,
)
from geoworkbench.storage.atomic_json import save_project
from geoworkbench.storage.project_codec import load_project


@pytest.fixture
def example(tmp_path):
    dataset = Dataset(
        dataset_id="survey", name="Synthetic", kind=DatasetKind.GIS,
        depth_domain=DepthDomain.MD, depth=np.array([0.0, 500.0, 1000.0, 1500.0]),
    )
    dataset.add_index(DatasetIndex(
        "tvd", "TVD", IndexType.TVD, IndexRole.DEPTH, "m",
        np.array([0.0, 400.0, 800.0, 1200.0]),
    ))
    session = ProjectSession()
    session.add_dataset(dataset)
    controller = GeomechanicsController(session, dataset)
    density = dataset.upsert_curve("RHOB", np.full(4, 2.5), unit="g/cm³")
    compressional = dataset.upsert_curve("DTC", np.full(4, 76.2), unit="µs/ft")
    shear = dataset.upsert_curve("DTS", np.full(4, 400.0), unit="µs/m")
    tvd_curve = dataset.upsert_curve("TVD", dataset.indexes["tvd"].values.copy(), unit="m")
    controller.vertical_stress(
        "index:tvd", density.metadata.curve_id, datum="KB",
        reference_tvd_m=0.0, reference_stress_mpa=0.0, maximum_gap_m=400.0,
    )
    controller.hydrostatic_pressure(
        f"curve:{tvd_curve.metadata.curve_id}", datum="KB", fluid_density_kg_m3=1000.0,
        reference_tvd_m=0.0, reference_pressure_mpa=0.0,
    )
    controller.elastic_moduli(
        density.metadata.curve_id, compressional.metadata.curve_id, shear.metadata.curve_id,
    )
    pressure = tmp_path / "synthetic.csv"
    pressure.write_text(
        "tvd_m,datum,pressure,unit,method,date,formation,phase,quality,source,basis\n"
        "800,KB,125,bar,MDT,2026-01-01,F1,water,accepted,A,gauge\n"
        "1200,KB,150,bar,DST,2026-01-01,F2,water,accepted,B,gauge\n",
        encoding="utf-8",
    )
    controller.import_formation_pressure(pressure, "index:tvd", datum="KB", maximum_offset_m=0)
    dataset.upsert_curve("DEXPC", np.array([1.0, 1.1, 1.2, 1.3]), unit="dimensionless")
    dataset.upsert_curve(
        "DRILL_MODE", np.array([1.0, 3.0, 1.0, 1.0]), unit="code",
        provenance="calculation:drilling-mode:1.0",
    )
    NctCalculationController(session).calculate(0.0, 1500.0, exclude_not_drilling=True)
    return dataset, session


def _status(dataset, mnemonic):
    curve = dataset.curve_by_mnemonic(mnemonic)
    assert curve is not None
    return geomechanics_provenance_status(dataset, curve)


def test_calculated_and_observed_provenance_survives_project_save(example, tmp_path):
    dataset, session = example
    path = tmp_path / "pilot.geolog.json"
    save_project(session.project, path)
    restored = load_project(path).wells[session.current_well_id].datasets[dataset.dataset_id]
    expected_outputs = (
        "GEO_SV", "GEO_PH", "GEO_EDYN", "GEO_GDYN", "GEO_KDYN", "GEO_NUDYN",
        "GEO_POBS_MDT", "GEO_POBS_DST", "NCT", "DEXPC_NCT", "NCT_QC",
    )
    for item in (dataset, restored):
        assert {mnemonic: _status(item, mnemonic) for mnemonic in expected_outputs} == dict.fromkeys(
            expected_outputs, Status.CURRENT,
        )


def test_changes_in_source_values_units_and_index_type_are_detected(example):
    dataset, _ = example
    dataset.curve_by_mnemonic("DTS").values[2] = 410.0
    assert _status(dataset, "GEO_EDYN") is Status.CHANGED
    assert _status(dataset, "GEO_SV") is Status.CURRENT

    tvd_curve = dataset.curve_by_mnemonic("TVD")
    tvd_curve.metadata = replace(tvd_curve.metadata, unit="ft")
    assert _status(dataset, "GEO_PH") is Status.CHANGED

    dataset.indexes["tvd"].index_type = IndexType.MD
    assert _status(dataset, "GEO_SV") is Status.CHANGED
    assert _status(dataset, "GEO_POBS_MDT") is Status.CHANGED


def test_nct_checks_active_index_and_optional_mode_bytes(example):
    dataset, _ = example
    dataset.curve_by_mnemonic("DEXPC").state = CalculationState.FROZEN
    assert _status(dataset, "NCT") is Status.CURRENT
    mode = dataset.curve_by_mnemonic("DRILL_MODE")
    mode.values[1] = 1.0
    assert _status(dataset, "NCT_QC") is Status.CHANGED
    mode.values[1] = 3.0
    dataset.set_active_index("tvd")
    assert _status(dataset, "NCT") is Status.CHANGED
    assert _status(dataset, "GEO_SV") is Status.CHANGED


def test_pressure_points_binding_and_output_shape_are_checked(example):
    dataset, _ = example
    point = dataset.curve_by_mnemonic("GEO_POBS_MDT")
    point.values[2] += 0.25
    assert _status(dataset, "GEO_POBS_MDT") is Status.CHANGED
    assert _status(dataset, "GEO_POBS_DST") is Status.CURRENT

    hydro = dataset.curve_by_mnemonic("GEO_PH")
    hydro.values = hydro.values[:-1]
    assert _status(dataset, "GEO_PH") is Status.CHANGED


def test_hydrostatic_provenance_accepts_a_known_pressure_basis_and_legacy_curves(example):
    dataset, session = example
    hydro = dataset.curve_by_mnemonic("GEO_PH")
    assert _status(dataset, "GEO_PH") is Status.CURRENT
    controller = GeomechanicsController(session, dataset)
    controller.hydrostatic_pressure(
        "index:tvd", datum="KB", fluid_density_kg_m3=1000.0,
        reference_tvd_m=400.0, reference_pressure_mpa=1.0, basis="gauge",
    )
    assert _status(dataset, "GEO_PH") is Status.CURRENT
    prefix, delimiter, payload = hydro.metadata.provenance.partition("{")
    record = json.loads(delimiter + payload)
    assert record["parameters"]["basis"] == "gauge"
    assert hydro.values[1] == 1.0

    record["parameters"]["basis"] = "unrecognized"
    hydro.metadata = replace(hydro.metadata, provenance=prefix + json.dumps(record))
    assert _status(dataset, "GEO_PH") is Status.UNVERIFIED


def test_changed_states_or_detached_sources_are_distinct_from_invalid_provenance(example):
    dataset, _ = example
    density = dataset.curve_by_mnemonic("RHOB")
    dataset.curves.pop(density.metadata.curve_id)
    assert _status(dataset, "GEO_SV") is Status.CHANGED
    sv = dataset.curve_by_mnemonic("GEO_SV")
    raw_provenance = sv.metadata.provenance
    prefix, delimiter, payload = raw_provenance.partition("{")
    record = json.loads(delimiter + payload)
    record["inputs"]["bulk_density"]["sha256"] = "broken"
    sv.metadata = replace(sv.metadata, provenance=prefix + json.dumps(record))
    assert _status(dataset, "GEO_SV") is Status.UNVERIFIED

    nct = dataset.curve_by_mnemonic("NCT")
    nct.state = CalculationState.STALE
    assert _status(dataset, "NCT") is Status.CHANGED
    nct.metadata = replace(nct.metadata, provenance="calculation:nct.linear:v1")
    assert _status(dataset, "NCT") is Status.UNVERIFIED
