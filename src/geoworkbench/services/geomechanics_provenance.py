"""Compare the saved source grid and curves with the current dataset."""

from __future__ import annotations

from enum import StrEnum
from hashlib import sha256
import json
from math import isfinite
import re
from typing import Any

import numpy as np

from geoworkbench.domain.models import (
    CalculationState,
    CurveData,
    Dataset,
    DatasetIndex,
    IndexRole,
    IndexType,
)
from geoworkbench.services.curve_point_presentation import PRESSURE_OBSERVATION_PREFIX
from geoworkbench.services.drilling_mode import DrillingModeCode


class GeomechanicsProvenanceStatus(StrEnum):
    CURRENT = "current"
    CHANGED = "changed"
    UNVERIFIED = "unverified"


SURVEY_TVD_MNEMONIC = "TVD_SURVEY"
SURVEY_TVD_PREFIX = "calculation:survey.minimum-curvature:1:"
HYDROSTATIC_PRESSURE_PREFIX = "calculation:geomechanics.hydrostatic:1:"
_NCT_PREFIX = "calculation:nct.linear:v2:"
_PROFILE_INPUTS = {
    "calculation:geomechanics.sv:1:": ({"GEO_SV": "MPa"}, ("tvd", "bulk_density")),
    HYDROSTATIC_PRESSURE_PREFIX: ({"GEO_PH": "MPa"}, ("tvd",)),
    "calculation:geomechanics.dynamic-elastic:1:": (
        {"GEO_EDYN": "GPa", "GEO_GDYN": "GPa", "GEO_KDYN": "GPa", "GEO_NUDYN": "1"},
        ("bulk_density", "compressional", "shear"),
    ),
    PRESSURE_OBSERVATION_PREFIX: (
        {"GEO_POBS_MDT": "MPa", "GEO_POBS_RFT": "MPa", "GEO_POBS_DST": "MPa"},
        ("tvd",),
    ),
}
_NCT_OUTPUTS = {"NCT": "dimensionless", "DEXPC_NCT": "dimensionless", "NCT_QC": "code"}
_DEPTH_TYPES = {IndexType.MD, IndexType.TVD, IndexType.TVDSS}
_TVD_NAMES = {"TVD", "TRUE_VERTICAL_DEPTH"}
_DIGEST = re.compile(r"[0-9a-f]{64}")


def geomechanics_provenance_status(
    dataset: Dataset, curve: CurveData,
) -> GeomechanicsProvenanceStatus:
    """Verify recorded source identity, metadata and samples, without recalculation."""
    try:
        provenance = _text(curve.metadata.provenance)
        if provenance.startswith(_NCT_PREFIX):
            record = _object(json.loads(provenance.removeprefix(_NCT_PREFIX)))
            current = _nct_matches(dataset, curve, record)
        elif provenance.startswith(SURVEY_TVD_PREFIX):
            record = _object(json.loads(provenance.removeprefix(SURVEY_TVD_PREFIX)))
            current = _survey_datum(dataset, curve, record) is not None
        else:
            prefix = next((key for key in _PROFILE_INPUTS if provenance.startswith(key)), None)
            if prefix is None:
                return GeomechanicsProvenanceStatus.UNVERIFIED
            record = _object(json.loads(provenance.removeprefix(prefix)))
            current = _profile_matches(dataset, curve, record, prefix)
        return (
            GeomechanicsProvenanceStatus.CURRENT
            if current
            else GeomechanicsProvenanceStatus.CHANGED
        )
    except (KeyError, ValueError, TypeError, RuntimeError, OverflowError):
        return GeomechanicsProvenanceStatus.UNVERIFIED


def survey_tvd_datum(dataset: Dataset, curve: CurveData) -> str | None:
    """Return the declared datum only while the survey output and its MD grid match."""
    provenance = curve.metadata.provenance
    if not provenance.startswith(SURVEY_TVD_PREFIX):
        return None
    try:
        record = _object(json.loads(provenance.removeprefix(SURVEY_TVD_PREFIX)))
        return _survey_datum(dataset, curve, record)
    except (KeyError, ValueError, TypeError, RuntimeError, OverflowError):
        return None


def _object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Expected a provenance object")
    return value


