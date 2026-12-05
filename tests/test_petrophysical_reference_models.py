"""INTERP-PETRO-01: reproducible physical equations, explicit assumptions."""

from dataclasses import FrozenInstanceError
from math import inf, nan, sqrt

import numpy as np
import pytest

from geoworkbench.services.petrophysical_reference_models import (
    PetrophysicalQuality,
    archie_water_saturation,
    density_porosity,
    gamma_ray_index,
)


def test_igr_uses_local_calibration_and_keeps_raw_fraction() -> None:
    result = gamma_ray_index(
        gamma_api=65.0, clean_reference_api=25.0, shale_reference_api=125.0,
    )
    assert result.method_id == "igr-linear-1"
    assert result.value == pytest.approx(0.4)
    assert result.unit == "v/v"
    assert result.quality is PetrophysicalQuality.VALID
    assert result.usable_as_fraction
    assert dict(result.parameters)["clean_reference_api"] == 25.0


@pytest.mark.parametrize(("gr", "expected"), ((5.0, -0.2), (145.0, 1.2)))
def test_igr_keeps_outside_reference_measurements_without_clipping(gr, expected) -> None:
    result = gamma_ray_index(
        gamma_api=gr, clean_reference_api=25.0, shale_reference_api=125.0,
    )
    assert result.value == pytest.approx(expected)
    assert result.quality is PetrophysicalQuality.OUTSIDE_REFERENCE_RANGE
    assert not result.usable_as_fraction


@pytest.mark.parametrize(
    ("gamma", "clean", "shale"),
    ((nan, 25.0, 125.0), (inf, 25.0, 125.0), (65.0, 125.0, 25.0),
     (65.0, 25.0, 25.0), (65.0, nan, 125.0), (65.0, 25.0, inf)),
)
def test_igr_rejects_unknown_or_invalid_endpoints(gamma, clean, shale) -> None:
    with pytest.raises(ValueError):
        gamma_ray_index(
            gamma_api=gamma, clean_reference_api=clean, shale_reference_api=shale,
        )


def test_density_porosity_is_raw_and_matrix_is_explicit() -> None:
    result = density_porosity(
        bulk_density_g_cm3=2.42, matrix_density_g_cm3=2.71,
        fluid_density_g_cm3=1.0,
    )
    assert result.method_id == "density-porosity-1"
    assert result.value == pytest.approx((2.71 - 2.42) / (2.71 - 1.0))
    assert result.quality is PetrophysicalQuality.VALID
    assert dict(result.parameters)["matrix_density_g_cm3"] == 2.71
    assert result.usable_as_fraction


def test_dense_rock_retains_negative_unusable_density_porosity() -> None:
    result = density_porosity(
        bulk_density_g_cm3=2.9, matrix_density_g_cm3=2.71,
        fluid_density_g_cm3=1.0,
    )
    assert result.value < 0.0
    assert result.quality is PetrophysicalQuality.OUTSIDE_PHYSICAL_RANGE
    assert not result.usable_as_fraction


@pytest.mark.parametrize(("bulk", "matrix", "fluid"), (
    (nan, 2.71, 1.0), (2.4, inf, 1.0), (2.4, 2.71, 0.0),
    (2.4, 1.0, 1.0), (2.4, 1.0, 2.0), (0.0, 2.71, 1.0),
))
def test_density_porosity_rejects_invalid_inputs(bulk, matrix, fluid) -> None:
    with pytest.raises(ValueError):
        density_porosity(
            bulk_density_g_cm3=bulk, matrix_density_g_cm3=matrix,
            fluid_density_g_cm3=fluid,
        )


def _archie(**changes: float):
    params = {
        "porosity_fraction": 0.2,
        "true_resistivity_ohm_m": 10.0,
        "formation_water_resistivity_ohm_m": 0.1,
        "tortuosity_factor": 1.0,
        "cementation_exponent": 2.0,
        "saturation_exponent": 2.0,
    }
    params.update(changes)
    return archie_water_saturation(**params)


