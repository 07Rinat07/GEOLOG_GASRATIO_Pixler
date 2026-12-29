"""The Windows acceptance bundle retains real synthetic linked output pairs."""
from hashlib import sha256
from json import loads
from pathlib import Path
from zipfile import ZipFile

import pymupdf as fitz

from tools.capture_linked_presentation_exports import create_linked_presentation_acceptance_bundle


def test_linked_presentation_acceptance_corpus(qapp, tmp_path: Path, monkeypatch):
    from geoworkbench.services import report_passport

    monkeypatch.setattr(report_passport.mimetypes, "guess_type", lambda _name: (None, None))
    manifest = create_linked_presentation_acceptance_bundle(tmp_path)
    assert manifest["status"] == "generated_and_structurally_validated"
    assert manifest["powerpoint_2016_slideshow"] == "not_performed_by_ci"
    assert manifest["acrobat_reader_desktop"] == "not_performed_by_ci"
    assert manifest["animation"] == "not_included"
    entries = manifest["files"]
    assert isinstance(entries, list) and len(entries) == 6
    assert {(entry["language"], entry["format"]) for entry in entries} == {
        (language, fmt) for language in ("ru", "kk", "en") for fmt in ("pdf", "pptx")
    }
    for entry in entries:
        output = tmp_path / entry["file"]
        passport = tmp_path / entry["passport"]
        assert sha256(output.read_bytes()).hexdigest() == entry["sha256"]
        assert sha256(passport.read_bytes()).hexdigest() == entry["passport_sha256"]
        assert entry["mode"] == "link-navigation"
        assert set(entry["rows"]) == {"candidate:0", "manual:0", "annotation:synthetic-point"}
        assert entry["return_links"] > len(entry["rows"])
        assert all(1 <= overview < card <= entry["pages"] for overview, card in entry["rows"].values())
        if entry["format"] == "pdf":
            with fitz.open(output) as document:
                assert len(document) == entry["pages"]
        else:
            with ZipFile(output) as archive:
                assert archive.testzip() is None
    assert loads((tmp_path / "manifest.json").read_text(encoding="utf-8")) == manifest
    checklist = (tmp_path / "MANUAL_ACCEPTANCE.txt").read_text(encoding="utf-8")
    assert "PowerPoint 2016" in checklist and "режиме показа" in checklist
    assert "Анимация и OCG не входят" in checklist


def test_pptx_corpus_survives_font_metrics_change_during_chart_capture(qapp, tmp_path, monkeypatch):
    """Use actual Qt wrapping with a changed font after each chart capture."""
    from PySide6.QtGui import QFont
    from geoworkbench.printing import interpretation_presentation_pptx_export as seam
    from geoworkbench.printing import interpretation_presentation_pptx_static_slides as slides

    real_prepare = seam.prepare_presentation_chart_pages
    real_export = seam.export_linked_presentation_pptx
    switched = False
    measures = []
    line_measurements = []
    real_measure = slides._measure
    real_lines = slides._lines

    def observe_lines(*args):
        line_measurements.append(switched)
        return real_lines(*args)

    def stretched_measure(*args):
        def font(*font_args):
            result = QFont(*font_args)
            if switched:
                result.setStretch(300)
            return result
        with monkeypatch.context() as patch:
            patch.setattr(slides, "QFont", font)
            result = real_measure(*args)
        measures.append((switched, tuple((key, len(pages)) for key, pages in result.cards.items())))
        return result

    def prepare(*args, **kwargs):
        nonlocal switched
        layout = real_prepare(*args, **kwargs)
        switched = True
        return layout

    def export(*args, **kwargs):
        nonlocal switched
        try:
            return real_export(*args, **kwargs)
        finally:
            switched = False

    monkeypatch.setattr(slides, "_measure", stretched_measure)
    monkeypatch.setattr(slides, "_lines", observe_lines)
    monkeypatch.setattr(seam, "prepare_presentation_chart_pages", prepare)
    monkeypatch.setattr(slides, "export_linked_presentation_pptx", export)
    manifest = create_linked_presentation_acceptance_bundle(tmp_path)
    assert len(manifest["files"]) == 6
    assert len(measures) == 3 and all(not after_capture for after_capture, _ in measures)
    assert line_measurements and not any(line_measurements)


def test_pdf_corpus_survives_font_metrics_change_during_chart_capture(qapp, tmp_path, monkeypatch):
    from geoworkbench.printing import interpretation_presentation_pdf_export as seam
    from geoworkbench.printing import interpretation_presentation_pdf_static_pages as pages

    real_prepare = seam.prepare_presentation_chart_pages
    real_export = seam.export_presentation_pdf
    real_font = pages._body_font
    switched = False
    fonts = []

    def font():
        fonts.append(switched)
        value = real_font()
        if switched:
            value.setStretch(260)
        return value

    def prepare(*args, **kwargs):
        nonlocal switched
        layout = real_prepare(*args, **kwargs)
        switched = True
        return layout

    def export(*args, **kwargs):
        nonlocal switched
        try:
            return real_export(*args, **kwargs)
        finally:
            switched = False

    monkeypatch.setattr(pages, "_body_font", font)
    monkeypatch.setattr(seam, "prepare_presentation_chart_pages", prepare)
    monkeypatch.setattr(pages, "export_presentation_pdf", export)
    manifest = create_linked_presentation_acceptance_bundle(tmp_path)
    assert len(manifest["files"]) == 6
    assert fonts == [False, False, False]
