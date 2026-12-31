from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QFileDialog

from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui import pressure_series_dialog
from geoworkbench.ui.interwell_pressure_dialog import InterwellPressureDialog
from geoworkbench.ui.pressure_series_dialog import PressureSeriesDialog


_SAMPLE = (
    Path(__file__).resolve().parents[1] / "resources/samples/geomechanics/pressure-series.synthetic.csv"
)


def _check(dialog, value="25,00"):
    dialog.filename.setText(str(_SAMPLE))
    dialog.tolerance.setText(value)
    dialog.evaluate_button.click()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_response_limits_and_missing_monitor_breaks(qapp, tmp_path, language):
    dialog = PressureSeriesDialog(language=language)
    dialog.monitor_limit.setText("0,1")
    _check(dialog)
    assert dialog.error_label.text() and dialog.responses.rowCount() == 0
    dialog.control_limit.setText("10")
    _check(dialog)
    assert dialog.response_label.text() == dialog.localizer.text("pressure_series.no_intervals")
    path = tmp_path / "paired.csv"
    path.write_text(_SAMPLE.read_text(encoding="utf-8").rstrip()
                    + "\nmonitor,B,2024-03-01,Demo,active,1000,10500.2,B-03", encoding="utf-8")
    dialog.filename.setText(str(path))
    dialog.evaluate_button.click()
    assert dialog.responses.rowCount() == 2
    assert dialog.responses.item(0, 4).text() == dialog.localizer.text("pressure_series.unresolved")
    assert dialog.responses.item(1, 4).text() == dialog.localizer.text("pressure_series.same")
    dialog.monitor_limit.clear()
    assert dialog.responses.rowCount() == 0 and not dialog.response_label.text()
    dialog.close()


def _assert_empty(dialog):
    assert dialog.metrics.rowCount() == 0
    assert dialog.table.rowCount() == 0
    assert not dialog.source.text()
    assert not dialog.summary.text()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_series_shows_coverage_both_predictions_and_missing_dates(qapp, language):
    dialog = PressureSeriesDialog(language=language)
    _check(dialog)
    assert not dialog.error_label.text()
    assert dialog.summary.text() == dialog.localizer.text(
        "pressure_series.summary", count=2, total=3, within=1, limit="25",
    )
    assert "Demo" in dialog.source.text() and "2024-01-01" in dialog.source.text()
    for table in (dialog.table, dialog.metrics):
        assert table.editTriggers() == QAbstractItemView.EditTrigger.NoEditTriggers
    role = Qt.ItemDataRole.UserRole
    assert dialog.metrics.rowCount() == 2
    assert dialog.metrics.item(0, 3).data(role) == pytest.approx(183.43936)
    assert dialog.metrics.item(1, 3).data(role) == pytest.approx(25.495098)
    assert dialog.metrics.item(1, 3).text() == ("25.50" if language == AppLanguage.EN else "25,50")
    assert dialog.metrics.item(1, 5).data(role) == pytest.approx(35.35534)
    assert dialog.table.rowCount() == 3
    assert [dialog.table.item(i, 0).text() for i in range(3)] == [
        "2024-02-01", "2024-03-01", "2024-04-01",
    ]
    assert [dialog.table.item(0, j).data(role) for j in range(1, 5)] == [10120, 10100, 100, 20]
    assert dialog.table.item(1, 1).data(role) == 9930
    assert dialog.table.item(1, 4).data(role) is None
    assert dialog.table.item(2, 4).data(role) == -30
    for i, status in enumerate(("within", "missing", "outside")):
        assert dialog.table.item(i, 5).text() == dialog.localizer.text(f"pressure_series.{status}")


@pytest.mark.parametrize("value", ["", "0", "-1", "nan", "Inf", "1e999", "5,0.0"])
def test_invalid_limit_stops_before_reading_file(qapp, value, monkeypatch):
    dialog = PressureSeriesDialog()
    monkeypatch.setattr(
        pressure_series_dialog, "evaluate_pressure_series",
        lambda *args, **kwargs: pytest.fail("CSV read before the tolerance was validated"),
    )
    _check(dialog, value)
    _assert_empty(dialog)
    assert dialog.tolerance.accessibleName() in dialog.error_label.text()


