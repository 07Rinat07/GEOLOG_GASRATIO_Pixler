"""Shared presentation selection uses original authored report objects only."""
from dataclasses import FrozenInstanceError, replace

import pytest

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.report_annotations import (
    ReportAnnotationAnchor, ReportAnnotationKind, ReportAnnotationRecord,
    report_annotation_scope_id,
)
from geoworkbench.domain.report_composition import InterpretationReportComposition
from geoworkbench.services.interpretation_presentation_annotations import (
    select_presentation_annotations,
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
