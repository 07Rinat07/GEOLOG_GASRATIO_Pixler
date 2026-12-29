"""Renderer-neutral title text from the operator-selected document scope."""

from __future__ import annotations

from geoworkbench.domain.models import IndexType
from geoworkbench.services.interpretation_presentation_document_scope import PresentationDocumentScope

_FIELDS = (
    "project_name", "field_name", "well_name", "location", "dataset_name",
    "operator_name", "contractor_name", "rig_name", "document_number", "revision",
    "document_status", "report_date", "prepared_by", "checked_by", "approved_by", "confidentiality",
)
_LABELS = {
    "ru": (
        "Проект", "Площадь", "Скважина", "Местоположение", "Данные", "Заказчик",
        "Подрядчик", "Буровая", "Номер документа", "Редакция", "Статус",
        "Дата", "Составил", "Проверил", "Утвердил", "Конфиденциальность",
    ),
    "kk": (
        "Жоба", "Алаң", "Ұңғыма", "Орналасқан жері", "Деректер", "Тапсырыс беруші",
        "Мердігер", "Бұрғылау қондырғысы", "Құжат нөмірі", "Нұсқа", "Мәртебе",
        "Күні", "Дайындаған", "Тексерген", "Бекіткен", "Құпиялылық",
    ),
    "en": (
        "Project", "Field", "Well", "Location", "Dataset", "Operator",
        "Contractor", "Rig", "Document number", "Revision", "Status",
        "Date", "Prepared by", "Checked by", "Approved by", "Confidentiality",
    ),
}
_RANGE_LABELS = {"ru": "Диапазон", "kk": "Аралық", "en": "Range"}


def presentation_title_lines(
    scope: PresentationDocumentScope,
    *,
    language: str,
    axis_type: IndexType,
    depth_unit: str,
    top_depth: float,
    bottom_depth: float,
) -> tuple[str, ...]:
    """Use only effective reviewed header fields and the selected axis bounds.

    No inferred status, branding, alternative language, raw report range or
    optional narrative enters the title. Summary/conclusion require their own
    measured section and are deliberately not title metadata.
    """
    identity = scope.identity
    lines = [value for value in (identity.report_title, identity.report_subtitle) if value]
    lines.append(f"{_RANGE_LABELS[language]}: {top_depth} – {bottom_depth} {depth_unit} ({axis_type.value.upper()})")
    for name, label in zip(_FIELDS, _LABELS[language], strict=True):
        value = getattr(identity, name)
        if value:
            lines.append(f"{label}: {value}")
    return tuple(lines)
