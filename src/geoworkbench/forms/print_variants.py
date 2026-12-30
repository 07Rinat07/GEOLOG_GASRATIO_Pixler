"""Explicit language/orientation variants for printable form families.

Legacy IDs remain accessible in the ordinary form catalog. The variant
catalog uses separate, deterministic identities with authored captions.
"""
from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Iterable

from geoworkbench.forms.catalog import visible_factory_forms
from geoworkbench.forms.models import FormDocument, FormPageOrientation
from geoworkbench.printing.header_catalog import (
    HeaderCatalogItem,
    factory_header_catalog_id,
    factory_header_preset,
)
from geoworkbench.services.localization import AppLanguage


@dataclass(frozen=True, slots=True)
class FactoryPrintVariant:
    family_id: str
    language: AppLanguage
    orientation: FormPageOrientation
    form: FormDocument
    header_catalog_id: str


def factory_print_variants() -> tuple[FactoryPrintVariant, ...]:
    """Return every production family in six authored, detached variants."""
    variants: list[FactoryPrintVariant] = []
    seen: set[tuple[str, AppLanguage, FormPageOrientation]] = set()
    for language in AppLanguage:
        for form in visible_factory_forms(None, language.value):
            orientation = form.preferred_page_orientation
            key = (form.family_id, language, orientation)
            if key in seen:
                raise ValueError("Ambiguous factory print variant")
            seen.add(key)
            localized_headers = {
                direction: factory_header_catalog_id(
                    factory_header_preset(catalog_id).preset_id, language, form.family_id,
                )
                for direction, catalog_id in form.print_header_template_ids.items()
            }
            catalog_id = localized_headers[orientation.value]
            form.form_id = f"{form.form_id}:lang:{language.value}"
            form.print_header_template_ids = localized_headers
            form.print_header_template_id = catalog_id
            form.validate()
            variants.append(FactoryPrintVariant(form.family_id, language, orientation, form, catalog_id))
    return tuple(variants)


def resolve_print_variant(
    forms: Iterable[FormDocument], *, family_id: str, language: AppLanguage,
    orientation: FormPageOrientation, header_catalog_id: str,
) -> FormDocument | None:
    """Select exactly one explicitly linked variant or fail closed.

    Do not derive family or language from a display name or substitute an
    unrelated header/graph. Unknown legacy language requires explicit setup.
    """
    matches = [
        form for form in forms
        if form.family_id == family_id
        and form.authored_language == language.value
        and form.preferred_page_orientation is orientation
    ]
    if len(matches) > 1:
        raise ValueError("Ambiguous print form family/language/orientation")
    if not matches or matches[0].print_header_for_orientation(orientation.value) != header_catalog_id:
        return None
    return matches[0]


def retain_compatible_headers(form: FormDocument, choices: Iterable[HeaderCatalogItem]) -> None:
    """Recheck both orientation links and the legacy fallback after a language change."""
    catalog = {item.catalog_id: item for item in choices}

    def compatible(header_id: str, orientation: str) -> bool:
        item = catalog.get(header_id)
        return item is not None and item.supports_form(
            form.family_id, form.authored_language, orientation,
        )

    form.print_header_template_ids = {
        direction: header_id for direction, header_id in form.print_header_template_ids.items()
        if compatible(header_id, direction)
    }
    current = form.preferred_page_orientation.value
    if form.print_header_template_id and not compatible(form.print_header_template_id, current):
        form.print_header_template_id = form.print_header_template_ids.get(current)
