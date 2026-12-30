from __future__ import annotations

from pathlib import Path

import fitz
import numpy as np
import pytest

from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
from geoworkbench.printing.document_export import export_document_pdf
from geoworkbench.printing.auto_pagination import MAX_AUTOMATIC_PRINT_PAGE_COUNT
from geoworkbench.printing.document_renderer import (
    PrintDocumentContext,
    build_document_plan,
)
from geoworkbench.printing.page_settings import (
    PrintOrientation,
    PrintPageFormat,
    PrintPageSettings,
)
from geoworkbench.printing.pagination import PrintPaginationSettings, PrintRangeMode
from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat
from geoworkbench.printing.print_layout import PrintScaleMode
from geoworkbench.printing.tablet_print import capture_tablet_print_snapshot
from geoworkbench.tablet.models import TabletLayout, TrackDefinition, TrackKind
from geoworkbench.tablet.header_geometry import (
    CURVE_HEADER_BOTTOM_CLEARANCE,
    CURVE_HEADER_PRINT_ROW_HEIGHT,
)
from geoworkbench.tablet.tablet_view import TabletView


def _complex_tablet(*, domain: DepthDomain, start: float, end: float) -> TabletView:
    axis = np.linspace(start, end, 1201)
    dataset = Dataset(
        f"acceptance-{domain.value}",
        f"Acceptance {domain.value}",
        DatasetKind.GTI,
        domain,
        axis,
    )
    if domain is DepthDomain.TIME:
        dataset.active_index.unit = "s"
    phase = np.linspace(0.0, 30.0, axis.size)
    mnemonics = (
        "C1",
        "C2",
        "C3",
        "IC4",
        "NC4",
        "IC5",
        "NC5",
        "TG_CALC",
        "TG_NORM_CALC",
        "C1_NORM",
        "C2_NORM",
        "C3_NORM",
        "IC4_NORM",
        "C1_REL",
        "C2_REL",
        "C3_REL",
        "C4_REL",
        "WH",
        "BH",
        "CH",
        "C1_C2",
        "C1_C3",
        "C1_C4",
        "C1_C5",
    )
    for index, mnemonic in enumerate(mnemonics, start=1):
        values = 25.0 + index + 12.0 * np.sin(phase / (2.0 + index * 0.08))
        dataset.upsert_curve(mnemonic, values, unit="%", description=mnemonic)

    tracks = [
        TrackDefinition("depth", "Глубина, m", TrackKind.DEPTH, width=60),
        TrackDefinition(
            "absolute",
            "Абсолютные компоненты",
            TrackKind.GAS,
            ["C1", "C2", "C3", "IC4", "NC4", "IC5", "NC5"],
            width=145,
        ),
        TrackDefinition(
            "sum",
            "Сумма абсолютных газов",
            TrackKind.GAS,
            ["TG_CALC"],
            width=105,
        ),
        TrackDefinition(
            "normalized-total",
            "Нормализованный суммарный газ",
            TrackKind.GAS,
            ["TG_NORM_CALC"],
            width=135,
        ),
        TrackDefinition(
            "normalized-components",
            "Нормализованные компоненты",
            TrackKind.GAS,
            ["C1_NORM", "C2_NORM", "C3_NORM", "IC4_NORM"],
            width=145,
        ),
        TrackDefinition(
            "relative",
            "Относительный газ",
            TrackKind.GAS,
            ["C1_REL", "C2_REL", "C3_REL", "C4_REL"],
            width=130,
        ),
        TrackDefinition(
            "wetness",
            "Wetness, Balance, Character и изомеры",
            TrackKind.GAS,
            ["WH", "BH", "CH"],
            width=165,
        ),
        TrackDefinition(
            "pixler",
            "Коэффициенты Pixler",
            TrackKind.GAS,
            ["C1_C2", "C1_C3", "C1_C4", "C1_C5"],
            width=145,
        ),
    ]
    view = TabletView()
    view.resize(1280, 760)
    visible_end = min(end, start + (50.0 if domain is not DepthDomain.TIME else 50.0))
    view.set_layout_and_dataset(
        TabletLayout(
            tracks,
            visible_depth_top=start,
            visible_depth_bottom=visible_end,
        ),
        dataset,
    )
    return view


