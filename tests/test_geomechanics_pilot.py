from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView

from geoworkbench.data.las_adapter import import_las
from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
from geoworkbench.project.geomechanics_controller import GeomechanicsController, tvd_sources
from geoworkbench.project.geomechanics_pilot import PilotCheckStatus, assess_geomechanics_pilot
from geoworkbench.project.integrity_test_journal import IntegrityTestJournal
from geoworkbench.project.nct_controller import NctCalculationController
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.localization import AppLanguage
from geoworkbench.storage.atomic_json import save_project
from geoworkbench.storage.project_codec import load_project
from geoworkbench.ui.geomechanics_pilot_dialog import GeomechanicsPilotDialog
from geoworkbench.ui.main_window import MainWindow

_SAMPLES = Path(__file__).resolve().parents[1] / "resources/samples/geomechanics"


def _prepare_pilot(*, split_density: bool = False, sv_datum: str = "RKB"):
    dataset = import_las(_SAMPLES / "pilot.synthetic.las", kind=DatasetKind.GIS)
    session = ProjectSession()
    well = session.add_dataset(dataset)
    controller = GeomechanicsController(session, dataset)
    tvd_id = next(iter(tvd_sources(dataset)))
    density = dataset.curve_by_mnemonic("RHOB")
    if split_density:
        density.values[2] = np.nan
    controller.vertical_stress(
        tvd_id,
        density.metadata.curve_id,
        datum=sv_datum,
        reference_tvd_m=1000.0,
        reference_stress_mpa=24.5,
        maximum_gap_m=1.0,
    )
    controller.hydrostatic_pressure(
        tvd_id,
        datum="RKB",
        fluid_density_kg_m3=1000,
        reference_tvd_m=0,
        reference_pressure_mpa=0,
    )
    controller.elastic_moduli(
        density.metadata.curve_id,
        dataset.curve_by_mnemonic("DTC").metadata.curve_id,
        dataset.curve_by_mnemonic("DTS").metadata.curve_id,
    )
    controller.import_formation_pressure(
        _SAMPLES / "formation-pressure.synthetic.csv",
        tvd_id,
        datum="RKB",
        maximum_offset_m=0.0,
    )
    NctCalculationController(session).calculate(1000.0, 1003.0)
    IntegrityTestJournal(session, well).import_csv(_SAMPLES / "integrity-tests.synthetic.csv")
    return session, well, dataset


def test_public_synthetic_workflow_yields_two_overlapping_pressure_points(tmp_path) -> None:
    session, well, dataset = _prepare_pilot()
    session.dirty = False
    path = tmp_path / "pilot.geolog.json"
    save_project(session.project, path)
    saved_well = load_project(path).wells[well.well_id]
    saved_dataset = saved_well.datasets[dataset.dataset_id]
    checks = {check.key: check for check in assess_geomechanics_pilot(saved_well, saved_dataset)}

    assert all(check.status is PilotCheckStatus.PRESENT for check in checks.values())
    assert checks["overlap"].count == checks["pressure"].count == 2
    assert checks["integrity"].count == 4
    assert not session.dirty


def test_changed_source_revokes_coverage_without_touching_the_existing_curves() -> None:
    session, well, dataset = _prepare_pilot()
    original_sv = dataset.curve_by_mnemonic("GEO_SV").values.copy()
    dataset.curve_by_mnemonic("RHOB").values[0] = 2.61
    session.dirty = False

    checks = {check.key: check for check in assess_geomechanics_pilot(well, dataset)}

    assert checks["vertical"].status is PilotCheckStatus.CHANGED
    assert checks["pressure"].status is PilotCheckStatus.PRESENT
    assert checks["overlap"].status is PilotCheckStatus.CHANGED
    np.testing.assert_array_equal(dataset.curve_by_mnemonic("GEO_SV").values, original_sv)
    assert not session.dirty


def test_partial_overlap_and_conflicting_datum_require_manual_review() -> None:
    for options, expected in (({"split_density": True}, 1), ({"sv_datum": "MSL"}, 0)):
        _, well, dataset = _prepare_pilot(**options)
        checks = {check.key: check for check in assess_geomechanics_pilot(well, dataset)}
        assert checks["pressure"].count == 2
        assert checks["overlap"].status is PilotCheckStatus.REVIEW
        assert checks["overlap"].count == expected


def test_project_loader_repairs_only_known_legacy_slowness_unit_corruption(tmp_path) -> None:
    session, well, dataset = _prepare_pilot()
    dts = dataset.curve_by_mnemonic("DTS")
    dts.metadata = replace(dts.metadata, unit="╡S/FT")
    path = tmp_path / "saved-unit.geolog.json"
    save_project(session.project, path)
    restored = load_project(path).wells[well.well_id].datasets[dataset.dataset_id]
    assert restored.curve_by_mnemonic("DTS").metadata.unit == "µS/FT"


