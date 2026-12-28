"""Shared presentation selection uses original authored report objects only."""
from dataclasses import FrozenInstanceError, replace

import pytest

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.report_annotations import (
    ReportAnnotationAnchor, ReportAnnotationKind, ReportAnnotationRecord,
    report_annotation_scope_id,
)
from geoworkbench.domain.report_author_symbols import AuthorSymbolId
from geoworkbench.domain.report_composition import InterpretationReportComposition
from geoworkbench.services.interpretation_presentation_annotations import (
    build_presentation_annotation_catalog, select_presentation_annotations,
)


_SCOPE = report_annotation_scope_id("well-a", "dataset-a", "composition-a")


def _point(identifier="point", **changes):
    return replace(ReportAnnotationRecord(
        identifier, _SCOPE, ReportAnnotationKind.CALLOUT,
        ReportAnnotationAnchor.DEPTH, text="Original note", depth=101.125,
        text_i18n={"ru": "Описание", "kk": "Сипаттама", "en": "Description"},
    ), **changes)


def _interval(identifier="interval", **changes):
    return replace(ReportAnnotationRecord(
        identifier, _SCOPE, ReportAnnotationKind.INTERVAL_HIGHLIGHT,
        ReportAnnotationAnchor.INTERVAL, text="Original interval",
        top_depth=99.75, bottom_depth=101.125,
    ), **changes)


def _select(records=(), ids=(), **changes):
    args = dict(
        well_id="well-a", dataset_id="dataset-a", depth_axis_id="lag-md",
        depth_unit="m", depth_range=DepthInterval(100., 103.),
        language="en", selected_annotation_ids=ids,
    )
    args.update(changes)
    return select_presentation_annotations(
        InterpretationReportComposition(composition_id="composition-a", annotations=records),
        **args,
    )


@pytest.mark.parametrize("language,expected", (
    ("ru", "Описание"), ("kk", "Сипаттама"), ("en", "Description"),
))
def test_selection_preserves_order_original_depths_and_language(language, expected):
    point, interval = _point(), _interval()
    selection = _select((point, interval), ("interval", "point"), language=language)
    assert selection.scope_id == _SCOPE
    assert selection.depth_axis_id == "lag-md"
    assert selection.depth_unit == "m"
    assert selection.language == language
    assert [item.object_id for item in selection.objects] == ["annotation:interval", "annotation:point"]
    first, second = selection.objects
    assert (first.top_depth, first.bottom_depth) == (99.75, 101.125)
    assert first.text == "Original interval"
    assert (second.top_depth, second.bottom_depth) == (101.125, 101.125)
    assert second.text == expected
    assert point.text == "Original note"
    assert interval.top_depth == 99.75
    point.text_i18n[language] = "Edited after selection"
    assert second.text == expected
    with pytest.raises(FrozenInstanceError):
        second.text = "New text"


def test_no_implicit_selection_and_coincident_objects_keep_distinct_ids():
    records = (_point(), _point("second"), _interval("zero", top_depth=101.125))
    assert _select(records).objects == ()
    result = _select(records, ("second", "zero", "point"))
    assert [row.annotation_id for row in result.objects] == ["second", "zero", "point"]
    assert len({row.object_id for row in result.objects}) == 3
    assert all(row.top_depth == row.bottom_depth == 101.125 for row in result.objects)
    assert result.objects[1].anchor is ReportAnnotationAnchor.INTERVAL


@pytest.mark.parametrize("record", (
    _point(visible=False), _point(print_enabled=False),
))
def test_hidden_or_nonprinting_annotations_never_enter_selection(record):
    assert _select((record,)).objects == ()
    with pytest.raises(ValueError, match="not available"):
        _select((record,), ("point",))


@pytest.mark.parametrize("record", (
    _point(depth=99.), _point(depth=104.),
    _interval("point", top_depth=103.001, bottom_depth=104.),
))
def test_outside_range_is_not_relocated(record):
    with pytest.raises(ValueError, match="outside report depth range"):
        _select((record,), ("point",))


def test_track_only_annotation_cannot_become_a_depth_card():
    track = replace(_point(), anchor=ReportAnnotationAnchor.TRACK,
                    track_key="curve:C1", depth=None)
    with pytest.raises(ValueError, match="no depth anchor"):
        _select((track,), ("point",))


@pytest.mark.parametrize("ids", (("missing",), ("point", "point"), ("",)))
def test_unknown_or_duplicate_selection_is_not_silently_dropped(ids):
    with pytest.raises(ValueError):
        _select((_point(),), ids)


def test_foreign_scope_and_duplicate_records_are_rejected_even_when_unselected():
    foreign = _point(scope_id=report_annotation_scope_id("well-b", "dataset-a", "composition-a"))
    with pytest.raises(ValueError, match="another scope"):
        _select((foreign,))
    with pytest.raises(ValueError, match="Ambiguous"):
        _select((_point(), _point()))