def _render_last_page_metrics(pdf_path: Path) -> tuple[int, float, int, float]:
    with fitz.open(pdf_path) as document:
        page_count = document.page_count
        page = document[-1]
        pixmap = page.get_pixmap(matrix=fitz.Matrix(1.0, 1.0), alpha=False)
        image = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(
            pixmap.height,
            pixmap.width,
            pixmap.n,
        )[..., :3]
    dark = np.any(image < 245, axis=2)
    # Ignore the simple document title and footer. The tablet graph and the
    # repeated form legend must still occupy a material part of the sheet.
    body = dark[45:-45, :]
    density = float(body.mean())
    lower = body[int(body.shape[0] * 0.55) :, :]
    dense_lower_rows = int(np.count_nonzero(lower.sum(axis=1) > image.shape[1] * 0.18))
    column_density = body.sum(axis=0)
    occupied = np.flatnonzero(column_density > max(4, int(body.shape[0] * 0.01)))
    occupied_width_ratio = (
        0.0
        if occupied.size == 0
        else float(occupied[-1] - occupied[0] + 1) / image.shape[1]
    )
    return page_count, density, dense_lower_rows, occupied_width_ratio


@pytest.mark.parametrize(
    ("domain", "start", "end"),
    (
        (DepthDomain.MD, 1174.8, 1482.4),
        (DepthDomain.TIME, 0.0, 7200.0),
    ),
    ids=("las-depth", "geoscape-time"),
)
def test_complex_tablet_pdf_uses_a_full_width_final_header_page(
    qapp,
    tmp_path,
    domain: DepthDomain,
    start: float,
    end: float,
) -> None:
    tablet = _complex_tablet(domain=domain, start=start, end=end)
    tablet.show()
    qapp.processEvents()
    target = tmp_path / f"{domain.value}.pdf"
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF,
        target=target,
        dpi=300,
        page=PrintPageSettings(
            page_format=PrintPageFormat.A4,
            orientation=PrintOrientation.LANDSCAPE,
            scale_mode=PrintScaleMode.FIT,
        ),
        pagination=PrintPaginationSettings(
            range_mode=PrintRangeMode.FULL,
            auto_units_per_page=True,
        ),
        repeat_column_header_at_bottom=True,
        strict_unicode=False,
    )
    try:
        plan = build_document_plan(
            tablet,
            job,
            context=PrintDocumentContext("Планшет"),
        )
        assert plan.pages[-1].is_column_header_page
        assert not plan.pages[-1].has_vertical_range
        assert all(not page.is_column_header_page for page in plan.pages[:-1])
        result = export_document_pdf(
            tablet,
            target,
            job,
            context=PrintDocumentContext("Планшет"),
            overwrite=True,
        )
    finally:
        tablet.close()
        qapp.processEvents()

    page_count, density, dense_lower_rows, occupied_width_ratio = (
        _render_last_page_metrics(target)
    )
    assert result.page_count == page_count
    assert page_count >= 2
    assert density >= 0.01, f"final header page is visually empty: density={density:.4f}"
    assert dense_lower_rows >= 5, (
        "the repeated form header is missing from the final page"
    )
    assert occupied_width_ratio >= 0.90, (
        "the final header page was narrowed instead of using the graph width: "
        f"width_ratio={occupied_width_ratio:.4f}"
    )



def test_short_partial_snapshot_reflows_header_and_uses_one_canonical_height(
    qapp,
) -> None:
    tablet = _complex_tablet(domain=DepthDomain.MD, start=1174.8, end=1482.4)
    tablet.show()
    qapp.processEvents()
    try:
        snapshot = capture_tablet_print_snapshot(
            tablet,
            page_aspect_ratio=0.65,
            fit_columns=True,
            raster_scale=2.5,
            show_column_header=False,
            repeat_column_header_at_bottom=True,
            target_content_height=120,
            layout_content_height=900,
        )
    finally:
        tablet.close()
        qapp.processEvents()

    assert 0 < snapshot.header_height < snapshot.content_height
    absolute_header = tablet._rendered["absolute"].widget.print_curve_header_height
    assert absolute_header == (
        7 * CURVE_HEADER_PRINT_ROW_HEIGHT + CURVE_HEADER_BOTTOM_CLEARANCE
    )
    assert snapshot.header_height >= (
        absolute_header
        + tablet._rendered["absolute"].widget.natural_title_header_height
    )
    # The requested partial page has no room for the full header plus the
    # interactive 240 px plot minimum. Printing must keep only the one-pixel
    # safety body instead of letting the child plot overflow into the repeated
    # lower header crop.
    assert snapshot.content_height == snapshot.header_height + 1
    expected_pixel_height = round(snapshot.content_height * snapshot.raster_scale)
    assert all(pixmap.height() == expected_pixel_height for pixmap in snapshot.pixmaps)


