"""Explicit calibrated profile UI: original rows, QC and source safety."""

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import QAbstractItemView, QDialog

from geoworkbench.services.gis_reference_calibration import (
    GisProfileRowLimitExceeded, evaluate_gis_reference_profile,
)
from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui import gis_reference_dialog as reference
from geoworkbench.ui.gis_reference_dialog import GisReferenceDialog
from geoworkbench.ui.gis_reference_profile_dialog import GisReferenceProfileDialog
from test_gis_reference_dialog import _dataset, _fill
from test_gis_reference_calibration import _calibration


@pytest.mark.parametrize("language", tuple(AppLanguage))
@pytest.mark.parametrize("density", (False, True))
def test_profile_preview_uses_actual_rows_even_when_scalar_row_is_missing(qapp, monkeypatch, language, density):
    dataset = _dataset(density)
    dataset.active_index.values[1] = 101.12345678901234
    dataset.curves["selected"].values[0] = np.nextafter(dataset.curves["selected"].values[0], np.inf)
    before = dataset.curves["selected"].values.copy()
    axis_before = dataset.active_index.values.copy()
    dialog = GisReferenceDialog(dataset, language=language)
    seen = []

    def inspect(preview):
        profile = preview.profile
        calibration = profile.calibration
        context = preview.context_scroll.widget()
        assert context.text() == "\n".join((
            dialog._t(
                "profile_context", method=calibration.source.method_id,
                curve=calibration.source.curve_key, calibration=calibration.calibration_id,
                top="100", base="102",
            ),
            dialog._t("tool_id") + ": " + calibration.tool_id,
            dialog._t("reviewer") + ": " + calibration.reviewer,
            dialog._t("matrix" if density else "clean") + (": 2.71" if density else ": 25"),
            dialog._t("fluid" if density else "shale") + (": 1" if density else ": 125"),
            dialog._t("evidence") + ": " + calibration.applicability_reference,
        ))
        assert context.textFormat() == Qt.TextFormat.PlainText
        legend = dialog._t("profile_track_legend")
        assert preview.track.accessibleDescription() == legend
        assert preview.track.toolTip() == legend
        assert profile.sample_count == 3
        assert profile.estimated_count == 2 and profile.missing_count == 1
        assert preview.summary.text() == dialog._t(
            "profile_summary", total=3, estimated=2, missing=1, invalid=0, out_of_range=1,
        )
        model = preview.model
        assert model.rowCount() == 3 and model.columnCount() == 5
        assert model.data(model.index(0, 0)) == "1"
        assert model.data(model.index(1, 1)) == str(float(axis_before[1]))
        assert model.data(model.index(1, 1), Qt.ItemDataRole.ToolTipRole) == str(float(axis_before[1]))
        assert model.data(model.index(0, 2)) == str(float(before[0]))
        assert model.data(model.index(0, 2), Qt.ItemDataRole.ToolTipRole) == str(float(before[0]))
        assert model.data(model.index(1, 2)) == "—"
        assert model.data(model.index(1, 2), Qt.ItemDataRole.ToolTipRole) == "—"
        assert preview.table.horizontalScrollMode() == QAbstractItemView.ScrollMode.ScrollPerPixel
        assert model.data(model.index(1, 3)) == "—"
        assert model.data(model.index(1, 3), Qt.ItemDataRole.ToolTipRole) == "—"
        for row in (0, 2):
            estimate = profile.rows[row].estimate
            assert estimate is not None
            tooltip = model.data(model.index(row, 3), Qt.ItemDataRole.ToolTipRole)
            assert float(tooltip) == estimate.value
            assert model.data(model.index(row, 3)) == format(estimate.value, ".12g")
        assert model.data(model.index(1, 4)) == dialog._t("profile_missing_source")
        assert float(model.data(model.index(0, 3))) == pytest.approx(
            (2.71 - 2.42) / 1.71 if density else 0.4,
        )
        assert model.data(model.index(2, 4)) == dialog._t(
            "outside_physical_range" if density else "outside_reference_range",
        )
        qc_keys = ("valid", "profile_missing_source",
                   "outside_physical_range" if density else "outside_reference_range")
        for index, key in enumerate(qc_keys):
            status = dialog._t(key)
            issue = profile.rows[index].issue
            doc = QTextDocument()
            doc.setHtml(model.data(model.index(index, 4), Qt.ItemDataRole.ToolTipRole))
            assert doc.toPlainText() == (status + "\n" + issue if issue else status)
        assert not model.flags(model.index(0, 0)) & Qt.ItemFlag.ItemIsEditable
        assert model.headerData(2, Qt.Orientation.Horizontal) == dialog._t(
            "profile_source", unit="g/cm3" if density else "API",
        )
        seen.append(True)
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(GisReferenceProfileDialog, "exec", inspect)
    try:
        _fill(dialog, density)
        dialog.row.setValue(2)
        dialog.calculate_profile.click()
        assert seen == [True]
        assert dialog.sample is None and not dialog.save_parameters.isEnabled()
        np.testing.assert_array_equal(dataset.curves["selected"].values, before)
        np.testing.assert_array_equal(dataset.active_index.values, axis_before)
    finally:
        dialog.close()


