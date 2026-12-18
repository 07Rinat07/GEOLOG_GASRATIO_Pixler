from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap, QTransform

import geoworkbench.printing.page_renderer as page_renderer
from geoworkbench.printing.document_renderer import (
    PrintDocumentContext,
    PrintDocumentPage,
    PrintDocumentPlan,
    _build_automatic_page_slices,
    _page_target_content_height,
    _should_paint_column_header_only,
    _should_paint_column_header_at_top,
    _should_paint_full_header,
)
from geoworkbench.printing.form_column_layout import AdaptiveColumnLayout
from geoworkbench.printing.pagination import (
    PrintPageSlice,
    PrintPaginationSettings,
    PrintRangeMode,
)
from geoworkbench.printing.print_job import (
    PrintHeaderPlacement,
    PrintJobSettings,
    PrintOutputFormat,
)
from geoworkbench.printing.print_layout import PrintContinuationSlice, PrintScaleMode
from geoworkbench.printing.tablet_print import (
    TabletDepthRasterSamples,
    TabletPrintError,
    TabletPrintSnapshot,
    TabletRasterPlacement,
    physical_depth_samples_from_placement,
    maximum_tablet_body_height_with_repeated_header,
    paint_tablet_header_repeat,
    paint_tablet_snapshot,
    tablet_header_gap_height,
    tablet_print_layout_height,
)
from geoworkbench.tablet.tablet_view import TabletView


def _page(
    vertical_index: int,
    vertical_total: int,
    continuation_index: int = 1,
    continuation_total: int = 1,
    *,
    column_header_only: bool = False,
) -> PrintDocumentPage:
    page_index = (vertical_index - 1) * continuation_total + continuation_index
    return PrintDocumentPage(
        PrintPageSlice(0.0, 50.0, vertical_index, vertical_total),
        PrintContinuationSlice(
            float((continuation_index - 1) * 200),
            float(continuation_index * 200),
            continuation_index,
            continuation_total,
            1.0,
        ),
        page_index,
        vertical_total * continuation_total,
        is_column_header_page=column_header_only,
    )


def test_repeated_column_header_is_reserved_for_a_separate_final_page() -> None:
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PRINTER,
        repeat_column_header_at_bottom=True,
    )

    assert not _should_paint_column_header_only(job, _page(1, 2))
    assert not _should_paint_column_header_only(job, _page(2, 2))
    assert _should_paint_column_header_only(
        job,
        _page(3, 3, column_header_only=True),
    )


def test_separate_header_page_is_emitted_for_each_horizontal_continuation() -> None:
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PRINTER,
        repeat_column_header_at_bottom=True,
    )

    assert not _should_paint_column_header_only(job, _page(2, 2, 1, 2))
    assert _should_paint_column_header_only(
        job,
        _page(3, 3, 1, 2, column_header_only=True),
    )
    assert _should_paint_column_header_only(
        job,
        _page(3, 3, 2, 2, column_header_only=True),
    )


def test_column_header_is_always_at_document_start() -> None:
    assert _should_paint_column_header_at_top(_page(1, 2))
    assert not _should_paint_column_header_at_top(_page(2, 2))


def test_end_column_header_can_be_disabled_without_removing_top_header() -> None:
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PRINTER,
        repeat_column_header_at_bottom=False,
    )

    assert _should_paint_column_header_at_top(_page(1, 2))
    assert not _should_paint_column_header_only(
        job,
        _page(3, 3, column_header_only=True),
    )


def test_full_document_header_placement_is_explicit() -> None:
    context = PrintDocumentContext(
        "Tablet",
        header_template=object(),  # type: ignore[arg-type]
        session=object(),  # type: ignore[arg-type]
    )
    first_only = PrintJobSettings(
        output_format=PrintOutputFormat.PRINTER,
        header_placement=PrintHeaderPlacement.FIRST_PAGE,
    )
    every_page = PrintJobSettings(
        output_format=PrintOutputFormat.PRINTER,
        header_placement=PrintHeaderPlacement.EVERY_PAGE,
    )

    assert _should_paint_full_header(first_only, _page(1, 2), context)
    assert not _should_paint_full_header(first_only, _page(2, 2), context)
    assert _should_paint_full_header(every_page, _page(2, 2), context)


def test_repeated_header_preserves_source_aspect_ratio(qapp) -> None:
    header = QPixmap(200, 100)
    header.fill(QColor("#3b82f6"))
    snapshot = TabletPrintSnapshot(
        (header,),
        AdaptiveColumnLayout((200,), spacing=0),
        content_height=300,
        header_height=80,
    )
    canvas = QImage(400, 40, QImage.Format.Format_ARGB32)
    canvas.fill(QColor("white"))
    painter = QPainter(canvas)
    try:
        paint_tablet_header_repeat(
            painter,
            QRectF(0.0, 0.0, 400.0, 40.0),
            snapshot,
            scale_mode=PrintScaleMode.FIT,
        )
    finally:
        painter.end()

    # A 200×80 source header rendered into 400×40 must remain 100×40 and
    # centered. Filling all 400 pixels would reproduce the squashed PDF header.
    assert canvas.pixelColor(1, 20) == QColor("white")
    assert canvas.pixelColor(200, 20) == QColor("#3b82f6")
    assert canvas.pixelColor(398, 20) == QColor("white")


