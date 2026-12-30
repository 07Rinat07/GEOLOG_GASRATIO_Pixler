"""Complete column-row pagination for oversized actual-size single-width legends."""
from __future__ import annotations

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
from geoworkbench.tablet.models import TabletLayout, TrackDefinition, TrackKind
from geoworkbench.tablet.tablet_view import TabletTrackWidget, TabletView
from geoworkbench.printing.form_column_layout import original_column_layout


def _oversized_tablet():
    depth = np.linspace(1000.0, 1080.0, 81)
    dataset = Dataset("synthetic-legend", "Synthetic legend", DatasetKind.GTI, DepthDomain.MD, depth)
    mnemonics = [f"G{i:02d}" for i in range(1, 19)]
    for index, mnemonic in enumerate(mnemonics, 1):
        dataset.upsert_curve(mnemonic, index + np.sin(depth / (8.0 + index * .2)), unit="ppm", description=mnemonic)
    tablet = TabletView()
    tablet.resize(1000, 760)
    tablet.set_layout_and_dataset(TabletLayout([
        TrackDefinition("depth", "Depth", TrackKind.DEPTH, width=65),
        TrackDefinition("gas", "Synthetic gas", TrackKind.GAS, mnemonics, width=250),
        TrackDefinition("small", "Short legend", TrackKind.GAS, mnemonics[:3], width=150),
    ], visible_depth_top=1000.0, visible_depth_bottom=1040.0), dataset)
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
