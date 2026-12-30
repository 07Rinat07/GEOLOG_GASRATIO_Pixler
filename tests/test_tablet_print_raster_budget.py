from __future__ import annotations

from dataclasses import replace

import pytest

from geoworkbench.domain.models import DepthDomain
from geoworkbench.printing import tablet_print
from geoworkbench.services.localization import AppLanguage
from test_real_tablet_pdf_regressions import _complex_tablet


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("aspect,scale", [(190.0, 2.5), (75.0, 4.0)])
def test_overbudget_snapshot_refuses_before_any_column_allocation(qapp, monkeypatch, language, aspect, scale):
    tablet = _complex_tablet(domain=DepthDomain.MD, start=0., end=150.)
    tablet.set_language(language)
    tablet.show()
    qapp.processEvents()
    before = (tablet.size(), tablet.visible_depth_range,
              tuple(item.widget.width() for item in tablet.printable_tracks()))
    # Never actually request hundreds of MB of raster memory in a regression.
    allocations = []
    real_image = tablet_print.QImage

    class AllocationSentinel:
        Format = real_image.Format

        def __new__(cls, size, image_format):
            allocations.append((size.width(), size.height()))
            raise AssertionError("oversized print attempted a raster allocation")

    monkeypatch.setattr(tablet_print, "QImage", AllocationSentinel)
    error = {AppLanguage.RU: "Размер растров печати", AppLanguage.KK: "Баспа растрларының өлшемі",
             AppLanguage.EN: "Print raster size"}[language]
    try:
        with pytest.raises(ValueError, match=error):
            tablet_print.capture_tablet_print_snapshot(
                tablet, page_aspect_ratio=aspect, raster_scale=scale,
                included_track_ids=("depth", "absolute"),
            )
        assert not allocations
        assert before == (tablet.size(), tablet.visible_depth_range,
                          tuple(item.widget.width() for item in tablet.printable_tracks()))
    finally:
        tablet.close()
        tablet.deleteLater()
        qapp.processEvents()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_normal_high_quality_snapshot_keeps_requested_scale(qapp, language):
    tablet = _complex_tablet(domain=DepthDomain.MD, start=0., end=150.)
    tablet.set_language(language)
    tablet.show()
    qapp.processEvents()
    try:
        snapshot = tablet_print.capture_tablet_print_snapshot(
            tablet, page_aspect_ratio=1.4, raster_scale=4.0,
            included_track_ids=("depth", "absolute"),
        )
        assert snapshot.raster_scale == 4.0
        assert len(snapshot.pixmaps) == 2
        assert [image.width() for image in snapshot.pixmaps] == [4 * width for width in snapshot.layout.widths]
    finally:
        tablet.close()
        tablet.deleteLater()
        qapp.processEvents()


@pytest.mark.parametrize("sizes,allowed", [
    (((40_000, 1_000), (40_000, 1_000)), True),
    (((40_000, 1_001), (40_000, 1_001)), False),
    (((65_500, 1),), True),
    (((65_501, 1),), False),
    (((1, 65_501),), False),
])
def test_exact_qt_dimension_and_combined_pixel_limits(sizes, allowed):
    if allowed:
        tablet_print._validate_raster_budget(sizes, AppLanguage.EN)
    else:
        with pytest.raises(tablet_print.TabletRasterBudgetError, match="Print raster size"):
            tablet_print._validate_raster_budget(sizes, AppLanguage.EN)


def test_continuation_budget_counts_only_captured_columns(qapp, monkeypatch):
    from geoworkbench.printing.form_column_layout import original_column_layout
    from geoworkbench.printing.print_layout import PrintContinuationSlice

    tablet = _complex_tablet(domain=DepthDomain.MD, start=0., end=150.)
    tablet.show()
    qapp.processEvents()
    ids = ("depth", "absolute")
    layout = original_column_layout([item.definition for item in tablet.printable_tracks()
                                     if item.definition.track_id in ids])
    partial = PrintContinuationSlice(0., float(layout.widths[0]), 1, 2, 25.4 / 96)
    options = dict(page_aspect_ratio=1.4, raster_scale=2.5, fit_columns=False,
                   included_track_ids=ids)
    try:
        original = tablet_print.capture_tablet_print_snapshot(tablet, continuation=partial, **options)
        image = original.pixmaps[0]
        assert image is not None and original.pixmaps[1] is None
        budget = image.width() * image.height()
        monkeypatch.setattr(tablet_print, "_MAX_TABLET_RASTER_PIXELS", budget)
        allowed = tablet_print.capture_tablet_print_snapshot(tablet, continuation=partial, **options)
        assert allowed.raster_scale == original.raster_scale
        assert allowed.pixmaps[0] == image and allowed.pixmaps[1] is None
        with pytest.raises(tablet_print.TabletRasterBudgetError):
            tablet_print.capture_tablet_print_snapshot(tablet, **options)
    finally:
        tablet.close()
        tablet.deleteLater()
        qapp.processEvents()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_large_custom_pdf_rejection_keeps_previous_file(qapp, tmp_path, monkeypatch, language):
    from PySide6.QtPrintSupport import QPrinter
    from shiboken6 import delete
    from geoworkbench.printing.document_export import export_document_pdf, render_document_to_printer
    from geoworkbench.printing.document_renderer import PrintDocumentContext
    from geoworkbench.services.print_jobs import PrintJobExecutor
    from geoworkbench.printing.page_settings import PrintPageFormat, PrintPageSettings
    from geoworkbench.printing.pagination import PrintPaginationSettings, PrintRangeMode
    from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat

    tablet = _complex_tablet(domain=DepthDomain.MD, start=0., end=150.)
    tablet.show()
    qapp.processEvents()
    before = tablet.visible_depth_range
    target = tmp_path / "preserved.pdf"
    target.write_bytes(b"previous file")
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF, target=target, dpi=600, output_language=language,
        page=PrintPageSettings(page_format=PrintPageFormat.CUSTOM,
                               custom_width_mm=5000., custom_height_mm=80.),
        included_track_ids=("depth", "absolute"),
        pagination=PrintPaginationSettings(range_mode=PrintRangeMode.CUSTOM, custom_start=14.,
                                           custom_end=117., units_per_page=55., auto_units_per_page=False),
        strict_unicode=False, repeat_column_header_at_bottom=False,
    )
    real_image = tablet_print.QImage

    class AllocationSentinel:
        Format = real_image.Format

        def __new__(cls, size, image_format):
            raise AssertionError("unsafe renderer attempted allocation")

    monkeypatch.setattr(tablet_print, "QImage", AllocationSentinel)
    error = {AppLanguage.RU: "Размер растров печати", AppLanguage.KK: "Баспа растрларының өлшемі",
             AppLanguage.EN: "Print raster size"}[language]
    try:
        with pytest.raises(tablet_print.TabletRasterBudgetError, match=error):
            export_document_pdf(tablet, target, job, context=PrintDocumentContext("Synthetic"), overwrite=True)
        assert target.read_bytes() == b"previous file"
        assert list(tmp_path.iterdir()) == [target]
        # The digital QPrinter route must refuse too. Do not send a job to a
        # real printer or claim physical spool/driver acceptance in this test.
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer_job = replace(job, output_format=PrintOutputFormat.PRINTER, target=None)
        try:
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(str(tmp_path / "printer-refusal.pdf"))
            PrintJobExecutor().configure_printer(printer, tablet, printer_job)
            with pytest.raises(tablet_print.TabletRasterBudgetError, match=error):
                render_document_to_printer(tablet, printer, printer_job, context=PrintDocumentContext("Synthetic"))
        finally:
            delete(printer)
        assert tablet.visible_depth_range == before
    finally:
        tablet.close()
        tablet.deleteLater()
        qapp.processEvents()


