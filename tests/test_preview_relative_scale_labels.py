"""Preview axis numbers describe relative plot position, not gas content."""

import base64

import numpy as np
import pytest

from geoworkbench.printing import hydrocarbon_interpretation_chart as chart
from geoworkbench.services.hydrocarbon_interpretation import build_hydrocarbon_interpretation_report
from geoworkbench.services.localization import AppLanguage
from raster_test_utils import png_size
from test_interpretation_report_charts import _session_with_report_curves


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("presentation_layout", [False, True])
def test_real_preview_distinguishes_relative_scale_from_measured_units(
    qapp, monkeypatch, language, presentation_layout,
):
    session = _session_with_report_curves()
    dataset = session.current_dataset
    assert dataset is not None
    before = {key: curve.values.copy() for key, curve in dataset.curves.items()}
    report = build_hydrocarbon_interpretation_report(session)
    drawn = []
    original = chart._paint_preview_text

    def capture(painter, rect, text, size, color, flags, **kwargs):
        result = original(painter, rect, text, size, color, flags, **kwargs)
        drawn.append(text)
        return result

    monkeypatch.setattr(chart, "_paint_preview_text", capture)
    rendered = chart.render_hydrocarbon_interpretation_chart(
        report, dataset, language, presentation_layout=presentation_layout,
    )
    width, height = png_size(base64.b64decode(rendered.data_uri.split(",", 1)[1]))
    assert rendered.geometry is not None
    assert (width, height) == (rendered.geometry.image_width, rendered.geometry.image_height)
    assert width > 0 and height > 0
    ticks = {str(value) for value in range(0, 101, 25)}
    assert ticks <= set(drawn)
    assert not {f"{tick}%" for tick in ticks}.intersection(drawn)
    relative_phrase = {
        AppLanguage.RU: "условная шкала 0–100",
        AppLanguage.KK: "0–100 шартты шкаласы",
        AppLanguage.EN: "relative 0–100 scale",
    }[language]
    assert any(relative_phrase in text and "p5" in text and "p95" in text for text in drawn)
    assert any("p5=" in text and "p95=" in text for text in drawn)
    for key, values in before.items():
        np.testing.assert_array_equal(dataset.curves[key].values, values)
