"""Complete column-row pagination for oversized actual-size legends."""
from __future__ import annotations

from dataclasses import replace

import fitz
import numpy as np
import pytest

from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain, MasterlogHeaderElement, MasterlogTemplate
from geoworkbench.printing.document_export import export_document_pdf
from geoworkbench.printing.document_renderer import PrintDocumentContext, build_document_plan
from geoworkbench.printing.page_settings import PrintOrientation, PrintPageFormat, PrintPageSettings
from geoworkbench.printing.pagination import PrintPaginationSettings, PrintRangeMode
from geoworkbench.printing.print_job import PrintHeaderPlacement, PrintJobSettings, PrintOutputFormat
from geoworkbench.printing.print_layout import PrintScaleMode
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.localization import AppLanguage
from geoworkbench.tablet.models import TabletLayout, TrackDefinition, TrackKind
from geoworkbench.tablet.tablet_view import TabletTrackWidget, TabletView
from geoworkbench.printing.form_column_layout import original_column_layout


def _oversized_tablet(*, gas_title="Synthetic gas", gas_width=250, visible_span=40.):
    depth = np.linspace(1000.0, 1080.0, 81)
    dataset = Dataset("synthetic-legend", "Synthetic legend", DatasetKind.GTI, DepthDomain.MD, depth)
    mnemonics = [f"G{i:02d}" for i in range(1, 19)]
    for index, mnemonic in enumerate(mnemonics, 1):
        dataset.upsert_curve(mnemonic, index + np.sin(depth / (8.0 + index * .2)), unit="ppm", description=mnemonic)
    tablet = TabletView()
    tablet.resize(1000, 760)
    tablet.set_layout_and_dataset(TabletLayout([
        TrackDefinition("depth", "Depth", TrackKind.DEPTH, width=65),
        TrackDefinition("gas", gas_title, TrackKind.GAS, mnemonics, width=gas_width),
        TrackDefinition("small", "Short legend", TrackKind.GAS, mnemonics[:3], width=150),
    ], visible_depth_top=1000.0, visible_depth_bottom=1000.0 + visible_span), dataset)
    return tablet, mnemonics


@pytest.mark.parametrize("repeat", (False, True))
@pytest.mark.parametrize("passport", (False, True))
def test_actual_size_oversized_legend_is_paginated_without_losing_graph(
    qapp, tmp_path, monkeypatch, repeat, passport,
):
    tablet, mnemonics = _oversized_tablet()
    tablet.show()
    qapp.processEvents()
    old_range = tablet.visible_depth_range
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF,
        target=tmp_path / "oversized.pdf",
        dpi=150,
        page=PrintPageSettings(page_format=PrintPageFormat.A4,
                               orientation=PrintOrientation.LANDSCAPE,
                               scale_mode=PrintScaleMode.ACTUAL_SIZE),
        pagination=PrintPaginationSettings(range_mode=PrintRangeMode.CUSTOM,
                                           custom_start=1005., custom_end=1075.,
                                           units_per_page=35.),
        header_placement=PrintHeaderPlacement.FIRST_PAGE,
        repeat_column_header_at_bottom=repeat,
        strict_unicode=False,
    )
    context = PrintDocumentContext("Masterlog")
    if passport:
        context = PrintDocumentContext(
            "Masterlog",
            header_template=MasterlogTemplate("synthetic-cover", "Masterlog", header_height_mm=100.0,
                header_elements=[MasterlogHeaderElement("t", "text", 0., 0., 277., 100.,
                                                          {"text": "SYNTHETIC PASSPORT"})]),
            session=ProjectSession(),
        )
    gas_track = next(item for item in tablet.printable_tracks() if item.definition.track_id == "gas")
    assert set(gas_track.curve_items or ()) == set(mnemonics)
    observed = []
    short_observed = []
    original = TabletTrackWidget.render

    def capture(widget, *args, **kwargs):
        if widget.definition.track_id == "gas":
            assert set(gas_track.curve_items or ()) == set(mnemonics)
            observed.append(tuple(key for key, label in widget._curve_header_labels.items()
                                  if not label.isHidden()))
        elif widget.definition.track_id == "small":
            short_observed.append(tuple(key for key, label in widget._curve_header_labels.items()
                                        if not label.isHidden()))
        return original(widget, *args, **kwargs)

    monkeypatch.setattr(TabletTrackWidget, "render", capture)
    try:
        plan = build_document_plan(tablet, job, context=context)
        assert plan.continuation_count == 1
        graphs = [page for page in plan.pages if page.has_vertical_range]
        legends = [page for page in plan.pages if page.is_column_header_page]
        assert len(graphs) == 2 and len(legends) >= 2
        assert graphs[0].start == 1005.0 and graphs[-1].end == 1075.0
        assert graphs[0].end == graphs[1].start
        assert all(page.suppress_column_header for page in graphs)
        head = [p for p in legends if p.index < graphs[0].index]
        tail = [p for p in legends if p.index > graphs[-1].index]
        assert head and bool(tail) == repeat
        assert [i for p in head for i in range(*p.column_header_rows)] == list(range(len(mnemonics)))
        if repeat:
            assert [p.column_header_rows for p in tail] == [p.column_header_rows for p in head]
        assert sum(p.is_passport_page for p in plan.pages) == int(passport)
        result = export_document_pdf(tablet, job.target, job, context=context, overwrite=True)
        assert result.page_count == plan.page_count
        assert tablet.visible_depth_range == old_range
        assert len(observed) == len(graphs) + len(legends)
        expected = [tuple(mnemonics[slice(*p.column_header_rows)]) if p.is_column_header_page
                    else () for p in plan.pages if not p.is_passport_page]
        assert observed == expected
        assert short_observed == [tuple(mnemonics[:3][slice(*p.column_header_rows)])
                                  if p.is_column_header_page else ()
                                  for p in plan.pages if not p.is_passport_page]
        widths = original_column_layout([item.definition for item in tablet.printable_tracks()]).widths
        with fitz.open(job.target) as pdf:
            assert len(pdf) == plan.page_count
            for p, rendered in zip(plan.pages, pdf, strict=True):
                if p.is_passport_page:
                    assert "SYNTHETIC PASSPORT" in rendered.get_text()
                    continue
                images = rendered.get_image_info()
                assert len(images) == len(widths)
                for image, width in zip(sorted(images, key=lambda i: i["bbox"][0]), widths, strict=True):
                    box = fitz.Rect(image["bbox"])
                    assert rendered.rect.contains(box)
                    assert box.width == pytest.approx(width * 72.0 / 96.0, abs=1.0)
                if p.has_vertical_range:
                    assert max(fitz.Rect(i["bbox"]).height for i in images) > 450
        gas = next(item.widget for item in tablet.printable_tracks() if item.definition.track_id == "gas")
        assert tuple(gas._curve_header_labels) == tuple(mnemonics)
        assert all(not label.isHidden() for label in gas._curve_header_labels.values())
        small = next(item.widget for item in tablet.printable_tracks() if item.definition.track_id == "small")
        assert all(not label.isHidden() for label in small._curve_header_labels.values())
    finally:
        tablet.close()
        qapp.processEvents()


