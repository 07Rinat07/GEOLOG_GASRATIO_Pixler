from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum
from math import isclose, isfinite
from typing import Any

import numpy as np

from geoworkbench.calculations.geomechanics import calculate_hydrostatic_pressure
from geoworkbench.domain.models import CurveData, Dataset, DatasetIndex
from geoworkbench.project.pressure_observations import PressureObservation
from geoworkbench.services.curve_point_presentation import (
    PRESSURE_OBSERVATION_CURVES,
    PRESSURE_OBSERVATION_PREFIX,
)
from geoworkbench.services.geomechanics_provenance import (
    HYDROSTATIC_PRESSURE_PREFIX,
    GeomechanicsProvenanceStatus,
    geomechanics_provenance_status,
)
from geoworkbench.services.uom_dictionary import default_uom_dictionary


class PressureComparisonStatus(StrEnum):
    PROFILE_MISSING = "profile_missing"
    OBSERVATIONS_MISSING = "observations_missing"
    PROFILE_UNVERIFIED = "profile_unverified"
    OBSERVATIONS_UNVERIFIED = "observations_unverified"
    BASIS_UNSPECIFIED = "basis_unspecified"
    BASIS_MISMATCH = "basis_mismatch"
    DEPTH_MISMATCH = "depth_mismatch"
    READY = "ready"


class PressureEvaluationStatus(StrEnum):
    COMPARISON_UNAVAILABLE = "comparison_unavailable"
    CALIBRATION_MISSING = "calibration_missing"
    CALIBRATION_AMBIGUOUS = "calibration_ambiguous"
    PHASE_UNKNOWN = "phase_unknown"
    EVALUATION_MISSING = "evaluation_missing"
    RESERVOIR_STATE_UNVERIFIED = "reservoir_state_unverified"
    READY = "ready"


@dataclass(frozen=True, slots=True)
class PressureComparisonRow:
    observation: PressureObservation
    profile_tvd_m: float
    observed_mpa: float
    calculated_mpa: float | None

    @property
    def residual_mpa(self) -> float | None:
        if self.calculated_mpa is None:
            return None
        return self.observed_mpa - self.calculated_mpa


@dataclass(frozen=True, slots=True)
class PressureComparison:
    status: PressureComparisonStatus
    datum: str | None = None
    basis: str | None = None
    reference_tvd_m: float | None = None
    rows: tuple[PressureComparisonRow, ...] = ()
    reference_pressure_mpa: float | None = None


@dataclass(frozen=True, slots=True)
class PressureEvaluation:
    status: PressureEvaluationStatus
    rows: tuple[PressureComparisonRow, ...] = ()
    reservoir_state: str | None = None
    excluded_by_state: int = 0


_UOM = default_uom_dictionary()
_TIE_TOLERANCE_M = 1e-9


def _current_record(dataset: Dataset, curve: CurveData, prefix: str) -> dict[str, Any] | None:
    provenance = curve.metadata.provenance
    if not provenance.startswith(prefix) or (
        geomechanics_provenance_status(dataset, curve) is not GeomechanicsProvenanceStatus.CURRENT
    ):
        return None
    record: dict[str, Any] = json.loads(provenance.removeprefix(prefix))
    return record


def _number(value: object) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not isfinite(value):
        raise ValueError("Invalid numerical provenance")
    return float(value)


def _depth_source(
    dataset: Dataset, reference: dict[str, Any],
) -> CurveData | DatasetIndex:
    if reference.get("kind") == "index":
        return dataset.indexes[reference["id"]]
    return dataset.curves[reference["id"]]


def _comparison_rows(
    dataset: Dataset,
    tvd_reference: dict[str, Any],
    observations: list[tuple[str, CurveData, dict[str, Any]]],
    profile: CurveData,
) -> tuple[PressureComparisonRow, ...]:
    source = _depth_source(dataset, tvd_reference)
    unit = source.unit if isinstance(source, DatasetIndex) else source.metadata.unit
    to_m = _UOM.conversion(unit, "m")
    if to_m is None:
        raise ValueError("Invalid TVD unit")

    rows: list[PressureComparisonRow] = []
    for mnemonic, curve, record in observations:
        maximum_offset = _number(record["parameters"]["maximum_offset_m"])
        if maximum_offset < 0.0:
            raise ValueError("Invalid pressure tie tolerance")
        for item in record["inputs"]["measurements"]:
            fields = item["observation"]
            if fields["quality"] != "accepted" or f"GEO_POBS_{fields['method']}" != mnemonic:
                continue
            observation = PressureObservation(**fields)
            index = item["sample_index"]
            tvd_m = to_m.convert_scalar(float(source.values[index]))
            offset = abs(tvd_m - observation.tvd_m)
            recorded_offset = _number(item["offset_m"])
            observed = float(curve.values[index])
            to_mpa = _UOM.conversion(observation.unit, "MPa")
            if (
                not isfinite(tvd_m) or tvd_m < 0.0 or recorded_offset < 0.0
                or offset > maximum_offset + _TIE_TOLERANCE_M
                or not isclose(recorded_offset, offset, rel_tol=0.0, abs_tol=_TIE_TOLERANCE_M)
                or to_mpa is None or to_mpa.convert_scalar(observation.pressure) != observed
            ):
                raise ValueError("Invalid stored pressure tie")
            value = float(profile.values[index])
            rows.append(PressureComparisonRow(
                observation, tvd_m, observed, None if np.isnan(value) else value,
            ))
    return tuple(sorted(rows, key=lambda row: (row.profile_tvd_m, row.observation.method)))


