from __future__ import annotations

import numpy as np

from geoworkbench.domain.models import CurveData, CurveMetadata, Dataset, DatasetKind, DepthDomain
from geoworkbench.printing.gas_ratio_reference import (
    reference_pairs,
    ratio_reference_tracks,
    ratio_reference_summary_uri,
)
from geoworkbench.services.localization import AppLanguage


def _dataset() -> Dataset:
    dataset = Dataset(
        "reference",
        "Reference",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([100.0, 101.0, 102.0, 103.0]),
    )
    for name, values in {
        "WH": [10.0, np.nan, 30.0, 40.0],
        "BH": [2.0, 3.0, np.nan, 5.0],
        "CH": [0.1, 0.2, 0.3, 0.4],
        "C1_C2": [4.0, 5.0, 6.0, 7.0],
        "C1_C3": [8.0, 9.0, 10.0, 11.0],
        "C1_C4": [12.0, 13.0, 14.0, 15.0],
        "C1_C5": [16.0, 17.0, 18.0, 19.0],
    }.items():
        dataset.curves[name] = CurveData(
            CurveMetadata(name, name, name, "ratio", None, dataset.dataset_id), np.array(values)
        )
    return dataset


def test_reference_uses_distinct_wh_bh_ch_lanes() -> None:
    tracks = ratio_reference_tracks(tuple(_dataset().curves.values()))
    by_name = {curve.metadata.original_mnemonic: (scale, group) for curve, scale, group in tracks}
    assert len({group for _, group in by_name.values()}) == 3
    assert by_name["CH"][1] != by_name["WH"][1]
    assert by_name["CH"][0].logarithmic is False
    assert set(by_name) == {"WH", "BH", "CH"}


def test_crossplot_keeps_paired_source_rows_and_methane_fraction() -> None:
    x, fraction, depth = reference_pairs(_dataset(), "BH")
    np.testing.assert_array_equal(x, [2.0, 5.0])
    np.testing.assert_allclose(fraction, [0.9, 0.6])
    np.testing.assert_array_equal(depth, [100.0, 103.0])


def test_crossplot_uses_labelled_log1p_axis_for_large_outliers(qapp, monkeypatch):
    import geoworkbench.printing.gas_ratio_reference as reference

    values = np.r_[np.linspace(0, 5, 99), 1400.0]
    maximum, logarithmic = reference._scatter_axis(values)
    assert logarithmic
    positions = reference._scatter_fraction(values, maximum, logarithmic)
    assert positions[0] == 0
    assert positions[98] > 0.2
    assert positions[-1] < 1
    assert np.all(np.diff(positions) > 0)
    assert not reference._scatter_axis(np.array([0.0, 1.0, 5.0]))[1]
    original_pairs, original_text = reference.reference_pairs, reference._text
    labels = []

    def pairs(dataset, name):
        if name == "BH":
            return values, np.full(values.shape, 0.8), np.linspace(100, 103, values.size)
        return original_pairs(dataset, name)

    def capture(painter, rect, text, size=None, **kwargs):
        labels.append(text)
        original_text(painter, rect, text, size, **kwargs)

    monkeypatch.setattr(reference, "reference_pairs", pairs)
    monkeypatch.setattr(reference, "_text", capture)
    reference.ratio_reference_summary_uri(_dataset(), AppLanguage.RU)
    assert "X: log(1+x)" in labels
    summary = next(label for label in labels if "/100 · медиана X:" in label)
    assert 1 < int(summary.split()[1].split("/")[0]) < 100


def test_reference_summary_handles_complete_pixler_profiles_without_mutating_source(qapp) -> None:
    dataset = _dataset()
    before = {name: curve.values.copy() for name, curve in dataset.curves.items()}
    for language in AppLanguage:
        assert ratio_reference_summary_uri(dataset, language).startswith("data:image/png;base64,")
    for name, curve in dataset.curves.items():
        np.testing.assert_array_equal(curve.values, before[name])


def test_pixler_profile_marks_each_component_with_interval_phase(qapp, monkeypatch) -> None:
    from types import SimpleNamespace
    import geoworkbench.printing.gas_ratio_reference as reference

    dataset = _dataset()
    candidates = (
        SimpleNamespace(top_depth=100.0, bottom_depth=101.0, fluid_hypothesis="probable_gas"),
        SimpleNamespace(top_depth=102.0, bottom_depth=102.0,
                        fluid_hypothesis="probable_liquid_hydrocarbons"),
    )
    seen = []
    phase_centers = []
    depth_centers = []
    original_depth = reference._depth_marker
    original = reference.draw_fluid_marker

    def capture(painter, center, spec, *, size):
        seen.append(spec.code)
        phase_centers.append(center)
        original(painter, center, spec, size=size)

    def capture_depth(painter, center, index, radius=2.0):
        depth_centers.append(center)
        original_depth(painter, center, index, radius)

    monkeypatch.setattr(reference, "_depth_marker", capture_depth)
    monkeypatch.setattr(reference, "draw_fluid_marker", capture)
    assert reference.ratio_reference_summary_uri(
        dataset, AppLanguage.RU, candidates=candidates,
    ).startswith("data:image/png;base64,")
    assert seen == ["G"] * 8 + ["L"] * 4 + ["?"] * 4
    # Each phase cue supplements a depth marker at the original measurement.
    for center in phase_centers:
        assert any(
            abs(depth_center.x() + 9.0 - center.x()) < 1e-8
            and abs(depth_center.y() - center.y()) < 1e-8
            for depth_center in depth_centers
        )


def test_auto_scale_covers_positive_readings_and_fixed_modes_are_repeatable():
    curve = _dataset().curves["BH"]
    curve.values[:] = [0., 0.03, 8., 430.]
    saved = curve.values.copy()
    auto = ratio_reference_tracks([curve])[0][1]
    assert auto.logarithmic and auto.minimum == 0.01 and auto.maximum == 1000.
    ref = ratio_reference_tracks([curve], "reference")[0][1]
    assert ref.logarithmic and (ref.minimum, ref.maximum) == (0.1, 100.)
    assert ratio_reference_tracks([curve], "wide")[0][1] == auto
    np.testing.assert_array_equal(curve.values, saved)
