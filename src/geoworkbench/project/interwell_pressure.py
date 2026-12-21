"""Read-only comparison of dated pressure stations on a common subsea datum."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from math import hypot, isfinite, sqrt
from numbers import Real
from pathlib import Path

from geoworkbench.calculations.geomechanics import (
    _GRAVITY_M_S2,
    _PASCALS_PER_MPA,
    calculate_hydrostatic_pressure,
)
from geoworkbench.project.pressure_observations import (
    PressureObservation,
    PressureObservationError,
    _nonnegative,
    _text,
    _to_mpa,
    load_pressure_observations,
)


@dataclass(frozen=True, slots=True)
class WellPressure:
    well: str
    observation: PressureObservation

    def __post_init__(self) -> None:
        object.__setattr__(self, "well", _text(self.well, "well"))
        point = self.observation
        if not isinstance(point, PressureObservation):
            raise PressureObservationError("Укажите замер давления")
        if point.quality != "accepted" or point.basis != "absolute":
            raise PressureObservationError("Нужны принятые замеры абсолютного давления")
        if self.pressure_mpa <= 0:
            raise PressureObservationError("Абсолютное давление должно быть положительным")
        if point.datum.casefold() != "msl":
            raise PressureObservationError(
                "Приведите обе глубины к TVDSS от MSL, вниз положительно"
            )
        if not point.reservoir_state or not point.test_group:
            raise PressureObservationError("Укажите состояние залежи и группу испытаний")

    @property
    def pressure_mpa(self) -> float:
        return _to_mpa(self.observation.pressure, self.observation.unit)


def load_well_pressures(well: str, filename: Path | str) -> tuple[WellPressure, ...]:
    return tuple(WellPressure(well, row) for row in load_pressure_observations(Path(filename)))


def load_single_well_pressure(well: str, filename: Path | str) -> WellPressure:
    rows = load_well_pressures(well, filename)
    if len(rows) != 1:
        raise PressureObservationError(
            "Для каждой из сравниваемых скважин укажите ровно один замер"
        )
    return rows[0]


@dataclass(frozen=True, slots=True)
class InterwellPressureComparison:
    date_offset_days: int
    common_tvdss_m: float
    reference_at_depth_mpa: float
    control_at_depth_mpa: float
    phase_confirmed: bool
    temporal_change_mpa: float | None

    @property
    def difference_mpa(self) -> float:
        return self.control_at_depth_mpa - self.reference_at_depth_mpa

    @property
    def residual_mpa(self) -> float | None:
        if self.temporal_change_mpa is None:
            return None
        return self.difference_mpa - self.temporal_change_mpa


def _temporal_change(
    reference: WellPressure,
    control: WellPressure,
    monitor: tuple[WellPressure, ...],
    depth: float,
) -> float:
    if len(monitor) != 2 or monitor[0].well.casefold() != monitor[1].well.casefold():
        raise PressureObservationError("Нужны два замера одной скважины наблюдения")
    pair = (reference, control)
    if monitor[0].well.casefold() in {station.well.casefold() for station in pair}:
        raise PressureObservationError("Скважина наблюдения должна быть независимой")
    stations = {station.observation.date: station for station in monitor}
    if len(stations) != 2 or set(stations) != {station.observation.date for station in pair}:
        raise PressureObservationError("Нужны замеры наблюдения на обе даты без экстраполяции")
    for station in pair:
        point = station.observation
        history = stations[point.date].observation
        if history.role != "unspecified":
            raise PressureObservationError(
                "Замеры наблюдения не должны участвовать в калибровке и контроле"
            )
        if history.tvd_m != depth or (
            (history.reservoir_state or "").casefold() != (point.reservoir_state or "").casefold()
        ):
            raise PressureObservationError(
                "Проверьте глубину и состояние залежи на дату наблюдения"
            )
        if any(
            history.source.casefold() == other.observation.source.casefold()
            or history.test_group.casefold() == other.observation.test_group.casefold()
            for other in pair
        ):
            raise PressureObservationError("История давления повторяет источник или группу сверки")
    return (
        stations[control.observation.date].pressure_mpa
        - stations[reference.observation.date].pressure_mpa
    )


def compare_interwell_pressure(
    reference: WellPressure,
    control: WellPressure,
    *,
    fluid_density_kg_m3: float,
    monitor: tuple[WellPressure, ...] | None = None,
) -> InterwellPressureComparison:
    """Compare control minus reference. Never infer depletion from the tested pair."""
    first, second = reference.observation, control.observation
    if first.role != "calibration" or second.role != "evaluation":
        raise PressureObservationError(
            "Назначьте роли calibration для опоры и evaluation для контроля"
        )
    if (
        reference.well.casefold() == control.well.casefold()
        or first.test_group.casefold() == second.test_group.casefold()
        or first.source.casefold() == second.source.casefold()
    ):
        raise PressureObservationError("Для сверки нужны разные скважины, группы и источники")
    # A mixed DST can only provide a descriptive contrast. It must never yield a residual.
    phase_confirmed = second.phase != "unknown"
    if first.phase == "unknown" or (not phase_confirmed and monitor is not None):
        raise PressureObservationError("Для временной поправки нужно подтвердить фазу обеих точек")
    for station in (control, *(monitor or ())):
        point = station.observation
        if point.formation.casefold() != first.formation.casefold() or (
            phase_confirmed and point.phase != first.phase
        ):
            raise PressureObservationError("Пласт и фаза должны совпадать для всех замеров")

    # The profile supports downward projection only. Keep the deeper station unchanged.
    depth = max(first.tvd_m, second.tvd_m)
    density = _nonnegative(fluid_density_kg_m3, "fluid_density_kg_m3")
    pressures = [
        float(
            calculate_hydrostatic_pressure(
                [depth],
                fluid_density_kg_m3=density,
                reference_tvd_m=station.observation.tvd_m,
                reference_pressure_mpa=station.pressure_mpa,
            )[0]
        )
        for station in (reference, control)
    ]
    if not all(isfinite(value) for value in pressures):
        raise PressureObservationError("Не удалось привести давления к общей глубине")
    offset = (date.fromisoformat(second.date) - date.fromisoformat(first.date)).days
    change = None if monitor is None else _temporal_change(reference, control, monitor, depth)
    if change is not None and (not isfinite(pressures[0] + change) or pressures[0] + change <= 0):
        raise PressureObservationError("Временная поправка даёт недопустимое абсолютное давление")
    return InterwellPressureComparison(
        offset, depth, pressures[0], pressures[1], phase_confirmed, change
    )


@dataclass(frozen=True, slots=True)
class InterwellPressureUncertainty:
    comparison: InterwellPressureComparison
    model_std_mpa: float
    residual_std_mpa: float


def _monitor_components_mpa(
    start_kpa: float, end_kpa: float, correlation: float
) -> tuple[float, float]:
    if correlation == 0:
        return start_kpa / 1000.0, end_kpa / 1000.0
    # Rotate the covariance into sum/difference components. Subtract in kPa
    # before scaling for close readings, but scale before adding to avoid overflow.
    difference = (start_kpa - end_kpa) / 1000.0
    total = start_kpa / 1000.0 + end_kpa / 1000.0
    return (
        difference * sqrt((1.0 + correlation) / 2.0),
        total * sqrt((1.0 - correlation) / 2.0),
    )


def estimate_interwell_uncertainty(
    reference: WellPressure,
    control: WellPressure,
    *,
    fluid_density_kg_m3: float,
    pressure_std_kpa: float,
    depth_std_m: float,
    density_std_kg_m3: float,
    monitor: tuple[WellPressure, ...] | None = None,
    control_std_kpa: float | None = None,
    monitor_start_std_kpa: float | None = None,
    monitor_end_std_kpa: float | None = None,
    monitor_correlation: float = 0.0,
) -> InterwellPressureUncertainty:
    """Propagate input standard uncertainties to first order (k=1).

    Without a monitor these describe only depth transfer and the observed contrast.
    The reference pressure uncertainty is the default for each omitted reading.
    Only the two monitor errors may be correlated, on a shared fixed datum.
    """
    comparison = compare_interwell_pressure(
        reference, control, fluid_density_kg_m3=fluid_density_kg_m3, monitor=monitor
    )
    reference_kpa = _nonnegative(pressure_std_kpa, "pressure_std_kpa")
    control_kpa = reference_kpa if control_std_kpa is None else _nonnegative(
        control_std_kpa, "control_std_kpa"
    )
    depth_std = _nonnegative(depth_std_m, "depth_std_m")
    density_std = _nonnegative(density_std_kg_m3, "density_std_kg_m3")
    if (
        isinstance(monitor_correlation, bool)
        or not isinstance(monitor_correlation, Real)
        or not -1 <= monitor_correlation <= 1
    ):
        raise PressureObservationError("Поле monitor_correlation должно быть числом от −1 до 1")
    monitor_terms = (0.0, 0.0)
    if monitor is not None:
        start = reference_kpa if monitor_start_std_kpa is None else _nonnegative(
            monitor_start_std_kpa, "monitor_start_std_kpa"
        )
        end = reference_kpa if monitor_end_std_kpa is None else _nonnegative(
            monitor_end_std_kpa, "monitor_end_std_kpa"
        )
        monitor_terms = _monitor_components_mpa(start, end, float(monitor_correlation))
    elif (
        monitor_start_std_kpa is not None
        or monitor_end_std_kpa is not None
        or monitor_correlation != 0
    ):
        raise PressureObservationError("Для этих параметров нужны два замера скважины наблюдения")

    # The common datum cancels in the contrast. Only the difference in TVDSS
    # multiplies the uncertainty of the one shared density.
    gravity_factor = _GRAVITY_M_S2 / _PASCALS_PER_MPA
    depth_delta = control.observation.tvd_m - reference.observation.tvd_m
    from_density = gravity_factor * depth_delta * density_std
    from_depth = gravity_factor * float(fluid_density_kg_m3) * depth_std
    model_std = hypot(reference_kpa / 1000.0, from_density, from_depth, from_depth, *monitor_terms)
    residual_std = hypot(model_std, control_kpa / 1000.0)
    if not isfinite(residual_std) or model_std <= 0:
        raise PressureObservationError(
            "Суммарная неопределённость должна быть конечной и больше нуля"
        )
    return InterwellPressureUncertainty(comparison, model_std, residual_std)
