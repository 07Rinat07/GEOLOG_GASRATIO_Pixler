from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter
from PySide6.QtWidgets import QLabel
import pytest

from geoworkbench.printing.widget_print import WidgetPrintError, render_widget_to_printer


def _pdf_writer(path) -> QPdfWriter:
    writer = QPdfWriter(str(path))
    writer.setResolution(300)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageOrientation(QPageLayout.Orientation.Portrait)
    return writer


def test_widget_print_renderer_writes_pdf_writer_output(qapp, tmp_path) -> None:
    widget = QLabel("Print preview")
    widget.resize(640, 360)
    widget.show()
    qapp.processEvents()
    target = tmp_path / "preview.pdf"
    writer = _pdf_writer(target)

    render_widget_to_printer(widget, writer)
    del writer

    payload = target.read_bytes()
    assert payload.startswith(b"%PDF-")
    assert b"%%EOF" in payload[-1024:]
    widget.close()


def test_widget_print_renderer_rejects_zero_sized_widget(qapp, tmp_path) -> None:
    widget = QLabel("Hidden")
    widget.resize(0, 0)
    writer = _pdf_writer(tmp_path / "zero-sized.pdf")

    with pytest.raises(WidgetPrintError, match="размера"):
        render_widget_to_printer(widget, writer)
    del writer


def test_tablet_print_renderer_includes_all_tracks_and_restores_screen_widths(
    qapp, tmp_path
) -> None:
    import numpy as np

    from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
    from geoworkbench.printing.page_settings import PrintOrientation, PrintPageSettings
    from geoworkbench.tablet.models import TabletLayout, TrackDefinition, TrackKind
    from geoworkbench.tablet.tablet_view import TabletView

    dataset = Dataset(
        "dataset-print",
        "Dataset",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([100.0, 110.0, 120.0]),
    )
    view = TabletView()
    view.resize(900, 620)
    view.set_layout_model(
        TabletLayout(
            [
                TrackDefinition("depth", "Depth", TrackKind.DEPTH, width=120),
                TrackDefinition("one", "One", TrackKind.CURVE, width=420),
                TrackDefinition("two", "Two", TrackKind.CURVE, width=360),
                TrackDefinition("three", "Three", TrackKind.TEXT, width=520),
            ]
        )
    )
    view.set_dataset(dataset)
    view.show()
    qapp.processEvents()
    original_widths = tuple(item.widget.width() for item in view.printable_tracks())

    target = tmp_path / "tablet-a4.pdf"
    writer = _pdf_writer(target)
    settings = PrintPageSettings(orientation=PrintOrientation.PORTRAIT)
    writer.setPageSize(settings.qt_page_size)
    writer.setPageOrientation(settings.qt_orientation)

    render_widget_to_printer(view, writer, fit_form_columns=True)
    del writer

    assert target.read_bytes().startswith(b"%PDF-")
    assert len(view.printable_tracks()) == 4
    assert tuple(item.widget.width() for item in view.printable_tracks()) == original_widths
    view.close()


