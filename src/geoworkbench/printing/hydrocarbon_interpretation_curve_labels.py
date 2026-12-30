from __future__ import annotations

from geoworkbench.catalogs.sensors import active_sensor_catalog
from geoworkbench.domain.models import CurveData
from geoworkbench.services.hydrocarbon_interpretation import (
    HydrocarbonInterpretationReport,
)
from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.parameter_labels import localized_curve_name


_RU_CURVE_LABELS: dict[str, str] = {
    "TG_CALC": "Общий газ",
    "TG_NORM_CALC": "Нормализованный общий газ",
    "TG_NORM": "Нормализованный общий газ",
    "NORMALIZED_TOTAL_GAS": "Нормализованный общий газ",
    "TOTAL_GAS_NORM": "Нормализованный общий газ",
    "NORM_TG": "Нормализованный общий газ",
    "TGNORM": "Нормализованный общий газ",
    "WH": "Доля C2–C5 в сумме C1–C5",
    "BH": "Баланс лёгких и тяжёлых компонентов",
    "CH": "Отношение (C4 + C5) / C3",
    "C1_C2": "Отношение C1/C2",
    "C1_C3": "Отношение C1/C3",
    "C1_C4": "Отношение C1/C4",
    "C1_C5": "Отношение C1/C5",
    "DEXP": "D-exponent",
    "DEXPC": "Скорр. D-exponent",
    "NCT": "Тренд норм. уплотнения",
    "DEXPC_NCT": "DEXPC / тренд NCT",
    "OPUS3": "ОПУС-3",
    "OPUS4": "ОПУС-4",
    "OPUS_K1_3": "ОПУС K1-3",
    "OPUS_1_5": "ОПУС 1-5",
}

_EN_CURVE_LABELS: dict[str, str] = {
    "TG_CALC": "Total gas",
    "TG_NORM_CALC": "Normalized total gas",
    "TG_NORM": "Normalized total gas",
    "NORMALIZED_TOTAL_GAS": "Normalized total gas",
    "TOTAL_GAS_NORM": "Normalized total gas",
    "NORM_TG": "Normalized total gas",
    "TGNORM": "Normalized total gas",
    "WH": "C2–C5 share of C1–C5",
    "BH": "Light to heavy component ratio",
    "CH": "(C4 + C5) / C3 ratio",
    "C1_C2": "C1/C2 ratio",
    "C1_C3": "C1/C3 ratio",
    "C1_C4": "C1/C4 ratio",
    "C1_C5": "C1/C5 ratio",
    "DEXP": "D-exponent",
    "DEXPC": "Corrected D-exponent",
    "NCT": "Normal compaction trend",
    "DEXPC_NCT": "DEXPC / NCT",
}


def report_curve_label_hints(
    report: HydrocarbonInterpretationReport,
) -> dict[str, str]:
    """Map source-only evidence names to an unambiguous reported method channel."""

    hints: dict[str, str] = {}
    for method in report.methods:
        requested = tuple(
            _strip_source_prefix(str(item))
            for item in method.curve_mnemonics
            if str(item).strip()
        )
        available = tuple(
            _strip_source_prefix(str(item))
            for item in method.available_mnemonics
            if str(item).strip()
        )
        if len(requested) != 1 or len(available) != 1:
            continue
        source = available[0].strip().upper()
        canonical = requested[0].strip().upper()
        if source and canonical and source != canonical:
            hints[source] = canonical
    return hints


