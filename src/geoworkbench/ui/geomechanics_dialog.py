from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from geoworkbench.project.geomechanics_controller import (
    GeomechanicsController,
    GeomechanicsInputError,
    GeomechanicsResult,
    geomechanics_curve_choices,
    tvd_sources,
)
from geoworkbench.project.pressure_observations import PressureObservationError
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.ui.window_geometry import fit_window_to_screen


class GeomechanicsDialog(QDialog):
    def __init__(
        self,
        controller: GeomechanicsController,
        parent: QWidget | None = None,
        *,
        language: AppLanguage = AppLanguage.RU,
    ) -> None:
        super().__init__(parent)
        self.controller = controller
        self.localizer = Localizer.create(language)
        self.result_profile: GeomechanicsResult | None = None
        self.setWindowTitle(self._t("title"))

        layout = QVBoxLayout(self)
        warning = QLabel(self._t("warning"))
        warning.setWordWrap(True)
        layout.addWidget(warning)

        self.tabs = QTabWidget()
        vertical = self._tab("vertical")
        self.vertical_tvd = self._tvd_field(vertical)
        self.vertical_density = self._curve_field(vertical, "density")
        self.vertical_datum = self._entry(vertical, "datum")
        self.vertical_reference = self._entry(vertical, "reference_sample")
        self.vertical_stress = self._entry(vertical, "reference_stress")
        self.vertical_gap = self._entry(vertical, "maximum_gap")

        hydro = self._tab("hydrostatic")
        self.hydro_tvd = self._tvd_field(hydro)
        self.hydro_datum = self._entry(hydro, "datum")
        self.hydro_reference = self._entry(hydro, "reference_depth")
        self.hydro_pressure = self._entry(hydro, "reference_pressure")
        self.hydro_basis = QComboBox()
        self.hydro_basis.addItem(self._t("hydro_basis_unspecified"))
        self.hydro_basis.addItem(self._t("hydro_basis_gauge"), "gauge")
        self.hydro_basis.addItem(self._t("hydro_basis_absolute"), "absolute")
        hydro.addRow(self._t("hydro_basis"), self.hydro_basis)
        self.hydro_density = self._entry(hydro, "fluid_density")

        elastic = self._tab("elastic")
        self.elastic_density = self._curve_field(elastic, "density")
        self.compressional = self._curve_field(elastic, "compressional")
        self.shear = self._curve_field(elastic, "shear")

        pressure = self._tab("pressure_tests")
        self.pressure_tvd = self._tvd_field(pressure)
        self.pressure_datum = self._entry(pressure, "datum")
        self.pressure_offset = self._entry(pressure, "maximum_offset")
        self.pressure_offset.setText("0")
        self.pressure_file = QLineEdit()
        self.pressure_file.setReadOnly(True)
        browse = QPushButton(self._t("choose_csv"))
        browse.clicked.connect(self._choose_pressure_file)
        file_row = QHBoxLayout()
        file_row.addWidget(self.pressure_file)
        file_row.addWidget(browse)
        pressure.addRow(self._t("measurement_csv"), file_row)
        measurement_note = QLabel(self._t("pressure_note"))
        measurement_note.setWordWrap(True)
        pressure.addRow(measurement_note)
        layout.addWidget(self.tabs)

        self.add_to_tablet = QCheckBox(self._t("add_to_tablet"))
        layout.addWidget(self.add_to_tablet)
        self.error_label = QLabel()
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        apply_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        apply_button.setText(self._t("calculate"))
        self.tabs.currentChanged.connect(lambda index: apply_button.setText(
            self._t("import_pressure" if index == 3 else "calculate")
        ))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(
            self.localizer.text("common.cancel")
        )
        buttons.accepted.connect(self._calculate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        fit_window_to_screen(self, preferred=QSize(610, 415), minimum=QSize(450, 335))

    def _t(self, name: str, **values: object) -> str:
        return self.localizer.text(f"geomechanics.{name}", **values)

    def _tab(self, name: str) -> QFormLayout:
        page = QWidget()
        form = QFormLayout(page)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.tabs.addTab(page, self._t(name))
        return form

    def _entry(self, form: QFormLayout, key: str) -> QLineEdit:
        entry = QLineEdit()
        entry.setMaxLength(100)
        form.addRow(self._t(key), entry)
        return entry

    def _tvd_field(self, form: QFormLayout) -> QComboBox:
        combo = QComboBox()
        combo.addItem(self._t("choose"), "")
        sources = tvd_sources(self.controller.dataset)
        for source_id, label in sources.items():
            combo.addItem(label, source_id)
        if len(sources) == 1:
            combo.setCurrentIndex(1)
        form.addRow(self._t("tvd"), combo)
        return combo

    def _curve_field(self, form: QFormLayout, role: str) -> QComboBox:
        combo = QComboBox()
        combo.addItem(self._t("choose"), "")
        preferred = []
        for curve_id, label, match in geomechanics_curve_choices(self.controller.dataset, role):
            combo.addItem(label, curve_id)
            if match:
                preferred.append(combo.count() - 1)
        if len(preferred) == 1:
            combo.setCurrentIndex(preferred[0])
        form.addRow(self._t(role), combo)
        return combo

    def _nonnegative(self, field: QLineEdit, key: str, *, positive: bool = False) -> float:
        try:
            value = float(field.text().strip().replace(",", "."))
        except ValueError:
            value = math.nan
        if not math.isfinite(value) or value < 0 or (positive and value == 0):
            field.setFocus()
            raise GeomechanicsInputError("number", field=self._t(key))
        return value

    def _choose_pressure_file(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, self._t("choose_csv"), "", "CSV (*.csv)")
        if filename:
            self.pressure_file.setText(filename)

    def _calculate(self) -> None:
        try:
            match self.tabs.currentIndex():
                case 0:
                    result = self.controller.vertical_stress(
                        self.vertical_tvd.currentData(),
                        self.vertical_density.currentData(),
                        datum=self.vertical_datum.text(),
                        reference_tvd_m=self._nonnegative(self.vertical_reference, "reference_sample"),
                        reference_stress_mpa=self._nonnegative(self.vertical_stress, "reference_stress"),
                        maximum_gap_m=self._nonnegative(self.vertical_gap, "maximum_gap", positive=True),
                    )
                case 1:
                    result = self.controller.hydrostatic_pressure(
                        self.hydro_tvd.currentData(),
                        datum=self.hydro_datum.text(),
                        fluid_density_kg_m3=self._nonnegative(self.hydro_density, "fluid_density", positive=True),
                        reference_tvd_m=self._nonnegative(self.hydro_reference, "reference_depth"),
                        reference_pressure_mpa=self._nonnegative(self.hydro_pressure, "reference_pressure"),
                        basis=self.hydro_basis.currentData(),
                    )
                case 2:
                    result = self.controller.elastic_moduli(
                        self.elastic_density.currentData(), self.compressional.currentData(),
                        self.shear.currentData(),
                    )
                case _:
                    filename = self.pressure_file.text().strip()
                    if not filename:
                        raise GeomechanicsInputError("missing_pressure_file")
                    result = self.controller.import_formation_pressure(
                        Path(filename), self.pressure_tvd.currentData(),
                        datum=self.pressure_datum.text(),
                        maximum_offset_m=self._nonnegative(self.pressure_offset, "maximum_offset"),
                    )
        except GeomechanicsInputError as exc:
            self.error_label.setText(self._t(exc.key, **exc.values))
            return
        except PressureObservationError as exc:
            self.error_label.setText(self._t("pressure_error", reason=str(exc)))
            return
        except ValueError:
            self.error_label.setText(self._t("invalid_profile"))
            return
        self.result_profile = result
        self.accept()