def test_tablet_snapshot_filters_tracks_and_restores_print_grid_state(qapp, monkeypatch) -> None:
    import numpy as np
    from PySide6.QtGui import QImage

    from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
    from geoworkbench.printing.tablet_print import capture_tablet_print_snapshot
    from geoworkbench.tablet.grid_renderer import TabletGridOverlay, TabletGridRenderer
    from geoworkbench.tablet.models import TabletLayout, TrackDefinition, TrackKind
    from geoworkbench.tablet.tablet_view import TabletView

    dataset = Dataset(
        "dataset-snapshot-grid",
        "Dataset",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([47.0, 72.0, 97.0]),
    )
    view = TabletView()
    view.resize(700, 520)
    view.set_layout_model(
        TabletLayout(
            [
                TrackDefinition("depth", "Depth", TrackKind.DEPTH, width=120),
                TrackDefinition("one", "One", TrackKind.CURVE, width=360),
            ]
        )
    )
    view.set_dataset(dataset)
    view.show()
    qapp.processEvents()
    rendered = view.printable_tracks()
    target = next(item for item in rendered if item.definition.track_id == "one")
    target_overlay = TabletGridRenderer.overlay_for(target.widget.plot)
    assert target_overlay is not None
    original_widths = tuple(item.widget.width() for item in rendered)

    suppression_calls: list[tuple[TabletGridOverlay, bool]] = []
    print_mode_calls: list[tuple[TabletGridOverlay, bool]] = []
    original_set_suppressed = TabletGridOverlay.set_print_suppressed
    original_set_print_mode = TabletGridOverlay.set_print_mode

    def record_suppressed(self: TabletGridOverlay, suppressed: bool) -> None:
        suppression_calls.append((self, suppressed))
        original_set_suppressed(self, suppressed)

    def record_print_mode(self: TabletGridOverlay, enabled: bool) -> None:
        print_mode_calls.append((self, enabled))
        original_set_print_mode(self, enabled)

    monkeypatch.setattr(TabletGridOverlay, "set_print_suppressed", record_suppressed)
    monkeypatch.setattr(TabletGridOverlay, "set_print_mode", record_print_mode)

    snapshot = capture_tablet_print_snapshot(
        view,
        page_aspect_ratio=1.4,
        included_track_ids=("one",),
        grid_print_overrides={"one": False},
    )

    assert len(snapshot.pixmaps) == 1
    assert isinstance(snapshot.pixmaps[0], QImage)
    assert len(snapshot.layout.widths) == 1
    assert suppression_calls == [(target_overlay, True), (target_overlay, False)]
    assert print_mode_calls == [(target_overlay, True), (target_overlay, False)]
    assert target_overlay.print_suppressed is False
    assert target_overlay.print_mode is False
    assert tuple(item.widget.width() for item in rendered) == original_widths
    view.close()


def test_continuation_captures_only_intersecting_tracks_and_preserves_full_layout(qapp, monkeypatch):
    import numpy as np
    from PySide6.QtGui import QImage

    from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
    from geoworkbench.printing.form_column_layout import original_column_layout
    from geoworkbench.printing.print_layout import PrintContinuationSlice
    from geoworkbench.printing.tablet_print import capture_tablet_print_snapshot
    from geoworkbench.tablet.models import TabletLayout, TrackDefinition, TrackKind
    from geoworkbench.tablet.tablet_view import TabletTrackWidget, TabletView

    dataset = Dataset("strip", "Strip", DatasetKind.GTI, DepthDomain.MD,
                      np.array([100., 110., 120.]))
    view = TabletView()
    view.resize(900, 620)
    view.set_layout_model(TabletLayout([
        TrackDefinition("depth", "Depth", TrackKind.DEPTH, width=120),
        TrackDefinition("one", "One", TrackKind.CURVE, width=300),
        TrackDefinition("two", "Two", TrackKind.CURVE, width=350),
        TrackDefinition("three", "Three", TrackKind.TEXT, width=450),
    ]))
    view.set_dataset(dataset)
    view.show()
    qapp.processEvents()
    tracks = view.printable_tracks()
    layout = original_column_layout([item.definition for item in tracks])
    widths_before = tuple(item.widget.width() for item in tracks)
    size_before = view.size()
    range_before = view.visible_depth_range
    left = float(layout.widths[0] + layout.spacing + 10)
    right = float(layout.widths[0] + layout.widths[1] + 2 * layout.spacing + 10)
    continuation = PrintContinuationSlice(left, right, 2, 3, 25.4 / 96)
    rendered_widgets = []
    original_render = TabletTrackWidget.render

    def record_render(widget, *args, **kwargs):
        rendered_widgets.append(widget)
        return original_render(widget, *args, **kwargs)

    monkeypatch.setattr(TabletTrackWidget, "render", record_render)
    try:
        snapshot = capture_tablet_print_snapshot(
            view, page_aspect_ratio=1.4, fit_columns=False,
            target_content_height=700, raster_scale=2.5, continuation=continuation,
        )
        assert snapshot.layout == layout
        assert rendered_widgets == [tracks[1].widget, tracks[2].widget]
        assert snapshot.pixmaps[0] is None and snapshot.pixmaps[3] is None
        assert isinstance(snapshot.pixmaps[1], QImage)
        assert isinstance(snapshot.pixmaps[2], QImage)
        assert view.size() == size_before
        assert tuple(item.widget.width() for item in tracks) == widths_before
        assert view.visible_depth_range == range_before

        rendered_widgets.clear()
        full = capture_tablet_print_snapshot(
            view, page_aspect_ratio=1.4, fit_columns=False,
            target_content_height=700, raster_scale=2.5,
        )
        assert full.layout == snapshot.layout
        assert full.header_height == snapshot.header_height
        assert full.content_height == snapshot.content_height
        assert rendered_widgets == [item.widget for item in tracks]
        partial_bytes = sum(image.sizeInBytes() for image in snapshot.pixmaps if isinstance(image, QImage))
        full_bytes = sum(image.sizeInBytes() for image in full.pixmaps if isinstance(image, QImage))
        assert 0 < partial_bytes < full_bytes
    finally:
        view.close()


