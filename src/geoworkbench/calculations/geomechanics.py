from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray


_GRAVITY_M_S2 = 9.80665
_PASCALS_PER_MPA = 1_000_000.0


@dataclass(frozen=True, slots=True)
class DynamicElasticModuli:
    young_modulus_gpa: NDArray[np.float64]
    shear_modulus_gpa: NDArray[np.float64]
    bulk_modulus_gpa: NDArray[np.float64]
    poisson_ratio: NDArray[np.float64]


def _curve(values: ArrayLike) -> NDArray[np.float64]:
    array = np.asarray(values)
    if array.ndim != 1 or array.dtype.kind not in "iuf":
        raise ValueError("Для геомеханики требуются одномерные числовые кривые")
    return array.astype(np.float64, copy=False)


def _eligibility_mask(
    valid_mask: ArrayLike | None, shape: tuple[int, ...]
) -> NDArray[np.bool_]:
    if valid_mask is None:
        return np.ones(shape, dtype=np.bool_)
    mask = np.asarray(valid_mask)
    if mask.shape != shape or mask.dtype.kind != "b":
        raise ValueError("Маска качества должна быть булевой и совпадать с формой кривых")
    return mask


def calculate_vertical_stress(
    tvd_m: ArrayLike,
    bulk_density_kg_m3: ArrayLike,
    *,
    reference_tvd_m: float,
    reference_stress_mpa: float,
    maximum_gap_m: float,
    valid_mask: ArrayLike | None = None,
) -> NDArray[np.float64]:
    """Integrate bulk density downwards from a supplied stress at a sampled TVD.

    The reference value is known independently. A missing density at that depth,
    an invalid sample or an oversized depth step leaves all deeper stresses undefined.
    """
    if not np.isfinite(reference_tvd_m) or reference_tvd_m < 0:
        raise ValueError("Опорная TVD должна быть конечной и неотрицательной")
    if not np.isfinite(reference_stress_mpa) or reference_stress_mpa < 0:
        raise ValueError("Опорное вертикальное напряжение должно быть конечным и неотрицательным")
    if not np.isfinite(maximum_gap_m) or maximum_gap_m <= 0:
        raise ValueError("Максимальный шаг интегрирования должен быть конечным и больше нуля")

    depth = _curve(tvd_m)
    density = _curve(bulk_density_kg_m3)
    if density.shape != depth.shape:
        raise ValueError("Кривые TVD и объёмной плотности должны иметь одинаковую форму")
    eligibility = _eligibility_mask(valid_mask, depth.shape)

    finite_depth = depth[np.isfinite(depth)]
    descending = finite_depth.size > 1 and finite_depth[0] > finite_depth[-1]
    if descending:
        depth, density, eligibility = depth[::-1], density[::-1], eligibility[::-1]
        finite_depth = finite_depth[::-1]
    if np.any(finite_depth[1:] <= finite_depth[:-1]):
        raise ValueError("TVD должна быть монотонной без повторяющихся глубин")

    reference_rows = np.flatnonzero(
        np.isclose(depth, reference_tvd_m, rtol=0.0, atol=1e-9) & (depth >= 0)
    )
    if reference_rows.size != 1:
        raise ValueError("Опорная TVD должна совпадать с единственным отсчётом кривой")
    reference_row = int(reference_rows[0])
    stress = np.full(depth.shape, np.nan, dtype=np.float64)
    stress[reference_row] = reference_stress_mpa
    below = slice(reference_row, None)
    usable = (
        np.isfinite(depth[below])
        & np.isfinite(density[below])
        & (density[below] > 0)
        & eligibility[below]
    )

    # A cumulative overburden estimate cannot resume below an unknown thickness or density.
    with np.errstate(over="ignore", invalid="ignore"):
        steps = np.diff(depth[below])
        within_gap = (steps <= maximum_gap_m) | np.isclose(
            steps, maximum_gap_m, rtol=1e-9, atol=0.0
        )
        blocked_steps = np.flatnonzero(
            ~(usable[:-1] & usable[1:] & within_gap)
        )
        stop_step = int(blocked_steps[0]) if blocked_steps.size else steps.size
        interval_density = density[reference_row : reference_row + stop_step + 1]
        mean_density = 0.5 * interval_density[:-1] + 0.5 * interval_density[1:]
        stress_increments = (mean_density * (_GRAVITY_M_S2 / _PASCALS_PER_MPA)) * steps[:stop_step]
        integrated = reference_stress_mpa + np.cumsum(stress_increments)
    stress[reference_row + 1 : reference_row + stop_step + 1] = np.where(
        np.isfinite(integrated), integrated, np.nan
    )
    return stress[::-1] if descending else stress


