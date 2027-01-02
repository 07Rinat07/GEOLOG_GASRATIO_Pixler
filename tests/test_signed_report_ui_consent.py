"""A signed report may replace only the exact names confirmed in a live UI."""
from contextlib import contextmanager
import os

import pytest
import shiboken6
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QFileDialog, QMessageBox

from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat
from geoworkbench.project.interpretation_calculation_controller import InterpretationCalculationController
from geoworkbench.services.hydrocarbon_interpretation import build_hydrocarbon_interpretation_report
from geoworkbench.services.localization import AppLanguage, LanguageSettings, Localizer
from geoworkbench.services.report_definition import ReportIntervalContext
from geoworkbench.services.report_passport import passport_sidecar_path
from geoworkbench.services.user_profiles import UserProfileSettings
from geoworkbench.ui.interpretation_report_workspace_final import InterpretationReportWorkspace
from geoworkbench.ui.main_window import MainWindow
from test_interpretation_method_comparison_ui_pdf_handoff import _prepare_dialogs
from test_interpretation_report_charts import _session_with_report_curves
from test_masterlog_renderer import make_session_with_curves
from test_single_file_report_overwrite import _assert_signed


def _window(qapp, tmp_path, language):
    settings = QSettings(str(tmp_path / "preferences.ini"), QSettings.Format.IniFormat)
    window = MainWindow(language=language, language_settings=LanguageSettings(settings),
                        user_profile_settings=UserProfileSettings(settings))
    session = make_session_with_curves()
    window.project_controller.session = session
    window._bind_project_session()
    dataset = session.current_dataset
    assert dataset is not None
    window.dataset_selection.select(dataset, 100.0, 200.0, tuple(dataset.curves))
    window.tabs.setCurrentWidget(window.curve_view)
    window.resize(900, 650)
    qapp.processEvents()
    return window


def _bytes(path):
    return path.read_bytes() if path.exists() else None


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("extension", ["csv", "xlsx", "docx", "html", "pdf", "png", "svg"])
def test_main_window_consent_is_bound_to_both_paths(qapp, tmp_path, monkeypatch, language, extension):
    window = _window(qapp, tmp_path, language)
    method = "_build_tabular_report_passport" if extension in {"csv", "xlsx", "docx", "html"} else "_build_visualization_passport"
    original = getattr(window, method)
    try:
        for mode in ("late-passport", "late-report", "changed-report", "changed-passport",
                     "decline", "both", "both-absent"):
            target = tmp_path / f"{mode}.{extension}"
            side = passport_sidecar_path(target)
            if mode not in {"late-report", "changed-passport", "both-absent"}:
                target.write_bytes(b"original")
            if mode in {"late-report", "changed-passport", "both"}:
                side.write_bytes(b"original")
            foreign = target if mode in {"late-report", "changed-report", "both-absent"} else side
            prompts = []
            errors = []
            snapshot = []

            def build(*args, **kwargs):
                if mode not in {"both", "decline"}:
                    if mode.startswith("changed"):
                        before = foreign.stat()
                        foreign.write_bytes(b"external")
                        os.utime(foreign, ns=(before.st_atime_ns, before.st_mtime_ns))
                    else:
                        with foreign.open("xb") as stream:
                            stream.write(b"external")
                    snapshot.extend((_bytes(target), _bytes(side)))
                return original(*args, **kwargs)

            def question(*args):
                prompts.append(args[2])
                return QMessageBox.StandardButton.No if mode == "decline" else QMessageBox.StandardButton.Yes

            with monkeypatch.context() as patch:
                patch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(target), ""))
                patch.setattr(QMessageBox, "question", question)
                patch.setattr(QMessageBox, "critical", lambda *a: errors.append(a[-1]))
                patch.setattr(QMessageBox, "warning", lambda *a: None)
                patch.setattr(QMessageBox, "information", lambda *a: None)
                patch.setattr(window, method, build)
                if "tabular" in method:
                    window._export_selected_table(extension)
                else:
                    window.export_active_visualization(extension)
            assert len(prompts) == int(mode != "both-absent"), mode
            if mode == "decline":
                assert not errors and (_bytes(target), _bytes(side)) == (b"original", None)
            elif mode == "both":
                assert not errors
                assert prompts[0] == Localizer.create(language).text(
                    "export.overwrite_files_question", names=f"{target.name}\n{side.name}")
                _assert_signed(target)
            else:
                assert errors, mode
                assert (_bytes(target), _bytes(side)) == tuple(snapshot), mode
    finally:
        window.close()
        shiboken6.delete(window)


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("mode", ["free-late-pair", "approved-late-passport", "approved-changed-primary", "free-control"])
def test_workspace_signed_pdf_keeps_choice_through_progress(qapp, tmp_path, monkeypatch, language, mode):
    target = tmp_path / "report.pdf"
    side = passport_sidecar_path(target)
    if mode.startswith("approved"):
        target.write_bytes(b"original")
    session = _session_with_report_curves(depth_span=30, samples=61)
    workspace = InterpretationReportWorkspace(InterpretationCalculationController(session), language=language)
    report = build_hydrocarbon_interpretation_report(session)
    workspace.report = report
    prompts = []
    errors = []
    snapshot = []

    @contextmanager
    def progress(*args):
        if mode == "free-late-pair":
            target.write_bytes(b"external")
            side.write_bytes(b"foreign")
        elif mode == "approved-late-passport":
            side.write_bytes(b"foreign")
        elif mode == "approved-changed-primary":
            info = target.stat()
            target.write_bytes(b"external")
            os.utime(target, ns=(info.st_atime_ns, info.st_mtime_ns))
        snapshot.extend((_bytes(target), _bytes(side)))
        yield

    try:
        _prepare_dialogs(monkeypatch, workspace)
        monkeypatch.setattr(workspace, "_require_any_report", lambda: report)
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(target), ""))
        monkeypatch.setattr(QMessageBox, "question", lambda *a: (
            prompts.append(a[2]), QMessageBox.StandardButton.Yes)[1])
        monkeypatch.setattr(workspace, "_show_export_success", lambda *a: None)
        monkeypatch.setattr(workspace, "_show_export_error", lambda exc: errors.append(exc))
        monkeypatch.setattr(workspace, "_report_export_progress", progress)
        workspace._export_pdf()
        assert len(prompts) == int(mode.startswith("approved"))
        if mode == "free-control":
            assert not errors
            assert target.read_bytes().startswith(b"%PDF")
            _assert_signed(target)
        else:
            assert errors
            assert (_bytes(target), _bytes(side)) == tuple(snapshot)
    finally:
        workspace.close()
        shiboken6.delete(workspace)


