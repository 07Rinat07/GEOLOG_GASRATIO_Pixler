from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from geoworkbench.calculations.normal_compaction import DepthSpan, NormalCompactionResult
from geoworkbench.project.nct_controller import (
    NctCalculationController,
    NctExclusion,
    NctExclusionReason,
)
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.ui.window_geometry import fit_window_to_screen


class NctCalculationDialog(QDialog):
    def __init__(
        self,
        controller: NctCalculationController,
        depth_minimum: float,
        depth_maximum: float,
        parent: QWidget | None = None,
        *,
        language: AppLanguage = AppLanguage.RU,
    ) -> None:
        super().__init__(parent)
        self.controller = controller
        self.localizer = Localizer.create(language)
        self.calculation_result: NormalCompactionResult | None = None
        self._limits = (depth_minimum, depth_maximum)
        dataset = controller.session.current_dataset
        self._dataset_id = None if dataset is None else dataset.dataset_id
        self._index_id = None if dataset is None else dataset.active_index_id
        self.setWindowTitle(self._t("nct.window_title"))
        root = QVBoxLayout(self)
        warning = QLabel(self._t("nct.warning"))
        warning.setWordWrap(True)
        root.addWidget(warning)
        form = QFormLayout()
        if dataset is not None:
            index = dataset.active_index
            axis = QLabel(
                f"{index.index_type.value.upper()} · {index.mnemonic} [{index.unit or '–'}]"
            )
            axis.setTextFormat(Qt.TextFormat.PlainText)
            form.addRow(self._t("nct.depth_axis"), axis)
        self.source_input = QComboBox()
        sources = controller.corrected_sources()
        if len(sources) != 1:
            self.source_input.addItem(self._t("nct.select_source"))
        for curve in sources:
            meta = curve.metadata
            label = f"{meta.original_mnemonic} [{meta.unit or '–'}]"
            if meta.description:
                label = f"{label} · {meta.description}"
            self.source_input.addItem(label, meta.curve_id)
        form.addRow(self._t("nct.source"), self.source_input)
        self.top_input = self._depth_input(depth_minimum, depth_maximum, depth_minimum)
        self.bottom_input = self._depth_input(depth_minimum, depth_maximum, depth_maximum)
        self.minimum_points_input = QSpinBox()
        self.minimum_points_input.setRange(2, 1_000_000)
        self.minimum_points_input.setValue(3)
        form.addRow(self._t("nct.calibration_top"), self.top_input)
        form.addRow(self._t("nct.calibration_bottom"), self.bottom_input)
        form.addRow(self._t("nct.minimum_points"), self.minimum_points_input)
        root.addLayout(form)
        self.intervals = QTableWidget(0, 3)
        self.intervals.setHorizontalHeaderLabels(
            [
                self._t("nct.interval_purpose"),
                self._t("nct.interval_top"),
                self._t("nct.interval_bottom"),
            ]
        )
        header = self.intervals.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.intervals.setColumnWidth(1, 125)
        self.intervals.setColumnWidth(2, 125)
        self.intervals.verticalHeader().setDefaultSectionSize(
            self.top_input.sizeHint().height() + 6
        )
        self.intervals.setMinimumHeight(92)
        root.addWidget(self.intervals, 1)
        interval_actions = QHBoxLayout()
        add_interval = QPushButton(self._t("nct.add_interval"))
        add_interval.clicked.connect(self._append_interval)
        remove_interval = QPushButton(self._t("nct.remove_interval"))
        remove_interval.clicked.connect(self._remove_interval)
        interval_actions.addWidget(add_interval)
        interval_actions.addWidget(remove_interval)
        interval_actions.addStretch(1)
        root.addLayout(interval_actions)
        self.exclude_not_drilling = QCheckBox(self._t("nct.exclude_not_drilling"))
        self.exclude_not_drilling.setEnabled(controller.drilling_mode_available())
        self.exclude_not_drilling.setToolTip(self._t("nct.exclusion_input"))
        root.addWidget(self.exclude_not_drilling)
        self.confirm_intervals = QCheckBox(self._t("nct.confirm_intervals"))
        root.addWidget(self.confirm_intervals)
        legend = QLabel(self._t("nct.quality_legend"))
        legend.setWordWrap(True)
        root.addWidget(legend)
        self.summary = QLabel()
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setWordWrap(True)
        root.addWidget(self.summary)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self._t("nct.calculate"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(
            self._t("common.cancel")
        )
        self.buttons.accepted.connect(self._calculate)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)
        fit_window_to_screen(
            self,
            preferred=QSize(650, 560),
            minimum=QSize(500, 470),
        )

    @staticmethod
    def _depth_input(minimum: float, maximum: float, value: float) -> QDoubleSpinBox:
        field = QDoubleSpinBox()
        field.setDecimals(6)
        field.setRange(minimum, maximum)
        field.setValue(value)
        return field

    def _t(self, key: str, **values: object) -> str:
        return self.localizer.text(key, **values)

    def _append_interval(self) -> None:
        row = self.intervals.rowCount()
        self.intervals.insertRow(row)
        purpose = QComboBox()
        purpose.addItem(self._t("nct.interval_calibration"))
        for reason in NctExclusionReason:
            purpose.addItem(self._t(f"nct.exclude_{reason.value}"), reason.value)
        self.intervals.setCellWidget(row, 0, purpose)
        top, bottom = self._limits
        self.intervals.setCellWidget(row, 1, self._depth_input(top, bottom, self.top_input.value()))
        self.intervals.setCellWidget(
            row, 2, self._depth_input(top, bottom, self.bottom_input.value())
        )
        self.intervals.setCurrentCell(row, 0)

    def _remove_interval(self) -> None:
        row = self.intervals.currentRow()
        if row >= 0:
            self.intervals.removeRow(row)

    def _additional_intervals(self) -> tuple[tuple[DepthSpan, ...], tuple[NctExclusion, ...]]:
        calibration: list[DepthSpan] = []
        exclusions: list[NctExclusion] = []
        for row in range(self.intervals.rowCount()):
            purpose, top, bottom = (self.intervals.cellWidget(row, col) for col in range(3))
            if not (
                isinstance(purpose, QComboBox)
                and isinstance(top, QDoubleSpinBox)
                and isinstance(bottom, QDoubleSpinBox)
            ):
                raise ValueError(self._t("nct.invalid_interval"))
            reason = purpose.currentData()
            span = (top.value(), bottom.value())
            if reason is None:
                calibration.append(span)
            else:
                exclusions.append(NctExclusion(*span, NctExclusionReason(reason)))
        return tuple(calibration), tuple(exclusions)

    def _calculate(self) -> None:
        dataset = self.controller.session.current_dataset
        if dataset is None or (
            dataset.dataset_id != self._dataset_id or dataset.active_index_id != self._index_id
        ):
            self.summary.setText(self._t("nct.dataset_changed"))
            return
        if not self.confirm_intervals.isChecked():
            self.summary.setText(self._t("nct.confirm_required"))
            return
        try:
            calibration, exclusions = self._additional_intervals()
            source_id = self.source_input.currentData()
            self.calculation_result = self.controller.calculate(
                self.top_input.value(),
                self.bottom_input.value(),
                minimum_points=self.minimum_points_input.value(),
                additional_calibration_intervals=calibration,
                exclusions=exclusions,
                exclude_not_drilling=self.exclude_not_drilling.isChecked(),
                corrected_curve_id=source_id,
            )
        except (RuntimeError, ValueError) as exc:
            self.summary.setText(str(exc))
            return
        self.summary.setText(
            self._t(
                "nct.result",
                points=self.calculation_result.calibration_points,
                slope=f"{self.calculation_result.slope:.8g}",
                rmse=f"{self.calculation_result.rmse:.8g}",
                excluded=self.calculation_result.excluded_points,
                extrapolated=self.calculation_result.extrapolated_points,
            )
        )
        self.accept()