@pytest.mark.parametrize("header_only", (False, True))
def test_partial_snapshot_paints_identically_to_full_for_covered_strip_and_rejects_other_strips(
    qapp, header_only,
):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter

    from geoworkbench.printing.form_column_layout import AdaptiveColumnLayout
    from geoworkbench.printing.print_layout import PrintContinuationSlice, PrintScaleMode
    from geoworkbench.printing.tablet_print import (
        TabletPrintError, TabletPrintSnapshot, paint_tablet_header_repeat, paint_tablet_snapshot,
    )

    rasters = []
    for color in ("#ff0000", "#00ff00", "#0000ff"):
        image = QImage(100, 120, QImage.Format.Format_ARGB32)
        image.fill(QColor(color))
        rasters.append(image)
    layout = AdaptiveColumnLayout((100, 100, 100), spacing=2)
    full = TabletPrintSnapshot(tuple(rasters), layout, 120, 20)
    partial = TabletPrintSnapshot((None, rasters[1], rasters[2]), layout, 120, 20)
    covered = PrintContinuationSlice(110., 250., 2, 3, 25.4 / 96)
    uncovered = PrintContinuationSlice(0., 100., 1, 3, 25.4 / 96)
    paint = paint_tablet_header_repeat if header_only else paint_tablet_snapshot

    def render(snapshot, continuation, mode=PrintScaleMode.ACTUAL_SIZE):
        canvas = QImage(180, 180, QImage.Format.Format_ARGB32)
        canvas.fill(QColor("white"))
        painter = QPainter(canvas)
        try:
            paint(painter, QRectF(0., 0., 180., 180.), snapshot,
                  scale_mode=mode, continuation=continuation)
        finally:
            painter.end()
        return canvas

    assert render(full, covered) == render(partial, covered)
    with pytest.raises(TabletPrintError, match="does not cover"):
        render(partial, uncovered)
    with pytest.raises(TabletPrintError, match="does not cover"):
        render(partial, None, PrintScaleMode.FIT)