def test_separate_header_page_uses_the_full_graph_width(qapp) -> None:
    header = QPixmap(200, 100)
    header.fill(QColor("#3b82f6"))
    snapshot = TabletPrintSnapshot(
        (header,),
        AdaptiveColumnLayout((200,), spacing=0),
        content_height=300,
        header_height=80,
    )
    canvas = QImage(400, 200, QImage.Format.Format_ARGB32)
    canvas.fill(QColor("white"))
    painter = QPainter(canvas)
    try:
        paint_tablet_header_repeat(
            painter,
            QRectF(0.0, 0.0, 400.0, 200.0),
            snapshot,
            scale_mode=PrintScaleMode.FIT,
            fit_width=True,
        )
    finally:
        painter.end()

    assert canvas.pixelColor(1, 100) == QColor("#3b82f6")
    assert canvas.pixelColor(200, 100) == QColor("#3b82f6")
    assert canvas.pixelColor(398, 100) == QColor("#3b82f6")


def test_body_only_page_never_crops_wide_form_edges(qapp) -> None:
    track = QPixmap(200, 100)
    track.fill(QColor("white"))
    track_painter = QPainter(track)
    try:
        track_painter.fillRect(QRectF(0.0, 0.0, 200.0, 30.0), QColor("#111827"))
        track_painter.fillRect(QRectF(0.0, 30.0, 100.0, 70.0), QColor("#ef4444"))
        track_painter.fillRect(QRectF(100.0, 30.0, 100.0, 70.0), QColor("#3b82f6"))
    finally:
        track_painter.end()
    snapshot = TabletPrintSnapshot(
        (track,),
        AdaptiveColumnLayout((200,), spacing=0),
        content_height=100,
        header_height=30,
    )
    canvas = QImage(100, 100, QImage.Format.Format_ARGB32)
    canvas.fill(QColor("white"))
    painter = QPainter(canvas)
    try:
        paint_tablet_snapshot(
            painter,
            QRectF(0.0, 0.0, 100.0, 100.0),
            snapshot,
            show_column_header=False,
            fill_height=True,
        )
    finally:
        painter.end()

    # The old height-only scale made this 200 px source about 286 px wide and
    # clipped both outer edges.  A bounded uniform fit keeps both halves visible.
    assert canvas.pixelColor(1, 50) == QColor("#ef4444")
    assert canvas.pixelColor(98, 50) == QColor("#3b82f6")
    assert canvas.pixelColor(50, 10) == QColor("white")


def test_body_only_layout_excludes_hidden_header_height() -> None:
    assert tablet_print_layout_height(
        300,
        80,
        show_column_header=True,
        repeat_column_header_at_bottom=False,
    ) == 300
    assert tablet_print_layout_height(
        300,
        80,
        show_column_header=False,
        repeat_column_header_at_bottom=False,
    ) == 220
    assert tablet_print_layout_height(
        300,
        80,
        show_column_header=False,
        repeat_column_header_at_bottom=True,
    ) == 220 + 80 + tablet_header_gap_height(300)


def test_final_page_body_reserves_bottom_header_at_document_scale() -> None:
    assert maximum_tablet_body_height_with_repeated_header(
        220,
        80,
        show_column_header=False,
    ) == 139


def test_single_page_body_reserves_top_and_bottom_headers() -> None:
    assert maximum_tablet_body_height_with_repeated_header(
        300,
        80,
        show_column_header=True,
    ) == 138


def test_hidden_top_header_makes_adaptive_tablet_fill_the_page(qapp, monkeypatch) -> None:
    tablet = TabletView()
    tablet.resize(400, 300)
    monkeypatch.setattr(TabletView, "printable_tracks", lambda _self: (object(),))
    snapshot = object()
    captured_snapshot_options: dict[str, object] = {}

    def capture_snapshot(*_args, **kwargs):
        captured_snapshot_options.update(kwargs)
        return snapshot

    monkeypatch.setattr(page_renderer, "capture_tablet_print_snapshot", capture_snapshot)
    received: dict[str, object] = {}

    def record_paint(*_args, **kwargs) -> None:
        received.update(kwargs)

    monkeypatch.setattr(page_renderer, "paint_tablet_snapshot", record_paint)
    canvas = QImage(400, 600, QImage.Format.Format_ARGB32)
    canvas.fill(QColor("white"))
    painter = QPainter(canvas)
    try:
        page_renderer.paint_widget_page(
            tablet,
            painter,
            QRectF(10.0, 20.0, 300.0, 500.0),
            scale_mode=PrintScaleMode.FIT,
            show_column_header=False,
            included_track_ids=("gas",),
            grid_print_overrides=(("gas", False),),
        )
    finally:
        painter.end()
        tablet.close()

    assert received["fill_height"] is False
    assert captured_snapshot_options["included_track_ids"] == ("gas",)
    assert captured_snapshot_options["grid_print_overrides"] == {"gas": False}
    assert captured_snapshot_options["show_column_header"] is False
    assert captured_snapshot_options["repeat_column_header_at_bottom"] is False
    assert captured_snapshot_options["page_aspect_ratio"] == pytest.approx(400 / 600)


