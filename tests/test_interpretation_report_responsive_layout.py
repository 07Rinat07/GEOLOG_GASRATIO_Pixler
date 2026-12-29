from __future__ import annotations

from gc import get_referents
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QLayout, QWidgetItem
from shiboken6 import delete, isValid

from geoworkbench.project.interpretation_calculation_controller import (
    InterpretationCalculationController,
)
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui.interpretation_report_workspace import InterpretationReportWorkspace


def _grid_position(workspace, widget) -> tuple[int, int, int, int]:
    layout = workspace._configuration_grid
    for index in range(layout.count()):
        item = layout.itemAt(index)
        if item.widget() is widget:
            return layout.getItemPosition(index)
    raise AssertionError(f"Widget {widget.objectName()} is absent from configuration grid")


def _export_grid_position(workspace, widget) -> tuple[int, int, int, int]:
    layout = workspace._export_grid
    for index in range(layout.count()):
        item = layout.itemAt(index)
        if item.widget() is widget:
            return layout.getItemPosition(index)
    raise AssertionError(f"Widget {widget.objectName()} is absent from export grid")


def test_rebuilding_report_releases_items_from_discarded_nested_layouts(qapp) -> None:
    workspace = InterpretationReportWorkspace(InterpretationCalculationController(ProjectSession()))
    try:
        layouts = workspace.findChildren(QLayout)
        # Snapshot before calling itemAt(), which can change PySide ownership.
        # Compare identities only. Calling widget() on a stale item can crash Qt.
        registered = {
            id(item) for layout in layouts for item in get_referents(layout)
            if isinstance(item, QWidgetItem) and isValid(item)
        }
        active = {id(layout.itemAt(i)) for layout in layouts for i in range(layout.count())}
        assert registered <= active
        assert workspace.isAncestorOf(workspace.report_mode)
        assert workspace.isAncestorOf(workspace.show_normalized_gas_button)
    finally:
        delete(workspace)


def test_interpretation_workspace_uses_collapsible_left_preview_sidebar(qapp) -> None:
    workspace = InterpretationReportWorkspace(
        InterpretationCalculationController(ProjectSession()),
        language=AppLanguage.RU,
    )
    workspace.resize(1_600, 900)
    workspace.show()
    qapp.processEvents()

    assert workspace.page_header.isVisible()
    assert workspace.main_splitter.orientation() == Qt.Orientation.Horizontal
    assert workspace.main_splitter.widget(0) is workspace.configuration_scroll
    assert workspace.main_splitter.widget(1) is workspace.report_panel
    assert workspace.preview_sidebar.isAncestorOf(workspace.preview_toggle)
    assert workspace.preview_toggle.text() == "3. Проверить отчёт"
    assert "Показывает или скрывает" in workspace.preview_toggle.toolTip()
    assert not workspace.preview_toggle.isChecked()
    assert workspace.configuration_scroll.isVisible()
    assert not workspace.report_panel.isVisible()
    assert workspace.report_panel.isAncestorOf(workspace.preview)
    assert workspace.log_panel.isAncestorOf(workspace.status)
    assert workspace.log_scroll.maximumHeight() <= 150
    assert not workspace.methodology_panel.isVisible()
    assert not workspace.log_panel.isVisible()
    assert workspace.normalized_gas_mode.minimumWidth() == 0
    assert workspace._configuration_columns == 2
    assert _grid_position(workspace, workspace.normalized_gas_panel) == (0, 0, 2, 1)
    assert _grid_position(workspace, workspace.settings_panel) == (0, 1, 1, 1)
    assert _grid_position(workspace, workspace.dexp_quality_panel) == (1, 1, 1, 1)

    workspace.preview_toggle.setChecked(True)
    qapp.processEvents()
    assert workspace.report_panel.isVisible()
    assert workspace.configuration_scroll.isVisible()
    assert workspace.preview_toggle.arrowType() == Qt.ArrowType.LeftArrow

    workspace.preview_toggle.setChecked(False)
    qapp.processEvents()
    assert not workspace.report_panel.isVisible()
    assert workspace.configuration_scroll.isVisible()
    assert workspace.preview_toggle.arrowType() == Qt.ArrowType.RightArrow

    workspace.methodology_toggle.setChecked(True)
    qapp.processEvents()
    assert workspace.methodology_panel.isVisible()
    assert workspace.methodology_toggle.arrowType() == Qt.ArrowType.DownArrow
    workspace.close()
    delete(workspace)


