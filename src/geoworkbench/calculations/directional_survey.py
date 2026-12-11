from __future__ import annotations

import numpy as np
from numpy.typing import ArrayLike, NDArray


_ENDPOINT_TOLERANCE_M = 1e-9


def _series(values: ArrayLike) -> NDArray[np.float64]:
    series = np.asarray(values)
    if series.ndim != 1 or series.dtype.kind not in "iuf":
        raise ValueError("Для расчёта TVD требуются одномерные числовые ряды")
    return series.astype(np.float64, copy=False)


def _vertical_offset(
    length_m: NDArray[np.float64],
    start_z: NDArray[np.float64],
    arc_z: NDArray[np.float64],
    dogleg_rad: NDArray[np.float64],
    fraction: float | NDArray[np.float64],
) -> NDArray[np.float64]:
    # Integrate the tangent projected onto the vertical axis along the circular arc.
    # The normalized sinc form preserves the straight-hole limit and small doglegs.
    swept_angle = fraction * dogleg_rad
    along_start = np.sinc(swept_angle / np.pi)
    along_arc = 0.5 * swept_angle * np.square(np.sinc(swept_angle / (2.0 * np.pi)))
    return np.asarray((length_m * fraction) * (start_z * along_start + arc_z * along_arc))


def calculate_survey_tvd(
    target_md_m: ArrayLike,
    station_md_m: ArrayLike,
    inclination_deg: ArrayLike,
    azimuth_deg: ArrayLike,
    *,
    reference_tvd_m: float,
    max_gap_m: float | None = None,
) -> NDArray[np.float64]:
    """Evaluate minimum-curvature TVD down from the known first-station TVD.

    Target depths retain their original order. Missing depths and depths outside
    the connected interval from the first station have no TVD solution.
    """
    target_md = _series(target_md_m)
    station_md = _series(station_md_m)
    inclinations = _series(inclination_deg)
    azimuths = _series(azimuth_deg)
    if (
        station_md.size < 2
        or station_md.shape != inclinations.shape
        or station_md.shape != azimuths.shape
    ):
        raise ValueError("Требуются минимум две полные станции инклинометрии")
    if not np.all(np.isfinite(station_md)) or np.any(station_md[1:] <= station_md[:-1]):
        raise ValueError("MD станций должна быть конечной и строго возрастающей")
    if not np.all(np.isfinite(inclinations) & (inclinations >= 0.0) & (inclinations <= 180.0)):
        raise ValueError("Зенитный угол станции должен быть от 0 до 180 градусов")
    if not np.all(np.isfinite(azimuths) & (azimuths >= 0.0) & (azimuths <= 360.0)):
        raise ValueError("Азимут станции должен быть от 0 до 360 градусов")
    if not np.isfinite(reference_tvd_m):
        raise ValueError("TVD первой станции должна быть конечной")
    if max_gap_m is not None and (not np.isfinite(max_gap_m) or max_gap_m <= 0.0):
        raise ValueError("Максимальный интервал между станциями должен быть конечным и больше нуля")

    with np.errstate(over="ignore"):
        lengths = np.diff(station_md)
    if not np.all(np.isfinite(lengths)):
        raise ValueError("Интервал между станциями выходит за допустимый числовой диапазон")
    if max_gap_m is not None:
        too_long = (lengths > max_gap_m) & ~np.isclose(lengths, max_gap_m, rtol=1e-9, atol=0.0)
        first_gap = np.flatnonzero(too_long)
        if first_gap.size:
            lengths = lengths[: int(first_gap[0])]

    tvd = np.full(target_md.shape, np.nan, dtype=np.float64)
    at_start = np.isclose(target_md, station_md[0], rtol=0.0, atol=_ENDPOINT_TOLERANCE_M)
    if not lengths.size:
        tvd[at_start] = reference_tvd_m
        return tvd

    usable_stations = slice(None, lengths.size + 1)
    station_md = station_md[usable_stations]
    inclination = np.deg2rad(inclinations[usable_stations])
    azimuth = np.deg2rad(azimuths[usable_stations] % 360.0)
    sin_inclination = np.where(inclination == np.pi, 0.0, np.sin(inclination))
    cos_inclination = np.where(inclination == np.pi / 2.0, 0.0, np.cos(inclination))
    tangents = np.column_stack(
        (sin_inclination * np.cos(azimuth), sin_inclination * np.sin(azimuth), cos_inclination)
    )
    starts, ends = tangents[:-1], tangents[1:]
    cross = np.cross(starts, ends)
    sin_dogleg = np.linalg.norm(cross, axis=1)
    dogleg = np.arctan2(sin_dogleg, np.einsum("ij,ij->i", starts, ends))
    if np.any(dogleg >= np.pi - 1e-8):
        raise ValueError("Почти противоположные направления станций не задают однозначную дугу")

    # The perpendicular component of each starting tangent within its arc plane.
    normal = np.divide(
        cross, sin_dogleg[:, None], out=np.zeros_like(cross), where=sin_dogleg[:, None] > 0.0
    )
    start_z = starts[:, 2]
    arc_z = normal[:, 0] * starts[:, 1] - normal[:, 1] * starts[:, 0]
    at_end = np.isclose(target_md, station_md[-1], rtol=0.0, atol=_ENDPOINT_TOLERANCE_M)
    covered = (
        np.isfinite(target_md)
        & ((target_md >= station_md[0]) | at_start)
        & ((target_md <= station_md[-1]) | at_end)
    )
    targets = np.clip(target_md[covered], station_md[0], station_md[-1])
    segments = np.minimum(np.searchsorted(station_md, targets, side="right") - 1, lengths.size - 1)
    position = (targets - station_md[segments]) / lengths[segments]
    station_tvd = np.empty(station_md.size, dtype=np.float64)
    station_tvd[0] = reference_tvd_m
    with np.errstate(over="ignore", invalid="ignore"):
        offsets = _vertical_offset(lengths, start_z, arc_z, dogleg, 1.0)
        station_tvd[1:] = reference_tvd_m + np.cumsum(offsets)
        tvd[covered] = station_tvd[segments] + _vertical_offset(
            lengths[segments], start_z[segments], arc_z[segments], dogleg[segments], position
        )
    if not np.all(np.isfinite(station_tvd)) or not np.all(np.isfinite(tvd[covered])):
        raise ValueError("Профиль TVD выходит за допустимый числовой диапазон")
    return tvd
