from copy import deepcopy
from dataclasses import replace

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import QAbstractItemView, QDialog, QFileDialog, QMessageBox, QScrollArea

from geoworkbench.domain.models import (
    CalculationState, CurveData, CurveMetadata, Dataset, DatasetKind, DepthDomain,
)
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.services.gis_calibration_records import export_gis_calibration_record
from geoworkbench.services.semantic_channels import SemanticChannelDictionary
from geoworkbench.ui.gis_reference_dialog import GisReferenceDialog
from geoworkbench.ui.gis_input_inventory_dialog import GisInputInventoryDialog


def _dataset(density=False):
    name, unit = ("RHOB", "g/cm3") if density else ("GR", "API")
    binding = SemanticChannelDictionary().resolve(name, unit=unit)
    curve = CurveData(CurveMetadata(
        "curve-1", name, binding.canonical_mnemonic, unit, "Source",
        "original-run", "source:las", binding,
    ), np.array([2.42, np.nan, 2.9] if density else [65.0, np.nan, 145.0]))
    return Dataset("gis-1", "GIS", DatasetKind.GIS, DepthDomain.MD,
                   np.array([100.0, 101.0, 102.0]), curves={"selected": curve})


def _fill(dialog, density=False):
    dialog.method.setCurrentIndex(2 if density else 1)
    dialog.channel.setCurrentIndex(1)
    for key, value in dict(calibration_id="cal-1", tool_id="tool-1", reviewer="Expert",
                           evidence="Synthetic evidence only", top="100", base="102").items():
        dialog.fields[key].setText(value)
    for field, value in zip(dialog.parameters, ("2,71", "1,0") if density else ("25", "125")):
        field.setText(value)


def _draft(dialog):
    return (
        dialog.method.currentData(), dialog.channel.currentData(), dialog.row.value(),
        {key: field.text() for key, field in dialog.fields.items()},
        tuple(field.text() for field in dialog.parameters),
    )


def _saved_parameters(dataset, path):
    dialog = GisReferenceDialog(dataset)
    try:
        _fill(dialog)
        dialog.calculate.click()
        assert dialog.sample is not None
        export_gis_calibration_record(dataset, dialog.sample.calibration, path)
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("density", [False, True])
def test_interval_review_counts_samples_without_calibration_or_mutation(qapp, language, density):
    dataset = _dataset(density)
    before = dataset.curves["selected"].values.copy()
    dialog = GisReferenceDialog(dataset, language=language)
    try:
        _fill(dialog, density)
        dialog.review_interval.click()
        assert dialog.interval_review_label.text() == (
            dialog._t("interval_summary", total=3, finite=2, missing=1) + "\n"
            + dialog._t("interval_observed_depths", shallowest="100", deepest="102") + "\n"
            + dialog._t("interval_value_bounds", minimum="2.42" if density else "65",
                        maximum="2.9" if density else "145", unit="g/cm3" if density else "API") + "\n"
            + dialog._t("interval_missing_depths", shown=1, total=1, depths="101")
        )
        assert dialog.sample is None
        np.testing.assert_array_equal(dataset.curves["selected"].values, before)
        dialog.fields["top"].setText("100.5")
        assert not dialog.interval_review_label.text()
        dialog.review_interval.click()
        assert dialog.interval_review_label.text() == (
            dialog._t("interval_summary", total=2, finite=1, missing=1) + "\n"
            + dialog._t("interval_observed_depths", shallowest="102", deepest="102") + "\n"
            + dialog._t("interval_value_bounds", minimum="2.9" if density else "145",
                        maximum="2.9" if density else "145", unit="g/cm3" if density else "API") + "\n"
            + dialog._t("interval_missing_depths", shown=1, total=1, depths="101")
        )
        dialog.fields["base"].setText("invalid")
        dialog.review_interval.click()
        assert dialog.interval_review_label.text() == dialog._t("interval_invalid")
        dialog.channel.setCurrentIndex(0)
        assert not dialog.interval_review_label.text()
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_interval_review_hides_depth_range_when_no_values(qapp, language):
    dialog = GisReferenceDialog(_dataset(), language=language)
    try:
        _fill(dialog)
        dialog.fields["top"].setText("100.5")
        dialog.fields["base"].setText("101.5")
        dialog.review_interval.click()
        assert dialog.interval_review_label.text() == (
            dialog._t("interval_summary", total=1, finite=0, missing=1) + "\n"
            + dialog._t("interval_missing_depths", shown=1, total=1, depths="101")
        )
    finally:
        dialog.close()


def test_interval_review_shows_observed_bounds_for_descending_partial_coverage(qapp):
    dataset = _dataset()
    dataset.active_index.values = np.array([102.0, 101.0, 100.0])
    dialog = GisReferenceDialog(dataset)
    try:
        _fill(dialog)
        dialog.fields["top"].setText("99")
        dialog.fields["base"].setText("105")
        dialog.review_interval.click()
        assert dialog._t("interval_observed_depths", shallowest="100", deepest="102") in (
            dialog.interval_review_label.text()
        )
    finally:
        dialog.close()


@pytest.mark.parametrize("review_button", ["review_interval", "review_source_interval"])
def test_interval_review_preserves_measured_value_bounds(qapp, review_button):
    dataset = _dataset()
    depths = [102.0, 101.0, 100.0]
    minimum, maximum = "65.000000002", "65.000000004"
    values = [float(maximum), np.nan, float(minimum)]
    dataset.active_index.values[:] = depths
    dataset.curves["selected"].values[:] = values
    dialog = GisReferenceDialog(dataset, language=AppLanguage.EN)
    try:
        if review_button == "review_interval":
            _fill(dialog)
        else:
            dialog.channel.setCurrentIndex(dialog.channel.findData("selected"))
            dialog.fields["top"].setText("100")
            dialog.fields["base"].setText("102")
        review = getattr(dialog, review_button)
        review.click()

        lines = dialog.interval_review_label.text().splitlines()
        assert dialog._t("interval_summary", total=3, finite=2, missing=1) in lines
        assert dialog._t("interval_observed_depths", shallowest="100", deepest="102") in lines
        assert dialog._t("interval_missing_depths", shown=1, total=1, depths="101") in lines
        assert dialog._t("interval_value_bounds", minimum=minimum, maximum=maximum, unit="API") in lines

        dialog.fields["top"].setText("101.5")
        review.click()
        assert dialog._t("interval_value_bounds", minimum=maximum, maximum=maximum, unit="API") in (
            dialog.interval_review_label.text().splitlines()
        )
        assert dialog.sample is None and not dialog.save_parameters.isEnabled()
        np.testing.assert_array_equal(dataset.active_index.values, depths)
        np.testing.assert_array_equal(dataset.curves["selected"].values, values)
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("density", [False, True])
def test_saved_parameters_reopen_matching_source_without_activating_calibration(
    qapp, monkeypatch, tmp_path, language, density,
):
    dataset = _dataset(density)
    original = dataset.curves["selected"].values.copy()
    original_depths = dataset.active_index.values.copy()
    path = tmp_path / "parameters.json"
    dialog = GisReferenceDialog(dataset, language=language)
    reopened = None
    try:
        assert not dialog.save_parameters.isEnabled()
        _fill(dialog, density)
        dialog.calculate.click()
        sample = dialog.sample
        assert sample is not None and dialog.save_parameters.isEnabled()
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(path), "JSON"))
        dialog.save_parameters.click()
        assert path.is_file()
        assert dialog.record_status.text() == dialog._t("parameters_saved")
        assert dialog.sample is sample

        source = deepcopy(dataset)
        reopened = GisReferenceDialog(source, language=language)
        # The record carries parameters, not an implicitly selected sample or computed result.
        reopened.row.setValue(3)
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), "JSON"))
        reopened.open_parameters.click()
        assert reopened.method.currentData() == sample.calibration.source.method_id
        assert reopened.channel.currentData() == "selected"
        assert reopened.row.value() == 3
        assert reopened.sample is None and not reopened.save_parameters.isEnabled()
        assert not reopened.result_label.text()
        assert reopened.record_status.text() == reopened._t("parameters_loaded")
        assert reopened.record_status.textFormat() is Qt.TextFormat.PlainText
        for key in ("calibration_id", "tool_id", "reviewer", "evidence"):
            assert reopened.fields[key].text() == dialog.fields[key].text()
        assert tuple(reopened._number(field) for field in reopened.parameters) == (
            (2.71, 1.0) if density else (25.0, 125.0)
        )
        reopened.calculate.click()
        assert reopened.sample is not None and reopened.sample is not sample
        assert reopened.sample.sample_index == 2
        assert reopened.save_parameters.isEnabled()
        assert not reopened.record_status.text()
        np.testing.assert_array_equal(dataset.curves["selected"].values, original)
        np.testing.assert_array_equal(source.curves["selected"].values, original)
        np.testing.assert_array_equal(dataset.active_index.values, original_depths)
        np.testing.assert_array_equal(source.active_index.values, original_depths)
    finally:
        dialog.close()
        if reopened is not None:
            reopened.close()


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("failure", ["invalid", "foreign", "changed_during_dialog"])
def test_open_parameters_rejects_record_without_partial_draft_changes(
    qapp, monkeypatch, tmp_path, language, failure,
):
    dataset = _dataset()
    path = tmp_path / "parameters.json"
    _saved_parameters(dataset, path)
    if failure == "invalid":
        path.write_text('{"internal": "do not display this"}', encoding="utf-8")
    elif failure == "foreign":
        dataset.dataset_id = "different-dataset"
    dialog = GisReferenceDialog(dataset, language=language)
    try:
        _fill(dialog)
        dialog.fields["reviewer"].setText("Keep this draft")
        before = _draft(dialog)

        def choose(*args):
            if failure == "changed_during_dialog":
                dataset.curves["selected"].values[0] = 99.0
            return str(path), "JSON"

        monkeypatch.setattr(QFileDialog, "getOpenFileName", choose)
        dialog.open_parameters.click()
        assert _draft(dialog) == before
        assert dialog.sample is None and not dialog.save_parameters.isEnabled()
        assert dialog.record_status.text() == dialog._t("parameters_invalid")
        assert str(path) not in dialog.record_status.text()
        assert "do not display this" not in dialog.record_status.text()
        assert dataset.curves["selected"].values[0] == (
            99.0 if failure == "changed_during_dialog" else 65.0
        )
    finally:
        dialog.close()


