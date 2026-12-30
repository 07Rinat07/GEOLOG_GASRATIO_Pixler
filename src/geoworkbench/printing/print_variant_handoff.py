"""Resolve a selected print header before preparing a detached tablet.

This boundary never updates the current project's form or tablet layout.
The selected form and its actual graph settings travel with the print copy.
"""
from __future__ import annotations

from collections.abc import Iterable
from copy import deepcopy
from dataclasses import dataclass, replace

from geoworkbench.domain.models import Dataset, MasterlogTemplate
from geoworkbench.forms.apply import FormApplyEngine
from geoworkbench.forms.models import FormDocument, FormPageOrientation
from geoworkbench.printing.page_settings import PrintOrientation
from geoworkbench.printing.print_job import PrintJobSettings, PrintTrackOption
from geoworkbench.services.localization import AppLanguage
from geoworkbench.tablet.models import TrackDefinition
from geoworkbench.tablet.tablet_view import TabletPrintVariantError, TabletView


class PrintVariantError(ValueError):
    """An ambiguous or incompatible print variant must not be substituted."""


def _error(code: str, language: AppLanguage) -> PrintVariantError:
    messages = {
        "header": {
            AppLanguage.RU: "Выбранная шапка не соответствует загруженному шаблону.",
            AppLanguage.KK: "Таңдалған тақырып жүктелген үлгіге сәйкес келмейді.",
            AppLanguage.EN: "The selected header does not match the loaded template.",
        },
        "missing": {
            AppLanguage.RU: "Для этой шапки нет явно связанной формы выбранного языка и ориентации.",
            AppLanguage.KK: "Бұл тақырыпқа таңдалған тіл мен бағыттағы нақты байланысқан пішін жоқ.",
            AppLanguage.EN: "This header has no explicitly linked form for the selected language and orientation.",
        },
        "ambiguous": {
            AppLanguage.RU: "Для выбранной шапки найдено несколько вариантов. Уточните семейство формы.",
            AppLanguage.KK: "Таңдалған тақырыпқа бірнеше нұсқа табылды. Пішін тобын нақтылаңыз.",
            AppLanguage.EN: "Multiple variants match the selected header. Specify the form family.",
        },
        "axis": {
            AppLanguage.RU: "Связанная форма использует другую ось. Сначала выберите подходящий диапазон.",
            AppLanguage.KK: "Байланысқан пішін басқа осьті қолданады. Алдымен сәйкес аралықты таңдаңыз.",
            AppLanguage.EN: "The linked form uses a different axis. Select a compatible range first.",
        },
        "tracks": {
            AppLanguage.RU: "Не удалось однозначно перенести выбранные дорожки. Проверьте параметры формы.",
            AppLanguage.KK: "Таңдалған жолдарды бірмәнді көшіру мүмкін болмады. Пішін параметрлерін тексеріңіз.",
            AppLanguage.EN: "The selected tracks cannot be mapped uniquely. Check the form parameters.",
        },
        "annotations": {
            AppLanguage.RU: "Не удалось однозначно перенести печатные аннотации. Проверьте их дорожки.",
            AppLanguage.KK: "Баспа аннотацияларын бірмәнді көшіру мүмкін болмады. Олардың жолдарын тексеріңіз.",
            AppLanguage.EN: "Print annotations cannot be mapped uniquely. Check their tracks.",
        },
    }
    return PrintVariantError(messages[code][language])


@dataclass(frozen=True, slots=True)
class HeaderPrintSelection:
    form: FormDocument
    header_id: str
    language: AppLanguage
    orientation: FormPageOrientation
    linked_header_id: str | None = None


def choose_header_variant(
    forms: Iterable[FormDocument],
    *,
    header: MasterlogTemplate,
    header_id: str,
    active_family_id: str | None,
    language: AppLanguage,
    orientation: FormPageOrientation,
) -> HeaderPrintSelection:
    """Prefer a matching active family; otherwise require an unambiguous link.

    A header's fixed metadata overrides the outgoing job preferences. A
    universal header uses the explicitly selected outgoing language/page.
    Neither the header display name nor the UI language is a family key.
    """
    if header.template_id != header_id:
        raise _error("header", language)
    raw_language = header.properties.get("preferred_language")
    if raw_language is not None and (
        not isinstance(raw_language, str) or raw_language not in {"ru", "kk", "en", "both", "all"}
    ):
        raise _error("header", language)
    effective_language = AppLanguage(raw_language) if raw_language in ("ru", "kk", "en") else language
    raw_orientation = header.properties.get("preferred_orientation")
    if raw_orientation is None:
        raw_orientation = header.properties.get("orientation")
    if raw_orientation is not None and (
        not isinstance(raw_orientation, str) or raw_orientation not in {"portrait", "landscape", "both"}
    ):
        raise _error("header", language)
    effective_orientation = (
        FormPageOrientation(raw_orientation)
        if raw_orientation in ("portrait", "landscape") else orientation
    )
    family = header.properties.get("form_family_id")
    if family is not None and (not isinstance(family, str) or not family.strip()):
        raise _error("header", language)
    available = tuple(forms)
    origin = header.properties.get("print_variant_header_origin")
    # A user copy of an explicitly linked factory header may keep the
    # original link, provided its family, language and orientation still
    # match. This is stored provenance, not a guessed name or suffix.
    linked_ids = {header_id}
    if isinstance(origin, str) and family is not None and raw_language in ("ru", "kk", "en") and raw_orientation in ("portrait", "landscape"):
        linked_ids.add(origin)
    matching = [
        form for form in available
        if (family is None or form.family_id == family)
        and form.authored_language == effective_language.value
        and form.preferred_page_orientation is effective_orientation
        and form.print_header_for_orientation(effective_orientation.value) in linked_ids
    ]
    active_matches = [form for form in matching if form.family_id == active_family_id]
    candidates = active_matches or matching
    if not candidates:
        raise _error("missing", effective_language)
    if len(candidates) != 1:
        raise _error("ambiguous", effective_language)
    chosen = candidates[0]
    if sum(
        form.family_id == chosen.family_id
        and form.authored_language == chosen.authored_language
        and form.preferred_page_orientation is chosen.preferred_page_orientation
        for form in available
    ) != 1:
        raise _error("ambiguous", effective_language)
    return HeaderPrintSelection(
        deepcopy(chosen), header_id, effective_language, effective_orientation,
        chosen.print_header_for_orientation(effective_orientation.value),
    )


