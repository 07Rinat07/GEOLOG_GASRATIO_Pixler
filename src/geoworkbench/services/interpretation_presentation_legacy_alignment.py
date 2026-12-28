"""Explicit operator alignment of legacy authored objects, never historical proof.

Old authored records do not identify their original MD/TVD/TVDSS axis.
Present exact original coordinates with the current axis and ask the operator
to accept them *on this axis* without conversion. This is an in-memory
target-specific review, not a persisted geological record or data correction.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.models import IndexType
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation_legacy import HydrocarbonInterpretationReport
from geoworkbench.services.interpretation_presentation_annotation_handoff import PresentationTarget
from geoworkbench.services.interpretation_presentation_content import (
    ConfirmedPresentationContent, PresentationAnnotationCard, PresentationContentData,
    verified_presentation_content_handoff,
)
from geoworkbench.services.interpretation_presentation_intervals import PresentationReportInterval


@dataclass(frozen=True, slots=True)
class LegacyAlignmentRow:
    object_id: str
    source: Literal["authored_interval", "annotation"]
    record_id: str
    interpretation_id: str | None
    original_top: float
    original_bottom: float


@dataclass(frozen=True, slots=True)
class PresentationLegacyAlignmentData:
    target: PresentationTarget
    well_id: str
    dataset_id: str
    axis_id: str
    axis_type: IndexType
    depth_unit: str
    depth_range: DepthInterval
    rows: tuple[LegacyAlignmentRow, ...]
    historical_axis_known: Literal[False] = False


@dataclass(frozen=True, slots=True, eq=False)
class PresentationLegacyAlignmentReview:
    data: PresentationLegacyAlignmentData
    _content: ConfirmedPresentationContent = field(repr=False)


@dataclass(frozen=True, slots=True, eq=False)
class ConfirmedPresentationLegacyAlignment:
    review: PresentationLegacyAlignmentReview


def presentation_legacy_alignment_rows(
    objects: tuple[PresentationReportInterval | PresentationAnnotationCard, ...],
) -> tuple[LegacyAlignmentRow, ...]:
    """Project exact raw records in selected order, without granting approval."""
    rows = []
    for obj in objects:
        if isinstance(obj, PresentationReportInterval) and obj.source == "authored_interval":
            original = obj.authored_origin
            if original is None:
                raise ValueError("Legacy alignment requires the original authored record")
            rows.append(LegacyAlignmentRow(
                obj.object_id, "authored_interval", original.interval_id,
                original.interpretation_id, original.top_depth, original.bottom_depth,
            ))
        elif isinstance(obj, PresentationAnnotationCard):
            annotation = obj.annotation
            rows.append(LegacyAlignmentRow(
                obj.object_id, "annotation", annotation.annotation_id, None,
                annotation.top_depth, annotation.bottom_depth,
            ))
    return tuple(rows)


def _alignment_data(data: PresentationContentData) -> PresentationLegacyAlignmentData:
    return PresentationLegacyAlignmentData(
        data.target, data.well_id, data.dataset_id, data.axis_id, data.axis_type,
        data.depth_unit, data.depth_range, presentation_legacy_alignment_rows(data.objects),
    )


def prepare_presentation_legacy_alignment(
    session: ProjectSession, report: HydrocarbonInterpretationReport,
    content: ConfirmedPresentationContent, *,
    active_content: ConfirmedPresentationContent | None, target: PresentationTarget,
) -> PresentationLegacyAlignmentReview:
    data = verified_presentation_content_handoff(
        session, report, content, active_confirmation=active_content, target=target,
    )
    return PresentationLegacyAlignmentReview(_alignment_data(data), content)


def confirm_presentation_legacy_alignment(
    session: ProjectSession, report: HydrocarbonInterpretationReport,
    review: PresentationLegacyAlignmentReview, *,
    active_content: ConfirmedPresentationContent | None, target: PresentationTarget,
    accepted_object_ids: tuple[str, ...],
) -> ConfirmedPresentationLegacyAlignment:
    """Call only after operator sees each row and accepts the current axis."""
    if not isinstance(review, PresentationLegacyAlignmentReview):
        raise ValueError("Prepared legacy alignment review required")
    current = prepare_presentation_legacy_alignment(
        session, report, review._content, active_content=active_content, target=target,
    )
    if current.data != review.data:
        raise ValueError("Legacy alignment review changed")
    if not review.data.rows or accepted_object_ids != tuple(row.object_id for row in review.data.rows):
        raise ValueError("Explicit legacy alignment acceptance of every selected object required")
    return ConfirmedPresentationLegacyAlignment(review)


def verified_presentation_legacy_alignment(
    session: ProjectSession, report: HydrocarbonInterpretationReport,
    content: ConfirmedPresentationContent, *,
    active_content: ConfirmedPresentationContent | None, target: PresentationTarget,
    confirmation: ConfirmedPresentationLegacyAlignment | None,
    active_alignment: ConfirmedPresentationLegacyAlignment | None,
) -> PresentationLegacyAlignmentData | None:
    current = prepare_presentation_legacy_alignment(
        session, report, content, active_content=active_content, target=target,
    )
    if not current.data.rows:
        if confirmation is not None or active_alignment is not None:
            raise ValueError("Unexpected legacy alignment confirmation")
        return None
    if (
        not isinstance(confirmation, ConfirmedPresentationLegacyAlignment)
        or confirmation is not active_alignment
        or confirmation.review._content is not content
        or confirmation.review.data != current.data
    ):
        raise ValueError("Active legacy alignment confirmation required for the selected objects")
    return current.data