@pytest.mark.parametrize("change", ("curve", "axis", "parameters", "limit"))
def test_unavailable_profile_never_opens_partial_preview(qapp, monkeypatch, change):
    dataset = _dataset()
    dialog = GisReferenceDialog(dataset, language=AppLanguage.EN)
    monkeypatch.setattr(GisReferenceProfileDialog, "exec", lambda *_: pytest.fail("Unexpected preview"))
    try:
        _fill(dialog)
        if change == "curve":
            dataset.curves["selected"].values[:] = np.nan
        elif change == "axis":
            dataset.active_index.values[:] = [100, 100, 102]
        elif change == "parameters":
            dialog.parameters[1].setText("20")
        else:
            monkeypatch.setattr(reference, "MAX_PROFILE_PREVIEW_ROWS", 2)
        dialog.calculate_profile.click()
        expected = dialog._t("profile_limit", limit=2) if change == "limit" else dialog._t("profile_invalid")
        assert dialog.profile_status.text() == expected
        assert dialog.sample is None
    finally:
        dialog.close()


def test_modal_source_change_revokes_existing_sample(qapp, monkeypatch):
    dataset = _dataset()
    dialog = GisReferenceDialog(dataset)
    try:
        _fill(dialog)
        dialog.calculate.click()
        assert dialog.sample is not None

        def inspect(preview):
            assert preview.profile.sample_count == 3
            dataset.curves["selected"].values[0] = 90.0
            return QDialog.DialogCode.Rejected

        monkeypatch.setattr(GisReferenceProfileDialog, "exec", inspect)
        dialog.calculate_profile.click()
        assert dialog.sample is None
        assert not dialog.save_parameters.isEnabled()
        assert dialog.profile_status.text() == dialog._t("profile_invalid")
        assert not dialog.result_label.text()
    finally:
        dialog.close()


def test_profile_does_not_replace_valid_scalar_sample(qapp, monkeypatch):
    dialog = GisReferenceDialog(_dataset())
    monkeypatch.setattr(GisReferenceProfileDialog, "exec", lambda *_: QDialog.DialogCode.Rejected)
    try:
        _fill(dialog)
        dialog.calculate.click()
        sample, result = dialog.sample, dialog.result_label.text()
        assert sample is not None
        dialog.calculate_profile.click()
        assert dialog.sample is sample and dialog.save_parameters.isEnabled()
        assert dialog.result_label.text() == result
    finally:
        dialog.close()


