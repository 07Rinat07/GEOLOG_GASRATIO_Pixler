"""Restrict a future presentation's chart input to explicitly reviewed candidates.

The ordinary report renderer draws all candidates in its input and prefers the
report analysis range over a rendering range argument. Never pass the original
report as a presentation chart input. This projection is for chart rendering
only, not a semantic export report or a complete chart authorization. Curve
panels, geological context, annotations, layout and publication still require
their own reviewed scope; manual/point overlays are handled separately.
"""
from __future__ import annotations

from dataclasses import replace

from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation_legacy import (
    HydrocarbonInterpretationReport,
)
from geoworkbench.services.interpretation_presentation_annotation_handoff import (
    PresentationTarget,
)
from geoworkbench.services.interpretation_presentation_candidate_source import (
    PresentationCandidateReport,
    validate_presentation_candidate_report,
)
from geoworkbench.services.interpretation_presentation_content import (
    ConfirmedPresentationContent,
    verified_presentation_content_handoff,
)
from geoworkbench.services.interpretation_presentation_legacy_alignment import (
    ConfirmedPresentationLegacyAlignment,
    verified_presentation_legacy_alignment,
)
from geoworkbench.services.interpretation_presentation_intervals import (
    PresentationReportInterval,
    build_presentation_interval_catalog,
    select_presentation_intervals,
)


def prepare_presentation_chart_report(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    confirmation: ConfirmedPresentationContent,
    *,
    active_confirmation: ConfirmedPresentationContent | None,
    target: PresentationTarget,
    report_source: PresentationCandidateReport | None,
    legacy_alignment: ConfirmedPresentationLegacyAlignment | None = None,
    active_legacy_alignment: ConfirmedPresentationLegacyAlignment | None = None,
) -> HydrocarbonInterpretationReport:
    """Prepare a restricted local render input, without recalculation or mutation.

    Source proof is required even with an empty selection: an overview is not
    proof that the underlying report was generated from the current inputs.
    Refuse reports with gas-context exclusions/audit until their context can
    be explicitly reviewed; manual/annotation overlays are separate.
    Selected legacy objects additionally require active current-axis consent,
    even though their overlays are not yet rendered by this projection.
    The returned copy must not be used as a report or an export approval.
    """
    validate_presentation_candidate_report(session, report, report_source)
    data = verified_presentation_content_handoff(
        session, report, confirmation, active_confirmation=active_confirmation, target=target,
    )
    verified_presentation_legacy_alignment(
        session, report, confirmation, active_content=active_confirmation, target=target,
        confirmation=legacy_alignment, active_alignment=active_legacy_alignment,
    )
    if report.gas_context_events or report.gas_context_audit or report.suppressed_candidates:
        raise ValueError("Presentation chart gas context requires separate review")
    selected = tuple(
        item for item in data.objects
        if isinstance(item, PresentationReportInterval) and item.source == "method_candidate"
    )
    # Reuse the catalog's original positional IDs, not depth equality or a
    # filtered list index. Equal or overlapping intervals remain distinct.
    catalog = build_presentation_interval_catalog(report, data.depth_range)
    if select_presentation_intervals(catalog, tuple(item.object_id for item in selected)) != selected:
        raise ValueError("Reviewed presentation candidates changed")
    candidates = tuple(
        report.candidates[int(item.object_id.removeprefix("candidate:"))]
        for item in selected
    )
    projected = replace(
        report, candidates=candidates, manual_intervals=(),
        suppressed_candidates=(), gas_context_events=(), gas_context_audit=(),
        analysis_depth_interval=data.depth_range,
    )
    validate_presentation_candidate_report(session, report, report_source)
    verified_presentation_legacy_alignment(
        session, report, confirmation, active_content=active_confirmation, target=target,
        confirmation=legacy_alignment, active_alignment=active_legacy_alignment,
    )
    return projected