@pytest.mark.parametrize("when", ["before_dialog", "during_dialog", "draft_during_dialog"])
def test_save_parameters_rechecks_current_sample_after_modal_selection(
    qapp, monkeypatch, tmp_path, when,
):
    dataset = _dataset()
    path = tmp_path / "parameters.json"
    dialog = GisReferenceDialog(dataset)
    seen = []
    try:
        _fill(dialog)
        dialog.calculate.click()
        assert dialog.sample is not None
        if when == "before_dialog":
            dataset.curves["selected"].values[0] = 90.0

        def choose(*args):
            seen.append(True)
            if when == "during_dialog":
                dataset.curves["selected"].values[0] = 90.0
            else:
                dialog.fields["reviewer"].setText("Changed while choosing a file")
            return str(path), "JSON"

        monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
        dialog.save_parameters.click()
        assert seen == ([] if when == "before_dialog" else [True])
        assert not path.exists()
        assert dialog.sample is None and not dialog.save_parameters.isEnabled()
        assert dialog.record_status.text() != dialog._t("parameters_saved")
    finally:
        dialog.close()


@pytest.mark.parametrize("action", ["save", "open"])
def test_cancel_parameter_file_dialog_preserves_current_draft(qapp, monkeypatch, action):
    dialog = GisReferenceDialog(_dataset())
    try:
        _fill(dialog)
        dialog.calculate.click()
        sample, before, result = dialog.sample, _draft(dialog), dialog.result_label.text()
        method = "getSaveFileName" if action == "save" else "getOpenFileName"
        monkeypatch.setattr(QFileDialog, method, lambda *args: ("", ""))
        button = dialog.save_parameters if action == "save" else dialog.open_parameters
        button.click()
        assert _draft(dialog) == before
        assert dialog.sample is sample and dialog.save_parameters.isEnabled()
        assert dialog.result_label.text() == result
    finally:
        dialog.close()


@pytest.mark.parametrize("change", ["parameter", "identity", "channel", "method", "row", "source"])
def test_loaded_parameter_match_status_is_invalidated_by_edits_or_source_review(
    qapp, monkeypatch, tmp_path, change,
):
    dataset = _dataset()
    path = tmp_path / "parameters.json"
    _saved_parameters(dataset, path)
    dialog = GisReferenceDialog(dataset)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), "JSON"))
    try:
        dialog.open_parameters.click()
        assert dialog.record_status.text() == dialog._t("parameters_loaded")
        if change == "parameter":
            dialog.parameters[0].setText("30")
        elif change == "identity":
            dialog.fields["reviewer"].setText("Another reviewer")
        elif change == "channel":
            dialog.channel.setCurrentIndex(0)
        elif change == "method":
            dialog.method.setCurrentIndex(2)
        elif change == "row":
            dialog.row.setValue(3)
        else:
            dataset.curves["selected"].values[0] = 90.0
            dialog.review_source.click()
        assert not dialog.record_status.text()
        assert dialog.sample is None and not dialog.save_parameters.isEnabled()
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_parameter_save_failure_has_no_success_or_internal_details(
    qapp, monkeypatch, tmp_path, language,
):
    dialog = GisReferenceDialog(_dataset(), language=language)
    try:
        _fill(dialog)
        dialog.calculate.click()
        sample = dialog.sample
        path = tmp_path / "parameters.json"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(path), "JSON"))

        def fail(*args, **kwargs):
            raise OSError("internal path and diagnostic details")

        monkeypatch.setattr(
            "geoworkbench.ui.gis_reference_dialog.export_gis_calibration_record", fail,
        )
        dialog.save_parameters.click()
        assert dialog.sample is sample and dialog.save_parameters.isEnabled()
        assert not path.exists()
        assert dialog.record_status.text() == dialog._t("parameters_save_failed")
        assert "internal path" not in dialog.record_status.text()
    finally:
        dialog.close()


@pytest.mark.parametrize("review_before_calculation", [False, True])
def test_loaded_parameters_recheck_source_before_explicit_calculation(
    qapp, monkeypatch, tmp_path, review_before_calculation,
):
    dataset = _dataset()
    path = tmp_path / "parameters.json"
    _saved_parameters(dataset, path)
    dialog = GisReferenceDialog(dataset)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), "JSON"))
    try:
        dialog.open_parameters.click()
        before = _draft(dialog)
        version = dataset.curves["selected"].version
        dataset.curves["selected"].values[0] = 90.0
        if review_before_calculation:
            dialog.review_source.click()
        dialog.calculate.click()
        assert dialog.sample is None and not dialog.save_parameters.isEnabled()
        assert dialog.record_status.text() == dialog._t("parameters_invalid")
        assert _draft(dialog) == before
        assert dataset.curves["selected"].version == version
        assert dataset.curves["selected"].values[0] == 90.0
    finally:
        dialog.close()


def test_loaded_parameters_allow_other_valid_row_after_source_review(qapp, monkeypatch, tmp_path):
    dataset = _dataset()
    path = tmp_path / "parameters.json"
    _saved_parameters(dataset, path)
    dialog = GisReferenceDialog(dataset)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), "JSON"))
    try:
        dialog.open_parameters.click()
        dialog.row.setValue(3)
        dialog.review_source.click()
        dialog.calculate.click()
        assert dialog.sample is not None and dialog.sample.sample_index == 2
        assert dialog.sample.source_value == 145.0
        assert dialog.save_parameters.isEnabled()
    finally:
        dialog.close()