def _text(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected a nonempty provenance string")
    return value


def _integer(value: object, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError("Expected a provenance integer")
    return value


def _source(value: object, *, old: bool = False, unit: bool = True) -> dict[str, Any]:
    record = _object(value)
    _text(record["id"])
    hash_key = "samples_sha256" if old else "sha256"
    if not _DIGEST.fullmatch(_text(record[hash_key])):
        raise ValueError("Invalid sample digest")
    if not old:
        _integer(record["samples"])
    if unit:
        supplied_unit = record["uom" if old else "unit"]
        if supplied_unit is not None and not isinstance(supplied_unit, str):
            raise ValueError("Invalid source unit")
    return record


def _samples_equal(
    values: np.ndarray, record: dict[str, Any], shape: tuple[int, ...], *, old: bool = False,
) -> bool:
    if values.shape != shape or (not old and values.size != record["samples"]):
        return False
    digest = sha256(np.ascontiguousarray(values, dtype="<f8").data).hexdigest()
    return digest == record["samples_sha256" if old else "sha256"]


def _names(curve: CurveData) -> set[str]:
    metadata = curve.metadata
    return {metadata.original_mnemonic.upper(), (metadata.canonical_mnemonic or "").upper()}


def _output_matches(
    dataset: Dataset, curve: CurveData, units: dict[str, str], index: DatasetIndex | None,
) -> bool:
    metadata = curve.metadata
    return (
        dataset.curves.get(metadata.curve_id) is curve
        and metadata.source_dataset_id == dataset.dataset_id
        and curve.state is CalculationState.CURRENT
        and any(units[name] == metadata.unit for name in _names(curve) & units.keys())
        and curve.values.shape == dataset.depth.shape
        and index is not None
        and index.role is IndexRole.DEPTH
        and (
            dataset.depth is index.values
            or np.array_equal(dataset.depth, index.values, equal_nan=True)
        )
    )


def _index_matches(
    dataset: Dataset, index: DatasetIndex | None, record: dict[str, Any], *, tvd: bool = False,
    old: bool = False,
) -> bool:
    return (
        index is not None
        and index.index_id == record["id"]
        and index.role is IndexRole.DEPTH
        and index.unit == record["uom" if old else "unit"]
        and (
            (index.index_type is IndexType.TVD and index.mnemonic == record["mnemonic"])
            if tvd else index.index_type.value == record["type" if old else "kind"]
        )
        and _samples_equal(index.values, record, dataset.depth.shape, old=old)
    )


def _survey_datum(dataset: Dataset, curve: CurveData, record: dict[str, Any]) -> str | None:
    source = _source(record["active_index"])
    output = _text(_object(record["inputs"])["output_sha256"])
    survey = _object(_object(record["inputs"])["survey"])
    parameters = _object(record["parameters"])
    datum = _text(parameters["datum"])
    _text(survey["file"])
    _integer(survey["stations"], minimum=2)
    _integer(record["valid_samples"], minimum=2)
    reference = parameters["reference_tvd_m"]
    gap = parameters["maximum_gap_m"]
    if (
        not _DIGEST.fullmatch(output)
        or not _DIGEST.fullmatch(_text(survey["sha256"]))
        or survey["unit"] not in ("m", "ft")
        or type(reference) not in (int, float)
        or not isfinite(reference)
        or (gap is not None and (type(gap) not in (int, float) or not isfinite(gap) or gap <= 0))
    ):
        raise ValueError("Invalid survey provenance")
    md = dataset.indexes.get(source["id"])
    current = (
        _text(record["dataset_id"]) == dataset.dataset_id
        and _output_matches(
            dataset, curve, {SURVEY_TVD_MNEMONIC: "m"}, dataset.indexes.get(dataset.active_index_id or "")
        )
        and md is not None
        and md.index_type is IndexType.MD
        and _index_matches(dataset, md, source)
        and sha256(np.ascontiguousarray(curve.values, dtype="<f8").data).hexdigest() == output
    )
    return datum if current else None


def _curve_matches(
    dataset: Dataset, record: dict[str, Any], *, tvd: bool = False, old: bool = False,
    mode: bool = False, datum: str = "",
) -> bool:
    version = _integer(record["version"], minimum=1)
    if mode:
        if _integer(record["excluded_code"]) != int(DrillingModeCode.NOT_DRILLING):
            raise ValueError("Invalid excluded drilling mode")
    else:
        _text(record["mnemonic"])
        if not old:
            _text(record["source_dataset_id"])
    curve = dataset.curves.get(record["id"])
    return (
        curve is not None
        and curve.metadata.curve_id == record["id"]
        and curve.version == version
        and (
            curve.state is CalculationState.CURRENT
            or (old and not mode and curve.state is CalculationState.FROZEN)
        )
        and (
            "DRILL_MODE" in _names(curve)
            and curve.metadata.unit == "code"
            and curve.metadata.provenance.startswith("calculation:drilling-mode:")
            if mode else (
                curve.metadata.original_mnemonic == record["mnemonic"]
                and curve.metadata.unit == record["uom" if old else "unit"]
                and (old or curve.metadata.source_dataset_id == record["source_dataset_id"])
                and (not tvd or _tvd_curve_matches(dataset, curve, record, datum))
            )
        )
        and _samples_equal(curve.values, record, dataset.depth.shape, old=old)
    )


def _tvd_curve_matches(
    dataset: Dataset, curve: CurveData, record: dict[str, Any], datum: str,
) -> bool:
    provenance = curve.metadata.provenance
    if not provenance.startswith(SURVEY_TVD_PREFIX):
        return bool(_names(curve) & _TVD_NAMES)
    survey_datum = survey_tvd_datum(dataset, curve)
    return (
        survey_datum is not None
        and survey_datum.casefold() == datum.casefold()
        and sha256(provenance.encode("utf-8")).hexdigest() == record.get("provenance_sha256")
    )


def _nct_matches(dataset: Dataset, curve: CurveData, record: dict[str, Any]) -> bool:
    axis = _source(record["axis"], old=True)
    _text(axis["type"])
    source = _source(record["source_curve"], old=True)
    mode = record["drilling_mode"]
    source_matches = _curve_matches(dataset, source, old=True)
    mode_matches = mode is None or _curve_matches(
        dataset, _source(mode, old=True, unit=False), old=True, mode=True,
    )
    active = dataset.indexes.get(dataset.active_index_id or "")
    return (
        active is not None
        and _output_matches(dataset, curve, _NCT_OUTPUTS, active)
        and active.index_type in _DEPTH_TYPES
        and _index_matches(dataset, active, axis, old=True)
        and source_matches
        and mode_matches
    )


def _profile_matches(
    dataset: Dataset, curve: CurveData, record: dict[str, Any], prefix: str,
) -> bool:
    units, roles = _PROFILE_INPUTS[prefix]
    source_dataset_id = _text(record["dataset_id"])
    active_record = _source(record["active_index"])
    _text(active_record["kind"])
    _integer(record["valid_samples"], minimum=1)
    parameters = _object(record["parameters"])
    if prefix == HYDROSTATIC_PRESSURE_PREFIX and "basis" in parameters:
        if _text(parameters["basis"]) not in ("absolute", "gauge"):
            raise ValueError("Invalid pressure basis")
    datum = _text(parameters["datum"]) if "tvd" in roles else ""
    inputs = _object(record["inputs"])
    matches: list[bool] = []
    for role in roles:
        source = _source(inputs[role])
        if role == "tvd" and source.get("kind") == "index":
            _text(source["mnemonic"])
            matches.append(
                _index_matches(dataset, dataset.indexes.get(source["id"]), source, tvd=True)
            )
        else:
            matches.append(_curve_matches(dataset, source, tvd=role == "tvd", datum=datum))
    if prefix == PRESSURE_OBSERVATION_PREFIX:
        basis = _text(parameters["basis"])
        if basis not in ("absolute", "gauge"):
            raise ValueError("Invalid pressure basis")
        matches.append(_observation_values_match(curve, inputs["measurements"], basis, datum))
    active = dataset.indexes.get(dataset.active_index_id or "")
    return (
        source_dataset_id == dataset.dataset_id
        and _output_matches(dataset, curve, units, active)
        and _index_matches(dataset, active, active_record)
        and all(matches)
    )


def _observation_values_match(
    curve: CurveData, measurements: object, basis: str, datum: str,
) -> bool:
    if not isinstance(measurements, list) or not measurements:
        raise ValueError("Missing recorded pressure measurements")
    expected: dict[int, float] = {}
    curve_names = _names(curve)
    for item in measurements:
        row = _object(item)
        observation = _object(row["observation"])
        method = _text(observation["method"])
        quality = _text(observation["quality"])
        if method not in ("MDT", "RFT", "DST") or quality not in (
            "accepted", "questionable", "rejected",
        ):
            raise ValueError("Invalid measurement quality")
        if quality != "accepted" or f"GEO_POBS_{method}" not in curve_names:
            continue
        index = _integer(row["sample_index"])
        pressure = row["pressure_mpa"]
        if (
            observation["basis"] != basis
            or _text(observation["datum"]).casefold() != datum.casefold()
            or isinstance(pressure, bool)
            or not isinstance(pressure, (int, float))
            or not isfinite(pressure)
            or pressure < 0
            or index in expected
        ):
            raise ValueError("Invalid recorded pressure")
        expected[index] = pressure
    if not expected:
        raise ValueError("Missing observations for this pressure curve")
    if curve.values.ndim != 1:
        return False
    actual = np.flatnonzero(~np.isnan(curve.values))
    return set(map(int, actual)) == expected.keys() and all(
        curve.values[index] == pressure for index, pressure in expected.items()
    )