@pytest.mark.parametrize("changes", (
    {"depth_axis_id": ""}, {"depth_unit": ""}, {"language": "fr"},
    {"depth_range": DepthInterval(100., 100.)},
))
def test_missing_or_invalid_export_context_is_rejected(changes):
    with pytest.raises(ValueError):
        _select(**changes)


def test_report_boundary_points_and_distinct_axis_context_are_preserved():
    result = _select((_point("top", depth=100.), _point("base", depth=103.)),
                     ("base", "top"), depth_axis_id="tvd-ft", depth_unit="ft")
    assert result.depth_axis_id == "tvd-ft"
    assert result.depth_unit == "ft"
    assert [row.top_depth for row in result.objects] == [103., 100.]


@pytest.mark.parametrize("symbol_id", tuple(AuthorSymbolId))
def test_catalog_symbol_identity_preserved_without_text(symbol_id):
    record = _point(kind=ReportAnnotationKind.SYMBOL, symbol_id=symbol_id,
                    text="", text_i18n={})
    result = _select((record,), ("point",)).objects[0]
    assert result.kind is ReportAnnotationKind.SYMBOL
    assert result.symbol_id is symbol_id
    assert result.text == ""
    assert result.top_depth == result.bottom_depth == 101.125
    assert _select((record,)).objects == ()


def test_symbol_and_text_at_same_depth_keep_independent_identity():
    symbol = _point("symbol", kind=ReportAnnotationKind.SYMBOL,
                    symbol_id=AuthorSymbolId.DIAMOND)
    text = _point("text")
    first, second = _select((symbol, text), ("text", "symbol")).objects
    assert first.symbol_id is None
    assert second.symbol_id is AuthorSymbolId.DIAMOND
    assert first.object_id != second.object_id


@pytest.mark.parametrize("changes", (
    {"kind": ReportAnnotationKind.SYMBOL, "symbol_id": None},
    {"kind": ReportAnnotationKind.SYMBOL, "symbol_id": "unknown"},
    {"kind": ReportAnnotationKind.CALLOUT, "symbol_id": AuthorSymbolId.CIRCLE},
))
def test_invalid_symbol_records_never_enter_projection(changes):
    with pytest.raises(ValueError, match="symbol_id|SYMBOL"):
        _select((_point(**changes),), ("point",))


@pytest.mark.parametrize("changes", (
    {"visible": False}, {"print_enabled": False}, {"depth": 104.},
    {"anchor": ReportAnnotationAnchor.TRACK, "track_key": "curve:C1", "depth": None},
))
def test_symbol_respects_existing_selection_eligibility(changes):
    record = _point(kind=ReportAnnotationKind.SYMBOL, symbol_id=AuthorSymbolId.CROSS,
                    **changes)
    with pytest.raises(ValueError):
        _select((record,), ("point",))


def test_interval_anchored_symbol_retains_original_bounds():
    record = _interval(kind=ReportAnnotationKind.SYMBOL,
                       symbol_id=AuthorSymbolId.SQUARE)
    result = _select((record,), ("interval",)).objects[0]
    assert result.anchor is ReportAnnotationAnchor.INTERVAL
    assert result.symbol_id is AuthorSymbolId.SQUARE
    assert (result.top_depth, result.bottom_depth) == (99.75, 101.125)

@pytest.mark.parametrize("language, text", (("ru", "Описание"), ("kk", "Сипаттама"), ("en", "Description")))
def test_catalog_lists_only_eligible_depth_objects_without_selecting_them(language, text):
    records = (
        _point("hidden", visible=False),
        _interval("span"),
        _point(),
        _point("outside", depth=104.),
        _point("no-print", print_enabled=False),
        _point("track", anchor=ReportAnnotationAnchor.TRACK, track_key="curve:C1", depth=None),
        _point("symbol", kind=ReportAnnotationKind.SYMBOL, symbol_id=AuthorSymbolId.DIAMOND,
               text="", text_i18n={}),
    )
    composition = InterpretationReportComposition(composition_id="composition-a", annotations=records)
    catalog = build_presentation_annotation_catalog(
        composition, well_id="well-a", dataset_id="dataset-a", depth_axis_id="lag-md",
        depth_unit="m", depth_range=DepthInterval(100., 103.), language=language,
    )
    assert [item.annotation_id for item in catalog.objects] == ["span", "point", "symbol"]
    assert catalog.objects[0].top_depth == 99.75
    assert catalog.objects[1].text == text
    assert catalog.objects[2].symbol_id is AuthorSymbolId.DIAMOND
    assert _select(records, ids=()).objects == ()
    with pytest.raises(ValueError, match="Unique explicit annotation IDs"):
        _select(records, ids=None)


@pytest.mark.parametrize("records", (
    (_point(), _point()),
    (_point(scope_id="wrong-well"),),
))
def test_catalog_does_not_hide_invalid_scope_or_duplicate_ids(records):
    with pytest.raises(ValueError):
        build_presentation_annotation_catalog(
            InterpretationReportComposition(composition_id="composition-a", annotations=records),
            well_id="well-a", dataset_id="dataset-a", depth_axis_id="lag-md",
            depth_unit="m", depth_range=DepthInterval(100., 103.), language="en",
        )