def test_archie_matches_published_equation_with_explicit_coefficients() -> None:
    result = _archie()
    assert result.method_id == "archie-water-saturation-1"
    assert result.value == pytest.approx(sqrt(0.1 / (0.2**2 * 10.0)))
    assert result.value == pytest.approx(0.5)
    assert result.quality is PetrophysicalQuality.VALID
    assert result.usable_as_fraction
    assert len(result.parameters) == 6


def test_archie_keeps_unphysical_sw_above_one_visible() -> None:
    result = _archie(
        porosity_fraction=0.1,
        true_resistivity_ohm_m=2.0,
        formation_water_resistivity_ohm_m=0.2,
    )
    assert result.value > 1.0
    assert result.quality is PetrophysicalQuality.OUTSIDE_PHYSICAL_RANGE
    assert not result.usable_as_fraction


@pytest.mark.parametrize(("parameter", "value"), (
    ("porosity_fraction", 0.0), ("porosity_fraction", 1.2),
    ("true_resistivity_ohm_m", -1.0), ("formation_water_resistivity_ohm_m", nan),
    ("formation_water_resistivity_ohm_m", 0.0), ("tortuosity_factor", 0.0),
    ("cementation_exponent", inf), ("saturation_exponent", 0.0),
))
def test_archie_rejects_missing_or_nonphysical_parameters(parameter, value) -> None:
    with pytest.raises(ValueError):
        _archie(**{parameter: value})


def test_no_default_coefficients_and_immutable_result() -> None:
    with pytest.raises(TypeError):
        archie_water_saturation(
            porosity_fraction=0.2,
            true_resistivity_ohm_m=10.0,
            formation_water_resistivity_ohm_m=0.1,
        )
    result = _archie()
    with pytest.raises(FrozenInstanceError):
        result.value = 0.01  # type: ignore[misc]


def test_non_numeric_and_boolean_inputs_fail_closed() -> None:
    with pytest.raises(ValueError):
        gamma_ray_index(
            gamma_api=True, clean_reference_api=25.0,
            shale_reference_api=125.0,
        )
    with pytest.raises(ValueError):
        density_porosity(
            bulk_density_g_cm3=2.45,
            matrix_density_g_cm3=2.71,
            fluid_density_g_cm3=float("nan"),
        )


@pytest.mark.parametrize(("gamma", "clean", "shale", "expected"), (
    (0.0, -1e308, 1e308, 0.5),
    (-1e308, -1e308, 1e308, 0.0),
    (1e308, -1e308, 1e308, 1.0),
    (1e308, -1e308, -5e307, 4.0),
    (-1e308, 1e308, 1.5e308, -4.0),
    (1.5e308, -1e308, 1e308, 1.25),
))
def test_igr_finite_ratio_survives_intermediate_subtraction_overflow(gamma, clean, shale, expected):
    result = gamma_ray_index(
        gamma_api=gamma, clean_reference_api=clean, shale_reference_api=shale,
    )
    assert result.value == pytest.approx(expected)
    quality = (PetrophysicalQuality.VALID if 0 <= expected <= 1
               else PetrophysicalQuality.OUTSIDE_REFERENCE_RANGE)
    assert result.quality is quality
    assert dict(result.parameters) == {
        "gamma_api": gamma, "clean_reference_api": clean, "shale_reference_api": shale,
    }


def test_igr_rejects_genuinely_unrepresentable_ratio():
    with pytest.raises(ValueError, match="overflows"):
        gamma_ray_index(
            gamma_api=1e308, clean_reference_api=0.0, shale_reference_api=1e-308,
        )


