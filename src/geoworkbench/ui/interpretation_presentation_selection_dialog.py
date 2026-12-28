"""Explicit interval selection and current-axis review for interactive PDF."""

from PySide6.QtCore import QSize, Qt
from shiboken6 import delete, isValid
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QListWidget, QListWidgetItem,
    QPlainTextEdit, QVBoxLayout, QWidget,
)

from geoworkbench.services.interpretation_presentation_content import PresentationContentData
from geoworkbench.services.interpretation_presentation_intervals import (
    PresentationIntervalCatalog, PresentationReportInterval,
)
from geoworkbench.services.interpretation_presentation_legacy_alignment import PresentationLegacyAlignmentData
from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui.window_geometry import fit_window_to_screen


class PresentationSelectionDialog(QDialog):
    def __init__(
        self, parent: QWidget, catalog: PresentationIntervalCatalog, language: AppLanguage,
    ) -> None:
        super().__init__(parent)
        title, help_text, candidate_label, authored_label = {
            AppLanguage.RU: ("Интерактивный PDF", "Выберите интервалы. Без выбора сохраняется обзор.",
                             "Кандидат по методике", "Авторский интервал"),
            AppLanguage.KK: ("Интерактивті PDF", "Аралықтарды таңдаңыз. Таңдау болмаса, шолу сақталады.",
                             "Әдістемелік үміткер", "Авторлық аралық"),
            AppLanguage.EN: ("Interactive PDF", "Choose intervals. An empty selection exports an overview.",
                             "Method candidate", "Authored interval"),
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
            source = candidate_label if interval.source == "method_candidate" else authored_label
            item = QListWidgetItem(
                f"{interval.top_depth}–{interval.bottom_depth} {catalog.depth_unit} · {source} · {interval.label}",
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


class PresentationLegacyAlignmentDialog(QDialog):
    """Show exact authored coordinates and require explicit current-axis consent."""

    def __init__(
        self, parent: QWidget, alignment: PresentationLegacyAlignmentData,
        content: PresentationContentData, language: AppLanguage,
    ) -> None:
        super().__init__(parent)
        title, warning, current_axis, original, displayed, confirm = {
            AppLanguage.RU: (
                "Подтверждение глубинной оси",
                "Историческая ось авторских записей неизвестна. Подтвердите их исходные координаты "
                "на текущей оси без пересчёта.",
                "Текущая ось", "Исходные координаты", "Интервал отчёта", "Подтвердить текущую ось",
            ),
            AppLanguage.KK: (
                "Тереңдік осін растау",
                "Авторлық жазбалардың тарихи осі белгісіз. Бастапқы координаттарды ағымдағы осьте "
                "қайта есептемей растаңыз.",
                "Ағымдағы ось", "Бастапқы координаттар", "Есеп аралығы", "Ағымдағы осьті растау",
            ),
            AppLanguage.EN: (
                "Confirm depth axis",
                "The historical axis of authored records is unknown. Confirm the original coordinates "
                "on the current axis without conversion.",
                "Current axis", "Original coordinates", "Report interval", "Confirm current axis",
            ),
        }[language]
        self.setWindowTitle(title)
        layout = QVBoxLayout(self)
        self.details = QPlainTextEdit(self)
        self.details.setObjectName("presentation-legacy-axis-review")
        self.details.setReadOnly(True)
        objects = {obj.object_id: obj for obj in content.objects}
        lines = [
            warning,
            f"{current_axis}: {alignment.axis_type.value.upper()} · {alignment.depth_unit} · {alignment.axis_id}",
            "",
        ]
        for row in alignment.rows:
            item = objects[row.object_id]
            if not isinstance(item, PresentationReportInterval) or item.source != "authored_interval":
                raise ValueError("Authored interval review required")
            lines += [
                f"{item.interpretation_name or ''} · {item.label} ({row.record_id})",
                f"{original}: {row.original_top}–{row.original_bottom} {alignment.depth_unit}",
                f"{displayed}: {item.top_depth}–{item.bottom_depth} {alignment.depth_unit}",
                item.interval_type or "", item.comment, "",
            ]
        self.details.setPlainText("\n".join(lines))
        layout.addWidget(self.details)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(confirm)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        fit_window_to_screen(self, preferred=QSize(680, 460), minimum=QSize(400, 260))

    def exec_and_confirm(self) -> bool:
        try:
            return self.exec() == QDialog.DialogCode.Accepted
        finally:
            if isValid(self):
                delete(self)
