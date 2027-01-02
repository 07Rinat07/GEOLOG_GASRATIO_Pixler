"""Transactional publication of the verified, linked-only PPTX mode.

The layout/slide renderer still owns text layout and approved content. This
boundary checks the complete chart/navigation plan, final package and current
approval, and installs the PPTX and its passport as a recoverable pair.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from geoworkbench.printing.interpretation_presentation_pdf_publication import (
    PRESENTATION_LINK_NAVIGATION,
    presentation_render_options,
)
from geoworkbench.printing.interpretation_presentation_pptx_chart import prepare_presentation_pptx_charts
from geoworkbench.printing.interpretation_presentation_pptx_package import (
    PptxHighlight, PptxSlide, PptxText, render_presentation_pptx_package,
)
from geoworkbench.printing.interpretation_presentation_pptx_verify import verify_linked_presentation_pptx
from geoworkbench.services.interpretation_presentation_chart_capture import PresentationChartCapture
from geoworkbench.services.interpretation_presentation_chart_pages import PresentationChartPages
from geoworkbench.services.report_output_transaction import (
    ReportOverwriteConsent,
    ReportOutputTransactionResult, execute_report_output_transaction,
)
from geoworkbench.services.report_passport import (
    ReportKind, ReportPassport, ReportPassportError, load_report_passport, passport_sidecar_path,
)

LINKED_PPTX_RENDERER = "presentation-pptx-linked:1"
PPTX_RETURN_CONTROL_NAME = "return"


def presentation_pptx_overview_row_name(object_id: str) -> str:
    """Bind an editable overview row to the approved stable object ID."""
    return f"row:{object_id}"


def presentation_pptx_render_options(capture: PresentationChartCapture) -> tuple[tuple[str, str], ...]:
    if capture.target != "pptx":
        raise ValueError("PPTX capture required")
    return presentation_render_options(capture)


def _validate_replacement(target: Path) -> None:
    sidecar = passport_sidecar_path(target)
    if not target.exists() and not sidecar.exists():
        return
    try:
        previous = load_report_passport(sidecar)
    except ReportPassportError as exc:
        raise ValueError("Choose a new name: existing PPTX pair could not be verified") from exc
    render = previous.get("render")
    artifacts = previous.get("artifacts")
    if (
        previous.get("report_kind") != ReportKind.INTERPRETATION.value
        or not isinstance(render, dict)
        or render.get("output_format") != "pptx"
        or render.get("renderer") != LINKED_PPTX_RENDERER
        or not isinstance(render.get("options"), list)
        or list(PRESENTATION_LINK_NAVIGATION) not in render["options"]
        or not isinstance(artifacts, list)
        or len(artifacts) != 1
        or not isinstance(artifacts[0], dict)
        or artifacts[0].get("file_name") != target.name
    ):
        raise ValueError("Choose a new name: existing file is not a verified linked PPTX")


def _validate_slides(layout: PresentationChartPages, slides: tuple[PptxSlide, ...]) -> bytes:
    charts = prepare_presentation_pptx_charts(layout)
    if len(slides) != len(charts.slides):
        raise ValueError("PPTX slides do not match the approved page plan")
    destinations = {entry.object_id: entry.first_card_index for entry in layout.navigation}
    for item, chart_slide, slide in zip(layout.pages, charts.slides, slides, strict=True):
        # A renderer may add editable text and controls, but must not replace
        # the approved picture, depth marks or their internal destinations.
        prefix = chart_slide.shapes
        if slide.shapes[:len(prefix)] != prefix:
            raise ValueError("PPTX slides do not preserve the approved chart shapes")
        controls = slide.shapes[len(prefix):]
        if not any(isinstance(shape, PptxText) and shape.text.strip() for shape in controls):
            raise ValueError("PPTX slide has no visible report text")
        page = item.page
        expected: dict[str, int] = {}
        if page.kind == "overview":
            expected = {
                presentation_pptx_overview_row_name(key): destinations[key]
                for key in page.object_ids
            }
        elif page.kind == "card":
            if page.return_overview_index is None:
                raise ValueError("PPTX card has no approved overview")
            expected = {PPTX_RETURN_CONTROL_NAME: page.return_overview_index}
        targets: dict[str, int] = {}
        for index, shape in enumerate(controls):
            if not isinstance(shape, (PptxText, PptxHighlight)):
                raise ValueError("Unexpected non-text PPTX control")
            if item.chart is not None and item.chart.placement.destination.intersection(shape.rect):
                raise ValueError("PPTX controls overlap the approved chart")
            if shape.jump_to is None:
                continue
            # Chart hot spots are already verified in the required prefix.
            # The independent list/return control must be labeled, bound to
            # the exact selected object, and not obscured by another shape.
            if not isinstance(shape, PptxText) or not shape.text.strip():
                raise ValueError("PPTX navigation requires a labeled text control")
            if shape.name in targets or expected.get(shape.name) != shape.jump_to:
                raise ValueError("PPTX navigation control does not match its approved object")
            for other_index, other in enumerate(controls):
                if other_index == index:
                    continue
                if not isinstance(other, (PptxText, PptxHighlight)):
                    raise ValueError("Unexpected non-text PPTX control")
                if shape.rect.intersection(other.rect) and (
                    other.jump_to is not None or isinstance(other, PptxText) or other_index > index
                ):
                    raise ValueError("PPTX navigation control overlaps another control")
            targets[shape.name] = shape.jump_to
        if targets != expected:
            raise ValueError("PPTX visible navigation does not cover the approved destinations")
    return charts.png


def publish_linked_presentation_pptx(
    output: str | Path,
    layout: PresentationChartPages,
    slides: tuple[PptxSlide, ...],
    passport: ReportPassport,
    *,
    validate_current_review: Callable[[], None],
    overwrite: bool = False,
    consent: ReportOverwriteConsent | None = None,
) -> ReportOutputTransactionResult:
    """Write, reopen and fingerprint the final native PPTX before replacement.

    This is a linked-only seam, not a timing/animation verifier. The caller
    must build slides from the confirmed content, name linked overview rows
    via presentation_pptx_overview_row_name and card return links via
    PPTX_RETURN_CONTROL_NAME, and provide a live validator
    for consent, dataset/source and axis after any UI event or dialog.
    """
    target = Path(output)
    if target.suffix.casefold() != ".pptx":
        raise ValueError("Linked presentation output must be a PPTX")
    capture = layout.capture
    geometry, interval = capture.geometry, passport.interval
    if (
        capture.target != "pptx"
        or passport.report_kind is not ReportKind.INTERPRETATION
        or passport.render.output_format != "pptx"
        or passport.render.renderer != LINKED_PPTX_RENDERER
        or passport.render.options != presentation_pptx_render_options(capture)
        or (passport.well_id, passport.dataset_id, passport.language)
        != (capture.well_id, capture.dataset_id, capture.language)
        or interval is None
        or (interval.index_id, interval.index_type, interval.unit, interval.start, interval.end)
        != (capture.axis_id, capture.axis_type.value, geometry.depth_unit,
            geometry.top_depth, geometry.bottom_depth)
    ):
        raise ValueError("Report passport does not match the linked PPTX layout")
    png = _validate_slides(layout, slides)

    def produce(staged: Path) -> Path:
        staged.write_bytes(render_presentation_pptx_package(slides, png))
        verify_linked_presentation_pptx(staged.read_bytes(), slides, png)
        return staged

    def validate_publication() -> None:
        if overwrite:
            _validate_replacement(target)
        validate_current_review()

    return execute_report_output_transaction(
        target, produce, passport, overwrite=overwrite,
        validate_before_publish=validate_publication, single_file_only=True, consent=consent,
    )
