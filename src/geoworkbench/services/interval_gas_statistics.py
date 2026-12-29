from __future__ import annotations

from dataclasses import dataclass
from html import escape
import re

import numpy as np

from geoworkbench.catalogs.sensors import normalize_unit
from geoworkbench.domain.models import CurveData, Dataset
from geoworkbench.services.hydrocarbon_interpretation_modes import (
    HydrocarbonCandidateInterval,
    HydrocarbonInterpretationReport,
)
from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.parameter_labels import localized_curve_name
from geoworkbench.services.las_parameter_resolver import concentration_scale_to_percent


_RAW_TOTAL_NAMES = (
    "TG_CALC",
    "TOTAL_GAS_CALC",
    "TG",
    "TGAS",
    "TOTALGAS",
    "TOTAL_GAS",
    "SUM_GAS",
    "СУММА_ГАЗОВ",
)
# Only these explicitly normalized channel identities may be described as
# drilling-normalized gas. TG_CALC / OPUS_TG_PCT are NOT normalization.
_NORMALIZED_GAS_NAMES = frozenset({
    "TG_NORM_CALC", "TG_NORM", "NORMALIZED_TOTAL_GAS",
    "TOTAL_GAS_NORM", "NORM_TG", "TGNORM",
    "C1_NORM_REF", "C1_NORM",
})


def is_normalized_primary_gas(mnemonic: str | None) -> bool:
    """Recognize normalization by the selected curve, never by report column position."""
    if not mnemonic:
        return False
    for candidate in mnemonic.split("|"):
        value = candidate.strip().upper()
        for prefix in ("SERVER:", "LOCAL-CALCULATION:"):
            if value.startswith(prefix):
                value = value[len(prefix):]
        if value in _NORMALIZED_GAS_NAMES:
            return True
    return False


_EPS = np.finfo(np.float64).eps


@dataclass(frozen=True, slots=True)
class IntervalCurveStatistics:
    mnemonic: str
    unit: str
    minimum: float | None
    mean: float | None
    median: float | None
    maximum: float | None
    background: float | None
    valid_count: int
    positive_count: int

    @property
    def has_values(self) -> bool:
        return self.valid_count > 0

    @property
    def is_zero_only(self) -> bool:
        return self.has_values and self.positive_count == 0


@dataclass(frozen=True, slots=True)
class CandidateIntervalGasStatistics:
    primary: IntervalCurveStatistics | None
    raw_total: IntervalCurveStatistics | None
    components: tuple[IntervalCurveStatistics, ...]
    dexp: IntervalCurveStatistics | None


