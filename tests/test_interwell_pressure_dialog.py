from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QPushButton
from shiboken6 import delete

from geoworkbench.data.las_adapter import import_las
from geoworkbench.domain.models import DatasetKind
from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui.interwell_pressure_dialog import InterwellPressureDialog
from geoworkbench.ui.main_window import MainWindow


_SAMPLES = Path(__file__).resolve().parents[1] / "resources/samples/geomechanics"


@pytest.fixture
def pressure_dialog(qapp):
    dialogs = []

    def create(*args, **kwargs):
        dialog = InterwellPressureDialog(*args, **kwargs)
        dialogs.append(dialog)
        return dialog

    yield create
    for dialog in reversed(dialogs):
        dialog.close()
        delete(dialog)


def _fill(dialog, *, monitor=True, uncertainty=True):
    dialog.use_monitor.setChecked(monitor)
    for role, name in (("reference", "A"), ("control", "B"), ("monitor", "C")):
        if role != "monitor" or monitor:
            dialog.names[role].setEditText(name)
            dialog.files[role].setText(str(_SAMPLES / f"interwell-{role}.synthetic.csv"))
    dialog.density.setText("100")
    dialog.use_uncertainty.setChecked(uncertainty)
    if uncertainty:
        dialog.std_fields["pressure_std"].setText("10")
        dialog.std_fields["depth_std"].setText("0,5")
        dialog.std_fields["density_std"].setText("5")


def _assert_cleared(dialog):
    assert dialog.results.isHidden()
    assert all(not field.text() for field in dialog.values.values())
    assert not dialog.chart.accessibleDescription()
    assert not dialog.chart.toolTip()
    assert not dialog.uncertainty.text()
    assert not dialog.summary.text()
    assert not dialog.note.text()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_dated_comparison_and_uncertainty_use_the_selected_language(qapp, pressure_dialog, language):
    dialog = pressure_dialog(language=language)
    _fill(dialog)
    dialog.compare_button.click()
    assert not dialog.error_label.text()
    assert not dialog.results.isHidden()
    decimal = "." if language == AppLanguage.EN else ","
    assert "-2" in dialog.summary.text()
    assert "Block/late" in dialog.summary.text() and "Block/early" in dialog.summary.text()
    assert dialog.values["difference"].text().startswith(f"+2{decimal}004903325 ")
    assert dialog.values["change"].text().startswith("+2 ")
    assert dialog.values["residual"].text().startswith(f"+0{decimal}004903325 ")
    assert f"17{decimal}336" in dialog.uncertainty.text()
    assert f"20{decimal}014" in dialog.uncertainty.text()
    assert dialog.note.text() == dialog.localizer.text("interwell.monitored")
    assert len(dialog.chart.accessibleDescription().splitlines()) == 4
    assert dialog.chart.accessibleDescription().startswith("2024-02-28")

    dialog.use_monitor.setChecked(False)
    _assert_cleared(dialog)
    assert not dialog.files["monitor"].isEnabled()
    dialog.compare_button.click()
    assert not dialog.error_label.text()
    assert dialog.values["change"].text() == dialog.values["residual"].text() == "—"
    assert f"10{decimal}027" in dialog.uncertainty.text()
    assert f"14{decimal}161" in dialog.uncertainty.text()
    assert dialog.note.text() == dialog.localizer.text("interwell.no_monitor")
    assert len(dialog.chart.accessibleDescription().splitlines()) == 2
    dialog.use_uncertainty.setChecked(False)
    _assert_cleared(dialog)
    dialog.compare_button.click()
    assert dialog.uncertainty.isHidden()
    assert not dialog.uncertainty.text()


def test_each_input_invalidates_the_chart_and_result_before_recalculation(qapp, pressure_dialog):
    dialog = pressure_dialog()
    _fill(dialog)
    for field in (dialog.density, *dialog.files.values(), *dialog.std_fields.values()):
        dialog.compare_button.click()
        assert dialog.chart.accessibleDescription()
        saved = field.text()
        field.clear()
        _assert_cleared(dialog)
        dialog.compare_button.click()
        assert dialog.error_label.text()
        _assert_cleared(dialog)
        field.setText(saved)
    for name in dialog.names.values():
        dialog.compare_button.click()
        assert dialog.chart.accessibleDescription()
        saved = name.currentText()
        name.setEditText("")
        _assert_cleared(dialog)
        dialog.compare_button.click()
        assert dialog.error_label.text()
        name.setEditText(saved)


def test_bad_history_never_falls_back_to_an_uncorrected_result(qapp, pressure_dialog, tmp_path):
    dialog = pressure_dialog()
    _fill(dialog)
    history = tmp_path / "history.csv"
    original = Path(dialog.files["monitor"].text()).read_text(encoding="utf-8")
    history.write_text(original, encoding="utf-8")
    dialog.files["monitor"].setText(str(history))
    dialog.compare_button.click()
    assert dialog.chart.accessibleDescription()
    history.write_text(original.replace("Block/early", "Other"), encoding="utf-8")
    dialog.compare_button.click()
    _assert_cleared(dialog)
    assert "состояние" in dialog.error_label.text()
    assert str(tmp_path) not in dialog.error_label.text()


def test_unreadable_csv_identifies_the_station_without_disclosing_the_path(qapp, pressure_dialog, tmp_path):
    dialog = pressure_dialog()
    _fill(dialog)
    dialog.files["control"].setText(str(tmp_path / "missing.csv"))
    dialog.compare_button.click()
    _assert_cleared(dialog)
    assert dialog.localizer.text("interwell.control") in dialog.error_label.text()
    assert str(tmp_path) not in dialog.error_label.text()


