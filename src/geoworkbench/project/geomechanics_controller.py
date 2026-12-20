from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from geoworkbench.calculations.directional_survey import calculate_survey_tvd
from geoworkbench.calculations.geomechanics import (
    calculate_dynamic_elastic_moduli,
    calculate_hydrostatic_pressure,
    calculate_vertical_stress,
)
from geoworkbench.domain.models import CalculationState, CurveData, Dataset, IndexRole, IndexType
from geoworkbench.project.directional_survey import load_directional_survey
from geoworkbench.project.pressure_observations import (
    align_pressure_observations,
    load_pressure_observations,
)
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.curve_point_presentation import PRESSURE_OBSERVATION_PREFIX
from geoworkbench.services.geomechanics_provenance import (
    HYDROSTATIC_PRESSURE_PREFIX,
    SURVEY_TVD_MNEMONIC,
    SURVEY_TVD_PREFIX,
    survey_tvd_datum,
)
from geoworkbench.services.uom_dictionary import default_uom_dictionary

_UOM = default_uom_dictionary()
_TVD_NAMES = {"TVD", "TRUE_VERTICAL_DEPTH"}
_P_NAMES = {"DT", "DTC", "DTCO", "VP"}
_S_NAMES = {"DTS", "DTSM", "DTSS", "VS"}


class GeomechanicsInputError(ValueError):
    def __init__(self, key: str, **values: object) -> None:
        super().__init__(key)
        self.key = key
        self.values = values


@dataclass(frozen=True, slots=True)
class GeomechanicsResult:
    mnemonics: tuple[str, ...]
    valid_samples: int
    total_samples: int


def _names(curve: CurveData) -> set[str]:
    metadata = curve.metadata
    return {metadata.original_mnemonic.upper(), (metadata.canonical_mnemonic or "").upper()}


def _convert(values: NDArray, source_unit: str | None, target_unit: str) -> NDArray[np.float64]:
    conversion = _UOM.conversion(source_unit, target_unit)
    if conversion is None:
        raise GeomechanicsInputError("unit", unit=source_unit or "—", expected=target_unit)
    return conversion.convert_array(values)


def _samples_sha256(raw_values: NDArray) -> str:
    return hashlib.sha256(np.ascontiguousarray(raw_values, dtype="<f8").data).hexdigest()


def _source_record(
    source_id: str, unit: str | None, raw_values: NDArray, **metadata: object
) -> dict[str, object]:
    return {
        "id": source_id,
        "unit": unit,
        "samples": raw_values.size,
        "sha256": _samples_sha256(raw_values),
        **metadata,
    }


def _curve_record(curve: CurveData) -> dict[str, object]:
    record = _source_record(
        curve.metadata.curve_id,
        curve.metadata.unit,
        curve.values,
        mnemonic=curve.metadata.original_mnemonic,
        version=curve.version,
        source_dataset_id=curve.metadata.source_dataset_id,
    )
    if curve.metadata.provenance.startswith(SURVEY_TVD_PREFIX):
        record["provenance_sha256"] = hashlib.sha256(curve.metadata.provenance.encode("utf-8")).hexdigest()
    return record


def tvd_sources(dataset: Dataset) -> dict[str, str]:
    """Return same-grid TVD indexes, raw TVD curves and checked survey results."""
    sources = {
        f"index:{index.index_id}": f"{index.mnemonic} [{index.unit}]"
        for index in dataset.indexes.values()
        if index.role is IndexRole.DEPTH and index.index_type is IndexType.TVD
        and _UOM.conversion(index.unit, "m") is not None
    }
    sources.update({
        f"curve:{curve.metadata.curve_id}": (
            f"{curve.metadata.original_mnemonic} [{curve.metadata.unit}]"
        )
        for curve in dataset.curves.values()
        if curve.state is CalculationState.CURRENT
        and _UOM.conversion(curve.metadata.unit, "m") is not None
        and (
            survey_tvd_datum(dataset, curve) is not None
            if curve.metadata.provenance.startswith(SURVEY_TVD_PREFIX)
            else bool(_names(curve) & _TVD_NAMES)
        )
    })
    return sources