def test_legend_slice_render_failure_restores_all_screen_rows(qapp, monkeypatch):
    from geoworkbench.printing.tablet_print import TabletPrintError, capture_tablet_print_snapshot

    tablet, _ = _oversized_tablet()
    tablet.show()
    qapp.processEvents()
    before_range = tablet.visible_depth_range
    gas = next(item.widget for item in tablet.printable_tracks() if item.definition.track_id == "gas")
    before = tuple((key, label.isHidden()) for key, label in gas._curve_header_labels.items())
    before_size = tablet.size()
    original = TabletTrackWidget.render
    observed = []

    def fail_on_slice(widget, *args, **kwargs):
        if widget is gas:
            observed.extend(key for key, label in widget._curve_header_labels.items()
                            if not label.isHidden())
            raise RuntimeError("synthetic legend render failure")
        return original(widget, *args, **kwargs)

    try:
        with pytest.raises(TabletPrintError, match="Invalid print legend row slice"):
            capture_tablet_print_snapshot(tablet, page_aspect_ratio=1.4, fit_columns=False,
                                          target_content_height=1, legend_rows=(0, 19))
        monkeypatch.setattr(TabletTrackWidget, "render", fail_on_slice)
        with pytest.raises(RuntimeError, match="synthetic legend render failure"):
            capture_tablet_print_snapshot(tablet, page_aspect_ratio=1.4, fit_columns=False,
                                          target_content_height=1, legend_rows=(11, 18))
        assert observed == [f"G{i:02d}" for i in range(12, 19)]
        assert tuple((key, label.isHidden()) for key, label in gas._curve_header_labels.items()) == before
        assert tablet.size() == before_size
        assert tablet.visible_depth_range == before_range
        assert gas._print_legend_visibility is None
    finally:
        tablet.close()
        qapp.processEvents()


def test_oversized_legend_with_every_page_passport_still_refuses(qapp):
    tablet, _ = _oversized_tablet()
    tablet.show()
    qapp.processEvents()
    try:
        job = PrintJobSettings(
            output_format=PrintOutputFormat.PRINTER,
            page=PrintPageSettings(page_format=PrintPageFormat.A4,
                                   orientation=PrintOrientation.LANDSCAPE,
                                   scale_mode=PrintScaleMode.ACTUAL_SIZE),
            pagination=PrintPaginationSettings(range_mode=PrintRangeMode.FULL, units_per_page=35.0),
            header_placement=PrintHeaderPlacement.EVERY_PAGE,
        )
        context = PrintDocumentContext(
            "Masterlog", header_template=MasterlogTemplate("cover", "Masterlog", header_height_mm=100.),
            session=ProjectSession(),
        )
        with pytest.raises(ValueError, match="leave no room for the graph"):
            build_document_plan(tablet, job, context=context)
    finally:
        tablet.close()
        qapp.processEvents()


