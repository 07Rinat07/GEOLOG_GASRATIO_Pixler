import pytest

from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui.gas_depletion_dialog import GasDepletionDialog
from geoworkbench.ui.interwell_pressure_dialog import InterwellPressureDialog


def _fill(dialog):
    values = dict(initial="20", gas="100", produced="25", control="14",
                  initial_error="100", control_error="50")
    for key, value in values.items():
        dialog.fields[key].setText(value)
    dialog.pvt.setPlainText("2   0,9\n\n12\t0.9\n22  0.9")
    dialog.calculate_button.click()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_depletion_dialog_available_without_a_loaded_well(qapp, language, monkeypatch):
    parent = InterwellPressureDialog(language=language)
    opened = []

    def show(dialog):
        opened.append(dialog.localizer.language)
        _fill(dialog)
        result = dialog.summary.text()
        assert not dialog.error.text()
        assert "-1" in result and "15" in result
        assert "14.925" in result.replace(",", ".")
        assert "-0.875" in result.replace(",", ".")
        assert "83.333" in result.replace(",", ".")
        assert "depletion." not in result
        return 0

    monkeypatch.setattr(GasDepletionDialog, "exec", show)
    parent.depletion_button.click()
    assert opened == [language]
    assert not parent.summary.text()


@pytest.mark.parametrize("key,value", [
    ("initial", "NaN"), ("gas", "0"), ("produced", "100"), ("control", "-1"),
    ("initial_error", ""), ("control_error", "14000"), ("pvt", "2 1\n10 1"),
    ("pvt", "2 1 2\n20 1"), ("pvt", "2 1\n20 2"), pytest.param("pvt", "2 1\n20 1\n" + " " * 65536, id="oversized"),
])
def test_modified_or_invalid_inputs_cannot_leave_an_old_result(qapp, key, value):
    dialog = GasDepletionDialog()
    _fill(dialog)
    assert dialog.summary.text()
    if key == "pvt":
        dialog.pvt.setPlainText(value)
    else:
        dialog.fields[key].setText(value)
    assert not dialog.summary.text()
    dialog.calculate_button.click()
    assert dialog.error.text()
    assert not dialog.summary.text()


def test_unknown_limits_are_not_zero_and_control_is_optional(qapp):
    dialog = GasDepletionDialog()
    _fill(dialog)
    for key in ("initial_error", "control_error", "control"):
        dialog.fields[key].clear()
    dialog.calculate_button.click()
    assert not dialog.error.text()
    assert dialog.localizer.text("depletion.no_limits") in dialog.summary.text()
    assert len(dialog.summary.text().splitlines()) == 2