class IntervalGasStatisticsIndex:
    """Reusable interval-statistics index for many intervals of one dataset.

    Large geology reports can contain thousands of sampling intervals. Rebuilding
    a full-depth mask and whole-well background for every row becomes quadratic
    in practice. This index resolves curves once, keeps depth-sorted aligned
    arrays, caches whole-well backgrounds, and uses binary depth lookups so each
    request touches only samples inside the requested interval.
    """

    def __init__(self, dataset: Dataset) -> None:
        self.dataset = dataset
        source_depth = np.asarray(dataset.depth, dtype=np.float64)
        source_indexes = np.flatnonzero(np.isfinite(source_depth))
        if source_indexes.size:
            order = np.argsort(source_depth[source_indexes], kind="stable")
            self._source_indexes = source_indexes[order]
            self._depth = source_depth[self._source_indexes]
        else:
            self._source_indexes = np.array([], dtype=np.int64)
            self._depth = np.array([], dtype=np.float64)
        self._raw_curve = _find_curve(dataset, _RAW_TOTAL_NAMES)
        self._components = _component_curves(dataset)
        self._dexp_curve = _find_curve(dataset, ("DEXPC", "DEXP"))
        self._ordered_values_cache: dict[str, np.ndarray | None] = {}
        self._background_cache: dict[tuple[str, bool], float | None] = {}
        self._component_sum = self._build_component_sum_array()

    def build(
        self,
        top_depth: float,
        bottom_depth: float,
        *,
        primary_mnemonic: str | None = None,
    ) -> CandidateIntervalGasStatistics:
        left, right = self._bounds(top_depth, bottom_depth)
        primary_curve = (
            _find_curve(self.dataset, (primary_mnemonic,))
            if primary_mnemonic
            else None
        )
        raw_curve = self._raw_curve
        if primary_curve is not None and raw_curve is not None:
            if primary_curve.metadata.curve_id == raw_curve.metadata.curve_id:
                raw_curve = None
        return CandidateIntervalGasStatistics(
            self._curve_stats(primary_curve, left, right, gas=True),
            self._curve_stats(raw_curve, left, right, gas=True),
            tuple(
                item
                for curve in self._components
                if (item := self._curve_stats(curve, left, right, gas=False))
                is not None
            ),
            self._curve_stats(self._dexp_curve, left, right, gas=False),
        )

    def build_component_sum(
        self,
        top_depth: float,
        bottom_depth: float,
    ) -> IntervalCurveStatistics | None:
        prepared = self._component_sum
        if prepared is None:
            return None
        mnemonic, unit, values = prepared
        left, right = self._bounds(top_depth, bottom_depth)
        return self._stats_from_ordered(
            mnemonic,
            unit,
            values,
            left,
            right,
            gas=False,
            background_key=("__component_sum__", False),
        )

    def _bounds(self, top_depth: float, bottom_depth: float) -> tuple[int, int]:
        if not self._depth.size:
            return 0, 0
        low = min(float(top_depth), float(bottom_depth))
        high = max(float(top_depth), float(bottom_depth))
        left = int(np.searchsorted(self._depth, low, side="left"))
        right = int(np.searchsorted(self._depth, high, side="right"))
        return left, right

    def _ordered_values(self, curve: CurveData) -> np.ndarray | None:
        curve_id = curve.metadata.curve_id
        if curve_id in self._ordered_values_cache:
            return self._ordered_values_cache[curve_id]
        values = np.asarray(curve.values, dtype=np.float64)
        source_depth = np.asarray(self.dataset.depth, dtype=np.float64)
        ordered = (
            values[self._source_indexes]
            if values.shape == source_depth.shape
            else None
        )
        self._ordered_values_cache[curve_id] = ordered
        return ordered

    def _curve_stats(
        self,
        curve: CurveData | None,
        left: int,
        right: int,
        *,
        gas: bool,
    ) -> IntervalCurveStatistics | None:
        if curve is None:
            return None
        mnemonic = curve.metadata.canonical_mnemonic or curve.metadata.original_mnemonic
        unit = curve.metadata.unit or ""
        values = self._ordered_values(curve)
        if values is None:
            return IntervalCurveStatistics(
                mnemonic, unit, None, None, None, None, None, 0, 0
            )
        return self._stats_from_ordered(
            mnemonic,
            unit,
            values,
            left,
            right,
            gas=gas,
            background_key=(curve.metadata.curve_id, gas),
        )

    def _stats_from_ordered(
        self,
        mnemonic: str,
        unit: str,
        values: np.ndarray,
        left: int,
        right: int,
        *,
        gas: bool,
        background_key: tuple[str, bool] | None,
    ) -> IntervalCurveStatistics:
        window = values[left:right]
        interval = window[np.isfinite(window)]
        minimum = float(np.min(interval)) if interval.size else None
        mean = float(np.mean(interval)) if interval.size else None
        median = float(np.median(interval)) if interval.size else None
        maximum = float(np.max(interval)) if interval.size else None
        if background_key is not None and background_key in self._background_cache:
            background = self._background_cache[background_key]
        else:
            whole = values[np.isfinite(values)]
            if gas:
                whole = whole[whole >= 0.0]
            background = None
            if whole.size:
                background = (
                    float(np.expm1(np.median(np.log1p(whole))))
                    if gas
                    else float(np.median(whole))
                )
            if background_key is not None:
                self._background_cache[background_key] = background
        return IntervalCurveStatistics(
            mnemonic,
            unit,
            minimum,
            mean,
            median,
            maximum,
            background,
            int(interval.size),
            int(np.count_nonzero(interval > _EPS)),
        )

    def _build_component_sum_array(
        self,
    ) -> tuple[str, str, np.ndarray] | None:
        curves = self._components
        if not curves:
            return None
        source_units = tuple((curve.metadata.unit or "").strip() for curve in curves)
        normalized_units = {normalize_unit(unit).casefold() for unit in source_units}
        arrays = [self._ordered_values(curve) for curve in curves]
        if any(values is None for values in arrays):
            empty = np.full(self._depth.shape, np.nan, dtype=np.float64)
            return (
                "SUM_COMPONENTS",
                source_units[0] if len(normalized_units) == 1 else "",
                empty,
            )
        numeric_arrays = [values for values in arrays if values is not None]
        if len(normalized_units) == 1:
            unit = source_units[0]
            converted = numeric_arrays
        else:
            raw_scales = tuple(
                concentration_scale_to_percent(unit) for unit in source_units
            )
            known_scales = {scale for scale in raw_scales if scale is not None}
            if any(scale is None for scale in raw_scales):
                unknown_units = tuple(
                    unit
                    for unit, scale in zip(source_units, raw_scales, strict=True)
                    if scale is None
                )
                if len(known_scales) != 1 or any(unit for unit in unknown_units):
                    return None
            inferred_scale = next(iter(known_scales), None)
            scales = tuple(
                scale if scale is not None else inferred_scale
                for scale in raw_scales
            )
            unit = "%vol"
            converted = []
            for values, scale in zip(numeric_arrays, scales, strict=True):
                if scale is None:
                    return None
                converted.append(values * scale)
        matrix = np.vstack(converted)
        valid = np.all(np.isfinite(matrix), axis=0)
        summed = np.full(self._depth.shape, np.nan, dtype=np.float64)
        summed[valid] = np.sum(matrix[:, valid], axis=0)
        return "SUM_COMPONENTS", unit, summed


