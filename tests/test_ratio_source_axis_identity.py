"""Selected aliases of an engineering ratio must retain independent numeric axes."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import fitz
import numpy as np
import pytest
from PySide6.QtCore import QMarginsF, QRectF
from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter

from geoworkbench.domain.models import CurveData, CurveMetadata
from geoworkbench.printing import hydrocarbon_interpretation_chart as preview
from geoworkbench.printing import hydrocarbon_interpretation_pdf_chart as base
from geoworkbench.printing import hydrocarbon_interpretation_pdf_chart_enhanced as pdf_chart
from geoworkbench.printing.gas_ratio_reference import ratio_plot_tracks, ratio_reference_color
from geoworkbench.printing.hydrocarbon_interpretation_pdf_canvas import PageCanvas
from geoworkbench.services.gas_curve_presentation import gas_ratio_position
from geoworkbench.services.hydrocarbon_interpretation import build_hydrocarbon_interpretation_report
from geoworkbench.services.localization import AppLanguage
from test_interpretation_report_charts import _session_with_report_curves


def _selected_aliases():
    session = _session_with_report_curves(depth_span=20.0, samples=21)
    dataset = session.current_dataset
    assert dataset is not None
    wh = dataset.curve_by_mnemonic("WH")
    assert wh is not None
    wh.values[:] = np.linspace(0.2, 0.4, len(dataset.depth))
    alias = CurveData(
        CurveMetadata("source-wh-other", "WH_OTHER", "WH", "%", "Other source", dataset.dataset_id),
        np.linspace(20.0, 80.0, len(dataset.depth)),
    )
    dataset.curves[alias.metadata.curve_id] = alias
    report = build_hydrocarbon_interpretation_report(session)
    method = SimpleNamespace(curve_mnemonics=("WH", "BH", "CH"),
                             available_mnemonics=("WH", "WH_OTHER", "BH", "CH"))
    report = replace(report, methods=(method,))
    curves = next(curves for name, curves in base._panel_curves(report, dataset) if name == "ratios")
    assert wh in curves and alias in curves
    return report, dataset, curves, wh, alias


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("landscape", (False, True))
def test_source_aliases_have_independent_verified_pdf_scales(qapp, tmp_path, monkeypatch, language, landscape):
    report, dataset, curves, wh, alias = _selected_aliases()
    before = {k: v.values.copy() for k, v in dataset.curves.items()}
    observed = []
    original = pdf_chart.ratio_columns

    def capture(painter, rect, count, **kwargs):
        lanes = original(painter, rect, count, **kwargs)
        if count >= 4:
            observed.append(tuple(QRectF(lane) for lane in lanes))
        return lanes

    monkeypatch.setattr(pdf_chart, "ratio_columns", capture)
    path = tmp_path / "source-aliases.pdf"
    writer = QPdfWriter(str(path))
    writer.setResolution(72)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageOrientation(QPageLayout.Orientation.Landscape if landscape else QPageLayout.Orientation.Portrait)
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    painter = QPainter(writer)
    try:
        pdf_chart.render_chart_pages(PageCanvas(writer, painter, language), report, dataset, language)
    finally:
        painter.end()
    tracks = ratio_plot_tracks(curves)
    first = next(item for item in tracks if item[0] is wh)
    second = next(item for item in tracks if item[0] is alias)
    assert first[2] != second[2] and first[1] != second[1]
    expected = [(first, "WH"), (second, "WH_OTHER")]
    color = ratio_reference_color(wh).getRgbF()[:3]
    with fitz.open(path) as document:
        assert len(observed) == len(document)
        for page, lanes in zip(document, observed, strict=True):
            for (curve, scale, lane_index), source in expected:
                lane = lanes[lane_index]
                header = fitz.Rect(lane.left(), lane.top() - 65, lane.right(), lane.top())
                assert source in "".join(page.get_text(clip=header).split())
                legend = fitz.Rect(0, lane.bottom(), page.rect.width, page.rect.height)
                assert source in "".join(page.get_text(clip=legend).split())
                marks = [draw["rect"] for draw in page.get_drawings()
                         if draw["fill"] and max(abs(a-b) for a,b in zip(draw["fill"], color, strict=True)) < .003
                         and 0.2 < draw["rect"].width < 5
                         and fitz.Rect(lane.left(), lane.top(), lane.right(), lane.bottom()).contains(draw["rect"])]
                assert marks
                for value, depth in zip(curve.values[1:-1], dataset.depth[1:-1], strict=True):
                    position = gas_ratio_position(float(value), scale)
                    assert position is not None
                    x = lane.left() + position * lane.width()
                    y = lane.top() + (depth-dataset.depth[0]) / (dataset.depth[-1]-dataset.depth[0]) * lane.height()
                    assert any(abs(mark.x0 + mark.width/2 - x) < .8
                               and abs(mark.y0 + mark.height/2 - y) < .8 for mark in marks)
    for key, values in before.items():
        np.testing.assert_array_equal(dataset.curves[key].values, values)


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("presentation", (False, True))
def test_source_aliases_reach_real_preview_with_distinct_axis_headers(qapp, monkeypatch, language, presentation):
    report, dataset, curves, wh, alias = _selected_aliases()
    before = {k: v.values.copy() for k, v in dataset.curves.items()}
    requests = []
    original = preview._paint_preview_text

    def capture(painter, rect, text, size, color, flags, **kwargs):
        requests.append((text, QRectF(rect)))
        return original(painter, rect, text, size, color, flags, **kwargs)

    monkeypatch.setattr(preview, "_paint_preview_text", capture)
    rendered = preview.render_hydrocarbon_interpretation_chart(report, dataset, language,
                                                               presentation_layout=presentation)
    assert rendered.geometry is not None
    first = next(item for item in ratio_plot_tracks(curves) if item[0] is wh)
    second = next(item for item in ratio_plot_tracks(curves) if item[0] is alias)
    assert first[2] != second[2]
    a = [rect for text, rect in requests if "Wh, %" in text and "WH_OTHER" not in text and "WH" in text]
    b = [rect for text, rect in requests if "Wh, %" in text and "WH_OTHER" in text]
    assert len(a) == len(b) == 1 and a[0].right() < b[0].left()
    for key, values in before.items():
        np.testing.assert_array_equal(dataset.curves[key].values, values)


@pytest.mark.parametrize("mode", ("auto", "reference", "wide"))
def test_same_original_ratio_mnemonic_displays_distinct_source_ids(mode):
    from geoworkbench.printing.gas_ratio_reference import ratio_lane_label

    curves = tuple(CurveData(
        CurveMetadata(identifier, "WH", "WH", "%", "Source", "d"),
        np.array(values),
    ) for identifier, values in (("LAS-WH", [0.2, 0.4]), ("CALC-WH", [20.0, 80.0])))
    tracks = ratio_plot_tracks(curves, mode)
    assert [lane for _, _, lane in tracks] == [0, 1]
    assert [ratio_lane_label(curve, curves) for curve, _, _ in tracks] == [
        "Wh, % · LAS-WH", "Wh, % · CALC-WH",
    ]
    assert ratio_lane_label(curves[0], curves[:1]) == "Wh, %"


def test_source_identity_cannot_collide_with_a_third_ratio_mnemonic():
    from geoworkbench.printing.gas_ratio_reference import ratio_lane_label

    curves = tuple(CurveData(
        CurveMetadata(identifier, mnemonic, "WH", "%", "Source", "d"),
        np.array([0.2, 0.4]),
    ) for identifier, mnemonic in (("WH_OTHER", "WH"), ("WH_SECOND", "WH"), ("WH_THIRD", "WH_OTHER")))
    assert [ratio_lane_label(curve, curves) for curve in curves] == [
        "Wh, % · WH_OTHER", "Wh, % · WH_SECOND", "Wh, % · WH_THIRD",
    ]
