"""Operator's explicit geological evidence approval -> signed PDF and Passport.

Native Qt/Report Passport cases run in separate subprocesses (#544).
"""

from __future__ import annotations

import faulthandler
import json
from pathlib import Path
import re
from types import SimpleNamespace

import fitz
import numpy as np
import pytest
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QComboBox, QDialog, QMessageBox, QPushButton

from geoworkbench.domain.models import LithologyInterval
from geoworkbench.services.interpretation_gis_interval_evidence_html import gis_interval_evidence_table
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.services.report_passport import passport_sidecar_path
from geoworkbench.ui import interpretation_report_workspace_final as final
from geoworkbench.ui.gis_geology_evidence_dialog import GisGeologyEvidenceDialog
from test_interpretation_geology_evidence_operator_ui import (
    _owned_geology_workspaces as _owned_geology_workspaces,
)
from test_gas_interval_gis_review_ui import _with_inserted_gis
from test_gis_interval_compare_ui import _wait_review
from test_interpretation_geology_evidence_operator_ui import _workspace
from test_interpretation_method_comparison_ui_pdf_handoff import (
    _choose_and_capture,
    _prepare_dialogs,
)


@pytest.fixture(autouse=True)
def _bounded_native_qt():
    faulthandler.dump_traceback_later(45, exit=True)
    try:
        yield
    finally:
        faulthandler.cancel_dump_traceback_later()


@pytest.fixture(autouse=True)
def _no_unexpected_modal_message(monkeypatch: pytest.MonkeyPatch):
    def unexpected(_parent, title, message, *args, **kwargs):
        del args, kwargs
        pytest.fail(f"Unexpected modal dialog {title!r}: {message}")
    for method in ("information", "warning", "critical", "question"):
        monkeypatch.setattr(QMessageBox, method, unexpected)


def _open_geology(workspace, qapp):
    workspace.geology_evidence_button.click()
    qapp.processEvents()
    dialog = workspace._geology_evidence_dialog
    assert dialog is not None
    select = dialog.findChild(QComboBox, "interpretation-geology-evidence-select")
    approve = dialog.findChild(QPushButton, "interpretation-geology-include-in-pdf")
    assert select is not None and approve is not None
    assert workspace._geology_pdf_evidence == ()
    return select, approve


def _approve(workspace, qapp, index=0):
    select, approve = _open_geology(workspace, qapp)
    select.setCurrentIndex(index)
    qapp.processEvents()
    approve.click()
    qapp.processEvents()
    chosen = workspace._geology_pdf_evidence
    assert len(chosen) == 1
    assert workspace._geology_pdf_source_key is not None
    return select, chosen[0]


@pytest.mark.parametrize(
    ("language", "heading"),
    (
        (AppLanguage.RU, "Фактическое пересечение газового интервала"),
        (AppLanguage.KK, "Газ аралығы мен геологиялық деректердің нақты"),
        (AppLanguage.EN, "Measured gas interval and geological evidence"),
    ),
)
def test_confirmed_observation_reaches_real_signed_pdf(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    language: AppLanguage, heading: str,
) -> None:
    workspace, session = _workspace(monkeypatch, language)
    _prepare_dialogs(monkeypatch, workspace)
    target = tmp_path / "operator-selected.pdf"
    _choose_and_capture(monkeypatch, workspace, target)
    _, selected = _approve(workspace, qapp)

    assert selected.well_id == session.current_well_id
    assert selected.gas_top == 1002.0
    assert selected.gas_bottom == 1010.0
    workspace._export_pdf()
    assert target.read_bytes().startswith(b"%PDF")
    with fitz.open(target) as pdf:
        text = re.sub(r"\s+", " ", " ".join(page.get_text() for page in pdf))
    assert heading in text
    assert "sample-in" in text
    sidecar = json.loads(passport_sidecar_path(target).read_text(encoding="utf-8"))
    assert dict(sidecar["render"]["options"])["measured_geology_intervals"] == "1"
    assert workspace._geology_pdf_evidence == (selected,)
    workspace.close()


