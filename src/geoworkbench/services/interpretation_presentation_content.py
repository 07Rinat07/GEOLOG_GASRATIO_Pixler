"""Combined selected content review for future PPTX and interactive PDF.

The operator must see this exact content and explicitly confirm the target.
The payload contains only selected interval/annotation objects and requested
exact-row measurements and effective document presentation settings. For selected
gas candidates it also checks their pre-calculation source.
It does not establish historical geological alignment, document identity authenticity
or chart authorization.
It is not a complete writer snapshot.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.models import IndexType
from geoworkbench.domain.report_annotations import ReportAnnotationAnchor
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation_legacy import (
    HydrocarbonInterpretationReport,
    project_manual_interpretation_intervals,
)
from geoworkbench.services.interpretation_presentation_annotation_handoff import (
    PresentationAnnotationReview,
    PresentationTarget,
    prepare_presentation_annotation_review,
    validate_presentation_annotation_review,
)
from geoworkbench.services.interpretation_presentation_annotations import (
    PresentationAnnotation,
)
from geoworkbench.services.interpretation_presentation_candidate_source import (
    PresentationCandidateReport,
    validate_presentation_candidate_report,
)
from geoworkbench.services.interpretation_presentation_document_scope import (
    PresentationDocumentScope,
    project_presentation_document_scope,
)
from geoworkbench.services.interpretation_presentation_intervals import (
    PresentationReportInterval,
    build_presentation_interval_catalog,
    select_presentation_intervals,
)
from geoworkbench.services.interpretation_presentation_points import (
    PresentationPointReview,
    review_presentation_point_measurements,
)
from geoworkbench.services.interpretation_presentation_source import (
    PresentationMeasurementSource,
    capture_presentation_measurement_source,
    validate_presentation_measurement_source,
)


@dataclass(frozen=True, slots=True)
class PresentationPointRequest:
    annotation_id: str
    curve_keys: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PresentationAnnotationCard:
    annotation: PresentationAnnotation
    requested_curve_keys: tuple[str, ...] = ()
    measurements: PresentationPointReview | None = None

    @property
    def object_id(self) -> str:
        return self.annotation.object_id


@dataclass(frozen=True, slots=True)
class PresentationContentData:
    target: PresentationTarget
    well_id: str
    dataset_id: str
    axis_id: str
    axis_type: IndexType
    depth_unit: str
    report_generated_at: str
    depth_range: DepthInterval
    language: str
    objects: tuple[PresentationReportInterval | PresentationAnnotationCard, ...]
    document_scope: PresentationDocumentScope


@dataclass(frozen=True, slots=True, eq=False)
class PresentationContentReview:
    data: PresentationContentData
    _source: PresentationMeasurementSource = field(repr=False)
    _annotation_review: PresentationAnnotationReview = field(repr=False)
    _interval_ids: tuple[str, ...] = field(repr=False)
    _point_requests: tuple[PresentationPointRequest, ...] = field(repr=False)
    _candidate_report: PresentationCandidateReport | None = field(repr=False)


@dataclass(frozen=True, slots=True, eq=False)
class ConfirmedPresentationContent:
    review: PresentationContentReview


def _point_request_map(
    requests: tuple[PresentationPointRequest, ...],
    selected: tuple[PresentationAnnotation, ...],
) -> dict[str, tuple[str, ...]]:
    if not isinstance(requests, tuple):
        raise ValueError("Explicit tuple of point requests required")
    points = {row.annotation_id for row in selected if row.anchor is ReportAnnotationAnchor.DEPTH}
    result: dict[str, tuple[str, ...]] = {}
    for request in requests:
        if (
            not isinstance(request, PresentationPointRequest)
            or not isinstance(request.annotation_id, str)
            or request.annotation_id not in points
            or request.annotation_id in result
            or not isinstance(request.curve_keys, tuple)
            or not request.curve_keys
            or any(not isinstance(key, str) or not key.strip() for key in request.curve_keys)
            or len(set(request.curve_keys)) != len(request.curve_keys)
        ):
            raise ValueError("Point requests must identify unique selected depth annotations and curves")
        result[request.annotation_id] = request.curve_keys
    return result


def _validate_live_authored_intervals(
    session: ProjectSession, report: HydrocarbonInterpretationReport,
) -> None:
    well = session.current_well
    if well is None or project_manual_interpretation_intervals(
        well, analysis_interval=report.analysis_depth_interval,
    ) != report.manual_intervals:
        raise ValueError("Authored interpretation intervals changed; refresh the report")


def _project_content(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    source: PresentationMeasurementSource,
    annotation_review: PresentationAnnotationReview,
    interval_ids: tuple[str, ...],
    point_requests: tuple[PresentationPointRequest, ...],
    candidate_report: PresentationCandidateReport | None,
) -> PresentationContentData:
    validate_presentation_annotation_review(session, report, annotation_review)
    selection = annotation_review.selection
    document_scope = project_presentation_document_scope(session, report, selection.language)
    catalog = build_presentation_interval_catalog(report, selection.depth_range)
    intervals = select_presentation_intervals(catalog, interval_ids)
    has_authored_intervals = any(interval.source == "authored_interval" for interval in intervals)
    if has_authored_intervals:
        _validate_live_authored_intervals(session, report)
    requested = _point_request_map(point_requests, selection.objects)
    has_candidates = any(interval.source == "method_candidate" for interval in intervals)
    if has_candidates:
        validate_presentation_candidate_report(session, report, candidate_report)
    objects: list[PresentationReportInterval | PresentationAnnotationCard] = list(intervals)
    for annotation in selection.objects:
        keys = requested.get(annotation.annotation_id, ())
        measurement = None
        if keys:
            measurement = review_presentation_point_measurements(
                session, report, source, depth_axis_id=selection.depth_axis_id,
                depth_unit=selection.depth_unit, requested_depth=annotation.top_depth,
                curve_keys=keys,
            )
        objects.append(PresentationAnnotationCard(annotation, keys, measurement))
    # Recheck after projection, including full selected annotation records.
    validate_presentation_annotation_review(session, report, annotation_review)
    validate_presentation_measurement_source(session, report, source)
    if has_authored_intervals:
        _validate_live_authored_intervals(session, report)
    if len({obj.object_id for obj in objects}) != len(objects):
        raise ValueError("Ambiguous presentation object ID")
    if has_candidates:
        validate_presentation_candidate_report(session, report, candidate_report)
    if project_presentation_document_scope(session, report, selection.language) != document_scope:
        raise ValueError("Reviewed presentation content changed")
    return PresentationContentData(
        annotation_review.target, source.depth.well_id, source.depth.dataset_id,
        source.depth.axis_id, source.depth.axis_type, source.depth.depth_unit,
        report.generated_at, selection.depth_range, selection.language, tuple(objects),
        document_scope,
    )


def prepare_presentation_content_review(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    *,
    target: PresentationTarget,
    depth_range: DepthInterval,
    language: str,
    interval_ids: tuple[str, ...],
    annotation_ids: tuple[str, ...],
    point_requests: tuple[PresentationPointRequest, ...] = (),
    candidate_report: PresentationCandidateReport | None = None,
) -> PresentationContentReview:
    """Prepare a common review in interval-selection then annotation-selection order."""
    source = capture_presentation_measurement_source(session, report)
    annotations = prepare_presentation_annotation_review(
        session, report, target=target, depth_range=depth_range, language=language,
        selected_annotation_ids=annotation_ids, source=source,
    )
    data = _project_content(
        session, report, source, annotations, interval_ids, point_requests, candidate_report,
    )
    return PresentationContentReview(
        data, source, annotations, interval_ids, point_requests, candidate_report,
    )


def validate_presentation_content_review(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    review: PresentationContentReview,
) -> None:
    if not isinstance(review, PresentationContentReview):
        raise ValueError("Prepared combined presentation review required")
    current = _project_content(
        session, report, review._source, review._annotation_review,
        review._interval_ids, review._point_requests, review._candidate_report,
    )
    if current != review.data:
        raise ValueError("Reviewed presentation content changed")


def confirm_presentation_content(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    review: PresentationContentReview,
) -> ConfirmedPresentationContent:
    """Call only after explicit operator confirmation of the entire review."""
    validate_presentation_content_review(session, report, review)
    return ConfirmedPresentationContent(review)


def verified_presentation_content_handoff(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    confirmation: ConfirmedPresentationContent,
    *,
    active_confirmation: ConfirmedPresentationContent | None,
    target: PresentationTarget,
) -> PresentationContentData:
    """Verify this active combined approval, not a prior annotation approval."""
    if (
        not isinstance(confirmation, ConfirmedPresentationContent)
        or confirmation is not active_confirmation
    ):
        raise ValueError("Combined presentation confirmation is not active")
    if confirmation.review.data.target != target:
        raise ValueError("Combined presentation confirmation has a different output target")
    validate_presentation_content_review(session, report, confirmation.review)
    return confirmation.review.data
