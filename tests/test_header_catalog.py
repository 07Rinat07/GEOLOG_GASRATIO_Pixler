from __future__ import annotations

from geoworkbench.domain.models import MasterlogTemplate, Project, new_id
from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
from geoworkbench.project.session import ProjectSession
from geoworkbench.printing.header_catalog import (
    HEADER_CATALOG_KIND,
    catalog_items,
    resolve_catalog_header,
)
from geoworkbench.services.localization import AppLanguage


def _controller() -> MasterlogTemplateController:
    session = ProjectSession(Project(new_id(), "Header catalog test"))
    return MasterlogTemplateController(session)


def test_factory_and_user_headers_are_separate_catalog_entries() -> None:
    controller = _controller()
    factory_items = catalog_items(
        controller.session.project.masterlog_templates, AppLanguage.RU
    )
    curated_id = "factory-header:a4_geology_technology_gas_portrait"
    assert any(item.catalog_id == curated_id for item in factory_items)
    assert any(item.catalog_id == "factory-header:masterlog_header_a4_portrait" for item in factory_items)
    assert any(item.catalog_id == "factory-header:masterlog_header_a4_landscape" for item in factory_items)
    assert all("geological_geochemical" not in item.catalog_id for item in factory_items)
    assert all(item.read_only for item in factory_items)

    user = controller.create_header_template(
        "Шапка заказчика",
        preset_catalog_id=curated_id,
        preferred_orientation="landscape",
    )
    assert user.columns == []
    assert user.properties["catalog_kind"] == HEADER_CATALOG_KIND

    items = catalog_items(controller.session.project.masterlog_templates, AppLanguage.RU)
    item = next(value for value in items if value.catalog_id == user.template_id)
    assert item.read_only is False
    assert item.preferred_orientation == "landscape"


def test_any_masterlog_can_receive_independent_header_copy() -> None:
    controller = _controller()
    target = MasterlogTemplate(new_id(), "Target", header_elements=[])
    controller.session.project.masterlog_templates[target.template_id] = target
    curated_id = "factory-header:a4_geology_technology_gas_portrait"

    controller.apply_header_catalog_item(
        target.template_id, curated_id
    )
    assert target.header_elements
    assert target.properties["header_catalog_origin"] == curated_id

    saved = controller.save_header_to_catalog(target.template_id, "Сохранённая шапка")
    target.header_elements.clear()
    resolved = resolve_catalog_header(
        controller.session.project.masterlog_templates, saved.template_id
    )
    assert resolved.header_elements
    assert target.header_elements == []


def test_fit_header_to_page_scales_geometry_and_expands_height() -> None:
    controller = _controller()
    template = controller.create_header_template("Wide header")
    template.header_elements = []
    first = controller.add_header_element(
        template.template_id, element_type="text", x_mm=100.0, y_mm=5.0,
        width_mm=300.0, height_mm=20.0,
        properties={"text": "Wide", "font_size_mm": 6.0},
    )
    second = controller.add_header_element(
        template.template_id, element_type="field", x_mm=420.0, y_mm=35.0,
        width_mm=160.0, height_mm=30.0,
        properties={"field": "well.name", "font_size_mm": 4.0},
    )
    scale = controller.fit_header_to_page(template.template_id, 210.0)
    assert 0.0 < scale < 1.0
    assert min(item.x_mm for item in template.header_elements) == 2.0
    assert max(item.x_mm + item.width_mm for item in template.header_elements) <= 208.0
    assert template.header_height_mm >= max(item.y_mm + item.height_mm for item in template.header_elements)
    fitted_first = next(item for item in template.header_elements if item.element_id == first.element_id)
    fitted_second = next(item for item in template.header_elements if item.element_id == second.element_id)
    assert fitted_first.properties["font_size_mm"] < 6.0
    assert fitted_second.properties["font_size_mm"] < 4.0