@pytest.mark.parametrize("repeat, overlap, passport, dpi", (
    (False, 0.0, True, 150), (True, 5.0, True, 150), (True, 0.0, False, 300),
))
def test_actual_size_wide_oversized_legend_preserves_every_strip(
    qapp, tmp_path, monkeypatch, repeat, overlap, passport, dpi,
):
    tablet, mnemonics = _oversized_tablet()
    tablet.show()
    qapp.processEvents()
    before = (tablet.size(), tablet.visible_depth_range)
    target = tmp_path / "wide.pdf"
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF, target=target, dpi=dpi,
        page=PrintPageSettings(
            page_format=PrintPageFormat.CUSTOM, orientation=PrintOrientation.PORTRAIT,
            custom_width_mm=110., custom_height_mm=210.,
            scale_mode=PrintScaleMode.ACTUAL_SIZE, continuation_overlap_mm=overlap,
        ),
        pagination=PrintPaginationSettings(
            range_mode=PrintRangeMode.CUSTOM, custom_start=1005., custom_end=1075.,
            units_per_page=35., auto_units_per_page=False,
        ),
        header_placement=PrintHeaderPlacement.FIRST_PAGE,
        repeat_column_header_at_bottom=repeat,
        strict_unicode=False,
    )
    context = PrintDocumentContext(
        "Masterlog", header_template=MasterlogTemplate(
            "synthetic-wide-cover", "Masterlog", header_height_mm=100.,
            header_elements=[MasterlogHeaderElement(
                "title", "text", 0., 0., 90., 100., {"text": "WIDE PASSPORT"},
            )],
        ), session=ProjectSession(),
    )
    if not passport:
        context = PrintDocumentContext("Masterlog")
    # Record which actual Qt raster is captured and the visible rows, not
    # just the planned indices. Unselected/cropped tracks must not be drawn.
    seen = []
    original = TabletTrackWidget.render

    def capture(widget, *args, **kwargs):
        seen.append((
            widget.definition.track_id,
            tuple(key for key, label in widget._curve_header_labels.items() if not label.isHidden()),
        ))
        return original(widget, *args, **kwargs)

    monkeypatch.setattr(TabletTrackWidget, "render", capture)
    try:
        plan = build_document_plan(tablet, job, context=context)
        assert plan.continuation_count == 2
        graphs = [p for p in plan.pages if p.has_vertical_range]
        slices = [p.continuation for p in graphs if p.vertical.index == 1]
        assert [(p.start, p.end, p.continuation.index) for p in graphs] == [
            (start, end, horizontal.index)
            for start, end in ((1005., 1040.), (1040., 1075.))
            for horizontal in slices
        ]
        assert all(p.suppress_column_header for p in graphs)
        assert plan.pages[0].is_passport_page == passport
        legends = [p for p in plan.pages if p.is_column_header_page]
        head = [p for p in legends if p.index < graphs[0].index]
        tail = [p for p in legends if p.index > graphs[-1].index]
        assert head and bool(tail) == repeat
        row_ranges = [p.column_header_rows for p in head if p.continuation.index == 1]
        assert len(row_ranges) >= 2
        assert [i for rows in row_ranges for i in range(*rows)] == list(range(len(mnemonics)))
        assert [(p.column_header_rows, p.continuation) for p in head] == [
            (rows, strip) for rows in row_ranges for strip in slices
        ]
        if repeat:
            assert [(p.column_header_rows, p.continuation) for p in tail] == [
                (p.column_header_rows, p.continuation) for p in head
            ]
        assert all(p.total == plan.page_count for p in plan.pages)
        assert [p.index for p in plan.pages] == list(range(1, plan.page_count+1))
        assert plan.page_count == int(passport) + len(graphs) + len(head) + len(tail)
        if repeat and passport:
            # 96 vertical ranges × 2 strips = 192 graph sheets, plus
            # 8 legend sheets and the cover; reject before allocating pages.
            with pytest.raises(ValueError, match="предел 200"):
                build_document_plan(tablet, replace(job, pagination=replace(
                    job.pagination, units_per_page=0.73,
                )), context=context)
        layout = original_column_layout([item.definition for item in tablet.printable_tracks()])
        assert slices[0].source_left_px == 0.0
        assert slices[-1].source_right_px == float(layout.total_width)
        assert (slices[0].source_right_px - slices[1].source_left_px)*25.4/96. == pytest.approx(overlap)
        tracks = [
            (item.definition.track_id, left, left + width)
            for item, left, width in zip(
                tablet.printable_tracks(),
                [sum(layout.widths[:i]) + i * layout.spacing for i in range(len(layout.widths))],
                layout.widths, strict=True,
            )
        ]
        expected = []
        result = export_document_pdf(tablet, target, job, context=context, overwrite=True)
        assert result.page_count == plan.page_count
        assert (tablet.size(), tablet.visible_depth_range) == before
        with fitz.open(target) as doc:
            assert len(doc) == plan.page_count
            assert sum("WIDE PASSPORT" in p.get_text() for p in doc) == int(passport)
            for p, pdf_page in zip(plan.pages, doc, strict=True):
                images = pdf_page.get_image_info()
                if p.is_passport_page:
                    assert not images
                    continue
                text = pdf_page.get_text()
                assert f"Продолжение {p.continuation.index}/{p.continuation.total}" in text
                if p.column_header_rows is not None:
                    start, end = p.column_header_rows
                    assert f"строки {start+1}–{end}" in text
                left, right = p.continuation.source_left_px, p.continuation.source_right_px
                visible = [(name, min(right, end)-max(left, start))
                           for name, start, end in tracks if min(right, end) > max(left, start)]
                assert len(images) == len(visible)
                for image, (name, width) in zip(
                    sorted(images, key=lambda i: i["bbox"][0]), visible, strict=True,
                ):
                    bbox = fitz.Rect(image["bbox"])
                    assert pdf_page.rect.contains(bbox)
                    assert bbox.width == pytest.approx(width*72./96., abs=1.)
                    if p.has_vertical_range:
                        assert bbox.height > 440.
                        rows = ()
                    else:
                        assert p.column_header_rows is not None
                        keys = mnemonics if name == "gas" else mnemonics[:3] if name == "small" else []
                        rows = tuple(keys[slice(*p.column_header_rows)])
                    expected.append((name, rows))
        assert seen == expected
        assert all(not label.isHidden() for item in tablet.printable_tracks()
                   for label in item.widget._curve_header_labels.values())
    finally:
        tablet.close()
        qapp.processEvents()


