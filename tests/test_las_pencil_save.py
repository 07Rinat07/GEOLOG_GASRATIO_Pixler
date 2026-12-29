from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QInputDialog, QMessageBox
from shiboken6 import delete

from geoworkbench.data.las_adapter import import_las
from geoworkbench.data.las_import_policy import LasImportMode
from geoworkbench.services.curve_editing import stroke_sample_indices
from geoworkbench.tablet.curve_pencil_state import CurvePencilMode
from geoworkbench.tablet.models import TabletLayout
from geoworkbench.ui.main_window import MainWindow


@pytest.fixture
def imported_window(qapp, tmp_path, monkeypatch):
    window = MainWindow()
    try:
        window.resize(1250, 850)
        window.show()
        source = Path(__file__).parent / "fixtures/las_sync/01_initial.las"
        original = source.read_bytes()
        with monkeypatch.context() as patch:
            patch.setattr(window, "_review_imported_dataset", lambda dataset, *args: dataset)
            patch.setattr(window, "_automatic_project_target", lambda: tmp_path / "edited.geologpkg")
            window._open_las_files((source,), LasImportMode.COMPATIBLE)
            qapp.processEvents()
            yield window
            assert source.read_bytes() == original
    finally:
        try:
            assert window.close()
        finally:
            # pytest can still retain the yielded wrapper after this teardown.
            delete(window)


def test_short_mouse_stroke_survives_project_and_las_reopen(imported_window, qapp, tmp_path):
    window = imported_window
    view = window.tablet_view
    window.pencil_action.trigger()
    qapp.processEvents()
    track, mnemonic = view.curve_pencil_target
    curve = window.session.current_dataset.curve_by_mnemonic(mnemonic)
    before = curve.values.copy()
    plot = view._rendered[track].plot
    viewport = plot.viewport()
    first = plot.mapFromScene(plot.getViewBox().mapViewToScene(QPointF(0.8, 1000.06)))
    second = plot.mapFromScene(plot.getViewBox().mapViewToScene(QPointF(0.2, 1000.18)))
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, pos=first)
    QTest.mouseMove(viewport, second)
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, pos=second)
    qapp.processEvents()
    expected = curve.values.copy()
    assert expected[0] != before[0]
    np.testing.assert_array_equal(expected[1:], before[1:])
    assert window.session.dirty
    window.undo_curve_edit()
    np.testing.assert_allclose(curve.values, before)
    window.redo_curve_edit()
    window.save_action.trigger()
    assert not window.session.dirty
    path = window._export_current_dataset_to_path(tmp_path / "edited.las")
    saved = import_las(path).curve_by_mnemonic(mnemonic)
    np.testing.assert_allclose(saved.values, expected, atol=1e-5)
    session = window.project_controller.open_project(tmp_path / "edited.geologpkg")
    np.testing.assert_allclose(session.current_dataset.curve_by_mnemonic(mnemonic).values, expected)


def test_pending_points_cancel_or_apply_before_save(imported_window, monkeypatch, tmp_path):
    window = imported_window
    view = window.tablet_view
    assert view.activate_curve_pencil_for_mnemonic("ROP")
    view._select_curve_pencil_mode(CurvePencilMode.CONNECT_POINTS)
    view._curve_pencil_points = [
        view._curve_pencil_point_from_values(1000, 16),
        view._curve_pencil_point_from_values(1001, 18),
    ]
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Cancel)
    assert window.save_project() is None
    assert not (tmp_path / "edited.geologpkg").exists()
    assert view.has_pending_curve_pencil_points
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    path = window.save_project()
    assert not view.has_pending_curve_pencil_points
    session = window.project_controller.open_project(path)
    np.testing.assert_allclose(
        session.current_dataset.curve_by_mnemonic("ROP").values, [16, 17, 18, 13, 14]
    )


def test_form_without_tracks_can_edit_source_channel(imported_window, monkeypatch):
    window = imported_window
    view = window.tablet_view
    assert not view.set_curve_pencil_mode(True, track_id="missing", mnemonic="ROP")
    view.set_layout_and_dataset(TabletLayout(), window.session.current_dataset)
    monkeypatch.setattr(QInputDialog, "getItem", lambda *args: (args[3][0], True))
    window.pencil_action.trigger()
    assert window.tabs.currentWidget() is window.curve_view
    assert window.curve_view.can_edit


def test_short_stroke_avoids_gaps_and_works_on_descending_depth():
    axis = np.array([101.0, 100.5, 100.0, 90.0, 89.5, np.nan, 88.5])
    np.testing.assert_array_equal(stroke_sample_indices(axis, 100.1, 100.2), [2])
    assert not stroke_sample_indices(axis, 95, 96).size
    assert not stroke_sample_indices(axis, 88.9, 89.1).size
    assert not stroke_sample_indices(axis, 103, 104).size


@pytest.mark.parametrize(
    ("action", "dialog_name"),
    [
        ("show_external_las_insert", "ExternalLasInsertDialog"),
        ("show_dataset_merge", "DatasetMergeDialog"),
        ("create_resampled_depth_copy", "DepthResampleDialog"),
    ],
)
def test_pencil_resolved_before_copy_analysis(imported_window, monkeypatch, action, dialog_name):
    from PySide6.QtWidgets import QDialog
    from geoworkbench.ui import main_window

    window = imported_window
    dataset = window.session.current_dataset
    view = window.tablet_view
    assert view.activate_curve_pencil_for_mnemonic("ROP")
    view._select_curve_pencil_mode(CurvePencilMode.CONNECT_POINTS)
    view._curve_pencil_points = [
        view._curve_pencil_point_from_values(1000, 16),
        view._curve_pencil_point_from_values(1001, 18),
    ]
    calls = []

    class Dialog:
        def __init__(self, *args, **kwargs):
            calls.append(window.session.current_dataset)
            np.testing.assert_allclose(dataset.curve_by_mnemonic("ROP").values, [16, 17, 18, 13, 14])

        def exec(self):
            return QDialog.DialogCode.Rejected

    monkeypatch.setattr(main_window, dialog_name, Dialog)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Cancel)
    getattr(window, action)()
    assert not calls and view.has_pending_curve_pencil_points
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    getattr(window, action)()
    assert calls == [dataset]
    assert not view.has_pending_curve_pencil_points


def test_hidden_pencil_mode_controls_have_native_owner(imported_window):
    from shiboken6 import isValid

    view = imported_window.tablet_view
    label = view._curve_pencil_mode_label
    selector = view._curve_pencil_mode_selector
    assert isValid(label) and isValid(selector)
    assert label.parent() is view._curve_pencil_bar
    assert selector.parent() is view._curve_pencil_bar
    assert label.isHidden() and selector.isHidden()


def test_las_import_releases_each_completed_progress_dialog(imported_window):
    from PySide6.QtWidgets import QProgressDialog

    window = imported_window
    assert not window.findChildren(QProgressDialog)
    source = Path(__file__).parent / "fixtures/las_sync/01_initial.las"
    original = source.read_bytes()
    window._open_las_files((source,), LasImportMode.COMPATIBLE)
    assert not window.findChildren(QProgressDialog)
    assert source.read_bytes() == original