def geomechanics_curve_choices(
    dataset: Dataset, role: str
) -> tuple[tuple[str, str, bool], ...]:
    expected = {
        "density": (("kg/m3",), {"RHOB", "RHOZ", "DEN", "BDEN"}),
        "compressional": (("m/s", "s/m"), _P_NAMES),
        "shear": (("m/s", "s/m"), _S_NAMES),
    }
    units, preferred = expected[role]
    opposite = {"compressional": _S_NAMES, "shear": _P_NAMES}.get(role, set())
    return tuple(
        (
            curve.metadata.curve_id,
            f"{curve.metadata.original_mnemonic} [{curve.metadata.unit}]",
            bool(_names(curve) & preferred),
        )
        for curve in dataset.curves.values()
        if curve.state is CalculationState.CURRENT and not (_names(curve) & opposite)
        and any(_UOM.conversion(curve.metadata.unit, unit) is not None for unit in units)
    )


@dataclass(slots=True)
class GeomechanicsController:
    session: ProjectSession
    dataset: Dataset

    def _require_current_dataset(self) -> None:
        if self.session.current_dataset is not self.dataset:
            raise GeomechanicsInputError("changed_dataset")
        if self.dataset.active_index.role is not IndexRole.DEPTH:
            raise GeomechanicsInputError("depth_only")

    def _curve(self, curve_id: str) -> CurveData:
        curve = self.dataset.curves.get(curve_id)
        if curve is None or curve.state is not CalculationState.CURRENT:
            raise GeomechanicsInputError("missing_curve")
        if curve.values.shape != self.dataset.depth.shape:
            raise GeomechanicsInputError("grid")
        return curve

    def _tvd(self, selected: str, datum: str) -> tuple[NDArray[np.float64], dict[str, object]]:
        if selected not in tvd_sources(self.dataset):
            raise GeomechanicsInputError("missing_tvd")
        kind, source_id = selected.split(":", 1)
        if kind == "index":
            index = self.dataset.indexes[source_id]
            return _convert(index.values, index.unit, "m"), _source_record(
                source_id, index.unit, index.values, kind=kind, mnemonic=index.mnemonic,
            )
        curve = self._curve(source_id)
        if curve.metadata.provenance.startswith(SURVEY_TVD_PREFIX):
            known = survey_tvd_datum(self.dataset, curve)
            if known is None:
                raise GeomechanicsInputError("missing_tvd")
            if known.casefold() != datum.casefold():
                raise GeomechanicsInputError("survey_datum_conflict", datum=known)
        return _convert(curve.values, curve.metadata.unit, "m"), _curve_record(curve)

    @staticmethod
    def _datum(value: str) -> str:
        value = value.strip()
        if not value:
            raise GeomechanicsInputError("missing_datum")
        return value

    def import_directional_survey(
        self, path: Path, *, datum: str, reference_tvd_m: float, maximum_gap_m: float | None = None,
    ) -> GeomechanicsResult:
        if self.session.current_dataset is not self.dataset:
            raise GeomechanicsInputError("changed_dataset")
        index = self.dataset.active_index
        if index.role is not IndexRole.DEPTH or index.index_type is not IndexType.MD:
            raise GeomechanicsInputError("survey_md_only")
        datum = datum.strip()
        if not datum or len(datum) > 128 or not datum.isprintable():
            raise GeomechanicsInputError("survey_invalid_datum")
        target_md = _convert(index.values, index.unit, "m")
        survey = load_directional_survey(path)
        try:
            values = calculate_survey_tvd(
                target_md, survey.md_m, survey.inclination_deg, survey.azimuth_deg,
                reference_tvd_m=reference_tvd_m, max_gap_m=maximum_gap_m,
            )
        except (ValueError, OverflowError) as exc:
            raise GeomechanicsInputError("survey_invalid_input") from exc
        if np.count_nonzero(np.isfinite(values)) < 2:
            raise GeomechanicsInputError("survey_no_overlap")
        return self._publish(
            SURVEY_TVD_PREFIX,
            {SURVEY_TVD_MNEMONIC: (values, "m", "TVD from directional survey")},
            {
                "survey": {
                    "file": path.name, "sha256": survey.file_sha256,
                    "unit": survey.source_unit, "stations": int(survey.md_m.size),
                    "first_md_m": float(survey.md_m[0]), "last_md_m": float(survey.md_m[-1]),
                },
                "output_sha256": _samples_sha256(values),
            },
            {
                "datum": datum,
                "reference_tvd_m": float(reference_tvd_m),
                "maximum_gap_m": None if maximum_gap_m is None else float(maximum_gap_m),
            },
        )

    def vertical_stress(
        self,
        tvd_id: str,
        density_id: str,
        *,
        datum: str,
        reference_tvd_m: float,
        reference_stress_mpa: float,
        maximum_gap_m: float,
    ) -> GeomechanicsResult:
        self._require_current_dataset()
        datum = self._datum(datum)
        density = self._curve(density_id)
        tvd, tvd_record = self._tvd(tvd_id, datum)
        parameters = {
            "reference_tvd_m": reference_tvd_m,
            "reference_stress_mpa": reference_stress_mpa,
            "maximum_gap_m": maximum_gap_m,
        }
        values = calculate_vertical_stress(
            tvd, _convert(density.values, density.metadata.unit, "kg/m3"),
            reference_tvd_m=reference_tvd_m,
            reference_stress_mpa=reference_stress_mpa,
            maximum_gap_m=maximum_gap_m,
        )
        if np.count_nonzero(np.isfinite(values)) < 2:
            raise GeomechanicsInputError("insufficient_density")
        return self._publish(
            "calculation:geomechanics.sv:1:",
            {"GEO_SV": (values, "MPa", "Calculated vertical stress Sv")},
            {"tvd": tvd_record, "bulk_density": _curve_record(density)},
            {"datum": datum, **parameters},
        )

    def hydrostatic_pressure(
        self,
        tvd_id: str,
        *,
        datum: str,
        fluid_density_kg_m3: float,
        reference_tvd_m: float,
        reference_pressure_mpa: float,
        basis: str | None = None,
    ) -> GeomechanicsResult:
        self._require_current_dataset()
        datum = self._datum(datum)
        tvd, tvd_record = self._tvd(tvd_id, datum)
        parameters: dict[str, object] = {
            "datum": datum,
            "fluid_density_kg_m3": fluid_density_kg_m3,
            "reference_tvd_m": reference_tvd_m,
            "reference_pressure_mpa": reference_pressure_mpa,
        }
        if basis is not None:
            if not isinstance(basis, str) or basis not in ("absolute", "gauge"):
                raise GeomechanicsInputError("invalid_hydro_basis")
            parameters["basis"] = basis
        values = calculate_hydrostatic_pressure(
            tvd, fluid_density_kg_m3=fluid_density_kg_m3, reference_tvd_m=reference_tvd_m,
            reference_pressure_mpa=reference_pressure_mpa,
        )
        return self._publish(
            HYDROSTATIC_PRESSURE_PREFIX,
            {"GEO_PH": (values, "MPa", "Calculated fluid hydrostatic pressure")},
            {"tvd": tvd_record},
            parameters,
        )

    def elastic_moduli(
        self, density_id: str, compressional_id: str, shear_id: str
    ) -> GeomechanicsResult:
        self._require_current_dataset()
        density = self._curve(density_id)
        compressional = self._curve(compressional_id)
        shear = self._curve(shear_id)
        if compressional_id == shear_id or _names(compressional) & _S_NAMES or _names(shear) & _P_NAMES:
            raise GeomechanicsInputError("wave_types")
        result = calculate_dynamic_elastic_moduli(
            _convert(density.values, density.metadata.unit, "kg/m3"),
            self._velocity(compressional), self._velocity(shear),
        )
        return self._publish(
            "calculation:geomechanics.dynamic-elastic:1:", {
                "GEO_EDYN": (result.young_modulus_gpa, "GPa", "Dynamic Young modulus"),
                "GEO_GDYN": (result.shear_modulus_gpa, "GPa", "Dynamic shear modulus"),
                "GEO_KDYN": (result.bulk_modulus_gpa, "GPa", "Dynamic bulk modulus"),
                "GEO_NUDYN": (result.poisson_ratio, "1", "Dynamic Poisson ratio"),
            },
            {
                "bulk_density": _curve_record(density),
                "compressional": _curve_record(compressional),
                "shear": _curve_record(shear),
            },
            {"model": "isotropic-dynamic"},
        )

    def import_formation_pressure(
        self,
        path: Path,
        tvd_id: str,
        *,
        datum: str,
        maximum_offset_m: float,
    ) -> GeomechanicsResult:
        self._require_current_dataset()
        datum = self._datum(datum)
        tvd, tvd_record = self._tvd(tvd_id, datum)
        observed = load_pressure_observations(path)
        basis = observed[0].basis
        for curve in self.dataset.curves.values():
            if not curve.metadata.provenance.startswith(PRESSURE_OBSERVATION_PREFIX):
                continue
            try:
                stored = json.loads(curve.metadata.provenance.removeprefix(PRESSURE_OBSERVATION_PREFIX))
                compatible = (
                    stored["parameters"]["datum"].casefold() == datum.casefold()
                    and stored["parameters"]["basis"] == basis
                    and stored["inputs"]["tvd"] == tvd_record
                )
            except (ValueError, KeyError, TypeError, AttributeError):
                compatible = False
            if not compatible:
                raise GeomechanicsInputError("pressure_basis_conflict")
        aligned = align_pressure_observations(
            observed, np.where(np.isfinite(self.dataset.depth), tvd, np.nan),
            datum=datum, maximum_offset_m=maximum_offset_m,
        )
        outputs: dict[str, tuple[NDArray[np.float64], str, str]] = {}
        for row in aligned:
            if row.observation.quality != "accepted" or row.sample_index is None:
                continue
            method = row.observation.method
            mnemonic = f"GEO_POBS_{method}"
            if mnemonic not in outputs:
                outputs[mnemonic] = (
                    np.full(tvd.shape, np.nan), "MPa",
                    f"Measured formation pressure {method} ({row.observation.basis})",
                )
            outputs[mnemonic][0][row.sample_index] = row.pressure_mpa
        if not outputs:
            raise GeomechanicsInputError("no_accepted_pressure")
        measurements = [asdict(row) for row in aligned]
        # Keep the original record shape for older readers when importing legacy CSVs.
        for measurement in measurements:
            if measurement["observation"]["reservoir_state"] is None:
                del measurement["observation"]["reservoir_state"]
        return self._publish(
            PRESSURE_OBSERVATION_PREFIX,
            outputs,
            {"tvd": tvd_record, "measurements": measurements},
            {"datum": datum, "basis": basis, "maximum_offset_m": maximum_offset_m, "file": path.name},
            observation_count=len(aligned),
        )

    @staticmethod
    def _velocity(curve: CurveData) -> NDArray[np.float64]:
        unit = curve.metadata.unit
        if _UOM.conversion(unit, "m/s") is not None:
            return _convert(curve.values, unit, "m/s")
        slowness = _convert(curve.values, unit, "s/m")
        valid = np.isfinite(slowness) & (slowness > 0.0)
        with np.errstate(over="ignore"):
            return np.divide(1.0, slowness, out=np.full_like(slowness, np.nan), where=valid)

    def _publish(
        self,
        provenance_prefix: str,
        outputs: dict[str, tuple[NDArray[np.float64], str, str]],
        sources: dict[str, object],
        parameters: dict[str, object],
        *,
        observation_count: int | None = None,
    ) -> GeomechanicsResult:
        self._require_current_dataset()
        index = self.dataset.active_index
        sample_counts = [
            int(np.count_nonzero(np.isfinite(values))) for values, _, _ in outputs.values()
        ]
        valid_samples = min(sample_counts) if observation_count is None else sum(sample_counts)
        if valid_samples == 0:
            raise GeomechanicsInputError("no_valid_result")
        for mnemonic in outputs:
            matches = [curve for curve in self.dataset.curves.values() if mnemonic in _names(curve)]
            if matches and observation_count is not None:
                raise GeomechanicsInputError("pressure_already_exists", mnemonic=mnemonic)
            if len(matches) > 1 or (
                matches and not matches[0].metadata.provenance.startswith(provenance_prefix)
            ):
                raise GeomechanicsInputError("output_conflict", mnemonic=mnemonic)
        provenance = provenance_prefix + json.dumps(
            {
                "dataset_id": self.dataset.dataset_id,
                "active_index": _source_record(
                    index.index_id, index.unit, index.values, kind=index.index_type.value,
                ),
                "inputs": sources,
                "parameters": parameters,
                "valid_samples": valid_samples,
            },
            ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"),
        )
        total_samples = self.dataset.depth.size if observation_count is None else observation_count
        if provenance_prefix == SURVEY_TVD_PREFIX:
            previous = self.dataset.curve_by_mnemonic(SURVEY_TVD_MNEMONIC)
            if (
                previous is not None
                and previous.metadata.provenance == provenance
                and survey_tvd_datum(self.dataset, previous) is not None
            ):
                return GeomechanicsResult(tuple(outputs), valid_samples, total_samples)
        for mnemonic, (values, unit, description) in outputs.items():
            curve = self.dataset.upsert_curve(
                mnemonic, values, unit=unit, description=description, provenance=provenance,
            )
            curve.metadata = replace(curve.metadata, unit=unit, provenance=provenance)
        self.session.dirty = True
        return GeomechanicsResult(tuple(outputs), valid_samples, total_samples)
