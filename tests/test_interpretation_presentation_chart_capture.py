"""The presentation chart must retain the exact reviewed plot geometry and scope."""
from base64 import b64decode
from dataclasses import replace

import pytest
from PySide6.QtGui import QImage

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.report_composition import (
    DEFAULT_INTERPRETATION_REPORT_COMPOSITION, ReportChartPanel, ReportChartPanelSettings,
    ReportTrackVisibility,
)
from geoworkbench.printing.hydrocarbon_interpretation_chart import render_hydrocarbon_interpretation_chart
from geoworkbench.services import interpretation_presentation_chart_capture as capture
from geoworkbench.services.interpretation_presentation_chart_selection import prepare_presentation_chart_report
from geoworkbench.services.interpretation_presentation_content import (
    confirm_presentation_content, prepare_presentation_content_review,
)
from geoworkbench.services.localization import AppLanguage
from test_interpretation_presentation_chart_selection import _context


def _review(target="pptx", language="en", **settings):
    session, dataset, source, _ = _context(target)
    session.report_compositions[dataset.dataset_id] = replace(
        DEFAULT_INTERPRETATION_REPORT_COMPOSITION, **settings,
    )
    review = prepare_presentation_content_review(
        session, source.report, target=target, depth_range=DepthInterval(1030., 1080.),
        language=language, interval_ids=("candidate:1",), annotation_ids=(),
        candidate_report=source,
    )
    approval = confirm_presentation_content(session, source.report, review)
    return session, dataset, source, approval


def _capture(session, source, approval):
    return capture.capture_presentation_chart(
        session, source.report, approval, active_confirmation=approval,
        target=approval.review.data.target, report_source=source,
    )


@pytest.mark.parametrize("target", ("pptx", "interactive_pdf"))
@pytest.mark.parametrize("language", ("ru", "kk", "en"))
def test_capture_png_and_geometry_use_reviewed_scope(qapp, target, language):
    panels = ReportChartPanelSettings(hidden=(ReportChartPanel.DRILLING,))
    session, dataset, source, approval = _review(target, language, chart_panels=panels)
    result = _capture(session, source, approval)
    projected = prepare_presentation_chart_report(
        session, source.report, approval, active_confirmation=approval,
        target=target, report_source=source,
    )
    expected = render_hydrocarbon_interpretation_chart(
        projected, dataset, AppLanguage(language), chart_panels=panels, presentation_layout=True,
    )
    assert (result.data_uri, result.geometry) == (expected.data_uri, expected.geometry)
    image = QImage.fromData(b64decode(result.data_uri.split(",", 1)[1]))
    assert not image.isNull()
    g = result.geometry
    assert (image.width(), image.height()) == (g.image_width, g.image_height)
    assert g.depth_y(1030.) == g.plot_top
    assert g.depth_y(1080.) == g.plot_bottom
    assert g.depth_y(1029.) is None
    assert (result.target, result.language, result.axis_id) == (target, language, dataset.active_index_id)
    assert result.document_scope is approval.review.data.document_scope


def test_capture_refuses_hidden_all_panels(qapp):
    session, _, source, approval = _review(
        chart_panels=ReportChartPanelSettings(hidden=tuple(ReportChartPanel)),
    )
    with pytest.raises(ValueError, match="no verified plot geometry"):
        _capture(session, source, approval)


def test_capture_refuses_requested_geology():
    session, _, source, approval = _review(cuttings=ReportTrackVisibility.SHOW)
    with pytest.raises(ValueError, match="geology requires separate review"):
        _capture(session, source, approval)


def test_capture_revalidates_after_render(qapp, monkeypatch):
    session, dataset, source, approval = _review()
    def changed(*args, **kwargs):
        rendered = render_hydrocarbon_interpretation_chart(*args, **kwargs)
        dataset.curves["C1_NORM"].values[40] += 1.
        return rendered
    monkeypatch.setattr(capture, "render_hydrocarbon_interpretation_chart", changed)
    with pytest.raises(ValueError, match="gas candidate changed"):
        _capture(session, source, approval)


@pytest.mark.parametrize("target", ("interactive_pdf", "pptx"))
@pytest.mark.parametrize("language", ("ru", "kk", "en"))
def test_presentation_chart_fills_vertical_space_and_keeps_depth_ticks_readable(qapp, target, language):
    import numpy as np
    import pymupdf as fitz
    from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect, fit_chart_image

    session, dataset, source, approval = _review(target, language)
    selected = _capture(session, source, approval)
    data = approval.review.data
    projected = prepare_presentation_chart_report(
        session, source.report, approval, active_confirmation=approval, target=target, report_source=source,
    )
    ordinary = render_hydrocarbon_interpretation_chart(projected, dataset, AppLanguage(language),
                                                       chart_panels=data.document_scope.chart_panels)
    def metrics(rendered):
        g = rendered.geometry
        placement = fit_chart_image(g.image_width, g.image_height, PlacementRect(24, 24, 500, 516))
        factor = placement.destination.width / g.image_width
        pix = fitz.Pixmap(b64decode(rendered.data_uri.split(",", 1)[1]))
        arr = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]
        y = round(g.depth_y(1055.0))
        x = round(g.plot_left)
        # Actual dark glyph pixels, excluding the axis border/grid and tick stroke.
        ink = np.all(arr[y-25:y+26, x+8:x+105] < 120, axis=2)
        occupied = np.flatnonzero(ink.any(axis=1))
        assert occupied.size
        return (g.plot_bottom-g.plot_top)*factor, (occupied[-1]-occupied[0]+1)*factor

    baseline_height, baseline_tick = metrics(ordinary)
    height, tick = metrics(selected)
    assert height >= 1.40 * baseline_height
    assert tick >= 1.40 * baseline_tick
    assert tick >= 5.0
    assert selected.geometry.top_depth == ordinary.geometry.top_depth
    assert selected.geometry.bottom_depth == ordinary.geometry.bottom_depth
    assert selected.geometry.depth_unit == ordinary.geometry.depth_unit
