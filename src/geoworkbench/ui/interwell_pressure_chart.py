"""Dated absolute pressures at the common TVDSS of an interwell comparison."""

from __future__ import annotations

from dataclasses import dataclass
from html import escape

from PySide6.QtCore import QLocale, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPaintEvent, QPainter, QPalette, QPen
from PySide6.QtWidgets import QWidget

from geoworkbench.project.interwell_pressure import InterwellPressureComparison, WellPressure
from geoworkbench.services.localization import AppLanguage, Localizer

_SHORTEST = QLocale.FloatingPointPrecisionOption.FloatingPointShortest


@dataclass(frozen=True, slots=True)
class _Point:
    role: str
    label: str
    date: str
    mpa: float


class InterwellPressureChart(QWidget):
    """Show each well separately. Only the independent monitor has a time series."""

    def __init__(
        self, parent: QWidget | None = None, *, language: AppLanguage = AppLanguage.RU
    ) -> None:
        super().__init__(parent)
        self._localizer = Localizer.create(language)
        self._numbers = QLocale(language.value)
        self._numbers.setNumberOptions(QLocale.NumberOption.OmitGroupSeparator)
        self._unit = self._localizer.text("interwell.mpa")
        self._points: tuple[_Point, ...] = ()
        self.setAccessibleName(self._localizer.text("interwell.chart_title"))
        self.setMinimumSize(500, 170)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt API
        return QSize(760, 230)

    def clear(self) -> None:
        self._points = ()
        self.setAccessibleDescription("")
        self.setToolTip("")
        self.update()

    def set_comparison(
        self,
        reference: WellPressure,
        control: WellPressure,
        comparison: InterwellPressureComparison,
        monitor: tuple[WellPressure, ...] | None = None,
    ) -> None:
        def point(role: str, station: WellPressure, mpa: float) -> _Point:
            name = self._localizer.text(f"interwell.{role}")
            return _Point(role, f"{name} · {station.well}", station.observation.date, mpa)

        points = [
            point("reference", reference, comparison.reference_at_depth_mpa),
            point("control", control, comparison.control_at_depth_mpa),
        ]
        if monitor and comparison.temporal_change_mpa is not None:
            points.extend(point("monitor", row, row.pressure_mpa) for row in monitor)
        # Dates have already been validated as YYYY-MM-DD. Control can precede reference.
        self._points = tuple(sorted(points, key=lambda p: p.date))
        lines = [
            f"{p.date}  {p.label}  {self._numbers.toString(p.mpa, 'g', _SHORTEST)} {self._unit}"
            for p in self._points
        ]
        self.setAccessibleDescription("\n".join(lines))
        self.setToolTip("<qt>" + "<br>".join(map(escape, lines)) + "</qt>")
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        try:
            painter.fillRect(self.rect(), self.palette().color(QPalette.ColorRole.Base))
            painter.setPen(self.palette().color(QPalette.ColorRole.Text))
            if self._points:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                self._draw_chart(painter)
            else:
                painter.drawText(
                    self.rect(), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                    self._localizer.text("interwell.empty_chart"),
                )
        finally:
            painter.end()

    @staticmethod
    def _marker(painter: QPainter, role: str, center: QPointF, color: QColor) -> None:
        # Concentric, differently sized marks keep coincident observations visible.
        painter.setPen(QPen(color, 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if role == "reference":
            painter.setBrush(color)
            painter.drawEllipse(center, 3, 3)
        elif role == "control":
            painter.drawRect(QRectF(center.x() - 5, center.y() - 5, 10, 10))
        else:
            painter.drawEllipse(center, 9, 9)

    def _draw_chart(self, painter: QPainter) -> None:
        dark = self.palette().color(QPalette.ColorRole.Base).lightness() < 128
        colors = {
            "reference": QColor("#80bdff" if dark else "#175ba7"),
            "control": QColor("#ffb26f" if dark else "#ad4809"),
            "monitor": QColor("#65dacc" if dark else "#05756d"),
        }
        text = self.palette().color(QPalette.ColorRole.Text)
        grid = QColor(text)
        grid.setAlpha(45)
        if painter.fontMetrics().height() * 7 > self.height():
            font = painter.font()
            font.setPixelSize(self.height() // 9)
            painter.setFont(font)
        metrics = painter.fontMetrics()
        h = metrics.height()
        center = Qt.AlignmentFlag.AlignCenter
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        values = [p.mpa for p in self._points]
        lo, hi = min(values), max(values)
        span = hi - lo
        ticks = sorted({lo, lo + span / 2, hi})
        labels = {v: self._numbers.toString(v, "g", 8) for v in (*ticks, *values)}
        if len(set(labels.values())) != len(labels):
            labels = {v: self._numbers.toString(v, "g", _SHORTEST) for v in labels}
        widest = max(metrics.horizontalAdvance(s) for s in (*labels.values(), self._unit))
        axis = min(self.width() // 3, widest + 12)
        top = 2 * h + 8
        bottom = self.height() - 2 * h - 8
        width = self.width() - axis - 12

        def y(value: float) -> float:
            fraction = (value - lo) / span if span else 0.5
            return bottom - fraction * (bottom - top)

        def fitted_label(rect: QRectF, alignment: Qt.AlignmentFlag, label: str) -> None:
            # Keep all digits for nearly equal or extreme pressures and wide date fonts.
            scale = min(1.0, rect.width() / max(1, metrics.horizontalAdvance(label)))
            painter.save()
            painter.translate(rect.topLeft())
            painter.scale(scale, 1)
            painter.drawText(QRectF(0, 0, rect.width() / scale, h), alignment, label)
            painter.restore()

        painter.drawText(QRectF(0, 6, axis - 6, h), right, self._unit)
        legend = {p.role: p.label for p in self._points}
        cell = width / len(legend)
        for index, role in enumerate(key for key in colors if key in legend):
            x = axis + index * cell
            self._marker(painter, role, QPointF(x + 15, 6 + h / 2), colors[role])
            label = metrics.elidedText(legend[role], Qt.TextElideMode.ElideRight, int(cell - 32))
            painter.setPen(text)
            painter.drawText(QRectF(x + 30, 6, cell - 30, h), left, label)

        for value in ticks:
            level = y(value)
            painter.setPen(text)
            fitted_label(QRectF(0, level - h / 2, axis - 6, h), right, labels[value])
            painter.setPen(QPen(grid, 1))
            painter.drawLine(QPointF(axis, level), QPointF(axis + width, level))

        # The validated pair has one or two distinct dates. Never jitter equal dates.
        dates = sorted({p.date for p in self._points})
        margin = min(width / 4, max(width * 0.18, widest + 26))
        positions = {dates[0]: axis + width / 2} if len(dates) == 1 else {
            dates[0]: axis + margin, dates[1]: axis + width - margin,
        }
        for day, x in positions.items():
            painter.setPen(QPen(grid, 1))
            painter.drawLine(QPointF(x, top - 10), QPointF(x, bottom + 10))
            painter.setPen(text)
            fitted_label(QRectF(x - margin, self.height() - h - 6, 2 * margin, h), center, day)

        history = [
            QPointF(positions[p.date], y(p.mpa)) for p in self._points if p.role == "monitor"
        ]
        if len(history) == 2:
            painter.setPen(QPen(colors["monitor"], 1.5, Qt.PenStyle.DashLine))
            painter.drawLine(*history)
        for day, x in positions.items():
            group = sorted((p for p in self._points if p.date == day), key=lambda p: -p.mpa)
            levels = [y(p.mpa) for p in group]
            # Keep labels outside the connecting line. Separate labels, never markers.
            if len(levels) == 2 and levels[1] - levels[0] < h + 2:
                mid = sum(levels) / 2
                levels = [mid - h / 2 - 1, mid + h / 2 + 1]
            before = day == dates[0] if history else day != dates[0]
            for point, level in zip(group, levels, strict=True):
                self._marker(painter, point.role, QPointF(x, y(point.mpa)), colors[point.role])
                label = labels[point.mpa]
                area = QRectF(x - margin if before else x + 14, level - h / 2, margin - 14, h)
                painter.fillRect(area, self.palette().color(QPalette.ColorRole.Base))
                painter.setPen(colors[point.role])
                fitted_label(area, right if before else left, label)
