from contextlib import contextmanager, nullcontext
from pathlib import Path
from types import SimpleNamespace
import threading
import time

import numpy as np
import pytest
from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QLabel, QMessageBox, QProgressDialog
from shiboken6 import delete, isValid

from geoworkbench.data.las_import_policy import LasImportMode
from geoworkbench.domain.models import (
    CanvasObject,
    CurveData,
    CurveMetadata,
    Dataset,
    DatasetKind,
    DepthDomain,
    LithologyInterval,
    Project,
    Well,
)
from geoworkbench.forms.repository import FormRepository
from geoworkbench.project.curve_transfer_controller import CurveTransferController
from geoworkbench.project.external_las_insert_controller import ExternalLasInsertController
from geoworkbench.project.header_editing_controller import HeaderSection
from geoworkbench.project.dataset_merge_controller import DatasetMergeController
from geoworkbench.project.session import ProjectSession
from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat
from geoworkbench.services.edit_history import CallbackCommand
from geoworkbench.services.import_jobs import LasImportBatchOutcome
from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.report_passport import passport_sidecar_path
from geoworkbench.tablet.models import TabletLayout, TrackDefinition, TrackKind, XScale
from geoworkbench.tablet.models import CurveLineStyle
from geoworkbench.ui.main_window import MainWindow


@pytest.mark.parametrize("parse_fails", (False, True))
def test_las_parsing_keeps_gui_event_loop_responsive(qapp, monkeypatch, parse_fails) -> None:
    from geoworkbench.ui import main_window

    gui_thread = threading.get_ident()
    observed: list[str] = []
    expected = object()

    def parse(_source):
        assert threading.get_ident() != gui_thread
        time.sleep(0.08)
        if parse_fails:
            raise ValueError("parse failed")
        return expected

    monkeypatch.setattr(main_window, "import_las_with_report", parse)
    window = MainWindow()
    try:
        initial_loop_count = len(window.findChildren(QEventLoop))
        QTimer.singleShot(10, window, lambda: observed.append("gui-tick"))
        if parse_fails:
            with pytest.raises(ValueError, match="parse failed"):
                window._load_las_responsive("large.las")
        else:
            assert window._load_las_responsive("large.las") is expected
        assert observed == ["gui-tick"]
        assert len(window.findChildren(QEventLoop)) == initial_loop_count
    finally:
        window.close()


def make_session() -> tuple[ProjectSession, TabletLayout]:
    dataset = Dataset(
        "dataset-1",
        "Dataset",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([100.0, 101.0]),
    )
    well = Well("well-1", "Well", datasets={dataset.dataset_id: dataset})
    curve = CurveData(
        CurveMetadata("curve-1", "ROP", "ROP", "m/h", None, dataset.dataset_id),
        np.array([1.0, 2.0]),
    )
    dataset.curves[curve.metadata.curve_id] = curve
    layout = TabletLayout(
        [
            TrackDefinition("depth", "Глубина", TrackKind.DEPTH, width=120),
            TrackDefinition("curve", "Curve", TrackKind.CURVE, width=240),
        ]
    )
    session = ProjectSession(
        project=Project("project-1", "Project", wells={well.well_id: well}),
        current_well_id=well.well_id,
        current_dataset_id=dataset.dataset_id,
        tablet_layouts={dataset.dataset_id: layout},
    )
    return session, layout


def bind_session(window: MainWindow, session: ProjectSession) -> None:
    window.project_controller.session = session
    window._bind_project_session()


def test_print_center_commits_value_selection_only_after_confirmation(qapp, monkeypatch):
    from copy import deepcopy
    from geoworkbench.project.annotation_schema import AnnotationKind
    from geoworkbench.ui.print_center_dialog import PrintCenterDialog

    window = MainWindow()
    session, _ = make_session()
    bind_session(window, session)
    window.tablet_view.set_layout_and_dataset(session.current_tablet_layout, session.current_dataset)
    controller = window.depth_annotation_controller
    first = controller.add_annotation(kind=AnnotationKind.VALUE, depth=100.0, text="First")
    second = controller.add_annotation(kind=AnnotationKind.VALUE, depth=101.0, text="Second")
    window._refresh_annotation_layer()
    before = deepcopy(session.current_well.canvas_objects)
    session.dirty = False
    outcomes = iter((QDialog.DialogCode.Rejected, QDialog.DialogCode.Accepted))
    jobs = []

    def select_flags(dialog):
        assert len(dialog.value_flag_options) == 2
        dialog.destination_tabs.setCurrentIndex(0)
        dialog.clear_value_flags_button.click()
        dialog.print_value_flags_check.setChecked(False)
        return next(outcomes)

    monkeypatch.setattr(PrintCenterDialog, "exec", select_flags)
    monkeypatch.setattr(window, "_execute_print_job", lambda *args, **kwargs: jobs.append(args[1]))
    monkeypatch.setattr(type(window.user_profile_settings), "save_print_page_settings", lambda *args: None)
    monkeypatch.setattr(type(window.user_profile_settings), "save_print_export_preferences_for_form", lambda *args: None)
    monkeypatch.setattr(type(window.user_profile_settings), "save_print_export_preferences", lambda *args: None)
    try:
        window.open_print_center(widget=window.tablet_view)
        assert session.current_well.canvas_objects == before
        assert not session.dirty
        assert not jobs
        window.open_print_center(widget=window.tablet_view)
        assert not controller.get(first.annotation_id).print_enabled
        assert not controller.get(second.annotation_id).print_enabled
        assert all(record.visible for record in controller.available_annotations())
        assert jobs[0].included_value_annotation_ids == ()
        controller.undo()
        assert session.current_well.canvas_objects == before
    finally:
        session.dirty = False
        window.close()


def test_print_report_channels_follow_selected_tablet_columns(qapp) -> None:
    session, _layout = make_session()
    dataset = session.current_dataset
    assert dataset is not None
    layout = session.current_tablet_layout
    assert layout is not None
    dataset.curves["curve-temp"] = CurveData(
        CurveMetadata(
            "curve-temp",
            "MUD_TEMP",
            "MUD_TEMP",
            "degC",
            None,
            dataset.dataset_id,
        ),
        np.array([20.0, 21.0]),
    )
    layout.tracks[1].curve_mnemonics = ["ROP"]
    layout.tracks.append(
        TrackDefinition(
            "temperature",
            "Temperature",
            TrackKind.CURVE,
            curve_mnemonics=["MUD_TEMP"],
        )
    )
    window = MainWindow()
    bind_session(window, session)
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PRINTER,
        included_track_ids=("temperature",),
    )

    assert window._print_report_curve_ids(window.tablet_view, dataset, job) == (
        "curve-temp",
    )
    assert window._print_report_channel_mnemonics(
        window.tablet_view, dataset, job
    ) == ("MUD_TEMP",)
    window.close()


def test_window_starts_on_clear_home_page(qapp) -> None:
    window = MainWindow(language=AppLanguage.EN)
    window.show()
    qapp.processEvents()

    assert window.central_stack.currentWidget() is window.home_page
    assert window.home_action.text() == "Home"
    assert not window.workspace_action.isEnabled()
    assert window.home_page.findChild(type(window.home_page.workspace_button), "homeImportButton")
    assert "No data" in window.home_page.workspace_value.text()
    assert window.home_page.content.width() == min(
        1120, window.home_page.scroll_area.viewport().width()
    )
    window.close()


def test_window_exposes_interpretation_report_workspace(qapp) -> None:
    window = MainWindow(language=AppLanguage.EN)

    tab_index = window.tabs.indexOf(window.interpretation_report_workspace)
    assert tab_index >= 0
    assert window.tabs.tabText(tab_index) == "Interpretation reports"
    assert "interpretation_calculation" in window._session_bindings.binding_names
    workspace_style = window.interpretation_report_workspace.styleSheet()
    assert "background: #f4f7fb" in workspace_style
    assert "QTextBrowser#hydrocarbon-interpretation-preview" in workspace_style
    report_mode = window.interpretation_report_workspace.report_mode
    assert [report_mode.itemData(index) for index in range(report_mode.count())] == [
        "well_text",
        "opus_text",
        "mixture_chart",
        "mixture_text",
    ]
    assert "OPUS C1-C5" in report_mode.itemText(1)
    assert "Gas mixture ramp" in report_mode.itemText(2)
    assert window.interpretation_report_workspace.rop_reference.value() == 50.0
    assert window.interpretation_report_workspace.bit_reference.value() == 10.0
    assert window.interpretation_report_workspace.flow_reference.value() == 500.0
    assert window.interpretation_report_workspace.gas_efficiency.value() == 1.0
    assert "actual ROP" in window.interpretation_report_workspace.calculation_inputs_help.text()
    assert "not the current diameter" in (
        window.interpretation_report_workspace.bit_reference.toolTip()
    )
    report_mode.setCurrentIndex(report_mode.findData("opus_text"))
    assert "10,000 ppm" in window.interpretation_report_workspace.calculation_inputs_help.text()
    assert "separate synchronous TotalGas" in (
        window.interpretation_report_workspace.calculation_inputs_help.text()
    )
    assert window.interpretation_report_workspace.total_gas_lod.isEnabled()
    assert window.interpretation_report_workspace.total_gas_lod.value() == 0.0
    assert "no hidden value" in (
        window.interpretation_report_workspace.total_gas_lod.toolTip()
    )
    assert not window.interpretation_report_workspace.rop_reference.isEnabled()
    window.close()


