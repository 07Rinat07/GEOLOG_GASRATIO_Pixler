"""Shared approved object labels and card content for both presentation formats."""
from __future__ import annotations

from geoworkbench.domain.models import IndexType
from geoworkbench.printing.report_author_symbols import AUTHOR_SYMBOLS
from geoworkbench.services.interpretation_presentation_content import PresentationAnnotationCard
from geoworkbench.services.interpretation_presentation_intervals import PresentationReportInterval
from geoworkbench.services.interpretation_presentation_points import point_measurement_details
from geoworkbench.services.localization import AppLanguage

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
        depth = f"{item.top_depth} – {item.bottom_depth} {unit}"
        details = (item.interpretation_name, item.interval_type, item.primary_mnemonic,
                   item.fluid_hypothesis, item.comment)
    else:
        source = annotation_label
        annotation = item.annotation
        title = annotation.kind.value
        if annotation.symbol_id is not None:
            # The catalogue name distinguishes textless marks at the same depth
            # without inventing geological significance or altering coordinates.
            symbol = next(spec for spec in AUTHOR_SYMBOLS if spec.symbol_id == annotation.symbol_id)
            title = f"{title} ({symbol.label(AppLanguage(language))})"
        depth = f"{annotation.top_depth} {unit}"
        if annotation.top_depth != annotation.bottom_depth:
            depth = f"{annotation.top_depth} – {annotation.bottom_depth} {unit}"
        details = (annotation.text, *point_measurement_details(item.measurements, item.requested_curve_keys, language))
    card_lines = (title, f"{depth} ({axis.value.upper()})", f"{source_label}: {source}")
    return f"{title}\n{depth}", "\n".join((*card_lines, *(detail for detail in details if detail)))

