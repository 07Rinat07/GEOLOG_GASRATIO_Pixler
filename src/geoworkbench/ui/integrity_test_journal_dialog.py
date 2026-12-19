from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, QSize, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from geoworkbench.domain.integrity_tests import IntegrityTestObservation
from geoworkbench.project.integrity_test_journal import IntegrityImportConflict, IntegrityTestJournal
from geoworkbench.project.integrity_tests import IntegrityTestError
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.ui.window_geometry import fit_window_to_screen

_COLUMNS = (
    "test_id", "test_type", "stage", "date", "tvd_m", "datum", "pressure", "unit",
    "pressure_mpa", "basis", "pressure_location", "quality", "source",
)


class _IntegrityTestTableModel(QAbstractTableModel):
    def __init__(self, localizer: Localizer, parent: QWidget) -> None:
        super().__init__(parent)
        self._localizer = localizer
        self._observations: tuple[IntegrityTestObservation, ...] = ()

    def set_observations(self, observations: tuple[IntegrityTestObservation, ...]) -> None:
        self.beginResetModel()
        self._observations = observations
        self.endResetModel()

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex | None = None) -> int:  # noqa: N802
        return 0 if parent is not None and parent.isValid() else len(self._observations)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex | None = None) -> int:  # noqa: N802
        return 0 if parent is not None and parent.isValid() else len(_COLUMNS)

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid() or role != Qt.ItemDataRole.DisplayRole:
            return None
        if not 0 <= index.row() < len(self._observations) or not 0 <= index.column() < len(_COLUMNS):
            return None
        value = getattr(self._observations[index.row()], _COLUMNS[index.column()])
        return f"{value:.12g}" if isinstance(value, float) else value

    def headerData(  # noqa: N802
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object:
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            if 0 <= section < len(_COLUMNS):
                return self._localizer.text(f"integrity_tests.column_{_COLUMNS[section]}")
        return super().headerData(section, orientation, role)


class IntegrityTestJournalDialog(QDialog):
    def __init__(
        self,
        journal: IntegrityTestJournal,
        parent: QWidget | None = None,
        *,
        language: AppLanguage = AppLanguage.RU,
    ) -> None:
        super().__init__(parent)
        self.journal = journal
        self.localizer = Localizer.create(language)
        self.setWindowTitle(self._t("title"))

        layout = QVBoxLayout(self)
        well = self._text_label(self._t("well", name=journal.well.name))
        layout.addWidget(well)
        layout.addWidget(self._text_label(self._t("note")))

        self.table = QTableView()
        self.model = _IntegrityTestTableModel(self.localizer, self.table)
        self.table.setModel(self.model)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setDefaultSectionSize(118)
        self.table.setColumnWidth(_COLUMNS.index("source"), 200)
        layout.addWidget(self.table, 1)
        self.model.set_observations(journal.observations)

        self.message = self._text_label(self._t("count", count=self.model.rowCount()))
        layout.addWidget(self.message)
        controls = QHBoxLayout()
        self.import_button = QPushButton(self._t("import_csv"))
        self.import_button.clicked.connect(self._choose_csv)
        controls.addWidget(self.import_button)
        controls.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.localizer.text("common.close"))
        buttons.rejected.connect(self.reject)
        controls.addWidget(buttons)
        layout.addLayout(controls)
        fit_window_to_screen(self, preferred=QSize(1040, 530), minimum=QSize(580, 350))

    def _t(self, key: str, **values: object) -> str:
        return self.localizer.text(f"integrity_tests.{key}", **values)

    @staticmethod
    def _text_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        return label

    def _choose_csv(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, self._t("import_csv"), "", "CSV (*.csv)")
        if not filename:
            return
        try:
            result = self.journal.import_csv(Path(filename))
        except IntegrityImportConflict as exc:
            self.message.setText(self._t(
                "conflict", line=exc.line, test_id=exc.test_id, stage=exc.stage,
                saved_stage=exc.saved_stage, details=exc.details,
            ))
            return
        except IntegrityTestError as exc:
            self.message.setText(self._t("import_error", reason=str(exc)))
            return
        self.model.set_observations(self.journal.observations)
        self.message.setText(self._t("imported", added=result.added, repeated=result.repeated))