def test_home_and_workspace_navigation_is_explicit(qapp) -> None:
    window = MainWindow(language=AppLanguage.EN)
    session, _ = make_session()
    bind_session(window, session)

    window._show_current_dataset()
    assert window.central_stack.currentWidget() is window.tabs
    assert window.workspace_action.isEnabled()
    assert "Dataset" in window.home_page.workspace_value.text()

    window.home_action.trigger()
    assert window.central_stack.currentWidget() is window.home_page
    window.workspace_action.trigger()
    assert window.central_stack.currentWidget() is window.tabs
    window.close()


def test_advanced_las_import_stops_when_mode_is_cancelled(qapp, monkeypatch) -> None:
    window = MainWindow()
    file_dialog_called = False

    monkeypatch.setattr(
        "geoworkbench.ui.main_window.QInputDialog.getItem",
        lambda *args, **kwargs: ("", False),
    )

    def unexpected_file_dialog(*args, **kwargs):
        nonlocal file_dialog_called
        file_dialog_called = True
        return ([], "")

    monkeypatch.setattr(
        "geoworkbench.ui.main_window.QFileDialog.getOpenFileNames",
        unexpected_file_dialog,
    )

    window.open_las_advanced()

    assert not file_dialog_called
    window.close()


def test_las_loading_message_passes_files_to_localizer(qapp, monkeypatch) -> None:
    window = MainWindow(language=AppLanguage.RU)
    captured: list[str] = []

    created = []

    class ObservedProgressDialog(QProgressDialog):
        def __init__(self, label_text, *args, **kwargs) -> None:
            super().__init__(label_text, *args, **kwargs)
            captured.append(label_text)
            created.append(self)

    monkeypatch.setattr(
        "geoworkbench.ui.main_window.QProgressDialog",
        ObservedProgressDialog,
    )
    monkeypatch.setattr(
        window._dataset_import_jobs,
        "execute_las",
        lambda *_args, **_kwargs: LasImportBatchOutcome(()),
    )
    monkeypatch.setattr(
        "geoworkbench.ui.main_window.QMessageBox.critical",
        lambda *_args, **_kwargs: QMessageBox.StandardButton.Ok,
    )
    status_messages: list[str] = []
    monkeypatch.setattr(window.statusBar(), "showMessage", status_messages.append)

    try:
        window._open_las_files(
            (Path("geology of Maksat M1 from to 5549m.las"),),
            LasImportMode.COMPATIBLE,
        )

        expected = (
            "Загрузка и анализ LAS: geology of Maksat M1 from to 5549m.las…"
        )
        assert captured == [expected]
        assert status_messages == [expected]
        assert len(created) == 1 and not isValid(created[0])
    finally:
        monkeypatch.undo()
        window.close()
        delete(window)


def test_regular_las_action_uses_compatible_mode_without_mode_prompt(
    qapp, monkeypatch
) -> None:
    window = MainWindow()
    opened: list[tuple[tuple[Path, ...], object]] = []

    def unexpected_mode_dialog(*args, **kwargs):
        raise AssertionError("Regular LAS import must not show a mode prompt")

    monkeypatch.setattr(
        "geoworkbench.ui.main_window.QInputDialog.getItem",
        unexpected_mode_dialog,
    )
    monkeypatch.setattr(
        "geoworkbench.ui.main_window.QFileDialog.getOpenFileNames",
        lambda *args, **kwargs: (["well.las"], ""),
    )
    window._open_las_files = (  # type: ignore[method-assign]
        lambda paths, mode: opened.append((paths, mode))
    )

    window.open_action.trigger()

    assert opened == [((Path("well.las"),), LasImportMode.COMPATIBLE)]
    window.close()


def test_registered_import_action_exports_once_only_for_save_las(
    qapp, monkeypatch
) -> None:
    window = MainWindow()
    exported: list[str] = []
    monkeypatch.setattr(window, "export_current_las", lambda: exported.append("LAS"))

    window._dispatch_registered_import_action("open")
    window._dispatch_registered_import_action("unknown")
    assert exported == []

    window._dispatch_registered_import_action("save_las")
    assert exported == ["LAS"]
    window.close()


def test_gs2_save_las_dispatches_only_after_successful_registration(
    qapp, tmp_path, monkeypatch
) -> None:
    class FakeGs2ImportDialog:
        def __init__(self, *_args, **_kwargs) -> None:
            self.selected_table_members = ("GS2#1.db",)
            self.manifest = SimpleNamespace(tables=())
            self.metadata = None

        def exec(self) -> QDialog.DialogCode:
            return QDialog.DialogCode.Accepted

    class FakeParadoxImportDialog:
        def __init__(self, *_args, **_kwargs) -> None:
            dataset = Dataset(
                "gs2-dataset",
                "GS2 dataset",
                DatasetKind.USER,
                DepthDomain.MD,
                np.asarray([1000.0, 1000.5], dtype=np.float64),
            )
            self.import_result = SimpleNamespace(
                dataset=dataset,
                table=SimpleNamespace(rows_read=2),
            )
            self.requested_action = "save_las"

        def exec(self) -> QDialog.DialogCode:
            return QDialog.DialogCode.Accepted

    window = MainWindow()
    exported: list[str] = []
    registration_calls: list[Path] = []
    registration_states = iter(("success", "review_skipped", "error"))

    def register_gs2(source, result, *, review_dataset):
        del review_dataset
        registration_calls.append(source)
        state = next(registration_states)
        if state == "success":
            return SimpleNamespace(review_skipped=False, result=result, error="")
        if state == "review_skipped":
            return SimpleNamespace(review_skipped=True, result=None, error="")
        return SimpleNamespace(review_skipped=False, result=None, error="registration failed")

    critical_messages: list[str] = []
    monkeypatch.setattr(
        "geoworkbench.ui.main_window.Gs2ImportDialog", FakeGs2ImportDialog
    )
    monkeypatch.setattr(
        "geoworkbench.ui.main_window.ParadoxImportDialog", FakeParadoxImportDialog
    )
    monkeypatch.setattr(
        "geoworkbench.ui.main_window.extract_gs2_table",
        lambda *_args, **_kwargs: nullcontext((tmp_path / "GS2#1.db", None)),
    )
    monkeypatch.setattr(window._dataset_import_jobs, "register_gs2", register_gs2)
    monkeypatch.setattr(window, "_refresh_tree", lambda: None)
    monkeypatch.setattr(window, "_show_current_dataset", lambda: None)
    monkeypatch.setattr(window, "_update_title", lambda: None)
    monkeypatch.setattr(window, "export_current_las", lambda: exported.append("LAS"))
    monkeypatch.setattr(
        "geoworkbench.ui.main_window.QMessageBox.critical",
        lambda _parent, _title, message: critical_messages.append(message),
    )

    window.open_gs2(tmp_path / "success.gs2")
    assert exported == ["LAS"]

    window.open_gs2(tmp_path / "review-skipped.gs2")
    window.open_gs2(tmp_path / "error.gs2")

    assert exported == ["LAS"]
    assert registration_calls == [
        tmp_path / "success.gs2",
        tmp_path / "review-skipped.gs2",
        tmp_path / "error.gs2",
    ]
    assert critical_messages == ["registration failed"]
    window.close()


def test_universal_import_dispatches_selected_format(qapp, monkeypatch) -> None:
    window = MainWindow()
    called: list[Path] = []
    window.open_excel = lambda source=None: called.append(source)  # type: ignore[method-assign]
    monkeypatch.setattr(
        "geoworkbench.ui.main_window.QFileDialog.getOpenFileName",
        lambda *args, **kwargs: ("sample.xlsx", ""),
    )

    window.open_data()

    assert called == [Path("sample.xlsx")]
    window.close()


