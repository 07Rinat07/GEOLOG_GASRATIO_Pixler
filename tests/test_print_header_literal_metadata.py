from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextDocument
from shiboken6 import delete, isValid

from geoworkbench.domain.models import MasterlogHeaderElement
from geoworkbench.forms.models import FormAxisKind, FormDocument, FormPageOrientation
from geoworkbench.printing.print_job import PrintExportPreferences
from geoworkbench.printing.print_variant_handoff import HeaderPrintSelection, PrintVariantPresentation
from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui.header_catalog_dialog import HeaderCatalogDialog
from geoworkbench.ui.masterlog_header_dialog import MasterlogHeaderDialog
from geoworkbench.ui.print_center_dialog import PrintCenterDialog


@pytest.mark.parametrize("language", list(AppLanguage))
def test_authored_header_catalog_metadata_is_literal_not_rich_markup(qapp, language):
    controller = MasterlogTemplateController(ProjectSession())
    name = "Well <b>alpha</b> & beta"
    description = 'Literal <img src="not-a-resource.png"> and <i>notes</i>'
    template = controller.create_header_template(name)
    template.properties["catalog_description"] = description
    dialog = HeaderCatalogDialog(controller, language=language)
    try:
        dialog.refresh(template.template_id)
        rich = dialog.details.text()
        doc = QTextDocument()
        doc.setHtml(rich)
        text = doc.toPlainText()
        assert name in text
        assert description in text
        assert '<img src="not-a-resource.png">' not in rich
    finally:
        dialog.close()
        if isValid(dialog):
            delete(dialog)


@pytest.mark.parametrize("language", list(AppLanguage))
def test_authored_header_element_inspector_displays_literal_markup(qapp, language):
    controller = MasterlogTemplateController(ProjectSession())
    template = controller.create_header_template("Test header")
    user_text = "Sample <b>literal</b> & <img src='not-a-resource.png'>"
    element = MasterlogHeaderElement("test-text", "text", 5., 5., 150., 12.,
                                     {"text": user_text, "font_size_mm": 2.})
    template.header_elements = [element]
    dialog = MasterlogHeaderDialog(controller, template.template_id, language=language)
    try:
        dialog._activate_preview_element(element.element_id)
        assert dialog._selected() is not None
        dialog._refresh_inspector()
        doc = QTextDocument()
        doc.setHtml(dialog.inspector_title.text())
        assert user_text in doc.toPlainText()
    finally:
        dialog.close()
        if isValid(dialog):
            delete(dialog)


@pytest.mark.parametrize("language", list(AppLanguage))
def test_linked_print_form_label_does_not_render_authored_rich_text(qapp, language):
    form = FormDocument.create("Form <b>literal</b> & notes", FormAxisKind.DEPTH,
                               authored_language=language.value,
                               preferred_page_orientation=FormPageOrientation.PORTRAIT)
    selection = HeaderPrintSelection(form, "header", language, FormPageOrientation.PORTRAIT)
    dialog = PrintCenterDialog(
        language=language, header_choices=(("header", "Header"),),
        initial_header_template_id="header",
        initial_preferences=PrintExportPreferences(output_language=language),
        linked_variant_callback=lambda *_: PrintVariantPresentation(selection, ()),
    )
    try:
        assert form.name in dialog.linked_form_label.text()
        assert dialog.linked_form_label.textFormat() == Qt.TextFormat.PlainText
    finally:
        dialog.close()
        if isValid(dialog):
            delete(dialog)
