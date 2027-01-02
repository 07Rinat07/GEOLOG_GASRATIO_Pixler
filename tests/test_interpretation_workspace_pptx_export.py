"""Real linked PowerPoint export through the interpretation workspace."""
from dataclasses import replace
from json import loads
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox
from shiboken6 import delete

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.project.interpretation_calculation_controller import InterpretationCalculationController
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.services.report_passport import load_report_passport, passport_sidecar_path, verify_report_output_artifacts
from geoworkbench.ui.interpretation_presentation_selection_dialog import (
    PresentationLegacyAlignmentDialog, PresentationPointChannelsDialog, PresentationSelectionDialog,
)
from geoworkbench.ui.interpretation_report_workspace import InterpretationReportWorkspace
from test_interpretation_presentation_chart_selection import _context
from test_interpretation_presentation_pptx_static_slides import _NS, _slide


@pytest.fixture
def pptx_workspace(qapp):
    session, _, _, _ = _context("pptx")
    workspace = InterpretationReportWorkspace(
        InterpretationCalculationController(session, depth_interval=DepthInterval(1010., 1090.)),
        language=AppLanguage.EN,
    )
    workspace.threshold.setValue(3.0)
    workspace.refresh()
    try:
        yield workspace, session
    finally:
        workspace.close()
        delete(workspace)


def _select(dialog, key=None):
    assert dialog.windowTitle() == "PowerPoint (.pptx)"
    assert dialog.intervals.objectName() == "pptx-candidate-selection"
    items = [dialog.intervals.item(i) for i in range(dialog.intervals.count())]
    assert all(item.checkState() == Qt.CheckState.Unchecked for item in items)
    if key is not None:
        item, = [item for item in items if item.data(Qt.ItemDataRole.UserRole) == key]
        item.setCheckState(Qt.CheckState.Checked)
    return QDialog.DialogCode.Accepted


@pytest.mark.parametrize("language", tuple(AppLanguage))
@pytest.mark.parametrize("selected", (False, True))
def test_pptx_button_exports_actual_selected_cards(pptx_workspace, tmp_path, monkeypatch, language, selected):
    from geoworkbench.services import report_passport

    monkeypatch.setattr(report_passport.mimetypes, "guess_type", lambda _name: (None, None))
    workspace, _ = pptx_workspace
    workspace.set_language(language)
    original = workspace.report
    path = tmp_path / "presentation.pptx"
    errors = []
    monkeypatch.setattr(InterpretationReportWorkspace, "_show_export_error", lambda _self, error: errors.append(error))
    monkeypatch.setattr(PresentationSelectionDialog, "exec", lambda dlg: _select(dlg, "candidate:0" if selected else None))

    def save(_parent, _title, default_path, file_filter):
        assert default_path.endswith("-interpretation_presentation.pptx")
        assert file_filter == "PowerPoint (*.pptx)"
        # The typed extension is normalized independently of the PDF button.
        return str(path.with_suffix(".pdf")), file_filter

    monkeypatch.setattr(QFileDialog, "getSaveFileName", save)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    workspace.presentation_pptx_button.click()
    assert not errors and workspace.report is original
    assert not workspace.findChildren(PresentationSelectionDialog)
    assert workspace.presentation_pptx_button.isEnabled() and workspace.presentation_pdf_button.isEnabled()
    payload = load_report_passport(passport_sidecar_path(path))
    verify_report_output_artifacts(payload, tmp_path)
    assert payload["render"]["output_format"] == "pptx"
    assert payload["artifacts"][0]["media_type"] == (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    )
    assert payload["language"] == language.value
    assert loads(dict(payload["render"]["options"])["selected_object_ids"]) == (["candidate:0"] if selected else [])
    with ZipFile(path) as archive:
        root = ET.fromstring(archive.read("ppt/presentation.xml"))
        assert len(root.findall("p:sldIdLst/p:sldId", _NS)) == (3 if selected else 2)
        overview = _slide(archive, 2)
        if selected:
            assert overview["row:candidate:0"][1] == "slide3.xml"
            back = _slide(archive, 3)["return"]
            assert back[0] == [{AppLanguage.EN: "Back to overview", AppLanguage.RU: "К обзору",
                                AppLanguage.KK: "Шолуға"}[language]]
            assert back[1] == "slide2.xml"
        else:
            assert "empty" in overview