def test_universal_import_routes_textual_gs2_to_geosight_form(
    qapp, tmp_path, monkeypatch
) -> None:
    source = tmp_path / "legacy.gs2"
    source.write_text(
        "object MainForm: TfmGSComplexForm\n"
        "  Caption = 'Legacy'\n"
        "end\n",
        encoding="cp1251",
    )
    window = MainWindow()
    form_calls = []
    data_calls = []
    window.open_legacy_geosight_form = (  # type: ignore[method-assign]
        lambda selected=None: form_calls.append(Path(selected))
    )
    window.open_gs2 = (  # type: ignore[method-assign]
        lambda selected=None: data_calls.append(Path(selected))
    )
    monkeypatch.setattr(
        "geoworkbench.ui.main_window.QFileDialog.getOpenFileName",
        lambda *args, **kwargs: (str(source), ""),
    )

    window.open_data()

    assert form_calls == [source]
    assert data_calls == []
    window.close()


def test_geosight_desktop_import_saves_all_pages_and_selects_active_page(
    qapp, tmp_path
) -> None:
    source = tmp_path / "desktop.gs2"
    source.write_text(
        "[Desktop]\n"
        "Count=2\n"
        "ActivePage=1\n"
        "Name0='Drilling'\n"
        "Name1='Gas'\n"
        "[0]\n"
        "object Form0: TfmGSComplexForm\n"
        "  Caption = 'Drilling'\n"
        "  ClientWidth = 800\n"
        "  ClientHeight = 600\n"
        "  object Chart0: TGSChart\n"
        "    Left = 10\n"
        "    Top = 20\n"
        "    Width = 300\n"
        "    Height = 500\n"
        "    object HookSeries: TGSChartSeries\n"
        "      GID = 200\n"
        "      StreamID = 'Time1s'\n"
        "    end\n"
        "  end\n"
        "end\n"
        "[1]\n"
        "object Form1: TfmGSComplexForm\n"
        "  Caption = 'Gas'\n"
        "  ClientWidth = 800\n"
        "  ClientHeight = 600\n"
        "  object Chart1: TGSChart\n"
        "    Left = 10\n"
        "    Top = 20\n"
        "    Width = 300\n"
        "    Height = 500\n"
        "    object MethaneSeries: TGSChartSeries\n"
        "      GID = 1601\n"
        "      StreamID = 'Time1s'\n"
        "    end\n"
        "  end\n"
        "end\n",
        encoding="cp1251",
    )
    window = MainWindow(language=AppLanguage.EN)
    window.form_repository = FormRepository(tmp_path / "forms")

    active, summary = window._import_legacy_geosight_forms(source)
    saved = window.form_repository.list_forms()

    assert len(saved) == 2
    assert {form.name for form in saved} == {"Drilling", "Gas"}
    assert active.name == "Gas"
    assert active.axis_kind.value == "time"
    assert "Forms saved: 2" in summary
    window.close()


def test_universal_import_stops_when_cancelled(qapp, monkeypatch) -> None:
    window = MainWindow()
    called: list[Path] = []
    window.open_las = lambda source=None: called.append(source)  # type: ignore[method-assign]
    monkeypatch.setattr(
        "geoworkbench.ui.main_window.QFileDialog.getOpenFileName",
        lambda *args, **kwargs: ("", ""),
    )

    window.open_data()

    assert called == []
    window.close()


def test_window_restores_saved_layout(qapp) -> None:
    window = MainWindow()
    assert not window.windowIcon().isNull()
    session, layout = make_session()
    bind_session(window, session)

    window._show_current_dataset()
    qapp.processEvents()

    assert window.tablet_view.layout_model is layout
    assert set(window.tablet_view.rendered_track_ids) == {"depth", "curve"}
    window.close()


def test_window_builds_interval_statistics_panel_from_tablet_gesture(qapp) -> None:
    window = MainWindow(language=AppLanguage.EN)
    session, _ = make_session()
    bind_session(window, session)
    dataset = session.current_dataset
    assert dataset is not None
    axis_id = dataset.active_index_id
    assert axis_id is not None

    window._show_interval_analysis_from_gesture(
        {
            "top": 100.0,
            "bottom": 101.0,
            "axis_id": axis_id,
            "axis_label": "Depth",
            "axis_unit": "m",
            "axis_is_datetime": False,
            "mnemonics": ("ROP",),
        }
    )

    statistics = window.interval_statistics_panel.statistics
    assert len(statistics) == 1
    assert statistics[0].mnemonic == "ROP"
    assert statistics[0].minimum == 1.0
    assert statistics[0].maximum == 2.0
    assert statistics[0].mean == 1.5
    assert (
        window.interval_statistics_panel.table.item(0, 0).text() == "Rate of Penetration\nROP · m/h"
    )
    assert window.interval_statistics_panel.table.item(0, 1).text() == "1"
    assert window.interval_statistics_panel.table.item(0, 2).text() == "1.5"
    assert window.interval_statistics_panel.table.item(0, 3).text() == "2"
    assert window.dataset_selection.interval == (100.0, 101.0)
    assert not window.interval_statistics_dock.isHidden()
    window.close()


def test_window_opens_localized_interpretation_report(qapp, monkeypatch) -> None:
    window = MainWindow(language=AppLanguage.EN)
    session, _ = make_session()
    bind_session(window, session)
    opened: list[str] = []
    monkeypatch.setattr(
        "geoworkbench.ui.main_window.InterpretationReportDialog.exec",
        lambda self: opened.append(self.report.well_name) or QDialog.DialogCode.Accepted,
    )

    window.show_interpretation_report()

    assert window.interpretation_report_action.text() == "Full geological report..."
    assert opened == ["Well"]
    window.close()


def test_about_dialog_contains_author_details(qapp, monkeypatch) -> None:
    window = MainWindow()
    captured: list[QDialog] = []

    def capture(dialog: QDialog) -> int:
        captured.append(dialog)
        return int(QDialog.DialogCode.Accepted)

    monkeypatch.setattr(QDialog, "exec", capture)

    window.show_about()

    assert len(captured) == 1
    labels = captured[0].findChildren(QLabel)
    texts = [label.text() for label in labels]
    assert "STRATOVEY STUDIO" in texts
    assert any(text.startswith("Версия ") for text in texts)
    assert "Rinat Sarmuldin" in texts
    assert "ura07srr@gmail.com" in texts
    assert any("Профессиональная среда" in text for text in texts)
    logo_label = captured[0].findChild(QLabel, "aboutProgramLogo")
    assert logo_label is not None
    assert logo_label.pixmap() is not None
    assert not logo_label.pixmap().isNull()
    email_label = next(label for label in labels if label.text() == "ura07srr@gmail.com")
    assert not email_label.openExternalLinks()
    assert email_label.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
    window.close()


def test_hide_track_command_updates_model_and_view(qapp) -> None:
    window = MainWindow()
    session, layout = make_session()
    bind_session(window, session)
    window._show_current_dataset()
    session.dirty = False
    window._selected_track_id = "curve"

    window.hide_selected_track()
    qapp.processEvents()

    assert layout.track_by_id("curve").visible is False
    assert set(window.tablet_view.rendered_track_ids) == {"depth"}
    assert session.dirty is True
    assert window.windowTitle().endswith(" *")
    window.close()


def test_window_clears_views_for_project_without_datasets(qapp) -> None:
    window = MainWindow()
    bind_session(window, ProjectSession(project=Project("empty", "Empty")))

    window._show_current_dataset()
    qapp.processEvents()

    assert window.tablet_view.layout_model.tracks == []
    assert window.tablet_view.rendered_track_ids == ()
    assert window.curve_view.title_text == "Откройте LAS-файл"
    window.close()


@contextmanager
def _managed_inspector_window():
    """Close and release the native test window even if an assertion fails."""
    window = MainWindow()
    try:
        yield window
    finally:
        if isValid(window):
            window.close()
            if isValid(window):
                delete(window)


def test_inspector_window_context_does_not_retain_native_main_windows(qapp):
    def live_main_windows():
        return {
            id(window) for window in qapp.topLevelWidgets()
            if isinstance(window, MainWindow) and isValid(window)
        }

    before = live_main_windows()
    for _ in range(3):
        with _managed_inspector_window() as window:
            session, layout = make_session()
            bind_session(window, session)
            window._show_current_dataset()
            session.dirty = False
            window._apply_inspector_track_settings("curve", 420, "linear", -10.0, 10.0)
            qapp.processEvents()
            assert layout.track_by_id("curve").width == 420
            assert session.dirty is True
        assert not isValid(window)
        assert live_main_windows() == before


def test_window_applies_selected_track_x_scale(qapp) -> None:
    with _managed_inspector_window() as window:
        session, layout = make_session()
        bind_session(window, session)
        window._show_current_dataset()
        window._selected_track_id = "curve"

        window.set_selected_track_x_scale(XScale.LOGARITHMIC)
        qapp.processEvents()

        assert layout.track_by_id("curve").x_scale is XScale.LOGARITHMIC
        assert session.dirty is True

