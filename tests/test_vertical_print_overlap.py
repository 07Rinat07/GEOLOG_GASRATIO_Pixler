from __future__ import annotations

from dataclasses import replace

import fitz
import numpy as np
import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QPageLayout, QPainter, QPdfWriter
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewWidget
from shiboken6 import delete, isValid

import geoworkbench.printing.document_renderer as renderer
from geoworkbench.services.print_jobs import PrintJobExecutor
from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
from geoworkbench.printing.auto_pagination import overlapping_page_ranges
from geoworkbench.printing.document_export import export_document_pdf, render_document_to_printer
from geoworkbench.printing.document_renderer import (
    PrintDocumentContext, _build_automatic_page_slices, _page_range_text, build_document_plan,
    paint_document_pages,
)
from geoworkbench.printing.page_renderer import PageDepthCoordinateProbe
from geoworkbench.printing.page_settings import PrintOrientation, PrintPageFormat, PrintPageSettings
from geoworkbench.printing.pagination import MAX_PRINT_PAGE_COUNT, PrintPaginationSettings, PrintRangeMode
from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat
from geoworkbench.printing.print_layout import PrintScaleMode
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.tablet.models import TabletLayout, TrackDefinition, TrackKind
from geoworkbench.tablet.tablet_view import TabletView


def _ranges(plan):
    return sorted({p.vertical.index: (p.start, p.end)
                   for p in plan.pages if p.has_vertical_range}.items())


