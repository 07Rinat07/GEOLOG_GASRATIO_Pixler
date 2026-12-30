"""Physical PDF percentages must be distinguishable from measured gas units."""
from __future__ import annotations

from copy import deepcopy

import fitz
import numpy as np
import pytest
from PySide6.QtCore import QMarginsF
from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter

from geoworkbench.printing import hydrocarbon_interpretation_pdf_chart as base
from geoworkbench.printing import hydrocarbon_interpretation_pdf_chart_enhanced as enhanced
from geoworkbench.printing.hydrocarbon_interpretation_pdf_canvas import PageCanvas
from geoworkbench.services.localization import AppLanguage
from test_interpretation_chart_readability import _dataset, _report


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("landscape", (False, True))
@pytest.mark.parametrize("renderer", (base, enhanced))
def test_pdf_relative_axis_context_is_printed_inside_its_track(
    qapp, tmp_path, monkeypatch, language, landscape, renderer,
):
    dataset = _dataset()
    before = deepcopy(dataset)
    geometries = []
    original = renderer._draw_chart_page

    def capture(*args, **kwargs):
        geometry = args[1]
        panels = args[7]
        geometries.append((geometry, panels))
        return original(*args, **kwargs)

    monkeypatch.setattr(renderer, "_draw_chart_page", capture)
    destination = tmp_path / "relative.pdf"
    writer = QPdfWriter(str(destination))
    writer.setResolution(72)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageOrientation(
        QPageLayout.Orientation.Landscape if landscape else QPageLayout.Orientation.Portrait
    )
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    painter = QPainter(writer)
    try:
        renderer.render_chart_pages(PageCanvas(writer, painter, language), _report(), dataset, language)
    finally:
        painter.end()

    phrase = {
        AppLanguage.RU: "Относительнаяшкала",
        AppLanguage.KK: "Салыстырмалышкала",
        AppLanguage.EN: "Relativescale",
    }[language]
    with fitz.open(destination) as document:
        assert geometries and len(document) == len(geometries)
        for page, (geometry, panels) in zip(document, geometries, strict=True):
            for (name, _curves), rect in zip(panels, geometry.panel_rects, strict=True):
                header = fitz.Rect(
                    rect.left(), rect.top() - geometry.track_header_height,
                    rect.right(), rect.top(),
                )
                text = "".join(page.get_text(clip=header).split())
                is_actual_ratio = renderer is enhanced and name == "ratios"
                if is_actual_ratio:
                    assert phrase not in text
                    assert "Wh" in text and "Bh" in text and "Ch" in text
                else:
                    assert phrase in text, (name, text)
                    assert "25%" in text and "75%" in text
                    assert "p5=" in page.get_text() and "p95=" in page.get_text()
    for key, curve in dataset.curves.items():
        np.testing.assert_array_equal(curve.values, before.curves[key].values)


@pytest.mark.parametrize("landscape", (False, True))
def test_adjacent_groups_share_one_baseline_and_each_channel_has_a_frame(qapp, tmp_path, landscape):
    from tools.capture_interpretation_report import _session, _add_curve
    from geoworkbench.services.hydrocarbon_interpretation import build_hydrocarbon_interpretation_report
    from geoworkbench.printing.hydrocarbon_interpretation_report import export_hydrocarbon_interpretation_pdf

    session = _session(depth_span=40., samples=241)
    dataset = session.current_dataset
    _add_curve(dataset, "TG", np.linspace(1., 3., 241), "%", "source:test")
    target = tmp_path / "columns.pdf"
    export_hydrocarbon_interpretation_pdf(
        build_hydrocarbon_interpretation_report(session), target, dataset=dataset, include_chart=True,
        orientation=QPageLayout.Orientation.Landscape if landscape else QPageLayout.Orientation.Portrait,
    )
    with fitz.open(target) as pdf:
        page = next(p for p in pdf if "Лист графика" in p.get_text())
        titles = [page.search_for(s)[0] for s in ("Газосодержание", "Газовые отношения", "Параметры бурения")]
        assert max(t.y0 for t in titles) - min(t.y0 for t in titles) < 0.5
        frames = [item["rect"] for item in page.get_drawings() if item["type"] == "s"]
        headers = []
        for name in ("Общий газ", "Нормализованный", "Wh,", "Bh", "Ch", "D-экспонента", "Скорость", "Диаметр"):
            label = page.search_for(name)[0]
            headers.append(min((r for r in frames if r.contains(label)), key=lambda r: r.get_area()))
        assert all(a.x1 < b.x0 for a, b in zip(headers, headers[1:]))
        for header in headers:
            assert header.y0 == pytest.approx(headers[0].y0, abs=0.1)
            assert header.y1 == pytest.approx(headers[0].y1, abs=0.1)
            assert any(abs(r.x0-header.x0) < 0.1 and abs(r.x1-header.x1) < 0.1
                       and abs(r.y0-header.y1) < 0.1 and r.height > 50 for r in frames)


@pytest.mark.parametrize("renderer", ("standard", "enhanced", "preview", "presentation"))
def test_relative_grid_matches_curve_at_all_five_ticks(qapp, renderer):
    from PySide6.QtCore import QLineF, QRectF
    from PySide6.QtGui import QImage
    from geoworkbench.printing import hydrocarbon_interpretation_chart as preview

    class RecordingPainter(QPainter):
        def drawLine(self, line):
            if isinstance(line, QLineF):
                lines.append(QLineF(line))
            super().drawLine(line)

    lines = []
    dataset = _dataset()
    curve = dataset.curves["TG_CALC"]
    # Flat tails put p5 at 0 and p95 at 100, with known depths at each quartile.
    curve.values[:] = np.clip((dataset.depth - 1025) / 3, 0, 100)
    rect = QRectF(30, 120, 240, 350)
    image = QImage(320, 560, QImage.Format.Format_ARGB32_Premultiplied)
    painter = RecordingPainter(image)
    try:
        if renderer in ("standard", "enhanced"):
            module = base if renderer == "standard" else enhanced
            module._draw_panel(
                painter, rect, base.DepthPage(1000, 1350, 1000, 350), dataset, "total",
                (curve,), {"TG_CALC": (0, 100)}, (), AppLanguage.RU, header_height=100,
            )
        else:
            preview._draw_panel(
                painter, rect, dataset.depth, np.isfinite(dataset.depth), 1000, 1350,
                "total", (curve,), (), AppLanguage.RU, {}, header_height=100,
                presentation_layout=renderer == "presentation",
            )
    finally:
        painter.end()
    grid = sorted({line.x1() for line in lines if line.x1() == line.x2()
                   and line.y1() == rect.top() and line.y2() == rect.bottom()})
    assert len(grid) == 5
    for x, depth in zip(grid, (1025, 1100, 1175, 1250, 1325), strict=True):
        y = rect.top() + depth - 1000
        assert any(line.y1() == pytest.approx(y) and line.y2() > line.y1()
                   and line.x1() == pytest.approx(x) for line in lines)