def test_window_persists_width_requested_by_track_widget(qapp) -> None:
    with _managed_inspector_window() as window:
        session, layout = make_session()
        bind_session(window, session)
        window._show_current_dataset()
        session.dirty = False

        window.tablet_view.track_width_change_requested.emit("curve", 340)
        qapp.processEvents()

        assert layout.track_by_id("curve").width == 340
        assert session.dirty is True
        assert window.windowTitle().endswith(" *")

def test_window_applies_track_settings_from_inspector(qapp) -> None:
    with _managed_inspector_window() as window:
        session, layout = make_session()
        bind_session(window, session)
        window._show_current_dataset()
        session.dirty = False

        window._apply_inspector_track_settings("curve", 420, "linear", -10.0, 10.0)
        qapp.processEvents()

        track = layout.track_by_id("curve")
        assert track.width == 420
        assert track.x_min == -10.0
        assert track.x_max == 10.0
        assert session.dirty is True

def test_window_applies_curve_style_from_inspector(qapp) -> None:
    with _managed_inspector_window() as window:
        session, layout = make_session()
        layout.track_by_id("curve").curve_mnemonics = ["ROP"]
        bind_session(window, session)
        window._show_current_dataset()
        session.dirty = False

        window._apply_inspector_curve_style("curve", "ROP", "#445566", 2.5, "dash")

        style = layout.track_by_id("curve").curve_style("ROP")
        assert style is not None
        assert style.color == "#445566"
        assert style.width == 2.5
        assert style.line_style is CurveLineStyle.DASH
        assert session.dirty is True

def test_window_applies_grid_from_inspector(qapp) -> None:
    with _managed_inspector_window() as window:
        session, layout = make_session()
        bind_session(window, session)
        window._show_current_dataset()
        session.dirty = False

        window._apply_inspector_grid("curve", False, True, 0.55)

        track = layout.track_by_id("curve")
        assert (track.grid_x, track.grid_y, track.grid_alpha) == (False, True, 0.55)
        assert session.dirty is True

def test_window_applies_x_scale_visibility_from_inspector(qapp) -> None:
    with _managed_inspector_window() as window:
        session, layout = make_session()
        bind_session(window, session)
        window._show_current_dataset()
        session.dirty = False

        window._apply_inspector_x_scale_visibility("curve", False)

        assert layout.track_by_id("curve").show_x_scale is False
        assert window.inspector.show_x_scale_input.isChecked() is False
        assert session.dirty is True

def test_window_applies_x_axis_label_from_inspector(qapp) -> None:
    with _managed_inspector_window() as window:
        session, layout = make_session()
        bind_session(window, session)
        window._show_current_dataset()
        session.dirty = False

        window._apply_inspector_x_axis_label("curve", "ROP, m/h")

        assert layout.track_by_id("curve").x_axis_label == "ROP, m/h"
        assert session.dirty is True

def test_window_applies_selected_tablet_preset(qapp, monkeypatch) -> None:
    window = MainWindow()
    session, layout = make_session()
    preset = TabletLayout([TrackDefinition("preset-depth", "Depth", TrackKind.DEPTH, width=180)])
    session.tablet_presets["Standard"] = preset
    bind_session(window, session)
    window._show_current_dataset()
    monkeypatch.setattr(
        QInputDialog,
        "getItem",
        lambda *args, **kwargs: ("Standard", True),
    )

    window.apply_tablet_preset()

    assert session.current_tablet_layout is not layout
    assert session.current_tablet_layout is not preset
    assert window.tablet_view.rendered_track_ids == ("preset-depth",)
    assert session.dirty is True
    window.close()


def test_window_exports_synchronized_selection_to_csv(qapp, tmp_path, monkeypatch) -> None:
    window = MainWindow()
    session, _ = make_session()
    bind_session(window, session)
    dataset = session.current_dataset
    assert dataset is not None
    window.dataset_selection.select(dataset, 100.0, 101.0, ("curve-1",))
    target = tmp_path / "selection.csv"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(target), "CSV (*.csv)"),
    )

    window.export_selected_csv()

    exported_lines = target.read_text(encoding="utf-8").splitlines()
    assert "DEPTH [m]" in exported_lines[0]
    assert "ROP [m/h]" in exported_lines[0]
    assert exported_lines[1:] == ["100,1", "101,2"]
    window.close()


def test_window_exports_active_curve_view_to_png(qapp, tmp_path, monkeypatch) -> None:
    window = MainWindow()
    session, _ = make_session()
    bind_session(window, session)
    window._show_current_dataset()
    window.resize(800, 600)
    window.show()
    window.tabs.setCurrentWidget(window.curve_view)
    qapp.processEvents()
    target = tmp_path / "curves.png"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(target), "PNG (*.png)"),
    )

    window.export_active_visualization("png")

    assert target.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert passport_sidecar_path(target).is_file()
    window.close()


def test_window_exports_active_tablet_to_pdf(qapp, tmp_path, monkeypatch) -> None:
    window = MainWindow()
    session, _ = make_session()
    bind_session(window, session)
    window._show_current_dataset()
    window.resize(800, 600)
    window.show()
    window.tabs.setCurrentWidget(window.tablet_view)
    qapp.processEvents()
    target = tmp_path / "tablet.pdf"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(target), "PDF (*.pdf)"),
    )

    window.export_active_visualization("pdf")

    assert target.read_bytes().startswith(b"%PDF-")
    assert passport_sidecar_path(target).is_file()
    window.close()


def test_preview_active_visualization_uses_current_tablet_interval(qapp, monkeypatch) -> None:
    window = MainWindow()
    session, _ = make_session()
    bind_session(window, session)
    window._show_current_dataset()
    window.tabs.setCurrentWidget(window.tablet_view)
    window.tablet_view.set_visible_depth(100.0, 101.0)
    captured: dict[str, object] = {}

    def capture_preview(
        widget,
        job,
        source_name,
        *,
        report_context,
        report_form=None,
    ) -> None:
        captured.update(
            widget=widget,
            job=job,
            source_name=source_name,
            report_context=report_context,
            report_form=report_form,
        )

    monkeypatch.setattr(window, "_preview_print_job", capture_preview)

    window.preview_active_visualization()

    assert captured["widget"] is window.tablet_view
    assert captured["report_context"].current_range == (100.0, 101.0)
    window.close()


def test_window_saves_and_applies_export_curve_profile(qapp, monkeypatch) -> None:
    window = MainWindow()
    session, _ = make_session()
    bind_session(window, session)
    dataset = session.current_dataset
    assert dataset is not None
    window.dataset_selection.select(dataset, 100.0, 101.0, ("curve-1",))
    monkeypatch.setattr(
        QInputDialog,
        "getText",
        lambda *args, **kwargs: ("Drilling", True),
    )

    window.save_export_profile()

    profile = next(iter(session.project.export_profiles.values()))
    assert profile.name == "Drilling"
    assert profile.curve_mnemonics == ("ROP",)
    window.dataset_selection.clear()
    monkeypatch.setattr(
        QInputDialog,
        "getItem",
        lambda *args, **kwargs: ("Drilling", True),
    )
    window.apply_export_profile()

    assert window.dataset_selection.interval == (100.0, 101.0)
    assert window.dataset_selection.curve_ids == ("curve-1",)
    window.close()


def test_window_exports_current_dataset_to_json(qapp, tmp_path, monkeypatch) -> None:
    window = MainWindow()
    session, _ = make_session()
    bind_session(window, session)
    target = tmp_path / "dataset.json"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(target), "JSON (*.json)"),
    )

    window.export_current_json()

    payload = target.read_text(encoding="utf-8")
    assert '"dataset_id": "dataset-1"' in payload
    assert '"original_mnemonic": "ROP"' in payload
    window.close()


def test_window_applies_curve_edit_and_updates_undo_redo_actions(qapp) -> None:
    window = MainWindow()
    session, _ = make_session()
    bind_session(window, session)
    dataset = session.current_dataset
    assert dataset is not None
    curve = dataset.curves["curve-1"]

    window._apply_curve_draw_edit("curve-1", np.array([0]), np.array([10.0]))
    qapp.processEvents()

    assert curve.values[0] == 10.0
    assert window.undo_action.isEnabled() is True
    assert window.redo_action.isEnabled() is False

    window.undo_curve_edit()
    assert curve.values[0] == 1.0
    assert window.redo_action.isEnabled() is True

    window.redo_curve_edit()
    assert curve.values[0] == 10.0
    window.close()


