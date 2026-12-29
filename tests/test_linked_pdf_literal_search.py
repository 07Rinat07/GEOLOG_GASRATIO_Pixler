"""Search and copy must preserve literal operator text in the linked PDF."""
from pathlib import Path

import pymupdf as fitz
import pytest

from geoworkbench.printing.interpretation_presentation_pdf_static_pages import export_static_presentation_pdf
from test_interpretation_presentation_chart_selection import _context


@pytest.mark.parametrize(("page_index", "phrase"), (
    (0, "Confirmed fluid findings"),
    (2, "Preliminary fluid interpretation"),
))
def test_linked_pdf_literal_text_and_search(qapp, tmp_path: Path, page_index, phrase):
    session, _, source, approval = _context("interactive_pdf", ("candidate:0",))
    path = tmp_path / "linked.pdf"
    result = export_static_presentation_pdf(
        path, session, source.report, approval,
        get_active_confirmation=lambda: approval, report_source=source,
        report_name="Confirmed fluid findings",
    )
    assert result.passport_path.is_file()
    with fitz.open(path) as document:
        page = document[page_index]
        # Use the default extraction flags, not a normalization that hides ligatures.
        assert phrase in page.get_text()
        assert page.search_for(phrase)
        if page_index == 2:
            assert page.get_links()[0]["page"] == 1