@pytest.mark.parametrize("confirm", [False, True])
def test_save_parameters_confirms_existing_file_after_appending_json(
    qapp, monkeypatch, tmp_path, confirm,
):
    dialog = GisReferenceDialog(_dataset())
    path = tmp_path / "parameters.json"
    path.write_bytes(b"existing output")
    prompts = []
    try:
        _fill(dialog)
        dialog.calculate.click()
        sample, draft = dialog.sample, _draft(dialog)
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName", lambda *args: (str(path.with_suffix("")), "JSON"),
        )

        def question(*args):
            prompts.append(args)
            return QMessageBox.StandardButton.Yes if confirm else QMessageBox.StandardButton.No

        monkeypatch.setattr(QMessageBox, "question", question)
        dialog.save_parameters.click()
        assert len(prompts) == 1
        assert prompts[0][-1] is QMessageBox.StandardButton.No
        assert dialog.sample is sample and _draft(dialog) == draft
        if confirm:
            assert path.read_bytes() != b"existing output"
            assert dialog.record_status.text() == dialog._t("parameters_saved")
        else:
            assert path.read_bytes() == b"existing output"
            assert not dialog.record_status.text()
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_source_review_refreshes_row_range_without_substituting_removed_row(qapp, language):
    dataset = _dataset()
    curve = dataset.curves["selected"]
    dialog = GisReferenceDialog(dataset, language=language)
    try:
        _fill(dialog)
        fields = {key: field.text() for key, field in dialog.fields.items()}
        assert dialog.row.maximum() == 3
        dataset.active_index.values = np.array([100., 101., 102., 103.])
        curve.values = np.array([65., np.nan, 145., 150.])
        dialog.review_source.click()
        assert dialog.row.maximum() == 4 and dialog.row.value() == 1
        dialog.row.setValue(4)
        dialog.review_source.click()
        assert dialog.source_sample_label.text() == dialog._t(
            "source_sample", row=4, md="103", value="150", unit="API",
        )
        dataset.active_index.values = np.array([100., 101.])
        curve.values = np.array([65., 70.])
        dialog.review_source.click()
        assert dialog.row.value() == 4
        assert dialog.source_sample_label.text() == dialog._t("sample_unavailable")
        assert dialog.sample is None and not dialog.result_label.text()
        assert {key: field.text() for key, field in dialog.fields.items()} == fields
        np.testing.assert_array_equal(curve.values, [65., 70.])
        dialog.row.setValue(2)
        dialog.review_source.click()
        assert dialog.row.maximum() == 2
        assert dialog.source_sample_label.text() == dialog._t(
            "source_sample", row=2, md="101", value="70", unit="API",
        )
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("descending", [False, True])
def test_source_sample_preview_preserves_exact_row_and_missing_values(qapp, language, descending):
    dataset = _dataset()
    if descending:
        dataset.active_index.values = np.array([102.0, 101.0, 100.0])
    curve = dataset.curves["selected"]
    before = curve.values.copy()
    depths = dataset.active_index.values.copy()
    dialog = GisReferenceDialog(dataset, language=language)
    try:
        dialog.method.setCurrentIndex(1)
        dialog.channel.setCurrentIndex(1)
        dialog.review_source.click()
        assert dialog.source_sample_label.text() == dialog._t(
            "source_sample", row=1, md="102" if descending else "100", value="65", unit="API",
        )
        assert dialog.source_sample_label.textFormat() is Qt.TextFormat.PlainText
        assert dialog.sample is None and not dialog.result_label.text()
        assert all(not field.text() for field in dialog.fields.values())
        dialog.row.setValue(2)
        assert not dialog.source_sample_label.text()
        dialog.review_source.click()
        assert dialog.source_sample_label.text() == dialog._t("sample_unavailable")
        dialog.row.setValue(3)
        dialog.review_source.click()
        assert dialog.source_sample_label.text() == dialog._t(
            "source_sample", row=3, md="100" if descending else "102", value="145", unit="API",
        )
        dialog.channel.setCurrentIndex(0)
        assert not dialog.source_sample_label.text()
        np.testing.assert_array_equal(curve.values, before)
        np.testing.assert_array_equal(dataset.active_index.values, depths)
    finally:
        dialog.close()


@pytest.mark.parametrize("change", ["shrink", "inf", "axis", "stale", "removed"])
def test_sample_preview_rechecks_changed_source_and_never_retains_old_value(qapp, change):
    dataset = _dataset()
    curve = dataset.curves["selected"]
    dialog = GisReferenceDialog(dataset)
    try:
        dialog.method.setCurrentIndex(1)
        dialog.channel.setCurrentIndex(1)
        dialog.row.setValue(3)
        dialog.review_source.click()
        assert "145" in dialog.source_sample_label.text()
        if change == "shrink":
            dataset.active_index.values = np.array([100.0])
            curve.values = np.array([65.0])
        elif change == "inf":
            curve.values[2] = np.inf
        elif change == "axis":
            dataset.active_index.unit = "ft"
        elif change == "stale":
            curve.state = CalculationState.STALE
        else:
            dataset.curves.clear()
        dialog.review_source.click()
        assert "145" not in dialog.source_sample_label.text()
        assert dialog.sample is None
        if change in {"shrink", "inf"}:
            assert dialog.source_sample_label.text() == dialog._t("sample_unavailable")
        else:
            assert not dialog.source_sample_label.text()
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("failure,issue", [
    ("unit", "petro_reference.issue.method_unit_mismatch"),
    ("family", "petro_reference.issue.method_family_mismatch"),
    ("missing", "petro_reference.issue.curve_not_found"),
    ("identity", "gis_inventory.issue.missing_curve_id"),
    ("axis", "gis_inventory.issue.unverified_metre_md_alignment"),
    ("stale", "gis_inventory.issue.curve_not_current"),
])
def test_source_review_explains_blockers_without_calibration(qapp, language, failure, issue):
    dataset = _dataset()
    curve = dataset.curves["selected"]
    values = curve.values.copy()
    dialog = GisReferenceDialog(dataset, language=language)
    dialog.method.setCurrentIndex(1)
    dialog.channel.setCurrentIndex(1)
    if failure == "unit":
        binding = SemanticChannelDictionary().resolve("GR", unit="uR/h")
        curve.metadata = replace(curve.metadata, unit="uR/h", semantic=binding)
    elif failure == "family":
        dialog.method.setCurrentIndex(2)
    elif failure == "missing":
        dataset.curves.clear()
    elif failure == "identity":
        curve.metadata = replace(curve.metadata, curve_id="")
    elif failure == "axis":
        dataset.active_index.unit = "ft"
    else:
        curve.state = CalculationState.STALE
    metadata = curve.metadata
    try:
        dialog.review_source.click()
        text = dialog.source_review_label.text()
        assert dialog.localizer.text(issue) in text
        assert "gis_inventory." not in text and "petro_reference." not in text
        assert dialog.source_review_label.textFormat() is Qt.TextFormat.PlainText
        assert dialog.sample is None and not dialog.result_label.text()
        assert all(not field.text() for field in dialog.fields.values())
        assert curve.metadata is metadata
        np.testing.assert_array_equal(curve.values, values)
        np.testing.assert_array_equal(dataset.active_index.values, [100, 101, 102])
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_source_review_refreshes_live_state_and_clears_on_selection_change(qapp, language):
    dataset = _dataset()
    dialog = GisReferenceDialog(dataset, language=language)
    try:
        dialog.review_source.click()
        assert dialog.source_review_label.text() == dialog._t("selection_required")
        _fill(dialog)
        dialog.review_source.click()
        assert dialog.source_review_label.text() == dialog._t("source_ready")
        assert dialog.sample is None
        dataset.curves["selected"].state = CalculationState.STALE
        dialog.calculate.click()
        assert dialog.sample is None
        assert dialog.localizer.text("gis_inventory.issue.curve_not_current") in (
            dialog.source_review_label.text()
        )
        assert dialog.result_label.text() == dialog._t("invalid")
        dataset.curves["selected"].state = CalculationState.CURRENT
        dialog.review_source.click()
        assert dialog.source_review_label.text() == dialog._t("source_ready")
        assert not dialog.result_label.text()
        dialog.method.setCurrentIndex(2)
        assert not dialog.source_review_label.text()
        dialog.review_source.click()
        dialog.channel.setCurrentIndex(0)
        assert not dialog.source_review_label.text()
        assert dialog.fields["calibration_id"].text() == "cal-1"
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("density,expected", [(False, 0.4), (True, (2.71-2.42)/1.71)])
def test_operator_evaluates_actual_row_in_three_languages(qapp, language, density, expected):
    dataset = _dataset(density)
    before = dataset.curves["selected"].values.copy()
    dialog = GisReferenceDialog(dataset, language=language)
    assert dialog.method.currentData() is None and dialog.channel.currentData() is None
    assert all(not field.text() for field in (*dialog.fields.values(), *dialog.parameters))
    _fill(dialog, density)
    dialog.calculate.click()
    assert dialog.sample.estimate.value == pytest.approx(expected)
    assert dialog.sample.md_m == 100 and dialog.sample.sample_index == 0
    assert dialog.sample.calibration.reviewer == "Expert"
    assert "cal-1" in dialog.result_label.text()
    assert dialog.result_label.textFormat() is Qt.TextFormat.PlainText
    assert dialog._t("valid") in dialog.result_label.text()
    dialog.row.setValue(3)
    assert dialog.sample is None and not dialog.result_label.text()
    dialog.calculate.click()
    assert not dialog.sample.estimate.usable_as_fraction
    dialog.fields["reviewer"].setText("Changed")
    assert dialog.sample is None and not dialog.result_label.text()
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    np.testing.assert_array_equal(dataset.curves["selected"].values, before)
    np.testing.assert_array_equal(dataset.active_index.values, [100, 101, 102])
    dialog.close()