@pytest.mark.parametrize("orientation", ["portrait", "landscape"])
@pytest.mark.parametrize("scale", ["fit", "actual_size"])
def test_a3_high_resolution_dense_tablet_still_prints(qapp, tmp_path, orientation, scale):
    import fitz
    from PySide6.QtPrintSupport import QPrinter
    from shiboken6 import delete
    from geoworkbench.printing.document_export import export_document_pdf, render_document_to_printer
    from geoworkbench.printing.document_renderer import PrintDocumentContext, build_document_plan
    from geoworkbench.services.print_jobs import PrintJobExecutor
    from geoworkbench.printing.page_settings import PrintOrientation, PrintPageFormat, PrintPageSettings
    from geoworkbench.printing.pagination import PrintPaginationSettings, PrintRangeMode
    from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat
    from geoworkbench.printing.print_layout import PrintScaleMode

    tablet = _complex_tablet(domain=DepthDomain.MD, start=0., end=150.)
    tablet.show()
    qapp.processEvents()
    before = tablet.visible_depth_range
    target = tmp_path / "dense-a3.pdf"
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF, target=target, dpi=600,
        page=PrintPageSettings(page_format=PrintPageFormat.A3, orientation=PrintOrientation(orientation),
                               scale_mode=PrintScaleMode(scale)),
        pagination=PrintPaginationSettings(range_mode=PrintRangeMode.CUSTOM, custom_start=14.,
                                           custom_end=117., units_per_page=55., auto_units_per_page=False),
        strict_unicode=False, repeat_column_header_at_bottom=False,
    )
    context = PrintDocumentContext("Synthetic")
    try:
        plan = build_document_plan(tablet, job, context=context)
        pages = [page for page in plan.pages if page.has_vertical_range and page.continuation.index == 1]
        assert pages and (pages[0].start, pages[-1].end) == pytest.approx((14., 117.))
        assert all(a.end == pytest.approx(b.start) for a, b in zip(pages, pages[1:]))
        result = export_document_pdf(tablet, target, job, context=context, overwrite=True)
        printer_target = tmp_path / "digital-printer-a3.pdf"
        printer_job = replace(job, output_format=PrintOutputFormat.PRINTER, target=None)
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        try:
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(str(printer_target))
            PrintJobExecutor().configure_printer(printer, tablet, printer_job)
            assert printer.resolution() == 600
            assert render_document_to_printer(tablet, printer, printer_job, context=context) == result.page_count
        finally:
            delete(printer)
        with fitz.open(target) as pdf, fitz.open(printer_target) as printed:
            assert len(pdf) == len(printed) == result.page_count == plan.page_count
            assert all(page.get_image_info() for page in pdf)
            assert all((page.rect.width > page.rect.height) == (orientation == "landscape") for page in pdf)
            for page, printer_page in zip(pdf, printed, strict=True):
                assert tuple(page.rect) == pytest.approx(tuple(printer_page.rect), abs=2)
                assert " ".join(page.get_text().split()) == " ".join(printer_page.get_text().split())
                rasters = page.get_image_info(hashes=True)
                printer_rasters = printer_page.get_image_info(hashes=True)
                assert len(rasters) == len(printer_rasters)
                for image, printer_image in zip(rasters, printer_rasters, strict=True):
                    assert image["digest"] == printer_image["digest"]
                    assert (image["width"], image["height"]) == (printer_image["width"], printer_image["height"])
                    assert image["bbox"] == pytest.approx(printer_image["bbox"], abs=2)
        assert tablet.visible_depth_range == before
    finally:
        tablet.close()
        tablet.deleteLater()
        qapp.processEvents()
