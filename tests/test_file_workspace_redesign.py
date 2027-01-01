from __future__ import annotations

from pathlib import Path
from weakref import ref

import fitz
import pytest
from PySide6.QtWidgets import QApplication, QFrame, QTabWidget
from shiboken6 import isValid

from geoworkbench.ui.file_workspace_production import FileWorkspaceWidget


def _application() -> QApplication:
    application = QApplication.instance()
    if application is None:
        application = QApplication([])
    return application


def _select_data(combo, value: str) -> None:
    index = combo.findData(value)
    assert index >= 0, value
    combo.setCurrentIndex(index)


def _write_pdf(path: Path, pages: int = 2) -> None:
    document = fitz.open()
    try:
        for page_number in range(pages):
            page = document.new_page()
            page.insert_text((72, 72), f"PAGE {page_number + 1}")
        document.save(path)
    finally:
        document.close()


def test_modern_workspace_is_discoverable_and_has_command_bar() -> None:
    _application()
    widget = FileWorkspaceWidget(language="ru")

    assert widget.objectName() == "modernFileWorkspace"
    assert widget.tab_title("ru") == "Файлы / PDF / Калькулятор"
    assert widget.sections.tabPosition() == QTabWidget.TabPosition.North
    assert widget.findChild(QFrame, "filesHeader") is not None
    assert widget.findChild(QFrame, "commandBar") is not None
    assert widget.findChild(QFrame, "contextBar") is not None

    widget.deleteLater()


def test_document_command_bar_releases_previous_layout_items(qapp) -> None:
    previous_items = []

    class ObservedWorkspace(FileWorkspaceWidget):
        def _rebuild_document_page(self) -> None:
            toolbar = self.sections.widget(0).layout().itemAt(0).layout()
            for control in (self.page_label, self.zoom_spin):
                index = toolbar.indexOf(control)
                assert index >= 0
                previous_items.append(ref(toolbar.itemAt(index)))
            super()._rebuild_document_page()

    workspace = ObservedWorkspace()
    try:
        bar = workspace.findChild(QFrame, "commandBar")
        assert bar is not None
        assert bar.layout().indexOf(workspace.page_label) >= 0
        assert bar.layout().indexOf(workspace.zoom_spin) >= 0
        assert len(previous_items) == 2
        assert all(item() is None or not isValid(item()) for item in previous_items)
    finally:
        workspace.deleteLater()


def test_calculator_and_converter_update_live_without_stale_result() -> None:
    application = _application()
    widget = FileWorkspaceWidget(language="ru")

    widget.expression_input.setText("sqrt(144) + 2 1/2")
    application.processEvents()
    assert widget.expression_result.text() == "14.5"

    _select_data(widget.converter_category, "volume")
    application.processEvents()
    _select_data(widget.converter_source, "ml")
    _select_data(widget.converter_target, "l")
    widget.converter_value.setText("7 1/2")
    application.processEvents()
    widget._convert_units_live()

    assert widget.converter_result.text() == "0.0075"
    assert "7.5 мл" in widget._converter_equation.text()
    assert "0.0075 л" in widget._converter_equation.text()

    _select_data(widget.converter_source, "l")
    _select_data(widget.converter_target, "ml")
    application.processEvents()
    widget._convert_units_live()
    assert widget.converter_result.text() == "7500"

    widget.deleteLater()


@pytest.mark.parametrize("language", ["ru", "kk", "en"])
def test_engineering_scientific_results_and_reverse_conversion(language: str, qapp) -> None:
    widget = FileWorkspaceWidget(language=language)
    cases = (
        ("area", "ha", "mm2", "1", "1e+10", 1.0),
        ("mass", "t", "mg", "10", "1e+10", 10.0),
        ("length", "mm", "km", "0.0001", "1e-10", 0.0001),
    )
    try:
        for category, source, target, entered, expected, original in cases:
            _select_data(widget.converter_category, category)
            _select_data(widget.converter_source, source)
            _select_data(widget.converter_target, target)
            widget.converter_value.setText(entered)
            qapp.processEvents()
            widget._convert_units_live()
            assert widget.converter_result.text() == expected
            equation = widget._converter_equation.text()
            assert equation.endswith(f"= {expected} {widget.converter_target.currentText()}")
            assert not widget._converter_error.text()

            widget.expression_input.setText(expected)
            qapp.processEvents()
            assert widget.expression_result.text() == expected
            assert not widget._calculator_error.text()

            _select_data(widget.converter_source, target)
            _select_data(widget.converter_target, source)
            widget.converter_value.setText(widget.expression_result.text())
            qapp.processEvents()
            widget._convert_units_live()
            assert float(widget.converter_result.text()) == pytest.approx(
                original, rel=1e-12, abs=0.0
            )
            assert not widget._converter_error.text()
    finally:
        widget.deleteLater()


def test_pdf_page_sidebar_and_context_tools_follow_document_type(tmp_path: Path) -> None:
    _application()
    source = tmp_path / "two-pages.pdf"
    _write_pdf(source)
    widget = FileWorkspaceWidget(language="ru")

    widget.document_service.open(source)
    widget._refresh_document()

    assert widget._page_list.count() == 2
    assert widget._page_list.currentRow() == 0
    assert all(button.isEnabled() for button in widget._pdf_tools)
    assert all(not button.isEnabled() for button in widget._image_tools)
    assert widget.document_service.page_index == 0

    widget._page_list.setCurrentRow(1)
    assert widget.document_service.page_index == 1
    assert widget.page_label.text() == "Страница 2 / 2"

    widget.deleteLater()