@pytest.mark.parametrize("adaptive, repeat, passport, dpi, current", (
    (False, False, False, 150, False), (True, False, False, 150, False),
    (False, True, True, 300, False), (True, True, True, 150, False),
    (True, True, False, 150, True),
))
def test_fit_oversized_legend_uses_same_width_and_full_graph_band(
    qapp, tmp_path, monkeypatch, adaptive, repeat, passport, dpi, current,
):
    tablet, mnemonics = _oversized_tablet()
    tablet.show()
    qapp.processEvents()
    old_range, old_size = tablet.visible_depth_range, tablet.size()
    target = tmp_path / "fit.pdf"
    end_depth = 1065. if passport else 1075.
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF, target=target, dpi=dpi,
        page=PrintPageSettings(
            page_format=PrintPageFormat.A4, orientation=PrintOrientation.LANDSCAPE,
            scale_mode=PrintScaleMode.FIT, fit_form_columns=adaptive,
        ),
        pagination=PrintPaginationSettings(
            range_mode=PrintRangeMode.CURRENT if current else PrintRangeMode.CUSTOM,
            custom_start=1005., custom_end=end_depth,
            units_per_page=35., auto_units_per_page=current,
        ),
        header_placement=PrintHeaderPlacement.FIRST_PAGE,
        repeat_column_header_at_bottom=repeat,
        strict_unicode=False,
    )
    context = PrintDocumentContext("Masterlog")
    if passport:
        context = PrintDocumentContext(
            "Masterlog", header_template=MasterlogTemplate(
                "fit-cover", "Masterlog", header_height_mm=100.,
                header_elements=[MasterlogHeaderElement(
                    "title", "text", 0., 0., 277., 100., {"text": "FIT PASSPORT"},
                )],
            ), session=ProjectSession(),
        )
    seen = []
    original = TabletTrackWidget.render

    def capture(widget, *args, **kwargs):
        seen.append((widget.definition.track_id, tuple(
            key for key, label in widget._curve_header_labels.items() if not label.isHidden()
        )))
        return original(widget, *args, **kwargs)

    monkeypatch.setattr(TabletTrackWidget, "render", capture)
    try:
        plan = build_document_plan(tablet, job, context=context)
        assert plan.continuation_count == 1
        graphs = [page for page in plan.pages if page.has_vertical_range]
        expected_intervals = [old_range] if current else [(1005., 1040.), (1040., end_depth)]
        assert [(p.start, p.end) for p in graphs] == expected_intervals
        assert all(page.suppress_column_header for page in graphs)
        head = [p for p in plan.pages if p.is_column_header_page and p.index < graphs[0].index]
        tail = [p for p in plan.pages if p.is_column_header_page and p.index > graphs[-1].index]
        assert len(head) >= 2 and bool(tail) == repeat
        assert [i for p in head for i in range(*p.column_header_rows)] == list(range(len(mnemonics)))
        if repeat:
            assert [p.column_header_rows for p in tail] == [p.column_header_rows for p in head]
        assert sum(p.is_passport_page for p in plan.pages) == int(passport)
        assert [p.index for p in plan.pages] == list(range(1,plan.page_count+1))
        result = export_document_pdf(tablet, target, job, context=context, overwrite=True)
        assert result.page_count == plan.page_count
        assert (tablet.visible_depth_range, tablet.size()) == (old_range, old_size)
        expected = []
        geometry = []
        graph_heights = []
        with fitz.open(target) as pdf:
            assert len(pdf) == plan.page_count
            assert sum("FIT PASSPORT" in p.get_text() for p in pdf) == int(passport)
            for p, rendered in zip(plan.pages, pdf, strict=True):
                images = rendered.get_image_info()
                if p.is_passport_page:
                    assert not images
                    continue
                assert len(images) == 3
                box_list = [fitz.Rect(x["bbox"]) for x in sorted(images,key=lambda x:x["bbox"][0])]
                assert all(rendered.rect.contains(box) for box in box_list)
                assert box_list[-1].x1 - box_list[0].x0 > 770.
                geometry.append([(box.x0, box.x1) for box in box_list])
                if p.has_vertical_range:
                    graph_heights.append(min(box.height for box in box_list))
                    assert graph_heights[-1] > 450.*(1. if current else (p.end-p.start)/35.)
                for name, keys in (("depth", []), ("gas", mnemonics), ("small", mnemonics[:3])):
                    rows = tuple(keys[slice(*p.column_header_rows)]) if p.is_column_header_page else ()
                    expected.append((name, rows))
        assert seen == expected
        if not current:
            assert graph_heights[1]/graph_heights[0] == pytest.approx((end_depth-1040.)/35., abs=.015)
        for row in geometry[1:]:
            for a, b in zip(row, geometry[0], strict=True):
                assert a == pytest.approx(b, abs=1.)
        assert all(not label.isHidden() for item in tablet.printable_tracks()
                   for label in item.widget._curve_header_labels.values())
    finally:
        tablet.close()
        qapp.processEvents()