def build_candidate_interval_statistics(
    dataset: Dataset,
    candidate: HydrocarbonCandidateInterval,
) -> CandidateIntervalGasStatistics:
    return build_interval_statistics(
        dataset,
        candidate.top_depth,
        candidate.bottom_depth,
        primary_mnemonic=candidate.primary_mnemonic,
    )


def build_interval_statistics(
    dataset: Dataset,
    top_depth: float,
    bottom_depth: float,
    *,
    primary_mnemonic: str | None = None,
) -> CandidateIntervalGasStatistics:
    depth = np.asarray(dataset.depth, dtype=np.float64)
    mask = (
        np.isfinite(depth)
        & (depth >= min(top_depth, bottom_depth))
        & (depth <= max(top_depth, bottom_depth))
    )
    primary_curve = _find_curve(dataset, (primary_mnemonic,)) if primary_mnemonic else None
    primary = _curve_stats(primary_curve, depth, mask, gas=True)
    raw_curve = _find_curve(dataset, _RAW_TOTAL_NAMES)
    if primary_curve is not None and raw_curve is not None:
        if primary_curve.metadata.curve_id == raw_curve.metadata.curve_id:
            raw_curve = None
    raw_total = _curve_stats(raw_curve, depth, mask, gas=True)

    components: list[IntervalCurveStatistics] = []
    for curve in _component_curves(dataset):
        item = _curve_stats(curve, depth, mask, gas=False)
        if item is not None:
            components.append(item)

    dexp = _curve_stats(_find_curve(dataset, ("DEXPC", "DEXP")), depth, mask, gas=False)
    return CandidateIntervalGasStatistics(primary, raw_total, tuple(components), dexp)