def test_operator_calibration_distinguishes_close_sample_depths(qapp):
    dataset = _dataset()
    depths = np.array([100.0000002, 100.0000003, 100.0000004])
    values = np.array([65.0, np.nan, 95.0])
    dataset.active_index.values[:] = depths
    dataset.curves["selected"].values[:] = values
    dialog = GisReferenceDialog(dataset, language=AppLanguage.EN)
    try:
        _fill(dialog)
        dialog.fields["top"].setText("100.0000002")
        dialog.fields["base"].setText("100.0000004")
        labels = []
        expected_labels = []
        for row, depth, value, estimate in (
            (1, "100.0000002", "65", "0.4"),
            (3, "100.0000004", "95", "0.7"),
        ):
            dialog.row.setValue(row)
            dialog.review_source.click()
            assert dialog.sample is None
            dialog.calculate.click()
            sample = dialog.sample
            assert sample is not None and sample.sample_index == row - 1
            assert sample.md_m == float(depth)
            assert sample.source_value == float(value)
            assert sample.estimate.value == pytest.approx(float(estimate))
            labels.append(dialog.result_label.text())
            expected_labels.append(dialog._t(
                "result", md=depth, value=value, unit="API", estimate=estimate,
                quality=dialog._t("valid"), calibration="cal-1",
            ))

        assert labels == expected_labels
        np.testing.assert_array_equal(dataset.active_index.values, depths)
        np.testing.assert_array_equal(dataset.curves["selected"].values, values)
    finally:
        dialog.close()


@pytest.mark.parametrize("language", tuple(AppLanguage))
def test_source_preview_and_result_preserve_distinct_measured_values(qapp, language):
    dataset = _dataset()
    values = [65.000000002, np.nan, 65.000000004]
    dataset.curves["selected"].values[:] = values
    dialog = GisReferenceDialog(dataset, language=language)
    try:
        _fill(dialog)
        rendered = []
        expected = []
        tooltips = []
        calibration_id = "cal-1 <b>field</b> &amp; <img src=missing.png>"
        dialog.fields["calibration_id"].setText(calibration_id)
        for row, depth, value in ((1, "100", "65.000000002"), (3, "102", "65.000000004")):
            dialog.row.setValue(row)
            dialog.review_source.click()
            preview = dialog.source_sample_label.text()
            assert dialog.sample is None

            dialog.calculate.click()
            sample = dialog.sample
            assert sample is not None and sample.sample_index == row - 1
            assert sample.md_m == float(depth)
            assert sample.source_value == float(value)
            estimate = (float(value) - 25.0) / 100.0
            assert sample.estimate.value == estimate
            tooltip = dialog.result_label.toolTip()
            document = QTextDocument()
            document.setHtml(tooltip)
            assert document.toPlainText() == dialog._t(
                "result", md=depth, value=value, unit="API", estimate=str(estimate),
                quality=dialog._t("valid"), calibration=calibration_id,
            )
            assert "<img" not in tooltip and "<b>" not in tooltip
            assert sample.calibration.calibration_id == calibration_id
            tooltips.append(document.toPlainText())
            rendered.append((preview, dialog.result_label.text()))
            expected.append((
                dialog._t("source_sample", row=row, md=depth, value=value, unit="API"),
                dialog._t(
                    "result", md=depth, value=value, unit="API", estimate="0.4",
                    quality=dialog._t("valid"), calibration=calibration_id,
                ),
            ))

        assert rendered == expected
        assert tooltips[0] != tooltips[1]
        dialog.row.setValue(2)
        assert not dialog.result_label.toolTip()
        dialog.review_source.click()
        assert dialog.source_sample_label.text() == dialog._t("sample_unavailable")
        assert dialog.sample is None and not dialog.result_label.text()
        dialog.calculate.click()
        assert dialog.result_label.text() == dialog._t("invalid")
        assert not dialog.result_label.toolTip()
        np.testing.assert_array_equal(dataset.active_index.values, [100, 101, 102])
        np.testing.assert_array_equal(dataset.curves["selected"].values, values)
    finally:
        dialog.close()


def test_operator_can_read_the_result_at_minimum_window_size(qapp):
    dataset = _dataset()
    depth = 100.0000002
    dataset.active_index.values[0] = depth
    dialog = GisReferenceDialog(dataset, language=AppLanguage.EN)
    try:
        dialog.resize(dialog.minimumSize())
        dialog.show()
        _fill(dialog)
        dialog.fields["top"].setText(str(depth))
        calibration_id = "Field calibration reference " * 6
        dialog.fields["calibration_id"].setText(calibration_id.strip())
        dialog.calculate.click()
        qapp.processEvents()

        assert dialog.sample is not None
        label = dialog.result_label
        assert str(depth) in label.text()
        assert calibration_id.strip() in label.text()
        scroll = dialog.findChild(QScrollArea, "gis-reference-result-scroll")
        assert scroll is not None and scroll.widget() is label and scroll.isVisible()
        height = label.heightForWidth(label.width())
        assert label.height() >= height
        bar = scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
        assert scroll.viewport().height() + bar.value() >= height

        dialog.row.setValue(3)
        assert not label.text() and scroll.isHidden()
        assert bar.value() == 0
    finally:
        dialog.close()


@pytest.mark.parametrize("failure", ["missing", "nan", "scope", "stale", "unit", "selection"])
def test_invalid_inputs_are_blocked_without_exposing_internal_errors(qapp, failure):
    dataset = _dataset()
    dialog = GisReferenceDialog(dataset)
    _fill(dialog)
    if failure == "missing":
        dialog.fields["evidence"].clear()
    elif failure == "nan":
        dialog.row.setValue(2)
    elif failure == "scope":
        dialog.fields["base"].setText("100")
        dialog.row.setValue(3)
    elif failure == "stale":
        dataset.curves["selected"].state = CalculationState.STALE
    elif failure == "unit":
        curve = dataset.curves["selected"]
        curve.metadata = replace(curve.metadata, unit="vendor-unit")
    else:
        dialog.channel.setCurrentIndex(0)
    dialog.calculate.click()
    assert dialog.sample is None
    assert dialog.result_label.text() == dialog._t(
        "selection_required" if failure == "selection" else "invalid",
    )
    dialog.close()


def test_method_change_clears_parameters_and_previous_result(qapp):
    dialog = GisReferenceDialog(_dataset())
    _fill(dialog)
    dialog.calculate.click()
    assert dialog.sample is not None
    dialog.method.setCurrentIndex(2)
    assert all(not field.text() for field in dialog.parameters)
    assert dialog.sample is None and not dialog.result_label.text()
    assert dialog.parameter_labels[0].text() == dialog._t("matrix")
    dialog.close()


@pytest.mark.parametrize("axis", [np.array(100.0), None])
def test_invalid_scalar_axis_is_reported_without_dialog_crash(qapp, axis):
    dataset = _dataset()
    dataset.active_index.values = axis
    dialog = GisReferenceDialog(dataset)
    _fill(dialog)
    dialog.calculate.click()
    assert dialog.sample is None and dialog.result_label.text() == dialog._t("invalid")
    dialog.close()


