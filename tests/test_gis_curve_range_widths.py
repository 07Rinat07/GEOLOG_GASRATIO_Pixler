"""Regression coverage for ranges outside Qt's auto-sizing sample."""

from dataclasses import replace

import numpy as np
import pytest
from PySide6.QtCore import Qt

from geoworkbench.domain.models import CurveData
from geoworkbench.ui.gis_input_inventory_dialog import GisInputInventoryDialog
from geoworkbench.ui.gis_interval_compare_dialog import GisIntervalCompareDialog
from test_gis_input_inventory import _dataset
from test_gis_interval_compare_ui import _wait_review


@pytest.fixture
def many_curves():
    dataset = _dataset()
    curve = dataset.curves.pop("GR")
    dataset.active_index.values[:] = [102.12345678901234, 101.0, 100.12345678901234]
    for i in range(1001):
        key = f"GR_{i}"
        dataset.curves[key] = CurveData(
            replace(curve.metadata, curve_id=key), np.array([np.nan, 5.0, np.nan])
        )
    curve.values[:] = [1.2345678901234567e100, np.nan, -1.2345678901234567e100]
    dataset.curves["GR"] = curve
    return dataset


def _check_range(table, column, expected):
    row = table.rowCount() - 1
    index = table.model().index(row, column)
    assert tuple(map(float, index.data().split("–"))) == expected
    assert table.columnWidth(column) >= table.sizeHintForIndex(index).width()


def test_inventory_fits_late_measured_depth_range(qapp, many_curves):
    dialog = GisInputInventoryDialog(many_curves)
    try:
        dialog.resize(dialog.minimumSize())
        dialog.show()
        qapp.processEvents()
        _check_range(dialog.table, 3, (100.12345678901234, 102.12345678901234))
    finally:
        dialog.close()


@pytest.mark.parametrize("column", [6, 7])
def test_comparison_fits_late_reviewed_range_and_clears_it(qapp, many_curves, column):
    dialog = GisIntervalCompareDialog(many_curves, top="100", bottom="103")
    try:
        dialog.resize(dialog.minimumSize())
        dialog.show()
        table = dialog.table
        last = table.rowCount() - 1
        for row in (0, last):
            table.item(row, 0).setCheckState(Qt.CheckState.Checked)
        dialog.review.click()
        _wait_review(qapp, dialog)
        assert dialog.status.text() == dialog._t("complete")
        assert table.currentRow() == 0
        expected = (
            (100.12345678901234, 102.12345678901234) if column == 6
            else (-1.2345678901234567e100, 1.2345678901234567e100)
        )
        _check_range(table, column, expected)
        dialog.bottom.setText("101")
        assert table.item(last, column).text() == "—"
    finally:
        dialog.close()


def test_changing_selection_refreshes_metadata_without_rewriting_unchanged_cells(qapp):
    dataset = _dataset()
    dialog = GisIntervalCompareDialog(dataset, top="100", bottom="103")
    try:
        table = dialog.table
        changed = []
        table.itemChanged.connect(lambda item: changed.append((item.row(), item.column())))
        curve = dataset.curves["GR"]
        curve.metadata = replace(curve.metadata, source_dataset_id="new-run")
        table.item(0, 0).setCheckState(Qt.CheckState.Checked)
        assert table.item(0, 3).text() == "new-run"
        assert sorted(changed) == [(0, 0), (0, 3)]
        changed.clear()
        dialog.bottom.setText("101")
        assert not changed
    finally:
        dialog.close()