def test_repeated_header_composition_uses_one_uniform_scale(qapp, monkeypatch) -> None:
    pixmap = QPixmap(200, 300)
    pixmap.fill(QColor("#3b82f6"))
    snapshot = TabletPrintSnapshot(
        (pixmap,),
        AdaptiveColumnLayout((200,), spacing=0),
        content_height=300,
        header_height=80,
    )
    body_rects: list[QRectF] = []
    header_rects: list[QRectF] = []
    monkeypatch.setattr(
        page_renderer,
        "paint_tablet_snapshot",
        lambda _painter, rect, *_args, **_kwargs: body_rects.append(QRectF(rect)),
    )
    monkeypatch.setattr(
        page_renderer,
        "paint_tablet_header_repeat",
        lambda _painter, rect, *_args, **_kwargs: header_rects.append(QRectF(rect)),
    )
    total_height = tablet_print_layout_height(
        300,
        80,
        show_column_header=False,
        repeat_column_header_at_bottom=True,
    )
    canvas = QImage(400, total_height * 2, QImage.Format.Format_ARGB32)
    canvas.fill(QColor("white"))
    painter = QPainter(canvas)
    try:
        page_renderer._paint_tablet_with_repeated_header(
            painter,
            QRectF(0.0, 0.0, 400.0, float(total_height * 2)),
            snapshot,
            scale_mode=PrintScaleMode.FIT,
            continuation=None,
            show_column_header=False,
        )
    finally:
        painter.end()

    assert len(body_rects) == 1
    assert len(header_rects) == 1
    body = body_rects[0]
    footer_header = header_rects[0]
    assert body.width() / body.height() == 200 / 220
    assert footer_header.width() / footer_header.height() == 200 / 80
    assert body.top() == 0.0
    assert footer_header.bottom() == float(total_height * 2)


def test_end_header_supplements_instead_of_replacing_the_start_header(
    qapp, monkeypatch
) -> None:
    pixmap = QPixmap(100, 100)
    pixmap.fill(QColor("#3b82f6"))
    snapshot = TabletPrintSnapshot(
        (pixmap,),
        AdaptiveColumnLayout((100,), spacing=0),
        content_height=100,
        header_height=20,
    )
    body_rects: list[QRectF] = []
    header_rects: list[QRectF] = []
    monkeypatch.setattr(
        page_renderer,
        "paint_tablet_snapshot",
        lambda _painter, rect, *_args, **_kwargs: body_rects.append(QRectF(rect)),
    )
    monkeypatch.setattr(
        page_renderer,
        "paint_tablet_header_repeat",
        lambda _painter, rect, *_args, **_kwargs: header_rects.append(QRectF(rect)),
    )
    canvas = QImage(400, 600, QImage.Format.Format_ARGB32)
    canvas.fill(QColor("white"))
    painter = QPainter(canvas)
    try:
        page_renderer._paint_tablet_with_repeated_header(
            painter,
            QRectF(0.0, 0.0, 400.0, 600.0),
            snapshot,
            scale_mode=PrintScaleMode.FIT,
            continuation=None,
            show_column_header=True,
        )
    finally:
        painter.end()

    assert len(header_rects) == 2
    assert header_rects[0].top() >= 0.0
    assert body_rects[0].top() > header_rects[0].bottom()
    assert header_rects[1].top() > body_rects[0].bottom()
    assert header_rects[1].bottom() <= 600.0
    assert header_rects[0].height() == header_rects[1].height()


def test_auto_pagination_uses_a_smaller_first_page_capacity() -> None:
    pages = _build_automatic_page_slices(
        pagination=PrintPaginationSettings(range_mode=PrintRangeMode.FULL),
        current_range=(0.0, 50.0),
        full_range=(0.0, 250.0),
        first_units_per_page=60.0,
        regular_units_per_page=100.0,
    )

    assert [(page.start, page.end) for page in pages] == [
        (0.0, 60.0),
        (60.0, 160.0),
        (160.0, 250.0),
    ]
    assert [page.index for page in pages] == [1, 2, 3]
    assert all(page.total == 3 for page in pages)


def test_page_target_height_preserves_header_and_scales_only_body() -> None:
    continuation = PrintContinuationSlice(0.0, 100.0, 1, 1, 1.0)
    first = PrintDocumentPage(
        PrintPageSlice(0.0, 60.0, 1, 3),
        continuation,
        1,
        3,
    )
    partial = PrintDocumentPage(
        PrintPageSlice(160.0, 210.0, 3, 3),
        continuation,
        3,
        3,
    )
    plan = PrintDocumentPlan(
        pages=(first, partial),
        target_content_height_px=1000,
        resolved_units_per_page=100.0,
        tablet_header_height_px=200,
        first_page_target_content_height_px=700,
        first_page_units_per_page=60.0,
    )

    assert _page_target_content_height(plan, first) == 700
    assert _page_target_content_height(plan, partial) == 600


