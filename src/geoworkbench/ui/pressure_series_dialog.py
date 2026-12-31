from __future__ import annotations

from math import isfinite
from pathlib import Path

from PySide6.QtCore import QLocale, QSize, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from geoworkbench.project.pressure_observations import PressureObservationError
from geoworkbench.project.pressure_series import (
    HoldoutPeriodError,
    PressureSeriesReport,
    evaluate_pressure_series,
)
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.ui.window_geometry import fit_window_to_screen


def _plain_label(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


class PressureSeriesDialog(QDialog):
    """Check held-out pressures on the common datum supplied in one CSV."""

    def __init__(
        self, parent: QWidget | None = None, *, language: AppLanguage = AppLanguage.RU
    ) -> None:
        super().__init__(parent)
        self.localizer = Localizer.create(language)
        self.numbers = QLocale(language.value)
        self.numbers.setNumberOptions(QLocale.NumberOption.OmitGroupSeparator)
        self.setWindowTitle(self._t("title"))
        root = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 2, 2)
        scroll.setWidget(page)
        root.addWidget(scroll)
        layout.addWidget(_plain_label(self._t("instructions")))

        inputs = QHBoxLayout()
        self.filename = QLineEdit()
        self.filename.setPlaceholderText(self._t("file"))
        self.filename.setAccessibleName(self._t("file"))
        self.browse = QPushButton(self.localizer.text("geomechanics.choose_csv"))
        self.browse.setAutoDefault(False)
        self.browse.clicked.connect(self._browse)
        self.tolerance = QLineEdit()
        self.tolerance.setMaximumWidth(120)
        self.tolerance.setAccessibleName(self._t("tolerance"))
        inputs.addWidget(self.filename, 1)
        inputs.addWidget(self.browse)
        inputs.addWidget(QLabel(self._t("tolerance")))
        inputs.addWidget(self.tolerance)
        layout.addLayout(inputs)

        period = QHBoxLayout()
        self.holdout_from = QLineEdit()
        self.holdout_from.setAccessibleName(self._t("holdout_from"))
        self.holdout_from.setPlaceholderText("YYYY-MM-DD")
        self.holdout_from.setMaximumWidth(150)
        period.addWidget(_plain_label(self._t("holdout_from")))
        period.addWidget(self.holdout_from)
        period.addStretch()
        layout.addLayout(period)

        limits = QHBoxLayout()
        self.monitor_limit = QLineEdit()
        self.control_limit = QLineEdit()
        for field, key in ((self.monitor_limit, "monitor_limit"), (self.control_limit, "control_limit")):
            field.setAccessibleName(self._t(key))
            field.setPlaceholderText("± kPa")
            field.setMaximumWidth(110)
            limits.addWidget(_plain_label(self._t(key)))
            limits.addWidget(field)
            field.textChanged.connect(self._clear)
        layout.addLayout(limits)
        layout.addWidget(_plain_label(self._t("limits_note")))

        self.source = _plain_label()
        self.summary = _plain_label()
        font = self.summary.font()
        font.setBold(True)
        self.summary.setFont(font)
        layout.addWidget(self.source)
        layout.addWidget(self.summary)
        self.metrics = self._table("variant", "bias", "mae", "rmse", "maximum", "spread", "within")
        self.table = self._table("date", "observed", "predicted", "change", "error", "status")
        self.table.setMinimumHeight(154)
        layout.addWidget(self.metrics)
        layout.addWidget(self.table, 1)
        self.response_label = _plain_label()
        self.responses = self._table("start", "end", "monitor_delta", "control_delta", "direction")
        self.responses.setMinimumHeight(110)
        layout.addWidget(self.response_label)
        layout.addWidget(self.responses)
        layout.addWidget(_plain_label(self._t("note")))

        footer = QHBoxLayout()
        self.error_label = _plain_label()
        self.error_label.setProperty("validationRole", "error")
        footer.addWidget(self.error_label, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(
            self.localizer.text("common.close")
        )
        buttons.rejected.connect(self.reject)
        self.evaluate_button = buttons.addButton(
            self._t("evaluate"), QDialogButtonBox.ButtonRole.ActionRole
        )
        self.evaluate_button.setProperty("uiRole", "primary")
        self.evaluate_button.setDefault(True)
        self.evaluate_button.clicked.connect(self._evaluate)
        footer.addWidget(buttons)
        root.addLayout(footer)

        self.filename.textChanged.connect(self._clear)
        self.tolerance.textChanged.connect(self._clear)
        self.holdout_from.textChanged.connect(self._clear)
        self._clear()
        fit_window_to_screen(self, preferred=QSize(910, 650), minimum=QSize(570, 380))

    def _t(self, key: str, **values: object) -> str:
        return self.localizer.text(f"pressure_series.{key}", **values)

    def _table(self, *columns: str) -> QTableWidget:
        table = QTableWidget(0, len(columns))
        table.setHorizontalHeaderLabels([self._t(key) for key in columns])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setAlternatingRowColors(True)
        table.setWordWrap(False)
        table.verticalHeader().hide()
        header = table.horizontalHeader()
        header.setMinimumSectionSize(table.fontMetrics().horizontalAdvance("0000-00-00") + 34)
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        return table

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, self._t("title"), self.filename.text(), "CSV (*.csv)"
        )
        if path:
            self.filename.setText(path)

    def _clear(self) -> None:
        for label in (self.source, self.summary, self.error_label):
            label.clear()
            label.hide()
        self.metrics.setRowCount(0)
        self.metrics.hide()
        self.table.setRowCount(0)
        self.responses.setRowCount(0)
        self.responses.hide()
        self.response_label.clear()
        self.response_label.hide()

    def _response_limits(self) -> tuple[float, float] | None:
        fields = self.monitor_limit, self.control_limit
        if not any(field.text().strip() for field in fields):
            return None
        values = []
        for field in fields:
            value, ok = QLocale.c().toDouble(field.text().strip().replace(",", "."))
            if not ok or not isfinite(value) or value <= 0:
                field.setFocus()
                raise PressureObservationError(
                    self.localizer.text("interwell.positive", field=field.accessibleName())
                )
            values.append(value)
        return values[0], values[1]

    def _evaluate(self) -> None:
        self._clear()
        path = self.filename.text().strip()
        limit, valid = QLocale.c().toDouble(self.tolerance.text().strip().replace(",", "."))
        if not path:
            self.filename.setFocus()
            self.error_label.setText(self._t("missing_file"))
        elif not valid or not isfinite(limit) or limit <= 0:
            self.tolerance.setFocus()
            self.error_label.setText(
                self.localizer.text("interwell.positive", field=self._t("tolerance"))
            )
        else:
            try:
                report = evaluate_pressure_series(
                    Path(path), tolerance_kpa=limit,
                    holdout_from=self.holdout_from.text().strip() or None,
                    response_limits_kpa=self._response_limits(),
                )
            except HoldoutPeriodError:
                self.holdout_from.setFocus()
                self.error_label.setText(self._t("invalid_period"))
            except PressureObservationError as exc:
                self.error_label.setText(str(exc))
            except (ValueError, OSError, OverflowError):
                self.error_label.setText(self._t("invalid"))
            else:
                self._show_report(report)
                return
        self.error_label.show()

    def _set_row(self, table: QTableWidget, index: int, *cells: str | float) -> None:
        for column, value in enumerate(cells):
            if isinstance(value, str):
                item = QTableWidgetItem(value)
            else:
                if 0 < abs(value) < 0.01 or abs(value) >= 1e7:
                    text = self.numbers.toString(value, "g", 6)
                else:
                    text = self.numbers.toString(value, "f", 2)
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, value)
                item.setToolTip(self.numbers.toString(value, "g", 15))
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            table.setItem(index, column, item)

    def _show_report(self, report: PressureSeriesReport) -> None:
        self.source.setText(self._t(
            "source", reservoir=report.reservoir, depth=self.numbers.toString(report.tvdss_m, "g", 10),
            reference=report.reference_well, date=report.reference_date,
            monitor=report.monitor_well, control=report.control_well,
        ))
        self.source.show()
        total = report.corrected.count + len(report.missing_dates)
        summary = self._t(
            "summary", count=report.corrected.count, total=total, within=report.corrected.within_limit,
            limit=self.numbers.toString(report.tolerance_kpa, "g", 10),
        )
        if report.holdout_from is not None:
            summary = self._t(
                "period", date=report.holdout_from, excluded=len(report.excluded_dates)
            ) + "\n" + summary
        self.summary.setText(summary)
        self.summary.show()

        self.metrics.setRowCount(2)
        for i, (key, stats) in enumerate((
            ("baseline", report.baseline), ("corrected", report.corrected),
        )):
            self._set_row(
                self.metrics, i, self._t(key), stats.bias_kpa, stats.mae_kpa,
                stats.rmse_kpa, stats.max_abs_kpa,
                stats.sample_std_kpa if stats.sample_std_kpa is not None else "—",
                f"{stats.within_limit} / {stats.count}",
            )
        self.metrics.setFixedHeight(
            self.metrics.horizontalHeader().sizeHint().height() + self.metrics.verticalHeader().length()
            + self.metrics.horizontalScrollBar().sizeHint().height() + 2 * self.metrics.frameWidth()
        )
        self.metrics.show()

        if report.response is not None:
            intervals = report.response.intervals
            self.response_label.setText(self._t("intervals" if intervals else "no_intervals"))
            self.response_label.show()
            self.responses.setRowCount(len(intervals))
            for i, interval in enumerate(intervals):
                self._set_row(
                    self.responses, i, interval.start, interval.end, interval.monitor_delta_kpa,
                    interval.control_delta_kpa, self._t(interval.direction),
                )
            self.responses.setVisible(bool(intervals))

        # Missing dates stay in chronological order without fabricating readings or errors.
        matched = {row.date: row for row in report.rows}
        unmatched = dict(report.unmatched)
        self.table.setRowCount(total)
        for index, day in enumerate(sorted((*matched, *unmatched))):
            row = matched.get(day)
            if row is None:
                self._set_row(
                    self.table, index, day, unmatched[day], "—", "—", "—", self._t("missing")
                )
            else:
                self._set_row(
                    self.table, index, day, row.observed_kpa, row.predicted_kpa,
                    row.change_kpa, row.error_kpa, self._t("within" if row.within_limit else "outside"),
                )
                if not row.within_limit and (status := self.table.item(index, 5)) is not None:
                    status.setFont(self.summary.font())
