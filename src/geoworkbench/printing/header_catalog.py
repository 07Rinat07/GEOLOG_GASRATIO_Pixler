from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass

from geoworkbench.domain.models import MasterlogTemplate
from geoworkbench.printing.masterlog_presets import (
    BUILTIN_MASTERLOG_HEADER_PRESETS,
    CURATED_MASTERLOG_HEADER_PRESETS,
    MASTERLOG_REFERENCE_HEADER_PRESETS,
    MasterlogHeaderPreset,
)
from geoworkbench.services.localization import AppLanguage

HEADER_CATALOG_KIND = "print_header"
FACTORY_HEADER_PREFIX = "factory-header:"


@dataclass(frozen=True, slots=True)
class HeaderCatalogItem:
    catalog_id: str
    name: str
    description: str
    read_only: bool
    factory: bool
    header_height_mm: float
    element_count: int
    preferred_orientation: str
    preferred_language: str | None = None
    form_family_id: str | None = None

    def supports_form(self, family_id: str, language: str | None, orientation: str) -> bool:
        return (
            self.preferred_orientation in {"both", orientation}
            and self.preferred_language in {None, "all", "both", language}
            and self.form_family_id in {None, family_id}
        )


def factory_header_catalog_id(
    preset_id: str, language: AppLanguage | None = None, family_id: str | None = None,
) -> str:
    base = f"{FACTORY_HEADER_PREFIX}{preset_id}"
    if family_id is not None and language is None:
        raise ValueError("A family-specific factory header needs an explicit language")
    if language is None:
        return base
    localized = f"{base}:lang:{language.value}"
    return localized if family_id is None else f"{localized}:family:{family_id}"


def _factory_header_identity(catalog_id: str) -> tuple[str, AppLanguage | None, str | None]:
    preset_id = catalog_id.removeprefix(FACTORY_HEADER_PREFIX)
    localized, family_separator, family = preset_id.rpartition(":family:")
    if family_separator:
        preset_id = localized
    base, separator, suffix = preset_id.rpartition(":lang:")
    if separator and suffix in {"ru", "kk", "en"}:
        return base, AppLanguage(suffix), family if family_separator else None
    return preset_id, None, None


def is_factory_header_catalog_id(catalog_id: str) -> bool:
    return catalog_id.startswith(FACTORY_HEADER_PREFIX)


def factory_header_preset(catalog_id: str) -> MasterlogHeaderPreset:
    preset_id, _, _ = _factory_header_identity(catalog_id)
    try:
        return next(
            item for item in BUILTIN_MASTERLOG_HEADER_PRESETS if item.preset_id == preset_id
        )
    except StopIteration as exc:
        raise KeyError(catalog_id) from exc


def header_template_from_preset(
    preset: MasterlogHeaderPreset,
    *,
    catalog_id: str | None = None,
    name: str | None = None,
) -> MasterlogTemplate:
    orientation = preset.preferred_orientation
    properties: dict[str, object] = {
        "catalog_kind": HEADER_CATALOG_KIND,
        "factory_preset_id": preset.preset_id,
        "preferred_orientation": orientation,
    }
    if orientation in {"portrait", "landscape"}:
        properties["orientation"] = orientation
    return MasterlogTemplate(
        template_id=catalog_id or factory_header_catalog_id(preset.preset_id),
        name=name or preset.name(AppLanguage.RU),
        page_format="A4",
        header_height_mm=preset.height_mm,
        header_elements=list(deepcopy(preset.elements)),
        columns=[],
        properties=properties,
    )


def is_user_header_template(template: MasterlogTemplate) -> bool:
    return template.properties.get("catalog_kind") == HEADER_CATALOG_KIND


def header_preferred_orientation(template: MasterlogTemplate) -> str:
    # Legacy full Masterlog/SKF templates may only store their authored page
    # orientation. Explicit universal headers remain universal.
    preferred = str(template.properties.get("preferred_orientation", "")).strip().casefold()
    if preferred in {"portrait", "landscape", "both"}:
        return preferred
    authored = str(template.properties.get("orientation", "")).strip().casefold()
    return authored if authored in {"portrait", "landscape"} else "both"