def test_repeated_print_capture_does_not_accumulate_header_height(qapp) -> None:
    tablet = _complex_tablet(domain=DepthDomain.MD, start=1174.8, end=1482.4)
    tablet.show()
    qapp.processEvents()
    original_title_heights = tuple(
        item.widget.title.height() for item in tablet.printable_tracks()
    )
    original_curve_header_heights = tuple(
        item.widget.curve_header_scroll.height() for item in tablet.printable_tracks()
    )
    measurements: list[tuple[int, int]] = []
    try:
        for _ in range(5):
            snapshot = capture_tablet_print_snapshot(
                tablet,
                page_aspect_ratio=1.45,
                fit_columns=True,
                raster_scale=1.0,
                target_content_height=900,
                layout_content_height=900,
            )
            measurements.append((snapshot.header_height, snapshot.layout.total_width))
            qapp.processEvents()
        restored_title_heights = tuple(
            item.widget.title.height() for item in tablet.printable_tracks()
        )
        restored_curve_header_heights = tuple(
            item.widget.curve_header_scroll.height()
            for item in tablet.printable_tracks()
        )
    finally:
        tablet.close()
        qapp.processEvents()

    assert measurements == [measurements[0]] * len(measurements)
    assert restored_title_heights == original_title_heights
    assert restored_curve_header_heights == original_curve_header_heights


def test_full_day_time_auto_print_ignores_extreme_screen_zoom(qapp) -> None:
    tablet = _complex_tablet(domain=DepthDomain.TIME, start=0.0, end=86_400.0)
    tablet.show()
    qapp.processEvents()
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PRINTER,
        page=PrintPageSettings(
            page_format=PrintPageFormat.A4,
            orientation=PrintOrientation.LANDSCAPE,
            scale_mode=PrintScaleMode.FIT,
        ),
        pagination=PrintPaginationSettings(
            range_mode=PrintRangeMode.FULL,
            auto_units_per_page=True,
        ),
        repeat_column_header_at_bottom=True,
        strict_unicode=False,
    )
    try:
        plan = build_document_plan(
            tablet,
            job,
            context=PrintDocumentContext("Планшет"),
        )
    finally:
        tablet.close()
        qapp.processEvents()

    assert plan.resolved_units_per_page is not None
    assert plan.resolved_units_per_page >= 30.0 * 60.0
    assert 1 < plan.page_count <= MAX_AUTOMATIC_PRINT_PAGE_COUNT


@pytest.mark.parametrize("language", ["ru", "kk", "en"])
@pytest.mark.parametrize("orientation", [PrintOrientation.PORTRAIT, PrintOrientation.LANDSCAPE])
def test_actual_size_dense_tablet_has_graph_body_on_every_page(qapp, tmp_path, language, orientation):
    from geoworkbench.services.localization import AppLanguage, Localizer

    tablet = _complex_tablet(domain=DepthDomain.MD, start=0.0, end=150.0)
    tablet.resize(1000, 480)
    tablet.show()
    qapp.processEvents()
    original_range = tablet.visible_depth_range
    target = tmp_path / f"dense-100-percent-{language}-{orientation.value}.pdf"
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF, target=target, dpi=150,
        page=PrintPageSettings(orientation=orientation,
                               scale_mode=PrintScaleMode.ACTUAL_SIZE),
        pagination=PrintPaginationSettings(range_mode=PrintRangeMode.FULL,
                                           units_per_page=50.0),
        repeat_column_header_at_bottom=False, strict_unicode=False,
    )
    try:
        plan = build_document_plan(tablet, job)
        assert plan.target_content_height_px is not None
        assert plan.tablet_header_height_px is not None
        assert plan.target_content_height_px - plan.tablet_header_height_px > 400
        title = Localizer.create(AppLanguage(language)).text("tab.tablet")
        export_document_pdf(tablet, target, job,
                            context=PrintDocumentContext(title, AppLanguage(language)),
                            overwrite=True)
        assert tablet.visible_depth_range == original_range
        with fitz.open(target) as document:
            for page in document:
                assert title not in page.get_text()
                images = page.get_image_info()
                assert images, "a graph page must contain its captured columns"
                assert min(image["height"] for image in images) > 100
                raster = page.get_pixmap()
                pixels = np.frombuffer(raster.samples, dtype=np.uint8).reshape(
                    raster.height, raster.width, raster.n,
                )[..., :3]
                body = pixels[80:-60]
                assert float(np.any(body < 200, axis=2).mean()) > 0.015
    finally:
        tablet.close()
        qapp.processEvents()


def test_snapshot_crops_legend_at_the_rendered_plot_boundary(qapp, monkeypatch):
    from geoworkbench.tablet.tablet_view import TabletTrackWidget

    tablet = _complex_tablet(domain=DepthDomain.MD, start=0.0, end=150.0)
    tablet.resize(1000, 480)
    tablet.show()
    qapp.processEvents()
    observed_plot_tops = []
    original_render = TabletTrackWidget.render

    def render_and_measure(widget, *arguments, **keywords):
        result = original_render(widget, *arguments, **keywords)
        observed_plot_tops.append(widget.plot.geometry().top())
        return result

    monkeypatch.setattr(TabletTrackWidget, "render", render_and_measure)
    try:
        snapshot = capture_tablet_print_snapshot(
            tablet, page_aspect_ratio=1.4, fit_columns=False,
            target_content_height=1087, layout_content_height=1087,
            raster_scale=2.5, show_column_header=False,
        )
        assert observed_plot_tops
        assert snapshot.header_height == max(observed_plot_tops)
        assert snapshot.content_height > snapshot.header_height + 100
    finally:
        tablet.close()
        qapp.processEvents()