def test_pilot_menu_switches_local_report_without_changing_active_dataset(
    qapp, monkeypatch, tmp_path,
) -> None:
    window = MainWindow()
    dataset = import_las(_SAMPLES / "pilot.synthetic.las", kind=DatasetKind.GIS)
    window.session.add_dataset(dataset)
    controller = GeomechanicsController(window.session, dataset)
    tvd_id = next(iter(tvd_sources(dataset)))
    controller.hydrostatic_pressure(
        tvd_id, datum="RKB", basis="gauge", fluid_density_kg_m3=1000.0,
        reference_tvd_m=1002.0, reference_pressure_mpa=10.0,
    )
    pressure_path = tmp_path / "partitioned.csv"
    pressure_path.write_text(
        "tvd_m,datum,pressure,unit,method,date,formation,phase,quality,source,basis,role,test_group\n"
        "1001,RKB,10.2,MPa,MDT,2026-01-01,Shale,water,accepted,Demo MDT 01,gauge,,\n"
        "1002,RKB,10,MPa,MDT,2026-01-01,Shale,water,accepted,Reference,gauge,calibration,Run 1\n"
        "1003,RKB,10.5,MPa,RFT,2026-01-02,Shale,water,accepted,Evaluation,gauge,evaluation,Run 2\n",
        encoding="utf-8",
    )
    controller.import_formation_pressure(pressure_path, tvd_id, datum="RKB", maximum_offset_m=0)
    time_log = Dataset("time-log", "Time series", DatasetKind.GTI, DepthDomain.TIME, np.arange(4.0))
    window.session.add_dataset(time_log)
    window.session.dirty = False

    def show(dialog: GeomechanicsPilotDialog) -> int:
        table = dialog.table
        assert dialog.dataset_selector.currentData() == time_log.dataset_id
        assert table.item(0, 0).data(Qt.ItemDataRole.UserRole) == "depth"
        assert table.item(0, 1).data(Qt.ItemDataRole.UserRole) == "missing"
        dialog.tabs.setCurrentWidget(dialog.pressure_page)
        pressure = dialog.pressure_table
        assert pressure.rowCount() == 0
        dialog.dataset_selector.setCurrentIndex(
            dialog.dataset_selector.findData(dataset.dataset_id)
        )
        assert table.item(0, 1).data(Qt.ItemDataRole.UserRole) == "present"
        assert pressure.editTriggers() == QAbstractItemView.EditTrigger.NoEditTriggers
        assert pressure.rowCount() == 3
        assert pressure.item(0, 0).text() == "MDT"
        assert "Demo MDT 01" in pressure.item(0, 0).toolTip()
        assert pressure.item(0, 5).text() == ""
        assert pressure.item(2, 5).data(Qt.ItemDataRole.UserRole) == pytest.approx(0.49019335)
        dialog.evaluation_only.setChecked(True)
        assert pressure.rowCount() == 1
        assert "reservoir_state" in dialog.pressure_status.text()
        assert "Run 2" in pressure.item(0, 0).toolTip()
        assert pressure.item(0, 5).data(Qt.ItemDataRole.UserRole) == pytest.approx(0.49019335)
        dialog.dataset_selector.setCurrentIndex(dialog.dataset_selector.findData(time_log.dataset_id))
        assert pressure.rowCount() == 0
        return dialog.result()

    monkeypatch.setattr(GeomechanicsPilotDialog, "exec", show)
    window.geomechanics_pilot_action.trigger()
    assert window.session.current_dataset is time_log
    assert not window.session.dirty
    window.close()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_pressure_evaluation_reports_state_and_preserves_all_measurements(qapp, language) -> None:
    dataset = import_las(_SAMPLES / "pilot.synthetic.las", kind=DatasetKind.GIS)
    session = ProjectSession()
    well = session.add_dataset(dataset)
    controller = GeomechanicsController(session, dataset)
    tvd_id = next(iter(tvd_sources(dataset)))
    controller.hydrostatic_pressure(
        tvd_id, datum="RKB", basis="absolute", fluid_density_kg_m3=100.0,
        reference_tvd_m=1000.0, reference_pressure_mpa=10.0,
    )
    controller.import_formation_pressure(
        _SAMPLES / "pressure-evaluation.synthetic.csv", tvd_id, datum="RKB", maximum_offset_m=0,
    )
    session.dirty = False
    dialog = GeomechanicsPilotDialog(well, dataset, language=language)
    try:
        dialog.tabs.setCurrentWidget(dialog.pressure_page)
        table = dialog.pressure_table
        assert table.rowCount() == 4
        assert "Demo/2026-10/depleted" in table.item(2, 0).toolTip()
        dialog.evaluation_only.setChecked(True)
        assert table.rowCount() == 1
        assert "Run B" in table.item(0, 0).toolTip()
        assert table.item(0, 5).data(Qt.ItemDataRole.UserRole) == pytest.approx(0.00103867)
        note = dialog.localizer.text(
            "geomechanics_pilot.evaluation_state_summary",
            state="Demo/2026-01/preproduction", excluded=2,
        )
        assert note in dialog.pressure_status.text()
        dialog.evaluation_only.setChecked(False)
        assert table.rowCount() == 4
        assert note not in dialog.pressure_status.text()
        assert not session.dirty
    finally:
        dialog.close()