def build_interval_component_sum_statistics(
    dataset: Dataset,
    top_depth: float,
    bottom_depth: float,
) -> IntervalCurveStatistics | None:
    """Return a row-wise sum of every resolved hydrocarbon gas component.

    A common source unit is preserved when all component units match. Mixed known
    concentration units are converted to percent by volume before summation. An
    incompatible mixed-unit set returns ``None`` instead of adding incomparable values.
    Only rows where every selected component is finite contribute to the statistics.
    """

    curves = _component_curves(dataset)
    if not curves:
        return None
    depth = np.asarray(dataset.depth, dtype=np.float64)
    mask = (
        np.isfinite(depth)
        & (depth >= min(top_depth, bottom_depth))
        & (depth <= max(top_depth, bottom_depth))
    )
    source_units = tuple((curve.metadata.unit or "").strip() for curve in curves)
    normalized_units = {normalize_unit(unit).casefold() for unit in source_units}
    arrays = [np.asarray(curve.values, dtype=np.float64) for curve in curves]
    if any(values.shape != depth.shape for values in arrays):
        return IntervalCurveStatistics(
            "SUM_COMPONENTS",
            source_units[0] if len(normalized_units) == 1 else "",
            None,
            None,
            None,
            None,
            None,
            0,
            0,
        )
    if len(normalized_units) == 1:
        unit = source_units[0]
        converted = arrays
    else:
        raw_scales = tuple(concentration_scale_to_percent(unit) for unit in source_units)
        known_scales = {scale for scale in raw_scales if scale is not None}
        if any(scale is None for scale in raw_scales):
            unknown_units = tuple(
                unit
                for unit, scale in zip(source_units, raw_scales, strict=True)
                if scale is None
            )
            if len(known_scales) != 1 or any(unit for unit in unknown_units):
                return None
        inferred_scale = next(iter(known_scales), None)
        scales = tuple(
            scale if scale is not None else inferred_scale for scale in raw_scales
        )
        unit = "%vol"
        converted = []
        for values, scale in zip(arrays, scales, strict=True):
            if scale is None:
                return None
            converted.append(values * scale)
    matrix = np.vstack(converted)
    valid = np.all(np.isfinite(matrix), axis=0)
    summed = np.full(depth.shape, np.nan, dtype=np.float64)
    summed[valid] = np.sum(matrix[:, valid], axis=0)
    return _stats_from_values(
        "SUM_COMPONENTS",
        unit,
        summed,
        depth,
        mask,
        gas=False,
    )


def _component_curves(dataset: Dataset) -> tuple[CurveData, ...]:
    components: list[CurveData] = []
    for name in ("C1", "C2", "C3", "IC4", "NC4", "IC5", "NC5"):
        curve = _find_curve(dataset, (name,))
        if curve is not None:
            components.append(curve)
    for total, iso, normal in (("C4", "IC4", "NC4"), ("C5", "IC5", "NC5")):
        if any(_component_name(item.metadata.original_mnemonic) in {iso, normal} for item in components):
            continue
        curve = _find_curve(dataset, (total,))
        if curve is not None:
            components.append(curve)
    return tuple(components)


def enhanced_fluid_hypothesis_basis(
    base_text: str,
    candidate: HydrocarbonCandidateInterval,
    statistics: CandidateIntervalGasStatistics,
    language: AppLanguage = AppLanguage.RU,
    *, include_statistics: bool = True,
) -> str:
    labels = _labels(language)
    cleaned = base_text.strip()
    if candidate.interval_wetness is not None and abs(candidate.interval_wetness) <= _EPS:
        cleaned = f"{labels['interval_zero']} {cleaned}".strip()
    summary = interval_gas_summary(statistics, language) if include_statistics else ""
    return " ".join(part for part in (summary, cleaned) if part)


def interval_gas_summary(
    statistics: CandidateIntervalGasStatistics,
    language: AppLanguage = AppLanguage.RU,
) -> str:
    labels = _labels(language)
    parts: list[str] = []
    if statistics.raw_total is not None:
        parts.append(
            _curve_summary(statistics.raw_total, labels["raw"], labels, language)
        )
    if statistics.primary is not None:
        parts.append(
            _curve_summary(statistics.primary, _primary_gas_label(statistics.primary, labels), labels, language)
        )
    if statistics.components:
        parts.append(
            f"{labels['absolute']}: "
            + absolute_gas_components_summary(statistics.components, language)
        )
    if statistics.dexp is not None and statistics.dexp.has_values:
        parts.append(_stat_triplet(statistics.dexp, labels, language))
    return ". ".join(parts) + ("." if parts else "")