@pytest.mark.parametrize("action", ("cancel", "change", "save_cancel", "change_save"))
def test_cancel_and_stale_selection_do_not_publish(pptx_workspace, tmp_path, monkeypatch, action):
    workspace, _ = pptx_workspace
    errors, saves = [], []
    target = tmp_path / "cancel.pptx"
    monkeypatch.setattr(InterpretationReportWorkspace, "_show_export_error", lambda _self, error: errors.append(error))

    def select(dialog):
        _select(dialog, "candidate:0")
        if action == "change":
            workspace.threshold.setValue(3.5)
        return QDialog.DialogCode.Rejected if action == "cancel" else QDialog.DialogCode.Accepted

    def save(*_args):
        saves.append(True)
        if action == "change_save":
            workspace.threshold.setValue(3.5)
        return "" if action == "save_cancel" else str(target), "PowerPoint (*.pptx)"

    monkeypatch.setattr(PresentationSelectionDialog, "exec", select)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", save)
    workspace.presentation_pptx_button.click()
    assert saves == ([True] if action in ("save_cancel", "change_save") else [])
    assert bool(errors) == (action in ("change", "change_save"))
    assert not list(tmp_path.iterdir())
    assert not workspace.findChildren(PresentationSelectionDialog)


@pytest.mark.parametrize("decision", ("accept", "cancel", "change_save"))
def test_authored_axis_requires_review_for_pptx(pptx_workspace, tmp_path, monkeypatch, decision):
    workspace, session = pptx_workspace
    path = tmp_path / "author.pptx"
    errors, reviews, saves = [], [], []
    monkeypatch.setattr(InterpretationReportWorkspace, "_show_export_error", lambda _self, error: errors.append(error))
    monkeypatch.setattr(PresentationSelectionDialog, "exec", lambda dialog: _select(dialog, "manual:0"))

    def review(dialog):
        reviews.append(True)
        assert "1039.5" in dialog.details.toPlainText() and "Check DST" in dialog.details.toPlainText()
        return QDialog.DialogCode.Rejected if decision == "cancel" else QDialog.DialogCode.Accepted

    def save(*_args):
        saves.append(True)
        if decision == "change_save":
            leader = next(iter(session.current_well.interpretations.values()))
            leader.intervals[0].top_depth -= 0.5
        return str(path), "PowerPoint (*.pptx)"

    monkeypatch.setattr(PresentationLegacyAlignmentDialog, "exec", review)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", save)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    workspace.presentation_pptx_button.click()
    assert reviews == [True]
    assert saves == ([] if decision == "cancel" else [True])
    assert not workspace.findChildren(PresentationLegacyAlignmentDialog)
    if decision == "accept":
        assert not errors
        with ZipFile(path) as archive:
            assert _slide(archive, 2)["row:manual:0"][1] == "slide3.xml"
            card = " ".join(_slide(archive, 3)["card-text"][0])
            assert "+Confirmed" in card and "Check DST" in card and "1039.5" in card
        options = dict(load_report_passport(passport_sidecar_path(path))["render"]["options"])
        assert loads(options["selected_object_ids"]) == ["manual:0"]
        assert loads(options["legacy_axis_alignment"])["rows"][0]["object_id"] == "manual:0"
    else:
        assert bool(errors) == (decision == "change_save")
        assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("decision", ("accept", "cancel", "source_change", "save_change"))