def test_catalog_orientation_is_persisted_with_editor_page_geometry(tmp_path):
    from geoworkbench.project.controller import ProjectController
    from geoworkbench.printing.masterlog_renderer import masterlog_header_size_mm

    controller = _controller()
    header = controller.create_header_template("Custom landscape", preferred_orientation="landscape")
    assert header.properties["orientation"] == "landscape"
    assert masterlog_header_size_mm(header).width() >= 297.
    before = tuple((e.x_mm, e.y_mm, e.width_mm, e.height_mm) for e in header.header_elements)
    version = header.version
    controller.set_header_preferred_orientation(header.template_id, "portrait")
    assert header.properties["orientation"] == header.properties["preferred_orientation"] == "portrait"
    assert header.version == version + 1
    assert tuple((e.x_mm, e.y_mm, e.width_mm, e.height_mm) for e in header.header_elements) == before
    controller.set_header_preferred_orientation(header.template_id, "portrait")
    assert header.version == version + 1
    source = MasterlogTemplate(new_id(), "Complete Masterlog", page_format="A4",
                               properties={"orientation": "landscape", "header_fields": {"well.name": "Edited"}})
    controller.session.project.masterlog_templates[source.template_id] = source
    reusable = controller.save_header_to_catalog(source.template_id, "Reusable header")
    assert reusable.properties["preferred_orientation"] == "landscape"
    source.properties["header_fields"]["well.name"] = "Changed original"
    assert reusable.properties["header_fields"]["well.name"] == "Edited"
    path = tmp_path / "headers.geologpkg"
    ProjectController(session=controller.session).save_project(path)
    reopened = ProjectController().open_project(path)
    items = catalog_items(reopened.project.masterlog_templates, AppLanguage.EN)
    orientations = {item.catalog_id: item.preferred_orientation for item in items}
    assert orientations[header.template_id] == "portrait"
    assert orientations[reusable.template_id] == "landscape"
    assert reopened.project.masterlog_templates[reusable.template_id].properties["header_fields"]["well.name"] == "Edited"


def test_legacy_conflicting_orientation_and_header_overflow_share_geometry():
    from geoworkbench.domain.models import MasterlogHeaderElement
    from geoworkbench.printing.masterlog_renderer import masterlog_header_size_mm
    from geoworkbench.ui.header_preview_widget import _page_size_mm

    legacy = MasterlogTemplate(
        new_id(), "Legacy", page_format="A4", header_height_mm=25.,
        properties={"catalog_kind": HEADER_CATALOG_KIND, "preferred_orientation": "landscape",
                    "orientation": "portrait"},
        header_elements=[MasterlogHeaderElement("late", "text", 10., 72., 90., 8.,
                                                {"text": "SYNTHETIC"})],
    )
    assert _page_size_mm(legacy) == (297., 210.)
    size = masterlog_header_size_mm(legacy)
    assert size.width() == 297.
    assert size.height() >= 80.
    assert legacy.header_height_mm == 25.
    assert legacy.properties["orientation"] == "portrait"


def test_header_catalog_controls_are_localized_and_orientation_survives_refresh(qapp):
    from PySide6.QtWidgets import QPushButton
    from geoworkbench.ui.header_catalog_dialog import HeaderCatalogDialog

    labels = {
        AppLanguage.RU: ("Книжная", "Альбомная", "Редактировать...", "Элементов", "пользовательская"),
        AppLanguage.KK: ("Кітаптық", "Альбомдық", "Өңдеу...", "Элементтер", "пайдаланушының"),
        AppLanguage.EN: ("Portrait", "Landscape", "Edit...", "Elements", "user-created"),
    }
    for language, (portrait, landscape, edit, elements, kind) in labels.items():
        controller = _controller()
        template = controller.create_header_template("CUSTOM", preferred_orientation="portrait")
        dialog = HeaderCatalogDialog(controller, language=language, selection_mode=True)
        try:
            dialog.refresh(template.template_id)
            assert dialog.orientation.currentText() == portrait
            assert dialog.edit_button.text() == edit
            assert elements in dialog.details.text()
            assert kind in dialog.details.text()
            dialog.orientation.setCurrentIndex(dialog.orientation.findData("landscape"))
            assert dialog.orientation.currentText() == landscape
            assert template.properties["orientation"] == "landscape"
            dialog.refresh(template.template_id)
            assert dialog.orientation.currentText() == landscape
            dialog._use()
            assert dialog.selected_catalog_id == template.template_id
            if language != AppLanguage.RU:
                assert "Редактировать..." not in [b.text() for b in dialog.findChildren(QPushButton)]
        finally:
            dialog.close()


def test_saved_copy_from_editor_is_selected_for_next_print(qapp, monkeypatch):
    from geoworkbench.ui.header_catalog_dialog import HeaderCatalogDialog
    from geoworkbench.ui.masterlog_header_dialog import MasterlogHeaderDialog
    from PySide6.QtWidgets import QDialog, QInputDialog, QMessageBox

    for language in AppLanguage:
        controller = _controller()
        source = controller.create_header_template("Source", preferred_orientation="landscape")
        controller.update_header_fields(source.template_id, {"header.notes": "Edited data"})
        catalog = HeaderCatalogDialog(controller, language=language, selection_mode=True)
        catalog.refresh(source.template_id)

        monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Saved copy", True))
        monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)

        def save_and_close(editor):
            editor._save_to_header_catalog()
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(MasterlogHeaderDialog, "exec", save_and_close)
        try:
            catalog._open_editor(source.template_id)
            selected = catalog._selected_id()
            assert selected != source.template_id
            copied = controller.session.project.masterlog_templates[selected]
            assert copied.properties["header_fields"]["header.notes"] == "Edited data"
            assert copied.properties["preferred_orientation"] == "landscape"
            assert copied.header_elements == source.header_elements
            assert copied.header_elements is not source.header_elements
            catalog._use()
            assert catalog.selected_catalog_id == selected
        finally:
            catalog.close()


