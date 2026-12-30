from copy import deepcopy

import pytest

from geoworkbench.forms.print_variants import factory_print_variants
from geoworkbench.forms.repository import FormRepository
from geoworkbench.printing.header_catalog import catalog_items, resolve_catalog_header
from geoworkbench.printing.print_variant_handoff import choose_header_variant
from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui.form_structure_editor_dialog import FormStructureEditorDialog


@pytest.mark.parametrize('variant', factory_print_variants(), ids=lambda v: v.form.form_id)
def test_independent_factory_copy_does_not_inherit_factory_family_link(variant):
    source = variant.form
    original = deepcopy(source)
    copy = source.editable_copy(name='Independent report')
    assert copy.family_id == copy.form_id != source.family_id
    assert copy.print_header_template_id is None
    assert copy.print_header_template_ids == {}
    assert copy.columns == source.columns
    assert copy.authored_language == source.authored_language
    assert source == original


@pytest.mark.parametrize('language', list(AppLanguage))
def test_copy_can_be_saved_and_explicitly_relinked(qapp, tmp_path, monkeypatch, language):
    from PySide6.QtWidgets import QMessageBox
    source = next(v.form for v in factory_print_variants() if v.language is language)
    copy = source.editable_copy(name='Independent report')
    repo = FormRepository(tmp_path)
    repo.save(copy)
    header = deepcopy(resolve_catalog_header({}, source.print_header_template_id))
    header.template_id = 'customer-header'
    header.properties['form_family_id'] = copy.family_id
    choices = catalog_items({header.template_id: header}, language, include_language_variants=True)
    messages = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: messages.append(args[-1]))
    monkeypatch.setattr(QMessageBox, 'question', lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    editor = FormStructureEditorDialog(copy, repo, language=language.value, header_choices=choices)
    try:
        editor._save()
        assert editor.saved_form is not None and not messages
    finally:
        editor.close()
    editor = FormStructureEditorDialog(repo.load(copy.form_id), repo, language=language.value, header_choices=choices)
    try:
        index = editor.linked_header_combo.findData(header.template_id)
        assert index > 0
        editor.linked_header_combo.setCurrentIndex(index)
        editor._save()
        assert editor.saved_form is not None and not messages
        saved = repo.load(copy.form_id)
        assert saved.print_header_for_orientation(copy.preferred_page_orientation.value) == header.template_id
        assert saved.family_id == copy.family_id
        selected = choose_header_variant([source, saved], header=header, header_id=header.template_id,
                                         active_family_id=source.family_id, language=language,
                                         orientation=copy.preferred_page_orientation)
        assert selected.form.form_id == saved.form_id
    finally:
        editor.close()


def test_explicit_variant_copy_keeps_link_only_in_own_family():
    source = factory_print_variants()[0].form
    same = source.editable_variant_copy(name='Same family', family_id=source.family_id,
                                        authored_language=source.authored_language)
    assert same.print_header_template_ids == source.print_header_template_ids
    assert same.print_header_template_id == source.print_header_template_id
    independent = source.editable_variant_copy(name='New family', family_id='independent',
                                               authored_language=source.authored_language)
    assert independent.print_header_template_ids == {}
    assert independent.print_header_template_id is None


@pytest.mark.parametrize('language', list(AppLanguage))
def test_manager_copy_drops_known_user_family_link_but_preserves_generic(qapp, tmp_path, monkeypatch, language):
    from PySide6.QtWidgets import QInputDialog
    from geoworkbench.ui.form_manager_dialog import FormManagerDialog
    source = next(v.form for v in factory_print_variants() if v.language is language).editable_copy()
    header = deepcopy(resolve_catalog_header({}, factory_print_variants()[0].header_catalog_id))
    header.template_id = 'specific-header'
    header.properties.update(form_family_id=source.family_id, preferred_language=language.value)
    source.print_header_template_id = header.template_id
    source.print_header_template_ids = {'portrait': header.template_id, 'landscape': 'generic-legacy-header'}
    repo = FormRepository(tmp_path)
    repo.save(source)
    choices = catalog_items({header.template_id: header}, language, include_language_variants=True)
    dialog = FormManagerDialog(repo, language=language.value, initial_form_id=source.form_id,
                               header_choices=choices)
    monkeypatch.setattr(QInputDialog, 'getText', lambda *args, **kwargs: ('Independent customer', True))
    try:
        assert dialog._current().form_id == source.form_id
        dialog._copy()
        copy = dialog._current()
        assert copy.form_id != source.form_id and copy.family_id == copy.form_id
        assert copy.print_header_template_id is None
        assert copy.print_header_template_ids == {'landscape': 'generic-legacy-header'}
        assert repo.load(source.form_id) == source
    finally:
        dialog.close()