def calculate_hydrostatic_pressure(
    tvd_m: ArrayLike,
    *,
    fluid_density_kg_m3: float,
    reference_tvd_m: float,
    reference_pressure_mpa: float,
) -> NDArray[np.float64]:
    """Return a constant-density hydrostatic reference profile in MPa."""
    if not np.isfinite(reference_tvd_m) or reference_tvd_m < 0:
        raise ValueError("Опорная TVD должна быть конечной и неотрицательной")
    if not np.isfinite(reference_pressure_mpa) or reference_pressure_mpa < 0:
        raise ValueError("Опорное давление должно быть конечным и неотрицательным")
    if not np.isfinite(fluid_density_kg_m3) or fluid_density_kg_m3 <= 0:
        raise ValueError("Плотность флюида должна быть конечной и больше нуля")

    depth = _curve(tvd_m)
    pressure = np.full(depth.shape, np.nan, dtype=np.float64)
    usable = np.isfinite(depth) & (depth >= reference_tvd_m)
    gradient = fluid_density_kg_m3 * (_GRAVITY_M_S2 / _PASCALS_PER_MPA)
    with np.errstate(over="ignore", invalid="ignore"):
        values = reference_pressure_mpa + gradient * (depth[usable] - reference_tvd_m)
    pressure[usable] = np.where(np.isfinite(values), values, np.nan)
    return pressure


def calculate_dynamic_elastic_moduli(
    bulk_density_kg_m3: ArrayLike,
    compressional_velocity_m_s: ArrayLike,
    shear_velocity_m_s: ArrayLike,
    *,
    valid_mask: ArrayLike | None = None,
) -> DynamicElasticModuli:
    """Calculate isotropic dynamic moduli from density and measured P/S velocities."""
    density = _curve(bulk_density_kg_m3)
    vp = _curve(compressional_velocity_m_s)
    vs = _curve(shear_velocity_m_s)
    if density.shape != vp.shape or vp.shape != vs.shape:
        raise ValueError("Кривые плотности, Vp и Vs должны иметь одинаковую форму")
    usable = (
        _eligibility_mask(valid_mask, density.shape)
        & np.isfinite(density)
        & (density > 0)
        & np.isfinite(vp)
        & np.isfinite(vs)
        & (vs > 0)
        & (vp > vs)
    )
    rows = np.flatnonzero(usable)
    rho_g_cm3 = density[rows] / 1000.0
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        vp_squared = np.square(vp[rows] / 1000.0)
        vs_squared = np.square(vs[rows] / 1000.0)
        shear = rho_g_cm3 * vs_squared
        bulk = rho_g_cm3 * (vp_squared - (4.0 / 3.0) * vs_squared)
        denominator = 3.0 * bulk + shear
        young = (9.0 * bulk / denominator) * shear
        poisson = (1.5 * bulk - shear) / denominator
    stable = (
        np.isfinite(denominator)
        & np.isfinite(young)
        & (young > 0)
        & (shear > 0)
        & (bulk > 0)
        & (poisson > -1)
        & (poisson < 0.5)
    )

    young_out = np.full(density.shape, np.nan, dtype=np.float64)
    shear_out = np.full(density.shape, np.nan, dtype=np.float64)
    bulk_out = np.full(density.shape, np.nan, dtype=np.float64)
    poisson_out = np.full(density.shape, np.nan, dtype=np.float64)
    valid_rows = rows[stable]
    young_out[valid_rows] = young[stable]
    shear_out[valid_rows] = shear[stable]
    bulk_out[valid_rows] = bulk[stable]
    poisson_out[valid_rows] = poisson[stable]
    return DynamicElasticModuli(young_out, shear_out, bulk_out, poisson_out)