def test_print_capture_resynchronizes_titles_after_adaptive_widths() -> None:
    source = Path(
        "src/geoworkbench/printing/tablet_print.py"
    ).read_text(encoding="utf-8")

    width_update = source.index("item.widget.set_track_width(width)")
    title_measure = source.index(
        "item.widget.natural_title_header_height for item in rendered",
        width_update,
    )
    title_apply = source.index(
        "item.widget.set_synchronized_title_header_height(print_title_band)",
        title_measure,
    )
    header_measure = source.index(
        "measured_header_height = _settled_print_header_height(rendered)",
        title_apply,
    )

    assert width_update < title_measure < title_apply < header_measure


def test_adaptive_layout_uses_canonical_graph_body_height() -> None:
    source = Path(
        "src/geoworkbench/printing/tablet_print.py"
    ).read_text(encoding="utf-8")

    assert "canonical_layout_height - measured_header_height" in source


def test_print_snapshot_header_crop_uses_settled_plot_boundary() -> None:
    source = Path("src/geoworkbench/printing/tablet_print.py").read_text(encoding="utf-8")

    assert "plot.geometry().top()" in source
    assert "header_height = _settled_print_header_height(rendered)" in source
    assert "curve_header_scroll.height()" not in source


def test_print_header_preserves_authored_font_and_cell_geometry():
    from geoworkbench.domain.models import MasterlogHeaderElement, MasterlogTemplate
    from geoworkbench.printing.document_renderer import _print_header_template

    template = MasterlogTemplate("field", "Masterlog", header_elements=[
        MasterlogHeaderElement("company", "text", 10, 5, 45, 5,
                               {"font_size_mm": 2.0, "text": "ALMEX PLUS"}),
    ])
    prepared = _print_header_template(template)
    assert prepared == template
    assert prepared is not template
    prepared.header_elements[0].properties["text"] = "Other"
    assert template.header_elements[0].properties["text"] == "ALMEX PLUS"


def test_all_horizontal_continuation_sheets_have_their_own_column_legend():
    for vertical in (1, 2, 3):
        for part in (1, 2, 3):
            assert _should_paint_column_header_at_top(_page(vertical, 3, part, 3))
            assert not _should_paint_column_header_at_top(
                _page(vertical, 3, part, 3, column_header_only=True)
            )


def test_actual_size_continuations_align_short_graph_at_top(qapp):
    from geoworkbench.printing.print_layout import REFERENCE_PRINT_DPI

    track = QImage(200, 100, QImage.Format.Format_ARGB32)
    track.fill(QColor("#1565c0"))
    snapshot = TabletPrintSnapshot(
        (track,), AdaptiveColumnLayout((200,), spacing=0),
        content_height=100, header_height=20,
    )
    canvas = QImage(220, 300, QImage.Format.Format_ARGB32)
    # QImage's logical DPI is derived from its dots-per-metre.
    dots_per_meter = round(REFERENCE_PRINT_DPI / 0.0254)
    canvas.setDotsPerMeterX(dots_per_meter)
    canvas.setDotsPerMeterY(dots_per_meter)
    canvas.fill(QColor("white"))
    painter = QPainter(canvas)
    try:
        for index, left, x in ((1, 0., 10.), (2, 100., 120.)):
            paint_tablet_snapshot(
                painter, QRectF(x, 30., 100., 250.), snapshot,
                scale_mode=PrintScaleMode.ACTUAL_SIZE,
                continuation=PrintContinuationSlice(
                    left, left + 100., index, 2, 25.4 / REFERENCE_PRINT_DPI,
                ),
            )
    finally:
        painter.end()
    assert canvas.pixelColor(50, 35) == QColor("#1565c0")
    assert canvas.pixelColor(160, 35) == QColor("#1565c0")
    assert canvas.pixelColor(50, 150) == QColor("white")
    assert canvas.pixelColor(160, 150) == QColor("white")


def test_split_first_interval_reserves_same_body_with_first_page_only_passport(qapp, monkeypatch):
    from geoworkbench.domain.models import MasterlogHeaderElement, MasterlogTemplate
    import geoworkbench.printing.document_renderer as renderer

    tablet = TabletView()
    template = MasterlogTemplate(
        "field", "Masterlog", header_height_mm=34.0,
        header_elements=[MasterlogHeaderElement(
            "title", "text", 0., 0., 277., 34., {"text": "Masterlog"},
        )],
    )
    context = PrintDocumentContext(
        "Tablet", header_template=template, session=object(),  # type: ignore[arg-type]
    )
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PRINTER,
        header_placement=PrintHeaderPlacement.FIRST_PAGE,
    )
    first, second = _page(1, 2, 1, 2), _page(1, 2, 2, 2)
    plan = PrintDocumentPlan(pages=(first, second))
    observed = []
    monkeypatch.setattr(renderer, "paint_masterlog_header", lambda *args, **kwargs: None)

    def record_page(widget, painter, rect, **kwargs):
        observed.append((QRectF(rect), kwargs["show_column_header"]))

    monkeypatch.setattr(renderer, "paint_widget_page", record_page)
    monkeypatch.setattr(renderer, "_page_range_text", lambda *args: "51–251 m")
    canvas = QImage(1000, 650, QImage.Format.Format_ARGB32)
    painter = QPainter(canvas)
    try:
        for page in (first, second):
            renderer.paint_document_page(
                tablet, painter, QRectF(0., 0., 1000., 650.), page=page, plan=plan,
                job=job, context=context,
            )
    finally:
        painter.end()
        tablet.close()
    assert len(observed) == 2
    assert observed[0][1] and observed[1][1]
    assert observed[0][0] == observed[1][0]


