from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from geoworkbench.project.directional_survey import DirectionalSurveyCsvError
from geoworkbench.project.geomechanics_controller import (
    GeomechanicsController,
    GeomechanicsInputError,
    GeomechanicsResult,
)
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.ui.window_geometry import fit_window_to_screen


class DirectionalSurveyDialog(QDialog):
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
        self._path: Path | None = None
        self.setWindowTitle(self._t("title"))

        layout = QVBoxLayout(self)
        note = QLabel(self._t("note"))
        note.setTextFormat(Qt.TextFormat.PlainText)
        note.setWordWrap(True)
        layout.addWidget(note)

        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.survey_file = QLineEdit()
        self.survey_file.setReadOnly(True)
        browse = QPushButton(self._t("choose_csv"))
        browse.clicked.connect(self._choose_file)
        file_row = QHBoxLayout()
        file_row.addWidget(self.survey_file)
        file_row.addWidget(browse)
        form.addRow(self._t("file"), file_row)
        self.datum = QLineEdit()
        self.datum.setMaxLength(100)
        form.addRow(self._t("datum"), self.datum)
        self.reference_tvd = QLineEdit()
        self.reference_tvd.setMaxLength(32)
        form.addRow(self._t("reference_tvd"), self.reference_tvd)
        self.maximum_gap = QLineEdit()
        self.maximum_gap.setMaxLength(32)
        self.maximum_gap.setPlaceholderText(self._t("optional"))
        form.addRow(self._t("maximum_gap"), self.maximum_gap)
        layout.addLayout(form)

        self.error_label = QLabel()
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(
            self.localizer.text("geomechanics.calculate")
        )
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(
            self.localizer.text("common.cancel")
        )
        buttons.accepted.connect(self._calculate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        fit_window_to_screen(self, preferred=QSize(610, 325), minimum=QSize(440, 280))

    def _t(self, key: str, **values: object) -> str:
        return self.localizer.text(f"directional_survey.{key}", **values)

    def _choose_file(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, self._t("choose_csv"), "", "CSV (*.csv)")
        if filename:
            self._path = Path(filename)
            self.survey_file.setText(self._path.name)
            self.error_label.clear()

    @staticmethod
    def _number(field: QLineEdit) -> float:
        try:
            return float(field.text().strip().replace(",", "."))
        except ValueError:
            return math.nan

    def _calculate(self) -> None:
        if self._path is None:
            self.error_label.setText(self._t("missing_csv"))
            return
        datum = self.datum.text().strip()
        if not datum:
            self.datum.setFocus()
            self.error_label.setText(self._t("survey_invalid_datum"))
            return
        reference_tvd = self._number(self.reference_tvd)
        if not math.isfinite(reference_tvd):
            self.reference_tvd.setFocus()
            self.error_label.setText(self._t("invalid_reference"))
            return
        maximum_gap = self._number(self.maximum_gap) if self.maximum_gap.text().strip() else None
        if maximum_gap is not None and (not math.isfinite(maximum_gap) or maximum_gap <= 0):
            self.maximum_gap.setFocus()
            self.error_label.setText(self._t("invalid_gap"))
            return
        try:
            result = self.controller.import_directional_survey(
                self._path, datum=datum, reference_tvd_m=reference_tvd, maximum_gap_m=maximum_gap,
            )
        except DirectionalSurveyCsvError as exc:
            self.error_label.setText(self._t(exc.key, **exc.values))
            return
        except GeomechanicsInputError as exc:
            namespace = "directional_survey" if exc.key.startswith("survey_") else "geomechanics"
            self.error_label.setText(self.localizer.text(f"{namespace}.{exc.key}", **exc.values))
            return
        except ValueError:
            self.error_label.setText(self._t("survey_invalid_input"))
            return
        self.error_label.clear()
        self.result_profile = result
        self.accept()
