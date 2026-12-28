"""Exercise the interactive PDF action on the real interpretation workspace."""

import pymupdf as fitz
import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFileDialog, QMessageBox, QWidget
from shiboken6 import delete

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.project.interpretation_calculation_controller import InterpretationCalculationController
from geoworkbench.services.interpretation_presentation_intervals import build_presentation_interval_catalog
from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.report_passport import load_report_passport, passport_sidecar_path
from geoworkbench.ui.interpretation_presentation_selection_dialog import (
    PresentationLegacyAlignmentDialog, PresentationSelectionDialog,
)
from geoworkbench.ui.interpretation_report_workspace import InterpretationReportWorkspace
from test_interpretation_presentation_chart_selection import _context


def test_interactive_pdf_action_exports_explicit_selection(qapp, tmp_path, monkeypatch):
    session, _, _, _ = _context("interactive_pdf")
    workspace = InterpretationReportWorkspace(
        InterpretationCalculationController(session, depth_interval=DepthInterval(1010., 1090.)),
        language=AppLanguage.EN,
    )
    workspace.threshold.setValue(3.0)
    workspace.refresh()
    assert workspace.report is not None and len(workspace.report.candidates) == 2
    path = tmp_path / "interactive.pdf"
    errors = []
    # Patching an instance method would restore a bound method on the
    # instance during undo, retaining the closed workspace until cyclic GC.
    monkeypatch.setattr(
        InterpretationReportWorkspace, "_show_export_error", lambda _self, error: errors.append(error),
    )

    def select(dialog):
        assert dialog.intervals.count() > 0
        item = dialog.intervals.item(0)
        assert item.checkState() == Qt.CheckState.Unchecked
        item.setCheckState(Qt.CheckState.Checked)
        return QDialog.DialogCode.Accepted

    def save(_parent, _title, default_path, _filter):
        assert default_path.endswith("-interpretation_interactive.pdf")
        return str(path), "PDF (*.pdf)"

    monkeypatch.setattr(PresentationSelectionDialog, "exec", select)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", save)
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.No)
    try:
        original = workspace.report
        workspace.presentation_pdf_button.click()
        assert not errors
        assert not workspace.findChildren(PresentationSelectionDialog)
        assert workspace.report is original
        with fitz.open(path) as pdf:
            assert pdf[1].get_links()[0]["page"] == 2
            assert pdf[2].get_links()[0]["page"] == 1
        options = dict(load_report_passport(passport_sidecar_path(path))["render"]["options"])
        assert options["selected_object_ids"] == '["candidate:0"]'
    finally:
        workspace.close()
    monkeypatch.undo()
    assert "_show_export_error" not in vars(workspace)


def test_interactive_pdf_action_cancellation_never_opens_save_dialog(qapp, monkeypatch):
    session, _, _, _ = _context("interactive_pdf")
    workspace = InterpretationReportWorkspace(
        InterpretationCalculationController(session), language=AppLanguage.EN,
    )
    monkeypatch.setattr(PresentationSelectionDialog, "exec", lambda _dialog: QDialog.DialogCode.Rejected)

    def unexpected_save(*_args):
        raise AssertionError("Cancelled selection must not start export")

    monkeypatch.setattr(QFileDialog, "getSaveFileName", unexpected_save)
    monkeypatch.setattr(InterpretationReportWorkspace, "_show_export_error", unexpected_save)
    try:
        workspace.presentation_pdf_button.click()
        assert not workspace.findChildren(PresentationSelectionDialog)
        workspace.report_mode.setCurrentIndex(workspace.report_mode.findData("opus_text"))
        assert not workspace.presentation_pdf_button.isEnabled()
    finally:
        workspace.close()
    monkeypatch.undo()
    assert "_show_export_error" not in vars(workspace)


@pytest.mark.parametrize("language", tuple(AppLanguage))
@pytest.mark.parametrize("available", (QRect(0, 0, 520, 350), QRect(-840, 40, 460, 300)))
def test_presentation_selection_fits_parent_work_area(qapp, language, available):
    class SmallScreen:
        def availableGeometry(self):
            return QRect(available)

    class SmallScreenParent(QWidget):
        def screen(self):
            return SmallScreen()

    _, _, source, _ = _context("interactive_pdf")
    catalog = build_presentation_interval_catalog(source.report, DepthInterval(1010., 1090.))
    parent = SmallScreenParent()
    dialog = PresentationSelectionDialog(parent, catalog, language)
    try:
        assert available.contains(dialog.geometry())
        assert dialog.minimumWidth() <= dialog.width()
        assert dialog.minimumHeight() <= dialog.height()
        layout = dialog.layout()
        assert layout is not None
        layout.activate()
        assert available.contains(dialog.geometry())
        buttons = dialog.findChild(QDialogButtonBox)
        assert buttons is not None
        buttons.layout().activate()
        for role in (QDialogButtonBox.StandardButton.Ok, QDialogButtonBox.StandardButton.Cancel):
            button = buttons.button(role)
            assert button is not None and button.isEnabled()
            assert dialog.rect().contains(QRect(button.mapTo(dialog, QPoint()), button.size()))
        assert dialog.intervals.count() == 3
        dialog.intervals.item(0).setCheckState(Qt.CheckState.Checked)
        assert dialog.selected_ids() == ("candidate:0",)
    finally:
        delete(dialog)
        delete(parent)


