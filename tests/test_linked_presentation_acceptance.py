"""The Windows acceptance bundle retains real synthetic linked output pairs."""
from hashlib import sha256
from json import loads
from pathlib import Path
from zipfile import ZipFile

import pymupdf as fitz

from tools.capture_linked_presentation_exports import create_linked_presentation_acceptance_bundle


def test_linked_presentation_acceptance_corpus(qapp, tmp_path: Path):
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
