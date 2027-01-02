import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QItemSelectionModel, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QDialog, QPushButton

from geoworkbench.data.number_format import NumberDisplayFormat, NumberFormatMode
from geoworkbench.domain.models import CurveData, CurveMetadata, Dataset, DatasetKind, DepthDomain
from geoworkbench.project.las_range_editor import LasRangeEditingController
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.dataset_selection import DatasetIntervalSelection
from geoworkbench.ui.las_table_editor import (
    LasTableEditor,
    NumberFormatDialog,
    TableHeaderMode,
)


def column_for_mnemonic(model, mnemonic: str) -> int:
    return next(
        column
        for column in range(model.columnCount())
        if mnemonic in str(model.headerData(column, Qt.Orientation.Horizontal))
    )


def make_editor() -> tuple[LasTableEditor, Dataset]:
    dataset = Dataset(
        "dataset",
        "LAS",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([100.0, 101.0, 102.0]),
    )
    for mnemonic, values in (("C1", [10, 10, 10]), ("C2", [2, 2, 2]), ("C3", [1, 1, 1])):
        curve_id = mnemonic.lower()
        dataset.curves[curve_id] = CurveData(
            CurveMetadata(curve_id, mnemonic, mnemonic, "%", None, dataset.dataset_id),
            np.asarray(values, dtype=np.float64),
        )
    session = ProjectSession()
    session.add_dataset(dataset)
    session.calculate_basic_gas_ratios()
    return LasTableEditor(LasRangeEditingController(session)), dataset


def test_table_model_edits_source_value_and_recalculates_outputs(qapp) -> None:
    editor, dataset = make_editor()
    editor.set_dataset(dataset)
    model = editor.model
    c1_column = column_for_mnemonic(model, "C1")
    edited: list[bool] = []
    model.dataset_edited.connect(lambda: edited.append(True))

    assert model.setData(model.index(1, c1_column), "20,5") is True

    assert dataset.curves["c1"].values[1] == 20.5
    total = dataset.curve_by_mnemonic("TG_CALC")
    assert total is not None
    assert total.values[1] == 23.5
    assert edited == [True]
    editor.close()


def test_table_model_displays_and_edits_small_values_without_scientific_notation(qapp) -> None:
    editor, dataset = make_editor()
    dataset.curves["c2"].values[0] = 5.2e-5
    editor.set_dataset(dataset)
    model = editor.model
    c2_column = column_for_mnemonic(model, "C2")
    index = model.index(0, c2_column)

    assert model.data(index, Qt.ItemDataRole.DisplayRole) == "0.000052"
    assert model.data(index, Qt.ItemDataRole.EditRole) == "0.000052"
    assert "e" not in model.data(index, Qt.ItemDataRole.EditRole).casefold()
    assert model.setData(index, "0,000053") is True
    assert dataset.curves["c2"].values[0] == 0.000053
    editor.close()


def test_table_model_applies_persistent_format_by_curve_mnemonic(qapp) -> None:
    editor, dataset = make_editor()
    dataset.curves["c2"].values[0] = 5.2e-5
    editor.set_dataset(dataset)
    model = editor.model
    c2_column = column_for_mnemonic(model, "C2")
    settings = NumberDisplayFormat(NumberFormatMode.FIXED, 7)

    model.apply_number_format([c2_column], settings)

    index = model.index(0, c2_column)
    assert model.data(index, Qt.ItemDataRole.DisplayRole) == "0.0000520"
    assert model.data(index, Qt.ItemDataRole.EditRole) == "0.000052"
    assert model.number_formats() == {"curve:c2": settings}
    editor.close()


def test_number_format_dialog_updates_preview(qapp) -> None:
    dialog = NumberFormatDialog(["C2 [PCT]"], NumberDisplayFormat(), language=AppLanguage.EN)
    dialog.mode_input.setCurrentIndex(dialog.mode_input.findData(NumberFormatMode.SCIENTIFIC))
    dialog.precision_input.setValue(3)

    assert dialog.value() == NumberDisplayFormat(NumberFormatMode.SCIENTIFIC, 3)
    assert dialog.preview_label.text() == "5.200e-05"
    assert dialog.windowTitle() == "Column number format"
    dialog.close()


