from __future__ import annotations

from math import isfinite

from PySide6.QtCore import QLocale, QSize, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from geoworkbench.project.interwell_pressure import (
    InterwellPressureComparison,
    InterwellPressureUncertainty,
    WellPressure,
    compare_interwell_pressure,
    estimate_interwell_uncertainty,
    load_single_well_pressure,
    load_well_pressures,
)
from geoworkbench.project.pressure_observations import PressureObservationError
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.ui.gas_depletion_dialog import GasDepletionDialog
from geoworkbench.ui.interwell_pressure_chart import InterwellPressureChart
from geoworkbench.ui.pressure_series_dialog import PressureSeriesDialog
from geoworkbench.ui.window_geometry import fit_window_to_screen


def _label(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


class InterwellPressureDialog(QDialog):
    """Run a comparison from external observations without changing the open project."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        language: AppLanguage = AppLanguage.RU,
        well_names: tuple[str, ...] = (),
        reference_name: str = "",
    ) -> None:
        super().__init__(parent)
        self.localizer = Localizer.create(language)
        self.number_locale = QLocale(language.value)
        self.number_locale.setNumberOptions(QLocale.NumberOption.OmitGroupSeparator)
        self.setWindowTitle(self._t("title"))
        root = QVBoxLayout(self)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 2, 2)
        self.scroll_area.setWidget(page)
        root.addWidget(self.scroll_area)

        layout.addWidget(_label(self._t("instructions")))
        layout.addLayout(self._sources(well_names, reference_name))
        self._add_options(layout)
        self._add_results(layout)
        root.addLayout(self._footer())
        for name in self.names.values():
            name.currentTextChanged.connect(self._clear)
        for field in (*self.files.values(), self.density, *self.std_fields.values()):
            field.textChanged.connect(self._clear)
        self.use_monitor.toggled.connect(self._clear)
        self.use_uncertainty.toggled.connect(self._clear)
        self._clear()
        fit_window_to_screen(self, preferred=QSize(880, 730), minimum=QSize(570, 380))

    def _t(self, key: str, **values: object) -> str:
        return self.localizer.text(f"interwell.{key}", **values)

    def _sources(self, well_names: tuple[str, ...], reference_name: str) -> QGridLayout:
        self.use_monitor = QCheckBox(self._t("monitor"))
        self.names: dict[str, QComboBox] = {}
        self.files: dict[str, QLineEdit] = {}
        sources = QGridLayout()
        sources.setColumnStretch(1, 1)
        sources.setColumnStretch(2, 3)
        for row, role in enumerate(("reference", "control", "monitor")):
            title = self._t(role)
            name = QComboBox()
            name.setEditable(True)
            if (completer := name.completer()) is not None:
                completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
            name.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            name.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            name.setMinimumContentsLength(10)
            name.addItems(well_names)
            name.setCurrentIndex(-1)
            if (editor := name.lineEdit()) is not None:
                editor.setPlaceholderText(self._t("well"))
            name.setAccessibleName(f"{title} · {self._t('well')}")
            if role == "reference":
                name.setEditText(reference_name)
            filename = QLineEdit()
            filename.setPlaceholderText(self._t(f"{role}_file"))
            filename.setAccessibleName(f"{title} · CSV")
            browse = QPushButton(self.localizer.text("geomechanics.choose_csv"))
            browse.setAutoDefault(False)
            browse.setAccessibleName(f"{title} · {browse.text()}")
            browse.clicked.connect(lambda checked=False, key=role: self._browse(key))
            sources.addWidget(self.use_monitor if role == "monitor" else QLabel(title), row, 0)
            for column, widget in enumerate((name, filename, browse), start=1):
                sources.addWidget(widget, row, column)
                if role == "monitor":
                    widget.setEnabled(False)
                    self.use_monitor.toggled.connect(widget.setEnabled)
            self.names[role] = name
            self.files[role] = filename
        return sources

    def _add_options(self, layout: QVBoxLayout) -> None:
        options = QHBoxLayout()
        self.density = QLineEdit()
        self.density.setAccessibleName(self.localizer.text("geomechanics.fluid_density"))
        self.density.setMaximumWidth(130)
        options.addWidget(QLabel(self.density.accessibleName()))
        options.addWidget(self.density)
        options.addStretch()
        self.use_uncertainty = QCheckBox(self._t("estimate"))
        options.addWidget(self.use_uncertainty)
        layout.addLayout(options)

        inputs = QWidget()
        grid = QGridLayout(inputs)
        grid.setContentsMargins(0, 0, 0, 0)
        self.std_fields: dict[str, QLineEdit] = {}
        for column, key in enumerate(("pressure_std", "depth_std", "density_std")):
            field = QLineEdit()
            field.setAccessibleName(self._t(key))
            grid.addWidget(_label(self._t(key)), 0, column)
            grid.addWidget(field, 1, column)
            grid.setColumnStretch(column, 1)
            self.std_fields[key] = field
        grid.addWidget(_label(self._t("assumptions")), 2, 0, 1, 3)
        self.gauge_fields: dict[str, QLineEdit] = {}
        for column, key in enumerate(("control_std", "monitor_start_std", "monitor_end_std")):
            field = QLineEdit()
            field.setAccessibleName(self._t(key))
            field.setPlaceholderText(self._t("same_std"))
            grid.addWidget(_label(self._t(key)), 3, column)
            grid.addWidget(field, 4, column)
            self.gauge_fields[key] = field
        self.correlation = QLineEdit()
        self.correlation.setAccessibleName(self._t("correlation"))
        self.correlation.setPlaceholderText("0")
        grid.addWidget(_label(self._t("correlation")), 5, 0, 1, 2)
        grid.addWidget(self.correlation, 5, 2)
        for key, field in (*self.gauge_fields.items(), ("correlation", self.correlation)):
            field.textChanged.connect(self._clear)
            if key != "control_std":
                field.setEnabled(False)
                self.use_monitor.toggled.connect(field.setEnabled)
        inputs.hide()
        self.use_uncertainty.toggled.connect(inputs.setVisible)
        layout.addWidget(inputs)

    def _add_results(self, layout: QVBoxLayout) -> None:
        self.results = QWidget()
        metrics = QGridLayout(self.results)
        metrics.setContentsMargins(0, 6, 0, 0)
        self.values: dict[str, QLabel] = {}
        for column, key in enumerate(("difference", "change", "residual")):
            caption = _label(self._t(key))
            value = _label()
            font = value.font()
            font.setBold(True)
            value.setFont(font)
            metrics.setColumnStretch(column, 1)
            metrics.addWidget(caption, 0, column)
            metrics.addWidget(value, 1, column)
            self.values[key] = value
        self.uncertainty = _label()
        self.summary = _label()
        metrics.addWidget(self.uncertainty, 2, 0, 1, 3)
        metrics.addWidget(self.summary, 3, 0, 1, 3)
        layout.addWidget(self.results)
        self.chart = InterwellPressureChart(language=self.localizer.language)
        layout.addWidget(self.chart, 1)
        self.note = _label()
        layout.addWidget(self.note)

    def _footer(self) -> QHBoxLayout:
        footer = QHBoxLayout()
        self.series_button = QPushButton(self.localizer.text("pressure_series.action"))
        self.series_button.setAutoDefault(False)
        self.series_button.clicked.connect(self._check_series)
        footer.addWidget(self.series_button)
        self.depletion_button = QPushButton(self.localizer.text("depletion.action"))
        self.depletion_button.setAutoDefault(False)
        self.depletion_button.clicked.connect(self._depletion)
        footer.addWidget(self.depletion_button)
        self.error_label = _label()
        footer.addWidget(self.error_label, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(
            self.localizer.text("common.close")
        )
        buttons.rejected.connect(self.reject)
        self.compare_button = buttons.addButton(
            self._t("compare"), QDialogButtonBox.ButtonRole.ActionRole
        )
        self.compare_button.setProperty("uiRole", "primary")
        self.compare_button.setDefault(True)
        self.compare_button.clicked.connect(self._compare)
        footer.addWidget(buttons)
        return footer

    def _depletion(self) -> None:
        dialog = GasDepletionDialog(self, language=self.localizer.language)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def _check_series(self) -> None:
        dialog = PressureSeriesDialog(self, language=self.localizer.language)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def _browse(self, role: str) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self, self._t(role), self.files[role].text(), "CSV (*.csv)"
        )
        if filename:
            self.files[role].setText(filename)

    def _clear(self) -> None:
        self.error_label.clear()
        self.results.hide()
        for value in self.values.values():
            value.clear()
        self.uncertainty.clear()
        self.summary.clear()
        self.chart.clear()
        self.note.clear()
        self.note.hide()

    def _number(self, field: QLineEdit, *, positive: bool = False) -> float:
        value, ok = QLocale.c().toDouble(field.text().strip().replace(",", "."))
        if not ok or not isfinite(value) or value < 0 or (positive and value == 0):
            field.setFocus()
            raise PressureObservationError(
                self._t("positive" if positive else "nonnegative", field=field.accessibleName())
            )
        return value

    def _gauge_std(self, key: str) -> float | None:
        field = self.gauge_fields[key]
        return self._number(field) if field.isEnabled() and field.text().strip() else None

    def _monitor_correlation(self) -> float:
        if not self.use_monitor.isChecked() or not self.correlation.text().strip():
            return 0.0
        value, ok = QLocale.c().toDouble(self.correlation.text().strip().replace(",", "."))
        if not ok or not -1 <= value <= 1:
            self.correlation.setFocus()
            raise PressureObservationError(self._t("invalid_correlation"))
        return value

    def _source(self, role: str) -> tuple[WellPressure, ...]:
        name = self.names[role].currentText().strip()
        filename = self.files[role].text().strip()
        if not name or not filename:
            (self.files[role] if name else self.names[role]).setFocus()
            raise PressureObservationError(self._t("missing_source", role=self._t(role)))
        try:
            if role == "monitor":
                return load_well_pressures(name, filename)
            return (load_single_well_pressure(name, filename),)
        except PressureObservationError as exc:
            self.files[role].setFocus()
            raise PressureObservationError(f"{self._t(role)} · CSV — {exc}") from exc

    def _compare(self) -> None:
        self._clear()
        try:
            reference, = self._source("reference")
            control, = self._source("control")
            monitor = self._source("monitor") if self.use_monitor.isChecked() else None
            density = self._number(self.density, positive=True)
            estimate = None
            if self.use_uncertainty.isChecked():
                estimate = estimate_interwell_uncertainty(
                    reference,
                    control,
                    fluid_density_kg_m3=density,
                    monitor=monitor,
                    pressure_std_kpa=self._number(self.std_fields["pressure_std"]),
                    control_std_kpa=self._gauge_std("control_std"),
                    monitor_start_std_kpa=self._gauge_std("monitor_start_std"),
                    monitor_end_std_kpa=self._gauge_std("monitor_end_std"),
                    monitor_correlation=self._monitor_correlation(),
                    depth_std_m=self._number(self.std_fields["depth_std"]),
                    density_std_kg_m3=self._number(self.std_fields["density_std"]),
                )
                if not isfinite(estimate.residual_std_mpa * 1000):
                    raise PressureObservationError(self._t("invalid"))
                result = estimate.comparison
            else:
                result = compare_interwell_pressure(
                    reference, control, fluid_density_kg_m3=density, monitor=monitor
                )
        except PressureObservationError as exc:
            self.error_label.setText(str(exc))
            return
        except (ValueError, OSError, OverflowError):
            self.error_label.setText(self._t("invalid"))
            return
        self._show_results(reference, control, result, estimate)
        self.chart.set_comparison(reference, control, result, monitor)
        # Keep the numbers above the chart in view on short screens.
        self.scroll_area.verticalScrollBar().setValue(self.results.y())

    def _format(self, value: float) -> str:
        return self.number_locale.toString(value, "g", 10)

    def _show_results(
        self,
        reference: WellPressure,
        control: WellPressure,
        result: InterwellPressureComparison,
        estimate: InterwellPressureUncertainty | None,
    ) -> None:
        for key, value in (
            ("difference", result.difference_mpa),
            ("change", result.temporal_change_mpa),
            ("residual", result.residual_mpa),
        ):
            text = "—"
            if value is not None:
                sign = "+" if value > 0 else ""
                text = f"{sign}{self._format(value)} {self._t('mpa')}"
            self.values[key].setText(text)
        corrected = result.temporal_change_mpa is not None
        if estimate is not None:
            self.uncertainty.setText(self._t(
                "corrected_std" if corrected else "transfer_std",
                model=self.number_locale.toString(estimate.model_std_mpa * 1000, "g", 5),
                combined=self.number_locale.toString(estimate.residual_std_mpa * 1000, "g", 5),
            ))
        self.uncertainty.setVisible(estimate is not None)
        self.summary.setText(self._t(
            "summary",
            depth=self._format(result.common_tvdss_m),
            days=f"{result.date_offset_days:+d}",
            reference=self._format(result.reference_at_depth_mpa),
            control=self._format(result.control_at_depth_mpa),
            first=reference.observation.reservoir_state,
            second=control.observation.reservoir_state,
        ))
        note = self._t("monitored" if corrected else "no_monitor")
        if not result.phase_confirmed:
            note = f"{self._t('unknown_phase')} {note}"
        self.note.setText(note)
        self.note.show()
        self.results.show()
