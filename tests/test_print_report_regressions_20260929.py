from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


def test_manual_fit_printing_still_builds_adaptive_page_geometry() -> None:
    source = (ROOT / "src/geoworkbench/printing/document_renderer.py").read_text(
        encoding="utf-8"
    )
    guarded_block = (
        "if (\n"
        "            job.page.scale_mode is PrintScaleMode.FIT\n"
        "            and full_range is not None\n"
        "        ):"
    )
    assert guarded_block in source
    assert "and use_auto_density\n        ):" not in source


def test_geology_dialog_does_not_create_report_passport_sidecars() -> None:
    source = (
        ROOT / "src/geoworkbench/ui/interpretation_report_dialog.py"
    ).read_text(encoding="utf-8")
    assert "passport_sidecar_path" not in source
    assert "_build_report_passport" not in source
    assert "passport=" not in source


def test_print_preview_avoids_native_dialog_and_contains_renderer_exceptions() -> None:
    source = (ROOT / "src/geoworkbench/ui/main_window.py").read_text(encoding="utf-8")
    preview_dialog = (
        ROOT / "src/geoworkbench/ui/stable_print_preview_dialog.py"
    ).read_text(encoding="utf-8")

    assert "from PySide6.QtPrintSupport import QPrintPreviewDialog" not in source
    assert "QPrintPreviewDialog(" not in source
    assert "StablePrintPreviewDialog" in source
    assert "preview.preview_widget.paintRequested.connect(render_preview_safely)" in source
    assert "QTimer.singleShot(0, preview, preview.preview_widget.updatePreview)" in source
    assert "except (RuntimeError, ValueError) as exc:" in source
    assert "QTimer.singleShot(0, preview, preview.reject)" in source
    assert "preview.exec_and_dispose()" in source
    assert '"print.preview.render_failed",' in source
    assert "preview_error.append(str(exc))" in source
    assert "QPrintPreviewWidget" in preview_dialog


def test_masterlog_print_preferences_are_resolved_per_active_form() -> None:
    source = (ROOT / "src/geoworkbench/ui/main_window.py").read_text(encoding="utf-8")
    assert 'if ":form:" in scope_id:' in source
    assert "or layout_form_id" in source
    assert "or self.user_profile_settings.selected_form_id()" in source
    assert "print_export_preferences_for_form(form_id)" in source
    assert "save_print_export_preferences_for_form(" in source


def test_saved_analysis_has_a_dedicated_reedit_path() -> None:
    tablet = (ROOT / "src/geoworkbench/tablet/tablet_view.py").read_text(encoding="utf-8")
    main_window = (ROOT / "src/geoworkbench/ui/main_window.py").read_text(encoding="utf-8")
    controller = (
        ROOT / "src/geoworkbench/project/cuttings_controller.py"
    ).read_text(encoding="utf-8")

    assert "analysis_sample_edit_requested = Signal(str)" in tablet
    assert "self.analysis_sample_edit_requested.emit(sample.sample_id)" in tablet
    assert "self._edit_analysis_interval_from_tablet" in main_window
    assert "def update_analysis(" in controller


def test_rock_description_interpretation_track_uses_geological_edit_routing() -> None:
    source = (ROOT / "src/geoworkbench/tablet/tablet_view.py").read_text(
        encoding="utf-8"
    )
    right_click_block = source[source.index("event.button() == Qt.MouseButton.RightButton") :]
    assert "TrackKind.INTERPRETATION" in right_click_block
    assert "kind in {TrackKind.TEXT, TrackKind.INTERPRETATION}" in source


@pytest.mark.parametrize("fail", (False, True))
def test_preview_disposes_native_children_before_printer_release(qapp, monkeypatch, fail) -> None:
    from PySide6.QtCore import QTimer
    from PySide6.QtPrintSupport import QPrinter
    from PySide6.QtWidgets import QWidget
    from shiboken6 import isValid

    from geoworkbench.ui.stable_print_preview_dialog import StablePrintPreviewDialog

    parent = QWidget()
    printer = QPrinter()
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    callbacks = []
    try:
        for _ in range(3):
            preview = StablePrintPreviewDialog(printer, parent)
            child = preview.preview_widget
            assert len(parent.findChildren(StablePrintPreviewDialog)) == 1
            QTimer.singleShot(0, preview, lambda: callbacks.append("late"))

            def finish():
                if fail:
                    raise RuntimeError("synthetic preview failure")
                return 0

            # Exercise the real Qt ownership cleanup without opening a native
            # printer or depending on the test runner's modal window manager.
            monkeypatch.setattr(preview, "exec", finish)
            if fail:
                with pytest.raises(RuntimeError, match="synthetic preview failure"):
                    preview.exec_and_dispose()
            else:
                assert preview.exec_and_dispose() == 0
            assert not isValid(preview)
            assert not isValid(child)
            assert isValid(printer)
            assert not parent.findChildren(StablePrintPreviewDialog)
            qapp.processEvents()
            assert callbacks == []
    finally:
        parent.close()
        qapp.processEvents()
