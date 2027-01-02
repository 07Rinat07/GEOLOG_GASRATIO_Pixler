"""Publish a staged interactive PDF and the passport of its final bytes."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from hashlib import sha256
from json import dumps
from pathlib import Path

from geoworkbench.printing.interpretation_presentation_pdf_writer import finalize_presentation_pdf
from geoworkbench.services.interpretation_presentation_chart_capture import PresentationChartCapture
from geoworkbench.services.interpretation_presentation_chart_pages import PresentationChartPages
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect
from geoworkbench.services.interpretation_presentation_content import PresentationAnnotationCard
from geoworkbench.services.interpretation_presentation_intervals import PresentationReportInterval
from geoworkbench.services.interpretation_presentation_document_text import presentation_narratives
from geoworkbench.services.interpretation_presentation_legacy_alignment import (
    presentation_legacy_alignment_rows,
)
from geoworkbench.services.report_output_transaction import (
    ReportOverwriteConsent,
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


def presentation_render_options(capture: PresentationChartCapture) -> tuple[tuple[str, str], ...]:
    """Record selected objects, explicit point requests and verified legacy-axis consent.

    This is current-axis operator acceptance, not proof of historical alignment
    or a persistent authorization. Old passports remain readable.
    """
    options: tuple[tuple[str, str], ...] = (
        PRESENTATION_LINK_NAVIGATION,
        ("selected_object_ids", dumps([item.object_id for item in capture.objects], ensure_ascii=False)),
    )
    narratives = presentation_narratives(capture.document_scope, capture.language)
    if narratives:
        options += (("reviewed_narratives", dumps([
            {"kind": section.kind, "sha256": sha256(section.text.encode("utf-8")).hexdigest()}
            for section in narratives
        ], ensure_ascii=False, sort_keys=True)),)
    point_requests = []
    for item in capture.objects:
        if not isinstance(item, PresentationAnnotationCard) or not item.requested_curve_keys:
            continue
        measurement = item.measurements
        if measurement is None:
            raise ValueError("Selected point channels have no reviewed measurement status")
        point_requests.append({
            "object_id": item.object_id,
            "curve_keys": item.requested_curve_keys,
            "status": measurement.status,
            "requested_depth": measurement.requested_depth,
            "actual_depth": measurement.actual_depth,
            "row_index": measurement.row_index,
        })
    if point_requests:
        options += (("point_measurement_requests", dumps(
            point_requests, ensure_ascii=False, sort_keys=True, allow_nan=False,
        )),)
    expected_rows = presentation_legacy_alignment_rows(capture.objects)
    bounds = {
        item.object_id: (
            (item.top_depth, item.bottom_depth) if isinstance(item, PresentationReportInterval)
            else (item.annotation.top_depth, item.annotation.bottom_depth)
        )
        for item in capture.objects
    }

    alignment = capture.legacy_alignment
    if not expected_rows:
        if alignment is not None:
            raise ValueError("Unexpected presentation legacy alignment")
        return options
    geometry = capture.geometry
    if (
        alignment is None or alignment.historical_axis_known is not False
        or alignment.rows != expected_rows
        or (alignment.target, alignment.well_id, alignment.dataset_id, alignment.axis_id,
            alignment.axis_type, alignment.depth_unit, alignment.depth_range.top_depth,
            alignment.depth_range.bottom_depth)
        != (capture.target, capture.well_id, capture.dataset_id, capture.axis_id, capture.axis_type,
            geometry.depth_unit, geometry.top_depth, geometry.bottom_depth)
    ):
        raise ValueError("Presentation legacy alignment does not match the selected objects")

    payload = {
        "mode": "operator-confirmed-current-axis-without-conversion",
        "historical_axis_known": False,
        "target": alignment.target,
        "well_id": alignment.well_id,
        "dataset_id": alignment.dataset_id,
        "axis_id": alignment.axis_id,
        "axis_type": alignment.axis_type.value,
        "depth_unit": alignment.depth_unit,
        "depth_range": [alignment.depth_range.top_depth, alignment.depth_range.bottom_depth],
        "rows": [
            {
                "object_id": row.object_id,
                "source": row.source,
                "record_id": row.record_id,
                "interpretation_id": row.interpretation_id,
                "original_top": row.original_top,
                "original_bottom": row.original_bottom,
                "report_top": bounds[row.object_id][0],
                "report_bottom": bounds[row.object_id][1],
            }
            for row in alignment.rows
        ],
    }
    return options + (("legacy_axis_alignment", dumps(
        payload, ensure_ascii=False, sort_keys=True, allow_nan=False,
    )),)



def presentation_pdf_render_options(capture: PresentationChartCapture) -> tuple[tuple[str, str], ...]:
    """Keep the existing PDF API; both linked formats share the provenance contract."""
    return presentation_render_options(capture)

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
    consent: ReportOverwriteConsent | None = None,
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
        capture.target != "interactive_pdf"
        or passport.report_kind is not ReportKind.INTERPRETATION
        or passport.render.output_format != "pdf"
        or passport.render.options != presentation_pdf_render_options(capture)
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
        validate_before_publish=validate_publication, single_file_only=True, consent=consent,
    )