def test_point_channel_selection_and_freshness_for_pptx(qapp, tmp_path, monkeypatch, decision):
    from geoworkbench.domain.report_annotations import (
        ReportAnnotationAnchor, ReportAnnotationKind, ReportAnnotationRecord, report_annotation_scope_id,
    )
    from geoworkbench.domain.report_composition import InterpretationReportComposition
    from test_interpretation_presentation_points import _context as point_context

    session, dataset = point_context(depths=(100., 101., 102., 110.))
    scope = report_annotation_scope_id("well", "data", "composition")
    point = ReportAnnotationRecord("point", scope, ReportAnnotationKind.CALLOUT,
                                   ReportAnnotationAnchor.DEPTH, text="Zero gas point", depth=101.)
    composition = InterpretationReportComposition(composition_id="composition", annotations=(point,))
    session.report_compositions[dataset.dataset_id] = composition
    workspace = InterpretationReportWorkspace(InterpretationCalculationController(session),
                                             language=AppLanguage.EN)
    workspace.refresh()
    path = tmp_path / "point.pptx"
    errors, reviews, saves = [], [], []
    monkeypatch.setattr(InterpretationReportWorkspace, "_show_export_error", lambda _self, error: errors.append(error))
    monkeypatch.setattr(PresentationSelectionDialog, "exec", lambda dialog: _select(dialog, "annotation:point"))

    def channels(dialog):
        item, = [dialog.curves.item(i) for i in range(dialog.curves.count())
                 if dialog.curves.item(i).data(Qt.ItemDataRole.UserRole) == "TG"]
        assert item.checkState() == Qt.CheckState.Unchecked
        item.setCheckState(Qt.CheckState.Checked)
        if decision == "source_change":
            dataset.curves["TG"].values[1] = 99.
        return QDialog.DialogCode.Rejected if decision == "cancel" else QDialog.DialogCode.Accepted

    def review(dialog):
        reviews.append(True)
        assert "TG: 0.0 %" in dialog.details.toPlainText()
        return QDialog.DialogCode.Accepted

    def save(*_args):
        saves.append(True)
        if decision == "save_change":
            session.report_compositions[dataset.dataset_id] = replace(composition, annotations=(replace(point, depth=102.),))
        return str(path), "PowerPoint (*.pptx)"

    monkeypatch.setattr(PresentationPointChannelsDialog, "exec", channels)
    monkeypatch.setattr(PresentationLegacyAlignmentDialog, "exec", review)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", save)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    try:
        workspace.presentation_pptx_button.click()
        assert not workspace.findChildren(PresentationPointChannelsDialog)
        if decision == "accept":
            assert not errors and reviews == saves == [True]
            with ZipFile(path) as archive:
                assert "TG: 0.0 %" in " ".join(_slide(archive, 3)["card-text"][0])
            opts = dict(load_report_passport(passport_sidecar_path(path))["render"]["options"])
            request, = loads(opts["point_measurement_requests"])
            assert request["curve_keys"] == ["TG"] and request["actual_depth"] == 101.
        else:
            assert not list(tmp_path.iterdir())
            assert bool(errors) == (decision != "cancel")
            assert saves == reviews == ([True] if decision == "save_change" else [])
    finally:
        workspace.close()
        delete(workspace)


@pytest.mark.parametrize("format_name", ("pptx", "pdf"))
def test_no_overwrite_consent_for_late_appearing_same_format_report(pptx_workspace, tmp_path, monkeypatch, format_name):
    workspace, _ = pptx_workspace
    path = tmp_path / f"late.{format_name}"
    button = workspace.presentation_pptx_button if format_name == "pptx" else workspace.presentation_pdf_button
    errors = []
    monkeypatch.setattr(InterpretationReportWorkspace, "_show_export_error", lambda _self, error: errors.append(error))

    def choose_object(dialog):
        dialog.intervals.item(0).setCheckState(Qt.CheckState.Checked)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(PresentationSelectionDialog, "exec", choose_object)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(path), ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    button.click()
    sidecar = passport_sidecar_path(path)
    before = path.read_bytes(), sidecar.read_bytes()
    # Simulate a genuine pair arriving at the chosen path immediately after
    # the save flow observes no existing destination. Consent remains false.
    path.unlink()
    sidecar.unlink()
    create = InterpretationReportWorkspace._choose_signed_target

    def target_selector(self, *args, **kwargs):
        selected = create(self, *args, **kwargs)
        assert selected is not None and selected[0] == path and not selected[1].existing_paths
        path.write_bytes(before[0])
        sidecar.write_bytes(before[1])
        return selected

    monkeypatch.setattr(InterpretationReportWorkspace, "_choose_signed_target", target_selector)
    button.click()
    assert len(errors) == 1 and isinstance(errors[0], FileExistsError)
    assert (path.read_bytes(), sidecar.read_bytes()) == before
    verify_report_output_artifacts(load_report_passport(sidecar), tmp_path)