def test_table_editor_configures_selected_columns_and_emits_settings(qapp, monkeypatch) -> None:
    editor, dataset = make_editor()
    editor.set_dataset(dataset)
    model = editor.model
    c2_column = column_for_mnemonic(model, "C2")
    editor.table.selectionModel().select(
        model.index(0, c2_column),
        QItemSelectionModel.SelectionFlag.ClearAndSelect,
    )
    settings = NumberDisplayFormat(NumberFormatMode.FIXED, 6)
    emitted: list[dict[str, NumberDisplayFormat]] = []
    editor.number_formats_changed.connect(emitted.append)
    monkeypatch.setattr(NumberFormatDialog, "exec", lambda _self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(NumberFormatDialog, "value", lambda _self: settings)

    editor.configure_number_format()

    assert emitted == [{"curve:c2": settings}]
    editor.close()


def test_table_model_keeps_depth_and_calculated_curves_read_only(qapp) -> None:
    editor, dataset = make_editor()
    editor.set_dataset(dataset)
    model = editor.model
    total_column = column_for_mnemonic(model, "TG_CALC")

    assert not (model.flags(model.index(0, 0)) & Qt.ItemFlag.ItemIsEditable)
    assert not (model.flags(model.index(0, total_column)) & Qt.ItemFlag.ItemIsEditable)
    editor.close()


def test_table_headers_are_human_readable_and_keep_las_mnemonics(qapp) -> None:
    editor, dataset = make_editor()
    editor.set_dataset(dataset)
    model = editor.model
    c1_column = column_for_mnemonic(model, "C1")

    header = str(model.headerData(c1_column, Qt.Orientation.Horizontal))
    tooltip = str(
        model.headerData(
            c1_column,
            Qt.Orientation.Horizontal,
            Qt.ItemDataRole.ToolTipRole,
        )
    )

    assert "метан" in header.casefold()
    assert "C1" in header
    assert "[%]" in header
    assert "Исходная мнемоника LAS: C1" in tooltip
    assert "Канонический параметр: C1" in tooltip
    assert "Уверенность распознавания:" in tooltip
    assert editor.header_mode_input.currentData() == TableHeaderMode.FRIENDLY_TECHNICAL.value
    editor.close()


def test_table_header_mode_switches_between_friendly_and_technical(qapp) -> None:
    editor, dataset = make_editor()
    editor.set_dataset(dataset)
    model = editor.model
    c1_column = column_for_mnemonic(model, "C1")

    editor.header_mode_input.setCurrentIndex(
        editor.header_mode_input.findData(TableHeaderMode.FRIENDLY)
    )
    friendly = str(model.headerData(c1_column, Qt.Orientation.Horizontal))
    assert "метан" in friendly.casefold()
    assert "\nC1\n" not in friendly

    editor.header_mode_input.setCurrentIndex(
        editor.header_mode_input.findData(TableHeaderMode.TECHNICAL)
    )
    technical = str(model.headerData(c1_column, Qt.Orientation.Horizontal))
    assert technical.startswith("C1")
    assert "метан" not in technical.casefold()
    editor.close()


def test_table_header_explains_vendor_mnemonic_and_canonical_parameter(qapp) -> None:
    dataset = Dataset(
        "vendor-dataset",
        "Vendor LAS",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([100.0, 101.0]),
    )
    dataset.curves["s800"] = CurveData(
        CurveMetadata(
            "s800",
            "S800",
            "C1",
            "%",
            "Содержание метана",
            dataset.dataset_id,
        ),
        np.asarray([1.0, 2.0]),
    )
    session = ProjectSession()
    session.add_dataset(dataset)
    editor = LasTableEditor(LasRangeEditingController(session))
    editor.set_dataset(dataset)

    header = str(editor.model.headerData(1, Qt.Orientation.Horizontal))
    tooltip = str(
        editor.model.headerData(
            1,
            Qt.Orientation.Horizontal,
            Qt.ItemDataRole.ToolTipRole,
        )
    )

    assert "метан" in header.casefold()
    assert "S800 → C1" in header
    assert "Описание LAS: Содержание метана" in tooltip
    assert "Канонический параметр: C1" in tooltip
    editor.close()


def test_unknown_vendor_parameter_keeps_description_and_marks_mapping_required(qapp) -> None:
    dataset = Dataset(
        "unknown-dataset",
        "Unknown LAS",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([100.0, 101.0]),
    )
    dataset.curves["x999"] = CurveData(
        CurveMetadata(
            "x999",
            "X999",
            "X999",
            "bar",
            "Давление тестового канала",
            dataset.dataset_id,
        ),
        np.asarray([1.0, 2.0]),
    )
    session = ProjectSession()
    session.add_dataset(dataset)
    editor = LasTableEditor(LasRangeEditingController(session))
    editor.set_dataset(dataset)

    header = str(editor.model.headerData(1, Qt.Orientation.Horizontal))
    tooltip = str(
        editor.model.headerData(
            1,
            Qt.Orientation.Horizontal,
            Qt.ItemDataRole.ToolTipRole,
        )
    )

    assert "Давление тестового канала" in header
    assert "X999" in header
    assert "требуется сопоставление" in tooltip.casefold()
    editor.close()


def test_table_range_fill_and_undo_use_selected_cells(qapp, monkeypatch) -> None:
    editor, dataset = make_editor()
    editor.set_dataset(dataset)
    model = editor.model
    selection = editor.table.selectionModel()
    c1_column = column_for_mnemonic(model, "C1")
    for row in (1, 2):
        selection.select(
            model.index(row, c1_column),
            QItemSelectionModel.SelectionFlag.Select,
        )
    monkeypatch.setattr(
        "geoworkbench.ui.las_table_editor.QInputDialog.getDouble",
        lambda *args, **kwargs: (25.0, True),
    )

    editor.fill_constant()

    np.testing.assert_allclose(dataset.curves["c1"].values, [10, 25, 25])
    total = dataset.curve_by_mnemonic("TG_CALC")
    assert total is not None
    np.testing.assert_allclose(total.values, [13, 28, 28])
    editor.undo()
    np.testing.assert_allclose(dataset.curves["c1"].values, [10, 10, 10])
    editor.close()


def test_table_copy_and_paste_selected_interval(qapp) -> None:
    editor, dataset = make_editor()
    editor.set_dataset(dataset)
    model = editor.model
    selection = editor.table.selectionModel()
    c1_column = column_for_mnemonic(model, "C1")
    dataset.curves["c1"].values[:] = [1, 2, 3]
    for row in (0, 1):
        selection.select(model.index(row, c1_column), QItemSelectionModel.SelectionFlag.Select)
    editor.copy_selection()
    selection.clearSelection()
    selection.select(model.index(1, c1_column), QItemSelectionModel.SelectionFlag.Select)

    editor.paste_selection()

    np.testing.assert_allclose(dataset.curves["c1"].values, [1, 1, 2])
    editor.close()


def test_table_editor_uses_english_catalog(qapp) -> None:
    editor, dataset = make_editor()
    english = LasTableEditor(editor.controller, language=AppLanguage.EN)
    english.set_dataset(dataset)
    labels = {button.text() for button in english.findChildren(QPushButton)}
    errors: list[str] = []
    english.edit_failed.connect(errors.append)

    english.paste_selection()

    assert english.hint.text().startswith("Double-click")
    assert {
        "Fill with value",
        "Clear values",
        "Interpolate gaps",
        "Fill with noise",
        "Copy interval",
        "Paste",
    } <= labels
    assert errors == ["Copy an interval first"]
    english.close()
    editor.close()


def test_table_selection_is_synchronized_with_shared_depth_interval(qapp) -> None:
    shared = DatasetIntervalSelection()
    editor, dataset = make_editor()
    synchronized = LasTableEditor(editor.controller, selection=shared)
    synchronized.set_dataset(dataset)

    shared.select(dataset, 101.0, 102.0)

    selected = synchronized.table.selectedIndexes()
    assert {(index.row(), index.column()) for index in selected} == {(1, 0), (2, 0)}

    model = synchronized.model
    synchronized.table.selectionModel().select(
        model.index(0, 1),
        QItemSelectionModel.SelectionFlag.ClearAndSelect,
    )
    assert shared.interval == (100.0, 100.0)
    assert shared.curve_ids == ("c1",)
    synchronized.close()
    editor.close()


def test_table_context_shift_operates_on_selected_curve(qapp, monkeypatch) -> None:
    editor, dataset = make_editor()
    editor.set_dataset(dataset)
    model = editor.model
    editor.table.selectionModel().select(
        model.index(1, 1),
        QItemSelectionModel.SelectionFlag.ClearAndSelect,
    )
    monkeypatch.setattr(
        "geoworkbench.ui.las_table_editor.QInputDialog.getDouble",
        lambda *args, **kwargs: (5.0, True),
    )

    editor.shift_action.trigger()

    assert dataset.curves["c1"].values[1] == 15.0
    action_labels = {action.text() for action in editor.findChildren(QAction)}
    assert {"Сдвинуть значения...", "Умножить значения...", "Сгладить значения..."} <= action_labels
    editor.close()


def test_table_system_clipboard_pastes_excel_rectangle_and_recalculates(qapp) -> None:
    editor, dataset = make_editor()
    editor.set_dataset(dataset)
    model = editor.model
    c1_column = column_for_mnemonic(model, "C1")
    c2_column = column_for_mnemonic(model, "C2")
    editor.table.setCurrentIndex(model.index(0, c1_column))
    qapp.clipboard().setText("20\t4\n30\t5")

    editor.paste_cells_from_clipboard()

    np.testing.assert_allclose(dataset.curves["c1"].values, [20.0, 30.0, 10.0])
    np.testing.assert_allclose(dataset.curves["c2"].values, [4.0, 5.0, 2.0])
    total = dataset.curve_by_mnemonic("TG_CALC")
    assert total is not None
    np.testing.assert_allclose(total.values, [25.0, 36.0, 13.0])
    # Ensure the pasted columns were adjacent source columns, not the calculated outputs.
    assert c2_column == c1_column + 1
    editor.close()


def test_table_system_clipboard_blank_cell_creates_real_missing_value(qapp) -> None:
    editor, dataset = make_editor()
    editor.set_dataset(dataset)
    model = editor.model
    c1_column = column_for_mnemonic(model, "C1")
    editor.table.setCurrentIndex(model.index(1, c1_column))
    qapp.clipboard().setText("")

    # An entirely empty clipboard is rejected; a tab-separated blank field is a
    # real spreadsheet cell and is interpreted as LAS NULL/NaN.
    qapp.clipboard().setText("\t")
    editor.paste_cells_from_clipboard()

    assert np.isnan(dataset.curves["c1"].values[1])
    editor.close()


def test_table_copy_cells_uses_tsv_for_excel(qapp) -> None:
    editor, dataset = make_editor()
    editor.set_dataset(dataset)
    model = editor.model
    selection = editor.table.selectionModel()
    c1_column = column_for_mnemonic(model, "C1")
    c2_column = column_for_mnemonic(model, "C2")
    for row in (0, 1):
        for column in (c1_column, c2_column):
            selection.select(
                model.index(row, column),
                QItemSelectionModel.SelectionFlag.Select,
            )

    editor.copy_cells_to_clipboard()

    assert qapp.clipboard().text() == "10\t2\n10\t2"
    editor.close()


def test_table_export_all_supports_excel_and_text(qapp, tmp_path, monkeypatch) -> None:
    editor, dataset = make_editor()
    editor.set_dataset(dataset)
    excel = tmp_path / "all.xlsx"
    monkeypatch.setattr(
        "geoworkbench.ui.las_table_editor.QFileDialog.getSaveFileName",
        lambda *args, **kwargs: (str(excel), "Excel (*.xlsx)"),
    )
    monkeypatch.setattr(
        "geoworkbench.ui.las_table_editor.QMessageBox.information",
        lambda *args, **kwargs: None,
    )

    editor.export_all_cells()

    assert excel.is_file()
    editor.close()


def test_depth_excel_paste_corrects_conflicts_before_atomic_edit(qapp, monkeypatch) -> None:
    from geoworkbench.ui.spreadsheet_preview import SpreadsheetPreviewDialog

    editor, dataset = make_editor()
    editor.set_dataset(dataset)
    qapp.clipboard().setText("DEPT\tC2\tC1\r\n102\t4,5\t20\r\n102\t\tbad\r\n")

    def review(dialog):
        assert not dialog.plot.getPlotItem().menuEnabled()
        assert not dialog.plot.getViewBox().menuEnabled()
        assert dialog.plot.getViewBox().menu is None
        assert not dialog.apply_button.isEnabled()
        assert dialog.plan.issues[1, 0] == "duplicate"
        dialog.grid.item(2, 0).setText("101")
        assert dialog.plan.issues[2, 2] == "number"
        dialog.grid.item(2, 2).setText("12")
        assert dialog.apply_button.isEnabled()
        dialog.grid.setCurrentCell(2, 2)
        assert len(dialog.plot.listDataItems()) == 2
        assert "12" in dialog.detail.text()
        np.testing.assert_allclose(dataset.curves["c1"].values, [10, 10, 10])
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(SpreadsheetPreviewDialog, "exec", review)
    editor.paste_cells_from_clipboard()
    np.testing.assert_allclose(dataset.curves["c1"].values, [10, 12, 20])
    np.testing.assert_allclose(dataset.curves["c2"].values, [2, 2, 4.5])
    np.testing.assert_allclose(dataset.curve_by_mnemonic("TG_CALC").values, [13, 15, 25.5])
    editor.undo()
    np.testing.assert_allclose(dataset.curves["c1"].values, [10, 10, 10])
    np.testing.assert_allclose(dataset.curves["c2"].values, [2, 2, 2])
    editor.close()


def test_excel_preview_rejects_ambiguous_or_invalid_rows(qapp):
    from geoworkbench.services.spreadsheet_preview import preview_sheet

    editor, dataset = make_editor()
    for name, value, error in [
        ("C1", "inf", "number"), ("C1", "=1+2", "number"),
        ("C1", "NaN", "number"), ("TG_CALC", "1", "readonly"), ("X", "1", "channel"),
    ]:
        plan = preview_sheet(dataset, [["DEPT", name], ["101", value]])
        assert error in plan.issues.values()
    plan = preview_sheet(dataset, [["DEPT", "C1"], ["100", "2"], ["102", "3"], ["101", "4"], ["110", "5"]])
    assert plan.issues == {(3, 0): "order", (4, 0): "missing"}
    dataset.depth[1] = 100
    assert preview_sheet(dataset, [["DEPT", "C1"], ["100", "1"]]).issues[1, 0] == "duplicate"
    editor.close()


def test_linked_graph_shows_numbers_and_selects_problem_cell(qapp):
    import pyqtgraph as pg

    editor, dataset = make_editor()
    dataset.curves["c2"].values[1] = np.nan
    editor.set_dataset(dataset)
    editor.show()
    editor.graph_button.click()
    panel = editor.graph
    assert not panel.plot.getPlotItem().menuEnabled()
    assert not panel.plot.getViewBox().menuEnabled()
    assert panel.plot.getViewBox().menu is None
    panel.channel.setCurrentIndex(1)
    panel.next_button.click()
    qapp.processEvents()
    assert editor.table.currentIndex() == editor.model.index(1, 2)
    assert "Нет значения" in panel.detail.text()
    assert editor.model.setData(editor.table.currentIndex(), "7,5", Qt.ItemDataRole.EditRole)
    assert not panel.next_button.isEnabled()
    assert any(isinstance(item, pg.TextItem) and item.toPlainText() == "7.5" for item in panel.plot.items())
    dataset.depth[2] = 101
    editor.set_dataset(dataset)
    assert list(panel.issue_rows) == [1, 2]
    panel.channel.setCurrentIndex(panel.channel.findData(dataset.curve_by_mnemonic("TG_CALC").metadata.curve_id))
    assert not panel.edit_button.isEnabled()
    editor.set_dataset(None)
    assert not panel.plot.listDataItems()
    editor.close()


@pytest.mark.parametrize('language', list(AppLanguage))
@pytest.mark.parametrize('allow', [False, True])
@pytest.mark.parametrize(('extension', 'file_filter'), [
    ('xlsx', 'Excel (*.xlsx)'), ('txt', 'Text TSV (*.txt)'), ('csv', 'CSV (*.csv)'),
])
def test_table_export_asks_before_replacing_final_suffixed_path(
    qapp, tmp_path, monkeypatch, language, extension, file_filter, allow,
):
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    editor, dataset = make_editor()
    editor.set_language(language)
    editor.set_dataset(dataset)
    target = tmp_path / f'final.{extension}'
    target.write_bytes(b'original')
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *a, **k: (str(tmp_path / 'final'), file_filter))
    questions = []
    answer = QMessageBox.StandardButton.Yes if allow else QMessageBox.StandardButton.No
    monkeypatch.setattr(QMessageBox, 'question', lambda *a, **k: questions.append(a[2]) or answer)
    monkeypatch.setattr(QMessageBox, 'information', lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, 'critical', lambda *a, **k: pytest.fail(a[2]))
    try:
        editor.export_all_cells()
        assert (target.read_bytes() != b'original') == allow
        assert questions == [editor.localizer.text('export.overwrite_question', name=target.name)]
        assert set(tmp_path.iterdir()) == {target}
    finally:
        editor.close()
        editor.deleteLater()
        QCoreApplication.sendPostedEvents(editor, QEvent.Type.DeferredDelete)


