"""A visible ratio legend must correspond to data actually drawn at source depths."""
from copy import deepcopy

import fitz
import numpy as np
import pytest
from PySide6.QtCore import QMarginsF
from PySide6.QtGui import QPageSize, QPainter, QPdfWriter

from geoworkbench.printing import hydrocarbon_interpretation_pdf_chart_enhanced as enhanced
from geoworkbench.printing.hydrocarbon_interpretation_pdf_canvas import PageCanvas
from geoworkbench.printing.gas_ratio_reference import ratio_reference_color
from geoworkbench.services.localization import AppLanguage
from test_interpretation_chart_readability import _dataset, _report


@pytest.mark.parametrize('language', list(AppLanguage))
def test_mixed_selected_ratio_has_visible_marks_and_legend(qapp, tmp_path, monkeypatch, language):
    dataset = _dataset()
    before = deepcopy(dataset)
    panels = []
    original = enhanced._draw_chart_page

    def capture(*args, **kwargs):
        geometry = args[1]
        for rect, (name, curves) in zip(geometry.panel_rects, args[7], strict=True):
            if name == 'ratios':
                assert 'C1_C2' in {curve.metadata.curve_id for curve in curves}
                panels.append((rect.x(), geometry.plot_rect.top(), rect.width(), geometry.plot_rect.height()))
        return original(*args, **kwargs)

    monkeypatch.setattr(enhanced, '_draw_chart_page', capture)
    path = tmp_path / 'mixed.pdf'
    writer = QPdfWriter(str(path))
    writer.setResolution(72)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    painter = QPainter(writer)
    try:
        enhanced.render_chart_pages(PageCanvas(writer, painter, language), _report('opus'), dataset, language)
    finally:
        painter.end()
    color = ratio_reference_color(dataset.curves['C1_C2']).getRgbF()[:3]
    with fitz.open(path) as document:
        assert panels and len(document) == len(panels)
        for page, (x, y, width, height) in zip(document, panels, strict=True):
            plot = fitz.Rect(x, y, x + width, y + height)
            marks = [draw for draw in page.get_drawings()
                     if draw['fill'] and all(abs(a-b) < .003 for a,b in zip(draw['fill'], color, strict=True))
                     and plot.intersects(draw['rect'])]
            assert marks, 'selected Pixler ratio has no plotted marker'
            assert 'C1/C2' in page.get_text()
    for key, curve in dataset.curves.items():
        np.testing.assert_array_equal(curve.values, before.curves[key].values)
        assert curve.metadata == before.curves[key].metadata
