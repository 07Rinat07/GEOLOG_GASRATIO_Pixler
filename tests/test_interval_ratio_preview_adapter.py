"""Customer reports show calculated interval pairs rather than raw sample clouds."""

from dataclasses import replace

import numpy as np
import pytest

from geoworkbench.printing import gas_ratio_reference as reference
from geoworkbench.printing.hydrocarbon_interpretation_chart_front import (
    hydrocarbon_interpretation_html_with_front_chart,
)
from geoworkbench.services.gas_ratio_interpretation import classify_pixler_ratios
from geoworkbench.services.hydrocarbon_interpretation import HydrocarbonCandidateInterval
from geoworkbench.services.localization import AppLanguage
from test_gas_ratio_reference import _dataset
from test_hydrocarbon_report_client_limitations import _minimal_report


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("has_interval", (False, True))
def test_real_html_summary_projects_only_calculated_interval_values(
    qapp, monkeypatch, language, has_interval,
):
    dataset = _dataset()
    source = {name: curve.values.copy() for name, curve in dataset.curves.items()}
    report = _minimal_report(dataset_id=dataset.dataset_id)
    if has_interval:
        candidate = HydrocarbonCandidateInterval(
            100., 102., 1, "medium", "C1", 4., 3., "insufficient_data",
            20., None, None, 2., 1.,
            classify_pixler_ratios(c1_c2=9., c1_c3=18., c1_c4=27., c1_c5=36.),
            (), "gas_only", (), (),
        )
        report = replace(report, candidates=(candidate,))
    captured = []
    original = reference.paint_ratio_reference_summary

    def capture(painter, target, values, language, **kwargs):
        captured.append(values)
        return original(painter, target, values, language, **kwargs)

    monkeypatch.setattr(reference, "paint_ratio_reference_summary", capture)
    html = hydrocarbon_interpretation_html_with_front_chart(report, dataset, language)
    assert ("class='gas-ratio-reference'" in html) is has_interval
    assert len(captured) == 1
    projected = captured[0]
    assert projected is not dataset
    if has_interval:
        np.testing.assert_array_equal(projected.depth, [101.])
        np.testing.assert_array_equal(projected.curves["C1_C2"].values, [9.])
        np.testing.assert_array_equal(projected.curves["C1_C5"].values, [36.])
        assert projected.curves["C1_C2"].metadata.provenance == "interval"
    else:
        assert projected.depth.size == 0 and not projected.curves
    for key, values in source.items():
        np.testing.assert_array_equal(dataset.curves[key].values, values)