def test_interpretation_workspace_replaces_controls_with_preview_on_narrow_window(qapp) -> None:
    workspace = InterpretationReportWorkspace(
        InterpretationCalculationController(ProjectSession()),
        language=AppLanguage.EN,
    )
    workspace.resize(1_050, 820)
    workspace.show()
    qapp.processEvents()

    assert workspace._configuration_columns == 1
    assert _grid_position(workspace, workspace.normalized_gas_panel) == (0, 0, 1, 1)
    assert _grid_position(workspace, workspace.dexp_quality_panel) == (1, 0, 1, 1)
    assert _grid_position(workspace, workspace.settings_panel) == (2, 0, 1, 1)
    assert workspace.configuration_content.maximumWidth() == 940
    assert workspace.page_title.text() == "Gas logging interpretation"
    assert workspace.report_title.text() == "Report preview"
    assert workspace.preview_toggle.text() == "3. Review report"
    assert not workspace.report_panel.isVisible()
    assert workspace.configuration_scroll.isVisible()

    workspace.preview_toggle.setChecked(True)
    qapp.processEvents()
    assert workspace.report_panel.isVisible()
    assert not workspace.configuration_scroll.isVisible()

    workspace.preview_toggle.setChecked(False)
    qapp.processEvents()
    assert not workspace.report_panel.isVisible()
    assert workspace.configuration_scroll.isVisible()
    workspace.close()
    delete(workspace)



@pytest.mark.parametrize("language", [AppLanguage.RU, AppLanguage.KK, AppLanguage.EN])
def test_interpretation_workspace_has_no_horizontal_control_clipping_at_900x650(
    qapp,
    language: AppLanguage,
) -> None:
    workspace = InterpretationReportWorkspace(
        InterpretationCalculationController(ProjectSession()),
        language=language,
    )
    workspace.resize(900, 650)
    workspace.show()
    qapp.processEvents()

    viewport = workspace.configuration_scroll.viewport()
    assert workspace._configuration_columns == 1
    assert workspace.configuration_scroll.horizontalScrollBar().maximum() == 0
    assert workspace.configuration_shell.width() <= viewport.width()

    for control in (
        workspace.normalized_gas_mode,
        workspace.configure_drilling_inputs_button,
        workspace.recalculate_all_button,
        workspace.refresh_chart_report_button,
        workspace.calculate_normalized_gas_button,
        workspace.show_normalized_gas_button,
        workspace.report_mode,
        workspace.report_output_language,
        workspace.normal_density,
        workspace.threshold,
        workspace.total_gas_lod,
        workspace.rop_reference,
        workspace.bit_reference,
        workspace.flow_reference,
        workspace.gas_efficiency,
        workspace.calculate_button,
        workspace.refresh_button,
    ):
        top_left = control.mapTo(viewport, QPoint(0, 0))
        assert top_left.x() >= 0, (language, control.objectName(), top_left.x())
        assert top_left.x() + control.width() <= viewport.width(), (
            language,
            control.objectName(),
            top_left.x(),
            control.width(),
            viewport.width(),
        )

    workspace.close()
    delete(workspace)


