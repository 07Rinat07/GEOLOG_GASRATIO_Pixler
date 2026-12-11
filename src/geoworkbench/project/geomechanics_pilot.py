from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import numpy as np

from geoworkbench.domain.models import (
    CalculationState,
    CurveData,
    Dataset,
    IndexRole,
    IndexType,
    Well,
)
from geoworkbench.project.geomechanics_controller import geomechanics_curve_choices, tvd_sources
from geoworkbench.services.curve_point_presentation import PRESSURE_OBSERVATION_CURVES
from geoworkbench.services.geomechanics_provenance import (
    GeomechanicsProvenanceStatus,
    SURVEY_TVD_MNEMONIC,
    geomechanics_provenance_status,
)
from geoworkbench.services.uom_dictionary import default_uom_dictionary

_UOM = default_uom_dictionary()
_DEPTH_TYPES = {IndexType.MD, IndexType.TVD, IndexType.TVDSS}


class PilotCheckStatus(StrEnum):
    PRESENT = "present"
    REVIEW = "review"
    MISSING = "missing"
    CHANGED = "changed"


@dataclass(frozen=True, slots=True)
class PilotCheck:
    key: str
    status: PilotCheckStatus
    references: tuple[str, ...] = ()
    count: int | None = None


def _matched(dataset: Dataset, names: set[str] | frozenset[str]) -> tuple[CurveData, ...]:
    return tuple(
        curve
        for curve in dataset.curves.values()
        if names.intersection(
            (
                curve.metadata.original_mnemonic.upper(),
                (curve.metadata.canonical_mnemonic or "").upper(),
            )
        )
    )


def _finite_count(curve: CurveData) -> int:
    return int(np.count_nonzero(np.isfinite(curve.values)))


def _raw_check(
    dataset: Dataset,
    key: str,
    identified: tuple[str, ...],
    candidates: tuple[CurveData, ...],
    *,
    positive_only: bool = False,
) -> PilotCheck:
    available = tuple(dataset.curves[curve_id] for curve_id in identified)
    counts = [
        int(np.count_nonzero(np.isfinite(curve.values) & (curve.values > 0)))
        if positive_only
        else _finite_count(curve)
        for curve in available
        if curve.values.shape == dataset.depth.shape
    ]
    names = tuple(curve.metadata.original_mnemonic for curve in available or candidates)
    if len(counts) == 1 and counts[0] >= 2 and len(available) == 1:
        status = PilotCheckStatus.PRESENT
    else:
        status = PilotCheckStatus.REVIEW if names else PilotCheckStatus.MISSING
    return PilotCheck(key, status, names, max(counts, default=0) if names else None)


def _depth_check(dataset: Dataset) -> PilotCheck:
    index = dataset.active_index
    if index.role is not IndexRole.DEPTH or index.index_type not in _DEPTH_TYPES:
        return PilotCheck("depth", PilotCheckStatus.MISSING, (index.mnemonic,))
    count = int(np.count_nonzero(np.isfinite(index.values)))
    valid = count >= 2 and _UOM.conversion(index.unit, "m") is not None
    return PilotCheck(
        "depth",
        PilotCheckStatus.PRESENT if valid else PilotCheckStatus.REVIEW,
        (index.mnemonic,),
        count,
    )


def _tvd_check(dataset: Dataset) -> PilotCheck:
    sources = tvd_sources(dataset)
    if not sources:
        existing = _matched(dataset, {"TVD", "TRUE_VERTICAL_DEPTH", SURVEY_TVD_MNEMONIC})
        names = tuple(c.metadata.original_mnemonic for c in existing) + tuple(
            index.mnemonic
            for index in dataset.indexes.values()
            if index.index_type is IndexType.TVD
        )
        return PilotCheck(
            "tvd", PilotCheckStatus.REVIEW if names else PilotCheckStatus.MISSING, names
        )
    if len(sources) != 1:
        return PilotCheck("tvd", PilotCheckStatus.REVIEW, tuple(sources.values()))
    source = next(iter(sources))
    kind, source_id = source.split(":", 1)
    record = dataset.indexes[source_id] if kind == "index" else dataset.curves[source_id]
    values = record.values
    finite = values[np.isfinite(values)]
    count = int(np.count_nonzero(finite >= 0))
    steps = np.diff(finite)
    monotonic = bool(np.all(steps > 0) or np.all(steps < 0))
    usable = count >= 2 and count == values.size and monotonic
    return PilotCheck(
        "tvd",
        PilotCheckStatus.PRESENT if usable else PilotCheckStatus.REVIEW,
        tuple(sources.values()),
        count,
    )


def _products(
    dataset: Dataset,
    key: str,
    mnemonics: tuple[str, ...],
    *,
    require_all: bool = True,
) -> tuple[PilotCheck, tuple[CurveData, ...]]:
    groups = [_matched(dataset, {mnemonic}) for mnemonic in mnemonics]
    curves = tuple(curve for group in groups for curve in group)
    if not curves:
        return PilotCheck(key, PilotCheckStatus.MISSING), ()
    statuses = tuple(geomechanics_provenance_status(dataset, curve) for curve in curves)
    verified = tuple(
        curve
        for curve, status in zip(curves, statuses, strict=True)
        if status is GeomechanicsProvenanceStatus.CURRENT and _finite_count(curve) > 0
    )
    if GeomechanicsProvenanceStatus.CHANGED in statuses:
        status = PilotCheckStatus.CHANGED
    elif len(verified) != len(curves) or any(len(group) > 1 for group in groups):
        status = PilotCheckStatus.REVIEW
    elif require_all and (
        any(not group for group in groups) or len({c.metadata.provenance for c in curves}) != 1
    ):
        status = PilotCheckStatus.REVIEW
    else:
        status = PilotCheckStatus.PRESENT
    if key == "pressure":
        count = sum(_finite_count(curve) for curve in verified)
    else:
        count = min((_finite_count(curve) for curve in verified), default=0)
    return PilotCheck(
        key, status, tuple(c.metadata.original_mnemonic for c in curves), count
    ), verified