@pytest.mark.parametrize("descending", (False, True))
def test_row_budget_rejects_full_interval_without_truncation(descending):
    dataset = _dataset()
    if descending:
        dataset.active_index.values[:] = [102, 101, 100]
    calibration = _calibration(dataset)
    with pytest.raises(GisProfileRowLimitExceeded):
        evaluate_gis_reference_profile(dataset, calibration, md_top_m=100, md_base_m=102, max_rows=2)
    full = evaluate_gis_reference_profile(dataset, calibration, md_top_m=100, md_base_m=102, max_rows=3)
    assert full.sample_count == 3


@pytest.mark.parametrize("limit", (0, -1, True, 2.0))
def test_invalid_row_budget_is_rejected(limit):
    dataset = _dataset()
    with pytest.raises(ValueError, match="row budget"):
        evaluate_gis_reference_profile(dataset, _calibration(dataset), md_top_m=100, md_base_m=102, max_rows=limit)


def test_profile_failure_keeps_scalar_result_and_original_unit_alias(qapp, monkeypatch):
    from geoworkbench.services.semantic_channels import SemanticChannelDictionary
    from dataclasses import replace

    dataset = _dataset()
    curve = dataset.curves["selected"]
    curve.metadata = replace(
        curve.metadata, unit="gapi", semantic=SemanticChannelDictionary().resolve("GR", unit="gapi"),
    )
    dialog = GisReferenceDialog(dataset, language=AppLanguage.EN)
    try:
        _fill(dialog)
        dialog.calculate.click()
        sample, scalar_text = dialog.sample, dialog.result_label.text()
        assert sample is not None
        monkeypatch.setattr(reference, "MAX_PROFILE_PREVIEW_ROWS", 2)
        dialog.calculate_profile.click()
        assert dialog.sample is sample and dialog.result_label.text() == scalar_text
        assert dialog.profile_status.text() == dialog._t("profile_limit", limit=2)
        monkeypatch.setattr(reference, "MAX_PROFILE_PREVIEW_ROWS", 3)
        seen = []

        def inspect(preview):
            assert preview.model.headerData(2, Qt.Orientation.Horizontal) == dialog._t(
                "profile_source", unit="gapi",
            )
            seen.append(True)
            return QDialog.DialogCode.Rejected

        monkeypatch.setattr(GisReferenceProfileDialog, "exec", inspect)
        dialog.calculate_profile.click()
        assert seen == [True] and not dialog.profile_status.text()
        assert dialog.sample is sample and dialog.result_label.text() == scalar_text
    finally:
        dialog.close()


