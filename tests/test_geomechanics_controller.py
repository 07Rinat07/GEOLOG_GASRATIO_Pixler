import json

import numpy as np
import pytest

from geoworkbench.domain.models import Dataset, DatasetIndex, DatasetKind, DepthDomain, IndexRole, IndexType
from geoworkbench.project.geomechanics_controller import GeomechanicsController, GeomechanicsInputError
from geoworkbench.project.curve_editing_controller import CurveEditingController
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.curve_point_presentation import PRESSURE_OBSERVATION_PREFIX
from geoworkbench.storage.atomic_json import save_project
from geoworkbench.storage.project_codec import load_project


def _controller() -> tuple[GeomechanicsController, str]:
    dataset = Dataset("well-log", "Integration log", DatasetKind.GIS, DepthDomain.MD, np.array([0, 500, 1500]))
    dataset.add_index(DatasetIndex(
        "survey", "TVD", IndexType.TVD, IndexRole.DEPTH, "ft", np.array([0, 500, 1000]) / 0.3048,
    ))
    density = dataset.upsert_curve("RHOB", np.array([2.5, 2.5, 2.5]), unit="g/cm³", provenance="source")
    session = ProjectSession()
    session.add_dataset(dataset)
    session.dirty = False
    return GeomechanicsController(session, dataset), density.metadata.curve_id


def test_vertical_stress_uses_survey_convert_units_and_roundtrip(tmp_path) -> None:
    controller, density_id = _controller()
    result = controller.vertical_stress(
        "index:survey", density_id, datum="KB",
        reference_tvd_m=0.0, reference_stress_mpa=0.0, maximum_gap_m=500.0,
    )
    assert result.mnemonics == ("GEO_SV",)
    assert result.valid_samples == 3
    output = controller.dataset.curve_by_mnemonic("GEO_SV")
    np.testing.assert_allclose(output.values, [0, 12.2583125, 24.516625])
    assert controller.session.dirty
    provenance = json.loads(output.metadata.provenance.split(":", 3)[3])
    assert provenance["parameters"]["datum"] == "KB"
    assert provenance["inputs"]["tvd"]["unit"] == "ft"
    assert provenance["inputs"]["bulk_density"]["id"] == density_id
    assert len(provenance["inputs"]["bulk_density"]["sha256"]) == 64

    output_id = output.metadata.curve_id
    controller.vertical_stress(
        "index:survey", density_id, datum="KB",
        reference_tvd_m=0.0, reference_stress_mpa=2.0, maximum_gap_m=500.0,
    )
    assert output.metadata.curve_id == output_id and output.version == 2
    assert json.loads(output.metadata.provenance.split(":", 3)[3])["parameters"]["reference_stress_mpa"] == 2
    path = tmp_path / "geomechanics.geolog.json"
    save_project(controller.session.project, path)
    saved = load_project(path)
    restored = next(iter(saved.wells.values())).datasets[controller.dataset.dataset_id]
    stored_curve = restored.curve_by_mnemonic("GEO_SV")
    assert stored_curve.metadata.provenance == output.metadata.provenance
    np.testing.assert_allclose(stored_curve.values, output.values)
    np.testing.assert_array_equal(restored.curves[density_id].values, [2.5] * 3)


def test_hydrostatics_uses_explicit_tvd_curve_and_is_distinct_from_pressure_measurements() -> None:
    controller, _ = _controller()
    tvd = controller.dataset.upsert_curve("TVD", np.array([0, 400, 900]), unit="m")
    result = controller.hydrostatic_pressure(
        f"curve:{tvd.metadata.curve_id}", datum="Ground level",
        fluid_density_kg_m3=1000.0, reference_tvd_m=100.0, reference_pressure_mpa=0.0,
    )
    assert result.mnemonics == ("GEO_PH",) and result.valid_samples == 2
    curve = controller.dataset.curve_by_mnemonic("GEO_PH")
    np.testing.assert_allclose(curve.values, [np.nan, 2.941995, 7.84532])
    assert "basis" not in json.loads(curve.metadata.provenance.split(":", 3)[3])["parameters"]


def test_hydrostatic_pressure_basis_is_checked_before_publishing() -> None:
    controller, _ = _controller()
    with pytest.raises(GeomechanicsInputError, match="invalid_hydro_basis"):
        controller.hydrostatic_pressure(
            "index:survey", datum="KB", fluid_density_kg_m3=1000.0,
            reference_tvd_m=0.0, reference_pressure_mpa=1.0, basis="unrecognized",
        )
    assert controller.dataset.curve_by_mnemonic("GEO_PH") is None
    assert not controller.session.dirty


def test_no_fallback_from_md_and_time_axis_does_not_mutate_project() -> None:
    controller, density_id = _controller()
    with pytest.raises(GeomechanicsInputError, match="missing_tvd"):
        controller.vertical_stress(
            f"index:{controller.dataset.active_index_id}", density_id, datum="KB",
            reference_tvd_m=0.0, reference_stress_mpa=0.0, maximum_gap_m=500.0,
        )
    controller.dataset.add_index(DatasetIndex(
        "time", "TIME", IndexType.RELATIVE_TIME, IndexRole.TIME, "s", np.arange(3),
    ), make_active=True)
    with pytest.raises(GeomechanicsInputError, match="depth_only"):
        controller.hydrostatic_pressure(
            "index:survey", datum="KB", fluid_density_kg_m3=1000.0,
            reference_tvd_m=0.0, reference_pressure_mpa=0.0,
        )
    assert not controller.session.dirty
    assert list(controller.dataset.curves) == [density_id]


