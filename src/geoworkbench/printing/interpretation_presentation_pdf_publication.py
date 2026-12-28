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
from geoworkbench.services.report_passport import (
    ReportKind,
    ReportPassport,
    ReportPassportError,
    load_report_passport,
    passport_sidecar_path,
)


PRESENTATION_LINK_NAVIGATION = ("presentation_mode", "link-navigation")


def _validate_replacement(target: Path) -> None:
    """Only replace a complete, verified interactive PDF output pair."""
    sidecar = passport_sidecar_path(target)
    if not target.exists() and not sidecar.exists():
        return
    try:
        previous = load_report_passport(sidecar)
    except ReportPassportError as exc:
        raise ValueError("Choose a new name: the existing interactive PDF pair could not be verified") from exc
    render = previous.get("render")
    artifacts = previous.get("artifacts")
    if (
        previous.get("report_kind") != ReportKind.INTERPRETATION.value
        or not isinstance(render, dict)
        or render.get("output_format") != "pdf"
        or not isinstance(render.get("options"), list)
        or list(PRESENTATION_LINK_NAVIGATION) not in render["options"]
        or not isinstance(artifacts, list)
        or len(artifacts) != 1
        or not isinstance(artifacts[0], dict)
        or artifacts[0].get("file_name") != target.name
    ):
        raise ValueError("Choose a new name: the existing file is not a verified interactive PDF")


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

    def validate_publication() -> None:
        if overwrite:
            _validate_replacement(target)
        validate_current_review()

    return execute_report_output_transaction(
        target, produce, passport, overwrite=overwrite,
        validate_before_publish=validate_publication,
    )