def test_window_global_undo_routes_header_and_curve_edits_in_chronological_order(qapp) -> None:
    window = MainWindow()
    session, _ = make_session()
    bind_session(window, session)
    dataset = session.current_dataset
    well = session.current_well
    assert dataset is not None and well is not None
    dataset.headers["WELL"] = "Well"
    original_well_name = well.name

    window._apply_curve_draw_edit("curve-1", np.array([0]), np.array([10.0]))
    window.header_editing_controller.update(
        HeaderSection.WELL,
        "WELL",
        "WELL",
        "Renamed Well",
    )
    qapp.processEvents()

    assert window.edit_history.next_undo is not None
    assert window.edit_history.next_undo.history_domain == "header"
    assert window.undo_action.isEnabled() is True

    window.undo_project_edit()
    assert well.name == original_well_name
    assert dataset.curves["curve-1"].values[0] == 10.0
    assert window.edit_history.next_undo is not None
    assert window.edit_history.next_undo.history_domain == "curve"

    window.undo_project_edit()
    assert dataset.curves["curve-1"].values[0] == 1.0
    assert window.redo_action.isEnabled() is True

    window.redo_project_edit()
    assert dataset.curves["curve-1"].values[0] == 10.0
    assert window.edit_history.next_redo is not None
    assert window.edit_history.next_redo.history_domain == "header"
    window.redo_project_edit()
    assert well.name == "Renamed Well"
    window.close()


def test_header_history_preserves_rendered_tablet_and_depth_window(qapp) -> None:
    window = MainWindow()
    session, layout = make_session()
    layout.track_by_id("curve").curve_mnemonics = ["ROP"]
    bind_session(window, session)
    window._show_current_dataset()
    qapp.processEvents()
    dataset = session.current_dataset
    well = session.current_well
    assert dataset is not None and well is not None
    dataset.headers["WELL"] = well.name
    original_name = well.name
    rendered = {key: entry.widget for key, entry in window.tablet_view._rendered.items()}
    assert "curve" in rendered
    before = window.tablet_view.dirty_render_stats()
    view_layout = window.tablet_view.layout_model
    bounds = (view_layout.visible_depth_top, view_layout.visible_depth_bottom)
    try:
        window.header_editing_controller.update(
            HeaderSection.WELL, "WELL", "WELL", "Renamed Well",
        )
        for action, expected in (
            (window.undo_project_edit, original_name),
            (window.redo_project_edit, "Renamed Well"),
        ):
            action()
            qapp.processEvents()
            assert well.name == expected and dataset.headers["WELL"] == expected
            assert window.tablet_view.layout_model is view_layout
            assert (view_layout.visible_depth_top, view_layout.visible_depth_bottom) == bounds
            assert set(window.tablet_view._rendered) == set(rendered)
            assert all(window.tablet_view._rendered[key].widget is widget
                       for key, widget in rendered.items())
            assert window.tablet_view.dirty_render_stats().full_updates == before.full_updates
    finally:
        window.close()


def test_window_global_undo_routes_curve_metadata_edits(qapp) -> None:
    window = MainWindow()
    session, _ = make_session()
    bind_session(window, session)
    dataset = session.current_dataset
    assert dataset is not None
    curve = dataset.curves["curve-1"]

    window.curve_metadata_controller.update(
        "curve-1",
        mnemonic="ROP",
        unit="ft/h",
        description="Edited penetration rate",
    )
    qapp.processEvents()

    assert curve.metadata.unit == "ft/h"
    assert window.edit_history.next_undo is not None
    assert window.edit_history.next_undo.history_domain == "curve_metadata"
    assert window.undo_action.isEnabled() is True

    window.undo_project_edit()
    assert curve.metadata.unit == "m/h"
    assert window.redo_action.isEnabled() is True

    window.redo_project_edit()
    assert curve.metadata.unit == "ft/h"
    window.close()


def test_curve_metadata_history_refresh_preserves_tablet_track_widgets(qapp) -> None:
    window = MainWindow()
    session, layout = make_session()
    layout.track_by_id("curve").curve_mnemonics = ["ROP"]
    bind_session(window, session)
    window._show_current_dataset()
    qapp.processEvents()

    rendered = window.tablet_view._rendered["curve"]
    widget = rendered.widget
    before = window.tablet_view.dirty_render_stats()

    window.curve_metadata_controller.update(
        "curve-1",
        mnemonic="ROP",
        unit="ft/h",
        description="Edited penetration rate",
    )

    try:
        window.undo_project_edit()
        after_undo = window.tablet_view.dirty_render_stats()
        assert window.tablet_view._rendered["curve"].widget is widget
        assert after_undo.full_updates == before.full_updates
        assert after_undo.partial_updates == before.partial_updates + 1
        assert "m/h" in rendered.widget._curve_header_labels["ROP"].text()

        window.redo_project_edit()
        after_redo = window.tablet_view.dirty_render_stats()
        assert window.tablet_view._rendered["curve"].widget is widget
        assert after_redo.full_updates == before.full_updates
        assert after_redo.partial_updates == before.partial_updates + 2
        assert "ft/h" in rendered.widget._curve_header_labels["ROP"].text()
    finally:
        window.close()


def test_window_global_undo_routes_lithology_edits(qapp) -> None:
    window = MainWindow()
    session, _ = make_session()
    bind_session(window, session)

    dataset = session.current_dataset
    assert dataset is not None
    interval = window.lithology_controller.add(
        float(np.nanmin(dataset.depth)),
        float(np.nanmax(dataset.depth)),
        "sandstone",
        description="Песчаник",
    )
    qapp.processEvents()

    assert window.edit_history.next_undo is not None
    assert window.edit_history.next_undo.history_domain == "lithology"
    assert window.undo_action.isEnabled() is True

    window.undo_project_edit()
    assert all(
        item.interval_id != interval.interval_id
        for item in window.session.current_well.lithology
    )
    assert window.redo_action.isEnabled() is True

    window.redo_project_edit()
    assert window.lithology_controller.get(interval.interval_id) is interval
    window.close()


def test_lithology_history_preserves_plot_widgets_and_refreshes_descriptions(qapp) -> None:
    window = MainWindow()
    session, layout = make_session()
    layout.track_by_id("curve").curve_mnemonics = ["ROP"]
    layout.tracks.extend([
        TrackDefinition("lith", "Lithology", TrackKind.LITHOLOGY, width=120),
        TrackDefinition("text", "Description", TrackKind.TEXT, width=240),
    ])
    bind_session(window, session)
    window._show_current_dataset()
    view = window.tablet_view
    try:
        interval = window.lithology_controller.add(
            100.0, 101.0, "sandstone", description="Песчаник"
        )
        view.set_lithology(
            session.current_well.lithology,
            window.lithotype_catalog_controller.available(),
        )
        qapp.processEvents()
        widgets = {key: entry.widget for key, entry in view._rendered.items()}
        bounds = view.visible_depth_range
        before = view.dirty_render_stats().full_updates
        assert interval.interval_id in view.rendered_lithology_ids("lith")
        for _ in range(3):
            window.undo_project_edit()
            assert interval.interval_id not in view.rendered_lithology_ids("lith")
            assert not view.rendered_lithology_descriptions("text")
            window.redo_project_edit()
            assert interval.interval_id in view.rendered_lithology_ids("lith")
            assert "Песчаник" in view.rendered_lithology_descriptions("text")
            assert view.visible_depth_range == bounds
            assert view.dirty_render_stats().full_updates == before
            assert all(view._rendered[key].widget is widget for key, widget in widgets.items())
    finally:
        window.close()


def test_external_las_actions_follow_shared_history_domain(qapp, monkeypatch) -> None:
    window = MainWindow()
    session, _ = make_session()
    bind_session(window, session)

    monkeypatch.setattr(
        ExternalLasInsertController,
        "can_undo",
        property(
            lambda controller: controller._history.next_undo is not None
            and controller._history.next_undo.history_domain == "external_las_insert"
        ),
    )
    monkeypatch.setattr(
        ExternalLasInsertController,
        "can_redo",
        property(
            lambda controller: controller._history.next_redo is not None
            and controller._history.next_redo.history_domain == "external_las_insert"
        ),
    )

    external = CallbackCommand(
        description="External LAS insert",
        history_domain="external_las_insert",
        execute_action=lambda: None,
        undo_action=lambda: None,
    )
    newer = CallbackCommand(
        description="Newer metadata edit",
        history_domain="curve_metadata",
        execute_action=lambda: None,
        undo_action=lambda: None,
    )

    window.edit_history.record_applied(external)
    assert window.undo_external_las_insert_action.isEnabled() is True

    window.edit_history.record_applied(newer)
    assert window.undo_external_las_insert_action.isEnabled() is False

    window.edit_history.undo()
    assert window.undo_external_las_insert_action.isEnabled() is True
    assert window.redo_external_las_insert_action.isEnabled() is False
    window.close()


