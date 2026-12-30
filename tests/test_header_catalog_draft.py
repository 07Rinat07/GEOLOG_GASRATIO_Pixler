from copy import deepcopy

import numpy as np
import pytest
from PySide6.QtWidgets import QDialogButtonBox, QInputDialog

from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
from geoworkbench.domain.well_passport import WellPassport
from geoworkbench.project.controller import ProjectController
from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
from geoworkbench.project.session import ProjectSession
from geoworkbench.project.well_passport_controller import WellPassportController
from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui.header_catalog_dialog import HeaderCatalogDialog
from geoworkbench.ui.masterlog_header_dialog import MasterlogHeaderDialog


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("action", ["save", "cancel", "close", "copy"])
def test_header_edit_transaction(qapp, tmp_path, monkeypatch, language, action):
    session = ProjectSession()
    session.add_dataset(Dataset("log", "Synthetic", DatasetKind.GTI, DepthDomain.MD, np.arange(10.0)))
    controller = MasterlogTemplateController(session)
    source = controller.create_header_template("Original")
    original = deepcopy(source)
    session.dirty = False
    catalog = HeaderCatalogDialog(controller, language=language)
    catalog.refresh(source.template_id)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Saved copy", True))

    def edit(editor):
        editor.show()
        qapp.processEvents()
        finished = []
        editor.finished.connect(finished.append)
        editor.height_input.setValue(123.0)
        editor._apply_height()
        editor.controller.update_header_fields(editor.template_id, {"header.notes": "Local"})
        WellPassportController(editor.controller.session).save(
            WellPassport(values={"header.well_number": "123"})
        )
        assert source == original
        assert session.current_well.passport is None
        assert not session.dirty
        if action == "close":
            editor.close()
        elif action == "copy":
            editor.save_catalog_button.click()
        else:
            standard = QDialogButtonBox.StandardButton
            box = editor.findChild(QDialogButtonBox)
            box.button(standard.Save if action == "save" else standard.Cancel).click()
        assert finished == [editor.result()]
        return editor.result()

    monkeypatch.setattr(MasterlogHeaderDialog, "exec", edit)
    try:
        catalog._edit()
        assert session.project.masterlog_templates[source.template_id] is source
        if action in ("cancel", "close"):
            assert source == original
            assert session.current_well.passport is None
            assert not session.dirty
            return
        assert session.dirty
        selected = catalog._selected_id()
        if action == "copy":
            assert source == original
            assert selected != source.template_id
        else:
            assert selected == source.template_id
        path = tmp_path / "geometry.geologpkg"
        ProjectController(session=session).save_project(path)
        reopened = ProjectController().open_project(path)
        saved = reopened.project.masterlog_templates[selected]
        assert saved.header_height_mm == 123.0
        assert saved.properties["header_fields"]["header.notes"] == "Local"
        assert reopened.current_well.passport.values["header.well_number"] == "123"
    finally:
        catalog.close()
        catalog.deleteLater()


@pytest.mark.parametrize("factory", [True, False])
def test_cancel_new_header_discards_provisional_entry(qapp, monkeypatch, factory):
    session = ProjectSession()
    catalog = HeaderCatalogDialog(MasterlogTemplateController(session), language=AppLanguage.RU)
    monkeypatch.setattr(catalog, "_ask_name", lambda *args: "Temporary")
    edited = []

    def cancel(editor):
        edited.append(editor.template_id)
        editor.reject()
        return editor.result()

    monkeypatch.setattr(MasterlogHeaderDialog, "exec", cancel)
    try:
        if factory:
            catalog.refresh("factory-header:a4_technology_landscape")
            catalog._edit()
        else:
            catalog._add()
        assert len(edited) == 1
        assert not session.project.masterlog_templates
        assert not session.dirty
    finally:
        catalog.close()
        catalog.deleteLater()


@pytest.mark.parametrize("save", [True, False])
def test_geometry_and_logo_belong_to_same_draft(tmp_path, save):
    from geoworkbench.project.header_catalog_draft import HeaderCatalogDraft
    from geoworkbench.project.logo_catalog_controller import LogoCatalogController

    session = ProjectSession()
    source = MasterlogTemplateController(session).create_header_template("Original")
    original = deepcopy(source)
    session.dirty = False
    draft = HeaderCatalogDraft(session)
    clone = draft.controller.duplicate_header_element(
        source.template_id, source.header_elements[0].element_id
    )
    logo = LogoCatalogController(draft.controller.session).copy_factory("factory-digital-geolog")
    assert not session.image_assets
    assert not session.project.logo_catalog
    assert source == original
    assert not session.dirty
    if save:
        draft.commit(source.template_id)

    path = tmp_path / "elements.geologpkg"
    ProjectController(session=session).save_project(path)
    reopened = ProjectController().open_project(path)
    elements = reopened.project.masterlog_templates[source.template_id].header_elements
    if save:
        assert elements[-1] == clone
        assert reopened.project.logo_catalog[logo.logo_id].asset_id == logo.asset_id
        assert logo.asset_id in reopened.image_assets
    else:
        assert elements == original.header_elements
        assert not reopened.project.logo_catalog
        assert not reopened.image_assets