@pytest.mark.parametrize("show_header", (True, False))
def test_fit_raster_placement_reports_actual_draw_and_device_transform(qapp, show_header):
    from PySide6.QtCore import QPointF

    raster = QImage(200, 200, QImage.Format.Format_ARGB32)
    raster.fill(QColor("#1565c0"))
    snapshot = TabletPrintSnapshot(
        (raster,), AdaptiveColumnLayout((100,), spacing=0),
        content_height=100, header_height=20, raster_scale=2.,
    )
    canvas = QImage(400, 400, QImage.Format.Format_ARGB32)
    canvas.fill(QColor("white"))
    painter = QPainter(canvas)
    observed = []
    page = QRectF(10., 20., 100., 140.)
    try:
        painter.translate(3., 4.)
        painter.scale(2., 2.)
        paint_tablet_snapshot(
            painter, page, snapshot, show_column_header=show_header,
            on_raster_placement=observed.append,
        )
    finally:
        painter.end()
    assert len(observed) == 1
    placement = observed[0]
    expected_source_top = 0. if show_header else 40.
    expected_height = 100. if show_header else 80.
    assert placement.track_index == 0
    assert placement.source_rect == QRectF(0., expected_source_top, 200., 200. - expected_source_top)
    assert placement.target_rect == QRectF(10., 20., 100., expected_height)
    assert placement.page_clip_rect == page
    origin = placement.device_transform.map(QPointF(10., 20.))
    assert origin == QPointF(23., 44.)
    assert canvas.pixelColor(30, 50) == QColor("#1565c0")
    assert canvas.pixelColor(30, int(44 + 2 * expected_height + 4)) == QColor("white")


def test_actual_size_raster_placement_keeps_original_track_index_and_crop(qapp):
    from geoworkbench.printing.print_layout import REFERENCE_PRINT_DPI

    raster = QImage(200, 200, QImage.Format.Format_ARGB32)
    raster.fill(QColor("#1565c0"))
    snapshot = TabletPrintSnapshot(
        (None, raster), AdaptiveColumnLayout((100, 100), spacing=0),
        content_height=100, header_height=20, raster_scale=2.,
    )
    canvas = QImage(300, 300, QImage.Format.Format_ARGB32)
    dots_per_meter = round(REFERENCE_PRINT_DPI / 0.0254)
    canvas.setDotsPerMeterX(dots_per_meter)
    canvas.setDotsPerMeterY(dots_per_meter)
    canvas.fill(QColor("white"))
    painter = QPainter(canvas)
    observed = []
    page = QRectF(10., 30., 50., 150.)
    try:
        paint_tablet_snapshot(
            painter, page, snapshot, scale_mode=PrintScaleMode.ACTUAL_SIZE,
            continuation=PrintContinuationSlice(125., 175., 2, 3, 25.4 / REFERENCE_PRINT_DPI),
            show_column_header=False, on_raster_placement=observed.append,
        )
    finally:
        painter.end()
    assert len(observed) == 1
    placement = observed[0]
    assert placement.track_index == 1
    assert placement.source_rect == QRectF(50., 40., 100., 160.)
    assert placement.target_rect == QRectF(10., 30., 50., 80.)
    assert placement.page_clip_rect == page
    assert canvas.pixelColor(20, 35) == QColor("#1565c0")
    assert canvas.pixelColor(20, 120) == QColor("white")


@pytest.mark.parametrize("dpi", (96, 192))
@pytest.mark.parametrize("fits", (True, False))
def test_actual_size_legend_never_clips_vertical_rows(qapp, dpi, fits):
    from geoworkbench.printing.print_layout import REFERENCE_PRINT_DPI
    from geoworkbench.printing.tablet_print import TabletPrintError

    track = QImage(100, 100, QImage.Format.Format_ARGB32)
    track.fill(QColor("#1565c0"))
    source_painter = QPainter(track)
    try:
        source_painter.fillRect(QRectF(0., 0., 100., 10.), QColor("#ef4444"))
        source_painter.fillRect(QRectF(0., 70., 100., 10.), QColor("#16a34a"))
    finally:
        source_painter.end()
    snapshot = TabletPrintSnapshot(
        (track,), AdaptiveColumnLayout((100,), spacing=0),
        content_height=100, header_height=80,
    )
    scale = dpi / REFERENCE_PRINT_DPI
    canvas = QImage(240, 240, QImage.Format.Format_ARGB32)
    dots_per_meter = round(dpi / 0.0254)
    canvas.setDotsPerMeterX(dots_per_meter)
    canvas.setDotsPerMeterY(dots_per_meter)
    canvas.fill(QColor("white"))
    page = QRectF(10., 10., 100. * scale, (80. if fits else 70.) * scale)
    painter = QPainter(canvas)
    try:
        if fits:
            paint_tablet_header_repeat(
                painter, page, snapshot, scale_mode=PrintScaleMode.ACTUAL_SIZE,
                fit_width=True,
            )
        else:
            with pytest.raises(TabletPrintError, match="выберите больший лист"):
                paint_tablet_header_repeat(
                    painter, page, snapshot, scale_mode=PrintScaleMode.ACTUAL_SIZE,
                    fit_width=True,
                )
    finally:
        painter.end()
    x = int(10 + 50 * scale)
    if fits:
        assert canvas.pixelColor(x, int(10 + 5 * scale)) == QColor("#ef4444")
        assert canvas.pixelColor(x, int(10 + 75 * scale)) == QColor("#16a34a")
    else:
        assert canvas.pixelColor(x, int(10 + 35 * scale)) == QColor("white")


