"""Long profile previews must fit source numbers beyond Qt's initial sample."""

import numpy as np
import pytest
from PySide6.QtCore import Qt

from geoworkbench.domain.models import CurveData, Dataset
from geoworkbench.services.gis_archie_profile import ArchieInputRow
from geoworkbench.services.gis_reference_calibration import evaluate_gis_reference_profile
from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui.gis_archie_dialog import GisArchieProfileDialog
from geoworkbench.ui.gis_reference_profile_dialog import (
    GisReferenceProfileDialog, GisVshProfileDialog,
)
from test_gis_archie_profile import _evaluate
from test_gis_reference_calibration import _calibration, _dataset
from test_gis_vsh_profile import _vsh


@pytest.mark.parametrize("kind", ["igr", "density", "vsh", "archie"])
def test_long_preview_fits_late_precise_depth_and_measurements(qapp, kind):
    depths = np.arange(100.0, 1301.0)
    late = 1100
    depths[late] = 1200.1234567890124
    if kind == "archie":
        pairs = [(0.2, 10.0)] * len(depths)
        pairs[late] = (0.23456789012345678, 10.123456789012345)
        profile = _evaluate(tuple(
            ArchieInputRow(i, float(md), *pairs[i]) for i, md in enumerate(depths)
        ))
        dialog = GisArchieProfileDialog(profile, tuple(pairs), language=AppLanguage.EN)
        expected = (depths[late], *pairs[late])
    else:
        density = kind == "density"
        original = _dataset(density)
        values = np.full(len(depths), 2.42 if density else 65.0)
        values[late] = 2.4123456789012345 if density else 65.12345678901234
        curve = CurveData(original.curves["selected"].metadata, values)
        dataset = Dataset(
            "gis-1", "GIS", original.kind, original.depth_domain, depths,
            curves={"selected": curve},
        )
        calibration = _calibration(dataset, density, md_base_m=1300)
        if kind == "vsh":
            dialog = GisVshProfileDialog(_vsh(dataset, calibration, md_base_m=1300))
        else:
            profile = evaluate_gis_reference_profile(
                dataset, calibration, md_top_m=100, md_base_m=1300,
            )
            dialog = GisReferenceProfileDialog(profile)
        expected = (depths[late], values[late])
    try:
        dialog.resize(760, 520)
        dialog.show()
        qapp.processEvents()
        table = dialog.table
        for column, number in enumerate(expected, start=1):
            index = table.model().index(late, column)
            table.scrollTo(index)
            qapp.processEvents()
            assert float(index.data()) == number
            assert index.data() == index.data(Qt.ItemDataRole.ToolTipRole)
            assert table.columnWidth(column) >= table.sizeHintForIndex(index).width()
    finally:
        dialog.close()


def test_large_profile_keeps_exponents_and_long_header_without_scanning_cells(qapp):
    from PySide6.QtCore import QAbstractTableModel, QModelIndex
    from PySide6.QtWidgets import QTableView

    from geoworkbench.ui.gis_profile_table import configure_profile_table

    class LongProfile(QAbstractTableModel):
        reads = 0

        def rowCount(self, parent=QModelIndex()):
            return 0 if parent.isValid() else 10_000

        def columnCount(self, parent=QModelIndex()):
            return 3

        def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
            if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
                return ("MD", "Source measurement with a very long unit label", "QC")[section]
            return None

        def data(self, index, role=Qt.ItemDataRole.DisplayRole):
            if role == Qt.ItemDataRole.DisplayRole:
                self.reads += 1
                return "-1.7976931348623157e+308" if index.row() == 9999 else "1"
            return None

    table = QTableView()
    try:
        model = LongProfile(table)
        table.setModel(model)
        configure_profile_table(table, (0, 1))
        assert model.reads < 100
        assert table.columnWidth(0) >= table.sizeHintForIndex(model.index(9999, 0)).width()
        assert table.columnWidth(1) >= table.horizontalHeader().sectionSizeHint(1)
    finally:
        table.close()