@pytest.mark.parametrize("small_media", (False, True))
def test_actual_size_first_sheet_respects_passport_and_legend_capacity(qapp, small_media):
    from math import floor

    from geoworkbench.domain.models import MasterlogHeaderElement, MasterlogTemplate
    from geoworkbench.printing.auto_pagination import printable_tablet_body_height_mm
    from geoworkbench.printing.document_renderer import (
        _planned_full_header_band_height_mm,
        printable_content_dimensions,
    )
    from geoworkbench.printing.print_job import PrintHeaderPlacement
    from geoworkbench.printing.print_layout import REFERENCE_PRINT_DPI

    tablet = _complex_tablet(domain=DepthDomain.MD, start=0.0, end=150.0)
    tablet.show()
    qapp.processEvents()
    template = MasterlogTemplate(
        "field", "Masterlog", header_height_mm=100.0,
        header_elements=[MasterlogHeaderElement(
            "title", "text", 0., 0., 277., 100., {"text": "Masterlog"},
        )],
    )
    context = PrintDocumentContext(
        "Tablet", header_template=template, session=object(),  # type: ignore[arg-type]
    )
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PRINTER,
        page=PrintPageSettings(
            page_format=PrintPageFormat.CUSTOM if small_media else PrintPageFormat.A4,
            orientation=PrintOrientation.LANDSCAPE,
            # Custom media stores unrotated dimensions; landscape swaps them.
            custom_width_mm=65.0,
            custom_height_mm=297.0,
            scale_mode=PrintScaleMode.ACTUAL_SIZE,
        ),
        included_track_ids=("depth", "absolute"),
        pagination=PrintPaginationSettings(
            range_mode=PrintRangeMode.FULL, units_per_page=50.0,
            auto_units_per_page=False,
        ),
        # An explicitly repeated passport must not move to a first-only cover.
        header_placement=PrintHeaderPlacement.EVERY_PAGE,
        repeat_column_header_at_bottom=False,
    )
    try:
        width, height = printable_content_dimensions(tablet, job)
        media = job.page.media_dimensions(width, height)
        assert media.content_width_mm == pytest.approx(277.0)
        assert media.content_height_mm == pytest.approx(45.0 if small_media else 190.0)
        assert width * 25.4 / REFERENCE_PRINT_DPI <= media.content_width_mm
        band = _planned_full_header_band_height_mm(
            context, content_width_mm=media.content_width_mm,
            content_height_mm=media.content_height_mm,
        )
        assert band is not None
        capacity = floor(printable_tablet_body_height_mm(
            media.content_height_mm, header_band_mm=band,
        ) * REFERENCE_PRINT_DPI / 25.4)
        if small_media:
            with pytest.raises(ValueError, match="leave no room for the graph"):
                build_document_plan(tablet, job, context=context)
        else:
            plan = build_document_plan(tablet, job, context=context)
            assert plan.continuation_count == 1
            assert plan.first_page_target_content_height_px == capacity
            assert plan.tablet_header_height_px is not None
            assert capacity > plan.tablet_header_height_px + 1
            assert plan.pages[0].start == pytest.approx(0.0)
            assert plan.pages[-1].end == pytest.approx(150.0)
            for left, right in zip(plan.pages, plan.pages[1:]):
                assert left.end == pytest.approx(right.start)
    finally:
        tablet.close()
        qapp.processEvents()


