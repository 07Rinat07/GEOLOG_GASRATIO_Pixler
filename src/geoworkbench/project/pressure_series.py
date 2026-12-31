"""Screen temporal pressure transfer at a single provider-reported reservoir datum."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from math import hypot, isfinite, sqrt
from pathlib import Path
from statistics import fmean, stdev

from geoworkbench.project.pressure_observations import (
    PressureObservationError,
    _nonnegative,
    _parse_number,
    _pressure_csv_rows,
    _text,
    _validate_date,
)

_COLUMNS = (
    "role", "well", "date", "reservoir", "reservoir_state", "tvdss_m", "pressure_abs_kpa", "source",
)


class HoldoutPeriodError(PressureObservationError):
    """The requested control period is invalid or has no matched readings."""


@dataclass(frozen=True, slots=True)
class PressureSeriesRow:
    date: str
    observed_kpa: float
    predicted_kpa: float
    change_kpa: float
    error_kpa: float
    within_limit: bool


@dataclass(frozen=True, slots=True)
class PressureMetrics:
    count: int
    bias_kpa: float
    mae_kpa: float
    rmse_kpa: float
    max_abs_kpa: float
    sample_std_kpa: float | None
    within_limit: int


@dataclass(frozen=True, slots=True)
class PressureResponse:
    start: str
    end: str
    monitor_delta_kpa: float
    control_delta_kpa: float
    direction: str


@dataclass(frozen=True, slots=True)
class ResponseScreen:
    monitor_limit_kpa: float
    control_limit_kpa: float
    intervals: tuple[PressureResponse, ...]


@dataclass(frozen=True, slots=True)
class PressureSeriesReport:
    reference_well: str
    monitor_well: str
    control_well: str
    reference_date: str
    reservoir: str
    tvdss_m: float
    tolerance_kpa: float
    rows: tuple[PressureSeriesRow, ...]
    unmatched: tuple[tuple[str, float], ...]
    corrected: PressureMetrics
    baseline: PressureMetrics
    holdout_from: str | None = None
    excluded_dates: tuple[str, ...] = ()
    response: ResponseScreen | None = None

    @property
    def missing_dates(self) -> tuple[str, ...]:
        return tuple(day for day, _ in self.unmatched)


@dataclass(frozen=True, slots=True)
class _Reading:
    state: str
    pressure: Decimal


def _identifier(row: dict[str, str], field: str) -> str:
    value = _text(row[field], field)
    if value.casefold() in {"unknown", "unspecified", "n/a", "null", "nan", "-", "—"}:
        raise PressureObservationError(f"Укажите подтверждённое значение поля {field}")
    return value


def _metrics(errors: list[float], limit: float) -> PressureMetrics:
    try:
        rms = hypot(*errors) / sqrt(len(errors))
        bias = fmean(errors)
        mae = fmean(map(abs, errors))
        spread = stdev(errors) if len(errors) > 1 else None
    except OverflowError as exc:
        raise PressureObservationError("Слишком большие значения давления") from exc
    if not all(isfinite(x) for x in (rms, bias, mae, spread or 0.0)):
        raise PressureObservationError("Невозможно вычислить показатели точности")
    return PressureMetrics(
        len(errors), bias, mae, rms, max(map(abs, errors)), spread,
        sum(abs(error) <= limit for error in errors),
    )


def _read_series(
    path: Path,
) -> tuple[dict[str, str], str, float, dict[str, dict[str, _Reading]]]:
    wells: dict[str, str] = {}
    series: dict[str, dict[str, _Reading]] = defaultdict(dict)
    sources: set[str] = set()
    reservoir = ""
    depth = 0.0
    for line, row in _pressure_csv_rows(path, _COLUMNS):
        try:
            role = _text(row["role"], "role").casefold()
            if role not in {"reference", "monitor", "control"}:
                raise PressureObservationError("Допустимы роли reference, monitor, control")
            well = _identifier(row, "well")
            if wells.setdefault(role, well).casefold() != well.casefold():
                raise PressureObservationError("Для каждой роли нужна одна скважина")
            source = _identifier(row, "source").casefold()
            if source in sources:
                raise PressureObservationError("Повторяется идентификатор исходного замера")
            sources.add(source)
            day = _text(row["date"], "date")
            _validate_date(day)
            if day in series[role]:
                raise PressureObservationError("Повторная дата в одной скважине")
            field = _identifier(row, "reservoir")
            level = _parse_number(row["tvdss_m"], "tvdss_m")
            if not reservoir:
                reservoir, depth = field, level
            if field.casefold() != reservoir.casefold() or depth != level:
                raise PressureObservationError("Нужны одна залежь и общая отметка TVDSS")
            state = _identifier(row, "reservoir_state").casefold()
            if _parse_number(row["pressure_abs_kpa"], "pressure_abs_kpa") <= 0:
                raise PressureObservationError("Абсолютное давление должно быть положительным")
            series[role][day] = _Reading(state, Decimal(row["pressure_abs_kpa"].strip()))
        except PressureObservationError as exc:
            raise PressureObservationError(f"Строка {line}. {exc}") from exc
    if len(series["reference"]) != 1 or not series["monitor"] or not series["control"]:
        raise PressureObservationError("Нужны одна опора, наблюдения и контроль")
    if len({name.casefold() for name in wells.values()}) != 3:
        raise PressureObservationError("Для сверки нужны три разные скважины")
    return wells, reservoir, depth, series


def _screen_response(
    series: dict[str, dict[str, _Reading]],
    days: list[str],
    limits: tuple[float, float],
) -> ResponseScreen:
    if not isinstance(limits, tuple) or len(limits) != 2:
        raise PressureObservationError("Укажите два предела погрешности приборов")
    b, c = (_nonnegative(value, "response_limits_kpa") for value in limits)
    if not b or not c:
        raise PressureObservationError("Пределы погрешности должны быть положительными")
    # Both endpoints can err in opposite directions. A bound touching zero
    # leaves the sign unresolved, even if the nominal changes agree.
    thresholds = (2 * Decimal(str(b)), 2 * Decimal(str(c)))
    monitor, control = series["monitor"], series["control"]
    intervals = []
    for start, end in zip(days, days[1:]):
        if start not in monitor or end not in monitor:
            continue
        db = monitor[end].pressure - monitor[start].pressure
        dc = control[end].pressure - control[start].pressure
        if abs(db) <= thresholds[0] or abs(dc) <= thresholds[1]:
            direction = "unresolved"
        elif (db > 0) == (dc > 0):
            direction = "same"
        else:
            direction = "opposite"
        intervals.append(PressureResponse(start, end, float(db), float(dc), direction))
    return ResponseScreen(b, c, tuple(intervals))


def evaluate_pressure_series(
    path: Path, *, tolerance_kpa: float, holdout_from: str | None = None,
    response_limits_kpa: tuple[float, float] | None = None,
) -> PressureSeriesReport:
    """Compare a held-out well with a fixed anchor, with and without monitor changes.

    Only already reduced pressures are accepted. No depth, phase or well-test
    interpretation is inferred from the provider's reservoir pressure series.
    The optional inclusive holdout boundary filters controls, never the anchor
    or monitor. Validate the entire input even when scoring only later dates.
    """
    limit = _nonnegative(tolerance_kpa, "tolerance_kpa")
    if limit == 0:
        raise PressureObservationError("Укажите положительный допуск в кПа")
    if holdout_from is not None:
        try:
            holdout_from = _text(holdout_from, "holdout_from")
            _validate_date(holdout_from)
        except PressureObservationError as exc:
            raise HoldoutPeriodError("Укажите дату начала проверки в формате YYYY-MM-DD") from exc
    wells, reservoir, depth, series = _read_series(path)
    (start, anchor), = series["reference"].items()
    if holdout_from is not None and holdout_from <= start:
        raise HoldoutPeriodError("Начало проверки должно быть позже даты опоры")
    monitor = series["monitor"]
    if start not in monitor or monitor[start].state != anchor.state:
        raise PressureObservationError("Нужна точка наблюдения в состоянии залежи на дату опоры")
    rows: list[PressureSeriesRow] = []
    unmatched: list[tuple[str, float]] = []
    excluded: list[str] = []
    baseline: list[float] = []
    control_days = sorted(series["control"])
    for day in control_days:
        control = series["control"][day]
        if day <= start:
            raise PressureObservationError("Контрольные даты должны быть позже опоры")
        if day in monitor and monitor[day].state != control.state:
            raise PressureObservationError(f"Разные состояния залежи на {day}")
        if holdout_from is not None and day < holdout_from:
            excluded.append(day)
            continue
        if day not in monitor:
            unmatched.append((day, float(control.pressure)))
            continue
        # Subtract in decimal kPa before converting to float for statistics. This
        # keeps an exact decimal boundary from flipping due to cancellation.
        change = monitor[day].pressure - monitor[start].pressure
        prediction = anchor.pressure + change
        predicted_kpa = float(prediction)
        if predicted_kpa <= 0 or not isfinite(predicted_kpa):
            raise PressureObservationError(f"Недопустимое расчётное давление на {day}")
        error = float(control.pressure - prediction)
        rows.append(PressureSeriesRow(
            day, float(control.pressure), predicted_kpa, float(change),
            error, abs(error) <= limit,
        ))
        baseline.append(float(control.pressure - anchor.pressure))
    if not rows:
        if holdout_from is not None:
            raise HoldoutPeriodError(f"Нет совпадающих дат контроля с {holdout_from}")
        raise PressureObservationError("Нет наблюдений на даты контроля")
    return PressureSeriesReport(
        wells["reference"], wells["monitor"], wells["control"], start,
        reservoir, depth, limit, tuple(rows), tuple(unmatched),
        _metrics([row.error_kpa for row in rows], limit), _metrics(baseline, limit),
        holdout_from, tuple(excluded),
        _screen_response(series, control_days[len(excluded):], response_limits_kpa)
        if response_limits_kpa is not None else None,
    )
