from __future__ import annotations

import pytest

from geoworkbench.printing.print_layout import (
    PrintScaleMode,
    build_horizontal_continuations,
    resolve_media_dimensions,
    standard_media_size_mm,
)


def test_standard_a4_and_a3_dimensions_are_deterministic() -> None:
    assert standard_media_size_mm("a4") == (210.0, 297.0)
    assert standard_media_size_mm("a3") == (297.0, 420.0)


def test_landscape_media_swaps_physical_dimensions() -> None:
    media = resolve_media_dimensions(
        page_format="a4",
        orientation="landscape",
        custom_width_mm=210.0,
        custom_height_mm=297.0,
        margins_mm=(10.0, 10.0, 10.0, 10.0),
        content_width_px=1000,
        content_height_px=600,
        scale_mode=PrintScaleMode.FIT,
    )

    assert media.width_mm == 297.0
    assert media.height_mm == 210.0
    assert media.content_width_mm == 277.0
    assert media.content_height_mm == 190.0


def test_custom_media_preserves_requested_size_and_margins() -> None:
    media = resolve_media_dimensions(
        page_format="custom",
        orientation="portrait",
        custom_width_mm=320.0,
        custom_height_mm=900.0,
        margins_mm=(12.0, 15.0, 18.0, 20.0),
        content_width_px=900,
        content_height_px=600,
        scale_mode=PrintScaleMode.FIT,
    )

    assert (media.width_mm, media.height_mm) == (320.0, 900.0)
    assert (media.content_width_mm, media.content_height_mm) == (290.0, 865.0)


def test_roll_fit_length_uses_content_aspect_ratio() -> None:
    media = resolve_media_dimensions(
        page_format="roll",
        orientation="landscape",
        custom_width_mm=300.0,
        custom_height_mm=297.0,
        margins_mm=(10.0, 10.0, 10.0, 10.0),
        content_width_px=1000,
        content_height_px=2000,
        scale_mode=PrintScaleMode.FIT,
    )

    assert media.is_roll
    assert media.width_mm == 300.0
    assert media.height_mm == pytest.approx(580.0)
    assert media.content_height_mm == pytest.approx(560.0)


def test_roll_actual_size_uses_reference_96_dpi() -> None:
    media = resolve_media_dimensions(
        page_format="roll",
        orientation="portrait",
        custom_width_mm=300.0,
        custom_height_mm=297.0,
        margins_mm=(10.0, 10.0, 10.0, 10.0),
        content_width_px=1600,
        content_height_px=960,
        scale_mode=PrintScaleMode.ACTUAL_SIZE,
    )

    assert media.height_mm == pytest.approx(274.0)


def test_fit_mode_always_uses_one_horizontal_page() -> None:
    pages = build_horizontal_continuations(
        source_width_px=4000.0,
        available_width_mm=190.0,
        scale_mode=PrintScaleMode.FIT,
        overlap_mm=5.0,
    )

    assert len(pages) == 1
    assert pages[0].source_left_px == 0.0
    assert pages[0].source_right_px == 4000.0
    assert pages[0].rendered_width_mm == pytest.approx(190.0)


def test_actual_size_creates_stable_continuation_pages() -> None:
    pages = build_horizontal_continuations(
        source_width_px=2000.0,
        available_width_mm=190.0,
        scale_mode=PrintScaleMode.ACTUAL_SIZE,
        overlap_mm=5.0,
    )

    assert len(pages) == 3
    assert [page.index for page in pages] == [1, 2, 3]
    assert all(page.total == 3 for page in pages)
    assert pages[0].source_left_px == 0.0
    assert pages[-1].source_right_px == 2000.0
    overlap_px = 5.0 / 25.4 * 96.0
    assert pages[0].source_right_px - pages[1].source_left_px == pytest.approx(overlap_px)


def test_actual_size_rejects_overlap_equal_to_page_width() -> None:
    with pytest.raises(ValueError, match="smaller than printable width"):
        build_horizontal_continuations(
            source_width_px=2000.0,
            available_width_mm=20.0,
            scale_mode=PrintScaleMode.ACTUAL_SIZE,
            overlap_mm=20.0,
        )


def test_roll_length_is_capped_by_application_contract() -> None:
    media = resolve_media_dimensions(
        page_format="roll",
        orientation="portrait",
        custom_width_mm=300.0,
        custom_height_mm=297.0,
        margins_mm=(10.0, 10.0, 10.0, 10.0),
        content_width_px=100,
        content_height_px=100_000,
        scale_mode=PrintScaleMode.ACTUAL_SIZE,
    )

    assert media.height_mm == 5000.0
    assert media.content_height_mm == 4980.0


@pytest.mark.parametrize("overlap_px", (0.0, 20.0))
def test_preferred_track_boundaries_preserve_coverage_and_physical_width(overlap_px):
    px_to_mm = 25.4 / 96
    pages = build_horizontal_continuations(
        source_width_px=1800.,
        available_width_mm=800. * px_to_mm,
        scale_mode=PrintScaleMode.ACTUAL_SIZE,
        overlap_mm=overlap_px * px_to_mm,
        preferred_breaks_px=(350., 700., 1050., 1400.),
    )
    assert [page.source_right_px for page in pages] == [700., 1400., 1800.]
    assert pages[0].source_left_px == 0.
    for previous, current in zip(pages, pages[1:]):
        assert previous.source_right_px - current.source_left_px == pytest.approx(overlap_px)
    assert all(page.source_width_px <= 800. + 1e-9 for page in pages)
    assert all(page.scale_px_to_mm == pytest.approx(px_to_mm) for page in pages)