@pytest.mark.parametrize(
    ("show_header", "available_height", "should_fit"),
    [(True, 600, True), (True, 400, False), (False, 400, True)],
    ids=["visible-fits", "visible-too-tall", "hidden-fits"],
)
def test_actual_size_capture_respects_device_height(
    qapp, monkeypatch, show_header, available_height, should_fit,
):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter

    import geoworkbench.printing.page_renderer as renderer
    from geoworkbench.printing.form_column_layout import original_column_layout
    from geoworkbench.printing.print_layout import REFERENCE_PRINT_DPI

    tablet = _complex_tablet(domain=DepthDomain.MD, start=0.0, end=150.0)
    tablet.show()
    qapp.processEvents()
    selected = ("depth", "absolute")
    expected_layout = original_column_layout([
        item.definition for item in tablet.printable_tracks()
        if item.definition.track_id in selected
    ])
    before = tablet.size(), tablet.visible_depth_range
    # Seven complete 52 px parameter rows plus 8 px clearance and at least
    # 36 px of title require 408 px before any graph is drawn. A 400 px band
    # must reject the visible legend, not crop it; hiding the legend frees it.
    minimum_legend = 7 * CURVE_HEADER_PRINT_ROW_HEIGHT + CURVE_HEADER_BOTTOM_CLEARANCE + 36
    assert 400 < minimum_legend < 600
    canvas = QImage(440, available_height + 40, QImage.Format.Format_ARGB32)
    dots_per_meter = round(REFERENCE_PRINT_DPI / 0.0254)
    canvas.setDotsPerMeterX(dots_per_meter)
    canvas.setDotsPerMeterY(dots_per_meter)
    observed = []
    original_paint = renderer.paint_tablet_snapshot

    def observe_paint(painter, page, snapshot, **kwargs):
        observed.append(snapshot)
        original_paint(painter, page, snapshot, **kwargs)

    monkeypatch.setattr(renderer, "paint_tablet_snapshot", observe_paint)
    painter = QPainter(canvas)
    try:
        def render_page():
            renderer.paint_widget_page(
                tablet, painter, QRectF(10., 10., 420., available_height),
                scale_mode=PrintScaleMode.ACTUAL_SIZE,
                included_track_ids=selected, show_column_header=show_header,
                target_content_height=1500, layout_content_height=1500,
            )

        if not should_fit:
            with pytest.raises(renderer.PageRenderError, match="выберите больший лист"):
                render_page()
            assert not observed
            assert (tablet.size(), tablet.visible_depth_range) == before
            return
        render_page()
        assert len(observed) == 1
        snapshot = observed[0]
        assert snapshot.layout == expected_layout
        assert snapshot.content_height > snapshot.header_height + 1
        hidden = 0 if show_header else snapshot.header_height
        assert 0 < snapshot.content_height - hidden <= available_height
        for raster in snapshot.pixmaps:
            assert raster is not None
            assert raster.height() / snapshot.raster_scale - hidden <= available_height
        assert (tablet.size(), tablet.visible_depth_range) == before
    finally:
        painter.end()
        tablet.close()
        qapp.processEvents()


def test_actual_size_capture_rejects_impossible_visible_height_and_restores_state(qapp):
    from geoworkbench.printing.tablet_print import TabletPrintError

    tablet = _complex_tablet(domain=DepthDomain.MD, start=0.0, end=150.0)
    tablet.show()
    qapp.processEvents()
    before = tablet.size(), tablet.visible_depth_range
    try:
        with pytest.raises(TabletPrintError, match="выберите больший лист"):
            capture_tablet_print_snapshot(
                tablet, page_aspect_ratio=1.4, fit_columns=False,
                included_track_ids=("depth", "absolute"),
                target_content_height=1500, max_visible_height=1,
            )
        assert (tablet.size(), tablet.visible_depth_range) == before
    finally:
        tablet.close()
        qapp.processEvents()


@pytest.mark.parametrize("split_form", (False, True))
def test_actual_size_moves_first_only_passport_to_cover_without_losing_depths(
    qapp, tmp_path, split_form,
):
    from geoworkbench.domain.models import MasterlogHeaderElement, MasterlogTemplate
    from geoworkbench.printing.document_renderer import (
        _should_paint_column_header_at_top,
        _should_paint_full_header,
    )
    from geoworkbench.printing.print_job import PrintHeaderPlacement
    from geoworkbench.project.session import ProjectSession

    tablet = _complex_tablet(domain=DepthDomain.MD, start=0.0, end=100.0)
    tablet.show()
    qapp.processEvents()
    before = tablet.visible_depth_range
    template = MasterlogTemplate(
        "cover-test", "Masterlog", header_height_mm=100.0,
        header_elements=[MasterlogHeaderElement(
            "title", "text", 0., 0., 277., 100.,
            {"text": "COVER MARKER", "font_size_mm": 3.0},
        )],
    )
    context = PrintDocumentContext(
        "Masterlog", header_template=template, session=ProjectSession(),
    )
    target = tmp_path / "cover.pdf"
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF, target=target, dpi=150,
        page=PrintPageSettings(
            page_format=PrintPageFormat.CUSTOM, orientation=PrintOrientation.LANDSCAPE,
            custom_width_mm=180., custom_height_mm=230.,
            scale_mode=PrintScaleMode.ACTUAL_SIZE,
        ),
        included_track_ids=None if split_form else ("depth", "absolute"),
        pagination=PrintPaginationSettings(
            range_mode=PrintRangeMode.FULL, units_per_page=50.,
            auto_units_per_page=False,
        ),
        header_placement=PrintHeaderPlacement.FIRST_PAGE,
        repeat_column_header_at_bottom=True,
        strict_unicode=False,
    )
    try:
        plan = build_document_plan(tablet, job, context=context)
        cover = plan.pages[0]
        assert cover.is_passport_page and not cover.has_vertical_range
        assert not cover.is_last_vertical_page
        assert _should_paint_full_header(job, cover, context)
        assert not _should_paint_column_header_at_top(cover)
        assert (plan.continuation_count > 1) == split_form
        graphs = [page for page in plan.pages if page.has_vertical_range]
        depth_groups = [page for page in graphs if page.continuation.index == 1]
        assert [(page.start, page.end) for page in depth_groups] == [(0., 50.), (50., 100.)]
        assert len(graphs) == 2 * plan.continuation_count
        assert [(p.vertical.index, p.continuation.index) for p in graphs] == [
            (vertical, horizontal)
            for vertical in (1, 2)
            for horizontal in range(1, plan.continuation_count + 1)
        ]
        assert all(not p.suppress_column_header and p.column_header_rows is None for p in graphs)
        assert all(not _should_paint_full_header(job, page, context) for page in graphs)
        assert all(_should_paint_column_header_at_top(page)
                   for page in graphs if page.vertical.index == 1)
        assert sum(page.is_column_header_page for page in plan.pages) == plan.continuation_count
        assert plan.page_count == 1 + 3 * plan.continuation_count
        assert [page.index for page in plan.pages] == list(range(1, plan.page_count + 1))
        assert all(page.total == plan.page_count for page in plan.pages)
        result = export_document_pdf(tablet, target, job, context=context, overwrite=True)
        assert tablet.visible_depth_range == before
        assert result.page_count == plan.page_count
        with fitz.open(target) as document:
            assert document.page_count == plan.page_count
            assert "COVER MARKER" in document[0].get_text()
            assert not document[0].get_image_info()
            for page in document:
                if page.number == 0:
                    continue
                assert "COVER MARKER" not in page.get_text()
                assert page.get_image_info(), "graph and final legend must have raster columns"
    finally:
        tablet.close()
        qapp.processEvents()