@pytest.mark.parametrize("gas_width, repetitions", ((600, 12), (900, 16)))
def test_fit_legend_rows_budget_fitted_wrapped_title(qapp, tmp_path, monkeypatch, gas_width, repetitions):
    from geoworkbench.printing.form_column_layout import adaptive_column_layout
    from geoworkbench.tablet.header_geometry import CURVE_HEADER_BOTTOM_CLEARANCE, CURVE_HEADER_PRINT_ROW_HEIGHT

    title = "Reservoir gas composition and calibrated component analysis " * repetitions
    tablet, mnemonics = _oversized_tablet(gas_title=title, gas_width=gas_width)
    tablet.show()
    qapp.processEvents()
    tracks = tablet.printable_tracks()
    gas = next(item.widget for item in tracks if item.definition.track_id == "gas")
    before = (tablet.size(), tablet.visible_depth_range,
              tuple((i.widget.display_width, i.widget.synchronized_header_heights) for i in tracks))
    screen_title_height = max(i.widget.natural_title_header_height for i in tracks)
    target = tmp_path / "wrapped-title.pdf"
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF, target=target, dpi=150,
        page=PrintPageSettings(page_format=PrintPageFormat.A4, orientation=PrintOrientation.LANDSCAPE,
                               scale_mode=PrintScaleMode.FIT, fit_form_columns=True),
        pagination=PrintPaginationSettings(range_mode=PrintRangeMode.CUSTOM, custom_start=1005.,
                                           custom_end=1075., units_per_page=35., auto_units_per_page=False),
        header_placement=PrintHeaderPlacement.FIRST_PAGE, repeat_column_header_at_bottom=True,
        strict_unicode=False,
    )
    observed = []
    original = TabletTrackWidget.render

    def capture(widget, *args, **kwargs):
        if widget.definition.track_id == "gas":
            observed.append((widget.display_width, widget.natural_title_header_height, tuple(
                key for key, label in widget._curve_header_labels.items() if not label.isHidden()
            )))
        return original(widget, *args, **kwargs)

    monkeypatch.setattr(TabletTrackWidget, "render", capture)
    context = PrintDocumentContext("Masterlog")
    try:
        plan = build_document_plan(tablet, job, context=context)
        layout = adaptive_column_layout(
            [i.definition for i in tracks], page_aspect_ratio=plan.tablet_page_aspect_ratio,
            content_height=plan.fixed_fit_layout_body_height_px,
        )
        assert gas_width > layout.widths[1]
        assert (tablet.size(), tablet.visible_depth_range,
                tuple((i.widget.display_width, i.widget.synchronized_header_heights) for i in tracks)) == before
        graphs = [p for p in plan.pages if p.has_vertical_range]
        legends = [p for p in plan.pages if p.is_column_header_page]
        head = [p for p in legends if p.index < graphs[0].index]
        tail = [p for p in legends if p.index > graphs[-1].index]
        assert [p.column_header_rows for p in head] == [p.column_header_rows for p in tail]
        result = export_document_pdf(tablet, target, job, context=context, overwrite=True)
        assert result.page_count == plan.page_count
        assert (tablet.size(), tablet.visible_depth_range,
                tuple((i.widget.display_width, i.widget.synchronized_header_heights) for i in tracks)) == before
        assert gas.title.text() == title
        assert all(not label.isHidden() for label in gas._curve_header_labels.values())
        assert len(observed) == plan.page_count
        measured_title_height = max(height for _, height, _ in observed)
        assert measured_title_height > screen_title_height
        capacity = int(layout.total_width / plan.tablet_page_aspect_ratio)
        for page, (width, height, rows) in zip(plan.pages, observed, strict=True):
            assert width == layout.widths[1]
            assert height == measured_title_height
            if page.column_header_rows is None:
                assert rows == ()
            else:
                start, end = page.column_header_rows
                assert rows == tuple(mnemonics[start:end])
                assert height + len(rows)*CURVE_HEADER_PRINT_ROW_HEIGHT + CURVE_HEADER_BOTTOM_CLEARANCE <= capacity
        assert [i for p in head for i in range(*p.column_header_rows)] == list(range(len(mnemonics)))
        with fitz.open(target) as pdf:
            assert len(pdf) == plan.page_count
            for rendered in pdf:
                images = rendered.get_image_info()
                assert len(images) == 3
                assert all(rendered.rect.contains(fitz.Rect(i["bbox"])) for i in images)
    finally:
        tablet.close()
        qapp.processEvents()


def test_actual_size_legend_geometry_uses_original_not_wider_screen_title(
    qapp, tmp_path, monkeypatch,
):
    # An expanded interactive column is narrower at its authored print width.
    title = "Reservoir gas composition and calibrated component analysis " * 5
    tablet, mnemonics = _oversized_tablet(gas_title=title)
    tablet.show()
    qapp.processEvents()
    gas = next(i.widget for i in tablet.printable_tracks() if i.definition.track_id == "gas")
    gas.set_track_width(900)
    old_width = gas.display_width
    old_title_height = gas.natural_title_header_height
    old_range = tablet.visible_depth_range
    target = tmp_path / "actual-wrapped.pdf"
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF, target=target, dpi=150,
        page=PrintPageSettings(page_format=PrintPageFormat.A4, orientation=PrintOrientation.LANDSCAPE,
                               scale_mode=PrintScaleMode.ACTUAL_SIZE),
        pagination=PrintPaginationSettings(range_mode=PrintRangeMode.CUSTOM, custom_start=1005.,
                                           custom_end=1075., units_per_page=35., auto_units_per_page=False),
        header_placement=PrintHeaderPlacement.FIRST_PAGE, repeat_column_header_at_bottom=False,
        strict_unicode=False,
    )
    real_render = TabletTrackWidget.render
    seen = []

    def capture(widget, *args, **kwargs):
        if widget.definition.track_id == "gas":
            seen.append((widget.display_width, widget.natural_title_header_height,
                         tuple(key for key, label in widget._curve_header_labels.items() if not label.isHidden())))
        return real_render(widget, *args, **kwargs)

    monkeypatch.setattr(TabletTrackWidget, "render", capture)
    context = PrintDocumentContext("Masterlog")
    try:
        plan = build_document_plan(tablet, job, context=context)
        assert gas.display_width == old_width
        assert plan.continuation_count == 1
        result = export_document_pdf(tablet, target, job, context=context, overwrite=True)
        assert result.page_count == plan.page_count
        assert gas.display_width == old_width and tablet.visible_depth_range == old_range
        assert len(seen) == plan.page_count
        original_title_height = max(height for _, height, _ in seen)
        assert original_title_height > old_title_height
        for page, (width, height, rows) in zip(plan.pages, seen, strict=True):
            assert width == 250 and height == original_title_height
            assert rows == (tuple(mnemonics[slice(*page.column_header_rows)]) if page.is_column_header_page else ())
        with fitz.open(target) as pdf:
            assert len(pdf) == plan.page_count
            for p in pdf:
                assert all(p.rect.contains(fitz.Rect(i["bbox"])) for i in p.get_image_info())
    finally:
        tablet.close()
        qapp.processEvents()


