from copy import deepcopy

import pytest
from PySide6.QtWidgets import QMessageBox

from geoworkbench.forms.models import FormAxisKind, FormDocument, FormPageOrientation
from geoworkbench.forms.repository import FormRepository
from geoworkbench.printing.header_catalog import catalog_items, resolve_catalog_header
from geoworkbench.printing.page_settings import PrintOrientation, PrintPageSettings
from geoworkbench.printing.print_variant_handoff import choose_header_variant
from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui.form_structure_editor_dialog import FormStructureEditorDialog
from geoworkbench.ui.print_center_dialog import PrintCenterDialog


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("orientation", list(FormPageOrientation))
@pytest.mark.parametrize("change", ["language", "family"])
@pytest.mark.parametrize("universal_other", [False, True])
def test_metadata_save_never_keeps_foreign_paired_header(
    qapp, tmp_path, monkeypatch, language, orientation, change, universal_other
):
    other = next(direction for direction in FormPageOrientation if direction is not orientation)
    new_lang = next(lang for lang in AppLanguage if lang is not language) if change == "language" else language
    session = ProjectSession()
    controller = MasterlogTemplateController(session)
    repo = FormRepository(tmp_path / "forms")
    source = FormDocument.create("Source", FormAxisKind.DEPTH, authored_language=language.value,
                                 preferred_page_orientation=orientation)

    counterpart = FormDocument.create("Old counterpart", FormAxisKind.DEPTH,
                                      authored_language=language.value,
                                      preferred_page_orientation=other)
    counterpart.family_id = source.family_id
    new_counterpart = FormDocument.create("New counterpart", FormAxisKind.DEPTH,
                                          authored_language=new_lang.value,
                                          preferred_page_orientation=other)
    if change == "language":
        new_counterpart.family_id = source.family_id
    new_family = new_counterpart.family_id

    def header(name, direction, family, lang):
        result = controller.create_header_template(name, preferred_orientation=direction.value)
        controller.set_header_variant_metadata(result.template_id, family_id=family, language=lang)
        return result.template_id

    active_before = header("Old active", orientation, source.family_id, language.value)
    old_other = header("Old other", other, None if universal_other else source.family_id,
                       "all" if universal_other else language.value)
    active_after = header("New active", orientation, new_family, new_lang.value)
    source.print_header_template_ids = {orientation.value: active_before, other.value: old_other}
    source.print_header_template_id = active_before
    counterpart.print_header_template_ids = {other.value: old_other}
    counterpart.print_header_template_id = old_other
    if universal_other:
        new_counterpart.print_header_template_ids = {other.value: old_other}
        new_counterpart.print_header_template_id = old_other
    for form in (source, counterpart, new_counterpart):
        repo.save(form)

    templates = session.project.masterlog_templates
    original_templates = deepcopy(templates)
    original_source = deepcopy(repo.load(source.form_id))
    choices = catalog_items(templates, language, include_language_variants=True)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[-1]))
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
    editor = FormStructureEditorDialog(source, repo, language=language.value, header_choices=choices)
    try:
        if change == "language":
            editor.variant_language_combo.setCurrentIndex(editor.variant_language_combo.findData(new_lang.value))
        else:
            editor.variant_family_combo.setCurrentIndex(editor.variant_family_combo.findData(new_family))
        assert editor.linked_header_combo.findData(active_after) > 0
        editor.linked_header_combo.setCurrentIndex(editor.linked_header_combo.findData(active_after))
        editor._save()
        assert editor.saved_form is not None and not warnings
        saved = repo.load(source.form_id)
        assert saved.family_id == new_family and saved.authored_language == new_lang.value
        assert source == original_source
        assert templates == original_templates
    finally:
        editor.close()
        editor.deleteLater()

    dialog = PrintCenterDialog(
        language=language,
        initial_page=PrintPageSettings(orientation=PrintOrientation(orientation.value)),
        header_choices=tuple((item.catalog_id, item.name) for item in choices),
        header_orientation_by_id={item.catalog_id: item.preferred_orientation for item in choices},
        initial_header_template_id=active_after,
        paired_header_template_ids=saved.print_header_template_ids,
    )
    try:
        dialog.orientation_combo.setCurrentIndex(dialog.orientation_combo.findData(other.value))
        selected = dialog.header_combo.currentData()
        expected = old_other if universal_other else active_after
        assert selected == expected
        selected_header = resolve_catalog_header(templates, selected)
        chosen = choose_header_variant(
            repo.list_forms(), header=selected_header, header_id=selected,
            active_family_id=saved.family_id, language=new_lang,
            orientation=FormPageOrientation(dialog.orientation_combo.currentData()),
        )
        assert chosen.form.form_id == (new_counterpart.form_id if universal_other else saved.form_id)
        assert chosen.form.family_id == new_family
        assert chosen.language is new_lang
        assert saved.print_header_template_ids == {
            orientation.value: active_after, **({other.value: old_other} if universal_other else {})
        }
        assert saved.print_header_template_id == active_after
    finally:
        dialog.close()
        dialog.deleteLater()
        qapp.processEvents()


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("orientation", list(FormPageOrientation))
def test_metadata_save_rechecks_legacy_fallback_when_current_pair_stays_compatible(
    qapp, tmp_path, monkeypatch, language, orientation
):
    other = next(direction for direction in FormPageOrientation if direction is not orientation)
    new_language = next(value for value in AppLanguage if value is not language)
    session = ProjectSession()
    controller = MasterlogTemplateController(session)
    repo = FormRepository(tmp_path / "forms")
    source = FormDocument.create("Source", FormAxisKind.DEPTH, authored_language=language.value,
                                 preferred_page_orientation=orientation)
    compatible = controller.create_header_template("Universal", preferred_orientation="both")
    stale = controller.create_header_template("Old fallback", preferred_orientation=other.value)
    controller.set_header_variant_metadata(stale.template_id, language=language.value,
                                           family_id=source.family_id)
    source.print_header_template_ids = {orientation.value: compatible.template_id}
    source.print_header_template_id = stale.template_id
    repo.save(source)
    choices = catalog_items(session.project.masterlog_templates, language, include_language_variants=True)
    messages = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: messages.append(args[-1]))
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    editor = FormStructureEditorDialog(source, repo, language=language.value, header_choices=choices)
    try:
        editor.variant_language_combo.setCurrentIndex(editor.variant_language_combo.findData(new_language.value))
        assert editor.linked_header_combo.currentData() == compatible.template_id
        editor._save()
        assert editor.saved_form is not None and not messages
        saved = repo.load(source.form_id)
        assert saved.print_header_template_ids == source.print_header_template_ids
        assert saved.print_header_template_id != stale.template_id
        assert saved.print_header_for_orientation(other.value) != stale.template_id
        assert source.print_header_template_id == stale.template_id
    finally:
        editor.close()
        editor.deleteLater()
        qapp.processEvents()