def test_copy_with_print_values_is_atomic_and_leaves_original_unchanged():
    import pytest

    controller = _controller()
    source = controller.create_header_template("Source", preferred_orientation="landscape")
    controller.update_header_fields(source.template_id, {"header.notes": "Original note"})
    before = set(controller.session.project.masterlog_templates)
    factory = "factory-header:a4_technology_landscape"
    with pytest.raises(ValueError):
        controller.copy_header_catalog_item(factory, "Invalid", header_fields={"header.notes": "x"*4001})
    assert set(controller.session.project.masterlog_templates) == before
    copied = controller.copy_header_catalog_item(
        source.template_id, "Print-specific", header_fields={"header.notes": "Edited note"},
    )
    assert copied.properties["header_fields"] == {"header.notes": "Edited note"}
    assert source.properties["header_fields"] == {"header.notes": "Original note"}
    assert copied.properties["preferred_orientation"] == "landscape"


def test_print_data_factory_cancel_then_save_is_independent_and_reusable(qapp, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QWidget, QDialog, QInputDialog, QDialogButtonBox
    from geoworkbench.project.controller import ProjectController
    from geoworkbench.ui.main_window import MainWindow
    from geoworkbench.ui.masterlog_header_dialog import HeaderDataDialog

    for language in AppLanguage:
        controller = _controller()
        parent = QWidget()
        # QDialogs require a real QWidget parent; the harness uses separate
        # method binding for project state, passing the parent to the dialog.
        parent.session = controller.session
        parent.masterlog_template_controller = controller
        parent.language = language
        parent._update_title = lambda: None
        edit = MainWindow._edit_print_header_data_from_center.__get__(parent)
        factory = "factory-header:a4_technology_landscape"
        original = resolve_catalog_header(controller.session.project.masterlog_templates, factory)
        before_ids = set(controller.session.project.masterlog_templates)
        monkeypatch.setattr(HeaderDataDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
        assert edit(factory) is None
        assert set(controller.session.project.masterlog_templates) == before_ids

        def fill(dialog):
            assert "header.notes" in dialog.inputs
            dialog.inputs["header.notes"].setPlainText("Print-specific notes")
            box = dialog.findChild(QDialogButtonBox)
            assert box.button(QDialogButtonBox.StandardButton.Ok).text() == {
                AppLanguage.RU: "Сохранить", AppLanguage.KK: "Сақтау", AppLanguage.EN: "Save",
            }[language]
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(HeaderDataDialog, "exec", fill)
        monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Canceled", False))
        assert edit(factory) is None
        assert set(controller.session.project.masterlog_templates) == before_ids
        monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Print-specific header", True))
        selected = edit(factory)
        assert selected is not None
        saved = controller.session.project.masterlog_templates[selected]
        assert saved.properties["header_fields"]["header.notes"] == "Print-specific notes"
        assert saved.properties["preferred_orientation"] == "landscape"
        assert saved.header_elements == original.header_elements
        assert resolve_catalog_header(controller.session.project.masterlog_templates, factory) == original
        path = tmp_path / f"header-data-{language.value}.geologpkg"
        ProjectController(session=controller.session).save_project(path)
        reopened = ProjectController().open_project(path)
        assert reopened.project.masterlog_templates[selected].properties["header_fields"]["header.notes"] == "Print-specific notes"
        parent.close()


def test_direct_header_data_validation_messages_are_localized(qapp, monkeypatch):
    from PySide6.QtWidgets import QDialog, QMessageBox
    from geoworkbench.ui.masterlog_header_dialog import HeaderDataDialog

    for language in AppLanguage:
        controller = _controller()
        header = controller.create_header_template("Source")
        dialog = HeaderDataDialog(controller, header.template_id, language=language)
        errors = []
        monkeypatch.setattr(QMessageBox, "warning", lambda _p, _t, text: errors.append(text))
        try:
            dialog.inputs["header.notes"].setPlainText("x"*4001)
            dialog.accept()
            assert dialog.result() != QDialog.DialogCode.Accepted
            assert errors and {
                AppLanguage.RU: "4000 символов", AppLanguage.KK: "4000 таңбадан",
                AppLanguage.EN: "4000 characters",
            }[language] in errors[0]
            dialog.inputs["header.notes"].setPlainText("Readable note")
            dialog.accept()
            assert dialog.result() == QDialog.DialogCode.Accepted
            assert controller.header_fields(header.template_id).get("header.notes", "") == ""
        finally:
            dialog.close()