@pytest.mark.parametrize("adaptive, mode, repeat, dpi, visible_span, size", (
    (False, PrintRangeMode.FULL, False, 150, 25., (1000, 760)),
    (True, PrintRangeMode.CUSTOM, True, 300, 30., (1000, 760)),
    (True, PrintRangeMode.FULL, False, 150, 20., (1000, 760)),
    (True, PrintRangeMode.FULL, False, 150, 40., (800, 550)),
))
def test_fit_oversized_legend_auto_uses_live_plot_density(
    qapp, tmp_path, monkeypatch, adaptive, mode, repeat, dpi, visible_span, size,
):
    from geoworkbench.printing import document_renderer

    tablet, mnemonics = _oversized_tablet(visible_span=visible_span)
    tablet.resize(*size)
    tablet.show()
    qapp.processEvents()
    tracks = tablet.printable_tracks()
    before = (tablet.size(), tablet.visible_depth_range)
    box = tracks[0].plot.getViewBox()
    live_height = float(box.height())
    assert live_height > 20
    target = tmp_path / "auto-fit.pdf"
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF, target=target, dpi=dpi,
        page=PrintPageSettings(page_format=PrintPageFormat.A4,
                               orientation=PrintOrientation.LANDSCAPE,
                               scale_mode=PrintScaleMode.FIT, fit_form_columns=adaptive),
        pagination=PrintPaginationSettings(
            range_mode=mode, custom_start=1005., custom_end=1075.,
            units_per_page=7., auto_units_per_page=True,
        ),
        header_placement=PrintHeaderPlacement.FIRST_PAGE,
        repeat_column_header_at_bottom=repeat, strict_unicode=False,
    )
    try:
        plan = build_document_plan(tablet, job)
        assert plan.tablet_header_height_px >= plan.source_height_px
        graph_body = plan.target_content_height_px - plan.tablet_header_height_px
        expected_capacity = visible_span * graph_body / live_height
        assert plan.resolved_units_per_page == pytest.approx(expected_capacity)
        assert plan.first_page_units_per_page == plan.resolved_units_per_page
        graphs = [p for p in plan.pages if p.has_vertical_range]
        assert len(graphs) >= 2
        assert graphs[0].start == (1000. if mode is PrintRangeMode.FULL else 1005.)
        assert graphs[-1].end == (1080. if mode is PrintRangeMode.FULL else 1075.)
        assert all(a.end == b.start for a, b in zip(graphs, graphs[1:]))
        assert all(p.suppress_column_header for p in graphs)
        head = [p for p in plan.pages if p.is_column_header_page and p.index < graphs[0].index]
        tail = [p for p in plan.pages if p.is_column_header_page and p.index > graphs[-1].index]
        assert [i for p in head for i in range(*p.column_header_rows)] == list(range(len(mnemonics)))
        assert bool(tail) == repeat
        if repeat:
            assert [p.column_header_rows for p in tail] == [p.column_header_rows for p in head]
        rendered_plans = []
        paint = document_renderer.paint_document_page

        def observe(*args, **kwargs):
            rendered_plans.append(kwargs["plan"])
            return paint(*args, **kwargs)

        monkeypatch.setattr(document_renderer, "paint_document_page", observe)
        result = export_document_pdf(tablet, target, job, context=PrintDocumentContext("Masterlog"),
                                     overwrite=True)
        assert rendered_plans
        assert all(p.resolved_units_per_page == pytest.approx(expected_capacity) for p in rendered_plans)
        assert all([(g.start, g.end) for g in p.pages if g.has_vertical_range]
                   == [(g.start, g.end) for g in graphs] for p in rendered_plans)
        assert result.page_count == plan.page_count
        assert (tablet.size(), tablet.visible_depth_range) == before
        with fitz.open(target) as pdf:
            spans_and_heights = []
            for p, rendered in zip(plan.pages, pdf, strict=True):
                if not p.has_vertical_range:
                    continue
                boxes = [fitz.Rect(i["bbox"]) for i in rendered.get_image_info()]
                assert len(boxes) == 3 and all(rendered.rect.contains(b) for b in boxes)
                spans_and_heights.append((p.end-p.start, min(b.height for b in boxes)))
            density = spans_and_heights[0][1]/spans_and_heights[0][0]
            for span, height in spans_and_heights[1:]:
                assert height == pytest.approx(density*span, abs=5.)
    finally:
        tablet.close()
        qapp.processEvents()



@pytest.mark.parametrize("defect", ("empty", "stale", "height"))
def test_fit_oversized_auto_rejects_unreliable_live_density(qapp, monkeypatch, defect):
    tablet, _ = _oversized_tablet()
    tablet.show()
    qapp.processEvents()
    samples = tablet.print_density_samples()
    if defect == "empty":
        altered = ()
    elif defect == "stale":
        altered = (replace(samples[0], start=samples[0].start+10.), *samples[1:])
    else:
        altered = (replace(samples[0], plot_height=samples[0].plot_height+10.), *samples[1:])
    monkeypatch.setattr(TabletView, "print_density_samples", lambda self: altered)
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PRINTER,
        page=PrintPageSettings(page_format=PrintPageFormat.A4, orientation=PrintOrientation.LANDSCAPE,
                               scale_mode=PrintScaleMode.FIT),
        pagination=PrintPaginationSettings(range_mode=PrintRangeMode.FULL, auto_units_per_page=True),
        header_placement=PrintHeaderPlacement.FIRST_PAGE,
    )
    try:
        with pytest.raises(ValueError, match="valid shared live plot"):
            build_document_plan(tablet, job)
        # The same valid manual job must not need this unreliable live estimate.
        manual = replace(job, pagination=replace(job.pagination, auto_units_per_page=False))
        assert build_document_plan(tablet, manual).separated_legend_row_count == 18
    finally:
        tablet.close()
        qapp.processEvents()