def test_edit_or_failed_recheck_revokes_all_prior_values(qapp, monkeypatch):
    dialog = PressureSeriesDialog()
    _check(dialog)
    assert dialog.table.rowCount() == 3
    dialog.tolerance.setText("30")
    _assert_empty(dialog)
    dialog.evaluate_button.click()
    assert dialog.metrics.item(1, 6).text() == "2 / 2"
    dialog.filename.clear()
    _assert_empty(dialog)
    dialog.evaluate_button.click()
    assert dialog.error_label.text() == dialog.localizer.text("pressure_series.missing_file")
    _check(dialog)
    assert dialog.metrics.rowCount() == 2

    def unreadable(*args, **kwargs):
        raise OSError("internal-file-details")

    monkeypatch.setattr(pressure_series_dialog, "evaluate_pressure_series", unreadable)
    dialog.evaluate_button.click()
    _assert_empty(dialog)
    assert dialog.error_label.text() == dialog.localizer.text("pressure_series.invalid")


def test_single_date_plain_text_and_invalid_csv_after_file_change(qapp, tmp_path):
    lines = _SAMPLE.read_text(encoding="utf-8").replace("Demo", "<b>Demo</b>").splitlines()
    path = tmp_path / "sample.csv"
    path.write_text("\n".join(lines[:-2]), encoding="utf-8")
    dialog = PressureSeriesDialog()
    dialog.filename.setText(str(path))
    dialog.tolerance.setText("20")
    dialog.evaluate_button.click()
    assert dialog.source.textFormat() == Qt.TextFormat.PlainText
    assert "<b>Demo</b>" in dialog.source.text()
    assert dialog.metrics.item(1, 5).text() == "—"
    assert dialog.metrics.item(1, 6).text() == "1 / 1"
    path.write_text("unexpected", encoding="utf-8")
    dialog.evaluate_button.click()
    _assert_empty(dialog)
    assert dialog.error_label.text()
    assert str(tmp_path) not in dialog.error_label.text()


def test_series_action_preserves_parent_comparison_and_cancelled_file_choice(qapp, monkeypatch):
    parent = InterwellPressureDialog(language=AppLanguage.KK)
    parent.density.setText("400")
    assert parent.compare_button.isDefault()
    opened = []

    def show(dialog):
        opened.append((dialog.parentWidget(), dialog.localizer.language))
        choices = iter((str(_SAMPLE), ""))
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (next(choices), ""))
        dialog.browse.click()
        dialog.browse.click()
        assert dialog.filename.text() == str(_SAMPLE)
        dialog.tolerance.setText("25")
        dialog.evaluate_button.click()
        assert dialog.metrics.rowCount() == 2
        return dialog.result()

    monkeypatch.setattr(PressureSeriesDialog, "exec", show)
    parent.series_button.click()
    assert opened == [(parent, AppLanguage.KK)]
    assert parent.density.text() == "400" and not parent.error_label.text()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_holdout_dialog_shows_period_coverage_and_clears_stale_results(qapp, language):
    dialog = PressureSeriesDialog(language=language)
    dialog.holdout_from.setText("2024-03-01")
    _check(dialog)
    assert not dialog.error_label.text()
    assert dialog.holdout_from.accessibleName() == dialog.localizer.text(
        "pressure_series.holdout_from"
    )
    period = dialog.localizer.text("pressure_series.period", date="2024-03-01", excluded=1)
    summary = dialog.localizer.text("pressure_series.summary", count=1, total=2, within=0, limit="25")
    assert dialog.summary.text() == f"{period}\n{summary}"
    assert dialog.table.rowCount() == 2
    assert dialog.table.item(0, 0).text() == "2024-03-01"
    assert dialog.table.item(0, 5).text() == dialog.localizer.text("pressure_series.missing")
    assert dialog.table.item(1, 4).data(Qt.ItemDataRole.UserRole) == -30
    assert dialog.metrics.item(1, 6).text() == "0 / 1"
    dialog.holdout_from.setText("2024-02-30")
    _assert_empty(dialog)
    dialog.evaluate_button.click()
    assert dialog.error_label.text() == dialog.localizer.text("pressure_series.invalid_period")
    _assert_empty(dialog)
    dialog.holdout_from.clear()
    dialog.evaluate_button.click()
    assert not dialog.error_label.text()
    assert dialog.table.rowCount() == 3
    assert dialog.metrics.item(1, 6).text() == "1 / 2"
    dialog.close()
