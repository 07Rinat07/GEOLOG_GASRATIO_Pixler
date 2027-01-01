from __future__ import annotations

from dataclasses import dataclass
import math
from numbers import Real

from geoworkbench.files.engineering import EngineeringCalculator

_GRAVITY_M_S2 = 9.80665
_PASCAL_PER_PSI = 6_894.757293168


@dataclass(frozen=True, slots=True)
class PipeGeometry:
    outer_diameter_mm: float
    inner_diameter_mm: float
    flow_area_mm2: float
    capacity_l_per_m: float
    metal_area_mm2: float
    mass_kg_per_m: float
    total_mass_kg: float


@dataclass(frozen=True, slots=True)
class HydrostaticResult:
    pressure_mpa: float
    pressure_psi: float
    gradient_kpa_per_m: float


@dataclass(frozen=True, slots=True)
class AnnularResult:
    volume_m3: float
    volume_l: float
    capacity_l_per_m: float


@dataclass(frozen=True, slots=True)
class FormationElevationResult:
    top_elevation_m: float
    bottom_elevation_m: float
    vertical_thickness_m: float


class PetroleumInputError(ValueError):
    def __init__(self, key: str, message: str) -> None:
        super().__init__(message)
        self.key = key


def _finite(value: object) -> float:
    if isinstance(value, Real) and not isinstance(value, bool):
        try:
            number = float(value)
        except OverflowError:
            pass
        else:
            if math.isfinite(number):
                return number
    raise PetroleumInputError("calc_range", "Требуется конечное число в допустимом диапазоне")


def _square(value: float) -> float:
    try:
        return _finite(value**2)
    except OverflowError as exc:
        raise PetroleumInputError("calc_range", "Квадрат диаметра вне допустимого диапазона") from exc


def parse_inches(value: str) -> float:
    """Parse decimal, mixed or unicode-fraction inch notation."""

    cleaned = value.strip().replace('"', "").replace("″", "")
    try:
        inches = _finite(EngineeringCalculator().evaluate(cleaned, inch_measurement=True))
    except (ValueError, ArithmeticError, TypeError) as exc:
        raise PetroleumInputError("calc_inches", "Проверьте диаметр в дюймах") from exc
    if inches <= 0:
        raise PetroleumInputError("calc_diameter", "Диаметр должен быть больше нуля")
    return inches


def pipe_geometry(
    outer_diameter_inches: str | float,
    wall_thickness_mm: float,
    length_m: float = 1.0,
    material_density_kg_m3: float = 7_850.0,
) -> PipeGeometry:
    wall_thickness_mm = _finite(wall_thickness_mm)
    length_m = _finite(length_m)
    material_density_kg_m3 = _finite(material_density_kg_m3)
    inches = (
        parse_inches(outer_diameter_inches)
        if isinstance(outer_diameter_inches, str)
        else _finite(outer_diameter_inches)
    )
    if inches <= 0:
        raise PetroleumInputError("calc_diameter", "Диаметр должен быть больше нуля")
    outer_mm = _finite(inches * 25.4)
    if wall_thickness_mm < 0:
        raise PetroleumInputError("calc_wall", "Толщина стенки не может быть отрицательной")
    if length_m < 0:
        raise PetroleumInputError("calc_length", "Длина не может быть отрицательной")
    if material_density_kg_m3 <= 0:
        raise PetroleumInputError("calc_material", "Плотность материала должна быть больше нуля")
    inner_mm = outer_mm - 2.0 * wall_thickness_mm
    if inner_mm < 0:
        raise PetroleumInputError("calc_radius", "Толщина стенки больше радиуса трубы")
    inner_squared = _square(inner_mm)
    flow_area = _finite(math.pi * inner_squared / 4.0)
    metal_area = _finite(math.pi * (_square(outer_mm) - inner_squared) / 4.0)
    capacity_l_per_m = flow_area / 1_000.0
    mass_kg_per_m = _finite(metal_area * 1e-6 * material_density_kg_m3)
    return PipeGeometry(
        outer_diameter_mm=outer_mm,
        inner_diameter_mm=inner_mm,
        flow_area_mm2=flow_area,
        capacity_l_per_m=capacity_l_per_m,
        metal_area_mm2=metal_area,
        mass_kg_per_m=mass_kg_per_m,
        total_mass_kg=_finite(mass_kg_per_m * length_m),
    )


def hydrostatic_pressure(mud_density_kg_m3: float, tvd_m: float) -> HydrostaticResult:
    mud_density_kg_m3 = _finite(mud_density_kg_m3)
    tvd_m = _finite(tvd_m)
    if mud_density_kg_m3 <= 0:
        raise PetroleumInputError("calc_mud", "Плотность раствора должна быть больше нуля")
    if tvd_m < 0:
        raise PetroleumInputError("calc_tvd", "TVD не может быть отрицательной")
    pressure_pa = _finite(mud_density_kg_m3 * _GRAVITY_M_S2 * tvd_m)
    return HydrostaticResult(
        pressure_mpa=pressure_pa / 1_000_000.0,
        pressure_psi=pressure_pa / _PASCAL_PER_PSI,
        gradient_kpa_per_m=mud_density_kg_m3 * _GRAVITY_M_S2 / 1_000.0,
    )