def test_capture_depth_samples_use_live_plot_coordinates_and_selected_strip(qapp, monkeypatch):
    import numpy as np
    from PySide6.QtCore import QPointF

    from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
    from geoworkbench.printing.form_column_layout import original_column_layout
    from geoworkbench.printing.print_layout import PrintContinuationSlice
    from geoworkbench.printing.tablet_print import capture_tablet_print_snapshot
    from geoworkbench.tablet.models import TabletLayout, TrackDefinition, TrackKind
    from geoworkbench.tablet.tablet_view import TabletTrackWidget, TabletView

    view = TabletView()
    view.resize(900, 620)
    view.set_layout_model(TabletLayout([
        TrackDefinition("depth", "Depth", TrackKind.DEPTH, width=120),
        TrackDefinition("curve", "Curve", TrackKind.CURVE, width=300),
    ]))
    view.set_dataset(Dataset("sample", "Sample", DatasetKind.GTI, DepthDomain.MD,
                             np.array([100., 110., 120.])))
    view.show()
    qapp.processEvents()
    tracks = view.printable_tracks()
    layout = original_column_layout([item.definition for item in tracks])
    left = float(layout.widths[0] + layout.spacing)
    continuation = PrintContinuationSlice(left, float(layout.total_width), 2, 2, 25.4 / 96)
    values = (100., 110., 120.)
    scale = 2.5
    original_render = TabletTrackWidget.render
    expected = []

    def record_render(widget, *args, **kwargs):
        result = original_render(widget, *args, **kwargs)
        plot = widget.plot
        box = plot.getViewBox()
        x_min, x_max = box.viewRange()[0]
        for value in values:
            scene = box.mapViewToScene(QPointF((x_min + x_max) / 2., value))
            point = plot.viewport().mapTo(widget, plot.mapFromScene(scene))
            expected.append(point.y() * scale)
        return result

    monkeypatch.setattr(TabletTrackWidget, "render", record_render)
    before = view.size(), view.visible_depth_range
    try:
        snapshot = capture_tablet_print_snapshot(
            view, page_aspect_ratio=1.4, fit_columns=False, continuation=continuation,
            raster_scale=scale, target_content_height=700, depth_sample_values=values,
        )
        assert snapshot.pixmaps[0] is None
        assert len(snapshot.depth_raster_samples) == 1
        evidence = snapshot.depth_raster_samples[0]
        assert (evidence.track_index, evidence.track_id) == (1, "curve")
        assert tuple(depth for depth, _ in evidence.samples) == values
        ys = tuple(y for _, y in evidence.samples)
        assert len(expected) == 3
        # QWidget's independent integer mapping rounds by at most one pixel.
        assert ys == pytest.approx(expected, abs=scale)
        assert ys[0] < ys[1] < ys[2]
        assert ys[1] - ys[0] == pytest.approx(ys[2] - ys[1], abs=1e-6)
        assert (view.size(), view.visible_depth_range) == before
        default = capture_tablet_print_snapshot(
            view, page_aspect_ratio=1.4, fit_columns=False, continuation=continuation,
        )
        assert default.depth_raster_samples == ()
    finally:
        view.close()


@pytest.mark.parametrize("values", ((100., 120.), (100., 100., 120.),
                                    (100., 120., 110.), (100., float("nan"), 120.)))
def test_capture_rejects_invalid_depth_sample_values_before_layout(qapp, values):
    from geoworkbench.printing.tablet_print import TabletPrintError, capture_tablet_print_snapshot
    from geoworkbench.tablet.tablet_view import TabletView

    view = TabletView()
    try:
        with pytest.raises(TabletPrintError, match="three increasing finite"):
            capture_tablet_print_snapshot(
                view, page_aspect_ratio=1.4, depth_sample_values=values,
            )
    finally:
        view.close()


@pytest.mark.parametrize("mode", ("fit", "repeated", "continuation"))
def test_page_depth_probe_observes_real_tablet_graph(qapp, mode):
    import numpy as np
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter

    from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
    from geoworkbench.printing.form_column_layout import original_column_layout
    from geoworkbench.printing.page_renderer import (
        PageDepthCoordinateProbe, paint_widget_page,
    )
    from geoworkbench.printing.print_layout import PrintContinuationSlice, PrintScaleMode
    from geoworkbench.tablet.models import TabletLayout, TrackDefinition, TrackKind
    from geoworkbench.tablet.tablet_view import TabletView

    view = TabletView()
    view.resize(900, 620)
    view.set_layout_model(TabletLayout([
        TrackDefinition("depth", "Depth", TrackKind.DEPTH, width=120),
        TrackDefinition("curve", "Curve", TrackKind.CURVE, width=300),
    ]))
    view.set_dataset(Dataset("probe", "Probe", DatasetKind.GTI, DepthDomain.MD,
                             np.array([100., 110., 120.])))
    view.show()
    qapp.processEvents()
    before = view.size(), view.visible_depth_range
    tracks = view.printable_tracks()
    widths = tuple(item.widget.width() for item in tracks)
    layout = original_column_layout([item.definition for item in tracks])
    continuation = None
    scale_mode = PrintScaleMode.FIT
    if mode == "continuation":
        scale_mode = PrintScaleMode.ACTUAL_SIZE
        continuation = PrintContinuationSlice(
            float(layout.widths[0] + layout.spacing), float(layout.total_width),
            2, 2, 25.4 / 96,
        )

    canvas = QImage(500, 1800, QImage.Format.Format_ARGB32)
    canvas.setDotsPerMeterX(round(96 / 0.0254))
    canvas.setDotsPerMeterY(round(96 / 0.0254))
    values = (102., 110., 118.)
    received = []
    probe = PageDepthCoordinateProbe(values, canvas.logicalDpiY(), received.append)
    painter = QPainter(canvas)
    try:
        paint_widget_page(
            view, painter, QRectF(10., 10., 400., 1600.),
            fit_form_columns=False, scale_mode=scale_mode, continuation=continuation,
            repeat_column_header_at_bottom=(mode == "repeated"),
            show_column_header=(mode != "continuation"), high_quality=False,
            depth_probe=probe,
        )
        assert len(received) == 1
        expected = [(1, "curve")] if mode == "continuation" else [(0, "depth"), (1, "curve")]
        assert [(item.track_index, item.track_id) for item in received[0]] == expected
        for item in received[0]:
            assert tuple(value for value, _ in item.samples_mm) == values
            y0, y1, y2 = (y for _, y in item.samples_mm)
            assert y0 < y1 < y2
            assert y1 - y0 == pytest.approx(y2 - y1, abs=1e-5)
        assert (view.size(), view.visible_depth_range) == before
        assert tuple(item.widget.width() for item in view.printable_tracks()) == widths
        paint_widget_page(
            view, painter, QRectF(10., 10., 400., 1600.), fit_form_columns=False,
            high_quality=False,
        )
        assert len(received) == 1
    finally:
        painter.end()
        view.close()


