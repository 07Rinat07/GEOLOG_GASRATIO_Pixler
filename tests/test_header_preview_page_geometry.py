from copy import deepcopy

import pytest
from PySide6.QtCore import QSize

from geoworkbench.domain.models import MasterlogHeaderElement, MasterlogTemplate
from geoworkbench.printing.document_renderer import PrintDocumentContext, _planned_full_header_band_height_mm
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui import header_preview_widget as preview


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("width,height,expected", [
    (210., 160., 297. * .34),  # tall header
    (420., 60., 30.),          # element wider than the sheet
    (210., 6., 15.),           # minimum document band
])
def test_page_preview_matches_print_band(qapp, monkeypatch, language, width, height, expected):
    template = MasterlogTemplate(
        "header", "Test", page_format="A4", header_height_mm=height,
        header_elements=[MasterlogHeaderElement("label", "text", 0., 0., width, height, {"text": "Test"})],
    )
    original = deepcopy(template)
    session = ProjectSession()
    context = PrintDocumentContext("Test", language=language, session=session, header_template=template)
    planned = _planned_full_header_band_height_mm(context, content_width_mm=210., content_height_mm=297.)
    assert planned == pytest.approx(expected)
    observed = []
    paint = preview.paint_masterlog_header

    def capture(painter, rect, *args, **kwargs):
        observed.append((rect.height() * 210. / rect.width(), kwargs["language"]))
        paint(painter, rect, *args, **kwargs)

    monkeypatch.setattr(preview, "paint_masterlog_header", capture)
    image = preview.render_header_preview_pixmap(
        template, session, QSize(640, 520), language=language, mode="page",
    )
    assert not image.isNull()
    assert observed == [(pytest.approx(expected), language)]
    assert template == original


@pytest.mark.parametrize("paper,properties,expected", [
    ("LETTER", {"preferred_orientation": "landscape", "orientation": "portrait"}, (279.4, 215.9)),
    ("custom", {"custom_width_mm": 240., "custom_height_mm": 620.}, (240., 620.)),
    ("custom", {"custom_width_mm": True, "custom_height_mm": 9000.}, (210., 297.)),
    ("roll", {"custom_width_mm": 305., "orientation": "landscape"}, (305., 340.)),
])
def test_editor_and_preview_share_page_dimensions(qapp, paper, properties, expected):
    from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
    from geoworkbench.ui.masterlog_header_dialog import MasterlogHeaderDialog

    session = ProjectSession()
    template = MasterlogTemplate(
        "header", "Test", page_format=paper, header_height_mm=160., properties=properties,
    )
    session.project.masterlog_templates[template.template_id] = template
    original = deepcopy(template)
    editor = MasterlogHeaderDialog(MasterlogTemplateController(session), template.template_id)
    try:
        assert editor._page_size_mm() == pytest.approx(expected)
        assert preview._page_size_mm(template) == pytest.approx(expected)
        assert template == original
    finally:
        editor.close()
        editor.deleteLater()
