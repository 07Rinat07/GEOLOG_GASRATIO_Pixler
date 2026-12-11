import numpy as np
from PySide6.QtWidgets import QDialog, QFileDialog

from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
from geoworkbench.project.geomechanics_controller import GeomechanicsController
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui.directional_survey_dialog import DirectionalSurveyDialog
from geoworkbench.ui.main_window import MainWindow


def test_dialog_reports_validation_then_saves_calculated_tvd(qapp, monkeypatch, tmp_path) -> None:
    session = ProjectSession()
    dataset = Dataset(
        "survey", "Survey", DatasetKind.GIS, DepthDomain.MD, np.array([10.0, 12.5, 15.0, 20.0]),
    )
    session.add_dataset(dataset)
    session.dirty = False
    dialog = DirectionalSurveyDialog(
        GeomechanicsController(session, dataset), language=AppLanguage.EN,
    )
    path = tmp_path / "stations.csv"
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(path), "CSV (*.csv)"))
    dialog._choose_file()
    assert dialog.survey_file.text() == path.name
    dialog.datum.setText(" KB ")
    dialog._calculate()
    assert "first survey station" in dialog.error_label.text()

    dialog.reference_tvd.setText("-2,5")
    dialog.maximum_gap.setText("0")
    dialog._calculate()
    assert "positive station spacing" in dialog.error_label.text()

    dialog.maximum_gap.clear()
    header = "md,md_unit,inclination_deg,azimuth_deg\n"
    path.write_text(header + "10,m,0,0\n15,ft,0,0\n", encoding="utf-8")
    dialog._calculate()
    assert "CSV row 3" in dialog.error_label.text()
    assert dialog.result_profile is None and not session.dirty
    assert not dataset.curves

    path.write_text(header + "10,m,0,0\n15,m,0,0\n", encoding="utf-8")
    dialog._calculate()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.result_profile is not None
    assert dialog.result_profile.valid_samples == 3
    assert session.dirty
    curve = dataset.curve_by_mnemonic("TVD_SURVEY")
    assert curve is not None
    np.testing.assert_allclose(curve.values, [-2.5, 0.0, 2.5, np.nan])


def test_calculation_menu_uses_the_selected_dataset(qapp, monkeypatch, tmp_path) -> None:
    window = MainWindow()
    dataset = Dataset(
        "survey", "Survey", DatasetKind.GIS, DepthDomain.MD, np.array([10.0, 12.5, 15.0]),
    )
    window.session.add_dataset(dataset)
    path = tmp_path / "stations.csv"
    path.write_text("md,md_unit,inclination_deg,azimuth_deg\n10,m,0,0\n15,m,0,0\n", encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(path), "CSV (*.csv)"))

    def calculate(dialog: DirectionalSurveyDialog) -> int:
        dialog._choose_file()
        dialog.datum.setText("KB")
        dialog.reference_tvd.setText("10")
        dialog._calculate()
        return dialog.result()

    monkeypatch.setattr(DirectionalSurveyDialog, "exec", calculate)
    try:
        window.directional_survey_action.trigger()
        assert window.session.current_dataset is dataset and window.session.dirty
        assert "TVD_SURVEY" in window.statusBar().currentMessage()
        np.testing.assert_allclose(dataset.curve_by_mnemonic("TVD_SURVEY").values, dataset.depth)
    finally:
        window.session.dirty = False
        window.close()