def test_real_mainwindow_menu_localizes_and_opens_read_only_dialog(qapp, monkeypatch):
    from geoworkbench.ui.main_window import MainWindow

    window = MainWindow()
    dataset = _dataset()
    window.session.add_dataset(dataset)
    window.session.dirty = False
    observed = []

    def run(dialog):
        assert dialog.dataset is dataset
        _fill(dialog)
        dialog.calculate.click()
        observed.append(dialog.sample)
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(GisReferenceDialog, "exec", run)
    for language in AppLanguage:
        window.change_language(language)
        assert window.gis_reference_action.text() == Localizer.create(language).text(
            "petro_reference.action",
        )
        window.gis_reference_action.trigger()
    assert len(observed) == 3 and all(sample is not None for sample in observed)
    assert not window.session.dirty
    messages = []
    monkeypatch.setattr(QMessageBox, "information", lambda *args: messages.append(args[2]))
    dataset.kind = DatasetKind.GTI
    window.gis_reference_action.trigger()
    assert messages == [window._t("petro_reference.select_gis")]
    assert len(observed) == 3
    window.close()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_source_inventory_shows_descending_md_and_finite_pairs(qapp, language):
    dataset = _dataset()
    dataset.active_index.values = np.array([102.0, 101.0, 100.0])
    depths = dataset.active_index.values.copy()
    values = dataset.curves["selected"].values.copy()
    dialog = GisInputInventoryDialog(dataset, language=language)
    assert dialog.inventory.axis_issues == ()
    assert dialog.table.rowCount() == 1
    assert dialog.table.item(0, 2).text() == "2"
    assert dialog.table.item(0, 3).text() == "100 – 102"
    assert dialog.table.item(0, 4).text() == "original-run"
    assert dialog.table.item(0, 5).text() == dialog._t("ok")
    assert dialog._t("direction_descending") in dialog.axis_label.text()
    assert dialog.table.editTriggers() == QAbstractItemView.EditTrigger.NoEditTriggers
    dialog.close()
    np.testing.assert_array_equal(dataset.active_index.values, depths)
    np.testing.assert_array_equal(dataset.curves["selected"].values, values)


def test_source_inventory_bounds_are_readable_in_compact_window(qapp):
    dataset = _dataset()
    dataset.active_index.values = np.array([100.0000002, 100.0000003, 100.0000004])
    curve = dataset.curves.pop("selected")
    dataset.curves["long_source_key_" * 4] = curve
    dialog = GisInputInventoryDialog(dataset)
    try:
        dialog.resize(dialog.minimumSize())
        dialog.show()
        qapp.processEvents()

        table = dialog.table
        bounds = table.item(0, 3)
        scrollbar = table.horizontalScrollBar()
        viewport = table.viewport().rect()
        bounds_rect = table.visualItemRect(bounds)
        assert bounds_rect.left() > viewport.right()

        scrollbar.setValue(bounds_rect.left())
        assert viewport.contains(table.visualItemRect(bounds).topLeft())
        scrollbar.setValue(bounds_rect.right() - viewport.right())
        assert viewport.contains(table.visualItemRect(bounds).bottomRight())
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_source_inventory_reports_invalid_axis_and_stale_curve(qapp, language):
    dataset = _dataset()
    dataset.active_index.values = np.array([100.0, 100.0, 102.0])
    dataset.curves["selected"].state = CalculationState.STALE
    dialog = GisInputInventoryDialog(dataset, language=language)
    assert "ambiguous_depth_order" in dialog.inventory.axis_issues
    assert dialog._t("direction_unknown") in dialog.axis_label.text()
    assert dialog.table.item(0, 3).text() == "—"
    assert dialog.localizer.text("gis_inventory.issue.ambiguous_depth_order") in (
        dialog.axis_label.text()
    )
    assert dialog.localizer.text("gis_inventory.issue.curve_not_current") in (
        dialog.table.item(0, 5).text()
    )
    dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("curve_id", ["", "  \t"])
def test_inventory_reports_missing_identity_before_reference_calculation(qapp, language, curve_id):
    from geoworkbench.services.gis_reference_input_review import review_gis_reference_input

    dataset = _dataset()
    curve = dataset.curves["selected"]
    curve.metadata = replace(curve.metadata, curve_id=curve_id)
    metadata = curve.metadata
    values = curve.values.copy()
    dialog = GisInputInventoryDialog(dataset, language=language)
    try:
        warning = dialog._t("issue.missing_curve_id")
        assert not warning.startswith("gis_inventory.")
        assert dialog.table.item(0, 5).text() == warning
        assert dialog.inventory.curves[0].curve_id == curve_id
        review = review_gis_reference_input(
            dataset, method_id="igr-linear-1", curve_key="selected",
        )
        assert not review.ready_for_calibration
        assert "missing_curve_id" in review.issues
        assert curve.metadata is metadata
        np.testing.assert_array_equal(curve.values, values)
        np.testing.assert_array_equal(dataset.active_index.values, [100, 101, 102])
    finally:
        dialog.close()


def test_inventory_button_refreshes_source_without_recalculating(qapp, monkeypatch):
    dataset = _dataset()
    dialog = GisReferenceDialog(dataset, language=AppLanguage.EN)
    _fill(dialog)
    dialog.calculate.click()
    sample = dialog.sample
    assert sample is not None
    seen = []

    def inspect(inventory_dialog):
        seen.append((
            inventory_dialog.inventory.curves[0].issues,
            inventory_dialog.localizer.language,
        ))
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(GisInputInventoryDialog, "exec", inspect)
    dialog.inventory_button.click()
    assert dialog.sample is sample
    dataset.curves["selected"].state = CalculationState.STALE
    dialog.inventory_button.click()
    assert seen == [((), AppLanguage.EN), (("curve_not_current",), AppLanguage.EN)]
    assert dialog.sample is None
    assert dialog.result_label.text() == dialog._t("invalid")
    assert dialog.fields["calibration_id"].text() == "cal-1"
    dialog.close()