@pytest.mark.parametrize("show_header", (True, False))
def test_physical_depth_coordinates_follow_actual_fit_draw(qapp, show_header):
    from geoworkbench.domain.models import IndexType
    from geoworkbench.printing.physical_depth_scale import (
        build_physical_depth_plan, validate_physical_depth_coordinates,
    )

    raster = QImage(200, 200, QImage.Format.Format_ARGB32)
    raster.fill(QColor("white"))
    source_painter = QPainter(raster)
    try:
        for y in (50, 100, 150):
            source_painter.fillRect(QRectF(0., y - 2., 200., 4.), QColor("#1565c0"))
    finally:
        source_painter.end()
    snapshot = TabletPrintSnapshot(
        (raster,), AdaptiveColumnLayout((100,), spacing=0),
        content_height=100, header_height=20, raster_scale=2.,
    )
    canvas = QImage(400, 400, QImage.Format.Format_ARGB32)
    canvas.setDotsPerMeterX(10000)
    canvas.setDotsPerMeterY(10000)
    canvas.fill(QColor("white"))
    painter = QPainter(canvas)
    observed = []
    try:
        painter.translate(3., 4.)
        painter.scale(2., 2.)
        paint_tablet_snapshot(
            painter, QRectF(10., 20., 100., 140.), snapshot,
            show_column_header=show_header, on_raster_placement=observed.append,
        )
    finally:
        painter.end()
    assert canvas.logicalDpiY() == 254
    evidence = TabletDepthRasterSamples(0, "curve", ((100., 50.), (102.5, 100.), (105., 150.)))
    coords = physical_depth_samples_from_placement(
        evidence, observed[0], device_dpi_y=canvas.logicalDpiY(),
    )
    # Independent pixel positions: the header crop removes 40 raster pixels,
    # and supersampling / painter scaling cancel each other.
    offset = 44. if show_header else 4.
    for (depth, mm), (expected_depth, raster_y) in zip(coords, evidence.samples, strict=True):
        expected_y = offset + raster_y
        assert depth == expected_depth
        assert mm == pytest.approx(expected_y / 10.)
        assert canvas.pixelColor(30, int(expected_y)) == QColor("#1565c0")
    plan = build_physical_depth_plan(
        axis_type=IndexType.MD, depth_unit="m", top_depth=100., bottom_depth=105.,
        denominator=500, first_graph_height_mm=10., regular_graph_height_mm=10.,
    )
    assert validate_physical_depth_coordinates(
        plan, page_index=1, samples=coords, tolerance_mm=0.01,
    ) == pytest.approx(0.)


def _depth_placement_for_validation():
    return TabletRasterPlacement(
        1, QRectF(50., 40., 100., 160.), QRectF(10., 30., 50., 80.),
        QRectF(10., 30., 50., 100.), QTransform(),
    )


@pytest.mark.parametrize("kind", ("track", "crop", "clip", "horizontal", "transform", "dpi", "order"))
def test_physical_depth_coordinates_reject_unusable_evidence(kind):
    placement = _depth_placement_for_validation()
    evidence = TabletDepthRasterSamples(1, "curve", ((100., 50.), (110., 100.), (120., 150.)))
    dpi = 96.
    if kind == "track":
        evidence = replace(evidence, track_index=0)
    elif kind == "crop":
        evidence = replace(evidence, samples=((100., 39.), (110., 100.), (120., 150.)))
    elif kind == "clip":
        placement = replace(placement, page_clip_rect=QRectF(10., 30., 50., 40.))
    elif kind == "horizontal":
        placement = replace(placement, page_clip_rect=QRectF(60., 30., 50., 100.))
    elif kind == "transform":
        placement = replace(placement, device_transform=QTransform().rotate(10.))
    elif kind == "dpi":
        dpi = float("nan")
    else:
        evidence = replace(evidence, samples=((100., 50.), (110., 150.), (120., 100.)))
    with pytest.raises(TabletPrintError):
        physical_depth_samples_from_placement(evidence, placement, device_dpi_y=dpi)