@pytest.mark.parametrize("scale", list(PrintScaleMode))
@pytest.mark.parametrize("axis", ["MD", "TIME"])
@pytest.mark.parametrize("language", list(AppLanguage))
def test_real_tablet_planner_preserves_requested_vertical_overlap(qapp, tmp_path, scale, axis, language, monkeypatch):
    if axis == "TIME":
        full, selected, units, overlap = (0., 86400.), (3600., 75600.), 18000., 600.
        domain = DepthDomain.TIME
    else:
        full, selected, units, overlap = (100., 300.), (112., 288.), 50., 10.
        domain = DepthDomain.MD
    dataset = Dataset("overlap-probe", "Synthetic only", DatasetKind.GTI, domain,
                      np.linspace(*full, 401))
    if axis == "TIME":
        dataset.active_index.unit = "s"
    dataset.upsert_curve("C1", np.linspace(1., 10., 401), unit="%")
    original_curve = dataset.curve_by_mnemonic("C1").values.copy()
    view = TabletView(language=language)
    view.resize(900, 620)
    view.set_layout_and_dataset(TabletLayout([
        TrackDefinition("axis", "Axis", TrackKind.DEPTH, width=120),
        TrackDefinition("gas", "Curve", TrackKind.CURVE, width=420, curve_mnemonics=["C1"]),
        TrackDefinition("text", "Text", TrackKind.TEXT, width=300),
    ], visible_depth_top=full[0], visible_depth_bottom=full[0]+units), dataset)
    view.show()
    qapp.processEvents()
    original = view.visible_depth_range
    try:
        job = PrintJobSettings(
            output_format=PrintOutputFormat.PDF, target=tmp_path / "overlap.pdf", dpi=96,
            output_language=language,
            page=PrintPageSettings(page_format=PrintPageFormat.A4,
                                   orientation=PrintOrientation.PORTRAIT, scale_mode=scale),
            pagination=PrintPaginationSettings(range_mode=PrintRangeMode.CUSTOM,
                                               custom_start=selected[0], custom_end=selected[1],
                                               units_per_page=units, overlap=overlap),
        )
        plan = build_document_plan(view, job)
        ranges = [bounds for _, bounds in _ranges(plan)]
        assert len(ranges) > 1
        assert ranges[0][0] == pytest.approx(selected[0])
        assert ranges[-1][1] == pytest.approx(selected[1])
        for previous, current in zip(ranges, ranges[1:]):
            assert previous[0] < current[0] < previous[1] < current[1]
            assert previous[1] - current[0] == pytest.approx(overlap)
        zero = build_document_plan(view, replace(job, pagination=replace(job.pagination, overlap=0.)))
        zero_ranges = [bounds for _, bounds in _ranges(zero)]
        assert zero_ranges[0][0] == pytest.approx(selected[0])
        assert zero_ranges[-1][1] == pytest.approx(selected[1])
        assert all(p[1] == pytest.approx(c[0]) for p, c in zip(zero_ranges, zero_ranges[1:]))
        # Exercise the actual painter for both axes in every output language.
        # A PDF plan alone cannot prove the selected ranges reached the graph.
        target = job.target
        assert target is not None
        context = PrintDocumentContext("Overlap verification", language=language)
        writer = QPdfWriter(str(target))
        writer.setResolution(job.dpi)
        writer.setPageSize(job.page.qt_page_size)
        writer.setPageOrientation(QPageLayout.Orientation.Portrait)
        writer.setPageMargins(job.page.qt_margins, QPageLayout.Unit.Millimeter)
        probes = []

        def probe(page, _plan):
            values = (page.start + (page.end - page.start) * .25,
                      page.start + (page.end - page.start) * .5,
                      page.start + (page.end - page.start) * .75)

            def receive(coords):
                assert coords
                for track in coords:
                    assert tuple(value for value, _ in track.samples_mm) == values
                    y1, y2, y3 = (y for _, y in track.samples_mm)
                    assert y1 < y2 < y3
                    assert y2 - y1 == pytest.approx(y3 - y2, abs=1e-5)
                    probes.append(page.index)
            return PageDepthCoordinateProbe(values, writer.logicalDpiY(), receive)

        painter = QPainter(writer)
        try:
            actual = paint_document_pages(
                view, painter, writer, QRectF(0., 0., writer.width(), writer.height()),
                job=job, context=context, depth_probe_factory=probe if axis == "MD" else None,
            )
        finally:
            painter.end()
        assert _ranges(actual) == _ranges(plan)
        with fitz.open(target) as pdf:
            assert pdf.page_count == len(actual.pages)
            for sheet, metadata in zip(pdf, actual.pages, strict=True):
                if not metadata.has_vertical_range:
                    continue
                expected = _page_range_text(view, metadata, actual, job, Localizer.create(language))
                assert " ".join(expected.split()) in " ".join(sheet.get_text().split())
                assert sheet.get_images()
        # QPrinter in PdfFormat exercises the printer renderer without
        # sending a physical job or asserting physical 1:N calibration.
        # Both production paths paginate a detached tablet. The live widget
        # probed above can have different header metrics on offscreen Qt.
        painted = []
        paint = renderer.paint_document_page

        def record(widget, *args, **kwargs):
            page = kwargs["page"]
            assert widget is not view and widget.property("geoworkbench-print-clone")
            if page.has_vertical_range:
                assert widget.visible_depth_range == pytest.approx((page.start, page.end))
            paint(widget, *args, **kwargs)
            painted.append((page.vertical.index, page.start, page.end, page.has_vertical_range))

        monkeypatch.setattr(renderer, "paint_document_page", record)
        executor = PrintJobExecutor()
        device = QPrinter(QPrinter.PrinterMode.HighResolution)
        device.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        device.setOutputFileName(str(tmp_path / "preview.pdf"))
        executor.configure_printer(device, view, job)
        preview = QPrintPreviewWidget(device)
        errors = []
        counts = []

        def draw(requested):
            try:
                counts.append(executor.render_preview(
                    view, requested, job, source_name="Overlap verification", language=language,
                ))
            except Exception as exc:
                errors.append(exc)

        try:
            preview.paintRequested.connect(draw)
            preview.updatePreview()
            if errors:
                raise errors[0]
            assert counts == [preview.pageCount()] == [len(painted)]
        finally:
            preview.close()
            delete(preview)
        preview_pages = tuple(painted)
        assert preview_pages
        bounds = sorted({i: (a, b) for i, a, b, graph in painted if graph}.items())
        assert bounds[0][1][0] == pytest.approx(selected[0])
        assert bounds[-1][1][1] == pytest.approx(selected[1])
        for (_, (a, b)), (_, (c, d)) in zip(bounds, bounds[1:]):
            assert a < c < b < d
            assert b - c == pytest.approx(overlap)
        painted.clear()
        production_pdf = tmp_path / "export-overlap.pdf"
        result = export_document_pdf(view, production_pdf, job, context=context)
        assert result.page_count == len(actual.pages)
        assert tuple(painted) == preview_pages
        painted.clear()
        printer_target = tmp_path / "printer-overlap.pdf"
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(str(printer_target))
        printer.setResolution(job.dpi)
        printer.setPageSize(job.page.qt_page_size)
        printer.setPageOrientation(QPageLayout.Orientation.Portrait)
        printer.setPageMargins(job.page.qt_margins, QPageLayout.Unit.Millimeter)
        count = render_document_to_printer(view, printer, job, context=context)
        assert tuple(painted) == preview_pages
        with fitz.open(printer_target) as printed, fitz.open(production_pdf) as exported:
            assert count == printed.page_count == exported.page_count
            for actual_sheet, pdf_sheet in zip(printed, exported, strict=True):
                assert actual_sheet.rect.width == pytest.approx(pdf_sheet.rect.width, abs=2)
                assert actual_sheet.rect.height == pytest.approx(pdf_sheet.rect.height, abs=2)
                assert " ".join(actual_sheet.get_text().split()) == " ".join(pdf_sheet.get_text().split())
                assert pdf_sheet.get_images()
                assert actual_sheet.get_images()
        if axis == "MD":
            assert set(probes) == {page.index for page in actual.pages if page.has_vertical_range}
            if scale is PrintScaleMode.ACTUAL_SIZE:
                # A near-total overlap exceeds the complete document budget.
                # Reject in the selected language and keep the existing PDF bytes.
                old_bytes = target.read_bytes()
                oversized = replace(job, pagination=replace(job.pagination, overlap=units-.01))
                expected = {AppLanguage.RU: "безопасный предел",
                            AppLanguage.KK: "қауіпсіз шегі",
                            AppLanguage.EN: "safe limit"}[language]
                with pytest.raises(ValueError, match=expected):
                    export_document_pdf(view, target, oversized, context=context, overwrite=True)
                assert target.read_bytes() == old_bytes
        assert view.visible_depth_range == original
        np.testing.assert_array_equal(dataset.curve_by_mnemonic("C1").values, original_curve)
    finally:
        view.close()
        if isValid(view):
            delete(view)
        qapp.processEvents()


