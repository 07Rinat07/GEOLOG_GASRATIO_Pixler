"""Run link-based PDF export from the operator's current report approval."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from geoworkbench.printing.interpretation_presentation_pdf_publication import (
    presentation_pdf_render_options,
    publish_presentation_pdf,
)
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation_legacy import HydrocarbonInterpretationReport
from geoworkbench.services.interpretation_presentation_candidate_source import PresentationCandidateReport
from geoworkbench.services.interpretation_presentation_chart_pages import (
    PresentationChartPages,
    prepare_presentation_chart_pages,
)
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect
from geoworkbench.services.interpretation_presentation_chart_selection import prepare_presentation_chart_report
from geoworkbench.services.interpretation_presentation_content import ConfirmedPresentationContent
from geoworkbench.services.interpretation_presentation_legacy_alignment import (
    ConfirmedPresentationLegacyAlignment,
)
from geoworkbench.services.interpretation_presentation_page_map import PresentationCardPagination, PresentationNarrativePagination
from geoworkbench.services.report_output_transaction import ReportOverwriteConsent, ReportOutputTransactionResult
from geoworkbench.services.report_passport import (
    ReportKind, ReportPassportBuilder, ReportPassportRequest, ReportRenderSettings,
)


@dataclass(frozen=True, slots=True)
class RenderedPresentationPdfPages:
    pdf: bytes
    overview_rows: Mapping[str, PlacementRect]
    card_return_areas: Mapping[int, PlacementRect]


def export_presentation_pdf(
    output: str | Path,
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    confirmation: ConfirmedPresentationContent,
    *,
    get_active_confirmation: Callable[[], ConfirmedPresentationContent | None],
    report_source: PresentationCandidateReport | None,
    report_name: str,
    overview_rows_per_page: int,
    card_paginations: tuple[PresentationCardPagination, ...],
    narrative_paginations: tuple[PresentationNarrativePagination, ...] = (),
    overview_viewport: PlacementRect,
    card_viewport: PlacementRect,
    render_pages: Callable[[PresentationChartPages], RenderedPresentationPdfPages],
    legacy_alignment: ConfirmedPresentationLegacyAlignment | None = None,
    get_active_legacy_alignment: Callable[[], ConfirmedPresentationLegacyAlignment | None] | None = None,
    overwrite: bool = False,
    consent: ReportOverwriteConsent | None = None,
) -> ReportOutputTransactionResult:
    """Capture the approved chart, render pages and publish the signed result.

    The renderer draws the static page content and navigation controls. The
    approval getters read the application's current state on every invocation.
    """
    def active_alignment() -> ConfirmedPresentationLegacyAlignment | None:
        return get_active_legacy_alignment() if get_active_legacy_alignment is not None else None

    def verify_live_review() -> None:
        prepare_presentation_chart_report(
            session, report, confirmation, active_confirmation=get_active_confirmation(),
            target="interactive_pdf", report_source=report_source,
            legacy_alignment=legacy_alignment, active_legacy_alignment=active_alignment(),
        )

    layout = prepare_presentation_chart_pages(
        session, report, confirmation, active_confirmation=get_active_confirmation(),
        target="interactive_pdf", report_source=report_source,
        legacy_alignment=legacy_alignment, active_legacy_alignment=active_alignment(),
        overview_rows_per_page=overview_rows_per_page, card_paginations=card_paginations, narrative_paginations=narrative_paginations,
        overview_viewport=overview_viewport, card_viewport=card_viewport,
    )
    rendered = render_pages(layout)
    verify_live_review()
    capture = layout.capture
    passport = ReportPassportBuilder().build(session, ReportPassportRequest(
        report_kind=ReportKind.INTERPRETATION,
        report_name=report_name,
        language=capture.language,
        interval=(capture.geometry.top_depth, capture.geometry.bottom_depth),
        render=ReportRenderSettings(
            renderer="presentation-pdf:1", output_format="pdf",
            options=presentation_pdf_render_options(capture),
        ),
    ))
    return publish_presentation_pdf(
        output, rendered.pdf, layout, passport,
        overview_rows=rendered.overview_rows, card_return_areas=rendered.card_return_areas,
        validate_current_review=verify_live_review, overwrite=overwrite, consent=consent,
    )