def test_interpretation_workspace_keeps_export_actions_visible_at_laptop_height(qapp) -> None:
    workspace = InterpretationReportWorkspace(
        InterpretationCalculationController(ProjectSession()),
        language=AppLanguage.EN,
    )
    workspace.resize(900, 430)
    workspace.show()
    qapp.processEvents()

    workspace.preview_toggle.setChecked(True)
    qapp.processEvents()

    assert workspace.preview.minimumHeight() == 0
    assert workspace.log_scroll.maximumHeight() == 90
    assert workspace.report_panel.isAncestorOf(workspace.export_footer)
    assert workspace.report_panel.isVisible()
    assert workspace.pdf_button.isVisible()
    assert workspace.print_button.isVisible()
    assert workspace.export_footer.mapTo(workspace, QPoint(0, 0)).y() < workspace.preview.mapTo(
        workspace, QPoint(0, 0)
    ).y()
    assert workspace.xlsx_button.text() == "Excel (.xlsx)"
    assert workspace.docx_button.text() == "Word (.docx)"
    assert workspace.pdf_button.text() == "PDF"
    assert workspace.print_button.text() == "Print"
    assert not workspace.export_label.isVisible()
    assert _export_grid_position(workspace, workspace.xlsx_button) == (0, 0, 1, 1)
    assert _export_grid_position(workspace, workspace.docx_button) == (0, 1, 1, 1)
    assert _export_grid_position(workspace, workspace.word_orientation_label) == (1, 0, 1, 1)
    assert _export_grid_position(workspace, workspace.word_orientation) == (1, 1, 1, 1)
    assert _export_grid_position(workspace, workspace.pdf_button) == (2, 0, 1, 1)
    assert _export_grid_position(workspace, workspace.print_button) == (2, 1, 1, 1)

    for button in (workspace.xlsx_button, workspace.docx_button, workspace.pdf_button, workspace.print_button):
        top_left = button.mapTo(workspace, QPoint(0, 0))
        assert top_left.y() >= 0
        assert top_left.y() + button.height() <= workspace.height()

    workspace.close()
    delete(workspace)

def test_interpretation_workspace_back_button_is_visible_localized_and_emits(qapp) -> None:
    workspace = InterpretationReportWorkspace(
        InterpretationCalculationController(ProjectSession()),
        language=AppLanguage.RU,
    )
    workspace.resize(1_200, 800)
    workspace.show()
    qapp.processEvents()

    requested: list[bool] = []
    workspace.back_requested.connect(lambda: requested.append(True))

    assert workspace.back_button.isVisible()
    assert workspace.back_button.text() == "Назад"
    assert workspace.back_button.arrowType() == Qt.ArrowType.LeftArrow
    assert "другой отчёт" in workspace.back_button.toolTip()
    assert workspace.back_button.accessibleName() == "Назад к выбору отчёта"

    workspace.back_button.click()
    qapp.processEvents()
    assert requested == [True]

    workspace.set_language(AppLanguage.EN)
    assert workspace.back_button.text() == "Back"
    assert "another report" in workspace.back_button.toolTip()
    assert workspace.back_button.accessibleName() == "Back to report selection"
    workspace.close()
    delete(workspace)


def test_main_window_connects_report_back_button_to_detached_dialog_safe_home() -> None:
    source = Path("src/geoworkbench/ui/main_window.py").read_text(encoding="utf-8")

    assert "self._show_home_from_interpretation_report" in source
    assert "report_dialog = getattr(self, \"interpretation_report_dialog\", None)" in source
    assert "report_dialog.hide()" in source
    assert "self._show_home()" in source



def test_compact_export_label_is_owned_even_when_not_laid_out(qapp):
    workspace = InterpretationReportWorkspace(InterpretationCalculationController(ProjectSession()))
    label = workspace.export_label
    try:
        workspace.resize(900, 430)
        workspace.show()
        workspace.preview_toggle.setChecked(True)
        qapp.processEvents()
        assert label.isHidden()
        assert label.parent() is workspace.export_footer
        assert workspace.export_footer.isAncestorOf(label)
    finally:
        workspace.close()
        delete(workspace)
    assert not isValid(label)