def equivalent_circulating_density(
    mud_density_kg_m3: float,
    annular_pressure_loss_mpa: float,
    tvd_m: float,
) -> float:
    mud_density_kg_m3 = _finite(mud_density_kg_m3)
    annular_pressure_loss_mpa = _finite(annular_pressure_loss_mpa)
    tvd_m = _finite(tvd_m)
    if mud_density_kg_m3 <= 0:
        raise PetroleumInputError("calc_mud", "Плотность раствора должна быть больше нуля")
    if annular_pressure_loss_mpa < 0:
        raise PetroleumInputError("calc_loss", "Потери давления не могут быть отрицательными")
    if tvd_m <= 0:
        raise PetroleumInputError("calc_ecd", "Для ECD укажите TVD больше нуля")
    additional_density = annular_pressure_loss_mpa * 1_000_000.0 / _finite(_GRAVITY_M_S2 * tvd_m)
    return _finite(mud_density_kg_m3 + additional_density)


def annular_volume(
    hole_diameter_mm: float,
    pipe_outer_diameter_mm: float,
    interval_length_m: float,
) -> AnnularResult:
    hole_diameter_mm = _finite(hole_diameter_mm)
    pipe_outer_diameter_mm = _finite(pipe_outer_diameter_mm)
    interval_length_m = _finite(interval_length_m)
    if hole_diameter_mm <= 0 or pipe_outer_diameter_mm < 0:
        raise PetroleumInputError("calc_diameters", "Диаметры должны быть положительными")
    if pipe_outer_diameter_mm >= hole_diameter_mm:
        raise PetroleumInputError("calc_clearance", "Диаметр трубы должен быть меньше диаметра ствола")
    if interval_length_m < 0:
        raise PetroleumInputError("calc_interval", "Длина интервала не может быть отрицательной")
    area_mm2 = _finite(math.pi * (_square(hole_diameter_mm) - _square(pipe_outer_diameter_mm)) / 4.0)
    capacity_l_per_m = area_mm2 / 1_000.0
    volume_l = _finite(capacity_l_per_m * interval_length_m)
    return AnnularResult(
        volume_m3=volume_l / 1_000.0,
        volume_l=volume_l,
        capacity_l_per_m=capacity_l_per_m,
    )


def circulation_time_minutes(volume_m3: float, flow_l_s: float) -> float:
    volume_m3 = _finite(volume_m3)
    flow_l_s = _finite(flow_l_s)
    if volume_m3 < 0:
        raise PetroleumInputError("calc_volume", "Объём не может быть отрицательным")
    if flow_l_s <= 0:
        raise PetroleumInputError("calc_flow", "Расход должен быть больше нуля")
    return _finite(volume_m3 * 1_000.0 / flow_l_s / 60.0)


def mixed_fluid_density(
    first_volume_m3: float,
    first_density_kg_m3: float,
    second_volume_m3: float,
    second_density_kg_m3: float,
) -> float:
    first_volume_m3 = _finite(first_volume_m3)
    first_density_kg_m3 = _finite(first_density_kg_m3)
    second_volume_m3 = _finite(second_volume_m3)
    second_density_kg_m3 = _finite(second_density_kg_m3)
    values = (first_volume_m3, first_density_kg_m3, second_volume_m3, second_density_kg_m3)
    if any(value < 0 for value in values):
        raise PetroleumInputError("calc_mix", "Объёмы и плотности не могут быть отрицательными")
    total_volume = _finite(first_volume_m3 + second_volume_m3)
    if total_volume <= 0:
        raise PetroleumInputError("calc_total", "Суммарный объём должен быть больше нуля")
    weighted_sum = _finite(
        first_volume_m3 * first_density_kg_m3
        + second_volume_m3 * second_density_kg_m3
    )
    return _finite(weighted_sum / total_volume)


def formation_elevations(
    depth_reference_elevation_m: float,
    top_tvd_m: float,
    bottom_tvd_m: float,
) -> FormationElevationResult:
    depth_reference_elevation_m = _finite(depth_reference_elevation_m)
    top_tvd_m = _finite(top_tvd_m)
    bottom_tvd_m = _finite(bottom_tvd_m)
    if top_tvd_m < 0 or bottom_tvd_m < 0:
        raise PetroleumInputError("calc_tvd", "TVD не может быть отрицательной")
    if bottom_tvd_m < top_tvd_m:
        raise PetroleumInputError("calc_order", "Подошва должна быть глубже кровли")
    return FormationElevationResult(
        top_elevation_m=_finite(depth_reference_elevation_m - top_tvd_m),
        bottom_elevation_m=_finite(depth_reference_elevation_m - bottom_tvd_m),
        vertical_thickness_m=bottom_tvd_m - top_tvd_m,
    )
