"""Exercise the single staged PDF writer entry point."""

import pymupdf as fitz
import pytest

from geoworkbench.printing.interpretation_presentation_pdf_writer import finalize_presentation_pdf
from test_interpretation_presentation_pdf_navigation import _RETURN, _ROW, _document, _layout


def _finalize(pdf, layout):
    return finalize_presentation_pdf(
        pdf.tobytes(),
        layout,
        overview_rows={"candidate:1": _ROW, "candidate:0": _ROW},
        card_return_areas={3: _RETURN, 4: _RETURN, 5: _RETURN},
    )


def test_writer_preserves_page_content_and_finalizes_charts_and_links(qapp):
    layout = _layout()
    with _document(layout) as source:
        result = _finalize(source, layout)
        assert all(not page.get_images() and not page.get_links() for page in source)
    with fitz.open(stream=result, filetype="pdf") as pdf:
        assert "title 0" in pdf[0].get_text()
        assert "overview 1" in pdf[1].get_text()
        assert pdf[1].get_images()
        assert pdf[1].get_links()[0]["page"] == 3
        assert "card 4" in pdf[4].get_text()
        assert pdf[4].get_links()[0]["page"] == 1


def test_writer_rejects_unplanned_link_on_title(qapp):
    layout = _layout()
    with _document(layout) as source:
        source[0].insert_link({
            "kind": fitz.LINK_GOTO, "from": fitz.Rect(20, 20, 100, 40), "page": 1,
        })
        with pytest.raises(ValueError, match="Unexpected PDF link count on page 1"):
            _finalize(source, layout)


@pytest.mark.parametrize("unexpected", ("open-action", "page-action", "javascript-name", "attachment", "annotation", "outline", "ocg"))
def test_writer_rejects_unplanned_static_pdf_features(qapp, unexpected):
    layout = _layout()
    with _document(layout) as source:
        catalog = source.pdf_catalog()
        action = r"<< /S /JavaScript /JS (app.alert\\(1\\)) >>"
        if unexpected == "open-action":
            source.xref_set_key(catalog, "OpenAction", action)
        elif unexpected == "page-action":
            source.xref_set_key(source[0].xref, "AA", f"<< /O {action} >>")
        elif unexpected == "javascript-name":
            source.xref_set_key(catalog, "Names", f"<< /JavaScript << /Names [(action) {action}] >> >>")
        elif unexpected == "attachment":
            source.embfile_add("unapproved.txt", b"not selected")
        elif unexpected == "annotation":
            source[0].add_text_annot(fitz.Point(100, 100), "not selected")
        elif unexpected == "outline":
            source.set_toc([[1, "Unplanned bookmark", 1]])
        else:
            source.add_ocg("Unplanned optional content")
        with pytest.raises(ValueError, match="Unexpected PDF"):
            _finalize(source, layout)
