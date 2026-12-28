"""Validate actual PDF links after save and reopen."""

import pymupdf as fitz
import pytest

from geoworkbench.printing.interpretation_presentation_pdf_navigation import (
    add_presentation_pdf_navigation,
)
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect
from geoworkbench.services.interpretation_presentation_page_map import PresentationCardPagination
from test_interpretation_presentation_chart_pages import _build
from test_interpretation_presentation_chart_selection import _context


def _layout():
    session, _, source, approval = _context("interactive_pdf", ("candidate:1", "candidate:0"))
    return _build(session, source, approval, (
        PresentationCardPagination("candidate:1", 2),
        PresentationCardPagination("candidate:0", 1),
    ))


def _document(layout):
    pdf = fitz.open()
    for item in layout.pages:
        page = pdf.new_page(width=960, height=540)
        page.insert_text((24, 24), f"{item.page.kind} {item.page.index}")
    return pdf


_ROW = PlacementRect(510, 80, 925, 115)
_RETURN = PlacementRect(720, 460, 925, 510)


def test_pdf_navigation_survives_reopen_on_each_card_continuation(qapp):
    layout = _layout()
    with _document(layout) as pdf:
        add_presentation_pdf_navigation(
            pdf, layout,
            overview_rows={"candidate:1": _ROW, "candidate:0": _ROW},
            card_return_areas={3: _RETURN, 4: _RETURN, 5: _RETURN},
        )
        content = pdf.tobytes()
    with fitz.open(stream=content, filetype="pdf") as pdf:
        assert not pdf[0].get_links()
        targets = {1: 3, 2: 5, 3: 1, 4: 1, 5: 2}
        for index, target in targets.items():
            link, = pdf[index].get_links()
            assert (link["kind"], link["page"]) == (fitz.LINK_GOTO, target)
            area = _ROW if index < 3 else _RETURN
            assert link["from"] == fitz.Rect(area.left, area.top, area.right, area.bottom)


def test_pdf_navigation_validates_all_areas_before_writing(qapp):
    layout = _layout()
    with _document(layout) as pdf:
        with pytest.raises(ValueError, match="outside its page"):
            add_presentation_pdf_navigation(
                pdf, layout,
                overview_rows={"candidate:1": _ROW, "candidate:0": _ROW},
                card_return_areas={3: _RETURN, 4: _RETURN, 5: PlacementRect(950, 460, 980, 510)},
            )
        with fitz.open(stream=pdf.tobytes(), filetype="pdf") as reopened:
            assert all(not page.get_links() for page in reopened)


@pytest.mark.parametrize("change", ("chained-action", "event-action", "destination-position"))
def test_navigation_verifier_rejects_hidden_actions_and_wrong_position(qapp, change):
    from geoworkbench.printing.interpretation_presentation_pdf_navigation import (
        verify_presentation_pdf_navigation,
    )

    layout = _layout()
    rows = {"candidate:1": _ROW, "candidate:0": _ROW}
    returns = {3: _RETURN, 4: _RETURN, 5: _RETURN}
    with _document(layout) as source:
        add_presentation_pdf_navigation(source, layout, overview_rows=rows, card_return_areas=returns)
        content = source.tobytes()
    with fitz.open(stream=content, filetype="pdf") as pdf:
        xref = pdf[1].get_links()[0]["xref"]
        action = r"<< /S /JavaScript /JS (app.alert\(1\)) >>"
        if change == "chained-action":
            pdf.xref_set_key(xref, "A/Next", action)
        elif change == "event-action":
            pdf.xref_set_key(xref, "AA", f"<< /E {action} >>")
        else:
            pdf.xref_set_key(xref, "A/D", f"[{pdf[3].xref} 0 R /XYZ 20 500 1]")
        content = pdf.tobytes()
    with fitz.open(stream=content, filetype="pdf") as pdf:
        with pytest.raises(ValueError, match="Unexpected PDF"):
            verify_presentation_pdf_navigation(pdf, layout, overview_rows=rows, card_return_areas=returns)