def test_physical_depth_coordinates_keep_original_horizontal_track_and_source_crop():
    placement = _depth_placement_for_validation()
    evidence = TabletDepthRasterSamples(1, "curve", ((100., 40.), (110., 120.), (120., 200.)))
    coords = physical_depth_samples_from_placement(evidence, placement, device_dpi_y=254.)
    assert [depth for depth, _ in coords] == [100., 110., 120.]
    assert [mm for _, mm in coords] == pytest.approx([3., 7., 11.])


@pytest.mark.parametrize("case", ("valid", "shift", "stretch", "missing", "duplicate", "wrong-axis",
                                  "wrong-unit", "wrong-interval", "coarse-tolerance"))
def test_physical_document_probe_checks_actual_column_evidence(qapp, case):
    import numpy as np

    from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain, IndexType
    from geoworkbench.printing.document_renderer import physical_depth_verification_probe
    from geoworkbench.printing.page_renderer import PageDepthCoordinates
    from geoworkbench.printing.physical_depth_scale import build_physical_depth_plan
    from geoworkbench.tablet.models import TabletLayout, TrackDefinition, TrackKind

    tablet = TabletView()
    tablet.resize(600, 500)
    tablet.set_layout_model(TabletLayout([
        TrackDefinition("depth", "Depth", TrackKind.DEPTH, width=120),
        TrackDefinition("curve", "Curve", TrackKind.CURVE, width=240),
    ]))
    tablet.set_dataset(Dataset("verify", "Verify", DatasetKind.GTI, DepthDomain.MD,
                               np.linspace(51., 251., 201)))
    tablet.show()
    qapp.processEvents()
    physical = build_physical_depth_plan(
        axis_type=IndexType.TVD if case == "wrong-axis" else IndexType.MD,
        depth_unit="ft" if case == "wrong-unit" else "m",
        top_depth=51., bottom_depth=251., denominator=500,
        first_graph_height_mm=150., regular_graph_height_mm=170.,
    )
    # On the short last vertical interval, sheet 7 follows a passport and two
    # horizontal continuations for each preceding interval.
    page = PrintDocumentPage(
        PrintPageSlice(211., 250. if case == "wrong-interval" else 251., 3, 3),
        PrintContinuationSlice(200., 400., 2, 2, 25.4 / 96),
        7, 8,
    )
    cover = PrintDocumentPage(
        PrintPageSlice(None, None, 1, 1), page.continuation, 1, 8, is_passport_page=True,
    )
    other = tuple(
        PrintDocumentPage(
            PrintPageSlice(p.top_depth, p.bottom_depth, p.index, p.total),
            PrintContinuationSlice(200. * (part - 1), 200. * part, part, 2, 25.4 / 96),
            2 + (p.index - 1) * 2 + part - 1, 8,
        )
        for p in physical.pages[:2] for part in (1, 2)
    )
    preceding = replace(page, index=6, continuation=PrintContinuationSlice(0., 200., 1, 2, 25.4 / 96))
    legend = replace(cover, index=8, is_passport_page=False, is_column_header_page=True)
    document = PrintDocumentPlan((cover, *other, preceding, page, legend), axis_unit="m")
    received = []

    def probe():
        return physical_depth_verification_probe(
            tablet, page, document, physical, device_dpi_y=300.,
            tolerance_mm=20. if case == "coarse-tolerance" else 0.01,
            receive=lambda *result: received.append(result),
        )

    try:
        if case in {"wrong-axis", "wrong-unit", "wrong-interval", "coarse-tolerance"}:
            with pytest.raises(ValueError):
                probe()
        else:
            check = probe()
            assert check.values == (211., 231., 251.)
            a = PageDepthCoordinates(0, "depth", ((211., 34.), (231., 74.), (251., 114.)))
            b = PageDepthCoordinates(1, "curve", ((211., 34.), (231., 74.), (251., 114.)))
            if case == "shift":
                b = replace(b, samples_mm=tuple((depth, y + 1.) for depth, y in b.samples_mm))
            elif case == "stretch":
                b = replace(b, samples_mm=((211., 34.), (231., 74.), (251., 115.)))
            coordinates = () if case == "missing" else (a, a) if case == "duplicate" else (a, b)
            if case == "valid":
                check.receive(coordinates)
                assert len(received) == 1
                observed_page, tracks = received[0]
                assert observed_page.index == 7 and observed_page.vertical.index == 3
                assert [(t.track_index, t.track_id, t.maximum_error_mm) for t in tracks] == [
                    (0, "depth", 0.), (1, "curve", 0.),
                ]
            else:
                with pytest.raises(ValueError):
                    check.receive(coordinates)
        if case != "valid":
            assert not received
    finally:
        tablet.close()