@pytest.mark.parametrize("values,dpi", (
    ((100., 120.), 96.), ((100., 100., 120.), 96.),
    ((100., 110., 120.), 0.), ((100., 110., 120.), float("nan")),
))
def test_page_depth_probe_rejects_invalid_request(values, dpi):
    from geoworkbench.printing.page_renderer import PageDepthCoordinateProbe

    with pytest.raises(ValueError):
        PageDepthCoordinateProbe(values, dpi, lambda _result: None)


def test_page_depth_probe_rejects_non_tablet_graph(qapp):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter
    from geoworkbench.printing.page_renderer import (
        PageDepthCoordinateProbe, PageRenderError, paint_widget_page,
    )

    widget = QLabel("Not a depth graph")
    widget.resize(100, 100)
    canvas = QImage(200, 200, QImage.Format.Format_ARGB32)
    painter = QPainter(canvas)
    received = []
    try:
        with pytest.raises(PageRenderError, match="tablet graph page"):
            paint_widget_page(
                widget, painter, QRectF(0., 0., 100., 100.),
                depth_probe=PageDepthCoordinateProbe((100., 110., 120.), 96., received.append),
            )
        assert not received
    finally:
        painter.end()
        widget.close()


@pytest.mark.parametrize("dpi,first", ((72, 1), (300, 2)))
def test_document_depth_probe_measures_selected_pdf_graph_pages(qapp, tmp_path, dpi, first):
    import fitz
    import numpy as np
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainter
    from shiboken6 import delete

    from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
    from geoworkbench.printing.document_renderer import (
        PrintDocumentContext, build_document_plan, paint_document_pages,
    )
    from geoworkbench.printing.page_renderer import PageDepthCoordinateProbe
    from geoworkbench.printing.page_settings import PrintPageSettings
    from geoworkbench.printing.pagination import PrintPaginationSettings, PrintRangeMode
    from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat
    from geoworkbench.tablet.models import TabletLayout, TrackDefinition, TrackKind
    from geoworkbench.tablet.tablet_view import TabletView

    view = TabletView()
    view.resize(900, 620)
    view.set_layout_model(TabletLayout([
        TrackDefinition("depth", "Depth", TrackKind.DEPTH, width=120),
        TrackDefinition("curve", "Curve", TrackKind.CURVE, width=300),
    ]))
    view.set_dataset(Dataset("doc-probe", "Probe", DatasetKind.GTI, DepthDomain.MD,
                             np.linspace(100., 120., 201)))
    view.show()
    qapp.processEvents()
    before = view.size(), view.visible_depth_range
    widths = tuple(item.widget.width() for item in view.printable_tracks())
    target = tmp_path / "depth-probe.pdf"
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF, target=target, dpi=dpi,
        page=PrintPageSettings(fit_form_columns=False),
        pagination=PrintPaginationSettings(range_mode=PrintRangeMode.FULL, units_per_page=10.),
        repeat_column_header_at_bottom=True,
    )
    context = PrintDocumentContext("Probe")
    plan = build_document_plan(view, job, context=context)
    assert len(plan.pages) >= 3 and plan.pages[-1].is_column_header_page
    writer = _pdf_writer(target)
    writer.setResolution(dpi)
    writer.setPageMargins(job.page.qt_margins, QPageLayout.Unit.Millimeter)
    requested = []
    observed = []

    def make_probe(page, document_plan):
        assert page.has_vertical_range and not page.is_column_header_page
        assert document_plan.pages[page.index - 1] == page
        assert view.visible_depth_range == pytest.approx((page.start, page.end))
        requested.append(page.index)
        values = tuple(page.start + (page.end - page.start) * fraction
                       for fraction in (0.2, 0.5, 0.8))

        def receive(coordinates):
            observed.append((page, coordinates))

        return PageDepthCoordinateProbe(values, writer.logicalDpiY(), receive)

    painter = QPainter(writer)
    try:
        result = paint_document_pages(
            view, painter, writer, QRectF(0., 0., writer.width(), writer.height()),
            job=job, context=context, high_quality=False, first_page=first,
            depth_probe_factory=make_probe,
        )
        assert result == plan
        expected = [page.index for page in plan.pages
                    if page.index >= first and page.has_vertical_range]
        assert requested == expected
        assert [page.index for page, _ in observed] == expected
        assert observed
        for page, coords in observed:
            assert [(item.track_index, item.track_id) for item in coords] == [
                (0, "depth"), (1, "curve"),
            ]
            for item in coords:
                assert page.start < item.samples_mm[0][0] < item.samples_mm[-1][0] < page.end
                y0, y1, y2 = (y for _, y in item.samples_mm)
                assert 0. <= y0 < y1 < y2 <= 297.
                assert y1 - y0 == pytest.approx(y2 - y1, abs=1e-5)
        assert (view.size(), view.visible_depth_range) == before
        assert tuple(item.widget.width() for item in view.printable_tracks()) == widths
    finally:
        painter.end()
        delete(writer)
        view.close()

    with fitz.open(target) as pdf:
        assert len(pdf) == plan.page_count - first + 1


