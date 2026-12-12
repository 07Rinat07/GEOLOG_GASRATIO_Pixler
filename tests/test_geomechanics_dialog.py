import json

import numpy as np
from PySide6.QtWidgets import QDialog

from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
from geoworkbench.project.geomechanics_controller import GeomechanicsController
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.localization import AppLanguage
from geoworkbench.storage.atomic_json import save_project
from geoworkbench.storage.project_codec import load_project
from geoworkbench.ui.geomechanics_dialog import GeomechanicsDialog
from geoworkbench.ui.main_window import MainWindow


def _add_dataset(session: ProjectSession) -> Dataset:
    dataset = Dataset("gis", "GIS", DatasetKind.GIS, DepthDomain.MD, np.array([0.0, 1500.0]))
    dataset.upsert_curve("TVD", np.array([0.0, 1000.0]), unit="m")
    dataset.upsert_curve("RHOB", np.array([2.5, 2.5]), unit="g/cm3")
    session.add_dataset(dataset)
    session.dirty = False
    return dataset


def test_profile_requires_explicit_calibration_and_accepts_local_decimal(qapp) -> None:
    session = ProjectSession()
    dataset = _add_dataset(session)
    dialog = GeomechanicsDialog(GeomechanicsController(session, dataset), language=AppLanguage.EN)
    assert dialog.windowTitle() == "Geomechanics profiles"
    dialog._calculate()
    assert "reference sample" in dialog.error_label.text()
    assert dialog.result_profile is None and not session.dirty

    dialog.vertical_datum.setText("KB")
    dialog.vertical_reference.setText("0")
    dialog.vertical_stress.setText("0,5")
    dialog.vertical_gap.setText("1000")
    dialog._calculate()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.result_profile.valid_samples == 2
    np.testing.assert_allclose(dataset.curve_by_mnemonic("GEO_SV").values, [0.5, 25.016625])


def test_calculation_menu_adds_hydrostatics_to_existing_tablet(qapp, monkeypatch) -> None:
    window = MainWindow()
    dataset = _add_dataset(window.session)
    window._show_current_dataset()
    previous_tracks = len(window.session.current_tablet_layout.tracks)

    def present(dialog: GeomechanicsDialog) -> int:
        dialog.tabs.setCurrentIndex(1)
        dialog.hydro_datum.setText("KB")
        dialog.hydro_reference.setText("0")
        dialog.hydro_pressure.setText("0")
        dialog.hydro_density.setText("1000")
        dialog.add_to_tablet.setChecked(True)
        dialog._calculate()
        return dialog.result()

    monkeypatch.setattr(GeomechanicsDialog, "exec", present)
    window.geomechanics_action.trigger()

    np.testing.assert_allclose(dataset.curve_by_mnemonic("GEO_PH").values, [0, 9.80665])
    tracks = window.session.current_tablet_layout.tracks
    assert len(tracks) == previous_tracks + 1
    assert tracks[-1].curve_mnemonics == ["GEO_PH"]
    assert window.tabs.currentWidget() is window.tablet_view
    window.session.dirty = False
    window.close()


def test_hydrostatic_pressure_basis_is_preserved_when_reopening_project(qapp, tmp_path) -> None:
    session = ProjectSession()
    dataset = _add_dataset(session)
    dialog = GeomechanicsDialog(GeomechanicsController(session, dataset), language=AppLanguage.EN)
    dialog.tabs.setCurrentIndex(1)
    assert dialog.hydro_basis.currentText() == "Unspecified"
    assert dialog.hydro_basis.currentData() is None
    assert dialog.hydro_basis.findData("gauge") >= 0
    absolute = dialog.hydro_basis.findData("absolute")
    assert absolute >= 0
    dialog.hydro_basis.setCurrentIndex(absolute)
    dialog.hydro_datum.setText("KB")
    dialog.hydro_reference.setText("0")
    dialog.hydro_pressure.setText("1")
    dialog.hydro_density.setText("1000")
    dialog._calculate()
    assert dialog.result() == QDialog.DialogCode.Accepted

    path = tmp_path / "hydrostatic-pressure.geolog.json"
    save_project(session.project, path)
    restored = next(iter(load_project(path).wells.values())).datasets[dataset.dataset_id]
    curve = restored.curve_by_mnemonic("GEO_PH")
    provenance = json.loads(curve.metadata.provenance.split(":", 3)[3])
    assert provenance["parameters"]["basis"] == "absolute"
    np.testing.assert_allclose(curve.values, [1.0, 10.80665])


def test_pressure_measurements_open_as_unconnected_observed_points(qapp, monkeypatch, tmp_path) -> None:
    window = MainWindow()
    dataset = _add_dataset(window.session)
    window._show_current_dataset()
    pressure_file = tmp_path / "survey.csv"
    pressure_file.write_text(
        "tvd_m,datum,pressure,unit,method,date,formation,phase,quality,source,basis\n"
        "1000,KB,120,bar,DST,2025-10-01,F1,gas,accepted,Test A,gauge\n",
        encoding="utf-8",
    )

    def present(dialog: GeomechanicsDialog) -> int:
        dialog.tabs.setCurrentIndex(3)
        dialog.pressure_datum.setText("KB")
        dialog.pressure_file.setText(str(pressure_file))
        dialog._calculate()
        return dialog.result()

    monkeypatch.setattr(GeomechanicsDialog, "exec", present)
    window.geomechanics_action.trigger()
    curve = dataset.curve_by_mnemonic("GEO_POBS_DST")
    item = window.curve_view._curve_items[curve.metadata.curve_id]
    assert window.tabs.currentWidget() is window.curve_view
    assert item.opts["symbol"] == "o" and item.opts["pen"] is None
    np.testing.assert_allclose(item.xData, [12.0])
    np.testing.assert_allclose(item.yData, [1500.0])
    assert not window.curve_view._curve_is_directly_editable(curve)
    window.session.dirty = False
    window.close()