def test_inventory_button_shows_exact_observed_md_bounds(qapp, monkeypatch):
    dataset = _dataset()
    shallowest = 1500.0000002
    deepest = float(np.nextafter(shallowest, np.inf))
    depths = np.array([1500.0000004, deepest, shallowest, 1500.0000001])
    dataset.active_index.values = depths
    measured = dataset.curves["selected"]
    measured.values = np.array([np.nan, 72.0, 68.0, np.nan])
    dataset.curves["single"] = CurveData(
        replace(measured.metadata, curve_id="curve-2"),
        np.array([np.nan, np.nan, 68.0, np.nan]),
    )
    dataset.curves["missing"] = CurveData(
        replace(measured.metadata, curve_id="curve-3"),
        np.full(4, np.nan),
    )
    before = {key: curve.values.copy() for key, curve in dataset.curves.items()}
    before_depths = depths.copy()
    seen = []

    def inspect(inventory_dialog):
        table = inventory_dialog.table
        seen.extend(
            (table.item(row, 2).text(), table.item(row, 3).text())
            for row in range(table.rowCount())
        )
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(GisInputInventoryDialog, "exec", inspect)
    dialog = GisReferenceDialog(dataset)
    try:
        dialog.inventory_button.click()
        assert [count for count, _ in seen] == ["2", "1", "0"]
        assert tuple(map(float, seen[0][1].split(" – "))) == (shallowest, deepest)
        assert tuple(map(float, seen[1][1].split(" – "))) == (shallowest, shallowest)
        assert seen[2][1] == "—"
        assert dialog.sample is None
        np.testing.assert_array_equal(dataset.active_index.values, before_depths)
        for key, values in before.items():
            np.testing.assert_array_equal(dataset.curves[key].values, values)
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("remove_selected", [False, True])
def test_inventory_adds_new_curves_without_switching_reviewed_source(
    qapp, monkeypatch, language, remove_selected,
):
    dataset = _dataset()
    original = dataset.curves["selected"]
    dialog = GisReferenceDialog(dataset, language=language)
    _fill(dialog)
    dialog.calculate.click()
    existing_sample = dialog.sample
    assert existing_sample is not None
    original_values = original.values.copy()
    new_curve = CurveData(
        replace(original.metadata, curve_id="curve-2"), np.array([70., 80., 90.]),
    )

    def inspect(_dialog):
        dataset.curves["new"] = new_curve
        if remove_selected:
            del dataset.curves["selected"]
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(GisInputInventoryDialog, "exec", inspect)
    try:
        dialog.inventory_button.click()
        assert dialog.channel.currentData() == "selected"
        assert dialog.channel.findData("new") > 0
        if remove_selected:
            assert dialog.sample is None
            assert dialog.result_label.text() == dialog._t("invalid")
        else:
            assert dialog.sample is existing_sample
        dialog.inventory_button.click()
        assert sum(dialog.channel.itemData(i) == "new" for i in range(dialog.channel.count())) == 1
        dialog.channel.setCurrentIndex(dialog.channel.findData("new"))
        assert dialog.sample is None
        dialog.review_source.click()
        assert dialog.source_review_label.text() == dialog._t("source_ready")
        assert dialog.source_sample_label.text() == dialog._t(
            "source_sample", row=1, md="100", value="70", unit="API",
        )
        np.testing.assert_array_equal(original.values, original_values)
        np.testing.assert_array_equal(new_curve.values, [70., 80., 90.])
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_inventory_does_not_select_new_curve_for_operator(qapp, monkeypatch, language):
    dataset = _dataset()
    dialog = GisReferenceDialog(dataset, language=language)

    def inspect(_dialog):
        original = dataset.curves["selected"]
        dataset.curves["new"] = CurveData(
            replace(original.metadata, curve_id="curve-2"), original.values.copy(),
        )
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(GisInputInventoryDialog, "exec", inspect)
    try:
        dialog.inventory_button.click()
        assert dialog.channel.currentData() is None
        assert dialog.channel.findData("new") > 0
        assert dialog.sample is None
        assert dialog.source_review_label.text() == dialog._t("selection_required")
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("calibrated", [False, True])
@pytest.mark.parametrize("unit", ["vendor-unit", None])
def test_inventory_refreshes_unit_label_without_substituting_source(
    qapp, monkeypatch, language, calibrated, unit,
):
    dataset = _dataset()
    curve = dataset.curves["selected"]
    original_values = curve.values.copy()
    dialog = GisReferenceDialog(dataset, language=language)
    _fill(dialog)
    if calibrated:
        dialog.calculate.click()
        assert dialog.sample is not None
    else:
        dialog.review_source.click()
        assert dialog.source_review_label.text() == dialog._t("source_ready")
    fields = {key: field.text() for key, field in dialog.fields.items()}
    parameters = tuple(field.text() for field in dialog.parameters)

    def inspect(_dialog):
        curve.metadata = replace(curve.metadata, unit=unit)
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(GisInputInventoryDialog, "exec", inspect)
    try:
        dialog.inventory_button.click()
        assert dialog.channel.currentData() == "selected"
        assert dialog.channel.currentText() == f"selected [{unit or '?'}]"
        assert dialog.sample is None
        assert not dialog.source_sample_label.text()
        if calibrated:
            assert dialog.result_label.text() == dialog._t("invalid")
        assert {key: field.text() for key, field in dialog.fields.items()} == fields
        assert tuple(field.text() for field in dialog.parameters) == parameters
        np.testing.assert_array_equal(curve.values, original_values)
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_inventory_refreshes_other_unit_without_invalidating_selected_calibration(
    qapp, monkeypatch, language,
):
    dataset = _dataset()
    original = dataset.curves["selected"]
    other = CurveData(replace(original.metadata, curve_id="other"), original.values.copy())
    dataset.curves["other"] = other
    dialog = GisReferenceDialog(dataset, language=language)
    _fill(dialog)
    dialog.calculate.click()
    sample = dialog.sample
    assert sample is not None

    def inspect(_dialog):
        other.metadata = replace(other.metadata, unit="updated-unit")
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(GisInputInventoryDialog, "exec", inspect)
    try:
        dialog.inventory_button.click()
        assert dialog.channel.currentData() == "selected"
        assert dialog.channel.itemText(dialog.channel.findData("other")) == "other [updated-unit]"
        assert dialog.sample is sample
        assert dialog.result_label.text()
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("change", ["unchanged", "value", "null", "axis", "stale", "removed"])
def test_inventory_return_refreshes_uncalibrated_preview(
    qapp, monkeypatch, language, change,
):
    dataset = _dataset()
    curve = dataset.curves["selected"]
    dialog = GisReferenceDialog(dataset, language=language)
    _fill(dialog)
    dialog.row.setValue(3)
    dialog.review_source.click()
    assert dialog.source_sample_label.text() == dialog._t(
        "source_sample", row=3, md="102", value="145", unit="API",
    )
    assert dialog.sample is None
    fields = {key: field.text() for key, field in dialog.fields.items()}
    parameters = tuple(field.text() for field in dialog.parameters)
    initial_version = curve.version

    def inspect(_dialog):
        if change == "value":
            curve.values[2] = 150.0
        elif change == "null":
            curve.values[2] = np.nan
        elif change == "axis":
            dataset.active_index.values[2] = 102.5
        elif change == "stale":
            curve.state = CalculationState.STALE
        elif change == "removed":
            dataset.curves.clear()
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(GisInputInventoryDialog, "exec", inspect)
    try:
        dialog.inventory_button.click()
        assert dialog.sample is None and not dialog.result_label.text()
        assert {key: field.text() for key, field in dialog.fields.items()} == fields
        assert tuple(field.text() for field in dialog.parameters) == parameters
        assert curve.version == initial_version
        if change in {"unchanged", "value", "axis"}:
            assert dialog.source_review_label.text() == dialog._t("source_ready")
            assert dialog.source_sample_label.text() == dialog._t(
                "source_sample", row=3, md="102.5" if change == "axis" else "102",
                value="150" if change == "value" else "145", unit="API",
            )
        elif change == "null":
            assert dialog.source_sample_label.text() == dialog._t("sample_unavailable")
            assert dialog.source_review_label.text() == dialog._t("source_ready")
            assert np.isnan(curve.values[2])
        else:
            assert not dialog.source_sample_label.text()
            assert dialog.localizer.text(
                "gis_inventory.issue.curve_not_current" if change == "stale"
                else "petro_reference.issue.curve_not_found"
            ) in dialog.source_review_label.text()
            if change == "removed":
                assert not dataset.curves
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("change", ["values", "axis", "axis_evidence", "removed"])
def test_inventory_return_invalidates_result_changed_during_modal(
    qapp, monkeypatch, language, change,
):
    dataset = _dataset()
    dialog = GisReferenceDialog(dataset, language=language)
    _fill(dialog)
    dialog.calculate.click()
    assert dialog.sample is not None
    fields = {key: field.text() for key, field in dialog.fields.items()}
    parameters = tuple(field.text() for field in dialog.parameters)
    curve = dataset.curves["selected"]

    def inspect(_dialog):
        if change == "values":
            curve.values[2] = 150.0  # Another row changes without a version increment.
        elif change == "axis":
            dataset.active_index.values[1] = 101.5
        elif change == "axis_evidence":
            dataset.active_index.evidence = ("new reviewed MD evidence",)
        else:
            dataset.curves.clear()
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(GisInputInventoryDialog, "exec", inspect)
    try:
        dialog.inventory_button.click()
        assert dialog.sample is None
        assert dialog.result_label.text() == dialog._t("invalid")
        assert {key: field.text() for key, field in dialog.fields.items()} == fields
        assert tuple(field.text() for field in dialog.parameters) == parameters
        # The check must neither undo the source edit nor silently recalibrate.
        if change == "values":
            assert curve.values[2] == 150.0
            assert curve.version == 1
        elif change == "axis":
            assert dataset.active_index.values[1] == 101.5
        elif change == "axis_evidence":
            assert dataset.active_index.evidence == ("new reviewed MD evidence",)
        else:
            assert not dataset.curves
    finally:
        dialog.close()


def _inventory_details(dialog):
    return {
        dialog.details.item(row, 0).text(): dialog.details.item(row, 1).text()
        for row in range(dialog.details.rowCount())
    }


