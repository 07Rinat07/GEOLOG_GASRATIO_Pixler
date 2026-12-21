"""Single-compartment gas material balance at one pressure datum (screening only)."""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite

from geoworkbench.project.pressure_observations import PressureObservationError, _nonnegative


@dataclass(frozen=True, slots=True)
class GasDepletion:
    pressure_mpa: float
    drawdown_mpa: float
    pressure_bounds_mpa: tuple[float, float] | None
    control_minus_model_mpa: float | None
    difference_bounds_mpa: tuple[float, float] | None
    implied_gas_million_m3: float | None


def _positive(value: float, name: str) -> float:
    number = _nonnegative(value, name)
    if number == 0:
        raise PressureObservationError(f"Поле {name} должно быть положительным")
    return number


def _bracket(axis: list[float], value: float) -> tuple[int, float]:
    if not axis[0] <= value <= axis[-1]:
        raise PressureObservationError("Давление за пределами таблицы PVT")
    i = max(1, bisect_left(axis, value))
    return i, (value - axis[i - 1]) / (axis[i] - axis[i - 1])


def calculate_gas_depletion(
    *,
    initial_pressure_mpa: float,
    gas_million_m3: float,
    produced_million_m3: float,
    pvt: Sequence[tuple[float, float]],
    control_pressure_mpa: float | None = None,
    initial_error_kpa: float | None = None,
    control_error_kpa: float | None = None,
) -> GasDepletion:
    """Estimate absolute gas pressure without influx at fixed temperature and pore volume.

    Use one ascending (MPa absolute, Z) isotherm and volumes at identical standard
    conditions. Gauge limits are absolute bounds, not standard uncertainties.
    A control may diagnose the implied connected volume but never fits the prediction.
    """
    initial = _positive(initial_pressure_mpa, "initial_pressure_mpa")
    gas = _positive(gas_million_m3, "gas_million_m3")
    produced = _nonnegative(produced_million_m3, "produced_million_m3")
    if produced >= gas:
        raise PressureObservationError("Накопленная добыча должна быть меньше объёма газа")
    if not isinstance(pvt, Sequence) or not 2 <= len(pvt) <= 500:
        raise PressureObservationError("Нужны от 2 до 500 пар давления и Z")
    pressures: list[float] = []
    z: list[float] = []
    reduced: list[float] = []
    for row in pvt:
        if not isinstance(row, (tuple, list)) or len(row) != 2:
            raise PressureObservationError("Нужны пары давления и Z")
        p = _positive(row[0], "P")
        factor = _positive(row[1], "Z")
        ratio = _positive(p / factor, "P/Z")
        if pressures and (p <= pressures[-1] or ratio <= reduced[-1]):
            raise PressureObservationError("Давление и P/Z должны строго возрастать")
        pressures.append(p)
        z.append(factor)
        reduced.append(ratio)

    def p_over_z(pressure: float) -> float:
        i, t = _bracket(pressures, pressure)
        factor = _positive((1 - t) * z[i - 1] + t * z[i], "Z")
        return _positive(pressure / factor, "P/Z")

    def predict(start: float) -> float:
        origin = p_over_z(start)
        if produced == 0:
            return start
        target = origin * ((gas - produced) / gas)
        i, t = _bracket(reduced, target)
        # Invert P / Z(P) with piecewise linear Z(P). Linear interpolation
        # of pressure against P/Z would solve a different material balance.
        denominator = _positive((1 - t) * z[i] + t * z[i - 1], "Z")
        weight = t * z[i - 1] / denominator
        pressure = (1 - weight) * pressures[i - 1] + weight * pressures[i]
        if not 0 < pressure <= start:
            raise PressureObservationError("Проверьте масштаб давления и объёмов")
        return pressure

    prediction = predict(initial)
    bounds = None
    if initial_error_kpa is not None:
        error = _positive(initial_error_kpa, "initial_error_kpa") / 1000
        bounds = predict(initial - error), predict(initial + error)
        if not bounds[0] < prediction < bounds[1]:
            raise PressureObservationError("Проверьте предел погрешности опоры")

    difference = None
    difference_bounds = None
    implied = None
    if control_error_kpa is not None and (bounds is None or control_pressure_mpa is None):
        raise PressureObservationError("Нужны контроль и предел погрешности опоры")
    if control_pressure_mpa is not None:
        control = _positive(control_pressure_mpa, "control_pressure_mpa")
        difference = control - prediction
        if bounds is not None and control_error_kpa is not None:
            error = _positive(control_error_kpa, "control_error_kpa") / 1000
            if not 0 < control - error < control < control + error or not isfinite(control + error):
                raise PressureObservationError("Проверьте предел погрешности контроля")
            difference_bounds = control - error - bounds[1], control + error - bounds[0]
        if produced > 0 and pressures[0] <= control < initial:
            fraction = 1 - p_over_z(control) / p_over_z(initial)
            if fraction > 0:
                candidate = produced / fraction
                if isfinite(candidate) and candidate > produced:
                    implied = candidate
    return GasDepletion(
        prediction, initial - prediction, bounds, difference, difference_bounds, implied
    )