def test_viewing_without_approval_keeps_original_export_kwargs(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, _ = _workspace(monkeypatch)
    _prepare_dialogs(monkeypatch, workspace)
    target = tmp_path / "not-selected.pdf"
    _choose_and_capture(monkeypatch, workspace, target)
    _open_geology(workspace, qapp)
    calls = []

    def capture(_session, _report, file_path, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(primary_path=file_path)

    monkeypatch.setattr(final, "export_hydrocarbon_interpretation_pdf_with_passport", capture)
    workspace._export_pdf()
    assert len(calls) == 1
    assert "geology_evidence" not in calls[0]
    assert "method_comparisons" not in calls[0]
    workspace.close()


def test_switching_candidate_requires_new_approval(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, _ = _workspace(monkeypatch)
    _prepare_dialogs(monkeypatch, workspace)
    target = tmp_path / "unselected.pdf"
    _choose_and_capture(monkeypatch, workspace, target)
    selector, chosen = _approve(workspace, qapp)
    selector.setCurrentIndex(1)
    qapp.processEvents()
    assert workspace._geology_pdf_evidence == ()
    calls = []

    def capture(_session, _report, file_path, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(primary_path=file_path)

    monkeypatch.setattr(final, "export_hydrocarbon_interpretation_pdf_with_passport", capture)
    workspace._export_pdf()
    assert len(calls) == 1
    assert "geology_evidence" not in calls[0]
    assert chosen.gas_top != workspace.report.candidates[1].top_depth
    workspace.close()


def test_changed_geology_during_identity_dialog_blocks_pdf_before_writer(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, session = _workspace(monkeypatch)
    _prepare_dialogs(monkeypatch, workspace)
    target = tmp_path / "stale-geology.pdf"
    _choose_and_capture(monkeypatch, workspace, target)
    _approve(workspace, qapp)
    identity_picker = workspace._select_report_identity

    def edited_identity(report):
        session.current_well.cuttings[0].description = "Edited after approval"
        return identity_picker(report)

    monkeypatch.setattr(workspace, "_select_report_identity", edited_identity)
    errors = []
    monkeypatch.setattr(workspace, "_show_export_error", errors.append)
    workspace._export_pdf()
    assert len(errors) == 1
    assert "geology changed" in str(errors[0])
    assert not target.exists()
    assert not passport_sidecar_path(target).exists()
    assert workspace._geology_pdf_evidence == ()
    workspace.close()


def test_queued_threshold_invalidation_blocks_approved_pdf(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, _ = _workspace(monkeypatch)
    _prepare_dialogs(monkeypatch, workspace)
    target = tmp_path / "queued-threshold.pdf"
    _choose_and_capture(monkeypatch, workspace, target)
    _approve(workspace, qapp)
    errors = []
    monkeypatch.setattr(workspace, "_show_export_error", errors.append)
    QTimer.singleShot(
        0, lambda: workspace.threshold.setValue(workspace.threshold.value() + 0.5),
    )
    workspace._export_pdf()
    assert len(errors) == 1
    assert not target.exists()
    assert not passport_sidecar_path(target).exists()
    assert workspace._geology_pdf_evidence == ()
    workspace.close()


def test_report_refresh_revokes_pdf_approval(qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace, _ = _workspace(monkeypatch)
    _approve(workspace, qapp)
    workspace.refresh()
    assert workspace._geology_pdf_evidence == ()
    assert workspace._geology_pdf_source_key is None
    assert workspace._geology_evidence_dialog is None
    workspace.close()


def _confirm_pdf_field(workspace, qapp, field=("calcimetry", "calcite_percent")):
    _open_geology(workspace, qapp)
    dialog = workspace._geology_evidence_dialog
    assert dialog is not None
    field_choice = dialog.findChild(
        QComboBox, "interpretation-geology-measured-field-preview",
    )
    confirm = dialog.findChild(
        QPushButton, "interpretation-geology-confirm-field-pdf",
    )
    assert field_choice is not None and confirm is not None
    assert not confirm.isEnabled()
    field_index = next(
        index for index in range(field_choice.count())
        if field_choice.itemData(index) == field
    )
    field_choice.setCurrentIndex(field_index)
    qapp.processEvents()
    assert confirm.isEnabled()
    confirm.click()
    qapp.processEvents()
    assert workspace._geology_pdf_field_selection is not None
    assert workspace._geology_pdf_evidence == ()
    return field_choice, confirm


def test_explicit_measured_field_reaches_signed_pdf_and_passport(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, session = _workspace(monkeypatch)
    sample = session.current_well.cuttings[0]
    sample.calcite_percent = 0.0
    sample.dolomite_percent = None
    before = repr(session.current_well)
    _prepare_dialogs(monkeypatch, workspace)
    target = tmp_path / "source-bound-operator.pdf"
    _choose_and_capture(monkeypatch, workspace, target)
    _, confirm = _confirm_pdf_field(workspace, qapp)
    assert "signed PDF" in confirm.text()
    assert workspace._geology_html_field_selection is None
    assert workspace._geology_word_evidence == ()
    assert workspace._geology_excel_evidence == ()
    assert workspace._geology_print_evidence == ()

    workspace._export_pdf()
    assert target.read_bytes().startswith(b"%PDF")
    with fitz.open(target) as pdf:
        text = re.sub(r"\s+", " ", " ".join(page.get_text() for page in pdf))
    assert "Coverage by measured field (MD)" in text
    assert "Calcite" in text
    assert "62.5%" in text
    assert "1002.00" in text and "1010.00" in text
    sidecar = json.loads(passport_sidecar_path(target).read_text(encoding="utf-8"))
    options = dict(sidecar["render"]["options"])
    assert options["measured_geology_intervals"] == "1"
    assert options["measured_geology_fields"] == "calcimetry:calcite_percent"
    assert repr(session.current_well) == before
    workspace.close()


@pytest.mark.parametrize("change", ("field", "candidate", "threshold"))
def test_changed_operator_field_approval_is_revoked_before_pdf(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str,
) -> None:
    workspace, _ = _workspace(monkeypatch)
    _prepare_dialogs(monkeypatch, workspace)
    target = tmp_path / "revoked-field.pdf"
    _choose_and_capture(monkeypatch, workspace, target)
    fields, _ = _confirm_pdf_field(workspace, qapp)
    if change == "field":
        index = next(
            index for index in range(fields.count())
            if fields.itemData(index) == ("calcimetry", "dolomite_percent")
        )
        fields.setCurrentIndex(index)
    elif change == "candidate":
        selector = workspace._geology_evidence_dialog.findChild(
            QComboBox, "interpretation-geology-evidence-select",
        )
        assert selector is not None
        selector.setCurrentIndex(1)
    else:
        workspace.threshold.setValue(workspace.threshold.value() + 0.5)
    qapp.processEvents()
    assert workspace._geology_pdf_field_selection is None
    calls = []

    def capture(_session, _report, file_path, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(primary_path=file_path)

    monkeypatch.setattr(final, "export_hydrocarbon_interpretation_pdf_with_passport", capture)
    workspace._export_pdf()
    assert len(calls) == 1
    assert "geology_field_selection" not in calls[0]
    assert "geology_source_key" not in calls[0]
    workspace.close()


def test_edited_source_during_identity_dialog_blocks_confirmed_field_pdf(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, session = _workspace(monkeypatch)
    _prepare_dialogs(monkeypatch, workspace)
    target = tmp_path / "stale-field.pdf"
    _choose_and_capture(monkeypatch, workspace, target)
    _confirm_pdf_field(workspace, qapp)
    original_picker = workspace._select_report_identity

    def mutate(report):
        session.current_well.cuttings[0].description = "Edited after field approval"
        return original_picker(report)

    monkeypatch.setattr(workspace, "_select_report_identity", mutate)
    errors = []
    monkeypatch.setattr(workspace, "_show_export_error", errors.append)
    workspace._export_pdf()
    assert len(errors) == 1
    assert "measured fields changed" in str(errors[0])
    assert not target.exists()
    assert not passport_sidecar_path(target).exists()
    assert workspace._geology_pdf_field_selection is None
    workspace.close()


def test_html_field_confirmation_does_not_enable_signed_pdf_fields(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, _ = _workspace(monkeypatch)
    _prepare_dialogs(monkeypatch, workspace)
    target = tmp_path / "html-only.pdf"
    _choose_and_capture(monkeypatch, workspace, target)
    _open_geology(workspace, qapp)
    dialog = workspace._geology_evidence_dialog
    fields = dialog.findChild(QComboBox, "interpretation-geology-measured-field-preview")
    html_confirm = dialog.findChild(QPushButton, "interpretation-geology-confirm-field-html")
    assert fields is not None and html_confirm is not None
    index = next(
        index for index in range(fields.count())
        if fields.itemData(index) == ("calcimetry", "calcite_percent")
    )
    fields.setCurrentIndex(index)
    qapp.processEvents()
    html_confirm.click()
    assert workspace._geology_html_field_selection is not None
    assert workspace._geology_pdf_field_selection is None
    calls = []

    def capture(_session, _report, file_path, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(primary_path=file_path)

    monkeypatch.setattr(final, "export_hydrocarbon_interpretation_pdf_with_passport", capture)
    workspace._export_pdf()
    assert len(calls) == 1
    assert "geology_field_selection" not in calls[0]
    workspace.close()


def _prepare_combined_pdf(qapp, monkeypatch, tmp_path, language, approval):
    workspace, session, receiver, dataset = _with_inserted_gis(monkeypatch, tmp_path, language)
    session.current_well.lithology = [LithologyInterval("pdf-lith", 100.0, 102.0, "limestone")]
    key = next(key for key, curve in dataset.curves.items() if curve.metadata.original_mnemonic == "GR")
    target = tmp_path / "combined.pdf"
    _prepare_dialogs(monkeypatch, workspace)
    _choose_and_capture(monkeypatch, workspace, target)

    def inspect(preview):
        assert not preview.confirm_pdf_button.isEnabled()
        item = next(preview.curves.item(i) for i in range(preview.curves.count())
                    if preview.curves.item(i).data(Qt.ItemDataRole.UserRole) == key)
        item.setCheckState(Qt.CheckState.Checked)
        preview.review.click()
        _wait_review(qapp, preview)
        if approval == "cancel":
            return QDialog.DialogCode.Rejected
        button = {
            "pdf": preview.confirm_pdf_button,
            "word": preview.confirm_word_button,
            "html": preview.confirm_html_button,
        }[approval]
        assert button.isEnabled()
        button.click()
        return preview.result()

    monkeypatch.setattr(GisGeologyEvidenceDialog, "exec", inspect)
    workspace.geology_evidence_button.click()
    workspace._geology_evidence_dialog.findChild(
        QPushButton, "interpretation-geology-combined-gis",
    ).click()
    return workspace, session, receiver, dataset, key, target


@pytest.mark.parametrize("language", tuple(AppLanguage))
@pytest.mark.parametrize("approval", ("pdf", "word", "html", "cancel"))
def test_combined_observations_reach_real_signed_pdf_only_with_pdf_approval(
    qapp, monkeypatch, tmp_path, language, approval,
):
    workspace, session, receiver, dataset, key, target = _prepare_combined_pdf(
        qapp, monkeypatch, tmp_path, language, approval,
    )
    try:
        selected = workspace._gis_pdf_selection
        assert (selected is not None) == (approval == "pdf")
        assert (workspace._gis_word_selection is not None) == (approval == "word")
        assert workspace._geology_pdf_evidence == ()
        assert workspace._geology_excel_evidence == ()
        assert workspace._geology_print_evidence == ()
        before = dataset.curves[key].values.copy()
        workspace._export_pdf()
        assert target.read_bytes().startswith(b"%PDF")
        with fitz.open(target) as document:
            text = re.sub(r"\s+", " ", " ".join(page.get_text() for page in document))
        sidecar = json.loads(passport_sidecar_path(target).read_text(encoding="utf-8"))
        options = dict(sidecar["render"]["options"])
        if selected is not None:
            projection = gis_interval_evidence_table(selected.evidence, language)
            assert projection.title in text and projection.notice in text
            assert "pdf-lith" in text
            assert projection.rows[0][0] in text
            assert projection.rows[0][8] in text and projection.rows[0][9] in text
            assert options["confirmed_gis_curves"] == "1"
            assert options["measured_geology_intervals"] == "1"
        else:
            assert "confirmed_gis_curves" not in options
            assert "pdf-lith" not in text
        assert receiver.curves == {} and session.current_dataset is dataset
        np.testing.assert_array_equal(dataset.curves[key].values, before)
    finally:
        workspace.close()


@pytest.mark.parametrize("change", ("curve", "gas", "geology", "candidate"))
def test_changed_pdf_gis_approval_preserves_existing_pdf_and_passport(
    qapp, monkeypatch, tmp_path, change,
):
    workspace, session, _, dataset, key, target = _prepare_combined_pdf(
        qapp, monkeypatch, tmp_path, AppLanguage.EN, "pdf",
    )
    try:
        assert workspace._gis_pdf_selection is not None
        target.write_bytes(b"%PDF-existing approved report")
        sidecar = passport_sidecar_path(target)
        sidecar.write_bytes(b'{"existing": "approved passport"}')
        original = workspace._select_report_identity

        def mutate(report):
            if change == "curve":
                dataset.curves[key].values[1] = 1.5
            elif change == "gas":
                dataset.curves["c1"].values[0] = 99.0
            elif change == "geology":
                session.current_well.lithology = [LithologyInterval("changed", 100.0, 102.0, "sandstone")]
            else:
                workspace._geology_evidence_dialog.findChild(
                    QComboBox, "interpretation-geology-evidence-select",
                ).setCurrentIndex(1)
            return original(report)

        monkeypatch.setattr(workspace, "_select_report_identity", mutate)
        errors = []
        monkeypatch.setattr(workspace, "_show_export_error", errors.append)
        confirmations = []
        def confirm(_parent, _title, text, *_):
            assert text == Localizer.create(AppLanguage.EN).text(
                "export.overwrite_files_question", names=f"{target.name}\n{sidecar.name}",
            )
            confirmations.append(text)
            return QMessageBox.StandardButton.Yes
        monkeypatch.setattr(QMessageBox, "question", confirm)
        workspace._export_pdf()
        assert len(confirmations) == 1
        assert len(errors) == 1
        assert target.read_bytes() == b"%PDF-existing approved report"
        assert sidecar.read_bytes() == b'{"existing": "approved passport"}'
        assert workspace._gis_pdf_selection is None
    finally:
        workspace.close()


def test_separate_pdf_geology_approval_replaces_combined_pdf_approval(qapp, monkeypatch, tmp_path):
    workspace, _, _, _, _, _ = _prepare_combined_pdf(
        qapp, monkeypatch, tmp_path, AppLanguage.EN, "pdf",
    )
    try:
        assert workspace._gis_pdf_selection is not None
        workspace._geology_evidence_dialog.findChild(
            QPushButton, "interpretation-geology-include-in-pdf",
        ).click()
        assert workspace._gis_pdf_selection is None
        assert len(workspace._geology_pdf_evidence) == 1
    finally:
        workspace.close()
