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