def test_explicit_pptx_overwrite_consent(pptx_workspace, tmp_path, monkeypatch):
    workspace, _ = pptx_workspace
    path = tmp_path / "existing.pptx"
    selected = ["candidate:0"]
    errors, confirm = [], []
    monkeypatch.setattr(InterpretationReportWorkspace, "_show_export_error", lambda _self, error: errors.append(error))
    monkeypatch.setattr(PresentationSelectionDialog, "exec", lambda dlg: _select(dlg, selected[0]))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(path), "PowerPoint (*.pptx)"))
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    workspace.presentation_pptx_button.click()
    sidecar = passport_sidecar_path(path)
    before = path.read_bytes(), sidecar.read_bytes()
    selected[0] = "candidate:1"
    workspace.presentation_pptx_button.click()
    assert not errors and (path.read_bytes(), sidecar.read_bytes()) == before

    def question(_parent, _title, text, *_):
        if text == Localizer.create(AppLanguage.EN).text(
            "export.overwrite_files_question", names=f"{path.name}\n{sidecar.name}"
        ):
            confirm.append(True)
            return QMessageBox.StandardButton.Yes
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "question", question)
    workspace.presentation_pptx_button.click()
    payload = load_report_passport(sidecar)
    assert not errors and confirm == [True]
    assert loads(dict(payload["render"]["options"])["selected_object_ids"]) == ["candidate:1"]
    verify_report_output_artifacts(payload, tmp_path)


@pytest.mark.parametrize("language", tuple(AppLanguage))
@pytest.mark.parametrize("size", ((900, 430), (1600, 900)))
def test_pptx_action_visible_and_bounded(qapp, pptx_workspace, language, size):
    workspace, _ = pptx_workspace
    workspace.set_language(language)
    workspace.resize(*size)
    workspace.show()
    workspace.preview_toggle.setChecked(True)
    qapp.processEvents()
    button = workspace.presentation_pptx_button
    assert button.isVisible() and button.isEnabled()
    assert button.accessibleName()
    assert "PowerPoint" in button.toolTip()
    assert workspace.rect().contains(QRect(button.mapTo(workspace, QPoint()), button.size()))
    assert workspace.export_footer.isAncestorOf(button)
    assert workspace.presentation_pdf_button.isVisible()
    assert not QRect(button.mapTo(workspace, QPoint()), button.size()).intersects(QRect(
        workspace.presentation_pdf_button.mapTo(workspace, QPoint()), workspace.presentation_pdf_button.size(),
    ))
    workspace.report_mode.setCurrentIndex(workspace.report_mode.findData("opus_text"))
    assert not button.isEnabled()


def test_output_language_is_independent_of_application_language(pptx_workspace, tmp_path, monkeypatch):
    workspace, _ = pptx_workspace
    workspace.set_language(AppLanguage.RU)
    index = workspace.report_output_language.findData(AppLanguage.KK)
    assert index >= 0
    workspace.report_output_language.setCurrentIndex(index)
    path = tmp_path / "kazakh.pptx"
    errors = []
    monkeypatch.setattr(InterpretationReportWorkspace, "_show_export_error", lambda _self, error: errors.append(error))
    monkeypatch.setattr(PresentationSelectionDialog, "exec", lambda dlg: _select(dlg, "candidate:0"))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(path), "PowerPoint (*.pptx)"))
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    workspace.presentation_pptx_button.click()
    assert not errors
    assert load_report_passport(passport_sidecar_path(path))["language"] == "kk"
    with ZipFile(path) as archive:
        assert _slide(archive, 3)["return"][0] == ["Шолуға"]


def test_pptx_action_disabled_during_export_or_nonstandard_modes(pptx_workspace):
    workspace, _ = pptx_workspace
    button = workspace.presentation_pptx_button
    assert button.isEnabled()
    with workspace._report_export_progress("Test"):
        assert not button.isEnabled()
        assert not workspace.presentation_pdf_button.isEnabled()
    assert button.isEnabled()
    for mode in ("opus_text", "mixture_text", "mixture_chart"):
        index = workspace.report_mode.findData(mode)
        assert index >= 0
        workspace.report_mode.setCurrentIndex(index)
        assert not button.isEnabled()