def interval_measurement_rows(
    stats: CandidateIntervalGasStatistics, language: AppLanguage,
) -> tuple[tuple[str, ...], tuple[tuple[str, ...], ...]]:
    """Use one unit per channel. Collapse constant columns only on exact equality."""
    labels = _labels(language)
    name, unit, constant = {
        AppLanguage.RU: ("Компонент газа", "Ед. изм.", "Значение (мин = макс)"),
        AppLanguage.KK: ("Газ компоненті", "Өлшем бірлігі", "Мәні (мин = макс)"),
        AppLanguage.EN: ("Gas component", "Unit", "Value (min = max)"),
    }[language]
    items: list[tuple[str, IntervalCurveStatistics]] = []
    for component in sorted(stats.components, key=lambda c: _component_sort_key(_component_name(c.mnemonic))):
        items.append((_display_parameter_name(_component_name(component.mnemonic), language), component))
    fixed = all(item.minimum == item.maximum for _, item in items)
    columns = (constant,) if fixed else tuple(labels[k].capitalize() for k in ("minimum", "mean", "maximum"))
    rows = []
    for title, item in items:
        values = (item.minimum,) if fixed else (item.minimum, item.mean, item.maximum)
        display_unit = item.unit or "—"
        rows.append((title, display_unit, *(_number(value) for value in values)))
    return (name, unit, *columns), tuple(rows)


def absolute_gas_components_summary(
    items: tuple[IntervalCurveStatistics, ...],
    language: AppLanguage = AppLanguage.RU,
) -> str:
    labels = _labels(language)
    if not items:
        return labels["no_data"]
    ordered = sorted(items, key=lambda item: _component_sort_key(_component_name(item.mnemonic)))
    return "; ".join(_stat_triplet(item, labels, language) for item in ordered)


def interval_gas_table_html(
    report: HydrocarbonInterpretationReport,
    statistics: tuple[CandidateIntervalGasStatistics, ...],
    language: AppLanguage = AppLanguage.RU,
) -> str:
    if not report.candidates:
        return ""
    labels = _labels(language)
    primary = next((item.primary for item in statistics if item.primary is not None), None)
    rows = "".join(
        "<tr>"
        f"<td>{candidate.top_depth:.2f}-{candidate.bottom_depth:.2f} {escape(report.depth_unit)}</td>"
        f"<td>{_curve_html(item.raw_total, labels, language)}</td>"
        f"<td>{_curve_html(item.primary, labels, language)}</td>"
        f"<td>{escape(absolute_gas_components_summary(item.components, language))}</td>"
        f"<td>{escape(_dexp_text(item.dexp, labels))}</td>"
        "</tr>"
        for candidate, item in zip(report.candidates, statistics, strict=False)
    )
    return (
        f"<h2>{escape(labels['title'])}</h2>"
        f"<p><small>{escape(labels['zero_note'])}</small></p>"
        "<table><thead><tr>"
        f"<th>{escape(labels['interval'])}</th><th>{escape(labels['raw'])}</th>"
        f"<th>{escape(_primary_gas_label(primary, labels))}</th><th>{escape(labels['absolute'])}</th><th>DEXP</th>"
        f"</tr></thead><tbody>{rows}</tbody></table>"
    )

def manual_section_heading(language: AppLanguage) -> str:
    return _labels(language)["manual"]


def _curve_stats(
    curve: CurveData | None,
    depth: np.ndarray,
    mask: np.ndarray,
    *,
    gas: bool,
) -> IntervalCurveStatistics | None:
    if curve is None:
        return None
    return _stats_from_values(
        curve.metadata.canonical_mnemonic or curve.metadata.original_mnemonic,
        curve.metadata.unit or "",
        np.asarray(curve.values, dtype=np.float64),
        depth,
        mask,
        gas=gas,
    )