def test_short_headerless_fit_capture_restores_track_height_after_failure(qapp, monkeypatch):
    from geoworkbench.printing.tablet_print import capture_tablet_print_snapshot

    tablet, _ = _oversized_tablet()
    tablet.show()
    qapp.processEvents()
    tracks = tablet.printable_tracks()
    before = (tablet.size(), tablet.visible_depth_range,
              tuple((t.widget.height(), t.widget.plot.height()) for t in tracks))
    seen = []
    original = TabletTrackWidget.render

    def fail_on_graph(widget, *args, **kwargs):
        seen.append((widget.height(), widget.plot.height()))
        if widget is tracks[0].widget:
            raise RuntimeError("synthetic short graph failure")
        return original(widget, *args, **kwargs)

    monkeypatch.setattr(TabletTrackWidget, "render", fail_on_graph)
    try:
        with pytest.raises(RuntimeError, match="synthetic short graph failure"):
            capture_tablet_print_snapshot(
                tablet, page_aspect_ratio=1.4, fit_columns=True,
                show_column_header=False, legend_rows=(0, 0),
                target_graph_body_height=70, fixed_fit_layout_body_height=290,
            )
        assert seen and seen[0][1] == pytest.approx(70., abs=2.)
        assert (tablet.size(), tablet.visible_depth_range,
                tuple((t.widget.height(), t.widget.plot.height()) for t in tracks)) == before
        assert tablet._print_track_height_override is None
        assert all(not label.isHidden() for t in tracks for label in t.widget._curve_header_labels.values())
    finally:
        tablet.close()
        qapp.processEvents()


def _auto_fit_full_job(target):
    return PrintJobSettings(
        output_format=PrintOutputFormat.PDF, target=target, dpi=150,
        page=PrintPageSettings(page_format=PrintPageFormat.A4,
                               orientation=PrintOrientation.LANDSCAPE,
                               scale_mode=PrintScaleMode.FIT, fit_form_columns=True),
        pagination=PrintPaginationSettings(range_mode=PrintRangeMode.FULL,
                                           auto_units_per_page=True),
        header_placement=PrintHeaderPlacement.FIRST_PAGE, strict_unicode=False,
    )


@pytest.mark.parametrize("capacity", (26.4, 39.8, 79.5))
def test_fit_oversized_auto_rebalances_short_tail_without_overfilling_graph(
    qapp, tmp_path, capacity,
):
    """Force a near-empty remainder independently of platform font metrics."""
    # A narrow layout can require a visible span greater than the entire well
    # for 79.5 units/page. Leave room for platform-dependent ViewBox heights.
    tablet, _ = _oversized_tablet(gas_width=550)
    tablet.show()
    qapp.processEvents()
    target = tmp_path / "balanced-fit.pdf"
    job = _auto_fit_full_job(target)
    try:
        initial = build_document_plan(tablet, job)
        live_height = float(tablet.printable_tracks()[0].plot.getViewBox().height())
        body = initial.target_content_height_px - initial.tablet_header_height_px
        depth_span = capacity * live_height / body
        assert 0 < depth_span < 80.
        tablet.set_visible_depth(1000., 1000. + depth_span)
        qapp.processEvents()
        before = tablet.visible_depth_range
        assert before == pytest.approx((1000., 1000. + depth_span))
        plan = build_document_plan(tablet, job)
        assert plan.resolved_units_per_page == pytest.approx(capacity)
        graphs = [p for p in plan.pages if p.has_vertical_range]
        # Keep the original page count needed by the measured capacity.
        # No graph is allowed to absorb an interval larger than its body.
        from math import ceil

        assert len(graphs) == ceil(80. / capacity)
        spans = [p.end-p.start for p in graphs]
        assert all(s <= capacity + 1e-8 for s in spans)
        assert spans == pytest.approx([80./len(graphs)] * len(graphs))
        assert graphs[0].start == 1000. and graphs[-1].end == 1080.
        assert all(a.end == b.start for a, b in zip(graphs, graphs[1:]))
        result = export_document_pdf(tablet, target, job, context=PrintDocumentContext("Masterlog"),
                                     overwrite=True)
        assert result.page_count == plan.page_count
        assert tablet.visible_depth_range == before
        with fitz.open(target) as pdf:
            graph_heights = []
            widths = []
            for p, rendered in zip(plan.pages, pdf, strict=True):
                if p.has_vertical_range:
                    boxes = [fitz.Rect(i["bbox"]) for i in rendered.get_image_info()]
                    assert len(boxes) == 3 and all(rendered.rect.contains(b) for b in boxes)
                    graph_heights.append(min(b.height for b in boxes))
                    widths.append(sum(b.width for b in boxes))
            assert graph_heights == pytest.approx([graph_heights[0]]*len(graphs), abs=2.)
            assert widths == pytest.approx([widths[0]]*len(graphs), abs=1.)
    finally:
        tablet.close()
        qapp.processEvents()


