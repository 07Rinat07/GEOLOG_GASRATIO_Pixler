from __future__ import annotations

import csv
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from io import StringIO
from math import isclose, isfinite
from numbers import Real
from pathlib import Path
import re

import numpy as np
from numpy.typing import NDArray

from geoworkbench.services.uom_dictionary import QuantityClass, default_uom_dictionary


_MAX_FILE_BYTES = 4 * 1024 * 1024
_MAX_OBSERVATIONS = 5_000
_MAX_TEXT_LENGTH = 512
_COLUMNS = (
    "tvd_m",
    "datum",
    "pressure",
    "unit",
    "method",
    "date",
    "formation",
    "phase",
    "quality",
    "source",
    "basis",
)
_OPTIONAL_COLUMNS = ("role", "test_group", "reservoir_state")
_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_ROUNDING_TOLERANCE_M = 1e-9


class PressureObservationError(ValueError):
    """Pressure measurements cannot be parsed or tied to the confirmed TVD axis."""


def _text(value: str, field: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise PressureObservationError(f"Поле {field} должно быть текстом")
    cleaned = value.strip()
    if allow_empty and not cleaned:
        return ""
    if not cleaned or len(cleaned) > _MAX_TEXT_LENGTH or not cleaned.isprintable():
        raise PressureObservationError(f"Некорректное текстовое поле {field}")
    return cleaned


def _nonnegative(value: float, field: str) -> float:
    message = f"Поле {field} должно быть конечным неотрицательным числом"
    if isinstance(value, bool) or not isinstance(value, Real):
        raise PressureObservationError(message)
    try:
        number = float(value)
    except OverflowError as exc:
        raise PressureObservationError(message) from exc
    if not isfinite(number) or number < 0:
        raise PressureObservationError(message)
    return number


def _parse_number(value: str, field: str) -> float:
    cleaned = value.strip()
    if len(cleaned) > 64 or _DECIMAL.fullmatch(cleaned) is None:
        raise PressureObservationError(f"Некорректное число в поле {field}")
    return _nonnegative(float(cleaned), field)


def _to_mpa(pressure: float, unit: str) -> float:
    conversion = default_uom_dictionary().conversion(unit, "MPa")
    if conversion is None or conversion.quantity_class is not QuantityClass.PRESSURE:
        raise PressureObservationError("Поле unit должно содержать единицу давления")
    return _nonnegative(conversion.convert_scalar(pressure), "pressure")


def _validate_date(value: str) -> None:
    if _ISO_DATE.fullmatch(value) is None:
        raise PressureObservationError("Дата замера должна иметь формат YYYY-MM-DD")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise PressureObservationError("Некорректная дата замера") from exc


@dataclass(frozen=True, slots=True)
class PressureObservation:
    tvd_m: float
    datum: str
    pressure: float
    unit: str
    method: str
    date: str
    formation: str
    phase: str
    quality: str
    source: str
    basis: str
    role: str = "unspecified"
    test_group: str = ""
    # None means the original format had no state column. An empty cell is unconfirmed.
    reservoir_state: str | None = None

    def __post_init__(self) -> None:
        for field in (
            "datum",
            "unit",
            "method",
            "date",
            "formation",
            "phase",
            "quality",
            "source",
            "basis",
        ):
            object.__setattr__(self, field, _text(getattr(self, field), field))
        object.__setattr__(self, "role", _text(self.role, "role", allow_empty=True) or "unspecified")
        for field in ("tvd_m", "pressure"):
            object.__setattr__(self, field, _nonnegative(getattr(self, field), field))
        for field, allowed in (
            ("method", {"MDT", "RFT", "DST"}),
            ("phase", {"water", "oil", "gas", "unknown"}),
            ("quality", {"accepted", "questionable", "rejected"}),
            ("basis", {"gauge", "absolute"}),
            ("role", {"unspecified", "calibration", "evaluation"}),
        ):
            text = getattr(self, field)
            normalized = text.upper() if field == "method" else text.casefold()
            if normalized not in allowed:
                raise PressureObservationError(f"Недопустимое значение поля {field}")
            object.__setattr__(self, field, normalized)
        object.__setattr__(
            self, "test_group",
            _text(self.test_group, "test_group", allow_empty=self.role == "unspecified"),
        )
        if self.reservoir_state is not None:
            state = _text(self.reservoir_state, "reservoir_state", allow_empty=True)
            if state.casefold() in {"unknown", "unspecified", "n/a", "null", "nan", "-", "—"}:
                state = ""
            object.__setattr__(self, "reservoir_state", state)
        _validate_date(self.date)
        _to_mpa(self.pressure, self.unit)


@dataclass(frozen=True, slots=True)
class AlignedPressureObservation:
    observation: PressureObservation
    sample_index: int | None
    pressure_mpa: float
    offset_m: float | None


def _measurement_key(observation: PressureObservation) -> tuple[object, ...]:
    return (
        observation.datum.casefold(),
        observation.tvd_m,
        observation.method,
        observation.date,
        observation.formation.casefold(),
        observation.phase,
        observation.source.casefold(),
    )


def _pressure_csv_rows(
    path: Path,
    columns: tuple[str, ...],
    *,
    optional_columns: tuple[str, ...] = (),
) -> Iterator[tuple[int, dict[str, str]]]:
    """Read the bounded CSV grammar shared by the pressure measurement imports."""
    try:
        if not path.is_file():
            raise PressureObservationError("Выберите обычный CSV-файл замеров давления")
        with path.open("rb") as stream:
            content = stream.read(_MAX_FILE_BYTES + 1)
    except OSError as exc:
        raise PressureObservationError("Не удалось прочитать CSV замеров давления") from exc
    if len(content) > _MAX_FILE_BYTES:
        raise PressureObservationError("CSV замеров давления превышает допустимый размер 4 МиБ")
    try:
        source = StringIO(content.decode("utf-8-sig"), newline="")
    except UnicodeError as exc:
        raise PressureObservationError("CSV замеров давления должен быть в UTF-8") from exc

    reader = csv.reader(source, strict=True)
    count = 0
    try:
        header = next(reader, [])
        names = set(header)
        required = set(columns)
        if len(header) != len(names) or not required <= names <= required.union(optional_columns):
            raise PressureObservationError("CSV замеров давления содержит неверные столбцы")
        for row in reader:
            if not row:
                continue
            if count >= _MAX_OBSERVATIONS:
                raise PressureObservationError(
                    f"Строка {reader.line_num}: Допустимо не более 5000 замеров давления"
                )
            if len(row) != len(header):
                raise PressureObservationError(
                    f"Строка {reader.line_num}: Количество полей отличается от заголовка"
                )
            count += 1
            yield reader.line_num, dict(zip(header, row, strict=True))
    except csv.Error as exc:
        raise PressureObservationError(f"Некорректный CSV в строке {reader.line_num}") from exc
    if not count:
        raise PressureObservationError("В CSV нет замеров давления")


def load_pressure_observations(path: Path) -> tuple[PressureObservation, ...]:
    """Read the complete validated CSV batch without altering the dataset."""
    observations: list[PressureObservation] = []
    keys: set[tuple[object, ...]] = set()
    for line, values in _pressure_csv_rows(path, _COLUMNS, optional_columns=_OPTIONAL_COLUMNS):
        try:
            observation = PressureObservation(
                tvd_m=_parse_number(values["tvd_m"], "tvd_m"),
                datum=values["datum"],
                pressure=_parse_number(values["pressure"], "pressure"),
                unit=values["unit"],
                method=values["method"],
                date=values["date"],
                formation=values["formation"],
                phase=values["phase"],
                quality=values["quality"],
                source=values["source"],
                basis=values["basis"],
                role=values.get("role", "unspecified"),
                test_group=values.get("test_group", ""),
                reservoir_state=values.get("reservoir_state"),
            )
            if observations and observation.basis != observations[0].basis:
                raise PressureObservationError(
                    "Файл должен использовать один тип давления: gauge или absolute"
                )
            key = _measurement_key(observation)
            if key in keys:
                raise PressureObservationError("Повторяющийся замер давления")
            keys.add(key)
            observations.append(observation)
        except PressureObservationError as exc:
            raise PressureObservationError(f"Строка {line}: {exc}") from exc
    return tuple(observations)


def _nearest(
    depths: NDArray[np.float64],
    depth_m: float,
    maximum_offset_m: float,
) -> tuple[int | None, float | None, str | None]:
    right = int(np.searchsorted(depths, depth_m))
    candidates = [index for index in (right - 1, right) if 0 <= index < depths.size]
    if not candidates:
        return None, None, "на оси отсутствуют подходящие отсчёты TVD"
    distances = [abs(float(depths[index]) - depth_m) for index in candidates]
    offset = min(distances)
    if offset > maximum_offset_m + _ROUNDING_TOLERANCE_M:
        return None, None, "в заданном допуске отсутствует отсчёт TVD"
    nearest = candidates[distances.index(offset)]
    nearest_depth = depths[nearest]
    tied_distances = (
        len(distances) == 2
        and max(distances) <= maximum_offset_m + _ROUNDING_TOLERANCE_M
        and isclose(distances[0], distances[1], rel_tol=0.0, abs_tol=_ROUNDING_TOLERANCE_M)
    )
    repeated_depth = (nearest > 0 and depths[nearest - 1] == nearest_depth) or (
        nearest + 1 < depths.size and depths[nearest + 1] == nearest_depth
    )
    if tied_distances or repeated_depth:
        return None, None, "привязка к отсчёту TVD неоднозначна"
    return nearest, offset, None


def align_pressure_observations(
    observations: tuple[PressureObservation, ...],
    tvd_m: NDArray[np.float64],
    *,
    datum: str,
    maximum_offset_m: float,
) -> tuple[AlignedPressureObservation, ...]:
    """Tie measured points to existing TVD samples and preserve gauge/absolute basis."""
    datum_key = _text(datum, "datum").casefold()
    maximum_offset_m = _nonnegative(maximum_offset_m, "maximum_offset_m")
    if len({observation.basis for observation in observations}) > 1:
        raise PressureObservationError("Замеры должны использовать один тип давления")
    try:
        tvd = np.asarray(tvd_m, dtype=np.float64)
    except (TypeError, ValueError, OverflowError) as exc:
        raise PressureObservationError("Ось TVD должна быть числовой") from exc
    if tvd.ndim != 1:
        raise PressureObservationError("Ось TVD должна быть одномерной")
    valid = np.flatnonzero(np.isfinite(tvd) & (tvd >= 0.0))
    indexes = valid[np.argsort(tvd[valid], kind="stable")]
    depths = tvd[indexes]
    occupied: set[tuple[str, int]] = set()
    result: list[AlignedPressureObservation] = []
    for number, observation in enumerate(observations, start=1):
        error: str | None
        if observation.datum.casefold() != datum_key:
            nearest, offset, error = None, None, "отметка отсчёта замера отличается от оси TVD"
        else:
            nearest, offset, error = _nearest(depths, observation.tvd_m, maximum_offset_m)
        index = None if nearest is None else int(indexes[nearest])
        if observation.quality == "accepted":
            if index is None:
                raise PressureObservationError(f"Замер {number}: {error}")
            code = (observation.method, index)
            if code in occupied:
                raise PressureObservationError(
                    f"Замер {number}: два принятых замера одного метода попали в один отсчёт TVD"
                )
            occupied.add(code)
        result.append(
            AlignedPressureObservation(
                observation, index, _to_mpa(observation.pressure, observation.unit), offset
            )
        )
    return tuple(result)