@pytest.mark.parametrize("language", list(AppLanguage))
def test_inventory_selection_shows_saved_provenance_as_literal_text(qapp, language):
    dataset = _dataset()
    curve = dataset.curves["selected"]
    hostile = '<b>Жыныс & rock</b><img src="file:///not-loaded">'
    curve.metadata = replace(
        curve.metadata, provenance=hostile,
        semantic=replace(curve.metadata.semantic, evidence=(hostile, "raw evidence")),
    )
    metadata = curve.metadata
    values = curve.values.copy()
    depths = dataset.active_index.values.copy()
    dialog = GisInputInventoryDialog(dataset, language=language)
    assert dialog.details.rowCount() == 0
    dialog.table.selectRow(0)
    details = _inventory_details(dialog)
    assert details == {
        dialog._t("dataset_id"): dataset.dataset_id,
        dialog._t("axis_id"): dataset.active_index.index_id,
        dialog._t("curve_id"): "curve-1",
        dialog._t("curve_key"): "selected",
        dialog._t("original_mnemonic"): "GR",
        dialog._t("canonical_mnemonic"): metadata.semantic.canonical_mnemonic,
        dialog._t("family"): metadata.semantic.family,
        dialog._t("source"): "original-run",
        dialog._t("provenance"): hostile,
        dialog._t("version"): str(curve.version),
        dialog._t("semantic_evidence"): hostile + "\nraw evidence",
    }
    assert dialog.details.isVisibleTo(dialog)
    assert dialog.details.editTriggers() == QAbstractItemView.EditTrigger.NoEditTriggers
    assert all(not key.startswith("gis_inventory.") for key in details)
    # QTableWidgetItem display data is plain text; imported markup stays literal.
    assert dialog.details.item(8, 1).data(Qt.ItemDataRole.DisplayRole) == hostile
    dialog.table.clearSelection()
    assert dialog.details.rowCount() == 0
    assert curve.metadata is metadata
    np.testing.assert_array_equal(curve.values, values)
    np.testing.assert_array_equal(dataset.active_index.values, depths)
    dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_inventory_details_switch_clear_and_preserve_missing_evidence(qapp, language):
    dataset = _dataset()
    dataset.curves["unknown"] = CurveData(
        CurveMetadata("unknown-id", "VENDOR", None, None, "", "", "", None),
        np.array([1.0, 2.0, 3.0]),
    )
    dialog = GisInputInventoryDialog(dataset, language=language)
    dialog.table.selectRow(0)
    assert _inventory_details(dialog)[dialog._t("curve_id")] == "curve-1"
    dialog.table.selectRow(1)
    details = _inventory_details(dialog)
    assert details[dialog._t("curve_id")] == "unknown-id"
    for key in ("canonical_mnemonic", "family", "source", "provenance", "semantic_evidence"):
        assert details[dialog._t(key)] == dialog._t("not_recorded")
    dialog.table.clearSelection()
    assert dialog.details.rowCount() == 0
    dialog.close()
    dataset.curves.clear()
    empty = GisInputInventoryDialog(dataset, language=language)
    assert empty.table.rowCount() == empty.details.rowCount() == 0
    empty.close()


def test_inventory_details_use_qc_snapshot_and_refresh_only_on_reopen(qapp):
    dataset = _dataset()
    curve = dataset.curves["selected"]
    dialog = GisInputInventoryDialog(dataset)
    curve.metadata = replace(curve.metadata, provenance="changed", semantic=None)
    dialog.table.selectRow(0)
    assert _inventory_details(dialog)[dialog._t("provenance")] == "source:las"
    assert dialog.table.item(0, 5).text() == dialog._t("ok")
    reopened = GisInputInventoryDialog(dataset)
    reopened.table.selectRow(0)
    assert _inventory_details(reopened)[reopened._t("provenance")] == "changed"
    assert _inventory_details(reopened)[reopened._t("family")] == reopened._t("not_recorded")
    assert reopened.localizer.text("gis_inventory.issue.unverified_semantics") in (
        reopened.table.item(0, 5).text()
    )
    dialog.close()
    reopened.close()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_axis_evidence_is_available_without_curve_selection_and_stays_literal(qapp, language):
    dataset = _dataset()
    evidence = ('<b>MD & тереңдік</b><img src="file:///not-loaded">', "source marker")
    dataset.active_index.evidence = evidence
    depths = dataset.active_index.values.copy()
    dialog = GisInputInventoryDialog(dataset, language=language)
    dialog.detail_tabs.setCurrentWidget(dialog.axis_details)
    assert dialog.axis_details.isVisibleTo(dialog)
    assert dialog.detail_tabs.tabText(1) == dialog._t("axis_details_tab")
    assert not dialog.detail_tabs.tabText(1).startswith("gis_inventory.")
    assert dialog.details.rowCount() == 0
    assert dialog.axis_details.item(0, 1).text() == dataset.dataset_id
    assert dialog.axis_details.item(1, 1).text() == dataset.active_index.index_id
    assert dialog.axis_details.item(2, 1).text() == "m"
    assert dialog.axis_details.item(3, 1).data(Qt.ItemDataRole.DisplayRole) == "\n".join(evidence)
    assert dialog.axis_details.item(4, 1).text() == dialog._t("ok")
    assert dialog.axis_details.editTriggers() == QAbstractItemView.EditTrigger.NoEditTriggers
    dialog.table.selectRow(0)
    dialog.table.clearSelection()
    assert dialog.details.rowCount() == 0
    assert dialog.axis_details.item(3, 1).text() == "\n".join(evidence)
    np.testing.assert_array_equal(dataset.active_index.values, depths)
    assert dataset.active_index.evidence == evidence
    dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_axis_evidence_empty_dataset_and_unverified_unit_remain_explicit(qapp, language):
    dataset = _dataset()
    dataset.curves.clear()
    dataset.active_index.unit = "ft"
    dataset.active_index.evidence = ()
    dialog = GisInputInventoryDialog(dataset, language=language)
    dialog.detail_tabs.setCurrentWidget(dialog.axis_details)
    assert dialog.table.rowCount() == dialog.details.rowCount() == 0
    assert dialog.axis_details.item(2, 1).text() == "ft"
    assert dialog.axis_details.item(3, 1).text() == dialog._t("not_recorded")
    assert dialog.axis_details.item(4, 1).text() == dialog.localizer.text(
        "gis_inventory.issue.unverified_metre_md_alignment",
    )
    assert dataset.active_index.unit == "ft"
    dialog.close()


def test_axis_details_and_qc_share_snapshot_until_reopen(qapp):
    dataset = _dataset()
    dataset.active_index.evidence = ("opening evidence",)
    dialog = GisInputInventoryDialog(dataset)
    dataset.active_index.evidence = ("changed evidence",)
    dataset.active_index.unit = "ft"
    dialog.detail_tabs.setCurrentWidget(dialog.axis_details)
    assert dialog.axis_details.item(2, 1).text() == "m"
    assert dialog.axis_details.item(3, 1).text() == "opening evidence"
    assert dialog.axis_details.item(4, 1).text() == dialog._t("ok")
    reopened = GisInputInventoryDialog(dataset)
    assert reopened.axis_details.item(2, 1).text() == "ft"
    assert reopened.axis_details.item(3, 1).text() == "changed evidence"
    assert reopened.axis_details.item(4, 1).text() == reopened.localizer.text(
        "gis_inventory.issue.unverified_metre_md_alignment",
    )
    dialog.close()
    reopened.close()