def compare_hydrostatic_pressure(dataset: Dataset | None) -> PressureComparison:
    """Compare saved accepted measurements on their original, verified TVD samples."""
    status = PressureComparisonStatus
    if dataset is None:
        return PressureComparison(status.PROFILE_MISSING)
    profiles: list[CurveData] = []
    observations: dict[str, CurveData] = {}
    for curve in dataset.curves.values():
        names = {curve.metadata.original_mnemonic.upper(), (curve.metadata.canonical_mnemonic or "").upper()}
        if "GEO_PH" in names:
            profiles.append(curve)
        matched = names & PRESSURE_OBSERVATION_CURVES
        if len(matched) > 1 or matched & observations.keys():
            return PressureComparison(status.OBSERVATIONS_UNVERIFIED)
        for mnemonic in matched:
            observations[mnemonic] = curve

    if not profiles:
        return PressureComparison(status.PROFILE_MISSING)
    if not observations:
        return PressureComparison(status.OBSERVATIONS_MISSING)
    if len(profiles) != 1:
        return PressureComparison(status.PROFILE_UNVERIFIED)
    profile = profiles[0]
    record = _current_record(dataset, profile, HYDROSTATIC_PRESSURE_PREFIX)
    if record is None:
        return PressureComparison(status.PROFILE_UNVERIFIED)

    parameters = record["parameters"]
    basis = parameters.get("basis")
    if basis is None:
        return PressureComparison(status.BASIS_UNSPECIFIED)
    datum = parameters["datum"].strip()
    tvd_reference = record["inputs"]["tvd"]
    verified = []
    for mnemonic, curve in observations.items():
        pressure = _current_record(dataset, curve, PRESSURE_OBSERVATION_PREFIX)
        if pressure is None:
            return PressureComparison(status.OBSERVATIONS_UNVERIFIED)
        if pressure["parameters"]["basis"] != basis:
            return PressureComparison(status.BASIS_MISMATCH)
        if (
            pressure["inputs"]["tvd"] != tvd_reference
            or pressure["parameters"]["datum"].strip().casefold() != datum.casefold()
        ):
            return PressureComparison(status.DEPTH_MISMATCH)
        verified.append((mnemonic, curve, pressure))

    try:
        rows = _comparison_rows(dataset, tvd_reference, verified, profile)
    except (KeyError, TypeError, ValueError, OverflowError):
        return PressureComparison(status.OBSERVATIONS_UNVERIFIED)
    try:
        reference_tvd = _number(parameters["reference_tvd_m"])
        reference_pressure = _number(parameters["reference_pressure_mpa"])
        expected = calculate_hydrostatic_pressure(
            [row.profile_tvd_m for row in rows],
            fluid_density_kg_m3=_number(parameters["fluid_density_kg_m3"]),
            reference_tvd_m=reference_tvd,
            reference_pressure_mpa=reference_pressure,
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        return PressureComparison(status.PROFILE_UNVERIFIED)
    saved = np.asarray([
        np.nan if row.calculated_mpa is None else row.calculated_mpa for row in rows
    ])
    # GEO_PH can be edited as a curve, even when its source record is still current.
    if not np.array_equal(saved, expected, equal_nan=True):
        return PressureComparison(status.PROFILE_UNVERIFIED)
    return PressureComparison(status.READY, datum, basis, reference_tvd, rows, reference_pressure)


def evaluate_hydrostatic_pressure(comparison: PressureComparison) -> PressureEvaluation:
    """Select independent runs for the anchor's fluid zone and declared reservoir state."""
    status = PressureEvaluationStatus
    reference_tvd = comparison.reference_tvd_m
    reference_pressure = comparison.reference_pressure_mpa
    if (
        comparison.status is not PressureComparisonStatus.READY
        or reference_tvd is None
        or reference_pressure is None
    ):
        return PressureEvaluation(status.COMPARISON_UNAVAILABLE)

    calibration_rows = [row for row in comparison.rows if row.observation.role == "calibration"]
    anchors = [
        row for row in calibration_rows
        if isclose(row.observed_mpa, reference_pressure, rel_tol=0.0, abs_tol=1e-9)
        and any(
            isclose(depth, reference_tvd, rel_tol=0.0, abs_tol=_TIE_TOLERANCE_M)
            for depth in (row.observation.tvd_m, row.profile_tvd_m)
        )
    ]
    if not anchors:
        return PressureEvaluation(status.CALIBRATION_MISSING)
    if len(anchors) != 1:
        return PressureEvaluation(status.CALIBRATION_AMBIGUOUS)
    anchor = anchors[0].observation
    if anchor.phase == "unknown":
        return PressureEvaluation(status.PHASE_UNKNOWN)

    calibration_groups = {row.observation.test_group.casefold() for row in calibration_rows}
    rows = tuple(
        row for row in comparison.rows
        if row.observation.role == "evaluation"
        and row.observation.test_group.casefold() not in calibration_groups
        and row.observation.formation.casefold() == anchor.formation.casefold()
        and row.observation.phase == anchor.phase
    )
    if not rows:
        return PressureEvaluation(status.EVALUATION_MISSING)

    # Legacy projects can still be inspected, but have no evidence of a common state.
    if anchor.reservoir_state is None and all(
        row.observation.reservoir_state is None for row in rows
    ):
        return PressureEvaluation(status.READY, rows)

    state = anchor.reservoir_state or ""
    matched = tuple(
        row for row in rows
        if state and (row.observation.reservoir_state or "").casefold() == state.casefold()
    )
    return PressureEvaluation(
        status.READY if matched else status.RESERVOIR_STATE_UNVERIFIED,
        matched,
        reservoir_state=state,
        excluded_by_state=len(rows) - len(matched),
    )