@pytest.mark.parametrize("density", (False, True))
def test_long_profile_context_keeps_exact_provenance_and_results_accessible(qapp, monkeypatch, density):
    dataset = _dataset(density)
    # Use two long, valid identifiers at the saved-record schema boundary.
    # QLineEdit intentionally caps calibration IDs at 200 characters.
    from geoworkbench.services.gis_calibration_records import MAX_ID_CHARS

    def bounded_identifier(prefix, suffix):
        return (prefix * MAX_ID_CHARS)[:MAX_ID_CHARS - len(suffix)] + suffix

    curve_key = bounded_identifier("WIDE SOURCE <literal> & FIELD ", "END-OF-SOURCE")
    calibration_id = bounded_identifier("WIDE CALIBRATION <literal> & FIELD ", "END-OF-ID")
    evidence = ("Formation review <literal> & supporting observations. " * 30) + "END-OF-EVIDENCE"
    dataset.curves[curve_key] = dataset.curves.pop("selected")
    before = dataset.curves[curve_key].values.copy()
    depths = dataset.active_index.values.copy()
    dialog = GisReferenceDialog(dataset, language=AppLanguage.EN)
    seen = []

    def inspect(preview):
        preview.resize(preview.minimumSize())
        preview.show()
        try:
            qapp.processEvents()
            scroll = preview.context_scroll
            label = scroll.widget()
            assert preview.profile.calibration.calibration_id == calibration_id
            assert preview.profile.calibration.source.curve_key == curve_key
            assert calibration_id in label.text() and curve_key in label.text()
            assert preview.profile.calibration.applicability_reference == evidence
            assert label.text().endswith(dialog._t("evidence") + ": " + evidence)
            assert label.textFormat() == Qt.TextFormat.PlainText
            assert label.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
            bar = scroll.verticalScrollBar()
            assert scroll.isVisible() and bar.maximum() > 0
            height = label.heightForWidth(label.width())
            assert label.height() >= height
            bar.setValue(bar.maximum())
            assert scroll.viewport().height() + bar.value() >= height
            assert preview.table.isVisible() and preview.track.isVisible()
            assert preview.table.viewport().height() >= preview.table.rowHeight(0)
            assert preview.model.rowCount() == 3
            assert float(preview.model.data(preview.model.index(0, 3))) == pytest.approx(
                (2.71 - 2.42) / 1.71 if density else 0.4,
            )
            assert preview.model.data(preview.model.index(1, 3)) == "—"
            preview.table.setCurrentIndex(preview.model.index(2, 3))
            assert preview.track.selected_row == 2
            seen.append(True)
            return QDialog.DialogCode.Rejected
        finally:
            preview.close()

    monkeypatch.setattr(GisReferenceProfileDialog, "exec", inspect)
    try:
        _fill(dialog, density)
        field = dialog.fields["calibration_id"]
        assert field.maxLength() == MAX_ID_CHARS
        assert len(calibration_id) == len(curve_key) == MAX_ID_CHARS
        field.setText(calibration_id)
        assert field.text() == calibration_id
        dialog.fields["evidence"].setText(evidence)
        assert dialog.fields["evidence"].text() == evidence
        assert dialog.channel.currentData() == curve_key
        dialog.calculate_profile.click()
        assert seen == [True]
        assert dialog.sample is None and dialog.tablet_request is None
        np.testing.assert_array_equal(dataset.curves[curve_key].values, before)
        np.testing.assert_array_equal(dataset.active_index.values, depths)
    finally:
        dialog.close()


@pytest.mark.parametrize("density", (False, True))
def test_profile_context_preserves_full_precision_calibration_inputs(qapp, monkeypatch, density):
    dataset = _dataset(density)
    before = dataset.curves["selected"].values.copy()
    depths = dataset.active_index.values.copy()
    dialog = GisReferenceDialog(dataset, language=AppLanguage.EN)
    first, second = (
        (2.7100000000000004, 1.0000000000000002) if density
        else (25.000000000000004, 125.00000000000001)
    )
    seen = []

    def inspect(preview):
        context = preview.context_scroll.widget().text().splitlines()
        assert dialog._t("matrix" if density else "clean") + ": " + str(first) in context
        assert dialog._t("fluid" if density else "shale") + ": " + str(second) in context
        expected = (
            (first - before[0]) / (first - second) if density
            else (before[0] - first) / (second - first)
        )
        row = preview.profile.rows[0]
        assert row.estimate is not None
        assert row.estimate.value == pytest.approx(expected)
        assert preview.profile.rows[1].estimate is None
        seen.append(True)
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(GisReferenceProfileDialog, "exec", inspect)
    try:
        _fill(dialog, density)
        for field, value in zip(dialog.parameters, (first, second), strict=True):
            field.setText(str(value))
        dialog.calculate_profile.click()
        assert seen == [True]
        assert dialog.sample is None and dialog.tablet_request is None
        np.testing.assert_array_equal(dataset.curves["selected"].values, before)
        np.testing.assert_array_equal(dataset.active_index.values, depths)
    finally:
        dialog.close()


def test_profile_qc_tooltip_renders_literal_diagnostic_text(qapp):
    from geoworkbench.ui.gis_profile_qc import profile_qc_tooltip

    status = "QC <valid> & status"
    issue = 'Raw <img src="file:///untrusted"> & notes\nSecond line'
    doc = QTextDocument()
    doc.setHtml(profile_qc_tooltip(status, issue))
    assert doc.toPlainText() == status + "\n" + issue
    doc.setHtml(profile_qc_tooltip(status, None))
    assert doc.toPlainText() == status
