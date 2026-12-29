"""Custom selected ratio scales reach actual preview and saved PDF without mutating data."""
from dataclasses import replace

import numpy as np
import pytest
from PySide6.QtCore import QMarginsF
from PySide6.QtGui import QPageSize, QPainter, QPdfWriter

from geoworkbench.domain.report_composition import DEFAULT_REPORT_CHART_PANELS
from geoworkbench.printing import hydrocarbon_interpretation_chart as preview
from geoworkbench.printing import hydrocarbon_interpretation_pdf_chart_enhanced as printed
from geoworkbench.printing.hydrocarbon_interpretation_pdf_canvas import PageCanvas
from geoworkbench.services.localization import AppLanguage
from test_interpretation_chart_readability import _dataset, _report


@pytest.mark.parametrize(('mode', 'limits'), (
    ('reference', (0.1, 100.0)),
    ('wide', (0.01, 1000.0)),
))
def test_explicit_scale_reaches_real_preview_and_pdf(qapp, tmp_path, monkeypatch, mode, limits):
    dataset = _dataset()
    before = {key: curve.values.copy() for key, curve in dataset.curves.items()}
    settings = replace(DEFAULT_REPORT_CHART_PANELS, ratio_scale=mode)
    seen = {'preview': [], 'pdf': []}

    def wrapper(renderer, source):
        original = renderer.ratio_plot_tracks

        def capture(curves, scale_mode='auto'):
            tracks = original(curves, scale_mode)
            seen[source].append((scale_mode, {curve.metadata.original_mnemonic: (scale.minimum, scale.maximum)
                                              for curve, scale, _ in tracks}))
            return tracks

        monkeypatch.setattr(renderer, 'ratio_plot_tracks', capture)

    wrapper(preview, 'preview')
    wrapper(printed, 'pdf')
    report = _report('opus')
    assert preview.hydrocarbon_interpretation_chart_data_uri(report, dataset, chart_panels=settings)
    destination = tmp_path / 'ratio.pdf'
    writer = QPdfWriter(str(destination))
    writer.setResolution(72)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    painter = QPainter(writer)
    try:
        printed.render_chart_pages(PageCanvas(writer, painter, AppLanguage.EN), report, dataset,
                                   AppLanguage.EN, chart_panels=settings)
    finally:
        painter.end()
    assert destination.stat().st_size > 0
    for records in seen.values():
        assert records
        for scale_mode, tracks in records:
            assert scale_mode == mode
            assert tracks['WH'] == tracks['BH'] == limits
            assert tracks['CH'][0] == 0.0
    for key, values in before.items():
        np.testing.assert_array_equal(dataset.curves[key].values, values)