def _tvd_reference(curve: CurveData) -> tuple[object, str] | None:
    try:
        payload: dict[str, Any] = json.loads(curve.metadata.provenance.split(":", 3)[3])
        datum = payload["parameters"]["datum"].casefold().strip()
        source = payload["inputs"]["tvd"]
    except (ValueError, IndexError, KeyError, AttributeError, TypeError):
        return None
    return (source, datum) if datum and isinstance(source, dict) else None


def _overlap(
    vertical: tuple[CurveData, ...],
    pressure: tuple[CurveData, ...],
    *,
    vertical_status: PilotCheckStatus,
    pressure_status: PilotCheckStatus,
) -> PilotCheck:
    if PilotCheckStatus.CHANGED in (vertical_status, pressure_status):
        return PilotCheck("overlap", PilotCheckStatus.CHANGED)
    if len(vertical) != 1 or not pressure:
        status = (
            PilotCheckStatus.REVIEW
            if PilotCheckStatus.REVIEW
            in (
                vertical_status,
                pressure_status,
            )
            else PilotCheckStatus.MISSING
        )
        return PilotCheck("overlap", status)
    sv = vertical[0]
    reference = _tvd_reference(sv)
    matched = tuple(
        curve for curve in pressure if reference is not None and _tvd_reference(curve) == reference
    )
    samples = sum(
        int(np.count_nonzero(np.isfinite(sv.values) & np.isfinite(curve.values)))
        for curve in matched
    )
    ready = (
        samples == sum(_finite_count(curve) for curve in pressure)
        and vertical_status is pressure_status is PilotCheckStatus.PRESENT
    )
    status = PilotCheckStatus.PRESENT if ready else PilotCheckStatus.REVIEW
    return PilotCheck(
        "overlap", status, tuple(curve.metadata.original_mnemonic for curve in matched), samples
    )


def assess_geomechanics_pilot(well: Well, dataset: Dataset | None) -> tuple[PilotCheck, ...]:
    """Inspect one dataset in the selected well, without joining or editing anything."""
    journal = well.integrity_test_observations
    accepted = [observation for observation in journal if observation.quality == "accepted"]
    journal_state = (
        PilotCheckStatus.PRESENT
        if accepted
        else (PilotCheckStatus.REVIEW if journal else PilotCheckStatus.MISSING)
    )
    checks = [
        PilotCheck(
            "integrity",
            journal_state,
            tuple(sorted({row.test_type for row in journal})),
            len(accepted),
        )
    ]
    if dataset is None:
        return (PilotCheck("depth", PilotCheckStatus.MISSING), *checks)
    if well.datasets.get(dataset.dataset_id) is not dataset:
        raise ValueError("Набор данных принадлежит другой скважине")

    checks[0:0] = [_depth_check(dataset), _tvd_check(dataset)]
    for key, mnemonics in (
        ("density", {"RHOB", "RHOZ", "DEN", "BDEN"}),
        ("compressional", {"DT", "DTC", "DTCO", "VP"}),
        ("shear", {"DTS", "DTSM", "DTSS", "VS"}),
    ):
        inputs = tuple(item[0] for item in geomechanics_curve_choices(dataset, key) if item[2])
        checks.append(
            _raw_check(dataset, key, inputs, _matched(dataset, mnemonics), positive_only=True)
        )

    for key, names, target in (
        ("gamma", {"GR", "GAMMA", "CGR"}, "gAPI"),
        ("caliper", {"CALI", "CAL", "HCAL"}, "m"),
        ("dexpc", {"DEXPC"}, "1"),
    ):
        candidates = _matched(dataset, names)
        confirmed = tuple(
            curve.metadata.curve_id
            for curve in candidates
            if curve.state in {CalculationState.CURRENT, CalculationState.FROZEN}
            and (
                _UOM.conversion(curve.metadata.unit, target) is not None
                or (
                    key == "dexpc"
                    and (curve.metadata.unit or "").strip().casefold() == "dimensionless"
                )
            )
        )
        checks.append(_raw_check(dataset, key, confirmed, candidates, positive_only=key != "gamma"))

    for key, output_mnemonics in (
        ("nct", ("NCT", "DEXPC_NCT", "NCT_QC")),
        ("hydrostatic", ("GEO_PH",)),
        ("elastic", ("GEO_EDYN", "GEO_GDYN", "GEO_KDYN", "GEO_NUDYN")),
    ):
        checks.append(_products(dataset, key, output_mnemonics)[0])
    pressure_check, pressure = _products(
        dataset, "pressure", tuple(sorted(PRESSURE_OBSERVATION_CURVES)), require_all=False
    )
    sv_check, vertical = _products(dataset, "vertical", ("GEO_SV",))
    checks.extend(
        (
            sv_check,
            pressure_check,
            _overlap(
                vertical,
                pressure,
                vertical_status=sv_check.status,
                pressure_status=pressure_check.status,
            ),
        )
    )
    return tuple(checks)
