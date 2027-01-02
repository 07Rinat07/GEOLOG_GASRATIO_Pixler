from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _source(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_print_center_builds_and_writes_report_passport() -> None:
    window = _source("src/geoworkbench/ui/main_window.py")
    jobs = _source("src/geoworkbench/services/print_jobs.py")

    assert "self.report_passport_builder.build(self.session, request)" in window
    assert "ReportPassportBuilder().build(self.session, request)" not in window
    assert "report_render_settings(job)" in window
    assert "passport=passport" in window
    dialog = _source("src/geoworkbench/ui/report_overwrite_dialog.py")
    transaction = _source("src/geoworkbench/services/report_output_transaction.py")
    print_job = window[window.index("    def _execute_print_job("):window.index("    def _release_print_status_dialog(")]
    confirm = window[window.index("    def _confirm_print_overwrite("):window.index("    def _print_form_from_manager(")]
    assert print_job.index("self._confirm_print_overwrite(") < print_job.index("self._print_jobs.execute_file(")
    assert "consent=consent" in print_job and "consent=consent" in jobs
    assert "confirm_report_overwrite(" in confirm
    assert dialog.index("capture_report_overwrite_consent(target,") < dialog.index("QMessageBox.question(")
    capture = transaction[transaction.index("def capture_report_overwrite_consent("):transaction.index("def _check_consent(")]
    assert "sidecar = passport_sidecar_path(target)" in capture
    assert "_file_stamp(path)" in capture and "(target, sidecar, *pages)" in capture
    entry = transaction[transaction.index("def execute_report_output_transaction("):]
    assert entry.index("with _destination_lock(") < entry.index("return _execute_report_output_transaction(")
    assert entry.index("_check_consent(target, consent,") < entry.index("producer(staged_target)")
    assert "execute_report_output_transaction" in jobs
    assert "transaction.passport.passport_sha256" in jobs
    assert "_build_visualization_passport" in window
    assert "execute_report_output_transaction" in window


def test_masterlog_pdf_builds_template_revision_passport() -> None:
    dialog = _source("src/geoworkbench/ui/masterlog_templates_dialog.py")
    renderer = _source("src/geoworkbench/printing/masterlog_renderer.py")

    assert "masterlog_template_snapshot(template)" in dialog
    assert "ReportKind.MASTERLOG" in dialog
    assert 'renderer="masterlog-renderer:1"' in dialog
    assert "passport=passport" in dialog
    assert "execute_report_output_transaction" in renderer


def test_report_passport_does_not_persist_absolute_output_path_or_timestamp() -> None:
    service = _source("src/geoworkbench/services/report_passport.py")

    assert "created_at" not in service
    assert "generated_at" not in service
    assert "absolute_output_path" not in service
    assert "datetime.now" not in service
    assert "file_name != Path(file_name).name" in service
    assert "target.name + REPORT_PASSPORT_SUFFIX" in service


def test_interpretation_report_normal_export_has_no_forced_passport_sidecar() -> None:
    dialog = _source("src/geoworkbench/ui/interpretation_report_dialog.py")
    renderer = _source("src/geoworkbench/printing/interpretation_report.py")

    # Interactive PDF/XLSX/DOCX export must create exactly the file selected by
    # the user. Provenance/passport support remains available to explicit
    # automated callers through the low-level exporter.
    assert "ReportPassportBuilder().build_artifact" not in dialog
    assert "passport_sidecar_path" not in dialog
    assert "passport=passport" not in dialog
    assert "passport: ReportPassport | None = None" in renderer
    assert "execute_report_output_transaction" in renderer
