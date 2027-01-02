"""Export seam for a linked presentation from the active, approved report."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from geoworkbench.printing.interpretation_presentation_pptx_package import PptxSlide
from geoworkbench.printing.interpretation_presentation_pptx_publication import (
    LINKED_PPTX_RENDERER, presentation_pptx_render_options, publish_linked_presentation_pptx,
)
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation_legacy import HydrocarbonInterpretationReport
from geoworkbench.services.interpretation_presentation_candidate_source import PresentationCandidateReport
from geoworkbench.services.interpretation_presentation_chart_pages import (
    PresentationChartPages, prepare_presentation_chart_pages,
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


def export_linked_presentation_pptx(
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
    render_slides: Callable[[PresentationChartPages], tuple[PptxSlide, ...]],
    legacy_alignment: ConfirmedPresentationLegacyAlignment | None = None,
    get_active_legacy_alignment: Callable[[], ConfirmedPresentationLegacyAlignment | None] | None = None,
    overwrite: bool = False,
    consent: ReportOverwriteConsent | None = None,
) -> ReportOutputTransactionResult:
    """Render the approved native linked slides and publish the final pair.

    The renderer is responsible for measured text/cards. Current consent and
    source are checked after capture, after the renderer, and just before
    transaction commit. The linked verifier does not allow animation timing.
    """
    def active_alignment() -> ConfirmedPresentationLegacyAlignment | None:
        return get_active_legacy_alignment() if get_active_legacy_alignment is not None else None

    def verify_live_review() -> None:
        prepare_presentation_chart_report(
            session, report, confirmation, active_confirmation=get_active_confirmation(),
            target="pptx", report_source=report_source, legacy_alignment=legacy_alignment,
            active_legacy_alignment=active_alignment(),
        )

    layout = prepare_presentation_chart_pages(
        session, report, confirmation, active_confirmation=get_active_confirmation(),
        target="pptx", report_source=report_source, legacy_alignment=legacy_alignment,
        active_legacy_alignment=active_alignment(),
        overview_rows_per_page=overview_rows_per_page, card_paginations=card_paginations, narrative_paginations=narrative_paginations,
        overview_viewport=overview_viewport, card_viewport=card_viewport,
    )
    verify_live_review()
    slides = render_slides(layout)
    verify_live_review()
    capture = layout.capture
    passport = ReportPassportBuilder().build(session, ReportPassportRequest(
        report_kind=ReportKind.INTERPRETATION, report_name=report_name, language=capture.language,
        interval=(capture.geometry.top_depth, capture.geometry.bottom_depth),
        render=ReportRenderSettings(
            renderer=LINKED_PPTX_RENDERER, output_format="pptx",
            options=presentation_pptx_render_options(capture),
        ),
    ))
    return publish_linked_presentation_pptx(
        output, layout, slides, passport, validate_current_review=verify_live_review, overwrite=overwrite, consent=consent,
    )
