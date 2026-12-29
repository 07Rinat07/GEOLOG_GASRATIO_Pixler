"""Capture a verified gas-only presentation chart, not an export authorization.

The ordinary renderer also supports geology and annotations. Until their
rendered scope is reviewed independently, do not silently render or omit
requested geology. Selected authored overlays remain a separate stage.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

from geoworkbench.domain.models import IndexType
from geoworkbench.domain.report_composition import ReportTrackVisibility
from geoworkbench.printing.hydrocarbon_interpretation_chart import (
    InterpretationChartPlotGeometry,
    render_hydrocarbon_interpretation_chart,
)
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation_legacy import HydrocarbonInterpretationReport
from geoworkbench.services.interpretation_presentation_annotation_handoff import PresentationTarget
from geoworkbench.services.interpretation_presentation_candidate_source import PresentationCandidateReport
from geoworkbench.services.interpretation_presentation_chart_selection import prepare_presentation_chart_report
from geoworkbench.services.interpretation_presentation_content import (
    ConfirmedPresentationContent, PresentationAnnotationCard,
)
from geoworkbench.services.interpretation_presentation_document_scope import PresentationDocumentScope
from geoworkbench.services.interpretation_presentation_intervals import PresentationReportInterval
from geoworkbench.services.interpretation_presentation_legacy_alignment import (
    ConfirmedPresentationLegacyAlignment, PresentationLegacyAlignmentData,
    verified_presentation_legacy_alignment,
)
from geoworkbench.services.localization import AppLanguage


@dataclass(frozen=True, slots=True)
class PresentationChartCapture:
    data_uri: str
    geometry: InterpretationChartPlotGeometry
    well_id: str
    dataset_id: str
    axis_id: str
    axis_type: IndexType
    target: PresentationTarget
    language: str
    objects: tuple[PresentationReportInterval | PresentationAnnotationCard, ...]
    document_scope: PresentationDocumentScope
    legacy_alignment: PresentationLegacyAlignmentData | None = None


def capture_presentation_chart(
    session: ProjectSession, report: HydrocarbonInterpretationReport,
    confirmation: ConfirmedPresentationContent, *,
    active_confirmation: ConfirmedPresentationContent | None,
    target: PresentationTarget,
    report_source: PresentationCandidateReport | None,
    legacy_alignment: ConfirmedPresentationLegacyAlignment | None = None,
    active_legacy_alignment: ConfirmedPresentationLegacyAlignment | None = None,
) -> PresentationChartCapture:
    """Bind actual rendered plot bounds to reviewed source, range and scope."""
    def verified_projection() -> HydrocarbonInterpretationReport:
        return prepare_presentation_chart_report(
            session, report, confirmation, active_confirmation=active_confirmation,
            target=target, report_source=report_source, legacy_alignment=legacy_alignment,
            active_legacy_alignment=active_legacy_alignment,
        )

    projected = verified_projection()
    data = confirmation.review.data
    scope = data.document_scope
    dataset, well = session.current_dataset, session.current_well
    if dataset is None or well is None:
        raise ValueError("Presentation chart requires the active dataset")
    visibility = (scope.cuttings, scope.lba)
    if ReportTrackVisibility.SHOW in visibility or (
        well.cuttings and ReportTrackVisibility.AUTO in visibility
    ):
        raise ValueError("Presentation chart geology requires separate review")
    rendered = render_hydrocarbon_interpretation_chart(
        projected, dataset, AppLanguage(data.language),
        legend_mode=scope.legend_mode, chart_panels=scope.chart_panels,
        presentation_layout=True,
    )
    # Revalidate the live content and source after rendering, not only before.
    verified_projection()
    alignment = verified_presentation_legacy_alignment(
        session, report, confirmation, active_content=active_confirmation, target=target,
        confirmation=legacy_alignment, active_alignment=active_legacy_alignment,
    )
    geometry = rendered.geometry
    if (
        geometry is None or not rendered.data_uri.startswith("data:image/png;base64,")
        or not all(isfinite(v) for v in (
            geometry.plot_left, geometry.plot_top, geometry.plot_right, geometry.plot_bottom,
        ))
        or not 0 <= geometry.plot_left < geometry.plot_right <= geometry.image_width
        or not 0 <= geometry.plot_top < geometry.plot_bottom <= geometry.image_height
        or (geometry.top_depth, geometry.bottom_depth, geometry.depth_unit)
        != (data.depth_range.top_depth, data.depth_range.bottom_depth, data.depth_unit)
    ):
        raise ValueError("Presentation chart has no verified plot geometry")
    return PresentationChartCapture(
        rendered.data_uri, geometry, data.well_id, data.dataset_id, data.axis_id,
        data.axis_type, target, data.language, data.objects, data.document_scope, alignment,
    )