def curve_display_name(
    curve: CurveData,
    language: AppLanguage,
    *,
    canonical_hint: str | None = None,
) -> str:
    """Return a readable printed curve name, keeping mnemonics only as fallback."""

    metadata = curve.metadata
    original = metadata.original_mnemonic.strip()
    canonical = (metadata.canonical_mnemonic or "").strip()
    hint = (canonical_hint or "").strip()
    candidates = tuple(
        dict.fromkeys(
            item
            for item in (hint, canonical, original)
            if item
        )
    )

    labels = (
        _RU_CURVE_LABELS
        if language is AppLanguage.RU
        else _EN_CURVE_LABELS
        if language is AppLanguage.EN
        else {"WH": "C1–C5 құрамындағы C2–C5 үлесі", "BH": "Жеңіл және ауыр компоненттер қатынасы", "CH": "(C4 + C5) / C3 қатынасы"}
    )
    for candidate in candidates:
        label = labels.get(candidate.upper())
        if label:
            return label

    description = (metadata.description or "").strip()

    if language is AppLanguage.RU:
        catalog = active_sensor_catalog()
        semantic = metadata.semantic
        if semantic is not None and semantic.sensor_id:
            try:
                definition = catalog.definition(semantic.sensor_id)
            except KeyError:
                pass
            else:
                return definition.short_name_ru or definition.name_ru

        for candidate in candidates:
            match = catalog.match(
                candidate,
                description=description,
                unit=metadata.unit or "",
            )
            if match is not None:
                return match.definition.short_name_ru or match.definition.name_ru

    for candidate in candidates:
        readable = localized_curve_name(
            candidate,
            description=description,
            unit=metadata.unit or "",
            language=language,
        ).strip()
        if readable and readable.casefold() != candidate.casefold():
            return readable

    # Do not bypass the language-aware catalog fallback. The old direct
    # description path printed Russian LAS/vendor text in Kazakh/English PDFs.
    # A genuine Kazakh caption with Kazakh-specific letters is accepted by
    # localized_curve_name; unmapped text keeps its source mnemonic.
    fallback = localized_curve_name(
        hint or canonical or original,
        description=description,
        unit=metadata.unit or "",
        language=language,
    )
    if fallback == description and description.strip():
        return _compact_description(description)
    return fallback.replace("_", "/")


def _column_name(curve: CurveData, language: AppLanguage, canonical_hint: str | None) -> str | None:
    """Short names for narrow tracks. Keep source units and unknown channels intact."""
    meta = curve.metadata
    key = (canonical_hint or meta.canonical_mnemonic or meta.original_mnemonic).strip().upper()
    names: tuple[str, str, str] | None
    if key in {"TG", "TGAS", "TG_CALC", "TOTALGAS", "TOTAL_GAS"}:
        names = ("Общий газ", "Жалпы газ", "Total gas")
    elif key in {"TG_NORM_CALC", "TG_NORM", "NORMALIZED_TOTAL_GAS", "TOTAL_GAS_NORM", "NORM_TG", "TGNORM"}:
        names = ("Нормализованный газ", "Нормаланған газ", "Normalized gas")
    else:
        names = {
            "DEXP": ("D-экспонента", "D-көрсеткіші", "D-exponent"),
            "DEXPC": ("D-эксп. (корр.)", "Түзетілген D", "Corrected D"),
            "ROP": ("Скорость проходки", "Өту жылдамдығы", "Rate of Penetration"),
            "BIT": ("Диаметр долота", "Қашау диаметрі", "Bit diameter"),
            "BS": ("Диаметр долота", "Қашау диаметрі", "Bit diameter"),
        }.get(key)
        if names is None:
            return None
    return names[{AppLanguage.RU: 0, AppLanguage.KK: 1, AppLanguage.EN: 2}[language]]


def column_label(curve: CurveData, language: AppLanguage, hints: dict[str, str] | None = None) -> str:
    meta = curve.metadata
    hint = (hints or {}).get(meta.original_mnemonic.strip().upper())
    title = _column_name(curve, language, hint) or curve_display_name(
        curve, language, canonical_hint=hint,
    )
    units = meta.unit or ""
    if language is AppLanguage.RU:
        units = {"normalized gas units": "норм. ед.", "m/h": "м/ч", "mm": "мм"}.get(units, units)
    return f"{title}, {units}" if units else title


def curve_legend_text(
    curve: CurveData,
    low: float,
    high: float,
    language: AppLanguage,
    *,
    canonical_hint: str | None = None,
    source_name: str | None = None,
) -> str:
    label = _column_name(curve, language, canonical_hint) or curve_display_name(
        curve,
        language,
        canonical_hint=canonical_hint,
    )
    if source_name is not None:
        label = f"{label} · {source_name}"
    units = curve.metadata.unit
    if language is AppLanguage.RU:
        units = {"normalized gas units": "норм. ед.", "m/h": "м/ч", "mm": "мм"}.get(units or "", units)
    unit = f" [{units}]" if units else ""
    return f"{label}{unit}  p5={low:.4g}; p95={high:.4g}"


def _strip_source_prefix(value: str) -> str:
    stripped = value.strip()
    for prefix in ("server:", "local-calculation:"):
        if stripped.casefold().startswith(prefix):
            return stripped[len(prefix) :].strip()
    return stripped


def _compact_description(value: str, *, maximum: int = 42) -> str:
    text = " ".join(value.split())
    if len(text) <= maximum:
        return text
    return text[: maximum - 1].rstrip() + "…"


__all__ = [
    "curve_display_name",
    "curve_legend_text",
    "report_curve_label_hints",
]
