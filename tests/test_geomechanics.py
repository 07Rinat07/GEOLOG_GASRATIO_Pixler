from dataclasses import fields

import numpy as np
import pytest

from geoworkbench.calculations.geomechanics import (
    calculate_dynamic_elastic_moduli,
    calculate_hydrostatic_pressure,
    calculate_vertical_stress,
)


@pytest.mark.parametrize("descending", [False, True])
def test_vertical_stress_uses_tvd_and_preserves_sample_order(descending: bool) -> None:
    tvd = np.array([0.0, 200.0, 400.0, 600.0, 800.0, 1000.0])
    if descending:
        tvd = tvd[::-1]

    stress = calculate_vertical_stress(
        tvd,
        np.full(tvd.shape, 2500.0),
        reference_tvd_m=0.0,
        reference_stress_mpa=0.0,
        maximum_gap_m=200.0,
    )

    np.testing.assert_allclose(stress, tvd * 0.024516625)


def test_vertical_stress_integrates_variable_density_from_an_explicit_anchor() -> None:
    stress = calculate_vertical_stress(
        [0.0, 100.0, 105.0, 115.0],
        [np.nan, 2000.0, 2400.0, 2600.0],
        reference_tvd_m=100.0,
        reference_stress_mpa=3.5,
        maximum_gap_m=10.0,
    )

    np.testing.assert_allclose(stress, [np.nan, 3.5, 3.60787315, 3.8530394])


def test_vertical_stress_accepts_sample_spacing_at_the_decimal_gap_limit() -> None:
    stress = calculate_vertical_stress(
        [1000.0, 1000.1, 1000.2],
        [2500.0] * 3,
        reference_tvd_m=1000.0,
        reference_stress_mpa=0.0,
        maximum_gap_m=0.1,
    )

    np.testing.assert_allclose(stress, [0.0, 0.0024516625, 0.004903325])


@pytest.mark.parametrize(
    "tvd,density,mask",
    [
        ([0.0, 5.0, 20.0, 25.0], [2500.0] * 4, None),
        ([0.0, 5.0, 10.0, 15.0], [2500.0, 2500.0, np.nan, 2500.0], None),
        ([0.0, 5.0, 10.0, 15.0], [2500.0, 2500.0, 0.0, 2500.0], None),
        ([0.0, 5.0, np.nan, 15.0], [2500.0] * 4, None),
        ([0.0, 5.0, 10.0, 15.0], [2500.0] * 4, [True, True, False, True]),
    ],
)
def test_vertical_stress_stops_below_first_unusable_interval(tvd, density, mask) -> None:
    stress = calculate_vertical_stress(
        tvd,
        density,
        reference_tvd_m=0.0,
        reference_stress_mpa=0.0,
        maximum_gap_m=5.0,
        valid_mask=mask,
    )

    np.testing.assert_allclose(stress, [0.0, 0.122583125, np.nan, np.nan])


def test_vertical_stress_preserves_known_anchor_when_only_its_density_is_missing() -> None:
    stress = calculate_vertical_stress(
        [10.0, 15.0],
        [np.nan, 2500.0],
        reference_tvd_m=10.0,
        reference_stress_mpa=1.0,
        maximum_gap_m=5.0,
    )

    np.testing.assert_allclose(stress, [1.0, np.nan])


@pytest.mark.parametrize(
    "tvd,reference_tvd,maximum_gap,error",
    [
        ([0.0, 2.0, 1.0], 0.0, 2.0, "монотонной"),
        ([0.0, 1.0, 1.0], 0.0, 2.0, "повторяющихся"),
        ([0.0, 1.0, 2.0], 0.5, 2.0, "отсчётом"),
        ([0.0, 1.0, 2.0], -1.0, 2.0, "Опорная TVD"),
        ([0.0, 1.0, 2.0], 0.0, np.inf, "Максимальный шаг"),
    ],
)
def test_vertical_stress_rejects_ambiguous_depth_or_configuration(
    tvd, reference_tvd, maximum_gap, error
) -> None:
    with pytest.raises(ValueError, match=error):
        calculate_vertical_stress(
            tvd,
            [2500.0] * 3,
            reference_tvd_m=reference_tvd,
            reference_stress_mpa=0.0,
            maximum_gap_m=maximum_gap,
        )


def test_hydrostatic_pressure_is_relative_to_explicit_tvd_and_reference_pressure() -> None:
    pressure = calculate_hydrostatic_pressure(
        [np.nan, -50.0, 0.0, 50.0, 1050.0, np.inf],
        fluid_density_kg_m3=1000.0,
        reference_tvd_m=50.0,
        reference_pressure_mpa=2.0,
    )

    np.testing.assert_allclose(pressure, [np.nan, np.nan, np.nan, 2.0, 11.80665, np.nan])


@pytest.mark.parametrize("fluid_density", [0.0, -1.0, np.nan, np.inf])
def test_hydrostatic_pressure_rejects_missing_or_nonphysical_fluid_density(
    fluid_density: float,
) -> None:
    with pytest.raises(ValueError, match="Плотность флюида"):
        calculate_hydrostatic_pressure(
            [0.0, 100.0],
            fluid_density_kg_m3=fluid_density,
            reference_tvd_m=0.0,
            reference_pressure_mpa=0.0,
        )


def test_dynamic_moduli_in_gpa_use_both_wave_velocities_and_bulk_density() -> None:
    moduli = calculate_dynamic_elastic_moduli([2500.0], [4000.0], [2000.0])

    np.testing.assert_allclose(moduli.young_modulus_gpa, [80.0 / 3.0])
    np.testing.assert_allclose(moduli.shear_modulus_gpa, [10.0])
    np.testing.assert_allclose(moduli.bulk_modulus_gpa, [80.0 / 3.0])
    np.testing.assert_allclose(moduli.poisson_ratio, [1.0 / 3.0])


def test_dynamic_moduli_mask_implausible_or_unconfirmed_inputs_independently() -> None:
    moduli = calculate_dynamic_elastic_moduli(
        [2500.0, 2500.0, 2500.0, np.inf, 2500.0, 2500.0],
        [4000.0, 4000.0, 2200.0, 4000.0, 4000.0, 4000.0],
        [2000.0, np.nan, 2000.0, 2000.0, 2000.0, 2000.0],
        valid_mask=[True, True, True, True, False, True],
    )

    for field in fields(moduli):
        values = getattr(moduli, field.name)
        assert np.isfinite(values[[0, 5]]).all()
        assert np.isnan(values[1:5]).all()


def test_dynamic_moduli_reject_misaligned_inputs_and_non_boolean_quality_mask() -> None:
    with pytest.raises(ValueError, match="одинаковую форму"):
        calculate_dynamic_elastic_moduli([2500.0, 2500.0], [4000.0], [2000.0])
    with pytest.raises(ValueError, match="булевой"):
        calculate_dynamic_elastic_moduli([2500.0], [4000.0], [2000.0], valid_mask=[np.nan])
