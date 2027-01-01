"""A tablet cannot preserve a useful graph on a band only a few mm tall."""
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QWidget
from shiboken6 import isValid

from geoworkbench.domain.models import DepthDomain
from geoworkbench.printing.document_export import export_document_pdf
from geoworkbench.printing.document_renderer import PrintDocumentContext, build_document_plan
from geoworkbench.printing.page_settings import PrintPageFormat, PrintPageSettings
from geoworkbench.printing.pagination import PrintPaginationSettings, PrintRangeMode
from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat
from geoworkbench.printing.print_layout import PrintScaleMode
from geoworkbench.services.localization import AppLanguage
from test_real_tablet_pdf_regressions import _complex_tablet


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("scale", list(PrintScaleMode))
@pytest.mark.parametrize("height_mm", [25, 35, 80])
def test_short_tablet_media_is_rejected_before_rendering(
    qapp, tmp_path: Path, monkeypatch, language, scale, height_mm
):
    tablet = _complex_tablet(domain=DepthDomain.MD, start=0., end=150.)
    clone_records = []
    create_clone = tablet.create_print_clone

    def tracked_clone(*args, **kwargs):
        clone = create_clone(*args, **kwargs)
        clone_records.append((clone, clone.findChildren(QWidget)))
        return clone

    monkeypatch.setattr(tablet, "create_print_clone", tracked_clone)
    try:
        tablet.show()
        qapp.processEvents()
        before = tablet.visible_depth_range
        target = tmp_path / "preserved.pdf"
        target.write_bytes(b"previous file")
        job = PrintJobSettings(
            output_format=PrintOutputFormat.PDF, target=target, dpi=150, output_language=language,
            page=PrintPageSettings(page_format=PrintPageFormat.CUSTOM, custom_width_mm=210,
                                   custom_height_mm=height_mm, scale_mode=scale),
            included_track_ids=("depth", "absolute"),
            pagination=PrintPaginationSettings(range_mode=PrintRangeMode.CUSTOM, custom_start=14.,
                                               custom_end=117., units_per_page=55., auto_units_per_page=False),
            repeat_column_header_at_bottom=False, strict_unicode=False,
        )
        context = PrintDocumentContext("Synthetic", language=language)
        error = {AppLanguage.RU: "Высота области печати", AppLanguage.KK: "Баспа аймағының биіктігі",
                 AppLanguage.EN: "Printable area is too short"}[language]
        if height_mm < 80:
            # Fail quickly in planning: do not attempt multi-hundred-megapixel
            # allocations in the old unsafe rendering path.
            with pytest.raises(ValueError, match=error):
                build_document_plan(tablet, job, context=context)
            with pytest.raises(ValueError, match=error):
                export_document_pdf(tablet, target, job, context=context, overwrite=True)
            assert target.read_bytes() == b"previous file"
            assert len(clone_records) == 1
        else:
            plan = build_document_plan(tablet, job, context=context)
            pages = [p for p in plan.pages if p.has_vertical_range and p.continuation.index == 1]
            assert pages and (pages[0].start, pages[-1].end) == pytest.approx((14., 117.))
        assert tablet.visible_depth_range == before
    finally:
        try:
            for clone, children in clone_records:
                if isValid(clone):
                    # The real exporter must have scheduled this owned clone
                    # for deletion even when it rejected the media.
                    QCoreApplication.sendPostedEvents(clone, QEvent.Type.DeferredDelete)
                assert not isValid(clone)
                assert not any(isValid(child) for child in children)
        finally:
            if isValid(tablet):
                children = tablet.findChildren(QWidget)
                tablet.clear()
                tablet.close()
                tablet.deleteLater()
                # processEvents alone does not deliver this DeferredDelete
                # while pytest owns the application without a Qt event loop.
                QCoreApplication.sendPostedEvents(tablet, QEvent.Type.DeferredDelete)
                assert not isValid(tablet)
                assert not any(isValid(child) for child in children)