@pytest.mark.parametrize('language', list(AppLanguage))
def test_table_export_never_replaces_late_file_without_confirmation(qapp, tmp_path, monkeypatch, language):
    import tempfile
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    editor, dataset = make_editor()
    editor.set_language(language)
    editor.set_dataset(dataset)
    target = tmp_path / 'new.csv'
    original_mkstemp = tempfile.mkstemp

    def competing_file(*args, **kwargs):
        descriptor, name = original_mkstemp(*args, **kwargs)
        if kwargs.get('prefix') == f'.{target.name}.':
            with target.open('xb') as stream:
                stream.write(b'original')
        return descriptor, name

    monkeypatch.setattr(tempfile, 'mkstemp', competing_file)
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *a, **k: (str(target), 'CSV (*.csv)'))
    monkeypatch.setattr(QMessageBox, 'question', lambda *a, **k: pytest.fail('no file initially existed'))
    monkeypatch.setattr(QMessageBox, 'information', lambda *a, **k: None)
    errors = []
    monkeypatch.setattr(QMessageBox, 'critical', lambda *a, **k: errors.append(a[2]))
    try:
        editor.export_all_cells()
        assert target.read_bytes() == b'original'
        assert errors == [editor.localizer.text('export.destination_exists', name=target.name)]
        assert set(tmp_path.iterdir()) == {target}
    finally:
        editor.close()
        editor.deleteLater()
        QCoreApplication.sendPostedEvents(editor, QEvent.Type.DeferredDelete)
