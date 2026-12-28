"""Explicit candidate selection for the first interactive PDF export mode."""

from PySide6.QtCore import QSize, Qt
from shiboken6 import delete, isValid
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from geoworkbench.services.interpretation_presentation_intervals import PresentationIntervalCatalog
from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui.window_geometry import fit_window_to_screen


class PresentationSelectionDialog(QDialog):
    def __init__(
        self, parent: QWidget, catalog: PresentationIntervalCatalog, language: AppLanguage,
    ) -> None:
        super().__init__(parent)
        title, help_text = {
            AppLanguage.RU: ("Интерактивный PDF", "Выберите кандидатные интервалы. Без выбора сохраняется обзор."),
            AppLanguage.KK: ("Интерактивті PDF", "Кандидат аралықтарды таңдаңыз. Таңдау болмаса, шолу сақталады."),
            AppLanguage.EN: ("Interactive PDF", "Choose candidate intervals. An empty selection exports an overview."),
        }[language]
        self.setWindowTitle(title)
        layout = QVBoxLayout(self)
        label = QLabel(help_text)
        label.setWordWrap(True)
        layout.addWidget(label)
        self.intervals = QListWidget(self)
        self.intervals.setObjectName("interactive-pdf-candidate-selection")
        layout.addWidget(self.intervals)
        for interval in catalog.intervals:
            if interval.source != "method_candidate":
                continue
            item = QListWidgetItem(
                f"{interval.top_depth}–{interval.bottom_depth} {catalog.depth_unit} · {interval.label}",
                self.intervals,
            )
            item.setData(Qt.ItemDataRole.UserRole, interval.object_id)
            item.setCheckState(Qt.CheckState.Unchecked)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        fit_window_to_screen(self, preferred=QSize(620, 390), minimum=QSize(380, 240))

    def exec_and_select(self) -> tuple[str, ...] | None:
        """Read the selection before releasing the finished native dialog."""
        try:
            if self.exec() != QDialog.DialogCode.Accepted:
                return None
            return self.selected_ids()
        finally:
            if isValid(self):
                delete(self)

    def selected_ids(self) -> tuple[str, ...]:
        selected = []
        for row in range(self.intervals.count()):
            item = self.intervals.item(row)
            if item.checkState() == Qt.CheckState.Checked:
                selected.append(str(item.data(Qt.ItemDataRole.UserRole)))
        return tuple(selected)
