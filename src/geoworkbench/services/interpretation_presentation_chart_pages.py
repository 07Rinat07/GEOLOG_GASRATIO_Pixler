"""Bind page navigation to the chart captured for the same approved review."""

from __future__ import annotations

from dataclasses import dataclass

from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation_legacy import HydrocarbonInterpretationReport
from geoworkbench.services.interpretation_presentation_annotation_handoff import PresentationTarget
from geoworkbench.services.interpretation_presentation_candidate_source import PresentationCandidateReport
from geoworkbench.services.interpretation_presentation_chart_capture import (
    PresentationChartCapture,
    capture_presentation_chart,
)
from geoworkbench.services.interpretation_presentation_chart_overlays import (
    PresentationChartLayout,
    layout_presentation_chart,
)
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect
from geoworkbench.services.interpretation_presentation_content import ConfirmedPresentationContent
from geoworkbench.services.interpretation_presentation_legacy_alignment import (
    ConfirmedPresentationLegacyAlignment,
)
from geoworkbench.services.interpretation_presentation_page_map import (
    PresentationCardPagination, PresentationNarrativePagination,
    PresentationObjectNavigation,
    PresentationPage,
    build_presentation_page_map,
)


@dataclass(frozen=True, slots=True)
class PresentationChartPage:
    page: PresentationPage
    chart: PresentationChartLayout | None


@dataclass(frozen=True, slots=True)
class PresentationChartPages:
    capture: PresentationChartCapture
    pages: tuple[PresentationChartPage, ...]
    navigation: tuple[PresentationObjectNavigation, ...]


def prepare_presentation_chart_pages(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    confirmation: ConfirmedPresentationContent,
    *,
    active_confirmation: ConfirmedPresentationContent | None,
    target: PresentationTarget,
    report_source: PresentationCandidateReport | None,
    overview_rows_per_page: int,
    card_paginations: tuple[PresentationCardPagination, ...],
    narrative_paginations: tuple[PresentationNarrativePagination, ...] = (),
    overview_viewport: PlacementRect,
    card_viewport: PlacementRect,
    legacy_alignment: ConfirmedPresentationLegacyAlignment | None = None,
    active_legacy_alignment: ConfirmedPresentationLegacyAlignment | None = None,
) -> PresentationChartPages:
    """Build chart placements and selected highlights for all planned pages.

    Render once from the confirmed content. Use the page map's object order
    and navigation even when an object's highlight lies outside the chart.
    A later export must still validate the live review before publishing.
    """
    page_map = build_presentation_page_map(
        confirmation.review.data,
        overview_rows_per_page=overview_rows_per_page,
        card_paginations=card_paginations, narrative_paginations=narrative_paginations,
    )
    capture = capture_presentation_chart(
        session, report, confirmation,
        active_confirmation=active_confirmation,
        target=target,
        report_source=report_source,
        legacy_alignment=legacy_alignment,
        active_legacy_alignment=active_legacy_alignment,
    )
    overview = layout_presentation_chart(capture, overview_viewport)
    overview_overlays = {overlay.object_id: overlay for overlay in overview.overlays}
    card = layout_presentation_chart(capture, card_viewport) if page_map.navigation else None
    card_overlays = {overlay.object_id: overlay for overlay in card.overlays} if card else {}

    pages = []
    for page in page_map.pages:
        chart = None
        if page.kind == "overview":
            chart = PresentationChartLayout(
                overview.placement, tuple(overview_overlays[key] for key in page.object_ids),
            )
        elif page.kind == "card":
            assert card is not None
            chart = PresentationChartLayout(
                card.placement, tuple(card_overlays[key] for key in page.object_ids),
            )
        pages.append(PresentationChartPage(page, chart))

    return PresentationChartPages(capture, tuple(pages), page_map.navigation)
