from __future__ import annotations

import csv
from dataclasses import dataclass
from hashlib import sha256
from io import StringIO
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from geoworkbench.services.uom_dictionary import default_uom_dictionary

_COLUMNS = ("md", "md_unit", "inclination_deg", "azimuth_deg")
_MAX_FILE_BYTES = 4 * 1024 * 1024
_MAX_STATIONS = 50_000


class DirectionalSurveyCsvError(ValueError):
    def __init__(self, key: str, **values: object) -> None:
        super().__init__(key)
        self.key = key
        self.values = values


@dataclass(frozen=True, slots=True)
class DirectionalSurvey:
    md_m: NDArray[np.float64]
    inclination_deg: NDArray[np.float64]
    azimuth_deg: NDArray[np.float64]
    source_unit: str
    file_sha256: str


def load_directional_survey(path: Path) -> DirectionalSurvey:
    """Read a complete station file and hash the bytes used for the calculation."""
    try:
        if not path.is_file():
            raise DirectionalSurveyCsvError("csv_read")
        with path.open("rb") as stream:
            content = stream.read(_MAX_FILE_BYTES + 1)
    except OSError as exc:
        raise DirectionalSurveyCsvError("csv_read") from exc
    if len(content) > _MAX_FILE_BYTES:
        raise DirectionalSurveyCsvError("csv_size")
    try:
        source = StringIO(content.decode("utf-8-sig"), newline="")
    except UnicodeError as exc:
        raise DirectionalSurveyCsvError("csv_encoding") from exc

    reader = csv.reader(source, strict=True)
    stations: list[tuple[float, float, float]] = []
    source_unit = ""
    try:
        header = next(reader, [])
        if len(header) != len(_COLUMNS) or set(header) != set(_COLUMNS):
            raise DirectionalSurveyCsvError("csv_header")
        for row in reader:
            if not row:
                continue
            if len(stations) >= _MAX_STATIONS:
                raise DirectionalSurveyCsvError("csv_size")
            if len(row) != len(header):
                raise DirectionalSurveyCsvError("csv_row", line=reader.line_num)
            fields = dict(zip(header, row, strict=True))
            unit = fields["md_unit"].strip().casefold()
            try:
                md = float(fields["md"])
                inclination = float(fields["inclination_deg"])
                azimuth = float(fields["azimuth_deg"])
            except ValueError as exc:
                raise DirectionalSurveyCsvError("csv_row", line=reader.line_num) from exc
            if (
                unit not in {"m", "ft"}
                or (source_unit and unit != source_unit)
                or not 0.0 <= md < np.inf
                or not 0.0 <= inclination <= 180.0
                or not 0.0 <= azimuth <= 360.0
                or (stations and md <= stations[-1][0])
            ):
                raise DirectionalSurveyCsvError("csv_row", line=reader.line_num)
            source_unit = unit
            stations.append((md, inclination, azimuth))
    except csv.Error as exc:
        raise DirectionalSurveyCsvError("csv_row", line=reader.line_num) from exc

    if len(stations) < 2:
        raise DirectionalSurveyCsvError("csv_insufficient")
    md, inclination, azimuth = np.asarray(stations, dtype=np.float64).T
    conversion = default_uom_dictionary().conversion(source_unit, "m")
    assert conversion is not None
    return DirectionalSurvey(
        conversion.convert_array(md), inclination, azimuth, source_unit, sha256(content).hexdigest()
    )