def _stats_from_values(
    mnemonic: str,
    unit: str,
    values: np.ndarray,
    depth: np.ndarray,
    mask: np.ndarray,
    *,
    gas: bool,
) -> IntervalCurveStatistics:
    if values.shape != depth.shape:
        return IntervalCurveStatistics(mnemonic, unit, None, None, None, None, None, 0, 0)
    interval = values[mask & np.isfinite(values)]
    minimum = float(np.min(interval)) if interval.size else None
    mean = float(np.mean(interval)) if interval.size else None
    median = float(np.median(interval)) if interval.size else None
    maximum = float(np.max(interval)) if interval.size else None
    all_mask = np.isfinite(depth) & np.isfinite(values)
    if gas:
        all_mask &= values >= 0.0
    all_values = values[all_mask]
    background = None
    if all_values.size:
        background = (
            float(np.expm1(np.median(np.log1p(all_values))))
            if gas
            else float(np.median(all_values))
        )
    return IntervalCurveStatistics(
        mnemonic,
        unit,
        minimum,
        mean,
        median,
        maximum,
        background,
        int(interval.size),
        int(np.count_nonzero(interval > _EPS)),
    )


def _find_curve(dataset: Dataset, names: tuple[str | None, ...]) -> CurveData | None:
    wanted = {_normalize(name) for name in names if name}
    for name in names:
        if name and (curve := dataset.curve_by_mnemonic(name)) is not None:
            return curve
    for curve in dataset.curves.values():
        aliases = {
            _normalize(curve.metadata.original_mnemonic),
            _normalize(curve.metadata.canonical_mnemonic or ""),
        }
        if wanted & aliases:
            return curve
    return None


def _primary_gas_label(
    item: IntervalCurveStatistics | None,
    labels: dict[str, str],
) -> str:
    return labels["normalized"] if item is not None and is_normalized_primary_gas(item.mnemonic) else labels["primary"]


def _curve_summary(
    item: IntervalCurveStatistics,
    label: str,
    labels: dict[str, str],
    language: AppLanguage,
) -> str:
    units = "норм. ед." if language is AppLanguage.RU and item.unit == "normalized gas units" else item.unit
    unit = f" [{units}]" if units else ""
    name = _display_parameter_name(item.mnemonic, language)
    if label == labels["normalized"]:
        name = ""
    else:
        name = " " + name
    if not item.has_values:
        return f"{label}{name}{unit}: {labels['no_data']}"
    return f"{label}{name}{unit}: {_statistics_text(item, labels)}"


def _curve_html(
    item: IntervalCurveStatistics | None,
    labels: dict[str, str],
    language: AppLanguage,
) -> str:
    if item is None or not item.has_values:
        return "-"
    unit = f" {escape(item.unit)}" if item.unit else ""
    name = _display_parameter_name(item.mnemonic, language)
    return (
        f"<b>{escape(name)}</b>{unit}<br>"
        f"{escape(_statistics_text(item, labels))}"
    )


def _components_text(
    items: tuple[IntervalCurveStatistics, ...],
    labels: dict[str, str],
    language: AppLanguage = AppLanguage.RU,
) -> str:
    if not items:
        return labels["no_data"]
    ordered = sorted(items, key=lambda item: _component_sort_key(_component_name(item.mnemonic)))
    return "; ".join(_stat_triplet(item, labels, language) for item in ordered)


def _dexp_text(item: IntervalCurveStatistics | None, labels: dict[str, str]) -> str:
    if item is None or not item.has_values:
        return labels["no_data"]
    return _statistics_text(item, labels)


def _statistics_text(item: IntervalCurveStatistics, labels: dict[str, str]) -> str:
    return (
        f"{labels['minimum']} {_number(item.minimum)}; "
        f"{labels['mean']} {_number(item.mean)}; "
        f"{labels['maximum']} {_number(item.maximum)}"
    )


def _stat_triplet(
    item: IntervalCurveStatistics,
    labels: dict[str, str],
    language: AppLanguage,
) -> str:
    unit = f" [{item.unit}]" if item.unit else ""
    name = _display_parameter_name(_component_name(item.mnemonic), language)
    return f"{name}{unit}: {_statistics_text(item, labels)}"


def _display_parameter_name(mnemonic: str, language: AppLanguage) -> str:
    readable = localized_curve_name(mnemonic, language=language)
    if not readable or readable.casefold() == mnemonic.casefold():
        return mnemonic
    return f"{readable} ({mnemonic})"