def _sonics(
    controller: GeomechanicsController,
    compressional_unit: str = "µs/ft",
    shear_unit: str = "µs/m",
    shear_slowness: float = 400.0,
) -> tuple[str, str]:
    compressional = controller.dataset.upsert_curve(
        "DTC", np.array([76.2, 76.2, 0]), unit=compressional_unit,
    )
    shear = controller.dataset.upsert_curve("DTS", np.full(3, shear_slowness), unit=shear_unit)
    return compressional.metadata.curve_id, shear.metadata.curve_id


@pytest.mark.parametrize(
    ("compressional_unit", "shear_unit", "shear_slowness"),
    [("µs/ft", "µs/m", 400.0), ("US/F", "US/F", 121.92)],
)
def test_dynamic_moduli_resolve_independent_sonic_units_and_preserve_invalid_sample(
    compressional_unit: str, shear_unit: str, shear_slowness: float,
) -> None:
    controller, density_id = _controller()
    p_id, s_id = _sonics(controller, compressional_unit, shear_unit, shear_slowness)
    with pytest.raises(GeomechanicsInputError, match="wave_types"):
        controller.elastic_moduli(density_id, p_id, p_id)

    result = controller.elastic_moduli(density_id, p_id, s_id)
    assert result.valid_samples == 2
    shear_modulus = controller.dataset.curve_by_mnemonic("GEO_GDYN")
    assert shear_modulus.metadata.unit == "GPa"
    np.testing.assert_allclose(shear_modulus.values, [15.625, 15.625, np.nan])


def test_profile_creation_checks_all_conflicts_before_publishing() -> None:
    controller, density_id = _controller()
    p_id, s_id = _sonics(controller)
    source = controller.dataset.upsert_curve("GEO_NUDYN", np.array([0.1] * 3), unit="1", provenance="source")
    with pytest.raises(GeomechanicsInputError, match="output_conflict"):
        controller.elastic_moduli(density_id, p_id, s_id)
    assert controller.dataset.curve_by_mnemonic("GEO_EDYN") is None
    assert source.version == 1 and not controller.session.dirty
    np.testing.assert_array_equal(source.values, [0.1] * 3)


def test_formation_pressure_keeps_source_records_and_prevents_point_edits(tmp_path) -> None:
    controller, _ = _controller()
    path = tmp_path / "measurements.csv"
    header = "tvd_m,datum,pressure,unit,method,date,formation,phase,quality,source,basis\n"
    path.write_text(
        header + "1000,KB,245,bar,MDT,2025-10-01,F1,water,accepted,Test A,gauge\n"
        "800,KB,20,MPa,MDT,2025-10-01,F2,unknown,questionable,Test B,gauge\n",
        encoding="utf-8",
    )
    result = controller.import_formation_pressure(
        path, "index:survey", datum="KB", maximum_offset_m=0,
    )
    assert (result.mnemonics, result.valid_samples, result.total_samples) == (("GEO_POBS_MDT",), 1, 2)
    curve = controller.dataset.curve_by_mnemonic("GEO_POBS_MDT")
    np.testing.assert_allclose(curve.values, [np.nan, np.nan, 24.5])
    stored = json.loads(curve.metadata.provenance.removeprefix(PRESSURE_OBSERVATION_PREFIX))
    assert stored["parameters"]["basis"] == "gauge"
    assert stored["inputs"]["measurements"][0]["observation"]["unit"] == "bar"
    assert stored["inputs"]["measurements"][1]["sample_index"] is None

    with pytest.raises(GeomechanicsInputError, match="pressure_already_exists"):
        controller.import_formation_pressure(path, "index:survey", datum="KB", maximum_offset_m=0)
    with pytest.raises(ValueError, match="защищён"):
        CurveEditingController(controller.session).edit_curve(
            curve.metadata.curve_id, np.array([2]), np.array([25.0]),
        )
    path.write_text(
        header + "500,KB,120,bar,RFT,2025-10-02,F1,water,accepted,Test C,absolute\n",
        encoding="utf-8",
    )
    with pytest.raises(GeomechanicsInputError, match="pressure_basis_conflict"):
        controller.import_formation_pressure(path, "index:survey", datum="KB", maximum_offset_m=0)
    assert controller.dataset.curve_by_mnemonic("GEO_POBS_RFT") is None

    saved_path = tmp_path / "pressure.geolog.json"
    save_project(controller.session.project, saved_path)
    reopened = next(iter(load_project(saved_path).wells.values())).datasets[controller.dataset.dataset_id]
    assert reopened.curve_by_mnemonic("GEO_POBS_MDT").metadata.provenance == curve.metadata.provenance