def _slices(start, end, first, regular, overlap, **kwargs):
    return _build_automatic_page_slices(
        pagination=PrintPaginationSettings(range_mode=PrintRangeMode.FULL,
                                           units_per_page=regular, overlap=overlap),
        current_range=(start, end), full_range=(start, end),
        first_units_per_page=first, regular_units_per_page=regular, **kwargs,
    )


def test_overlap_with_reduced_first_sheet_uses_exact_capacity():
    pages = _slices(0., 250., 60., 100., 10.)
    assert pages[0].start == 0. and pages[-1].end == 250.
    assert pages[0].end <= 60.
    assert all(p.end - p.start <= 100.+1e-8 for p in pages)
    assert all(p.end - c.start == pytest.approx(10.) for p, c in zip(pages, pages[1:]))


def test_impossible_overlap_for_reduced_first_sheet_refuses_but_single_sheet_works():
    single = _slices(0., 15., 20., 50., 25.)
    assert [(p.start,p.end) for p in single] == [(0.,15.)]
    with pytest.raises(ValueError):
        _slices(0., 100., 20., 50., 25.)


def test_overlap_page_budget_is_checked_before_painting():
    pages = _slices(0., 1.+(MAX_PRINT_PAGE_COUNT-1)*.5, 1., 1., .5)
    assert len(pages) == MAX_PRINT_PAGE_COUNT
    with pytest.raises(ValueError):
        _slices(0., 1.+(MAX_PRINT_PAGE_COUNT-1)*.5+.125, 1., 1., .5)


def test_reserved_last_sheet_keeps_capacity_and_overlap():
    pages = _slices(0., 250., 60., 100., 10., last_units_per_page=50., single_units_per_page=30.)
    assert pages[0].start == 0. and pages[-1].end == 250.
    assert pages[0].end <=60.
    assert pages[-1].end - pages[-1].start <= 50.+1e-8
    assert all(p.end - c.start == pytest.approx(10.) for p, c in zip(pages, pages[1:]))


def test_reserved_two_sheets_do_not_use_an_unused_regular_capacity():
    # The reserved first and last sheets are sufficient; a regular sheet
    # with capacity below the requested overlap would never be used.
    pages = overlapping_page_ranges(0., 60., first_units_per_page=50.,
                                    regular_units_per_page=5., overlap=10.,
                                    last_units_per_page=50., single_units_per_page=30.)
    assert len(pages) == 2
    assert pages[0][0] == 0. and pages[-1][1] == 60.
    assert pages[0][1] - pages[1][0] == pytest.approx(10.)


def test_overlap_does_not_round_away_on_large_time_coordinates():
    start = 1_700_000_000.
    end = start + 12.5
    pages = _slices(start, end, 3.5, 3.5, .125)
    assert pages[0].start == start and pages[-1].end == end
    assert all(before.end - after.start == pytest.approx(.125, abs=1e-6)
               for before, after in zip(pages, pages[1:]))
    assert all(before.end < after.end for before, after in zip(pages, pages[1:]))