def _component_name(mnemonic: str) -> str:
    normalized = _normalize(mnemonic)
    for name in ("IC4", "NC4", "IC5", "NC5", "C1", "C2", "C3", "C4", "C5"):
        if name in normalized:
            return name
    return mnemonic


def _component_sort_key(name: str) -> tuple[int, str]:
    order = {"C1": 0, "C2": 1, "C3": 2, "IC4": 3, "NC4": 4, "C4": 5, "IC5": 6, "NC5": 7, "C5": 8}
    return order.get(name, 99), name

def _normalize(value: str) -> str:
    return re.sub(r"[^0-9A-ZА-ЯЁ]+", "", value.upper())


def _family(mnemonic: str) -> str:
    normalized = _normalize(mnemonic)
    return next((name for name in ("C1", "C2", "C3", "C4", "C5") if name in normalized), mnemonic)


def _range(item: IntervalCurveStatistics) -> str:
    return f"{_number(item.minimum)}-{_number(item.maximum)}"


def _number(value: float | None) -> str:
    return "-" if value is None or not np.isfinite(value) else f"{value:.6g}"


def _drop_sentence(text: str) -> str:
    position = text.find(". ")
    return "" if position < 0 else text[position + 2 :].lstrip()


def _labels(language: AppLanguage) -> dict[str, str]:
    if language is AppLanguage.RU:
        return {
            "raw": "Исходный общий газ",
            "normalized": "Нормализованный газ",
            "primary": "Основная газовая кривая",
            "absolute": "Абсолютный газ",
            "minimum": "мин",
            "mean": "среднее",
            "maximum": "макс",
            "no_data": "нет данных",
            "interval_zero": (
                "В интервале C2-C5 не зарегистрированы выше нуля; это не доказывает "
                "отсутствие углеводородов без проверки общего газа и качества данных."
            ),
            "title": "Газ по интервалам: минимум, среднее и максимум",
            "zero_note": (
                "0 — реальное нулевое измерение; '-' — нет подходящей кривой или отсчётов."
            ),
            "interval": "Интервал",
            "manual": "Интервалы, подтверждённые геологом",
        }
    if language is AppLanguage.KK:
        return {
            "raw": "Бастапқы жалпы газ",
            "normalized": "Нормаланған газ",
            "primary": "Негізгі газ қисығы",
            "absolute": "Абсолюттік газ",
            "minimum": "ең аз",
            "mean": "орташа",
            "maximum": "ең көп",
            "no_data": "дерек жоқ",
            "interval_zero": (
                "Аралықта C2-C5 нөлден жоғары тіркелмеген; жалпы газ бен дерек сапасын "
                "тексермей, бұл көмірсутектердің жоқ екенін дәлелдемейді."
            ),
            "title": "Аралықтар бойынша газ: ең аз, орташа және ең көп",
            "zero_note": "0 — нақты нөлдік өлшем; '-' — сәйкес қисық немесе есеп жоқ.",
            "interval": "Аралық",
            "manual": "Геолог растаған аралықтар",
        }
    return {
        "raw": "Raw total gas",
        "normalized": "Normalized gas",
        "primary": "Primary gas curve",
        "absolute": "Absolute gas",
        "minimum": "min",
        "mean": "mean",
        "maximum": "max",
        "no_data": "no data",
        "interval_zero": (
            "C2-C5 were not recorded above zero in the interval; this does not prove "
            "hydrocarbon absence without total-gas and data-quality review."
        ),
        "title": "Gas by interval: minimum, mean, and maximum",
        "zero_note": "0 is an actual zero measurement; '-' means no suitable curve or samples.",
        "interval": "Interval",
        "manual": "Geologist-confirmed intervals",
    }


__all__ = [
    "CandidateIntervalGasStatistics",
    "IntervalCurveStatistics",
    "IntervalGasStatisticsIndex",
    "build_candidate_interval_statistics",
    "build_interval_component_sum_statistics",
    "build_interval_statistics",
    "absolute_gas_components_summary",
    "enhanced_fluid_hypothesis_basis",
    "interval_gas_summary",
    "is_normalized_primary_gas",
    "interval_gas_table_html",
    "manual_section_heading",
]
