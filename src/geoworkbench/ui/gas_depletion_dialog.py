from __future__ import annotations

from PySide6.QtCore import QLocale, QSize, Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from geoworkbench.project.gas_depletion import GasDepletion, calculate_gas_depletion
from geoworkbench.project.pressure_observations import PressureObservationError, _parse_number
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.ui.window_geometry import fit_window_to_screen


def _label(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


class GasDepletionDialog(QDialog):
    """Explore a local gas volume without writing a project curve or time correction."""

    def __init__(
        self, parent: QWidget | None = None, *, language: AppLanguage = AppLanguage.RU
    ) -> None:
        super().__init__(parent)
        self.localizer = Localizer.create(language)
        self.numbers = QLocale(language.value)
        self.numbers.setNumberOptions(QLocale.NumberOption.OmitGroupSeparator)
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
        grid = QGridLayout()
        self.fields: dict[str, QLineEdit] = {}
        for column, keys in enumerate((
            ("initial", "gas", "produced"), ("control", "initial_error", "control_error")
        )):
            grid.setColumnStretch(column, 1)
            for row, key in enumerate(keys):
                field = QLineEdit()
                field.setAccessibleName(self._t(key))
                if column == 1:
                    field.setPlaceholderText(self._t("optional"))
                grid.addWidget(_label(self._t(key)), row * 2, column)
                grid.addWidget(field, row * 2 + 1, column)
                self.fields[key] = field
        layout.addLayout(grid)
        layout.addWidget(_label(self._t("pvt")))
        self.pvt = QPlainTextEdit()
        self.pvt.setAccessibleName(self._t("pvt"))
        self.pvt.setTabChangesFocus(True)
        self.pvt.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.pvt.setPlaceholderText("2  0.98\n10  0.92\n20  0.94")
        self.pvt.setMinimumHeight(85)
        layout.addWidget(self.pvt, 1)
        layout.addWidget(_label(self._t("limits")))
        self.summary = _label()
        font = self.summary.font()
        font.setBold(True)
        self.summary.setFont(font)
        layout.addWidget(self.summary)
        self.scroll_area.verticalScrollBar().rangeChanged.connect(self._show_summary)
        self.error = _label()
        root.addWidget(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(
            self.localizer.text("common.close")
        )
        buttons.rejected.connect(self.reject)
        self.calculate_button = buttons.addButton(
            self._t("calculate"), QDialogButtonBox.ButtonRole.ActionRole
        )
        self.calculate_button.setProperty("uiRole", "primary")
        self.calculate_button.setDefault(True)
        self.calculate_button.clicked.connect(self._calculate)
        root.addWidget(buttons)
        for field in self.fields.values():
            field.textChanged.connect(self._clear)
        self.pvt.textChanged.connect(self._clear)
        fit_window_to_screen(self, preferred=QSize(720, 620), minimum=QSize(470, 380))

    def _t(self, key: str, **values: object) -> str:
        return self.localizer.text(f"depletion.{key}", **values)

    def _clear(self) -> None:
        self.error.clear()
        self.summary.clear()

    def _show_summary(self) -> None:
        if self.summary.text():
            bar = self.scroll_area.verticalScrollBar()
            bar.setValue(bar.maximum())

    def _value(self, key: str) -> float:
        field = self.fields[key]
        try:
            value = _parse_number(field.text().replace(",", "."), key)
            if value == 0 and key != "produced":
                raise PressureObservationError
            return value
        except PressureObservationError as exc:
            field.setFocus()
            rule = "nonnegative" if key == "produced" else "positive"
            raise PressureObservationError(
                self.localizer.text(f"interwell.{rule}", field=field.accessibleName())
            ) from exc

    def _optional(self, key: str) -> float | None:
        return self._value(key) if self.fields[key].text().strip() else None

    def _table(self) -> list[tuple[float, float]]:
        if self.pvt.document().characterCount() > 65536:
            raise PressureObservationError(self._t("bad_table"))
        pairs = []
        for line in self.pvt.toPlainText().splitlines():
            if line.strip():
                try:
                    p, z = line.replace(",", ".").split()
                    pairs.append((_parse_number(p, "P"), _parse_number(z, "Z")))
                except ValueError as exc:
                    self.pvt.setFocus()
                    raise PressureObservationError(self._t("bad_table")) from exc
        return pairs

    def _calculate(self) -> None:
        self._clear()
        try:
            initial = self._value("initial")
            gas = self._value("gas")
            produced = self._value("produced")
            control = self._optional("control")
            start_limit = self._optional("initial_error")
            end_limit = self._optional("control_error")
            if produced >= gas:
                raise PressureObservationError(self._t("bad_volume"))
            if (
                start_limit is not None and start_limit / 1000 >= initial
            ) or (
                end_limit is not None
                and (control is None or start_limit is None or end_limit / 1000 >= control)
            ):
                raise PressureObservationError(self._t("bad_limits"))
            pairs = self._table()
        except PressureObservationError as exc:
            self.error.setText(str(exc))
            return
        try:
            report = calculate_gas_depletion(
                initial_pressure_mpa=initial, gas_million_m3=gas, produced_million_m3=produced,
                pvt=pairs, control_pressure_mpa=control, initial_error_kpa=start_limit,
                control_error_kpa=end_limit,
            )
        except PressureObservationError:
            self.error.setText(self._t("bad_table"))
            return
        self.summary.setText(self._summary(report))
        self._show_summary()

    def _summary(self, report: GasDepletion) -> str:
        def number(value: float) -> str:
            return self.numbers.toString(value, "g", 9)

        lines = [self._t(
            "result", pressure=number(report.pressure_mpa), drop=number(report.drawdown_mpa)
        )]
        if report.pressure_bounds_mpa is None:
            lines.append(self._t("no_limits"))
        else:
            low, high = report.pressure_bounds_mpa
            lines.append(self._t("bounds", low=number(low), high=number(high)))
        if report.control_minus_model_mpa is not None:
            lines.append(self._t("difference", value=number(report.control_minus_model_mpa)))
            if report.difference_bounds_mpa is not None:
                low, high = report.difference_bounds_mpa
                lines.append(self._t("difference_bounds", low=number(low), high=number(high)))
            if report.implied_gas_million_m3 is not None:
                lines.append(self._t("implied", gas=number(report.implied_gas_million_m3)))
        return "\n".join(lines)