def test_window_global_undo_routes_external_las_insert(qapp, monkeypatch) -> None:
    window = MainWindow()
    session, _ = make_session()
    bind_session(window, session)
    history = window.edit_history
    history.record_applied(
        CallbackCommand(
            description="External LAS insert",
            history_domain="external_las_insert",
            execute_action=lambda: None,
            undo_action=lambda: None,
        )
    )

    def undo_external(controller):
        controller._history.undo()
        return SimpleNamespace(inserted_mnemonics=())

    def redo_external(controller):
        controller._history.redo()
        return SimpleNamespace(inserted_mnemonics=())

    monkeypatch.setattr(ExternalLasInsertController, "undo", undo_external)
    monkeypatch.setattr(ExternalLasInsertController, "redo", redo_external)

    assert history.next_undo is not None
    assert history.next_undo.history_domain == "external_las_insert"

    window.undo_project_edit()
    assert history.can_undo is False
    assert history.can_redo is True

    window.redo_project_edit()
    assert history.can_undo is True
    assert history.can_redo is False
    window.close()


def test_window_global_undo_routes_curve_transfer_and_keeps_local_action_domain_safe(
    qapp,
) -> None:
    window = MainWindow()
    session, _ = make_session()
    target = session.current_dataset
    well = session.current_well
    assert target is not None and well is not None
    source = Dataset(
        "source",
        "Source GIS",
        DatasetKind.GIS,
        DepthDomain.MD,
        target.depth.copy(),
    )
    source.curves["gr"] = CurveData(
        CurveMetadata("gr", "GR", "GR", "API", None, source.dataset_id),
        np.array([10.0, 20.0]),
    )
    well.datasets[source.dataset_id] = source
    bind_session(window, session)

    analysis = window.curve_transfer_controller.analyze(source.dataset_id)
    curves = window.curve_transfer_controller.apply(
        source.dataset_id,
        ("gr",),
        analysis,
    )
    window._after_curve_transfer("transfer applied", curves)
    transferred = curves[0]

    assert target.curves[transferred.metadata.curve_id] is transferred
    assert window.edit_history.next_undo is not None
    assert window.edit_history.next_undo.history_domain == "curve_transfer"
    assert window.undo_transfer_action.isEnabled() is True

    window.curve_metadata_controller.update(
        "curve-1",
        mnemonic="ROP",
        unit="ft/h",
        description="Edited penetration rate",
    )
    qapp.processEvents()

    assert window.edit_history.next_undo is not None
    assert window.edit_history.next_undo.history_domain == "curve_metadata"
    assert window.undo_transfer_action.isEnabled() is False

    window.undo_project_edit()

    assert target.curves["curve-1"].metadata.unit == "m/h"
    assert window.undo_transfer_action.isEnabled() is True

    window.undo_project_edit()

    assert transferred.metadata.curve_id not in target.curves
    assert window.redo_transfer_action.isEnabled() is True

    window.redo_project_edit()

    assert target.curves[transferred.metadata.curve_id] is transferred
    assert window.edit_history.next_redo is not None
    assert window.edit_history.next_redo.history_domain == "curve_metadata"

    window.redo_project_edit()

    assert target.curves["curve-1"].metadata.unit == "ft/h"
    window.close()


def test_window_global_undo_routes_dataset_merge_and_keeps_local_action_domain_safe(
    qapp,
) -> None:
    window = MainWindow()
    session, _ = make_session()
    target = session.current_dataset
    well = session.current_well
    assert target is not None and well is not None
    source = Dataset(
        "source",
        "Source GIS",
        DatasetKind.GIS,
        DepthDomain.MD,
        np.array([99.0, 100.0]),
    )
    source.curves["gr"] = CurveData(
        CurveMetadata("gr", "GR", "GR", "API", None, source.dataset_id),
        np.array([9.0, 10.0]),
    )
    well.datasets[source.dataset_id] = source
    bind_session(window, session)

    merged = window.dataset_merge_controller.create(
        source.dataset_id,
        window.dataset_merge_controller.analyze(source.dataset_id),
    )
    window._after_dataset_merge("merge applied")

    assert session.current_dataset is merged
    assert window.edit_history.next_undo is not None
    assert window.edit_history.next_undo.history_domain == "dataset_merge"
    assert window.undo_merge_action.isEnabled() is True

    rop = merged.curve_by_mnemonic("ROP")
    assert rop is not None
    window.curve_metadata_controller.update(
        rop.metadata.curve_id,
        mnemonic=rop.metadata.original_mnemonic,
        unit=rop.metadata.unit or "",
        description="Edited after merge",
    )
    qapp.processEvents()

    assert window.edit_history.next_undo is not None
    assert window.edit_history.next_undo.history_domain == "curve_metadata"
    assert window.undo_merge_action.isEnabled() is False

    window.undo_project_edit()

    assert window.undo_merge_action.isEnabled() is True
    restored_rop = merged.curve_by_mnemonic("ROP")
    assert restored_rop is not None
    assert restored_rop.metadata.description != "Edited after merge"

    window.undo_project_edit()

    assert merged.dataset_id not in well.datasets
    assert session.current_dataset is target
    assert window.redo_merge_action.isEnabled() is True

    window.redo_project_edit()

    assert well.datasets[merged.dataset_id] is merged
    assert session.current_dataset is merged
    assert window.edit_history.next_redo is not None
    assert window.edit_history.next_redo.history_domain == "curve_metadata"

    window.redo_project_edit()

    redone_rop = merged.curve_by_mnemonic("ROP")
    assert redone_rop is not None
    assert redone_rop.metadata.description == "Edited after merge"
    window.close()


def test_window_creates_and_undoes_resampled_copy(qapp, monkeypatch) -> None:
    window = MainWindow(language=AppLanguage.EN)
    session, _ = make_session()
    bind_session(window, session)
    window.depth_axis_controller.session = session
    monkeypatch.setattr(
        "geoworkbench.ui.main_window.DepthResampleDialog.exec",
        lambda self: QDialog.DialogCode.Accepted,
    )
    monkeypatch.setattr(
        "geoworkbench.ui.main_window.QMessageBox.question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Yes,
    )

    window.create_resampled_depth_copy()

    well = session.current_well
    assert well is not None
    assert len(well.datasets) == 2
    assert session.current_dataset_id != "dataset-1"
    assert window.undo_resample_action.isEnabled()
    window.undo_depth_resample()
    assert set(well.datasets) == {"dataset-1"}
    assert session.current_dataset_id == "dataset-1"
    assert window.redo_resample_action.isEnabled()
    window.close()


def test_window_creates_and_undoes_ascending_depth_copy(qapp, monkeypatch) -> None:
    window = MainWindow(language=AppLanguage.EN)
    session, _ = make_session()
    source = session.current_dataset
    assert source is not None
    source.depth[:] = [101.0, 100.0]
    source.active_index.values[:] = source.depth
    bind_session(window, session)
    window.depth_axis_controller.session = session
    monkeypatch.setattr(
        "geoworkbench.ui.main_window.QMessageBox.question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Yes,
    )

    window.create_ascending_depth_copy()

    well = session.current_well
    assert well is not None
    assert len(well.datasets) == 2
    assert window.undo_normalize_depth_action.isEnabled()
    window.undo_ascending_depth_copy()
    assert set(well.datasets) == {"dataset-1"}
    assert session.current_dataset is source
    assert window.redo_normalize_depth_action.isEnabled()
    window.redo_ascending_depth_copy()
    assert len(well.datasets) == 2
    assert window.undo_normalize_depth_action.isEnabled()
    window.close()


def test_window_creates_new_las_dataset(qapp, monkeypatch) -> None:
    window = MainWindow(language=AppLanguage.EN)

    def accept_small_grid(dialog) -> QDialog.DialogCode:
        dialog.stop_input.setValue(1.0)
        dialog.step_input.setValue(0.5)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr("geoworkbench.ui.main_window.NewLasDialog.exec", accept_small_grid)

    window.create_new_las()

    dataset = window.session.current_dataset
    assert dataset is not None
    assert dataset.name == "New LAS"
    np.testing.assert_allclose(dataset.depth, [0.0, 0.5, 1.0])
    assert window.session.dirty is True
    window.close()