def test_mixed_control_has_an_explicit_warning_and_plain_text_state(qapp, pressure_dialog, tmp_path):
    dialog = pressure_dialog()
    _fill(dialog, monitor=False, uncertainty=False)
    control = tmp_path / "mixed.csv"
    original = Path(dialog.files["control"].text()).read_text(encoding="utf-8")
    control.write_text(
        original.replace(",gas,", ",unknown,").replace("Block/early", "<i>early</i>"),
        encoding="utf-8",
    )
    dialog.files["control"].setText(str(control))
    dialog.compare_button.click()
    assert dialog.localizer.text("interwell.unknown_phase") in dialog.note.text()
    assert dialog.summary.textFormat() == Qt.TextFormat.PlainText
    assert "<i>early</i>" in dialog.summary.text()
    assert dialog.values["residual"].text() == "—"


@pytest.mark.parametrize("value", ["0", "-1", "NaN", "inf", "1e999", "0,5.2"])
def test_invalid_density_cannot_produce_a_result(qapp, pressure_dialog, value):
    dialog = pressure_dialog()
    _fill(dialog)
    dialog.density.setText(value)
    dialog.compare_button.click()
    _assert_cleared(dialog)
    assert dialog.density.accessibleName() in dialog.error_label.text()


def test_optional_uncertainty_requires_explicit_valid_values(qapp, pressure_dialog):
    dialog = pressure_dialog()
    _fill(dialog)
    for value in ("", "-1", "NaN", "inf", "0", "1e308"):
        for field in dialog.std_fields.values():
            field.setText(value)
        dialog.compare_button.click()
        _assert_cleared(dialog)
        assert dialog.error_label.text()
    dialog.use_uncertainty.setChecked(False)
    dialog.compare_button.click()
    assert not dialog.error_label.text()
    assert dialog.chart.accessibleDescription()


def test_separate_gauges_and_monitor_correlation_clear_and_recalculate(qapp, pressure_dialog):
    dialog = pressure_dialog(language=AppLanguage.EN)
    _fill(dialog)
    for key, value in zip(dialog.std_fields, ("3", "0", "0"), strict=True):
        dialog.std_fields[key].setText(value)
    dialog.gauge_fields["control_std"].setText("4")
    dialog.gauge_fields["monitor_start_std"].setText("7")
    dialog.gauge_fields["monitor_end_std"].setText("7")
    dialog.correlation.setText("1")
    dialog.compare_button.click()
    assert not dialog.error_label.text()
    expected = dialog.localizer.text("interwell.corrected_std", model="3", combined="5")
    assert dialog.uncertainty.text() == expected
    dialog.correlation.setText("-0,5")
    _assert_cleared(dialog)
    dialog.compare_button.click()
    assert dialog.uncertainty.text() and dialog.uncertainty.text() != expected
    for invalid in ("NaN", "-2", "1,01", "inf"):
        dialog.correlation.setText(invalid)
        dialog.compare_button.click()
        assert dialog.error_label.text() == dialog.localizer.text("interwell.invalid_correlation")
        _assert_cleared(dialog)
    dialog.gauge_fields["monitor_end_std"].setText("-1")
    dialog.use_monitor.setChecked(False)
    assert not dialog.correlation.isEnabled()
    dialog.compare_button.click()
    assert not dialog.error_label.text()
    assert dialog.uncertainty.text() == dialog.localizer.text(
        "interwell.transfer_std", model="3", combined="5"
    )
    dialog.gauge_fields["control_std"].setText("-1")
    _assert_cleared(dialog)
    dialog.compare_button.click()
    assert dialog.error_label.text()


def test_choose_csv_targets_correct_station_and_preserves_choice_on_cancel(qapp, pressure_dialog, monkeypatch):
    dialog = pressure_dialog()
    buttons = [
        button for button in dialog.findChildren(QPushButton)
        if button.text() == dialog.localizer.text("geomechanics.choose_csv")
    ]
    assert len(buttons) == 3
    dialog.use_monitor.setChecked(True)
    for role in dialog.files:
        filename = str(_SAMPLES / f"interwell-{role}.synthetic.csv")
        button = next(b for b in buttons if b.accessibleName().startswith(
            dialog.localizer.text(f"interwell.{role}")
        ))
        choices = iter((filename, ""))
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (next(choices), ""))
        button.click()
        button.click()
        assert dialog.files[role].text() == filename


def test_main_menu_works_with_or_without_project_data_and_keeps_session_intact(qapp, monkeypatch):
    window = MainWindow(language=AppLanguage.EN)
    opened = []

    def show(dialog):
        opened.append(dialog.names["reference"].currentText())
        assert dialog.localizer.language == AppLanguage.EN
        assert dialog.names["control"].currentText() == ""
        _fill(dialog)
        dialog.compare_button.click()
        assert dialog.chart.accessibleDescription()
        return dialog.result()

    monkeypatch.setattr(InterwellPressureDialog, "exec", show)
    try:
        window.interwell_pressure_action.trigger()
        assert opened == [""]
        assert not window.session.project.wells
        dataset = import_las(_SAMPLES / "pilot.synthetic.las", kind=DatasetKind.GIS)
        well = window.session.add_dataset(dataset)
        window.session.dirty = False
        window.interwell_pressure_action.trigger()
        assert opened == ["", well.name]
        assert window.session.current_dataset is dataset
        assert not window.session.dirty
    finally:
        window.close()
        delete(window)
