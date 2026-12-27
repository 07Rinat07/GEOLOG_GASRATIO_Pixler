"""The same reviewed chart and page navigation reach both writer layouts."""

import pytest

from geoworkbench.services.interpretation_presentation_chart_pages import (
    prepare_presentation_chart_pages,
)
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect
from geoworkbench.services.interpretation_presentation_page_map import PresentationCardPagination
from test_interpretation_presentation_chart_selection import _context


_OVERVIEW = PlacementRect(20, 20, 500, 500)
_CARD = PlacementRect(36, 40, 320, 360)


def _build(session, source, approval, pagination, **overrides):
    options = {
        "active_confirmation": approval,
        "target": approval.review.data.target,
        "report_source": source,
        "overview_rows_per_page": 1,
        "card_paginations": pagination,
        "overview_viewport": _OVERVIEW,
        "card_viewport": _CARD,
    }
    options.update(overrides)
    return prepare_presentation_chart_pages(session, source.report, approval, **options)


@pytest.mark.parametrize("target", ("pptx", "interactive_pdf"))
def test_chart_pages_keep_highlights_and_navigation_in_selected_order(qapp, target):
    session, _, source, approval = _context(target, ("candidate:1", "candidate:0"))
    result = _build(session, source, approval, (
        PresentationCardPagination("candidate:1", 2),
        PresentationCardPagination("candidate:0", 1),
    ))
    assert result.capture.target == target
    assert result.pages[0].chart is None
    assert [item.page.kind for item in result.pages] == [
        "title", "overview", "overview", "card", "card", "card",
    ]
    assert [(item.object_id, item.overview_index, item.first_card_index) for item in result.navigation] == [
        ("candidate:1", 1, 3), ("candidate:0", 2, 5),
    ]
    for item in result.pages[1:]:
        assert item.chart is not None
        assert tuple(overlay.object_id for overlay in item.chart.overlays) == item.page.object_ids
        viewport = _OVERVIEW if item.page.kind == "overview" else _CARD
        destination = item.chart.placement.destination
        assert viewport.intersection(destination) == destination
    assert [item.page.return_overview_index for item in result.pages[3:]] == [1, 1, 2]
    assert result.pages[3].chart == result.pages[4].chart
    assert result.pages[1].chart != result.pages[3].chart


def test_empty_selection_has_overview_and_no_cards(qapp):
    session, _, source, approval = _context(selected=())
    result = _build(session, source, approval, ())
    assert not result.navigation
    assert [item.page.kind for item in result.pages] == ["title", "overview"]
    assert result.pages[1].chart is not None
    assert not result.pages[1].chart.overlays


def test_invalid_page_specs_and_stale_confirmation_fail(qapp):
    session, _, source, approval = _context()
    with pytest.raises(ValueError, match="pagination"):
        _build(session, source, approval, ())
    with pytest.raises(ValueError, match="active"):
        _build(session, source, approval, (PresentationCardPagination("candidate:1", 1),),
               active_confirmation=None)
