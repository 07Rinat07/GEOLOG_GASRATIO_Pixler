"""Real single-file report exports must not remove neighboring signed files."""
from pathlib import Path

import pytest
import shiboken6
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QFileDialog, QLabel, QMessageBox

from geoworkbench.printing.hydrocarbon_interpretation_report import (
    export_hydrocarbon_interpretation_pdf_with_passport,
)
from geoworkbench.printing.interpretation_report import (
    build_interpretation_report,
    export_interpretation_report_pdf,
)
from geoworkbench.printing.interpretation_report_office import (
    export_interpretation_report_docx,
    export_interpretation_report_xlsx,
)
from geoworkbench.printing.masterlog_renderer import export_masterlog_pdf
from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat
from geoworkbench.services.hydrocarbon_interpretation import build_hydrocarbon_interpretation_report
from geoworkbench.services.localization import AppLanguage, LanguageSettings
from geoworkbench.services.print_jobs import PrintJobExecutor, report_render_settings
from geoworkbench.services.report_passport import (
    ReportKind,
    ReportPassportBuilder,
    ReportPassportRequest,
    ReportRenderSettings,
    load_report_passport,
    passport_sidecar_path,
    verify_report_output_artifacts,
)
from geoworkbench.services.user_profiles import UserProfileSettings
from geoworkbench.ui.main_window import MainWindow
from test_interpretation_report import _session
from test_masterlog_renderer import make_session_with_curves, make_template


def _assert_signed(path):
    payload = load_report_passport(passport_sidecar_path(path))
    assert [item["file_name"] for item in payload["artifacts"]] == [path.name]
    verify_report_output_artifacts(payload, path.parent)


def _assert_safe_replacement(export, target):
    neighbor = target.with_stem(f"{target.stem}_page_001")
    export(neighbor, False)
    _assert_signed(neighbor)
    before = neighbor.read_bytes(), passport_sidecar_path(neighbor).read_bytes()
    export(target, False)
    _assert_signed(target)
    export(target, True)
    _assert_signed(target)
    assert (neighbor.read_bytes(), passport_sidecar_path(neighbor).read_bytes()) == before
    _assert_signed(neighbor)


@pytest.mark.parametrize("extension,exporter", [
    ("pdf", export_interpretation_report_pdf),
    ("docx", export_interpretation_report_docx),
    ("xlsx", export_interpretation_report_xlsx),
])
def test_geology_signed_export_preserves_neighbor(qapp, tmp_path, extension, exporter):
    session = _session()
    report = build_interpretation_report(session)
    passport = ReportPassportBuilder().build(session, ReportPassportRequest(
        ReportKind.INTERPRETATION, "Geology", "en",
        ReportRenderSettings("geology:1", extension),
    ))
    _assert_safe_replacement(
        lambda target, overwrite: exporter(report, target, passport=passport, overwrite=overwrite),
        tmp_path / f"report.{extension}",
    )


def test_hydrocarbon_signed_pdf_preserves_neighbor(qapp, tmp_path):
    session = _session()
    report = build_hydrocarbon_interpretation_report(session)
    _assert_safe_replacement(
        lambda target, overwrite: export_hydrocarbon_interpretation_pdf_with_passport(
            session, report, target, overwrite=overwrite,
        ),
        tmp_path / "report.pdf",
    )


def test_masterlog_signed_pdf_preserves_neighbor(qapp, tmp_path):
    session = make_session_with_curves()
    template = make_template()
    passport = ReportPassportBuilder().build(session, ReportPassportRequest(
        ReportKind.MASTERLOG, "Masterlog", "en", ReportRenderSettings("masterlog:1", "pdf"),
    ))
    _assert_safe_replacement(
        lambda target, overwrite: export_masterlog_pdf(
            template, session, target, passport=passport, overwrite=overwrite,
        ),
        tmp_path / "report.pdf",
    )


def test_print_job_signed_pdf_preserves_neighbor(qapp, tmp_path):
    widget = QLabel("Report")
    widget.resize(640, 360)
    try:
        session = make_session_with_curves()

        def export(target, overwrite):
            job = PrintJobSettings(output_format=PrintOutputFormat.PDF, target=target, dpi=96)
            passport = ReportPassportBuilder().build(session, ReportPassportRequest(
                ReportKind.VIEW, "Report", "en", report_render_settings(job),
            ))
            PrintJobExecutor().execute_file(
                widget, job, source_name="Report", language=AppLanguage.EN,
                passport=passport, overwrite=overwrite,
            )

        _assert_safe_replacement(export, tmp_path / "report.pdf")
    finally:
        widget.close()
        shiboken6.delete(widget)


@pytest.mark.parametrize("extension", ["csv", "xlsx", "docx", "html", "pdf", "png", "svg"])
def test_main_window_signed_export_preserves_neighbor(qapp, tmp_path, monkeypatch, extension):
    settings = QSettings(str(tmp_path / "preferences.ini"), QSettings.Format.IniFormat)
    window = MainWindow(
        language=AppLanguage.EN, language_settings=LanguageSettings(settings),
        user_profile_settings=UserProfileSettings(settings),
    )
    try:
        session = make_session_with_curves()
        window.project_controller.session = session
        window._bind_project_session()
        dataset = session.current_dataset
        assert dataset is not None
        window.dataset_selection.select(dataset, 100.0, 200.0, tuple(dataset.curves))
        window.tabs.setCurrentWidget(window.curve_view)
        window.resize(900, 650)
        qapp.processEvents()

        def export(target: Path, overwrite: bool):
            with monkeypatch.context() as patch:
                patch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(target), ""))
                patch.setattr(QMessageBox, "question", lambda *args: (
                    QMessageBox.StandardButton.Yes if overwrite else QMessageBox.StandardButton.No
                ))
                patch.setattr(QMessageBox, "critical", lambda *args: pytest.fail(str(args[-1])))
                if extension in {"csv", "xlsx", "docx", "html"}:
                    window._export_selected_table(extension)
                else:
                    window.export_active_visualization(extension)

        _assert_safe_replacement(export, tmp_path / f"report.{extension}")
    finally:
        window.close()
        shiboken6.delete(window)
