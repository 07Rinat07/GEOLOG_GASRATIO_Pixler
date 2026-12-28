"""Exact-row point review for future presentation exports.

This is a read-only review of explicitly selected current source channels,
not a geological interpretation, petrophysical eligibility decision or
permission to export. Only one unambiguous actual depth row is accepted.
Nearest-row snapping, cross-dataset alignment and unit conversion are not
part of this contract.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from numbers import Real
from typing import Literal

import numpy as np

from geoworkbench.domain.models import CalculationState, CurveData, IndexType
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation_legacy import (
    HydrocarbonInterpretationReport,
)
from geoworkbench.services.interpretation_presentation_source import (
    PresentationMeasurementSource,
    PresentationSourceChanged,
    validate_presentation_measurement_source,
)


@dataclass(frozen=True, slots=True)
class PresentationPointCurveChoice:
    curve_key: str
    mnemonic: str
    unit: str


def _point_curve_choice(key: str, curve: CurveData, dataset_id: str) -> PresentationPointCurveChoice | None:
    meta = curve.metadata
    if (
        curve.state is not CalculationState.CURRENT
        or meta.source_dataset_id != dataset_id
        or not isinstance(meta.unit, str) or not meta.unit.strip()
        or not meta.curve_id.strip() or not meta.original_mnemonic.strip()
    ):
        return None
    return PresentationPointCurveChoice(key, meta.original_mnemonic, meta.unit)


def presentation_point_curve_choices(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    source: PresentationMeasurementSource,
) -> tuple[PresentationPointCurveChoice, ...]:
    """List only current same-dataset channels with verified units and identity."""
    validate_presentation_measurement_source(session, report, source)
    dataset = session.current_dataset
    if dataset is None:
        raise PresentationSourceChanged("Current dataset is missing")
    choices = []
    for key in source.curve_keys:
        curve = dataset.curves.get(key)
        if curve is None:
            raise PresentationSourceChanged("Point curve manifest changed")
        choice = _point_curve_choice(key, curve, dataset.dataset_id)
        if choice is not None:
            choices.append(choice)
    validate_presentation_measurement_source(session, report, source)
    return tuple(choices)


@dataclass(frozen=True, slots=True)
class PresentationPointValue:
    curve_key: str
    curve_id: str
    mnemonic: str
    unit: str
    source_dataset_id: str
    provenance: str
    version: int
    value: float | int | None


@dataclass(frozen=True, slots=True)
class PresentationPointReview:
    well_id: str
    dataset_id: str
    axis_id: str
    axis_type: IndexType
    depth_unit: str
    requested_depth: float
    actual_depth: float | None
    row_index: int | None
    status: Literal["exact_row", "no_exact_row", "ambiguous_depth"]
    values: tuple[PresentationPointValue, ...]


def _depth_number(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("Requested depth must be a finite real number")
    try:
        depth = float(value)
    except OverflowError as exc:
        raise ValueError("Requested depth must be a finite real number") from exc
    if not isfinite(depth) or depth != value:
        raise ValueError("Requested depth must be a finite representable number")
    return depth


def _exact_row(
    depths: np.ndarray, requested_depth: float,
) -> tuple[int | None, Literal["exact_row", "no_exact_row", "ambiguous_depth"]]:
    # Avoid NumPy's integer-to-float promotion matching distinct large integer
    # coordinates after rounding. Normal Dataset depth axes are float64.
    coordinate: float | int = requested_depth
    if depths.dtype.kind in "iu":
        if not requested_depth.is_integer():
            return None, "no_exact_row"
        coordinate = int(requested_depth)
    row: int | None = None
    for start in range(0, depths.size, 65_536):
        matches = np.flatnonzero(depths[start:start + 65_536] == coordinate)
        if matches.size > 1 or (matches.size == 1 and row is not None):
            return None, "ambiguous_depth"
        if matches.size == 1:
            row = start + int(matches[0])
    if row is None:
        return None, "no_exact_row"
    return row, "exact_row"


def _source_value(values: np.ndarray, row: int) -> float | int | None:
    value = values[row]
    if not np.isfinite(value):
        return None
    if values.dtype.kind in "iu":
        return int(value)
    number = float(value)
    if not isfinite(number) or number != value:
        raise ValueError("Source reading cannot be represented without precision loss")
    return number


def review_presentation_point_measurements(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    source: PresentationMeasurementSource,
    *,
    depth_axis_id: str,
    depth_unit: str,
    requested_depth: float,
    curve_keys: tuple[str, ...],
) -> PresentationPointReview:
    """Read one exact source row without inferring a value from adjacent rows.

    A missing depth or duplicated depth produces no readings. A non-finite
    reading on the exact row remains None; measured zero remains zero.
    Stale/non-current channels, unknown units and foreign-dataset channels
    require a separate verified source contract and are rejected here.
    """
    validate_presentation_measurement_source(session, report, source)
    depth = _depth_number(requested_depth)
    if depth_axis_id != source.depth.axis_id or depth_unit != source.depth.depth_unit:
        raise ValueError("Point review depth axis or unit does not match source")
    analysis = report.analysis_depth_interval
    if analysis is not None and not analysis.top_depth <= depth <= analysis.bottom_depth:
        raise ValueError("Requested point is outside report analysis interval")
    if (
        not isinstance(curve_keys, tuple)
        or any(not isinstance(key, str) or not key.strip() for key in curve_keys)
        or len(set(curve_keys)) != len(curve_keys)
    ):
        raise ValueError("Unique explicit point curve keys required")
    dataset = session.current_dataset
    if dataset is None:
        raise PresentationSourceChanged("Current dataset is missing")
    for key in curve_keys:
        curve = dataset.curves.get(key)
        if curve is None:
            raise ValueError(f"Selected point curve is unavailable: {key}")
        if _point_curve_choice(key, curve, dataset.dataset_id) is None:
            raise ValueError(f"Selected point curve requires verified source, unit and current state: {key}")
    depths = dataset.active_index.values
    row, status = _exact_row(depths, depth)
    readings: list[PresentationPointValue] = []
    if row is not None:
        for key in curve_keys:
            curve = dataset.curves[key]
            meta = curve.metadata
            # unit is validated above; also guard changes while reading.
            unit = meta.unit
            if not isinstance(unit, str) or not unit.strip():
                raise PresentationSourceChanged("Point curve unit changed")
            readings.append(PresentationPointValue(
                key, meta.curve_id, meta.original_mnemonic, unit,
                meta.source_dataset_id, meta.provenance, curve.version,
                _source_value(curve.values, row),
            ))
    result = PresentationPointReview(
        source.depth.well_id, source.depth.dataset_id, depth_axis_id,
        source.depth.axis_type, depth_unit, depth,
        float(depths[row]) if row is not None else None, row, status, tuple(readings),
    )
    validate_presentation_measurement_source(session, report, source)
    return result

_POINT_LABELS = {
    "ru": ("Точный отсчёт", "Нет точного отсчёта", "Неоднозначная глубина",
           "Запрошенные каналы (ключи)"),
    "kk": ("Нақты өлшем", "Нақты өлшем жоқ", "Тереңдік бірмәнді емес",
           "Сұралған арналар (кілттер)"),
    "en": ("Exact sample", "No exact sample", "Ambiguous depth", "Requested channels (keys)"),
}


def point_measurement_details(
    measurements: PresentationPointReview | None,
    requested_curve_keys: tuple[str, ...],
    language: str,
) -> tuple[str, ...]:
    """Use identical exact-source wording in the review and exported card."""
    if measurements is None:
        return ()
    exact, missing, ambiguous, requested = _POINT_LABELS[language]
    if measurements.status != "exact_row":
        status = missing if measurements.status == "no_exact_row" else ambiguous
        return status, f"{requested}: {', '.join(requested_curve_keys)}"
    lines = [f"{exact}: {measurements.actual_depth} {measurements.depth_unit}"]
    for value in measurements.values:
        label = value.mnemonic
        if value.curve_key != value.mnemonic:
            label += f" [{value.curve_key}]"
        lines.append(f"{label}: {value.value if value.value is not None else '—'} {value.unit}")
    return tuple(lines)