def test_fit_oversized_auto_uses_clamped_visible_span(qapp, tmp_path):
    """A zoom request beyond the well must not inflate printed capacity."""
    from math import ceil

    tablet, _ = _oversized_tablet()
    tablet.resize(1000, 764)
    tablet.show()
    qapp.processEvents()
    target = tmp_path / "clamped-fit.pdf"
    job = _auto_fit_full_job(target)
    try:
        # Reproduce the out-of-bounds view request from Windows run 52684088039.
        requested_span = 79.5 * 297 / 294  # live ViewBox / printable graph height in that run
        tablet.set_visible_depth(1000., 1000. + requested_span)
        qapp.processEvents()
        assert tablet.visible_depth_range == (1000., 1080.)
        live_height = float(tablet.printable_tracks()[0].plot.getViewBox().height())
        plan = build_document_plan(tablet, job)
        body = plan.target_content_height_px - plan.tablet_header_height_px
        capacity = 80. * body / live_height
        assert plan.resolved_units_per_page == pytest.approx(capacity)
        graphs = [page for page in plan.pages if page.has_vertical_range]
        assert len(graphs) == ceil(80. / capacity)
        assert graphs[0].start == 1000. and graphs[-1].end == 1080.
        assert all(a.end == b.start for a, b in zip(graphs, graphs[1:]))
        assert all(0 < page.end - page.start <= capacity + 1e-8 for page in graphs)
        result = export_document_pdf(tablet, target, job, context=PrintDocumentContext("Masterlog"),
                                     overwrite=True)
        assert result.page_count == plan.page_count
        assert tablet.visible_depth_range == (1000., 1080.)
        with fitz.open(target) as pdf:
            for page, rendered in zip(plan.pages, pdf, strict=True):
                if page.has_vertical_range:
                    boxes = [fitz.Rect(i["bbox"]) for i in rendered.get_image_info()]
                    assert len(boxes) == 3 and all(rendered.rect.contains(b) for b in boxes)
    finally:
        tablet.close()
        qapp.processEvents()


@pytest.mark.parametrize("span", (.05, .5, 2.))
@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("screen_height", (760, 764))
def test_fit_oversized_auto_rejects_unreadably_short_selected_graph(qapp, tmp_path, span, language, screen_height):
    from geoworkbench.printing.document_export import DocumentExportError

    tablet, _ = _oversized_tablet()
    tablet.resize(1000, screen_height)
    tablet.show()
    qapp.processEvents()
    before = tablet.visible_depth_range
    target = tmp_path / "short-fit.pdf"
    target.write_bytes(b"existing export")
    job = _auto_fit_full_job(target)
    job = replace(job, pagination=replace(
        job.pagination, range_mode=PrintRangeMode.CUSTOM,
        custom_start=1005., custom_end=1005.+span,
    ))
    context = PrintDocumentContext("Masterlog", language=language)
    job = replace(job, output_language=language)
    error = {
        AppLanguage.RU: "слишком короткий при текущем масштабе",
        AppLanguage.KK: "графигі тым қысқа",
        AppLanguage.EN: "too short at the current zoom",
    }[language]
    try:
        with pytest.raises(ValueError, match=error):
            build_document_plan(tablet, job, context=context)
        with pytest.raises((ValueError, DocumentExportError), match=error):
            export_document_pdf(tablet, target, job, context=context, overwrite=True)
        assert target.read_bytes() == b"existing export"
        assert tablet.visible_depth_range == before
        # Manual depth capacity explicitly requested by the operator still works.
        manual = replace(job, pagination=replace(
            job.pagination, units_per_page=span, auto_units_per_page=False,
        ))
        result = export_document_pdf(tablet, target, manual, context=context, overwrite=True)
        with fitz.open(target) as pdf:
            assert pdf.page_count == result.page_count
            graph = next(p for p in build_document_plan(tablet, manual).pages if p.has_vertical_range)
            images = pdf[graph.index-1].get_image_info()
            assert len(images) == 3
            assert min(fitz.Rect(x["bbox"]).height for x in images) > 400.
        assert tablet.visible_depth_range == before
        # Zooming into the requested range must also work. The automatic
        # page-count safeguard belongs to this CUSTOM interval, not the well.
        tablet.set_visible_depth(1005., 1005.+span)
        qapp.processEvents()
        zoomed = tablet.visible_depth_range
        zoom_plan = build_document_plan(tablet, job, context=context)
        height = float(tablet.printable_tracks()[0].plot.getViewBox().height())
        expected = span * (zoom_plan.target_content_height_px-zoom_plan.tablet_header_height_px) / height
        assert zoom_plan.resolved_units_per_page == pytest.approx(expected)
        zoom_result = export_document_pdf(tablet, target, job, context=context, overwrite=True)
        assert zoom_result.page_count == zoom_plan.page_count
        # The 764 px window has a 297 px live plot but only 294 px
        # printable graph. Its density correctly needs two balanced sheets
        # instead of enlarging one sheet beyond the measured capacity.
        from math import ceil
        from geoworkbench.printing.form_column_layout import adaptive_column_layout

        zoom_graphs = [p for p in zoom_plan.pages if p.has_vertical_range]
        assert len(zoom_graphs) == ceil(span / expected)
        assert zoom_graphs[0].start == 1005. and zoom_graphs[-1].end == pytest.approx(1005.+span)
        assert all(a.end == b.start for a, b in zip(zoom_graphs, zoom_graphs[1:]))
        layout = adaptive_column_layout(
            [item.definition for item in tablet.printable_tracks()],
            page_aspect_ratio=zoom_plan.tablet_page_aspect_ratio,
            content_height=zoom_plan.fixed_fit_layout_body_height_px,
        )
        graph_body = zoom_plan.target_content_height_px - zoom_plan.tablet_header_height_px
        content_width_pt = (297. - job.page.margin_left_mm - job.page.margin_right_mm) * 72./25.4
        scale = content_width_pt / layout.total_width
        with fitz.open(target) as pdf:
            for graph in zoom_graphs:
                rendered = pdf[graph.index-1]
                boxes = [fitz.Rect(x["bbox"]) for x in rendered.get_image_info()]
                assert len(boxes) == 3 and all(rendered.rect.contains(box) for box in boxes)
                assert max(box.x1 for box in boxes) - min(box.x0 for box in boxes) == pytest.approx(
                    content_width_pt, abs=2.,
                )
                requested_body = round(graph_body * min(1., (graph.end-graph.start)/expected))
                assert requested_body >= 32
                assert min(box.height for box in boxes) == pytest.approx(requested_body*scale, abs=2.)
        assert tablet.visible_depth_range == zoomed
    finally:
        tablet.close()
        qapp.processEvents()