def test_window_inserts_curves_and_updates_transfer_history_actions(qapp, monkeypatch) -> None:
    window = MainWindow(language=AppLanguage.EN)
    session, layout = make_session()
    target = session.current_dataset
    well = session.current_well
    assert target is not None and well is not None
    layout.tracks[1].curve_mnemonics = ["GR"]
    source = Dataset("source", "Source GIS", DatasetKind.GIS, DepthDomain.MD, target.depth.copy())
    source.curves["gr"] = CurveData(
        CurveMetadata("gr", "GAMMA", "GR", "API", None, source.dataset_id),
        np.array([10.0, 20.0]),
    )
    well.datasets[source.dataset_id] = source
    bind_session(window, session)
    window._show_current_dataset()
    window.curve_transfer_controller = CurveTransferController(session)
    rendered_widgets = {
        track_id: rendered.widget
        for track_id, rendered in window.tablet_view._rendered.items()
    }
    monkeypatch.setattr(
        "geoworkbench.ui.main_window.CurveTransferDialog.exec",
        lambda self: QDialog.DialogCode.Accepted,
    )

    window.show_curve_transfer()

    transferred = target.curve_by_mnemonic("GR")
    assert transferred is not None
    assert window.undo_transfer_action.isEnabled()
    rendered = window.tablet_view._rendered["curve"]
    assert "GR" in (rendered.curve_items or {})
    assert "GR" in rendered.widget._curve_header_labels
    assert all(
        window.tablet_view._rendered[track_id].widget is widget
        for track_id, widget in rendered_widgets.items()
    )
    assert window.tablet_view.set_curve_pencil_mode(
        True, track_id="curve", mnemonic="GR"
    )
    window.undo_curve_transfer()
    assert target.curve_by_mnemonic("GR") is None
    assert "GR" not in (rendered.curve_items or {})
    assert "GR" not in rendered.widget._curve_header_labels
    assert "GR" not in (rendered.curve_render_keys or {})
    assert window.tablet_view.curve_pencil_enabled is False
    assert window.tablet_view.curve_pencil_target is None
    assert window.redo_transfer_action.isEnabled()
    assert all(
        window.tablet_view._rendered[track_id].widget is widget
        for track_id, widget in rendered_widgets.items()
    )
    window.redo_curve_transfer()
    assert target.curve_by_mnemonic("GR") is transferred
    assert "GR" in (rendered.curve_items or {})
    first_x, first_y = rendered.curve_items["GR"].getData()
    assert first_x is not None and len(first_x) == 2
    assert first_y is not None and len(first_y) == 2
    assert window.undo_transfer_action.isEnabled()
    assert all(
        window.tablet_view._rendered[track_id].widget is widget
        for track_id, widget in rendered_widgets.items()
    )
    # A second cycle catches stale render-key cache entries left by removal.
    window.undo_curve_transfer()
    window.redo_curve_transfer()
    second_x, second_y = rendered.curve_items["GR"].getData()
    assert second_x is not None and len(second_x) == 2
    assert second_y is not None and len(second_y) == 2
    window.close()


def test_daily_las_controller_follows_reopened_project_session(qapp) -> None:
    window = MainWindow(language=AppLanguage.EN)
    previous_session = window.daily_las_growth_controller.session
    session, _layout = make_session()

    bind_session(window, session)

    assert "daily_las_growth" in window._session_bindings.binding_names
    assert window.daily_las_growth_controller.session is session
    assert window.daily_las_growth_controller.session is not previous_session
    assert tuple(
        dataset.dataset_id
        for dataset in window.daily_las_growth_controller.datasets_for_current_well()
    ) == ("dataset-1",)
    window.close()


