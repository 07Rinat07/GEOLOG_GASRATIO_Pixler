from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

import numpy as np
from numpy.typing import NDArray


Array = NDArray[np.float64]
DepthSpan = tuple[float, float]


class NctQualityCode(IntEnum):
    CALIBRATION = 1
    WITHIN_FIT_DEPTH_RANGE = 2
    EXTRAPOLATED = 3
    EXCLUDED = 4
    MISSING_DEXPC = 5


@dataclass(frozen=True, slots=True)
class NormalCompactionConfig:
    calibration_top: float
    calibration_bottom: float
    minimum_points: int = 3
    require_positive_slope: bool = True
    additional_calibration_intervals: tuple[DepthSpan, ...] = ()
    exclusion_intervals: tuple[DepthSpan, ...] = ()

    def __post_init__(self) -> None:
        for top, bottom in (*self.calibration_intervals, *self.exclusion_intervals):
            if not np.isfinite(top) or not np.isfinite(bottom):
                raise ValueError("Границы интервалов NCT должны быть конечными")
            if top >= bottom:
                raise ValueError("Верхняя граница интервала NCT должна быть меньше нижней")
        if self.minimum_points < 2:
            raise ValueError("Для калибровки NCT требуется минимум две точки")

    @property
    def calibration_intervals(self) -> tuple[DepthSpan, ...]:
        return (
            (self.calibration_top, self.calibration_bottom),
            *self.additional_calibration_intervals,
        )


@dataclass(frozen=True, slots=True)
class NormalCompactionResult:
    trend: Array
    deviation: Array
    calibration_mask: NDArray[np.bool_]
    slope: float
    intercept: float
    calibration_points: int
    rmse: float
    quality_codes: Array
    fit_depth_range: DepthSpan

    @property
    def extrapolated_points(self) -> int:
        return int(np.count_nonzero(self.quality_codes == NctQualityCode.EXTRAPOLATED))

    @property
    def excluded_points(self) -> int:
        return int(np.count_nonzero(self.quality_codes == NctQualityCode.EXCLUDED))


def _spans_mask(depth: Array, spans: tuple[DepthSpan, ...]) -> NDArray[np.bool_]:
    mask = np.zeros(depth.shape, dtype=np.bool_)
    for top, bottom in spans:
        mask |= (depth >= top) & (depth <= bottom)
    return mask


def calculate_normal_compaction_trend(
    depth: Array,
    corrected_d_exponent: Array,
    config: NormalCompactionConfig,
    *,
    eligible_mask: NDArray[np.bool_] | None = None,
    exclude_mask: NDArray[np.bool_] | None = None,
) -> NormalCompactionResult:
    """Fit a linear NCT only to explicitly selected, eligible calibration points."""

    depth_values = np.asarray(depth, dtype=np.float64)
    dc_values = np.asarray(corrected_d_exponent, dtype=np.float64)
    if depth_values.shape != dc_values.shape:
        raise ValueError("Глубина и DEXPC должны иметь одинаковую форму")
    if depth_values.ndim != 1:
        raise ValueError("Для NCT ожидаются одномерные кривые")

    valid_depth = np.isfinite(depth_values)
    valid_dc = np.isfinite(dc_values)
    excluded = _spans_mask(depth_values, config.exclusion_intervals)
    if exclude_mask is not None:
        exclusions = np.asarray(exclude_mask, dtype=np.bool_)
        if exclusions.shape != depth_values.shape:
            raise ValueError("Маска исключений должна совпадать с глубиной")
        excluded |= exclusions
    mask = (
        valid_depth & valid_dc & ~excluded & _spans_mask(depth_values, config.calibration_intervals)
    )
    if eligible_mask is not None:
        eligibility = np.asarray(eligible_mask, dtype=np.bool_)
        if eligibility.shape != depth_values.shape:
            raise ValueError("Маска пригодных интервалов должна совпадать с глубиной")
        mask &= eligibility

    point_count = int(np.count_nonzero(mask))
    if point_count < config.minimum_points:
        raise ValueError(
            f"Недостаточно точек для NCT: {point_count}, требуется {config.minimum_points}"
        )
    calibration_depth = depth_values[mask]
    if np.unique(calibration_depth).size < 2:
        raise ValueError("Для NCT нужны как минимум две различные глубины")

    try:
        slope, intercept = np.polyfit(calibration_depth, dc_values[mask], deg=1)
    except np.linalg.LinAlgError as exc:
        raise ValueError("Не удалось построить тренд NCT") from exc
    if not np.isfinite(slope) or not np.isfinite(intercept):
        raise ValueError("Не удалось построить конечный тренд NCT")
    if config.require_positive_slope and slope <= 0.0:
        raise ValueError("NCT должен возрастать с глубиной на интервале калибровки")

    trend = np.full(depth_values.shape, np.nan, dtype=np.float64)
    trend[valid_depth] = slope * depth_values[valid_depth] + intercept
    deviation = np.full(depth_values.shape, np.nan, dtype=np.float64)
    valid_deviation = valid_depth & valid_dc & ~excluded
    deviation[valid_deviation] = dc_values[valid_deviation] - trend[valid_deviation]
    residuals = dc_values[mask] - trend[mask]
    rmse = float(np.sqrt(np.mean(np.square(residuals))))
    if not np.isfinite(rmse) or not np.all(np.isfinite(trend[valid_depth])):
        raise ValueError("Не удалось рассчитать конечные значения NCT")

    fit_top = float(np.min(calibration_depth))
    fit_bottom = float(np.max(calibration_depth))
    outside_fit = (depth_values < fit_top) | (depth_values > fit_bottom)
    quality = np.full(depth_values.shape, np.nan, dtype=np.float64)
    quality[valid_deviation] = NctQualityCode.WITHIN_FIT_DEPTH_RANGE
    quality[valid_deviation & outside_fit] = NctQualityCode.EXTRAPOLATED
    quality[valid_depth & ~valid_dc] = NctQualityCode.MISSING_DEXPC
    quality[valid_depth & excluded] = NctQualityCode.EXCLUDED
    quality[mask] = NctQualityCode.CALIBRATION

    return NormalCompactionResult(
        trend=trend,
        deviation=deviation,
        calibration_mask=mask,
        slope=float(slope),
        intercept=float(intercept),
        calibration_points=point_count,
        rmse=rmse,
        quality_codes=quality,
        fit_depth_range=(fit_top, fit_bottom),
    )