def test_document_depth_probe_rejects_out_of_page_samples_and_restores_range(qapp):
    import numpy as np
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter

    from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
    from geoworkbench.printing.document_renderer import PrintDocumentContext, paint_document_pages
    from geoworkbench.printing.page_renderer import PageDepthCoordinateProbe
    from geoworkbench.printing.pagination import PrintPaginationSettings, PrintRangeMode
    from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat
    from geoworkbench.tablet.models import TabletLayout, TrackDefinition, TrackKind
    from geoworkbench.tablet.tablet_view import TabletView

    view = TabletView()
    view.resize(900, 620)
    view.set_layout_model(TabletLayout([
        TrackDefinition("depth", "Depth", TrackKind.DEPTH, width=120),
    ]))
    view.set_dataset(Dataset("probe-invalid", "Probe", DatasetKind.GTI, DepthDomain.MD,
                             np.linspace(100., 120., 201)))
    view.show()
    qapp.processEvents()
    view.set_visible_depth(102., 118.)
    before = view.visible_depth_range
    canvas = QImage(800, 1000, QImage.Format.Format_ARGB32)
    painter = QPainter(canvas)
    received = []
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PRINTER,
        pagination=PrintPaginationSettings(range_mode=PrintRangeMode.FULL, units_per_page=10.),
    )

    def make_probe(page, _plan):
        assert view.visible_depth_range == pytest.approx((page.start, page.end))
        return PageDepthCoordinateProbe(
            (page.start - 1., page.start, page.end), canvas.logicalDpiY(), received.append,
        )

    try:
        with pytest.raises(ValueError, match="planned page interval"):
            paint_document_pages(
                view, painter, canvas, QRectF(0., 0., 800., 1000.),
                job=job, context=PrintDocumentContext("Probe"),
                depth_probe_factory=make_probe,
            )
        assert view.visible_depth_range == before
        assert not received
    finally:
        painter.end()
        view.close()
