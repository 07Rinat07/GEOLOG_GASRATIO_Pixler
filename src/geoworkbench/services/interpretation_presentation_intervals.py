"""Renderer-neutral interval projection for future presentation exports.

Only the standard report's active candidates and authored interpretations
are represented. IDs are local to the exact report revision and original
tuple positions, not persistent geological identifiers. A catalog is review
input, not an approval or a writer payload. Historical manual interval axis
alignment, source freshness and explicit export consent remain caller duties.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from math import isfinite
from numbers import Integral, Real
from typing import Literal

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.models import Well
from geoworkbench.services.fluid_phase_contract import (
    FluidPhaseContract,
    fluid_phase_from_hypothesis,
)
from geoworkbench.services.hydrocarbon_interpretation_legacy import (
    HydrocarbonInterpretationReport,
    project_manual_interpretation_interval_sources,
)


@dataclass(frozen=True, slots=True)
class PresentationAuthoredOrigin:
    """Live raw authored record at review, not historical axis provenance.

    The original bounds are kept apart from the report's clipped coordinates.
    The record has no historical axis ID, and must not be treated as proof
    of alignment or used to draw on a different axis by numerical equality.
    """

    interpretation_id: str
    interval_id: str
    top_depth: float
    bottom_depth: float


@dataclass(frozen=True, slots=True)
class PresentationReportInterval:
    object_id: str
    source: Literal["method_candidate", "authored_interval"]
    top_depth: float
    bottom_depth: float
    label: str
    comment: str = ""
    interpretation_name: str | None = None
    interval_type: str | None = None
    primary_mnemonic: str | None = None
    fluid_hypothesis: str | None = None
    phase: FluidPhaseContract | None = None
    sample_count: int | None = None
    max_robust_z: float | None = None
    authored_origin: PresentationAuthoredOrigin | None = None


@dataclass(frozen=True, slots=True)
class PresentationIntervalCatalog:
    dataset_id: str
    depth_axis_id: str
    depth_unit: str
    report_generated_at: str
    depth_range: DepthInterval
    intervals: tuple[PresentationReportInterval, ...]


def _finite_depth(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("Report interval requires real numeric depths")
    try:
        depth = float(value)
    except OverflowError as exc:
        raise ValueError("Report interval requires finite depths") from exc
    if not isfinite(depth):
        raise ValueError("Report interval requires finite depths")
    return depth


def _bounds(top: float, bottom: float) -> tuple[float, float]:
    top, bottom = _finite_depth(top), _finite_depth(bottom)
    if top > bottom:
        raise ValueError("Report interval has reversed bounds")
    return top, bottom


def _overlaps(top: float, bottom: float, depth_range: DepthInterval) -> bool:
    return top <= depth_range.bottom_depth and bottom >= depth_range.top_depth


def _text(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Report interval requires string text")
    return value


def _optional_score(value: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("Report anomaly score must be numeric")
    score = float(value)
    return score if isfinite(score) else None


def build_presentation_interval_catalog(
    report: HydrocarbonInterpretationReport,
    depth_range: DepthInterval,
) -> PresentationIntervalCatalog:
    """Project existing results without recalculation, clipping or reclassification.

    No suppressed candidates or independent OPUS results are included.
    An authored interval is not evidence of saturation or approved productivity.
    Numeric gas peaks and arbitrary metrics are deliberately omitted until
    their exact source and units can be carried through the shared contract.
    """
    if not isinstance(report, HydrocarbonInterpretationReport):
        raise ValueError("A supported interpretation report is required")
    if report.report_profile != "standard" or report.opus_gasomer is not None:
        raise ValueError("Presentation interval catalog supports standard reports only")
    axis_id = report.depth_axis_id
    if not isinstance(axis_id, str) or not axis_id.strip():
        raise ValueError("An identified report depth axis is required")
    if any(not isinstance(value, str) or not value.strip() for value in (
        report.dataset_id, report.depth_unit, report.generated_at,
    )):
        raise ValueError("An identified report, depth axis and unit are required")
    if not isinstance(depth_range, DepthInterval):
        raise ValueError("Presentation depth range is required")
    top, bottom = _bounds(depth_range.top_depth, depth_range.bottom_depth)
    if top == bottom:
        raise ValueError("Presentation depth range must be nonempty")
    analysis = report.analysis_depth_interval
    if analysis is not None and (
        top < analysis.top_depth or bottom > analysis.bottom_depth
    ):
        raise ValueError("Presentation range exceeds report analysis interval")

    rows: list[PresentationReportInterval] = []
    for index, candidate in enumerate(report.candidates):
        first, last = _bounds(candidate.top_depth, candidate.bottom_depth)
        if not _overlaps(first, last, depth_range):
            continue
        if (
            isinstance(candidate.sample_count, bool)
            or not isinstance(candidate.sample_count, Integral)
            or candidate.sample_count < 0
        ):
            raise ValueError("Invalid candidate sample count")
        hypothesis = _text(candidate.fluid_hypothesis)
        rows.append(PresentationReportInterval(
            object_id=f"candidate:{index}",
            source="method_candidate",
            top_depth=first,
            bottom_depth=last,
            label=_text(candidate.anomaly_strength),
            primary_mnemonic=_text(candidate.primary_mnemonic),
            fluid_hypothesis=hypothesis,
            phase=fluid_phase_from_hypothesis(hypothesis),
            sample_count=int(candidate.sample_count),
            max_robust_z=_optional_score(candidate.max_robust_z),
        ))
    for index, manual in enumerate(report.manual_intervals):
        first, last = _bounds(manual.top_depth, manual.bottom_depth)
        if not _overlaps(first, last, depth_range):
            continue
        rows.append(PresentationReportInterval(
            object_id=f"manual:{index}",
            source="authored_interval",
            top_depth=first,
            bottom_depth=last,
            label=_text(manual.label),
            comment=_text(manual.comment),
            interpretation_name=_text(manual.interpretation_name),
            interval_type=_text(manual.interval_type),
        ))
    return PresentationIntervalCatalog(
        report.dataset_id, axis_id, report.depth_unit,
        report.generated_at, DepthInterval(top, bottom), tuple(rows),
    )


def select_presentation_intervals(
    catalog: PresentationIntervalCatalog,
    selected_ids: tuple[str, ...],
) -> tuple[PresentationReportInterval, ...]:
    """Return only explicitly selected catalog rows, in the requested order."""
    if not isinstance(catalog, PresentationIntervalCatalog):
        raise ValueError("Presentation interval catalog required")
    if (
        not isinstance(selected_ids, tuple)
        or any(not isinstance(value, str) or not value for value in selected_ids)
        or len(set(selected_ids)) != len(selected_ids)
    ):
        raise ValueError("Unique explicit report interval IDs required")
    available = {row.object_id: row for row in catalog.intervals}
    if len(available) != len(catalog.intervals):
        raise ValueError("Ambiguous report interval ID")
    if any(identifier not in available for identifier in selected_ids):
        raise ValueError("Selected report interval is unavailable")
    return tuple(available[identifier] for identifier in selected_ids)


def bind_presentation_authored_origins(
    well: Well | None,
    report: HydrocarbonInterpretationReport,
    selected: tuple[PresentationReportInterval, ...],
) -> tuple[PresentationReportInterval, ...]:
    """Bind selected rows to their live unscoped identity and bounds.

    Preserve report-local IDs and clipped plotting coordinates. Matching
    projected rows alone is insufficient: clipping can hide edits and distinct
    original records can have identical projected coordinates and text.
    """
    if not any(row.source == "authored_interval" for row in selected):
        return selected
    if well is None:
        raise ValueError("Authored interpretation intervals changed; refresh the report")
    sources = project_manual_interpretation_interval_sources(
        well, analysis_interval=report.analysis_depth_interval,
    )
    if tuple(row for _, _, row in sources) != report.manual_intervals:
        raise ValueError("Authored interpretation intervals changed; refresh the report")
    identities = tuple((group.interpretation_id, item.interval_id) for group, item, _ in sources)
    # A duplicate outside the report scope still makes a live source ID ambiguous.
    identity_counts = Counter(
        (group.interpretation_id, item.interval_id)
        for group in well.interpretations.values()
        for item in group.intervals
        if isinstance(group.interpretation_id, str) and isinstance(item.interval_id, str)
    )
    result = []
    for row in selected:
        if row.source != "authored_interval":
            result.append(row)
            continue
        index = int(row.object_id.removeprefix("manual:"))
        group, item, _ = sources[index]
        identity = identities[index]
        if (
            any(not isinstance(value, str) or not value.strip() for value in identity)
            or identity_counts[identity] != 1
        ):
            raise ValueError("Ambiguous authored presentation interval identity")
        top, bottom = _bounds(item.top_depth, item.bottom_depth)
        result.append(replace(row, authored_origin=PresentationAuthoredOrigin(
            group.interpretation_id, item.interval_id, top, bottom,
        )))
    return tuple(result)