@pytest.mark.parametrize("language", list(AppLanguage))
def test_vsh_preview_requires_separate_evidence_and_preserves_source(qapp, monkeypatch, language):
    from geoworkbench.ui.gis_reference_profile_dialog import GisVshProfileDialog

    dataset = _dataset()
    before = dataset.curves["selected"].values.copy()
    dialog = GisReferenceDialog(dataset, language=language, allow_tablet_navigation=True)
    seen = []

    def preview(window):
        seen.append(window.profile)
        assert window.model.rowCount() == 3
        assert window.summary.text() == dialog._t(
            "profile_summary", total=3, estimated=2, missing=1, invalid=0, out_of_range=1,
        )
        assert window.model.data(window.model.index(2, 4)) == dialog._t("outside_reference_range")
        legend = dialog._t("profile_track_legend")
        assert window.evidence_scroll.widget().text().startswith(legend + "\n")
        assert window.track.accessibleDescription() == legend
        assert window.track.toolTip() == legend
        for index, key in enumerate(("valid", "profile_missing_source", "outside_reference_range")):
            status = dialog._t(key)
            issue = window.profile.rows[index].issue
            doc = QTextDocument()
            doc.setHtml(window.model.data(window.model.index(index, 4), Qt.ItemDataRole.ToolTipRole))
            assert doc.toPlainText() == (status + "\n" + issue if issue else status)
        for row, column, expected in ((0, 1, "100"), (0, 2, "65"), (1, 2, "—")):
            index = window.model.index(row, column)
            assert window.model.data(index) == expected
            assert window.model.data(index, Qt.ItemDataRole.ToolTipRole) == expected
        assert window.table.horizontalScrollMode() == QAbstractItemView.ScrollMode.ScrollPerPixel
        assert window.model.data(window.model.index(0, 3)) == "0.4"
        assert window.model.data(window.model.index(1, 3)) == "—"
        assert window.model.data(window.model.index(2, 3)) == "1.2"
        assert window.model.data(window.model.index(1, 3), Qt.ItemDataRole.ToolTipRole) == "—"
        for row in (0, 2):
            estimate = window.profile.rows[row].estimate
            assert estimate is not None
            assert float(window.model.data(window.model.index(row, 3), Qt.ItemDataRole.ToolTipRole)) == estimate.value
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(GisVshProfileDialog, "exec", preview)
    try:
        _fill(dialog)
        dialog.calculate_vsh.click()
        assert not seen and dialog.profile_status.text() == dialog._t("vsh_invalid")
        dialog.vsh_reviewer.setText("Separate reviewer")
        dialog.vsh_evidence.setText("Synthetic linear model evidence")
        dialog.row.setValue(2)
        dialog.calculate_vsh.click()
        assert len(seen) == 1 and seen[0].method_id == "vsh-gr-linear-1"
        assert dialog.sample is None and dialog.tablet_request is None
        np.testing.assert_array_equal(dataset.curves["selected"].values, before)
        dialog.method.setCurrentIndex(2)
        assert not dialog.calculate_vsh.isEnabled()
        assert not dialog.vsh_evidence.text()
    finally:
        dialog.close()


def test_vsh_preview_long_evidence_keeps_data_accessible(qapp, monkeypatch):
    from geoworkbench.ui.gis_reference_profile_dialog import GisVshProfileDialog

    dataset = _dataset()
    before = dataset.curves["selected"].values.copy()
    depths = dataset.active_index.values.copy()
    dialog = GisReferenceDialog(dataset, language=AppLanguage.EN, allow_tablet_navigation=True)
    evidence = ("Reviewed linear model <literal> & field notes. " * 30) + "END-OF-EVIDENCE"
    calibration_evidence = ("IGR calibration <literal> & source notes. " * 30) + "END-OF-CALIBRATION"
    seen = []

    def preview(window):
        window.resize(window.minimumSize())
        window.show()
        try:
            qapp.processEvents()
            context_scroll = window.context_scroll
            context = context_scroll.widget()
            assert window.profile.calibration.applicability_reference == calibration_evidence
            assert dialog._t("clean") + ": 25" in context.text().splitlines()
            assert dialog._t("shale") + ": 125" in context.text().splitlines()
            assert context.text().endswith(dialog._t("evidence") + ": " + calibration_evidence)
            assert context.textFormat() == Qt.TextFormat.PlainText
            assert context.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
            context_bar = context_scroll.verticalScrollBar()
            assert context_scroll.isVisible() and context_bar.maximum() > 0
            context_height = context.heightForWidth(context.width())
            context_bar.setValue(context_bar.maximum())
            assert context_scroll.viewport().height() + context_bar.value() >= context_height
            scroll = window.evidence_scroll
            label = scroll.widget()
            assert calibration_evidence not in label.text()
            assert window.profile.applicability_reference == evidence
            assert "Separate reviewer" in label.text() and evidence in label.text()
            assert label.text().startswith(dialog._t("profile_track_legend") + "\n")
            assert label.text().endswith(evidence)
            assert label.textFormat() is Qt.TextFormat.PlainText
            assert label.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
            bar = scroll.verticalScrollBar()
            assert scroll.isVisible() and bar.maximum() > 0
            height = label.heightForWidth(label.width())
            assert label.height() >= height
            bar.setValue(bar.maximum())
            assert scroll.viewport().height() + bar.value() >= height
            assert window.summary.isVisible()
            assert window.summary.text() == dialog._t(
                "profile_summary", total=3, estimated=2, missing=1, invalid=0, out_of_range=1,
            )
            assert context_scroll.viewport().height() > 0 and scroll.viewport().height() > 0
            assert context_scroll.geometry().right() < scroll.geometry().left()
            assert window.track.isVisible() and window.table.isVisible()
            assert window.table.viewport().height() >= window.table.rowHeight(0)
            assert window.model.rowCount() == 3
            assert window.model.data(window.model.index(0, 3)) == "0.4"
            assert window.model.data(window.model.index(1, 3)) == "—"
            window.table.setCurrentIndex(window.model.index(2, 3))
            assert window.track.selected_row == 2 and window.show_in_tablet.isEnabled()
            seen.append(True)
            return QDialog.DialogCode.Rejected
        finally:
            window.close()

    monkeypatch.setattr(GisVshProfileDialog, "exec", preview)
    try:
        _fill(dialog)
        dialog.fields["evidence"].setText(calibration_evidence)
        assert dialog.fields["evidence"].text() == calibration_evidence
        dialog.vsh_reviewer.setText("Separate reviewer")
        dialog.vsh_evidence.setText(evidence)
        dialog.calculate_vsh.click()
        assert seen == [True]
        assert dialog.tablet_request is None and dialog.sample is None
        np.testing.assert_array_equal(dataset.curves["selected"].values, before)
        np.testing.assert_array_equal(dataset.active_index.values, depths)
    finally:
        dialog.close()


def test_vsh_preview_rejects_source_change_during_modal(qapp, monkeypatch):
    from geoworkbench.ui.gis_reference_profile_dialog import GisVshProfileDialog

    dataset = _dataset()
    dialog = GisReferenceDialog(dataset)

    def preview(window):
        dataset.curves["selected"].values[2] += 1.0
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(GisVshProfileDialog, "exec", preview)
    try:
        _fill(dialog)
        dialog.vsh_reviewer.setText("Reviewer")
        dialog.vsh_evidence.setText("Synthetic evidence")
        dialog.calculate_vsh.click()
        assert dialog.profile_status.text() == dialog._t("vsh_invalid")
        assert dialog.tablet_request is None
    finally:
        dialog.close()


@pytest.mark.parametrize("top,base,total,missing", (
    ("100.1", "100.9", 0, 0),
    ("101", "101", 1, 1),
))
def test_vsh_summary_distinguishes_empty_interval_and_missing_row(qapp, monkeypatch, top, base, total, missing):
    from geoworkbench.ui.gis_reference_profile_dialog import GisVshProfileDialog

    dataset = _dataset()
    before = dataset.curves["selected"].values.copy()
    depths = dataset.active_index.values.copy()
    dialog = GisReferenceDialog(dataset, language=AppLanguage.EN)
    seen = []

    def preview(window):
        assert window.model.rowCount() == total
        assert window.summary.text() == dialog._t(
            "profile_summary", total=total, estimated=0, missing=missing, invalid=0, out_of_range=0,
        )
        if missing:
            assert window.model.data(window.model.index(0, 1)) == "101"
            assert window.model.data(window.model.index(0, 3)) == "—"
            assert window.model.data(window.model.index(0, 4)) == dialog._t("profile_missing_source")
        seen.append(True)
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(GisVshProfileDialog, "exec", preview)
    try:
        _fill(dialog)
        dialog.fields["top"].setText(top)
        dialog.fields["base"].setText(base)
        dialog.vsh_reviewer.setText("Reviewer")
        dialog.vsh_evidence.setText("Synthetic linear model evidence")
        dialog.calculate_vsh.click()
        assert seen == [True]
        assert dialog.sample is None and dialog.tablet_request is None
        np.testing.assert_array_equal(dataset.curves["selected"].values, before)
        np.testing.assert_array_equal(dataset.active_index.values, depths)
    finally:
        dialog.close()
