from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from geoworkbench.domain.models import CurveData
from geoworkbench.services.curve_point_presentation import PRESSURE_OBSERVATION_PREFIX


def editable_source(curve: CurveData) -> bool:
    metadata = curve.metadata
    prefixes = ("calculation:", "custom-formula:", PRESSURE_OBSERVATION_PREFIX)
    provenance = (metadata.provenance or "").strip().casefold()
    return (
        provenance != "derived"
        and not provenance.startswith(prefixes)
        and not (metadata.description or "").strip().casefold().startswith(prefixes)
    )


@dataclass(frozen=True, slots=True)
class DrawPoint:
    depth: float
    value: float


def interpolate_drawn_curve(
    depth: NDArray[np.float64],
    points: list[DrawPoint],
) -> NDArray[np.float64]:
    if depth.ndim != 1:
        raise ValueError("Шкала глубины должна быть одномерной")
    if len(points) < 2:
        raise ValueError("Требуется минимум две точки")
    ordered = sorted(points, key=lambda point: point.depth)
    point_depth = np.asarray([point.depth for point in ordered], dtype=np.float64)
    point_values = np.asarray([point.value for point in ordered], dtype=np.float64)
    if not np.all(np.isfinite(point_depth)) or not np.all(np.isfinite(point_values)):
        raise ValueError("Точки редактирования должны содержать конечные числа")
    if np.any(np.diff(point_depth) <= 0):
        raise ValueError("Глубины точек должны быть уникальными")
    return np.interp(depth, point_depth, point_values)


def stroke_sample_indices(axis: NDArray[np.float64], top: float, bottom: float) -> NDArray[np.intp]:
    """Keep covered samples, or snap a short stroke inside one normal sample interval."""
    finite = np.isfinite(axis)
    covered = np.flatnonzero(finite & (axis >= top) & (axis <= bottom))
    if covered.size or not np.isfinite([top, bottom]).all() or top >= bottom:
        return covered

    # Only snap between adjacent rows, never beyond the log, across missing
    # depths, or into a large gap. Ambiguous branches must not be edited.
    crossing = np.flatnonzero(
        finite[:-1]
        & finite[1:]
        & (((axis[:-1] < top) & (axis[1:] > bottom)) | ((axis[:-1] > bottom) & (axis[1:] < top)))
    )
    if crossing.size != 1:
        return covered
    left = int(crossing[0])
    pair = axis[left : left + 2]
    steps = np.abs(np.diff(axis))
    valid_steps = steps[np.isfinite(steps) & (steps > 0)]
    if not valid_steps.size or steps[left] > 1.5 * np.median(valid_steps):
        return covered
    nearest = int(np.argmin(np.abs(pair - (top + bottom) / 2)))
    return np.array([left + nearest], dtype=np.intp)