def header_layout_orientation(template: MasterlogTemplate) -> str:
    preferred = header_preferred_orientation(template)
    if preferred in {"portrait", "landscape"}:
        return preferred
    authored = str(template.properties.get("orientation", "portrait")).strip().casefold()
    return authored if authored in {"portrait", "landscape"} else "portrait"


def catalog_items(
    templates: dict[str, MasterlogTemplate],
    language: AppLanguage = AppLanguage.RU,
    *,
    include_language_variants: bool = False,
) -> tuple[HeaderCatalogItem, ...]:
    factory = tuple(
        HeaderCatalogItem(
            catalog_id=factory_header_catalog_id(preset.preset_id),
            name=preset.name(language),
            description=preset.description(language),
            read_only=True,
            factory=True,
            header_height_mm=preset.height_mm,
            element_count=len(preset.elements),
            preferred_orientation=preset.preferred_orientation,
        )
        for preset in CURATED_MASTERLOG_HEADER_PRESETS + MASTERLOG_REFERENCE_HEADER_PRESETS
    )
    user = tuple(
        HeaderCatalogItem(
            catalog_id=template.template_id,
            name=template.name,
            description=str(template.properties.get("catalog_description", "")),
            read_only=False,
            factory=False,
            header_height_mm=template.header_height_mm,
            element_count=len(template.header_elements),
            preferred_orientation=header_preferred_orientation(template),
            preferred_language=(
                str(template.properties["preferred_language"])
                if isinstance(template.properties.get("preferred_language"), str) else None
            ),
            form_family_id=(
                str(template.properties["form_family_id"])
                if isinstance(template.properties.get("form_family_id"), str) else None
            ),
        )
        for template in sorted(
            (item for item in templates.values() if is_user_header_template(item)),
            key=lambda item: item.name.casefold(),
        )
    )
    if not include_language_variants:
        return factory + user
    # Lazy import avoids a dependency cycle: the form registry references the
    # same factory header presets. Each family variant gets its own catalog ID.
    from geoworkbench.forms.print_variants import factory_print_variants

    variants = []
    for variant in factory_print_variants():
        preset = factory_header_preset(variant.header_catalog_id)
        variants.append(HeaderCatalogItem(
            catalog_id=variant.header_catalog_id,
            name=f"{variant.form.name} · {variant.language.value.upper()}",
            description=preset.description(language),
            read_only=True, factory=True, header_height_mm=preset.height_mm,
            element_count=len(preset.elements),
            preferred_orientation=variant.orientation.value,
            preferred_language=variant.language.value, form_family_id=variant.family_id,
        ))
    return tuple(variants) + factory + user


def resolve_catalog_header(
    templates: dict[str, MasterlogTemplate], catalog_id: str
) -> MasterlogTemplate:
    if is_factory_header_catalog_id(catalog_id):
        preset = factory_header_preset(catalog_id)
        _, language, family_id = _factory_header_identity(catalog_id)
        if language is None:
            return header_template_from_preset(preset)
        variant = header_template_from_preset(
            preset, catalog_id=catalog_id, name=preset.name(language),
        )
        variant.properties["preferred_language"] = language.value
        if family_id is not None:
            variant.properties["form_family_id"] = family_id
        if family_id == "factory-composite-log-a4" and preset.preset_id in (
            "a4_geology_technology_gas_portrait", "a4_geology_technology_gas_landscape",
        ):
            # Composite Log shares the proven passport geometry with the old
            # Masterlog preset, not its report identity. The linked header is
            # a distinct authored document and must identify itself in PDF.
            titles = {
                AppLanguage.RU: "КОМПОЗИТНЫЙ КАРОТАЖ",
                AppLanguage.KK: "КОМПОЗИТТІК КАРОТАЖ",
                AppLanguage.EN: "COMPOSITE LOG",
            }
            title_id = f"geology_technology_gas_{preset.preferred_orientation}_title"
            title = next(element for element in variant.header_elements if element.element_id == title_id)
            title.properties.update({"text": titles[language], **{
                f"text_{lang.value}": value for lang, value in titles.items()
            }})
            variant.name = titles[language]
        return variant
    try:
        template = templates[catalog_id]
    except KeyError as exc:
        raise KeyError(catalog_id) from exc
    if not is_user_header_template(template):
        # A complete Masterlog template is also a valid source of a print header.
        return template
    return template
