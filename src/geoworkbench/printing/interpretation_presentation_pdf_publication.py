"""Publish a staged interactive PDF and the passport of its final bytes."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path

from geoworkbench.printing.interpretation_presentation_pdf_writer import finalize_presentation_pdf
from geoworkbench.services.interpretation_presentation_chart_pages import PresentationChartPages
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect
from geoworkbench.services.report_output_transaction import (
    ReportOutputTransactionResult,
    execute_report_output_transaction,
)
from geoworkbench.services.report_passport import ReportKind, ReportPassport


PRESENTATION_LINK_NAVIGATION = ("presentation_mode", "link-navigation")


def publish_presentation_pdf(
    output: str | Path,
    rendered_pdf: bytes,
    layout: PresentationChartPages,
    passport: ReportPassport,
    *,
    overview_rows: Mapping[str, PlacementRect],
    card_return_areas: Mapping[int, PlacementRect],
    validate_current_review: Callable[[], None],
    overwrite: bool = False,
) -> ReportOutputTransactionResult:
    """Publish only if the caller's live review check still passes.

    The caller builds the passport and supplies a validator for its current
    report, source and approval. The transaction signs the finalized PDF.
    """
    target = Path(output)
    if target.suffix.casefold() != ".pdf":
        raise ValueError("Interactive presentation output must be a PDF")
    capture = layout.capture
    geometry = capture.geometry
    interval = passport.interval
    if (
        passport.report_kind is not ReportKind.INTERPRETATION
        or passport.render.output_format != "pdf"
        or PRESENTATION_LINK_NAVIGATION not in passport.render.options
        or (passport.well_id, passport.dataset_id, passport.language)
        != (capture.well_id, capture.dataset_id, capture.language)
        or interval is None
        or (interval.index_id, interval.index_type, interval.unit, interval.start, interval.end)
        != (capture.axis_id, capture.axis_type.value, geometry.depth_unit, geometry.top_depth, geometry.bottom_depth)
    ):
        raise ValueError("Report passport does not match the interactive presentation layout")

    def produce(staged: Path) -> Path:
        result = finalize_presentation_pdf(
            rendered_pdf, layout, overview_rows=overview_rows, card_return_areas=card_return_areas,
        )
        staged.write_bytes(result)
        return staged

    return execute_report_output_transaction(
        target, produce, passport, overwrite=overwrite,
        validate_before_publish=validate_current_review,
    )