@dataclass(frozen=True, slots=True)
class PrintVariantPresentation:
    selection: HeaderPrintSelection
    track_options: tuple[PrintTrackOption, ...]


def describe_variant_print(
    source: TabletView, *, dataset: Dataset, selection: HeaderPrintSelection,
) -> PrintVariantPresentation:
    """Expose the actual chosen form's composition without mutating the source."""
    try:
        layout = FormApplyEngine().build_layout(selection.form, dataset).layout
    except (KeyError, TypeError, ValueError) as exc:
        raise _error("axis", selection.language) from exc
    if layout.vertical_index_id != source.vertical_index_id:
        raise _error("axis", selection.language)
    return PrintVariantPresentation(selection, tuple(
        PrintTrackOption(track.track_id, track.title, grid_print=track.grid_print,
                         grid_x=track.grid_x, grid_y=track.grid_y)
        for track in layout.visible_tracks()
    ))


@dataclass(slots=True)
class PreparedVariantPrint:
    widget: TabletView
    job: PrintJobSettings
    form: FormDocument

    def close(self) -> None:
        self.widget.close()
        self.widget.deleteLater()


def _compatible_track(source: TrackDefinition, candidate: TrackDefinition) -> bool:
    # Order and source mnemonics come from the actual bound layout, not from
    # the title (which is deliberately different between language variants).
    return source.kind is candidate.kind and source.curve_mnemonics == candidate.curve_mnemonics


def _unique_track_mapping(
    source_tracks: tuple[TrackDefinition, ...],
    target_tracks: tuple[TrackDefinition, ...],
) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for source in source_tracks:
        matches = [target for target in target_tracks if _compatible_track(source, target)]
        same_id = [target for target in matches if target.track_id == source.track_id]
        candidates = same_id or matches
        if len(candidates) == 1:
            mapping[source.track_id] = candidates[0].track_id
    # A many-to-one mapping would duplicate a selection or draw a print
    # annotation against the wrong graph. Remove every ambiguous mapping.
    return {
        source: target for source, target in mapping.items()
        if sum(value == target for value in mapping.values()) == 1
    }


def prepare_variant_print(
    source: TabletView, *, dataset: Dataset, selection: HeaderPrintSelection, job: PrintJobSettings,
    selection_is_target: bool = False,
) -> PreparedVariantPrint:
    """Prepare the selected graph form without modifying the original tablet.

    The caller can preview/use the returned widget and must close it. Reject
    explicit selections or annotations that cannot be mapped, instead of
    silently dropping them or borrowing a different vertical axis.
    """
    if (
        job.header_template_id != selection.header_id
        or selection.form.authored_language != selection.language.value
        or selection.form.preferred_page_orientation is not selection.orientation
        or selection.form.print_header_for_orientation(selection.orientation.value)
        != (selection.linked_header_id or selection.header_id)
    ):
        raise _error("header", selection.language)
    try:
        layout = FormApplyEngine().build_layout(selection.form, dataset).layout
    except (KeyError, TypeError, ValueError) as exc:
        raise _error("axis", selection.language) from exc
    if layout.vertical_index_id != source.vertical_index_id:
        raise _error("axis", selection.language)
    mapping = _unique_track_mapping(
        tuple(item.definition for item in source.printable_tracks()),
        tuple(layout.visible_tracks()),
    )
    try:
        control_map = (
            {track.track_id: track.track_id for track in layout.visible_tracks()}
            if selection_is_target else mapping
        )
        tracks = (
            tuple(control_map[track] for track in job.included_track_ids)
            if job.included_track_ids is not None else None
        )
        grids = tuple((control_map[track], enabled) for track, enabled in job.grid_print_overrides)
    except KeyError as exc:
        raise _error("tracks", selection.language) from exc
    try:
        clone = source.create_variant_print_clone(
            layout, dataset=dataset, track_mapping=mapping, language=selection.language,
        )
    except TabletPrintVariantError as exc:
        raise _error(exc.code, selection.language) from exc
    try:
        renamed_job = replace(
            job, output_language=selection.language,
            page=replace(job.page, orientation=PrintOrientation(selection.orientation.value)),
            included_track_ids=tracks, grid_print_overrides=grids,
        )
        return PreparedVariantPrint(clone, renamed_job, deepcopy(selection.form))
    except Exception:
        clone.close()
        clone.deleteLater()
        raise
