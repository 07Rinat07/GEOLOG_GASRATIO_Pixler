import numpy as np
from PySide6.QtWidgets import QDialogButtonBox

from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
from geoworkbench.project.nct_controller import NctCalculationController
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui.nct_dialog import NctCalculationDialog


def make_controller() -> NctCalculationController:
    dataset = Dataset(
        "dataset",
        "Well",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([1000.0, 1100.0, 1200.0, 1300.0]),
    )
    dataset.upsert_curve("DEXPC", np.array([1.0, 1.1, 1.2, 0.9]), unit="dimensionless")
    session = ProjectSession()
    session.add_dataset(dataset)
    return NctCalculationController(session)


def test_nct_dialog_calculates_and_localizes(qapp) -> None:
    dialog = NctCalculationDialog(make_controller(), 1000.0, 1300.0, language=AppLanguage.EN)
    dialog.bottom_input.setValue(1200.0)

    dialog._calculate()

    assert dialog.calculation_result is None
    assert "Confirm the calibration intervals" in dialog.summary.text()

    dialog.confirm_intervals.setChecked(True)

    dialog._calculate()

    assert dialog.calculation_result is not None
    assert dialog.calculation_result.calibration_points == 3
    assert dialog.windowTitle() == "Calibrate NCT from DEXPC"
    assert "3 points" in dialog.summary.text()
    assert dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).text() == "Build NCT"


def test_nct_dialog_saves_multiple_intervals_and_manual_exclusion(qapp) -> None:
    controller = make_controller()
    dialog = NctCalculationDialog(controller, 1000.0, 1300.0, language=AppLanguage.EN)
    dialog.confirm_intervals.setChecked(True)
    dialog.bottom_input.setValue(1100.0)
    dialog.minimum_points_input.setValue(2)
    dialog._append_interval()
    dialog.intervals.cellWidget(0, 1).setValue(1190.0)
    dialog.intervals.cellWidget(0, 2).setValue(1210.0)
    dialog._append_interval()
    dialog.intervals.cellWidget(1, 0).setCurrentIndex(1)
    dialog.intervals.cellWidget(1, 1).setValue(1090.0)
    dialog.intervals.cellWidget(1, 2).setValue(1110.0)

    dialog._calculate()

    assert dialog.calculation_result is not None
    np.testing.assert_array_equal(dialog.calculation_result.quality_codes, [1, 4, 1, 3])
