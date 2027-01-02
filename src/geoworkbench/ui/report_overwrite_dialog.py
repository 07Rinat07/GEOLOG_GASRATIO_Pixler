"""Ask about the exact signed report files that will be replaced."""
from pathlib import Path

from PySide6.QtWidgets import QMessageBox, QWidget

from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.services.report_output_transaction import (
    ReportOverwriteConsent,
    capture_report_overwrite_consent,
)


def confirm_report_overwrite(
    parent: QWidget,
    target: Path,
    *,
    language: AppLanguage,
    title: str,
    single_file_only: bool,
) -> ReportOverwriteConsent | None:
    localizer = Localizer.create(language)
    consent = capture_report_overwrite_consent(target, single_file_only=single_file_only)
    existing = consent.existing_paths
    if existing:
        answer = QMessageBox.question(
            parent, title,
            localizer.text("export.overwrite_files_question", names="\n".join(path.name for path in existing)),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return None
    return consent


def report_overwrite_error_text(error: Exception, language: AppLanguage) -> str:
    if isinstance(error, FileExistsError):
        return Localizer.create(language).text("export.overwrite_files_changed")
    return str(error)