@pytest.mark.parametrize("decision", ("accept", "cancel", "change", "change_at_save"))
def test_authored_interval_requires_explicit_axis_review(qapp, tmp_path, monkeypatch, decision):
    session, _, _, _ = _context("interactive_pdf")
    workspace = InterpretationReportWorkspace(
        InterpretationCalculationController(session, depth_interval=DepthInterval(1010., 1090.)),
        language=AppLanguage.EN,
    )
    workspace.threshold.setValue(3.0)
    workspace.refresh()
    path = tmp_path / "authored.pdf"
    errors = []
    saves = []
    monkeypatch.setattr(InterpretationReportWorkspace, "_show_export_error", lambda _self, error: errors.append(error))

    def select(dialog):
        manual = [dialog.intervals.item(i) for i in range(dialog.intervals.count())
                  if dialog.intervals.item(i).data(Qt.ItemDataRole.UserRole) == "manual:0"]
        assert len(manual) == 1
        assert manual[0].checkState() == Qt.CheckState.Unchecked
        manual[0].setCheckState(Qt.CheckState.Checked)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(PresentationSelectionDialog, "exec", select)

    def review(dialog):
        text = dialog.details.toPlainText()
        assert "MD" in text and "1039.5" in text and "1043.5" in text
        assert "+Confirmed" in text and "Check DST" in text
        assert "historical" in text.lower()
        if decision == "change":
            leader = next(iter(session.current_well.interpretations.values()))
            leader.intervals[0].top_depth -= 0.5
        return QDialog.DialogCode.Rejected if decision == "cancel" else QDialog.DialogCode.Accepted

    def save(*_args):
        saves.append(True)
        if decision == "change_at_save":
            leader = next(iter(session.current_well.interpretations.values()))
            leader.intervals[0].top_depth -= 0.5
        return str(path), "PDF (*.pdf)"

    monkeypatch.setattr(PresentationLegacyAlignmentDialog, "exec", review)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", save)
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.No)
    try:
        workspace.presentation_pdf_button.click()
        assert not workspace.findChildren(PresentationSelectionDialog)
        assert not workspace.findChildren(PresentationLegacyAlignmentDialog)
        if decision == "accept":
            assert not errors and saves == [True]
            with fitz.open(path) as pdf:
                assert "+Confirmed" in pdf[2].get_text(
                    flags=fitz.TEXTFLAGS_TEXT & ~fitz.TEXT_PRESERVE_LIGATURES,
                )
                assert "Check DST" in pdf[2].get_text()
                assert pdf[1].get_links()[0]["page"] == 2
            options = dict(load_report_passport(passport_sidecar_path(path))["render"]["options"])
            assert options["selected_object_ids"] == '["manual:0"]'
        else:
            assert saves == ([True] if decision == "change_at_save" else [])
            assert not path.exists()
            assert not passport_sidecar_path(path).exists()
            assert bool(errors) == (decision != "cancel")
    finally:
        workspace.close()
        delete(workspace)


def test_selection_presents_author_intervals_unchecked(qapp):
    _, _, source, _ = _context("interactive_pdf")
    catalog = build_presentation_interval_catalog(source.report, DepthInterval(1010., 1090.))
    parent = QWidget()
    dialog = PresentationSelectionDialog(parent, catalog, AppLanguage.EN)
    try:
        rows = [dialog.intervals.item(i) for i in range(dialog.intervals.count())]
        assert [item.data(Qt.ItemDataRole.UserRole) for item in rows] == [
            "candidate:0", "candidate:1", "manual:0",
        ]
        assert all(item.checkState() == Qt.CheckState.Unchecked for item in rows)
        assert "Authored" in rows[-1].text()
        assert "+Confirmed" in rows[-1].text()
    finally:
        delete(dialog)
        delete(parent)

@pytest.mark.parametrize("language", tuple(AppLanguage))
def test_alignment_review_fits_parent_screen_and_defaults_to_cancel(qapp, language):
    from geoworkbench.services.interpretation_presentation_legacy_alignment import (
        prepare_presentation_legacy_alignment,
    )

    available = QRect(-840, 40, 460, 300)

    class SmallScreen:
        def availableGeometry(self):
            return QRect(available)

    class SmallScreenParent(QWidget):
        def screen(self):
            return SmallScreen()

    session, _, source, approved = _context("interactive_pdf", ("manual:0",))
    review = prepare_presentation_legacy_alignment(
        session, source.report, approved, active_content=approved, target="interactive_pdf",
    )
    parent = SmallScreenParent()
    dialog = PresentationLegacyAlignmentDialog(parent, review.data, approved.review.data, language)
    try:
        assert dialog.layout() is not None
        dialog.layout().activate()
        assert available.contains(dialog.geometry())
        buttons = dialog.findChild(QDialogButtonBox)
        assert buttons is not None
        buttons.layout().activate()
        for role in (QDialogButtonBox.StandardButton.Ok, QDialogButtonBox.StandardButton.Cancel):
            button = buttons.button(role)
            assert button is not None and button.isEnabled()
            assert dialog.rect().contains(QRect(button.mapTo(dialog, QPoint()), button.size()))
        assert buttons.button(QDialogButtonBox.StandardButton.Cancel).isDefault()
        assert dialog.details.isReadOnly()
        assert "1039.5" in dialog.details.toPlainText()
    finally:
        delete(dialog)
        delete(parent)