@pytest.mark.parametrize("value", (np.bool_(True), np.bool_(False)))
@pytest.mark.parametrize(("method", "params", "field"), (
    (gamma_ray_index, {"gamma_api": 65., "clean_reference_api": 25.,
                       "shale_reference_api": 125.}, "gamma_api"),
    (gamma_ray_index, {"gamma_api": 65., "clean_reference_api": 25.,
                       "shale_reference_api": 125.}, "clean_reference_api"),
    (gamma_ray_index, {"gamma_api": 0.5, "clean_reference_api": -1.,
                       "shale_reference_api": 125.}, "shale_reference_api"),
    (density_porosity, {"bulk_density_g_cm3": 2.42, "matrix_density_g_cm3": 2.71,
                        "fluid_density_g_cm3": 0.5}, "bulk_density_g_cm3"),
    (density_porosity, {"bulk_density_g_cm3": 0.8, "matrix_density_g_cm3": 2.71,
                        "fluid_density_g_cm3": 0.5}, "matrix_density_g_cm3"),
    (density_porosity, {"bulk_density_g_cm3": 2.42, "matrix_density_g_cm3": 2.71,
                        "fluid_density_g_cm3": 0.5}, "fluid_density_g_cm3"),
))
def test_numpy_boolean_is_not_a_scalar_measurement(method, params, field, value):
    with pytest.raises(ValueError, match=f"{field} must be a finite numeric measurement"):
        method(**{**params, field: value})


@pytest.mark.parametrize("field", (
    "porosity_fraction", "true_resistivity_ohm_m", "formation_water_resistivity_ohm_m",
    "tortuosity_factor", "cementation_exponent", "saturation_exponent",
))
@pytest.mark.parametrize("value", (np.bool_(True), np.bool_(False)))
def test_archie_rejects_numpy_boolean_in_each_parameter(field, value):
    with pytest.raises(ValueError, match=f"{field} must be a finite numeric measurement"):
        _archie(**{field: value})


def test_numpy_numeric_scalars_remain_valid_measurements():
    igr = gamma_ray_index(gamma_api=np.float64(65), clean_reference_api=np.int64(25),
                          shale_reference_api=np.float32(125))
    assert igr.value == pytest.approx(0.4)
    assert _archie(porosity_fraction=np.float64(0.2),
                   true_resistivity_ohm_m=np.int64(10)).value == pytest.approx(0.5)


@pytest.mark.parametrize("make_complex", (complex, np.complex64, np.complex128))
@pytest.mark.parametrize("imaginary", (0., 2.))
def test_complex_scalars_never_become_real_petrophysical_measurements(make_complex, imaginary):
    with pytest.raises(ValueError, match="gamma_api must be a finite numeric measurement"):
        gamma_ray_index(gamma_api=make_complex(complex(65., imaginary)),
                        clean_reference_api=25., shale_reference_api=125.)
    with pytest.raises(ValueError, match="fluid_density_g_cm3 must be a finite numeric measurement"):
        density_porosity(bulk_density_g_cm3=2.42, matrix_density_g_cm3=2.71,
                         fluid_density_g_cm3=make_complex(complex(1., imaginary)))
    with pytest.raises(ValueError, match="porosity_fraction must be a finite numeric measurement"):
        _archie(porosity_fraction=make_complex(complex(0.2, imaginary)))
    with pytest.raises(ValueError, match="saturation_exponent must be a finite numeric measurement"):
        _archie(saturation_exponent=make_complex(complex(2., imaginary)))


@pytest.mark.parametrize("wrap", (np.array, lambda value: np.array([value])))
@pytest.mark.parametrize("logical", (False, True))
def test_array_inputs_are_not_scalar_petrophysical_measurements(wrap, logical):
    for method, params, field in (
        (gamma_ray_index, {"gamma_api": 65., "clean_reference_api": 25.,
                           "shale_reference_api": 125.}, "gamma_api"),
        (density_porosity, {"bulk_density_g_cm3": 2.42, "matrix_density_g_cm3": 2.71,
                            "fluid_density_g_cm3": 1.}, "fluid_density_g_cm3"),
        (_archie, {"porosity_fraction": 0.2}, "porosity_fraction"),
    ):
        raw = wrap(True if logical else params[field])
        with pytest.raises(ValueError, match=f"{field} must be a finite numeric measurement"):
            method(**{**params, field: raw})
