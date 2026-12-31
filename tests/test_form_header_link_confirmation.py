from copy import deepcopy

import pytest
from PySide6.QtWidgets import QDialog, QMessageBox
from shiboken6 import delete, isValid

from geoworkbench.forms.models import FormAxisKind, FormDocument, FormPageOrientation
from geoworkbench.forms.repository import FormRepository
from geoworkbench.printing.header_catalog import catalog_items
from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui.form_create_dialog import FormCreateDialog
from geoworkbench.ui.form_structure_editor_dialog import FormStructureEditorDialog
from geoworkbench.ui.main_window import MainWindow
from test_main_window import bind_session, make_session


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("entry", ["structure-language", "structure-family", "tablet"])
@pytest.mark.parametrize("decision", ["cancel", "confirm", "compatible", "save-failure"])
def test_metadata_change_asks_before_discarding_incompatible_header_links(
    qapp, tmp_path, monkeypatch, language, entry, decision
):
    repo = FormRepository(tmp_path / "forms")
    window = None
    if entry == "tablet":
        window = MainWindow()
        window.language = language
        session, layout = make_session()
        bind_session(window, session)
        window.form_repository = repo
        window.tablet_view.set_layout_and_dataset(layout, session.current_dataset)
    else:
        session = ProjectSession()

    controller = MasterlogTemplateController(session)
    original = FormDocument.create("Saved report", FormAxisKind.DEPTH, authored_language=language.value)
    current = controller.create_header_template("Universal current", preferred_orientation="both")
    inactive = controller.create_header_template("Other orientation", preferred_orientation="landscape")
    controller.set_header_variant_metadata(
        inactive.template_id, family_id=None if decision == "compatible" else original.family_id,
        language="all" if decision == "compatible" else language.value,
    )
    original.print_header_template_ids = {
        "portrait": current.template_id, "landscape": inactive.template_id,
    }
    original.print_header_template_id = current.template_id
    saved_path = repo.save(original)
    original_bytes = saved_path.read_bytes()
    previous = deepcopy(repo.load(original.form_id))
    templates_before = deepcopy(session.project.masterlog_templates)
    next_language = (language if entry == "structure-family"
                     else next(value for value in AppLanguage if value is not language))
    next_family = original.family_id
    if entry == "structure-family":
        other = FormDocument.create("Other family", FormAxisKind.DEPTH, authored_language=language.value)
        other.preferred_page_orientation = FormPageOrientation.LANDSCAPE
        repo.save(other)
        next_family = other.family_id
    questions, warnings = [], []
    editor = None

    def ask(_parent, title, message, buttons, default):
        questions.append((title, message, buttons, default))
        return (QMessageBox.StandardButton.No if decision == "cancel"
                else QMessageBox.StandardButton.Yes)

    monkeypatch.setattr(QMessageBox, "question", ask)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[-1]))
    write_form = repo._write_form

    def fail_write(_form, _target):
        raise PermissionError("simulated read-only destination")

    if decision == "save-failure":
        monkeypatch.setattr(repo, "_write_form", fail_write)
    try:
        if entry.startswith("structure"):
            editor = FormStructureEditorDialog(
                original, repo, language=language.value,
                header_choices=catalog_items(session.project.masterlog_templates, language,
                                             include_language_variants=True),
            )
            if entry == "structure-family":
                editor.variant_family_combo.setCurrentIndex(
                    editor.variant_family_combo.findData(next_family),
                )
            else:
                editor.variant_language_combo.setCurrentIndex(
                    editor.variant_language_combo.findData(next_language.value),
                )
            editor._save()
        else:
            def submit(dialog):
                dialog.name_input.setText(original.name)
                dialog.form_language_combo.setCurrentIndex(
                    dialog.form_language_combo.findData(next_language.value),
                )
                dialog._accept()
                assert dialog.existing_form.form_id == original.form_id
                return QDialog.DialogCode.Accepted

            monkeypatch.setattr(FormCreateDialog, "exec", submit)
            window.save_current_tablet_as_user_form()
        result = repo.load(original.form_id)
        if decision == "save-failure":
            assert warnings == ["simulated read-only destination"]
        else:
            assert not warnings
        assert session.project.masterlog_templates == templates_before
        if decision == "compatible":
            assert questions == []
        else:
            assert len(questions) == 1
            _, text, buttons, default = questions[0]
            assert default == QMessageBox.StandardButton.No
            assert buttons == QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            assert {
                AppLanguage.RU: "несовместимые",
                AppLanguage.KK: "үйлесімсіз",
                AppLanguage.EN: "incompatible",
            }[language] in text.lower()
        if decision in ("cancel", "save-failure"):
            assert result == previous
            assert saved_path.read_bytes() == original_bytes
            if editor is not None:
                assert editor.saved_form is None
                # A declined or unsuccessful save must retain all draft links.
                assert editor.editor.form.print_header_template_ids == previous.print_header_template_ids
                assert editor.editor.form.print_header_template_id == previous.print_header_template_id
                if decision == "save-failure":
                    # Retry after restoring access must ask again and commit only now.
                    monkeypatch.setattr(repo, "_write_form", write_form)
                    warnings.clear()
                    editor._save()
                    assert not warnings and len(questions) == 2
                    retried = repo.load(original.form_id)
                    assert retried.authored_language == next_language.value
                    assert retried.family_id == next_family
                    assert retried.print_header_template_ids == {"portrait": current.template_id}
                    assert editor.saved_form == retried
        else:
            assert result.authored_language == next_language.value
            assert result.family_id == next_family
            assert result.print_header_template_id == current.template_id
            assert result.print_header_template_ids == (
                previous.print_header_template_ids if decision == "compatible"
                else {"portrait": current.template_id}
            )
        assert original == previous
    finally:
        if editor is not None:
            editor.close()
            editor.deleteLater()
        if window is not None:
            session.dirty = False
            window.close()
            if isValid(window):
                delete(window)
        qapp.processEvents()
