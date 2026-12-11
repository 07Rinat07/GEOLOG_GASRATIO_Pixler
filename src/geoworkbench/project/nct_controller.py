from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from hashlib import sha256
import json

import numpy as np

from geoworkbench.calculations.normal_compaction import (
    DepthSpan,
    NormalCompactionConfig,
    NormalCompactionResult,
    calculate_normal_compaction_trend,
)
from geoworkbench.domain.models import CalculationState, CurveData, Dataset, IndexRole, IndexType
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.drilling_mode import DrillingModeCode
from geoworkbench.services.uom_dictionary import QuantityClass, default_uom_dictionary


_NCT_PROVENANCE_PREFIX = "calculation:nct.linear:"
_NCT_MNEMONICS = ("NCT", "DEXPC_NCT", "NCT_QC")


def _samples_sha256(values: np.ndarray) -> str:
    return sha256(np.ascontiguousarray(values, dtype="<f8").data).hexdigest()


class NctExclusionReason(StrEnum):
    BIT = "bit"
    DRILLING_MODE = "drilling_mode"
    DATA_QUALITY = "data_quality"


@dataclass(frozen=True, slots=True)
class NctExclusion:
    top: float
    bottom: float
    reason: NctExclusionReason


@dataclass(slots=True)
class NctCalculationController:
    session: ProjectSession

    def corrected_sources(self) -> list[CurveData]:
        dataset = self.session.current_dataset
        if dataset is None:
            return []
        return [
            curve
            for curve in dataset.curves.values()
            if "dexpc"
            in (
                curve.metadata.original_mnemonic.casefold(),
                (curve.metadata.canonical_mnemonic or "").casefold(),
            )
        ]

    @staticmethod
    def _drilling_mode_curve(dataset: Dataset) -> CurveData | None:
        curve = dataset.curve_by_mnemonic("DRILL_MODE")
        if (
            curve is None
            or curve.state is not CalculationState.CURRENT
            or not curve.metadata.provenance.startswith("calculation:drilling-mode:")
            or curve.values.shape != dataset.active_index.values.shape
        ):
            return None
        return curve

    def drilling_mode_available(self) -> bool:
        dataset = self.session.current_dataset
        return dataset is not None and self._drilling_mode_curve(dataset) is not None

    def calculate(
        self,
        calibration_top: float,
        calibration_bottom: float,
        *,
        minimum_points: int = 3,
        additional_calibration_intervals: tuple[DepthSpan, ...] = (),
        exclusions: tuple[NctExclusion, ...] = (),
        exclude_not_drilling: bool = False,
        corrected_curve_id: str | None = None,
    ) -> NormalCompactionResult:
        dataset = self.session.current_dataset
        if dataset is None:
            raise RuntimeError("Сначала выберите набор данных")
        index = dataset.active_index
        if index.role is not IndexRole.DEPTH or index.index_type not in {
            IndexType.MD,
            IndexType.TVD,
            IndexType.TVDSS,
        }:
            raise ValueError("Для NCT выберите глубинную ось MD, TVD или TVDSS")
        dictionary = default_uom_dictionary()
        if index.unit and dictionary.resolve(index.unit).quantity_class is not QuantityClass.LENGTH:
            raise ValueError("Для NCT укажите единицу длины глубинной оси")

        sources = self.corrected_sources()
        if not sources:
            raise RuntimeError("Сначала рассчитайте скорректированную кривую DEXPC")
        corrected: CurveData | None
        if corrected_curve_id is None and len(sources) == 1:
            corrected = sources[0]
        else:
            corrected = next(
                (curve for curve in sources if curve.metadata.curve_id == corrected_curve_id),
                None,
            )
            if corrected is None:
                raise ValueError("Выберите источник DEXPC для калибровки NCT")
        if corrected.state not in {CalculationState.CURRENT, CalculationState.FROZEN}:
            raise ValueError("Перед калибровкой NCT пересчитайте устаревшую DEXPC")
        unit = (corrected.metadata.unit or "").strip().casefold()
        if unit not in {"", "-", "—", "dimensionless"} and (
            dictionary.resolve(unit).quantity_class is not QuantityClass.DIMENSIONLESS
        ):
            raise ValueError("Для калибровки NCT требуется безразмерная кривая DEXPC")

        for mnemonic in _NCT_MNEMONICS:
            existing = dataset.curve_by_mnemonic(mnemonic)
            if existing is not None and not existing.metadata.provenance.startswith(
                _NCT_PROVENANCE_PREFIX
            ):
                raise ValueError(f"Нельзя перезаписать существующую кривую: {mnemonic}")

        config = NormalCompactionConfig(
            calibration_top,
            calibration_bottom,
            minimum_points=minimum_points,
            additional_calibration_intervals=additional_calibration_intervals,
            exclusion_intervals=tuple((item.top, item.bottom) for item in exclusions),
        )
        mode = self._drilling_mode_curve(dataset) if exclude_not_drilling else None
        if exclude_not_drilling and mode is None:
            raise ValueError("Для исключения участков без бурения нужен актуальный DRILL_MODE")
        result = calculate_normal_compaction_trend(
            index.values,
            corrected.values,
            config,
            exclude_mask=None if mode is None else mode.values == DrillingModeCode.NOT_DRILLING,
        )
        provenance = (
            _NCT_PROVENANCE_PREFIX
            + "v2:"
            + json.dumps(
                {
                    "axis": {
                        "id": index.index_id,
                        "type": index.index_type.value,
                        "uom": index.unit,
                        "samples_sha256": _samples_sha256(index.values),
                    },
                    "calibration_intervals": config.calibration_intervals,
                    "exclusions": [
                        (item.top, item.bottom, item.reason.value) for item in exclusions
                    ],
                    "source_curve": {
                        "id": corrected.metadata.curve_id,
                        "version": corrected.version,
                        "mnemonic": corrected.metadata.original_mnemonic,
                        "uom": corrected.metadata.unit,
                        "samples_sha256": _samples_sha256(corrected.values),
                    },
                    "drilling_mode": None
                    if mode is None
                    else {
                        "id": mode.metadata.curve_id,
                        "version": mode.version,
                        "excluded_code": DrillingModeCode.NOT_DRILLING,
                        "samples_sha256": _samples_sha256(mode.values),
                    },
                    "fit_depth_range": result.fit_depth_range,
                    "minimum_points": minimum_points,
                    "calibration_points": result.calibration_points,
                    "extrapolated_points": result.extrapolated_points,
                    "excluded_points": result.excluded_points,
                    "slope": result.slope,
                    "intercept": result.intercept,
                    "rmse": result.rmse,
                },
                ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False,
            )
        )
        for mnemonic, values, output_unit, description in (
            ("NCT", result.trend, "dimensionless", "Нормальный тренд уплотнения DEXPC"),
            ("DEXPC_NCT", result.deviation, "dimensionless", "Отклонение DEXPC − NCT"),
            (
                "NCT_QC",
                result.quality_codes,
                "code",
                "Качество NCT: 1 — калибровка, 2 — внутри диапазона подгонки, "
                "3 — экстраполяция, 4 — исключено, 5 — нет DEXPC",
            ),
        ):
            curve = dataset.upsert_curve(
                mnemonic, values, unit=output_unit, description=description, provenance=provenance
            )
            curve.metadata = replace(
                curve.metadata, unit=output_unit, description=description, provenance=provenance
            )
        self.session.dirty = True
        return result
