from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pytest

from geoworkbench.data.las_adapter import import_las
from geoworkbench.domain.models import DatasetKind
from geoworkbench.project.curve_editing_controller import CurveEditingController
from geoworkbench.project.directional_survey import DirectionalSurveyCsvError, load_directional_survey
from geoworkbench.project.geomechanics_controller import (
    GeomechanicsController,
    GeomechanicsInputError,
    tvd_sources,
)
from geoworkbench.project.geomechanics_pilot import PilotCheckStatus, assess_geomechanics_pilot
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.geomechanics_provenance import (
    GeomechanicsProvenanceStatus,
    SURVEY_TVD_MNEMONIC,
    SURVEY_TVD_PREFIX,
    geomechanics_provenance_status,
)
from geoworkbench.storage.atomic_json import save_project
from geoworkbench.storage.project_codec import load_project

_SAMPLES = Path(__file__).resolve().parents[1] / "resources/samples/geomechanics"
_STATIONS = _SAMPLES / "directional-survey.synthetic.csv"
_HEADER = "md,md_unit,inclination_deg,azimuth_deg\n"


def _controller() -> GeomechanicsController:
    dataset = import_las(_SAMPLES / "pilot.synthetic.las", kind=DatasetKind.GIS)
    session = ProjectSession()
    session.add_dataset(dataset)
    session.dirty = False
    return GeomechanicsController(session, dataset)


def test_survey_roundtrip_and_geomechanics_check_same_datum(tmp_path) -> None:
    controller = _controller()
    dataset = controller.dataset
    raw_tvd = dataset.curve_by_mnemonic("TVD")
    expected_tvd = raw_tvd.values.copy()
    active_id = dataset.active_index_id
    result = controller.import_directional_survey(
        _STATIONS, datum="RKB", reference_tvd_m=1000, maximum_gap_m=None,
    )
    assert (result.mnemonics, result.valid_samples, result.total_samples) == (("TVD_SURVEY",), 5, 5)
    assert dataset.active_index_id == active_id
    survey = dataset.curve_by_mnemonic(SURVEY_TVD_MNEMONIC)
    np.testing.assert_allclose(survey.values, expected_tvd, atol=1e-10, rtol=0)
    np.testing.assert_array_equal(raw_tvd.values, expected_tvd)
    survey_record = json.loads(survey.metadata.provenance.removeprefix(SURVEY_TVD_PREFIX))
    assert survey_record["inputs"]["survey"]["sha256"] == sha256(_STATIONS.read_bytes()).hexdigest()
    assert survey_record["active_index"]["id"] == active_id

    survey_id = f"curve:{survey.metadata.curve_id}"
    assert survey_id in tvd_sources(dataset)
    with pytest.raises(GeomechanicsInputError, match="survey_datum_conflict"):
        controller.hydrostatic_pressure(
            survey_id, datum="GL", fluid_density_kg_m3=1000, reference_tvd_m=0,
            reference_pressure_mpa=0,
        )
    assert dataset.curve_by_mnemonic("GEO_PH") is None
    with pytest.raises(ValueError, match="TVD"):
        CurveEditingController(controller.session).edit_curve(
            survey.metadata.curve_id, np.array([1]), np.array([1000.0]),
        )
    density = dataset.curve_by_mnemonic("RHOB")
    controller.vertical_stress(
        survey_id, density.metadata.curve_id, datum="rkb", reference_tvd_m=1000,
        reference_stress_mpa=24.5, maximum_gap_m=1.1,
    )
    controller.import_formation_pressure(
        _SAMPLES / "formation-pressure.synthetic.csv", survey_id, datum="RKB", maximum_offset_m=0,
    )
    controller.session.dirty = False
    original_version = survey.version
    assert controller.import_directional_survey(
        _STATIONS, datum="RKB", reference_tvd_m=1000, maximum_gap_m=None,
    ) == result
    assert survey.version == original_version and not controller.session.dirty
    path = tmp_path / "survey.geolog.json"
    save_project(controller.session.project, path)
    well = next(iter(load_project(path).wells.values()))
    restored = well.datasets[dataset.dataset_id]
    survey = restored.curve_by_mnemonic(SURVEY_TVD_MNEMONIC)
    assert survey_id in tvd_sources(restored)
    assert geomechanics_provenance_status(restored, survey) is GeomechanicsProvenanceStatus.CURRENT
    checks = {check.key: check for check in assess_geomechanics_pilot(well, restored)}
    assert checks["vertical"].status is checks["pressure"].status is PilotCheckStatus.PRESENT
    assert checks["overlap"].status is PilotCheckStatus.PRESENT
    assert checks["overlap"].count == 2

    restored.set_active_index(active_id)
    restored.active_index.values[1] += 0.25
    assert survey_id not in tvd_sources(restored)
    checks = {check.key: check for check in assess_geomechanics_pilot(well, restored)}
    assert checks["vertical"].status is checks["pressure"].status is PilotCheckStatus.CHANGED


