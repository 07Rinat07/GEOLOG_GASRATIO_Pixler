from dataclasses import replace

import fitz
import numpy as np
import pytest
from PySide6.QtCore import QMarginsF, QRectF, QSizeF
from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter

from geoworkbench.domain.models import CuttingsSample, Dataset, DatasetKind, DepthDomain, LithologyInterval
from geoworkbench.printing.document_export import export_document_pdf
from geoworkbench.printing.document_renderer import PrintDocumentContext, build_document_plan
from geoworkbench.printing.page_settings import PrintPageFormat, PrintPageSettings
from geoworkbench.printing.pagination import PrintPaginationSettings, PrintRangeMode
from geoworkbench.printing.print_job import PrintJobSettings
from geoworkbench.printing.rock_description_appendix import RockDescriptionEntry
from geoworkbench.printing.rock_description_pages import build_rock_appendix_plan, paint_rock_appendix_page
from geoworkbench.services.localization import AppLanguage
from geoworkbench.tablet.models import TabletLayout, TrackDefinition, TrackKind
from geoworkbench.tablet.tablet_view import TabletView


def _entry():
    return RockDescriptionEntry(
        "cuttings", "sample-1", 99., 102.,
        "Пористость <5%, CaCO₃ >95%. Құмтас.\n\n"
        + " ".join(f"ROCK{i:04d}" for i in range(350))
        + "\nEND-OF-RECORD",
    )


@pytest.mark.parametrize("language", tuple(AppLanguage))
def test_appendix_plan_preserves_every_character_and_repeats_depth_heading(qapp, language):
    entry = _entry()
    second = RockDescriptionEntry("lithology", "layer-2", 102., 105., "Short description.")
    plan = build_rock_appendix_plan((entry, second), width_mm=110., height_mm=90.,
                                    language=language)
    assert len(plan.pages) > 1
    blocks = [block for page in plan.pages for block in page.blocks]
    first_blocks = [block for block in blocks if block.entry == entry]
    assert len(first_blocks) > 1
    assert "".join(line for block in first_blocks for line in block.text_lines) == entry.text
    assert all("99–102" in "".join(block.heading_lines) for block in first_blocks)
    assert all("sample-1" in "".join(block.heading_lines) for block in first_blocks)
    assert blocks[-1].entry == second
    assert "".join(blocks[-1].text_lines) == second.text


@pytest.mark.parametrize("dpi", (72, 300))
def test_vector_appendix_pdf_contains_all_numbered_words_and_end_marker(qapp, tmp_path, dpi):
    entry = _entry()
    plan = build_rock_appendix_plan((entry,), width_mm=110., height_mm=90.,
                                    language=AppLanguage.EN)
    path = tmp_path / f"full-{dpi}.pdf"
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QSizeF(110., 90.), QPageSize.Unit.Millimeter))
    writer.setPageMargins(QMarginsF(0., 0., 0., 0.), QPageLayout.Unit.Millimeter)
    writer.setResolution(dpi)
    painter = QPainter(writer)
    try:
        for index in range(len(plan.pages)):
            if index:
                assert writer.newPage()
            paint_rock_appendix_page(
                painter, QRectF(0, 0, writer.width(), writer.height()), plan, index,
                footer=f"{index + 1}/{len(plan.pages)}",
            )
    finally:
        painter.end()
    del writer
    with fitz.open(path) as document:
        assert len(document) == len(plan.pages)
        text = " ".join(page.get_text() for page in document)
        assert "END-OF-RECORD" in text
        assert all(text.count(f"ROCK{i:04d}") == 1 for i in range(350))
        assert all("sample-1" in page.get_text() for page in document)
        assert "…" not in text


def _view(domain=DepthDomain.MD):
    dataset = Dataset("full-text", "Source", DatasetKind.GTI, domain,
                      np.arange(100., 111.))
    view = TabletView()
    view.resize(750, 620)
    view.set_cuttings([
        CuttingsSample("sample-1", 100., 105., description=_entry().text),
        CuttingsSample("outside", 108., 110., description="OUTSIDE-SELECTED-RANGE"),
    ], refresh=False)
    view.set_lithology([
        LithologyInterval("layer-2", 100., 102., "limestone", description="LAYER-FULL-TEXT"),
    ], (), refresh=False)
    view.set_layout_and_dataset(TabletLayout([
        TrackDefinition("depth", "Depth", TrackKind.DEPTH, width=100),
        TrackDefinition("rock", "Rock description", TrackKind.TEXT, width=260),
    ]), dataset)
    view.set_visible_depth(100., 110.)
    view.show()
    return view


def _job(target, **changes):
    job = PrintJobSettings(
        target=target,
        page=PrintPageSettings(page_format=PrintPageFormat.A4),
        dpi=150, strict_unicode=False,
        pagination=PrintPaginationSettings(
            range_mode=PrintRangeMode.CUSTOM, custom_start=100., custom_end=106.,
            units_per_page=3.,
        ),
        repeat_column_header_at_bottom=True,
        include_rock_description_appendix=True,
    )
    return replace(job, **changes)


def test_shared_document_plan_and_export_include_full_appendix_after_legend(qapp, tmp_path):
    view = _view()
    qapp.processEvents()
    try:
        context = PrintDocumentContext("Masterlog", AppLanguage.EN)
        output = tmp_path / "tablet-full-text.pdf"
        job = _job(output)
        before = view.visible_depth_range
        normal = build_document_plan(view, replace(job, include_rock_description_appendix=False),
                                     context=context)
        plan = build_document_plan(view, job, context=context)
        assert plan.rock_appendix is not None
        assert plan.page_count == normal.page_count + len(plan.rock_appendix.pages)
        assert all(page.total == plan.page_count for page in plan.pages)
        assert plan.pages[normal.page_count - 1].is_column_header_page
        appendix_pages = plan.pages[normal.page_count:]
        assert all(not page.has_vertical_range for page in appendix_pages)
        assert [page.rock_appendix_index for page in appendix_pages] == list(
            range(len(plan.rock_appendix.pages))
        )
        result = export_document_pdf(view, output, job, context=context)
        assert result.page_count == plan.page_count
        assert view.visible_depth_range == before
        with fitz.open(output) as document:
            assert len(document) == plan.page_count
            text = " ".join(document[i].get_text() for i in range(normal.page_count, len(document)))
            assert "LAYER-FULL-TEXT" in text
            assert "END-OF-RECORD" in text
            assert "OUTSIDE-SELECTED-RANGE" not in text
            assert all(text.count(f"ROCK{i:04d}") == 1 for i in range(350))
    finally:
        view.close()


def test_appendix_rejects_non_md_axis_and_unselected_rock_track(qapp, tmp_path):
    target = tmp_path / "rejected.pdf"
    view = _view(DepthDomain.TVD)
    try:
        assert not view.supports_rock_description_appendix()
        with pytest.raises(ValueError, match="original metre MD"):
            build_document_plan(view, _job(target))
    finally:
        view.close()
    md = _view()
    try:
        assert md.supports_rock_description_appendix()
        with pytest.raises(ValueError, match="Select a rock-description column"):
            build_document_plan(md, _job(target, included_track_ids=("depth",)))
    finally:
        md.close()
    assert not target.exists()