def test_failed_dataset_merge_export_restores_project_and_history_branch(
    qapp,
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    window = MainWindow(language=AppLanguage.EN)
    session, _ = make_session()
    target = session.current_dataset
    well = session.current_well
    assert target is not None and well is not None
    source = Dataset(
        "source",
        "Source GIS",
        DatasetKind.GIS,
        DepthDomain.MD,
        np.array([99.0, 100.0]),
    )
    source.curves["gr"] = CurveData(
        CurveMetadata("gr", "GR", "GR", "API", None, source.dataset_id),
        np.array([9.0, 10.0]),
    )
    well.datasets[source.dataset_id] = source
    bind_session(window, session)

    window.curve_metadata_controller.update(
        "curve-1",
        mnemonic="ROP",
        unit="ft/h",
        description="Temporary metadata edit",
    )
    window.undo_project_edit()
    assert window.edit_history.next_redo is not None
    assert window.edit_history.next_redo.history_domain == "curve_metadata"

    monkeypatch.setattr(
        "geoworkbench.ui.main_window.DatasetMergeDialog.exec",
        lambda self: QDialog.DialogCode.Accepted,
    )
    monkeypatch.setattr(
        window,
        "_export_current_dataset_to_path",
        lambda _path: (_ for _ in ()).throw(OSError("disk full")),
    )
    monkeypatch.setattr(
        "geoworkbench.ui.main_window.QMessageBox.warning",
        lambda *args, **kwargs: QMessageBox.StandardButton.Ok,
    )

    window.show_dataset_merge()
    qapp.processEvents()

    assert set(well.datasets) == {"dataset-1", "source"}
    assert session.current_dataset is target
    assert target.curves["curve-1"].metadata.unit == "m/h"
    assert window.edit_history.next_undo is None
    assert window.edit_history.next_redo is not None
    assert window.edit_history.next_redo.history_domain == "curve_metadata"
    assert window.redo_action.isEnabled() is True
    assert window.undo_merge_action.isEnabled() is False
    assert window.redo_merge_action.isEnabled() is False

    window.redo_project_edit()
    assert target.curves["curve-1"].metadata.unit == "ft/h"
    window.close()


def test_window_merges_datasets_and_updates_history_actions(qapp, monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    window = MainWindow(language=AppLanguage.EN)
    session, _ = make_session()
    target = session.current_dataset
    well = session.current_well
    assert target is not None and well is not None
    source = Dataset(
        "source", "Source GIS", DatasetKind.GIS, DepthDomain.MD, np.array([99.0, 100.0])
    )
    source.curves["gr"] = CurveData(
        CurveMetadata("gr", "GR", "GR", "API", None, source.dataset_id),
        np.array([9.0, 10.0]),
    )
    well.datasets[source.dataset_id] = source
    bind_session(window, session)
    window.dataset_merge_controller = DatasetMergeController(session)
    monkeypatch.setattr(
        "geoworkbench.ui.main_window.DatasetMergeDialog.exec",
        lambda self: QDialog.DialogCode.Accepted,
    )

    window.show_dataset_merge()

    merged = session.current_dataset
    assert merged is not None and merged.dataset_id not in {"dataset-1", "source"}
    np.testing.assert_allclose(merged.depth, [99.0, 100.0, 101.0])
    assert window.undo_merge_action.isEnabled()
    window.undo_dataset_merge()
    assert session.current_dataset is target
    assert window.redo_merge_action.isEnabled()
    window.close()


def test_project_tree_contains_geology_templates_and_tracks_without_annotations(qapp) -> None:
    window = MainWindow()
    session, _ = make_session()
    well = session.current_well
    assert well is not None
    well.lithology.append(LithologyInterval("layer", 100.0, 101.0, "sandstone", None))
    well.canvas_objects.append(
        CanvasObject(
            "note",
            "depth_annotation",
            "depth",
            0.0,
            100.5,
            1.0,
            0.0,
            top_depth=100.5,
            properties={"text": "Контакт"},
        )
    )
    session.project.description_templates["Песчаник"] = "Описание"
    bind_session(window, session)

    window._refresh_tree()

    labels: list[str] = []
    iterator = window.tree.invisibleRootItem()

    def collect(item) -> None:
        labels.append(item.text(0))
        for index in range(item.childCount()):
            collect(item.child(index))

    collect(iterator)
    assert any(label.startswith("Литология (1)") for label in labels)
    assert not any(label.startswith("Глубинные заметки") for label in labels)
    assert any(label.startswith("Шаблоны описаний (1)") for label in labels)
    assert any(label.startswith("Слои планшета (2)") for label in labels)
    window.close()


def test_project_tree_track_activation_selects_inspector_track(qapp) -> None:
    window = MainWindow()
    session, _ = make_session()
    bind_session(window, session)
    window._refresh_tree()

    track_item = None
    iterator = window.tree.invisibleRootItem()
    pending = [iterator]
    while pending:
        item = pending.pop()
        data = item.data(0, 256)
        if data and data[0] == "track" and data[-1] == "curve":
            track_item = item
            break
        pending.extend(item.child(index) for index in range(item.childCount()))

    assert track_item is not None
    window._activate_tree_item(track_item)

    assert window._selected_track_id == "curve"
    assert "Curve" in window.inspector._summary.text()
    window.close()


def test_window_shows_las_curve_browser_for_current_dataset(qapp) -> None:
    window = MainWindow()
    session, _ = make_session()
    bind_session(window, session)

    window._show_current_dataset()
    qapp.processEvents()

    assert window.curve_browser.tree.topLevelItemCount() == 1
    assert window.curve_browser.selected_mnemonics() == ["ROP"]
    assert window.curve_browser_dock.isHidden()
    window.close()


def test_window_builds_tablet_from_curve_browser_selection(qapp) -> None:
    window = MainWindow()
    session, _ = make_session()
    bind_session(window, session)
    window._show_current_dataset()

    window._build_tablet_from_curve_selection(["ROP"])
    qapp.processEvents()

    layout = session.current_tablet_layout
    assert layout is not None
    curve_track = next(track for track in layout.tracks if track.kind is TrackKind.CURVE)
    assert curve_track.title == "ROP"
    assert curve_track.curve_mnemonics == ["ROP"]
    assert window.tabs.currentWidget() is window.tablet_view
    window.close()


def test_tablet_interval_handlers_create_resize_and_undo(qapp) -> None:
    from geoworkbench.tablet.interval_interaction import IntervalEditMode

    window = MainWindow()
    session, _layout = make_session()
    bind_session(window, session)
    window.interpretation_controller.session = session
    window._show_current_dataset()
    # Match the real UI cadence: the tablet is rendered before a user can switch
    # into interval editing, so native PlotWidget setup has one event turn to settle.
    qapp.processEvents()

    window.set_interval_interaction_mode(IntervalEditMode.CREATE)
    interpretation_id = window.interpretation_controller.selected_interpretation_id
    assert interpretation_id is not None
    interpretation_track = next(
        track
        for track in session.current_tablet_layout.tracks
        if track.kind is TrackKind.INTERPRETATION
    )
    interpretation_plot = window.tablet_view._rendered[interpretation_track.track_id].plot
    assert interpretation_plot is not None

    window._create_interval_from_tablet(interpretation_id, 100.0, 101.0, "Reservoir")
    interval = window.interpretation_controller.selected_interval()
    assert interval is not None
    assert interval.top_depth == 100.0
    assert interval.bottom_depth == 101.0
    assert window.undo_interpretation_action.isEnabled()
    assert window.tablet_view._rendered[interpretation_track.track_id].plot is interpretation_plot

    window._resize_interval_from_tablet(
        interpretation_id,
        interval.interval_id,
        100.0,
        100.5,
    )
    resized = window.interpretation_controller.selected_interval()
    assert resized is not None
    assert resized.bottom_depth == 100.5
    assert window.tablet_view._rendered[interpretation_track.track_id].plot is interpretation_plot

    window.undo_interpretation_edit()
    restored = window.interpretation_controller.selected_interval()
    assert restored is not None
    assert restored.bottom_depth == 101.0
    assert window.tablet_view._rendered[interpretation_track.track_id].plot is interpretation_plot

    window.set_interval_interaction_mode(IntervalEditMode.SELECT)
    window.tablet_view.clear()
    window.close()
    window.deleteLater()
    qapp.processEvents()

def test_pencil_action_edits_visible_curve_directly_in_tablet(qapp) -> None:
    window = MainWindow()
    session, layout = make_session()
    layout.track_by_id("curve").curve_mnemonics = ["ROP"]
    bind_session(window, session)
    window._show_current_dataset()
    window.tabs.setCurrentWidget(window.tablet_view)

    window.pencil_action.setChecked(True)
    qapp.processEvents()

    assert window.tabs.currentWidget() is window.tablet_view
    assert window.tablet_view.curve_pencil_enabled is True
    assert window.tablet_view.curve_pencil_target == ("curve", "ROP")
    assert window.pencil_button.defaultAction() is window.pencil_action
    window.close()


def test_curve_pencil_applies_in_memory_and_marks_project_dirty(qapp) -> None:
    window = MainWindow()
    session, layout = make_session()
    layout.track_by_id("curve").curve_mnemonics = ["ROP"]
    bind_session(window, session)
    window._show_current_dataset()
    window.tabs.setCurrentWidget(window.tablet_view)
    assert window._activate_tablet_curve_pencil("ROP", track_id="curve") is True

    window.tablet_view._curve_pencil_points = [
        window.tablet_view._curve_pencil_point_from_values(100.0, 5.0),
        window.tablet_view._curve_pencil_point_from_values(101.0, 7.0),
    ]
    assert window.tablet_view._commit_curve_pencil_gesture() is True

    curve = session.current_dataset.curve_by_mnemonic("ROP")
    assert curve is not None
    assert np.allclose(curve.values, [5.0, 7.0])
    assert session.dirty is True
    assert "Не сохранено" in window.tablet_view._curve_pencil_status.text()
    window.close()


def test_las_presentation_logs_timing_and_memory_on_success(
    qapp,
    monkeypatch,
) -> None:
    from geoworkbench.services.process_metrics import ProcessMemorySnapshot
    import geoworkbench.ui.main_window as main_window_module

    session, _layout = make_session()
    dataset = session.current_dataset
    assert dataset is not None
    window = MainWindow()
    events: list[tuple[str, dict[str, object]]] = []
    ticks = iter((30.0, 30.125))

    monkeypatch.setattr(window, "_show_current_dataset", lambda: None)
    monkeypatch.setattr(main_window_module, "perf_counter", lambda: next(ticks))
    monkeypatch.setattr(
        main_window_module,
        "process_memory_snapshot",
        lambda: ProcessMemorySnapshot(555_000, 777_000),
    )
    monkeypatch.setattr(
        main_window_module,
        "log_event",
        lambda event, **context: events.append((event, context)),
    )

    try:
        assert window._present_imported_dataset_safely(
            dataset,
            Path("profiled.las"),
        ) == ()
        assert events == [
            (
                "las.import.presentation",
                {
                    "file": "profiled.las",
                    "duration_ms": 125.0,
                    "rss_bytes": 555_000,
                    "peak_rss_bytes": 777_000,
                    "rows": 2,
                    "curves": 1,
                    "success": True,
                },
            )
        ]
    finally:
        window.close()


def test_las_presentation_failure_logs_metrics_and_keeps_recovery_path(
    qapp,
    monkeypatch,
) -> None:
    from geoworkbench.services.process_metrics import ProcessMemorySnapshot
    import geoworkbench.ui.main_window as main_window_module

    session, _layout = make_session()
    dataset = session.current_dataset
    assert dataset is not None
    window = MainWindow()
    events: list[tuple[str, dict[str, object]]] = []
    ticks = iter((40.0, 40.5))

    def fail_presentation() -> None:
        raise TypeError("presentation failed")

    monkeypatch.setattr(window, "_show_current_dataset", fail_presentation)
    monkeypatch.setattr(
        window,
        "_show_import_recovery_workspace",
        lambda _dataset, _source: (),
    )
    monkeypatch.setattr(main_window_module, "perf_counter", lambda: next(ticks))
    monkeypatch.setattr(
        main_window_module,
        "process_memory_snapshot",
        lambda: ProcessMemorySnapshot(666_000, 888_000),
    )
    monkeypatch.setattr(
        main_window_module,
        "log_event",
        lambda event, **context: events.append((event, context)),
    )

    try:
        diagnostics = window._present_imported_dataset_safely(
            dataset,
            Path("broken-profiled.las"),
        )
        assert len(diagnostics) == 1
        assert diagnostics[0].code == "dataset-presentation-failed"
        presentation_events = [
            item
            for item in events
            if item[0] == "las.import.presentation"
        ]
        assert presentation_events == [
            (
                "las.import.presentation",
                {
                    "file": "broken-profiled.las",
                    "duration_ms": 500.0,
                    "rss_bytes": 666_000,
                    "peak_rss_bytes": 888_000,
                    "rows": 2,
                    "curves": 1,
                    "success": False,
                    "exception_type": "TypeError",
                },
            )
        ]
    finally:
        window.close()


@pytest.mark.parametrize('language', list(AppLanguage))
def test_window_json_export_preserves_file_created_during_staging(qapp, tmp_path, monkeypatch, language):
    import tempfile
    from PySide6.QtCore import QCoreApplication, QEvent

    window = MainWindow(language=language)
    session, _ = make_session()
    bind_session(window, session)
    target = tmp_path / 'raced.json'
    mkstemp = tempfile.mkstemp

    def competing_file(*args, **kwargs):
        descriptor, name = mkstemp(*args, **kwargs)
        if kwargs.get('prefix') == f'.{target.name}.':
            with target.open('xb') as stream:
                stream.write(b'original')
        return descriptor, name

    monkeypatch.setattr(tempfile, 'mkstemp', competing_file)
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *a, **k: (str(target), 'JSON (*.json)'))
    monkeypatch.setattr(QMessageBox, 'question', lambda *a, **k: pytest.fail('no file initially existed'))
    errors = []
    monkeypatch.setattr(QMessageBox, 'critical', lambda *a, **k: errors.append(a[2]))
    try:
        window.export_current_json()
        assert target.read_bytes() == b'original'
        assert errors == [window._t('export.destination_exists', name=target.name)]
        assert set(tmp_path.iterdir()) == {target}
    finally:
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(window, QEvent.Type.DeferredDelete)