@pytest.mark.parametrize("language", list(AppLanguage))
def test_print_center_signed_pdf_retains_pre_status_consent(qapp, tmp_path, monkeypatch, language):
    window = _window(qapp, tmp_path, language)
    target = tmp_path / "report.pdf"
    side = passport_sidecar_path(target)
    target.write_bytes(b"original")
    errors = []
    job = PrintJobSettings(output_format=PrintOutputFormat.PDF, target=target, dpi=96)
    original = window._print_jobs.execute_file

    def execute(*args, **kwargs):
        with side.open("xb") as stream:
            stream.write(b"external")
        return original(*args, **kwargs)

    try:
        monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
        monkeypatch.setattr(QMessageBox, "critical", lambda *a: errors.append(a[-1]))
        monkeypatch.setattr(window._print_jobs, "execute_file", execute)
        window._execute_print_job(window.curve_view, job, "Report",
                                  report_context=ReportIntervalContext(current_range=(100.0, 200.0),
                                                                       full_range=(100.0, 200.0)))
        assert target.read_bytes() == b"original"
        assert side.read_bytes() == b"external"
    finally:
        window.close()
        shiboken6.delete(window)


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("mode", ["late-pair", "late-passport", "control"])
def test_masterlog_template_pdf_preserves_unapproved_files(qapp, tmp_path, monkeypatch, language, mode):
    from geoworkbench.printing.masterlog_output import MasterlogOutputSettings
    from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
    from geoworkbench.ui.masterlog_templates_dialog import MasterlogTemplatesDialog
    from test_masterlog_renderer import make_template

    target = tmp_path / "masterlog.pdf"
    sidecar = passport_sidecar_path(target)
    if mode == "late-passport":
        target.write_bytes(b"original")
    session = make_session_with_curves()
    template = make_template()
    session.project.masterlog_templates[template.template_id] = template
    dialog = MasterlogTemplatesDialog(MasterlogTemplateController(session), language=language)
    original = dialog._build_report_passport
    errors = []
    prompts = []

    def build(*args, **kwargs):
        if mode == "late-pair":
            target.write_bytes(b"external")
            sidecar.write_bytes(b"foreign")
        elif mode == "late-passport":
            sidecar.write_bytes(b"foreign")
        return original(*args, **kwargs)

    try:
        monkeypatch.setattr(dialog, "_selected_id", lambda: template.template_id)
        monkeypatch.setattr(dialog, "_ask_output_settings", lambda: MasterlogOutputSettings(100.0, 200.0, language))
        monkeypatch.setattr(dialog, "_confirm_preflight", lambda *a: True)
        monkeypatch.setattr(dialog, "_build_report_passport", build)
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(target), ""))
        monkeypatch.setattr(QMessageBox, "question", lambda *a: (
            prompts.append(a[2]), QMessageBox.StandardButton.Yes)[1])
        monkeypatch.setattr(QMessageBox, "critical", lambda *a: errors.append(a[-1]))
        monkeypatch.setattr(QMessageBox, "information", lambda *a: None)
        dialog._export_pdf()
        assert len(prompts) == int(mode == "late-passport")
        if mode == "control":
            assert not errors
            _assert_signed(target)
        else:
            assert errors
            assert target.read_bytes() == (b"external" if mode == "late-pair" else b"original")
            assert sidecar.read_bytes() == b"foreign"
    finally:
        dialog.close()
        shiboken6.delete(dialog)
