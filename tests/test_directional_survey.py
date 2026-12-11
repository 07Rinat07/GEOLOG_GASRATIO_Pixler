import numpy as np
import pytest

from geoworkbench.calculations.directional_survey import calculate_survey_tvd


def test_survey_integrates_partial_circle_without_interpolating_station_tvd() -> None:
    tvd = calculate_survey_tvd(
        [200.0, 150.0, 100.0, np.nan, 90.0, 210.0],
        [100.0, 200.0],
        [0.0, 90.0],
        [60.0, 60.0],
        reference_tvd_m=-10.0,
    )
    radius = 100.0 * 2.0 / np.pi
    np.testing.assert_allclose(
        tvd, [radius - 10.0, radius / np.sqrt(2.0) - 10.0, -10.0, np.nan, np.nan, np.nan]
    )


def test_survey_dogleg_includes_an_azimuth_change_at_constant_inclination() -> None:
    tvd = calculate_survey_tvd(
        [120.0, 180.0, 240.0],
        [120.0, 240.0],
        [60.0, 60.0],
        [0.0, 90.0],
        reference_tvd_m=110.0,
    )
    angle = np.arccos(0.25)
    ratio = 2.0 * np.tan(angle / 2.0) / angle
    np.testing.assert_allclose(tvd, [110.0, 110.0 + 30.0 * ratio, 110.0 + 60.0 * ratio])


@pytest.mark.parametrize("azimuths", [[0.0, 360.0], [359.9999999, 0.0000001]])
def test_survey_has_stable_straight_limit_across_azimuth_seam(azimuths: list[float]) -> None:
    tvd = calculate_survey_tvd(
        [120.0, 135.0, 139.0, 140.0],
        [120.0, 140.0],
        [60.0, 60.0],
        azimuths,
        reference_tvd_m=100.0,
    )
    np.testing.assert_allclose(tvd, [100.0, 107.5, 109.5, 110.0], atol=1e-10, rtol=0.0)


def test_survey_keeps_horizontal_tvd_constant_even_with_azimuth_change() -> None:
    tvd = calculate_survey_tvd(
        [0.0, 10.0, 30.0, 100.0], [0.0, 100.0], [90.0, 90.0], [355.0, 5.0], reference_tvd_m=0.0
    )
    np.testing.assert_array_equal(tvd, np.zeros(4))


def test_survey_stops_at_first_wide_gap_and_does_not_restart() -> None:
    tvd = calculate_survey_tvd(
        [1000.0, 1000.05, 1000.1, 1000.2, 1001.0, 1001.05, 1001.1],
        [1000.0, 1000.1, 1001.0, 1001.1],
        [0.0] * 4,
        [0.0] * 4,
        reference_tvd_m=900.0,
        max_gap_m=0.1,
    )
    np.testing.assert_allclose(tvd, [900.0, 900.05, 900.1, np.nan, np.nan, np.nan, np.nan])


def test_survey_immediate_gap_preserves_only_the_anchor() -> None:
    tvd = calculate_survey_tvd(
        [199.0, 200.0, 201.0, 210.0, 220.0],
        [200.0, 220.0],
        [0.0, 180.0],
        [0.0, 0.0],
        reference_tvd_m=105.0,
        max_gap_m=10.0,
    )
    np.testing.assert_allclose(tvd, [np.nan, 105.0, np.nan, np.nan, np.nan])


def test_survey_roundoff_at_endpoints_clips_without_extrapolating() -> None:
    tvd = calculate_survey_tvd(
        [100.0 - 1e-8, 100.0 - 1e-10, 200.0 + 1e-10, 200.0 + 1e-8],
        [100.0, 200.0],
        [0.0, 0.0],
        [0.0, 0.0],
        reference_tvd_m=0.0,
    )
    np.testing.assert_array_equal(tvd, [np.nan, 0.0, 100.0, np.nan])


@pytest.mark.parametrize(
    ("md", "inc", "azi"),
    [
        ([100.0], [0.0], [0.0]),
        ([100.0, 101.0], [0.0], [0.0, 0.0]),
        ([100.0, 100.0], [0.0, 0.0], [0.0, 0.0]),
        ([101.0, 100.0], [0.0, 0.0], [0.0, 0.0]),
        ([100.0, np.inf], [0.0, 0.0], [0.0, 0.0]),
        ([100.0, 101.0], [0.0, 181.0], [0.0, 0.0]),
        ([100.0, 101.0], [0.0, np.nan], [0.0, 0.0]),
        ([100.0, 101.0], [0.0, 0.0], [0.0, -1.0]),
        ([100.0, 101.0], [0.0, 0.0], [0.0, 361.0]),
        ([100.0, 101.0], [0.0, 180.0], [0.0, 0.0]),
    ],
)
def test_survey_rejects_invalid_order_measurements_and_antiparallel_geometry(
    md: list[float], inc: list[float], azi: list[float]
) -> None:
    with pytest.raises(ValueError):
        calculate_survey_tvd([100.0, 101.0], md, inc, azi, reference_tvd_m=0.0)


@pytest.mark.parametrize(
    ("reference", "gap"), [(np.nan, None), (np.inf, None), (0.0, 0.0), (0.0, np.inf)]
)
def test_survey_rejects_invalid_anchor_and_maximum_gap(reference: float, gap: float | None) -> None:
    with pytest.raises(ValueError):
        calculate_survey_tvd(
            [100.0, 101.0],
            [100.0, 101.0],
            [0.0, 0.0],
            [0.0, 0.0],
            reference_tvd_m=reference,
            max_gap_m=gap,
        )