def test_fit_moves_overflowing_first_only_passport_to_cover(qapp, tmp_path, monkeypatch):
    from geoworkbench.domain.models import MasterlogHeaderElement, MasterlogTemplate
    from geoworkbench.printing import document_renderer as renderer
    from geoworkbench.printing.print_job import PrintHeaderPlacement
    from geoworkbench.project.session import ProjectSession

    tablet = _complex_tablet(domain=DepthDomain.MD, start=0.0, end=100.0)
    tablet.show()
    qapp.processEvents()
    before = tablet.visible_depth_range
    # Supply a compact logical viewport to the real geometry solver, independent
    # of desktop DPI and Qt's platform-dependent minimum widget dimensions.
    # The PDF renderer and every subsequent planning step remain real.
    original_geometry = renderer.automatic_tablet_page_geometry

    def compact_geometry(**kwargs):
        header = kwargs["header_height_px"]
        assert header > 4
        return original_geometry(
            **{
                **kwargs,
                "source_width_px": min(kwargs["source_width_px"], header),
                "source_content_height_px": header + round(header * 1.25),
            }
        )

    monkeypatch.setattr(renderer, "automatic_tablet_page_geometry", compact_geometry)
    template = MasterlogTemplate(
        "fit-cover", "Masterlog", header_height_mm=100.0,
        header_elements=[MasterlogHeaderElement(
            "title", "text", 0., 0., 277., 100.,
            {"text": "FIT COVER MARKER", "font_size_mm": 3.0},
        )],
    )
    context = PrintDocumentContext(
        "Masterlog", header_template=template, session=ProjectSession(),
    )
    target = tmp_path / "fit-cover.pdf"
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF, target=target, dpi=150,
        page=PrintPageSettings(
            page_format=PrintPageFormat.A4, orientation=PrintOrientation.LANDSCAPE,
            scale_mode=PrintScaleMode.FIT,
        ),
        included_track_ids=("depth", "absolute"),
        pagination=PrintPaginationSettings(
            range_mode=PrintRangeMode.FULL, units_per_page=50.,
            auto_units_per_page=False,
        ),
        header_placement=PrintHeaderPlacement.FIRST_PAGE,
        repeat_column_header_at_bottom=True,
        strict_unicode=False,
    )
    try:
        plan = build_document_plan(tablet, job, context=context)
        assert plan.pages[0].is_passport_page
        assert not plan.pages[0].has_vertical_range
        assert plan.continuation_count == 1
        assert plan.tablet_header_height_px is not None
        assert plan.target_content_height_px is not None
        header = plan.tablet_header_height_px
        body = plan.target_content_height_px - header
        assert body > header
        assert plan.first_page_target_content_height_px == body
        assert plan.first_page_units_per_page == pytest.approx(50. * (body - header) / body)
        graphs = [page for page in plan.pages if page.has_vertical_range]
        assert graphs[0].start == pytest.approx(0.)
        assert graphs[-1].end == pytest.approx(100.)
        assert all(left.end == pytest.approx(right.start)
                   for left, right in zip(graphs, graphs[1:]))
        assert renderer._should_paint_column_header_at_top(graphs[0])
        assert sum(page.is_column_header_page for page in plan.pages) == 1
        assert [page.index for page in plan.pages] == list(range(1, plan.page_count + 1))
        result = export_document_pdf(tablet, target, job, context=context, overwrite=True)
        assert tablet.visible_depth_range == before
        assert result.page_count == plan.page_count
        with fitz.open(target) as document:
            assert document.page_count == plan.page_count
            assert "FIT COVER MARKER" in document[0].get_text()
            assert not document[0].get_image_info()
            for page in document:
                if page.number == 0:
                    continue
                assert "FIT COVER MARKER" not in page.get_text()
                assert page.get_image_info()
        from dataclasses import replace

        repeated = build_document_plan(
            tablet, replace(job, header_placement=PrintHeaderPlacement.EVERY_PAGE),
            context=context,
        )
        assert not any(page.is_passport_page for page in repeated.pages)
    finally:
        tablet.close()
        qapp.processEvents()


