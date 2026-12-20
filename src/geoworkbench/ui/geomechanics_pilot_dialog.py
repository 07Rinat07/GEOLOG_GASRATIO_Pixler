from __future__ import annotations

from html import escape

from PySide6.QtCore import QLocale, QSize, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHeaderView,
    QLabel,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from geoworkbench.domain.models import Dataset, Well
from geoworkbench.project.geomechanics_pilot import assess_geomechanics_pilot
from geoworkbench.project.pressure_comparison import (
    PressureComparisonStatus,
    PressureEvaluationStatus,
    compare_hydrostatic_pressure,
    evaluate_hydrostatic_pressure,
)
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
        self.number_locale = QLocale(language.value)
        self.number_locale.setNumberOptions(QLocale.NumberOption.OmitGroupSeparator)
        self.setWindowTitle(self._t("title"))

        root = QVBoxLayout(self)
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

        self.tabs = QTabWidget()
        readiness_page = QWidget()
        readiness_layout = QVBoxLayout(readiness_page)
        note = QLabel(self._t("note"))
        note.setWordWrap(True)
        readiness_layout.addWidget(note)
        self.table = self._read_only_table("check", "status", "data", "count")
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        readiness_layout.addWidget(self.table)
        self.tabs.addTab(readiness_page, self._t("readiness_tab"))

        self.pressure_page = QWidget()
        pressure_layout = QVBoxLayout(self.pressure_page)
        self.evaluation_only = QCheckBox(self._t("evaluation_only"))
        self.evaluation_only.toggled.connect(self._show_pressure_comparison)
        pressure_layout.addWidget(self.evaluation_only)
        self.pressure_status = QLabel()
        self.pressure_status.setWordWrap(True)
        self.pressure_status.setTextFormat(Qt.TextFormat.PlainText)
        pressure_layout.addWidget(self.pressure_status)
        pressure_note = QLabel(self._t("comparison_note"))
        pressure_note.setWordWrap(True)
        pressure_layout.addWidget(pressure_note)
        self.pressure_table = self._read_only_table(
            "comparison_method", "comparison_observed_tvd", "comparison_profile_tvd",
            "comparison_observed", "comparison_calculated", "comparison_residual",
        )
        self.pressure_table.horizontalHeader().setStretchLastSection(True)
        pressure_layout.addWidget(self.pressure_table)
        self.tabs.addTab(self.pressure_page, self._t("comparison_tab"))
        root.addWidget(self.tabs)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(
            self.localizer.text("common.close")
        )
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.dataset_selector.currentIndexChanged.connect(self._show_checks)
        self.tabs.currentChanged.connect(self._show_pressure_comparison)
        self._show_checks()
        fit_window_to_screen(self, preferred=QSize(860, 590), minimum=QSize(570, 380))

    def _t(self, key: str, **values: object) -> str:
        return self.localizer.text(f"geomechanics_pilot.{key}", **values)

    def _read_only_table(self, *keys: str) -> QTableWidget:
        table = QTableWidget(0, len(keys))
        table.setHorizontalHeaderLabels([self._t(key) for key in keys])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setAlternatingRowColors(True)
        table.verticalHeader().hide()
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        return table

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

        self.pressure_table.setRowCount(0)
        self.pressure_status.clear()
        self._show_pressure_comparison()

    def _show_pressure_comparison(self) -> None:
        if self.tabs.currentWidget() is not self.pressure_page:
            return
        selected = self.well.datasets.get(self.dataset_selector.currentData())
        comparison = compare_hydrostatic_pressure(selected)
        rows = comparison.rows
        message = f"comparison_{comparison.status.value}"
        state_note = ""
        if self.evaluation_only.isChecked() and comparison.status is PressureComparisonStatus.READY:
            evaluation = evaluate_hydrostatic_pressure(comparison)
            rows = evaluation.rows
            if evaluation.status is not PressureEvaluationStatus.READY:
                message = f"evaluation_{evaluation.status.value}"
            if evaluation.reservoir_state is not None:
                state_note = self._t(
                    "evaluation_state_summary",
                    state=evaluation.reservoir_state or "—",
                    excluded=evaluation.excluded_by_state,
                )
            elif evaluation.status is PressureEvaluationStatus.READY:
                state_note = self._t("evaluation_state_unchecked")
        covered = sum(row.calculated_mpa is not None for row in rows)
        anchor = comparison.reference_tvd_m
        summary = self._t(
            message,
            covered=covered,
            total=len(rows),
            datum=comparison.datum or "—",
            basis=self._t(f"comparison_basis_{comparison.basis}") if comparison.basis else "—",
            anchor="—" if anchor is None else self.number_locale.toString(anchor, "f", 3),
        )
        self.pressure_status.setText(f"{summary}\n{state_note}" if state_note else summary)
        self.pressure_table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            observation = row.observation
            method = QTableWidgetItem(observation.method)
            method.setToolTip(self._t(
                "comparison_observation_detail",
                formation=escape(observation.formation),
                phase=self._t(f"comparison_phase_{observation.phase}"),
                date=escape(observation.date),
                source=escape(observation.source),
                role=self._t(f"evaluation_role_{observation.role}"),
                group=escape(observation.test_group) or "—",
                state=escape(observation.reservoir_state or "—"),
            ))
            self.pressure_table.setItem(index, 0, method)
            for column, value in enumerate((
                observation.tvd_m, row.profile_tvd_m, row.observed_mpa, row.calculated_mpa,
                row.residual_mpa,
            ), start=1):
                digits = 3 if column <= 2 else 6
                item = QTableWidgetItem(
                    "" if value is None else self.number_locale.toString(value, "f", digits)
                )
                item.setData(Qt.ItemDataRole.UserRole, value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.pressure_table.setItem(index, column, item)
