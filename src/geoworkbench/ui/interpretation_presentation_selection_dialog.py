"""Explicit object selection and current-axis review for interactive PDF."""

from PySide6.QtCore import QSize, Qt
from shiboken6 import delete, isValid
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QListWidget, QListWidgetItem,
    QPlainTextEdit, QVBoxLayout, QWidget,
)

from geoworkbench.domain.report_annotations import ReportAnnotationKind
from geoworkbench.services.interpretation_presentation_annotations import PresentationAnnotation
from geoworkbench.services.interpretation_presentation_content import (
    PresentationAnnotationCard, PresentationContentData,
)
from geoworkbench.services.interpretation_presentation_intervals import (
    PresentationIntervalCatalog, PresentationReportInterval,
)
from geoworkbench.services.interpretation_presentation_legacy_alignment import PresentationLegacyAlignmentData
from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui.window_geometry import fit_window_to_screen


def _annotation_kind(annotation: PresentationAnnotation, language: AppLanguage) -> str:
    labels = {
        AppLanguage.RU: ("Текст", "Выноска", "Стрелка", "Выделение интервала", "Примечание", "Символ"),
        AppLanguage.KK: ("Мәтін", "Түсіндірме", "Көрсеткі", "Аралықты белгілеу", "Ескертпе", "Таңба"),
        AppLanguage.EN: ("Text", "Callout", "Arrow", "Interval highlight", "Remark", "Symbol"),
    }[language]
    kinds = (
        ReportAnnotationKind.TEXT, ReportAnnotationKind.CALLOUT, ReportAnnotationKind.ARROW,
        ReportAnnotationKind.INTERVAL_HIGHLIGHT, ReportAnnotationKind.REMARK, ReportAnnotationKind.SYMBOL,
    )
    kind = labels[kinds.index(annotation.kind)]
    return f"{kind} ({annotation.symbol_id.value})" if annotation.symbol_id is not None else kind


class PresentationSelectionDialog(QDialog):
    def __init__(
        self, parent: QWidget, catalog: PresentationIntervalCatalog, language: AppLanguage,
        annotations: tuple[PresentationAnnotation, ...] = (),
    ) -> None:
        super().__init__(parent)
        title, help_text, candidate_label, authored_label, annotation_label = {
            AppLanguage.RU: ("Интерактивный PDF", "Выберите интервалы и отметки. Без выбора сохраняется обзор.",
                             "Кандидат по методике", "Авторский интервал", "Авторская отметка"),
            AppLanguage.KK: ("Интерактивті PDF", "Аралықтар мен белгілерді таңдаңыз. Таңдау болмаса, шолу сақталады.",
                             "Әдістемелік үміткер", "Авторлық аралық", "Авторлық белгі"),
            AppLanguage.EN: ("Interactive PDF", "Choose intervals and annotations. An empty selection exports an overview.",
                             "Method candidate", "Authored interval", "Authored annotation"),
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
        for annotation in annotations:
            depth = str(annotation.top_depth)
            if annotation.bottom_depth != annotation.top_depth:
                depth += f"–{annotation.bottom_depth}"
            item = QListWidgetItem(
                f"{depth} {catalog.depth_unit} · {annotation_label} · "
                f"{_annotation_kind(annotation, language)} · {annotation.text}",
                self.intervals,
            )
            item.setData(Qt.ItemDataRole.UserRole, annotation.object_id)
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
            coordinates = f"{original}: {row.original_top}–{row.original_bottom} {alignment.depth_unit}"
            if isinstance(item, PresentationReportInterval) and item.source == "authored_interval":
                lines += [
                    f"{item.interpretation_name or ''} · {item.label} ({row.record_id})",
                    coordinates,
                    f"{displayed}: {item.top_depth}–{item.bottom_depth} {alignment.depth_unit}",
                    item.interval_type or "", item.comment, "",
                ]
            elif isinstance(item, PresentationAnnotationCard):
                annotation = item.annotation
                lines += [
                    f"{_annotation_kind(annotation, language)} ({row.record_id})",
                    coordinates,
                    f"{displayed}: {annotation.top_depth}–{annotation.bottom_depth} {alignment.depth_unit}",
                    annotation.track_key or "", annotation.text,
                ]
                if not item.requested_curve_keys:
                    lines.append({
                        AppLanguage.RU: "Значения кривых не запрошены.",
                        AppLanguage.KK: "Қисық мәндері сұралмаған.",
                        AppLanguage.EN: "No curve values requested.",
                    }[language])
                lines.append("")
            else:
                raise ValueError("Authored object review required")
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