@pytest.mark.parametrize("scale_mode", [PrintScaleMode.FIT, PrintScaleMode.ACTUAL_SIZE])
def test_dense_a4_landscape_manual_interval_after_tall_passport(qapp, tmp_path, scale_mode):
    from geoworkbench.domain.models import MasterlogHeaderElement, MasterlogTemplate
    from geoworkbench.printing.print_job import PrintHeaderPlacement
    from geoworkbench.project.session import ProjectSession

    tablet = _complex_tablet(domain=DepthDomain.MD, start=0.0, end=150.0)
    tablet.show()
    qapp.processEvents()
    previous_range = tablet.visible_depth_range
    template = MasterlogTemplate(
        "dense-a4-passport", "Masterlog", header_height_mm=100.0,
        header_elements=[MasterlogHeaderElement(
            "title", "text", 0.0, 0.0, 277.0, 100.0,
            {"text": "DENSE A4 PASSPORT", "font_size_mm": 3.0},
        )],
    )
    context = PrintDocumentContext("Masterlog", header_template=template, session=ProjectSession())
    target = tmp_path / f"dense-a4-{scale_mode.value}.pdf"
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF, target=target, dpi=150,
        page=PrintPageSettings(
            page_format=PrintPageFormat.A4, orientation=PrintOrientation.LANDSCAPE,
            scale_mode=scale_mode,
        ),
        pagination=PrintPaginationSettings(
            range_mode=PrintRangeMode.CUSTOM, custom_start=14.0, custom_end=117.0,
            units_per_page=35.0,
        ),
        header_placement=PrintHeaderPlacement.FIRST_PAGE,
        repeat_column_header_at_bottom=True,
        strict_unicode=False,
    )
    try:
        plan = build_document_plan(tablet, job, context=context)
        if scale_mode is PrintScaleMode.ACTUAL_SIZE:
            assert plan.pages[0].is_passport_page
            assert not plan.pages[0].has_vertical_range
        graph_pages = [page for page in plan.pages if page.has_vertical_range]
        groups = [page for page in graph_pages if page.continuation.index == 1]
        assert groups[0].start == pytest.approx(14.0)
        assert groups[-1].end == pytest.approx(117.0)
        assert all(a.end == pytest.approx(b.start) for a, b in zip(groups, groups[1:]))
        assert len(graph_pages) == len(groups) * plan.continuation_count
        result = export_document_pdf(tablet, target, job, context=context, overwrite=True)
        assert tablet.visible_depth_range == previous_range
        assert result.page_count == plan.page_count
        with fitz.open(target) as document:
            assert len(document) == plan.page_count
            assert sum("DENSE A4 PASSPORT" in p.get_text() for p in document) == 1
            for planned, pdf_page in zip(plan.pages, document, strict=True):
                assert pdf_page.rect.width > pdf_page.rect.height
                if not planned.has_vertical_range:
                    continue
                images = pdf_page.get_image_info()
                assert len(images) >= 1
                assert all(im["height"] > 100 for im in images)
    finally:
        tablet.close()
        qapp.processEvents()