def test_partial_survey_is_current_after_roundtrip_and_rejects_edited_output(tmp_path) -> None:
    controller = _controller()
    dataset = controller.dataset
    result = controller.import_directional_survey(
        _STATIONS, datum="RKB", reference_tvd_m=1000, maximum_gap_m=2,
    )
    assert result.valid_samples == 3
    path = tmp_path / "partial-survey.geolog.json"
    save_project(controller.session.project, path)
    restored = next(iter(load_project(path).wells.values())).datasets[dataset.dataset_id]
    survey = restored.curve_by_mnemonic(SURVEY_TVD_MNEMONIC)
    np.testing.assert_allclose(survey.values, [1000, 1001, 1002, np.nan, np.nan])
    assert geomechanics_provenance_status(restored, survey) is GeomechanicsProvenanceStatus.CURRENT
    survey.values[-1] = 1500.0
    assert geomechanics_provenance_status(restored, survey) is GeomechanicsProvenanceStatus.CHANGED
    assert f"curve:{survey.metadata.curve_id}" not in tvd_sources(restored)


def test_unrelated_curve_is_never_replaced_and_failed_coverage_does_not_mark_dirty() -> None:
    controller = _controller()
    dataset = controller.dataset
    source = dataset.upsert_curve("TVD_SURVEY", np.arange(5.0), unit="m", provenance="source")
    with pytest.raises(GeomechanicsInputError, match="survey_no_overlap"):
        controller.import_directional_survey(
            _STATIONS, datum="RKB", reference_tvd_m=1000.0, maximum_gap_m=0.5,
        )
    with pytest.raises(GeomechanicsInputError, match="output_conflict"):
        controller.import_directional_survey(
            _STATIONS, datum="RKB", reference_tvd_m=1000.0, maximum_gap_m=None,
        )
    assert source.version == 1 and not controller.session.dirty
    np.testing.assert_array_equal(source.values, np.arange(5.0))


@pytest.mark.parametrize("bad_row", ["1,m,10,20", "20,ft,10,20", "20,m,NaN,20", "20,m,10,361"])
def test_invalid_survey_row_rejected_with_line_number(tmp_path, bad_row) -> None:
    path = tmp_path / "invalid.csv"
    path.write_text(_HEADER + f"1,m,10,20\n{bad_row}\n", encoding="utf-8")
    with pytest.raises(DirectionalSurveyCsvError, match="csv_row") as caught:
        load_directional_survey(path)
    assert caught.value.values == {"line": 3}


def test_survey_csv_converts_feet_and_accepts_bom(tmp_path) -> None:
    path = tmp_path / "survey-ft.csv"
    path.write_text(_HEADER + "0,ft,10,360\n100,ft,12,0\n", encoding="utf-8-sig")
    survey = load_directional_survey(path)
    assert survey.source_unit == "ft"
    np.testing.assert_allclose(survey.md_m, [0, 30.48])