def test_preferred_breaks_allow_an_oversized_track_to_continue():
    px_to_mm = 25.4 / 96
    pages = build_horizontal_continuations(
        source_width_px=1800.,
        available_width_mm=800. * px_to_mm,
        scale_mode=PrintScaleMode.ACTUAL_SIZE,
        preferred_breaks_px=(300., 1500.),
    )
    assert [page.source_right_px for page in pages] == [300., 1100., 1800.]
    assert pages[0].source_left_px == 0.
    assert all(a.source_right_px == b.source_left_px for a, b in zip(pages, pages[1:]))


@pytest.mark.parametrize("breaks", [(), (50.0,)])
def test_horizontal_continuations_enforce_limit_before_allocating_extra_sheets(breaks):
    from geoworkbench.printing.pagination import MAX_PRINT_PAGE_COUNT

    unit = 25.4 / 96
    # A 100-pixel band with 99 pixels of overlap advances by just one pixel.
    def plan(width):
        return build_horizontal_continuations(
            source_width_px=width, available_width_mm=100 * unit,
            scale_mode=PrintScaleMode.ACTUAL_SIZE, overlap_mm=99 * unit,
            preferred_breaks_px=breaks,
        )

    width = 99 + MAX_PRINT_PAGE_COUNT
    pages = plan(width)
    assert len(pages) == MAX_PRINT_PAGE_COUNT
    assert pages[-1].source_right_px == width
    with pytest.raises(ValueError, match=str(MAX_PRINT_PAGE_COUNT)):
        plan(width + 1)


def test_physical_graph_sheets_reject_reordered_horizontal_parts():
    from dataclasses import replace

    from geoworkbench.domain.models import IndexType
    from geoworkbench.printing.document_renderer import (
        PrintDocumentPage, PrintDocumentPlan, _physical_document_graph_pages,
    )
    from geoworkbench.printing.pagination import PrintPageSlice
    from geoworkbench.printing.physical_depth_scale import build_physical_depth_plan

    physical = build_physical_depth_plan(
        axis_type=IndexType.MD, depth_unit="m", top_depth=0., bottom_depth=15.,
        denominator=500, first_graph_height_mm=20., regular_graph_height_mm=20.,
    )
    parts = build_horizontal_continuations(
        source_width_px=300, available_width_mm=200 * 25.4 / 96,
        scale_mode=PrintScaleMode.ACTUAL_SIZE, overlap_mm=5.,
    )
    pages = tuple(
        PrintDocumentPage(
            PrintPageSlice(p.top_depth, p.bottom_depth, p.index, p.total),
            part, (p.index - 1) * 2 + part.index, 4,
        )
        for p in physical.pages for part in parts
    )
    plan = PrintDocumentPlan(pages, source_width_px=300)
    assert _physical_document_graph_pages(plan, physical) == pages
    swapped = (*pages[:2], replace(pages[2], continuation=parts[1]),
               replace(pages[3], continuation=parts[0]))
    with pytest.raises(ValueError, match="completely match"):
        _physical_document_graph_pages(replace(plan, pages=swapped), physical)


@pytest.mark.parametrize("count", [10, 100, 200])
@pytest.mark.parametrize("width_mm", [190.0, 821.0, 1189.0, 4980.0])
def test_exact_horizontal_capacity_does_not_create_a_roundoff_sheet(count, width_mm):
    capacity = width_mm / (25.4 / 96)
    width = count * capacity
    pages = build_horizontal_continuations(
        source_width_px=width, available_width_mm=width_mm, scale_mode=PrintScaleMode.ACTUAL_SIZE,
    )
    assert len(pages) == count
    assert pages[-1].source_right_px == width
    assert all(part.source_width_px == pytest.approx(capacity) for part in pages)


@pytest.mark.parametrize("width_mm", [190.0, 821.0, 1189.0, 4980.0])
def test_horizontal_capacity_preserves_a_real_partial_final_strip(width_mm):
    width = 100 * (width_mm / (25.4 / 96)) + 0.125
    pages = build_horizontal_continuations(
        source_width_px=width, available_width_mm=width_mm, scale_mode=PrintScaleMode.ACTUAL_SIZE,
    )
    assert len(pages) == 101
    assert pages[-1].source_width_px == pytest.approx(0.125)
    assert pages[-1].source_right_px == width


def test_document_plan_at_wide_format_page_limit_with_overlap(qapp):
    from PySide6.QtWidgets import QWidget

    from geoworkbench.printing.document_renderer import build_document_plan
    from geoworkbench.printing.page_settings import PrintOrientation, PrintPageFormat, PrintPageSettings
    from geoworkbench.printing.pagination import MAX_PRINT_PAGE_COUNT
    from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat

    page = PrintPageSettings(
        page_format=PrintPageFormat.A0,
        orientation=PrintOrientation.LANDSCAPE,
        margin_left_mm=0.0,
        margin_right_mm=0.0,
        scale_mode=PrintScaleMode.ACTUAL_SIZE,
        continuation_overlap_mm=3.6,
    )
    job = PrintJobSettings(page=page, output_format=PrintOutputFormat.PRINTER)
    # At 96 DPI, 200 A0 landscape sheets with 199 overlaps of 3.6 mm
    # cover exactly 896064 source pixels.
    widget = QWidget()
    widget.resize(896064, 100)
    plan = build_document_plan(widget, job)
    assert plan.page_count == MAX_PRINT_PAGE_COUNT
    assert plan.pages[-1].continuation.source_right_px == 896064

    widget.resize(896065, 100)
    with pytest.raises(ValueError, match=str(MAX_PRINT_PAGE_COUNT)):
        build_document_plan(widget, job)
