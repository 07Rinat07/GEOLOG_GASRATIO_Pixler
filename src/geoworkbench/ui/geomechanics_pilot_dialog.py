from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from geoworkbench.domain.models import Dataset, Well
from geoworkbench.project.geomechanics_pilot import assess_geomechanics_pilot
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.ui.window_geometry import fit_window_to_screen


class GeomechanicsPilotDialog(QDialog):
    def __init__(
        self,
        well: Well,
        dataset: Dataset | None = None,
        parent: QWidget | None = None,
        *,
        language: AppLanguage = AppLanguage.RU,
    ) -> None:
        super().__init__(parent)
        self.well = well
        self.localizer = Localizer.create(language)
        self.setWindowTitle(self._t("title"))

        root = QVBoxLayout(self)
        note = QLabel(self._t("note"))
        note.setWordWrap(True)
        root.addWidget(note)
        self.dataset_selector = QComboBox()
        for candidate in well.datasets.values():
            self.dataset_selector.addItem(candidate.name, candidate.dataset_id)
            if candidate is dataset:
                self.dataset_selector.setCurrentIndex(self.dataset_selector.count() - 1)
        if not self.dataset_selector.count():
            self.dataset_selector.addItem(self._t("no_dataset"), "")
            self.dataset_selector.setEnabled(False)
        form = QFormLayout()
        well_name = QLabel(well.name)
        well_name.setTextFormat(Qt.TextFormat.PlainText)
        form.addRow(self._t("well"), well_name)
        form.addRow(self._t("dataset"), self.dataset_selector)
        root.addLayout(form)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            [self._t(key) for key in ("check", "status", "data", "count")]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        root.addWidget(self.table)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(
            self.localizer.text("common.close")
        )
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.dataset_selector.currentIndexChanged.connect(self._show_checks)
        self._show_checks()
        fit_window_to_screen(self, preferred=QSize(860, 590), minimum=QSize(570, 380))

    def _t(self, key: str) -> str:
        return self.localizer.text(f"geomechanics_pilot.{key}")

    def _show_checks(self) -> None:
        selected = self.well.datasets.get(self.dataset_selector.currentData())
        checks = assess_geomechanics_pilot(self.well, selected)
        self.table.setRowCount(len(checks))
        for row, check in enumerate(checks):
            items = (
                self._t(f"check_{check.key}"),
                self._t(f"status_{check.status.value}"),
                ", ".join(check.references) or "—",
                "—" if check.count is None else str(check.count),
            )
            for column, value in enumerate(items):
                item = QTableWidgetItem(value)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, check.key)
                if column == 1:
                    item.setData(Qt.ItemDataRole.UserRole, check.status.value)
                self.table.setItem(row, column, item)