@pytest.mark.parametrize("scale_mode", [PrintScaleMode.FIT, PrintScaleMode.ACTUAL_SIZE])
def test_filled_dense_a4_passport_preserves_usable_first_graph(qapp, tmp_path, scale_mode):
    from geoworkbench.printing import masterlog_renderer
    from geoworkbench.printing.document_renderer import _MIN_FIRST_PAGE_GRAPH_HEIGHT_PX
    from geoworkbench.printing.print_job import PrintHeaderPlacement
    from geoworkbench.project.session import ProjectSession
    from tools.capture_a4_masterlog_control import build_header_template

    tablet = _complex_tablet(domain=DepthDomain.MD, start=0.0, end=150.0)
    tablet.show()
    qapp.processEvents()
    previous_range = tablet.visible_depth_range
    template = build_header_template()
    template.header_height_mm = 100.0
    context = PrintDocumentContext("Masterlog", header_template=template, session=ProjectSession())
    target = tmp_path / f"filled-dense-a4-{scale_mode.value}.pdf"
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF, target=target, dpi=150,
        page=PrintPageSettings(
            page_format=PrintPageFormat.A4, orientation=PrintOrientation.LANDSCAPE,
            scale_mode=scale_mode,
        ),
        pagination=PrintPaginationSettings(
            range_mode=PrintRangeMode.CUSTOM, custom_start=14.0, custom_end=117.0,
            units_per_page=35.0,
        ),
        header_placement=PrintHeaderPlacement.FIRST_PAGE,
        repeat_column_header_at_bottom=True,
        strict_unicode=False,
    )
    try:
        plan = build_document_plan(tablet, job, context=context)
        assert plan.first_page_target_content_height_px is not None
        assert plan.tablet_header_height_px is not None
        assert (
            plan.first_page_target_content_height_px - plan.tablet_header_height_px
            >= _MIN_FIRST_PAGE_GRAPH_HEIGHT_PX
        )
        assert plan.pages[0].is_passport_page
        assert not plan.pages[0].has_vertical_range
        graphs = [p for p in plan.pages if p.has_vertical_range]
        groups = [p for p in graphs if p.continuation.index == 1]
        assert groups[0].start == pytest.approx(14.0)
        assert groups[-1].end == pytest.approx(117.0)
        assert all(a.end == pytest.approx(b.start) for a, b in zip(groups, groups[1:]))
        result = export_document_pdf(tablet, target, job, context=context, overwrite=True)
        assert tablet.visible_depth_range == previous_range
        assert result.page_count == plan.page_count
        with fitz.open(target) as document:
            assert len(document) == plan.page_count
            text = " ".join(document[0].get_text().split())
            language = context.language
            for style in masterlog_renderer.LBA_TYPE_STYLES:
                assert f"{style.code} - {style.localized_name(language)}" in text
            for intensity in range(1, 6):
                assert f"{intensity} - {masterlog_renderer.lba_intensity_name(intensity, language)}" in text
            for planned, page in zip(plan.pages, document, strict=True):
                if planned.has_vertical_range:
                    assert len(page.get_image_info()) >= 1
    finally:
        tablet.close()
        qapp.processEvents()


@pytest.mark.parametrize("scale_mode", [PrintScaleMode.FIT, PrintScaleMode.ACTUAL_SIZE])
def test_a3_pdf_retains_planned_graph_height_and_full_interval(qapp, tmp_path, monkeypatch, scale_mode):
    from geoworkbench.printing import document_renderer

    tablet = _complex_tablet(domain=DepthDomain.MD, start=0.0, end=150.0)
    tablet.show()
    qapp.processEvents()
    before = tablet.visible_depth_range
    target = tmp_path / "physical-height.pdf"
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF, target=target, dpi=150,
        page=PrintPageSettings(page_format=PrintPageFormat.A3, scale_mode=scale_mode),
        included_track_ids=("depth", "absolute"),
        pagination=PrintPaginationSettings(
            range_mode=PrintRangeMode.CUSTOM, custom_start=14., custom_end=117.,
            units_per_page=55., auto_units_per_page=False,
        ),
        repeat_column_header_at_bottom=False, strict_unicode=False,
    )
    context = PrintDocumentContext("A3")
    heights = []
    paint = document_renderer.paint_widget_page

    def measure(widget, painter, body, **kwargs):
        heights.append(body.height() * 25.4 / painter.device().logicalDpiY())
        return paint(widget, painter, body, **kwargs)

    monkeypatch.setattr(document_renderer, "paint_widget_page", measure)
    try:
        plan = build_document_plan(tablet, job, context=context)
        pages = [p for p in plan.pages if p.has_vertical_range and p.continuation.index == 1]
        assert (pages[0].start, pages[-1].end) == pytest.approx((14., 117.))
        assert all(a.end == pytest.approx(b.start) for a, b in zip(pages, pages[1:]))
        export_document_pdf(tablet, target, job, context=context, overwrite=True)
        assert tablet.visible_depth_range == before
        with fitz.open(target) as pdf:
            assert len(pdf) == len(heights) == plan.page_count
            assert all(page.get_image_info() for page in pdf)
        # A3 minus two 10 mm margins and 7 + 6 + 2 mm for bands and gap.
        assert heights == pytest.approx([385.] * len(heights), abs=0.5)
    finally:
        tablet.close()
        tablet.deleteLater()
        qapp.processEvents()