def test_full_document_depth_verification_requires_every_graph_sheet(qapp, monkeypatch):
    import numpy as np

    import geoworkbench.printing.document_renderer as renderer
    from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain, IndexType
    from geoworkbench.printing.page_renderer import PageDepthCoordinates
    from geoworkbench.printing.physical_depth_scale import build_physical_depth_plan
    from geoworkbench.tablet.models import TabletLayout, TrackDefinition, TrackKind

    tablet = TabletView()
    tablet.resize(600, 500)
    tablet.set_layout_model(TabletLayout([
        TrackDefinition("depth", "Depth", TrackKind.DEPTH, width=120),
        TrackDefinition("curve", "Curve", TrackKind.CURVE, width=240),
    ]))
    tablet.set_dataset(Dataset("full-verify", "Verify", DatasetKind.GTI, DepthDomain.MD,
                               np.linspace(100., 115., 151)))
    tablet.show()
    qapp.processEvents()
    tablet.set_visible_depth(102., 110.)
    before = tablet.visible_depth_range
    physical = build_physical_depth_plan(
        axis_type=IndexType.MD, depth_unit="m", top_depth=100., bottom_depth=115.,
        denominator=500, first_graph_height_mm=20., regular_graph_height_mm=20.,
    )
    parts = tuple(PrintContinuationSlice(float(i * 200), float((i + 1) * 200),
                                         i + 1, 2, 25.4 / 96) for i in range(2))
    cover = PrintDocumentPage(PrintPageSlice(None, None, 1, 1), parts[0], 1, 6,
                              is_passport_page=True)
    graphs = tuple(
        PrintDocumentPage(PrintPageSlice(p.top_depth, p.bottom_depth, p.index, p.total),
                          part, 2 + (p.index - 1) * 2 + part.index - 1, 6)
        for p in physical.pages for part in parts
    )
    legend = replace(cover, index=6, is_passport_page=False, is_column_header_page=True)
    original = PrintDocumentPlan((cover, *graphs, legend), axis_unit="m")
    job = PrintJobSettings(output_format=PrintOutputFormat.PRINTER)
    canvas = QImage(600, 800, QImage.Format.Format_ARGB32)
    painter = QPainter(canvas)

    class PageDevice:
        def newPage(self):
            return True

    try:
        for case in ("valid", "missing", "duplicate", "shift", "stretch", "missing-final",
                     "missing-continuation", "no-graphs", "failed-legend", "wrong-denominator",
                     "wrong-axis", "coarse-final-tolerance", "invalid-dpi"):
            document = original
            if case == "missing-continuation":
                remaining = (cover, *graphs[:-1], legend)
                document = replace(original, pages=tuple(
                    replace(page, index=i, total=len(remaining))
                    for i, page in enumerate(remaining, 1)
                ))
            elif case == "no-graphs":
                document = replace(original, pages=(replace(cover, total=1),))
            monkeypatch.setattr(renderer, "build_document_plan", lambda *a, **k: document)
            painted = []

            def paint(_widget, _painter, _rect, *, page, depth_probe, **kwargs):
                painted.append(page.index)
                if not page.has_vertical_range:
                    assert depth_probe is None
                    if case == "failed-legend" and page.is_column_header_page:
                        raise RuntimeError("synthetic device failure")
                    return
                assert depth_probe is not None
                assert tablet.visible_depth_range == pytest.approx((page.start, page.end))
                if (case == "missing" and page.index == 2
                        or case == "missing-final" and page.index == 5):
                    return
                # Synthetic, independently specified evidence at 2 mm/m,
                # with a shorter final interval. The real raster path is
                # exercised by the separate placement and PDF tests.
                top = 30. if page.vertical.index == 1 else 10.
                if case == "shift" and page.index == 3:
                    top += 1.
                samples = tuple((depth, top + (depth - page.start) * 2.)
                                for depth in depth_probe.values)
                if case == "stretch" and page.index == 5:
                    samples = samples[:-1] + ((samples[-1][0], samples[-1][1] + 1.),)
                part = page.continuation.index - 1
                coordinates = (PageDepthCoordinates(part, ("depth", "curve")[part], samples),)
                depth_probe.receive(coordinates)
                if case == "duplicate" and page.index == 2:
                    depth_probe.receive(coordinates)

            monkeypatch.setattr(renderer, "paint_document_page", paint)

            def render():
                candidate = physical
                if case == "wrong-denominator":
                    candidate = replace(physical, denominator=1000)
                elif case == "wrong-axis":
                    candidate = replace(physical, axis_type=IndexType.TVD)
                return renderer.paint_verified_document_pages(
                    tablet, painter, PageDevice(), QRectF(0., 0., 600., 800.),
                    job=job, context=PrintDocumentContext("Verify"), physical_plan=candidate,
                    device_dpi_y=0. if case == "invalid-dpi" else 300.,
                    tolerance_mm=3. if case == "coarse-final-tolerance" else 0.01,
                    high_quality=False,
                )

            if case == "valid":
                result = render()
                assert result.document_plan == original and result.physical_plan == physical
                assert [sheet.page.index for sheet in result.sheets] == [2, 3, 4, 5]
                assert result.maximum_error_mm == 0.
                assert result.sheets[-1].tracks[0].samples_mm == (
                    (110., 10.), (112.5, 15.), (115., 20.),
                )
                assert painted == [1, 2, 3, 4, 5, 6]
            else:
                with pytest.raises(RuntimeError if case == "failed-legend" else ValueError):
                    render()
                if case in {"wrong-denominator", "wrong-axis", "coarse-final-tolerance",
                            "invalid-dpi", "missing-continuation", "no-graphs"}:
                    assert not painted  # Reject even before submitting the passport.
            assert tablet.visible_depth_range == before
    finally:
        painter.end()
        tablet.close()
