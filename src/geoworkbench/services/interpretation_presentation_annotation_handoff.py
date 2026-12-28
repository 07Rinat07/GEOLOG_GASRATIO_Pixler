"""Explicit, target-bound confirmation of reviewed presentation annotations.

This is an export-local handoff, not a persisted approval, geological diagnosis,
or validation of historical annotation alignment. The caller must display the
review on the identified current axis, obtain explicit operator confirmation,
and keep the current confirmation (or None after revocation). It must separately
establish report freshness before preparation and verify other export evidence.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from hashlib import sha256
from math import isfinite
from numbers import Real
from typing import Literal

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.report_annotations import report_annotation_to_dict
from geoworkbench.domain.report_composition import DEFAULT_INTERPRETATION_REPORT_COMPOSITION
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation_legacy import (
    HydrocarbonInterpretationReport,
)
from geoworkbench.services.interpretation_presentation_annotations import (
    PresentationAnnotationSelection, build_presentation_annotation_catalog,
    select_presentation_annotations,
)
from geoworkbench.services.interpretation_presentation_source import (
    PresentationMeasurementSource,
    PresentationSourceChanged,
    capture_presentation_measurement_source,
    validate_presentation_measurement_source,
)


PresentationTarget = Literal["pptx", "interactive_pdf"]


@dataclass(frozen=True, slots=True, eq=False)
class PresentationAnnotationReview:
    target: PresentationTarget
    selection: PresentationAnnotationSelection
    _source: PresentationMeasurementSource = field(repr=False)
    _annotation_sha256: str = field(repr=False)


@dataclass(frozen=True, slots=True, eq=False)
class PresentationAnnotationCatalogReview:
    """Unchecked choices only; cannot be passed to a confirmation handoff."""

    _review: PresentationAnnotationReview = field(repr=False)

    @property
    def selection(self) -> PresentationAnnotationSelection:
        return self._review.selection


@dataclass(frozen=True, slots=True, eq=False)
class ConfirmedPresentationAnnotations:
    """One explicit operator confirmation of one reviewed output."""

    review: PresentationAnnotationReview


def _validate_target(target: PresentationTarget) -> None:
    if target not in ("pptx", "interactive_pdf"):
        raise ValueError("Unsupported presentation annotation target")


def _immutable_depth_range(depth_range: DepthInterval) -> DepthInterval:
    if not isinstance(depth_range, DepthInterval):
        raise ValueError("Presentation depth range is required")
    bounds: list[float] = []
    for value in (depth_range.top_depth, depth_range.bottom_depth):
        if isinstance(value, bool) or not isinstance(value, Real):
            raise ValueError("Presentation depth bounds must be real numbers")
        try:
            number = float(value)
        except OverflowError as exc:
            raise ValueError("Presentation depth bounds must be finite") from exc
        if not isfinite(number) or number != value:
            raise ValueError("Presentation depth bounds must be exactly representable")
        bounds.append(number)
    return DepthInterval(bounds[0], bounds[1])


def _project_selection(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    source: PresentationMeasurementSource,
    depth_range: DepthInterval,
    language: str,
    annotation_ids: tuple[str, ...] | None,
) -> tuple[PresentationAnnotationSelection, str]:
    dataset = session.current_dataset
    if dataset is None:
        raise PresentationSourceChanged("Current dataset is missing")
    depth_range = _immutable_depth_range(depth_range)
    analysis = report.analysis_depth_interval
    if analysis is not None and (
        depth_range.top_depth < analysis.top_depth
        or depth_range.bottom_depth > analysis.bottom_depth
    ):
        raise ValueError("Presentation range exceeds report analysis interval")
    # Reuse the actual axis interval rule, including finite sample coverage.
    depth_range.row_mask(dataset)
    composition = session.report_compositions.get(
        source.depth.dataset_id, DEFAULT_INTERPRETATION_REPORT_COMPOSITION,
    )
    if annotation_ids is None:
        selection = build_presentation_annotation_catalog(
            composition, well_id=source.depth.well_id, dataset_id=source.depth.dataset_id,
            depth_axis_id=source.depth.axis_id, depth_unit=source.depth.depth_unit,
            depth_range=depth_range, language=language,
        )
    else:
        selection = select_presentation_annotations(
            composition, well_id=source.depth.well_id, dataset_id=source.depth.dataset_id,
            depth_axis_id=source.depth.axis_id, depth_unit=source.depth.depth_unit,
            depth_range=depth_range, language=language, selected_annotation_ids=annotation_ids,
        )
    # Include complete selected annotation records, not merely their currently
    # displayed text. This catches style, symbol and alternate-language changes.
    records = {
        item.annotation_id.strip(): report_annotation_to_dict(item)
        for item in composition.annotations
    }
    payload = json.dumps(
        [records[item.annotation_id] for item in selection.objects],
        ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    )
    return selection, sha256(payload.encode("utf-8")).hexdigest()


def prepare_presentation_annotation_review(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    *,
    target: PresentationTarget,
    depth_range: DepthInterval,
    language: str,
    selected_annotation_ids: tuple[str, ...],
    source: PresentationMeasurementSource | None = None,
) -> PresentationAnnotationReview:
    """Prepare exact data for operator review; no permission is granted here."""
    if not isinstance(selected_annotation_ids, tuple):
        raise ValueError("Unique explicit annotation IDs required")
    return _prepare_annotation_review(
        session, report, target=target, depth_range=depth_range, language=language,
        annotation_ids=selected_annotation_ids, source=source,
    )


def prepare_presentation_annotation_catalog_review(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    *,
    target: PresentationTarget,
    depth_range: DepthInterval,
    language: str,
) -> PresentationAnnotationCatalogReview:
    """Capture displayed catalog rows and their records for later freshness checks."""
    return PresentationAnnotationCatalogReview(_prepare_annotation_review(
        session, report, target=target, depth_range=depth_range, language=language,
        annotation_ids=None, source=None,
    ))


def validate_presentation_annotation_catalog_review(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    review: PresentationAnnotationCatalogReview,
) -> None:
    if not isinstance(review, PresentationAnnotationCatalogReview):
        raise ValueError("Prepared presentation annotation catalog required")
    validate_presentation_annotation_review(session, report, review._review)


def _prepare_annotation_review(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    *,
    target: PresentationTarget,
    depth_range: DepthInterval,
    language: str,
    annotation_ids: tuple[str, ...] | None,
    source: PresentationMeasurementSource | None,
) -> PresentationAnnotationReview:
    _validate_target(target)
    if source is None:
        source = capture_presentation_measurement_source(session, report)
    else:
        validate_presentation_measurement_source(session, report, source)
    selection, digest = _project_selection(
        session, report, source, depth_range, language, annotation_ids,
    )
    review = PresentationAnnotationReview(target, selection, source, digest)
    validate_presentation_annotation_review(session, report, review)
    return review


def validate_presentation_annotation_review(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    review: PresentationAnnotationReview,
) -> None:
    if not isinstance(review, PresentationAnnotationReview):
        raise ValueError("Prepared presentation annotation review required")
    _validate_target(review.target)
    validate_presentation_measurement_source(session, report, review._source)
    original = review.selection
    current, digest = _project_selection(
        session, report, review._source, original.depth_range, original.language,
        tuple(item.annotation_id for item in original.objects),
    )
    if current != original or digest != review._annotation_sha256:
        raise ValueError("Reviewed presentation annotations changed")
    validate_presentation_measurement_source(session, report, review._source)


def confirm_presentation_annotations(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    review: PresentationAnnotationReview,
) -> ConfirmedPresentationAnnotations:
    """Call only after the operator explicitly approves this exact review."""
    validate_presentation_annotation_review(session, report, review)
    return ConfirmedPresentationAnnotations(review)


def verified_presentation_annotation_handoff(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    confirmation: ConfirmedPresentationAnnotations,
    *,
    active_confirmation: ConfirmedPresentationAnnotations | None,
    target: PresentationTarget,
) -> PresentationAnnotationSelection:
    """Reject revoked/replaced approval, other output target or changed source.

    The caller supplies the active approval from the live owner, not a saved
    copy of the requested approval. Recheck at publication as well as handoff.
    """
    _validate_target(target)
    if (
        not isinstance(confirmation, ConfirmedPresentationAnnotations)
        or confirmation is not active_confirmation
    ):
        raise ValueError("Presentation annotation confirmation is not active")
    if confirmation.review.target != target:
        raise ValueError("Presentation confirmation has a different output target")
    validate_presentation_annotation_review(session, report, confirmation.review)
    return confirmation.review.selection
