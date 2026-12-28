"""Read-only selection of authored depth annotations for presentation exports.

First slice of the shared PPTX/PDF contract. The caller supplies the already
reviewed export context. Legacy report annotations have no independent axis
ID; this function does not certify their alignment or live source freshness.
It does not read measurements, confer geological approval or write files.
"""
from __future__ import annotations

from dataclasses import dataclass

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.localized_content import localized_text, normalize_content_language
from geoworkbench.domain.report_annotations import (
    ReportAnnotationAnchor,
    ReportAnnotationKind,
    ReportAnnotationRecord,
    report_annotation_scope_id,
    validate_report_annotation,
)
from geoworkbench.domain.report_author_symbols import AuthorSymbolId
from geoworkbench.domain.report_composition import (
    InterpretationReportComposition,
    ensure_report_composition_id,
)


@dataclass(frozen=True, slots=True)
class PresentationAnnotation:
    """Original coordinates and authored text, never inferred measurements."""

    object_id: str
    annotation_id: str
    kind: ReportAnnotationKind
    anchor: ReportAnnotationAnchor
    top_depth: float
    bottom_depth: float
    text: str
    track_key: str | None
    symbol_id: AuthorSymbolId | None = None


@dataclass(frozen=True, slots=True)
class PresentationAnnotationSelection:
    """Export-local selection; not a persisted project or approval record."""

    scope_id: str
    depth_axis_id: str
    depth_unit: str
    depth_range: DepthInterval
    language: str
    objects: tuple[PresentationAnnotation, ...]


def select_presentation_annotations(
    composition: InterpretationReportComposition,
    *,
    well_id: str,
    dataset_id: str,
    depth_axis_id: str,
    depth_unit: str,
    depth_range: DepthInterval,
    language: str,
    selected_annotation_ids: tuple[str, ...],
) -> PresentationAnnotationSelection:
    """Select only explicit, visible, print-enabled depth objects in report scope.

    Preserve selection order, full original bounds (including intervals crossing
    the visible range), independent IDs for coincident objects, and validated
    author symbol identity (even without accompanying text). Track-only
    annotations cannot become depth cards. Unknown, ambiguous or ineligible
    selections fail rather than silently drop or substitute an object.
    A later export adapter must independently bind the context to the live
    report/axis and recheck the operator's permission before publication.
    """
    if (
        not isinstance(selected_annotation_ids, tuple)
        or any(not isinstance(item, str) or not item.strip() for item in selected_annotation_ids)
        or len(set(selected_annotation_ids)) != len(selected_annotation_ids)
    ):
        raise ValueError("Unique explicit annotation IDs required")
    return _project_presentation_annotations(
        composition, well_id=well_id, dataset_id=dataset_id, depth_axis_id=depth_axis_id,
        depth_unit=depth_unit, depth_range=depth_range, language=language,
        selected_annotation_ids=selected_annotation_ids,
    )


def build_presentation_annotation_catalog(
    composition: InterpretationReportComposition,
    *,
    well_id: str,
    dataset_id: str,
    depth_axis_id: str,
    depth_unit: str,
    depth_range: DepthInterval,
    language: str,
) -> PresentationAnnotationSelection:
    """List eligible unchecked choices in composition order, never grant consent."""
    return _project_presentation_annotations(
        composition, well_id=well_id, dataset_id=dataset_id, depth_axis_id=depth_axis_id,
        depth_unit=depth_unit, depth_range=depth_range, language=language,
        selected_annotation_ids=None,
    )


def _annotation_bounds(item: ReportAnnotationRecord) -> tuple[float, float] | None:
    if item.anchor is ReportAnnotationAnchor.DEPTH:
        assert item.depth is not None
        return item.depth, item.depth
    if item.anchor is ReportAnnotationAnchor.INTERVAL:
        assert item.top_depth is not None and item.bottom_depth is not None
        return item.top_depth, item.bottom_depth
    return None


def _project_presentation_annotations(
    composition: InterpretationReportComposition,
    *,
    well_id: str,
    dataset_id: str,
    depth_axis_id: str,
    depth_unit: str,
    depth_range: DepthInterval,
    language: str,
    selected_annotation_ids: tuple[str, ...] | None,
) -> PresentationAnnotationSelection:
    if not isinstance(composition, InterpretationReportComposition):
        raise ValueError("Report composition required")
    if any(not isinstance(value, str) or not value.strip()
           for value in (well_id, dataset_id, depth_axis_id, depth_unit)):
        raise ValueError("Explicit well, dataset, depth axis and unit required")
    if not isinstance(depth_range, DepthInterval) or (
        isinstance(depth_range.top_depth, bool)
        or isinstance(depth_range.bottom_depth, bool)
        or depth_range.top_depth >= depth_range.bottom_depth
    ):
        raise ValueError("Nonempty report depth range required")
    code = normalize_content_language(language)
    resolved = ensure_report_composition_id(composition, dataset_id)
    scope = report_annotation_scope_id(well_id, dataset_id, resolved.composition_id)
    records: dict[str, ReportAnnotationRecord] = {}
    for raw in resolved.annotations:
        if not isinstance(raw, ReportAnnotationRecord):
            raise ValueError("Invalid report annotation record")
        record = validate_report_annotation(raw)
        if record.scope_id != scope:
            raise ValueError("Report annotation belongs to another scope")
        if record.annotation_id in records:
            raise ValueError("Ambiguous report annotation ID")
        records[record.annotation_id] = record

    if selected_annotation_ids is None:
        eligible: list[str] = []
        for record in records.values():
            bounds = _annotation_bounds(record)
            if (record.visible and record.print_enabled and bounds is not None
                    and bounds[1] >= depth_range.top_depth and bounds[0] <= depth_range.bottom_depth):
                eligible.append(record.annotation_id)
        selected_annotation_ids = tuple(eligible)

    objects: list[PresentationAnnotation] = []
    for identifier in selected_annotation_ids:
        item = records.get(identifier)
        if item is None or not item.visible or not item.print_enabled:
            raise ValueError("Selected annotation is not available for export")
        bounds = _annotation_bounds(item)
        if bounds is None:
            raise ValueError("Selected annotation has no depth anchor")
        top, bottom = bounds
        if bottom < depth_range.top_depth or top > depth_range.bottom_depth:
            raise ValueError("Selected annotation is outside report depth range")
        objects.append(PresentationAnnotation(
            object_id=f"annotation:{identifier}",
            annotation_id=identifier,
            kind=item.kind,
            anchor=item.anchor,
            top_depth=top,
            bottom_depth=bottom,
            text=localized_text(item.text_i18n, code, legacy=item.text),
            track_key=item.track_key,
            symbol_id=item.symbol_id,
        ))
    return PresentationAnnotationSelection(
        scope, depth_axis_id, depth_unit, depth_range, code, tuple(objects),
    )
