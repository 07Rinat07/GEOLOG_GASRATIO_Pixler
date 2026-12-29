"""Shared approved object labels and card content for both presentation formats."""
from __future__ import annotations

from geoworkbench.domain.models import IndexType
from geoworkbench.printing.report_author_symbols import AUTHOR_SYMBOLS
from geoworkbench.services.interpretation_presentation_content import PresentationAnnotationCard
from geoworkbench.services.interpretation_presentation_intervals import PresentationReportInterval
from geoworkbench.services.interpretation_presentation_points import point_measurement_details
from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.fluid_phase_contract import fluid_hypothesis_phase_label

PRESENTATION_LABELS = {
    "ru": ("Обзор", "Карточка", "К обзору", "стр.", "Нет выбранных объектов"),
    "kk": ("Шолу", "Карточка", "Шолуға", "б.", "Таңдалған нысандар жоқ"),
    "en": ("Overview", "Card", "Back to overview", "p.", "No selected objects"),
}
_SOURCE_LABELS = {
    "ru": ("Источник", "кандидат по методике", "авторский интервал", "авторская отметка"),
    "kk": ("Дереккөз", "әдістеме бойынша үміткер", "авторлық аралық", "авторлық белгі"),
    "en": ("Source", "Method candidate", "Authored interval", "Authored annotation"),
}


_LEVELS = {
    "ru": {"high": "Выраженная аномалия", "medium": "Умеренная аномалия", "low": "Слабая аномалия"},
    "kk": {"high": "Айқын аномалия", "medium": "Орташа аномалия", "low": "Әлсіз аномалия"},
    "en": {"high": "Strong anomaly", "medium": "Moderate anomaly", "low": "Weak anomaly"},
}
_MARKS = {
    "ru": ("Текст", "Выноска", "Стрелка", "Выделенный интервал", "Примечание", "Символ"),
    "kk": ("Мәтін", "Түсіндірме", "Көрсеткі", "Белгіленген аралық", "Ескертпе", "Таңба"),
    "en": ("Text", "Callout", "Arrow", "Highlighted interval", "Remark", "Symbol"),
}
_FIELDS = {
    "ru": ("Кривая", "Нормализованный суммарный газ", "Отсчётов", "Максимум робастной Z-оценки",
           "Предварительная оценка флюида", "Интерпретация", "Тип интервала", "Комментарий"),
    "kk": ("Қисық", "Нормаланған жиынтық газ", "Өлшемдер саны", "Ең жоғары робасты Z-баға",
           "Флюидтің алдын ала бағасы", "Түсіндіру", "Аралық түрі", "Түсініктеме"),
    "en": ("Curve", "Normalized total gas", "Samples", "Maximum robust Z-score",
           "Preliminary fluid interpretation", "Interpretation", "Interval type", "Comment"),
}


def _interval_details(item: PresentationReportInterval, language: str) -> tuple[str, ...]:
    curve, gas, count, score, fluid, name, kind, comment = _FIELDS[language]
    fields = []
    if item.interpretation_name:
        fields.append(f"{name}: {item.interpretation_name}")
    if item.interval_type:
        fields.append(f"{kind}: {item.interval_type}")
    if item.primary_mnemonic:
        channel = gas if item.primary_mnemonic == "NORMALIZED_TOTAL_GAS" else item.primary_mnemonic
        fields.append(f"{curve}: {channel}")
    if item.sample_count is not None:
        fields.append(f"{count}: {item.sample_count}")
    if item.max_robust_z is not None:
        fields.append(f"{score}: {item.max_robust_z:.2f}")
    if item.fluid_hypothesis:
        phase = fluid_hypothesis_phase_label(item.fluid_hypothesis, AppLanguage(language))
        fields.extend(("", fluid, phase))
    if item.comment:
        fields.extend(("", comment, item.comment))
    return tuple(fields)


def presentation_object_text(
    item: PresentationReportInterval | PresentationAnnotationCard,
    unit: str,
    axis: IndexType,
    language: str,
) -> tuple[str, str]:
    source_label, candidate_label, interval_label, annotation_label = _SOURCE_LABELS[language]
    details: tuple[str | None, ...]
    if isinstance(item, PresentationReportInterval):
        source = candidate_label if item.source == "method_candidate" else interval_label
        title = item.label or item.object_id
        if item.source == "method_candidate":
            title = _LEVELS[language].get(title, title)
        depth = f"{item.top_depth} – {item.bottom_depth} {unit}"
        details = _interval_details(item, language)
    else:
        source = annotation_label
        annotation = item.annotation
        keys = ("text", "callout", "arrow", "interval_highlight", "remark", "symbol")
        title = dict(zip(keys, _MARKS[language], strict=True))[annotation.kind.value]
        if annotation.symbol_id is not None:
            # The catalogue name distinguishes textless marks at the same depth
            # without inventing geological significance or altering coordinates.
            symbol = next(spec for spec in AUTHOR_SYMBOLS if spec.symbol_id == annotation.symbol_id)
            title = f"{title} ({symbol.label(AppLanguage(language))})"
        depth = f"{annotation.top_depth} {unit}"
        if annotation.top_depth != annotation.bottom_depth:
            depth = f"{annotation.top_depth} – {annotation.bottom_depth} {unit}"
        details = tuple(value for value in (
            annotation.text, *point_measurement_details(item.measurements, item.requested_curve_keys, language),
        ) if value)
    card_lines = (title, f"{depth} ({axis.value.upper()})", f"{source_label}: {source}")
    return f"{title}\n{depth}", "\n".join((*card_lines, *(detail for detail in details if detail is not None)))

