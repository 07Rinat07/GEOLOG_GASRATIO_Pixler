"""Exercise the live chart with the public interwell example, including reversed dates."""

from dataclasses import replace
from math import inf, nextafter
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPalette

from geoworkbench.project.interwell_pressure import (
    compare_interwell_pressure,
    load_single_well_pressure,
    load_well_pressures,
)
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.ui import interwell_pressure_chart
from geoworkbench.ui.interwell_pressure_chart import InterwellPressureChart


@pytest.fixture
def wells():
    samples = Path(__file__).resolve().parents[1] / "resources/samples/geomechanics"
    return (
        load_single_well_pressure("A", samples / "interwell-reference.synthetic.csv"),
        load_single_well_pressure("B", samples / "interwell-control.synthetic.csv"),
        load_well_pressures("C", samples / "interwell-monitor.synthetic.csv")[::-1],
    )


@pytest.mark.parametrize("language", tuple(AppLanguage))
def test_chart_localizes_reduced_and_monitor_pressures_in_date_order(qapp, wells, language):
    reference, control, history = wells
    result = compare_interwell_pressure(
        reference, control, fluid_density_kg_m3=100, monitor=history,
    )
    chart = InterwellPressureChart(language=language)
    chart.set_comparison(reference, control, result, history)
    localizer = Localizer.create(language)
    assert chart.accessibleName() == localizer.text("interwell.chart_title")
    lines = chart.accessibleDescription().splitlines()
    assert [line[:10] for line in lines] == ["2024-02-28"] * 2 + ["2024-03-01"] * 2
    for line, role, value in zip(
        lines, ("control", "monitor", "reference", "monitor"), (17.004903325, 18, 15, 16),
        strict=True,
    ):
        assert localizer.text(f"interwell.{role}") in line
        assert line.endswith(localizer.text("interwell.mpa"))
        assert float(line.split()[-2].replace(",", ".")) == pytest.approx(value, abs=1e-10)
    assert not chart.grab().isNull()
    chart.clear()
    assert not chart.accessibleDescription() and not chart.toolTip()
    assert not chart.grab().isNull()


def test_only_independent_monitor_has_a_line_and_earlier_control_is_on_left(
    qapp, wells, monkeypatch,
):
    reference, control, history = wells
    segments = []
    markers = {}

    class RecordingPainter(QPainter):
        def drawLine(self, start, end):
            if self.pen().style() == Qt.PenStyle.DashLine:
                segments.append((start, end))
            return super().drawLine(start, end)

    def record_marker(painter, role, center, color):
        markers.setdefault(role, []).append(center)
        InterwellPressureChart._marker(painter, role, center, color)

    monkeypatch.setattr(interwell_pressure_chart, "QPainter", RecordingPainter)
    chart = InterwellPressureChart()
    monkeypatch.setattr(chart, "_marker", record_marker)
    for monitor in (history, None):
        segments.clear()
        markers.clear()
        result = compare_interwell_pressure(
            reference, control, fluid_density_kg_m3=100, monitor=monitor,
        )
        chart.set_comparison(reference, control, result, monitor)
        assert not chart.grab().isNull()
        # The first marker for each role is its legend key.
        early = markers["control"][-1]
        late = markers["reference"][-1]
        assert early.x() < late.x() and early.y() < late.y()
        if monitor:
            start, end = markers["monitor"][1:]
            assert segments == [(start, end)]
            assert (start.x(), end.x()) == (early.x(), late.x())
            assert start.y() < early.y() < end.y() < late.y()
        else:
            assert not segments and "monitor" not in markers
            assert len(chart.accessibleDescription().splitlines()) == 2


@pytest.mark.parametrize("pressure", (15, nextafter(15, inf)))
def test_same_date_close_pressures_and_escaped_well_name_on_small_dark_chart(
    qapp, wells, pressure,
):
    reference, control, _ = wells
    control = replace(
        control,
        well="<b>B</b>" + "x" * 300,
        observation=replace(
            control.observation, date=reference.observation.date, tvd_m=1500,
            pressure=pressure, unit="MPa",
        ),
    )
    result = compare_interwell_pressure(reference, control, fluid_density_kg_m3=100)
    chart = InterwellPressureChart(language=AppLanguage.EN)
    palette = chart.palette()
    palette.setColor(QPalette.ColorRole.Base, QColor("#162130"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#ffffff"))
    chart.setPalette(palette)
    chart.resize(chart.minimumSize())
    chart.set_comparison(reference, control, result)
    assert not chart.grab().isNull()
    assert control.well in chart.accessibleDescription()
    assert "<b>" not in chart.toolTip() and "&lt;b&gt;B" in chart.toolTip()
    lines = chart.accessibleDescription().splitlines()
    assert [float(row.split()[-2]) for row in lines] == [15, pressure]
