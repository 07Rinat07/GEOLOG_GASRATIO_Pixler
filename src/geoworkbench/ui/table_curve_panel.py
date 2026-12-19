"""Linked numeric curve and row diagnostics for the LAS data table."""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QModelIndex, QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from geoworkbench.visualization.owned_plot_widget import OwnedPlotWidget
from geoworkbench.domain.models import Dataset, IndexRole
from geoworkbench.services.localization import Localizer
from geoworkbench.services.curve_editing import editable_source


class TableCurvePanel(QWidget):
    def __init__(self, table: QTableView, localizer: Localizer) -> None:
        super().__init__()
        self.table = table
        self.dataset: Dataset | None = None
        self.flags = np.empty(0, dtype=np.uint8)
        self.row = 0
        self.channel = QComboBox()
        self.channel.setMinimumWidth(125)
        self.detail = QLabel()
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.detail.setWordWrap(True)
        self.next_button = QPushButton()
        self.edit_button = QPushButton()
        self.plot = OwnedPlotWidget(background="w")
        self.plot.showGrid(x=True, y=True, alpha=0.2)
        self.plot.setMenuEnabled(False)
        self.plot.scene().sigMouseClicked.connect(self.select_point)
        root = QVBoxLayout(self)
        bar = QHBoxLayout()
        bar.addWidget(self.channel)
        bar.addWidget(self.detail, 1)
        bar.addWidget(self.next_button)
        bar.addWidget(self.edit_button)
        root.addLayout(bar)
        root.addWidget(self.plot)
        self.channel.currentIndexChanged.connect(self.choose_channel)
        self.next_button.clicked.connect(self.next_issue)
        self.edit_button.clicked.connect(self.edit_value)
        self.table.selectionModel().currentChanged.connect(self.follow_table)
        self.set_localizer(localizer)

    def set_localizer(self, localizer: Localizer) -> None:
        self.t = localizer.text
        self.edit_button.setText(self.t("sheet.edit"))
        self.next_button.setText(self.t("sheet.next"))
        self.draw()

    def load(self, dataset: Dataset | None) -> None:
        previous = self.channel.currentData()
        if dataset is not self.dataset:
            self.row = 0
        self.dataset = dataset
        with QSignalBlocker(self.channel):
            self.channel.clear()
            if dataset is not None and dataset.active_index.role == IndexRole.DEPTH:
                for curve in dataset.curves.values():
                    meta = curve.metadata
                    self.channel.addItem(
                        f"{meta.original_mnemonic}  {meta.unit or ''}", meta.curve_id
                    )
                index = self.table.currentIndex()
                col = index.column() - 1 if index.column() > 0 else self.channel.findData(previous)
                self.channel.setCurrentIndex(max(0, col))
                if index.isValid():
                    self.row = index.row()
        self.analyze()

    def analyze(self) -> None:
        data = self.dataset
        if data is None or self.channel.currentIndex() < 0 or not data.depth.size:
            self.flags = np.empty(0, dtype=np.uint8)
            self.draw()
            return
        depth = data.depth
        self.row = min(self.row, depth.size - 1)
        values = data.curves[self.channel.currentData()].values
        self.flags = np.where(np.isfinite(values), 0, 1).astype(np.uint8)
        self.flags[~np.isfinite(depth)] |= 2
        _, inverse, counts = np.unique(depth, return_inverse=True, return_counts=True)
        self.flags[counts[inverse] > 1] |= 4
        steps = np.diff(depth)
        valid = steps[np.isfinite(steps) & (steps != 0)]
        if valid.size:
            direction = np.sign(np.median(valid)) or np.sign(valid[0])
            self.flags[np.flatnonzero(steps * direction < 0) + 1] |= 8
            self.flags[np.flatnonzero(np.abs(steps) > 1.5 * np.median(np.abs(valid))) + 1] |= 16
        self.issue_rows = np.flatnonzero(self.flags)
        self.draw()

    def follow_table(self, index: QModelIndex) -> None:
        if self.isHidden() or not index.isValid() or index.row() >= self.flags.size:
            return
        self.row = index.row()
        if index.column() and self.channel.currentIndex() != index.column() - 1:
            with QSignalBlocker(self.channel):
                self.channel.setCurrentIndex(index.column() - 1)
            self.analyze()
        else:
            self.draw()

    def choose_channel(self) -> None:
        self.analyze()
        if self.flags.size:
            self.select_row(self.row)

    def select_row(self, row: int) -> None:
        model = self.table.model()
        if model is not None:
            index = model.index(row, self.channel.currentIndex() + 1)
            self.table.setCurrentIndex(index)
            self.table.scrollTo(index)

    def edit_value(self) -> None:
        self.select_row(self.row)
        self.table.edit(self.table.currentIndex())

    def next_issue(self) -> None:
        if self.issue_rows.size:
            i = np.searchsorted(self.issue_rows, self.row, side="right")
            self.select_row(int(self.issue_rows[i % self.issue_rows.size]))

    def select_point(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or not self.flags.size:
            return
        box = self.plot.getViewBox()
        if not box.sceneBoundingRect().contains(event.scenePos()):
            return
        position = box.mapSceneToView(event.scenePos())
        self.select_row(int(np.clip(round(position.x()), self.start, self.stop - 1)))

    def draw(self) -> None:
        self.plot.clear()
        self.next_button.setEnabled(False)
        self.edit_button.setEnabled(False)
        data = self.dataset
        if not self.flags.size or data is None:
            self.detail.setText(self.t("sheet.depth_only"))
            return
        curve = data.curves[self.channel.currentData()]
        self.edit_button.setEnabled(editable_source(curve))
        self.next_button.setEnabled(bool(self.issue_rows.size))
        row = self.row
        reasons = [
            self.t("sheet." + name)
            for bit, name in (
                (1, "blank"),
                (2, "number"),
                (4, "duplicate"),
                (8, "order"),
                (16, "gap"),
            )
            if int(self.flags[row]) & bit
        ]
        if not editable_source(curve):
            reasons.append(self.t("sheet.readonly"))
        self.detail.setText(
            self.t(
                "sheet.readout",
                axis=data.active_index.mnemonic,
                depth=str(data.depth[row]),
                value=str(curve.values[row]),
                count=len(self.issue_rows),
            )
            + "  "
            + " · ".join(reasons)
        )
        # Plot by row to keep two measurements at the same depth independently selectable.
        self.start = max(0, min(row - 5, len(self.flags) - 11))
        self.stop = min(self.start + 11, len(self.flags))
        x = np.arange(self.start, self.stop)
        y = curve.values[self.start : self.stop]
        self.plot.getAxis("bottom").setTicks([[(int(i), str(data.depth[i])) for i in x]])
        self.plot.setLabel("bottom", data.active_index.mnemonic, units=data.active_index.unit)
        self.plot.setLabel("left", curve.metadata.original_mnemonic, units=curve.metadata.unit)
        self.plot.plot(
            x,
            y,
            pen=pg.mkPen("#146891", width=2),
            symbol="o",
            symbolBrush="#117d78",
            connect="finite",
        )
        self.plot.addLine(x=row, pen=pg.mkPen("#10877e", width=2))
        finite = y[np.isfinite(y)]
        baseline = float(np.min(finite)) if finite.size else 0.0
        for i, value in zip(x, y, strict=True):
            bad = bool(self.flags[i])
            if bad:
                self.plot.addLine(x=int(i), pen=pg.mkPen("#c53132", style=Qt.PenStyle.DashLine))
            text = f"{value:.6g}" if np.isfinite(value) else "—"
            label = pg.TextItem(
                ("! " if bad else "") + text,
                anchor=(0.5, 1.1),
                color="#b62323" if bad else "#103e60",
            )
            label.setPos(int(i), float(value) if np.isfinite(value) else baseline)
            self.plot.addItem(label, ignoreBounds=True)
        self.plot.setXRange(self.start - 0.6, self.stop - 0.4, padding=0)
        high = float(np.max(finite)) if finite.size else 1.0
        self.plot.setYRange(baseline, high if high > baseline else baseline + 1, padding=0.22)
