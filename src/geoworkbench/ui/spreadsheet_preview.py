from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from geoworkbench.visualization.owned_plot_widget import OwnedPlotWidget
from geoworkbench.domain.models import Dataset
from geoworkbench.services.localization import Localizer
from geoworkbench.services.spreadsheet_preview import Preview, preview_sheet

MAX_CELLS = 50000


class SpreadsheetPreviewDialog(QDialog):
    def __init__(
        self, dataset: Dataset, cells: list[list[str]], localizer: Localizer, parent: QWidget
    ) -> None:
        super().__init__(parent)
        self.dataset = dataset
        self.axis_id = dataset.active_index_id
        self.original_depth = dataset.depth.copy()
        self.versions = {key: curve.version for key, curve in dataset.curves.items()}
        self.t = localizer.text
        self.setWindowTitle(self.t("sheet.title"))
        self.resize(1050, 620)
        root = QVBoxLayout(self)
        hint = QLabel(self.t("sheet.hint"))
        hint.setWordWrap(True)
        root.addWidget(hint)
        split = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(split, 1)
        self.grid = QTableWidget(len(cells), max(map(len, cells)))
        self.grid.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        for row, values in enumerate(cells):
            for col, value in enumerate(values):
                self.grid.setItem(row, col, QTableWidgetItem(value))
        split.addWidget(self.grid)
        self.plot = OwnedPlotWidget(background="w")
        self.plot.getViewBox().invertY()
        self.plot.showGrid(x=True, y=True, alpha=0.15)
        self.plot.setLabel("left", dataset.active_index.mnemonic, units=dataset.active_index.unit)
        split.addWidget(self.plot)
        split.setSizes([560, 460])
        self.detail = QLabel()
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.detail.setWordWrap(True)
        root.addWidget(self.detail)
        actions = QHBoxLayout()
        root.addLayout(actions)
        self.status = QLabel()
        actions.addWidget(self.status, 1)
        self.skip_button = QPushButton(self.t("sheet.skip"))
        self.skip_button.clicked.connect(self.skip_row)
        self.issue_button = QPushButton(self.t("sheet.next"))
        self.issue_button.clicked.connect(self.next_issue)
        self.apply_button = QPushButton(self.t("common.apply"))
        self.apply_button.clicked.connect(self.accept)
        cancel = QPushButton(self.t("common.cancel"))
        cancel.clicked.connect(self.reject)
        for button in (self.skip_button, self.issue_button, self.apply_button, cancel):
            button.setAutoDefault(False)
            actions.addWidget(button)
        self.plan = Preview()
        self.grid.setCurrentCell(1, 1)
        self.plot.setMenuEnabled(False)
        self.grid.itemChanged.connect(self.refresh)
        self.grid.currentCellChanged.connect(self.draw)
        self.refresh()
        if self.plan.issues:
            self.next_issue()

    def is_current(self) -> bool:
        return (
            self.dataset.active_index_id == self.axis_id
            and np.array_equal(self.original_depth, self.dataset.depth, equal_nan=True)
            and self.versions == {key: curve.version for key, curve in self.dataset.curves.items()}
        )

    def refresh(self) -> None:
        with QSignalBlocker(self.grid):
            cells = []
            for row in range(self.grid.rowCount()):
                values = []
                for col in range(self.grid.columnCount()):
                    item = self.grid.item(row, col)
                    if item is None:
                        item = QTableWidgetItem("")
                        self.grid.setItem(row, col, item)
                    values.append(item.text())
                cells.append(values)
            self.plan = preview_sheet(self.dataset, cells)
            for row, values in enumerate(cells):
                for col in range(len(values)):
                    item = self.grid.item(row, col)
                    if item is None:
                        continue
                    key = row, col
                    error = self.plan.issues.get(key)
                    color = (
                        "#ffcccc"
                        if error
                        else "#bcf1e4"
                        if key in self.plan.edits
                        else "#e8eef4"
                        if not row or not col
                        else "#ffffff"
                    )
                    item.setBackground(QColor(color))
                    item.setForeground(QColor("#142f44"))
                    item.setToolTip(self.t("sheet." + error) if error else "")
        self.status.setText(
            self.t("sheet.status", count=len(self.plan.edits), errors=len(self.plan.issues))
        )
        self.issue_button.setEnabled(bool(self.plan.issues))
        self.apply_button.setEnabled(bool(self.plan.edits) and not self.plan.issues)
        self.draw()

    def skip_row(self) -> None:
        row = self.grid.currentRow()
        if row > 0 and self.grid.rowCount() > 2:
            with QSignalBlocker(self.grid):
                self.grid.removeRow(row)
            self.refresh()

    def next_issue(self) -> None:
        keys = sorted(self.plan.issues)
        if keys:
            current = self.grid.currentRow(), self.grid.currentColumn()
            self.grid.setCurrentCell(*next((key for key in keys if key > current), keys[0]))

    def draw(self) -> None:
        row, col = self.grid.currentRow(), self.grid.currentColumn()
        self.skip_button.setEnabled(row > 0 and self.grid.rowCount() > 2)
        self.plot.clear()
        self.plot.setLabel("bottom", "")
        error = self.plan.issues.get((row, col)) or self.plan.issues.get((row, 0))
        self.detail.setText(self.t("sheet." + error) if error else "")
        curve = self.plan.curves.get(col)
        if curve is None or not self.plan.rows:
            return
        self.plot.setLabel("bottom", curve.metadata.original_mnemonic, units=curve.metadata.unit)
        rows = sorted(self.plan.rows)
        indices = np.array([self.plan.rows[r] for r in rows])
        depths = self.dataset.depth[indices]
        old = curve.values[indices]
        new = np.array([self.plan.edits.get((r, col), v) for r, v in zip(rows, old, strict=True)])
        for values, color, symbol in ((old, "#174f95", "o"), (new, "#d46714", "x")):
            self.plot.plot(
                values,
                depths,
                pen=pg.mkPen(color, width=2),
                connect="finite",
                symbol=symbol,
                symbolSize=7,
                symbolPen=color,
                symbolBrush="w",
            )
        if row in self.plan.rows:
            idx = self.plan.rows[row]
            self.plot.addLine(y=float(self.dataset.depth[idx]), pen="#697789")
            if not error:
                self.detail.setText(
                    self.t(
                        "sheet.values",
                        name=curve.metadata.original_mnemonic,
                        depth=str(self.dataset.depth[idx]),
                        old=str(curve.values[idx]),
                        new=str(self.plan.edits.get((row, col), curve.values[idx])),
                    )
                )
        self.plot.enableAutoRange()
