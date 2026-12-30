from __future__ import annotations

import pytest

from geoworkbench.printing.auto_pagination import (
    MAX_AUTOMATIC_PRINT_PAGE_COUNT,
    automatic_tablet_first_page_geometry,
    automatic_tablet_page_geometry,
    bounded_automatic_page_capacities,
    printable_tablet_body_height_mm,
)
from geoworkbench.printing.pagination import (
    PrintPaginationSettings,
    PrintRangeMode,
    build_page_slices,
)


def test_auto_interval_expands_wide_landscape_form_to_printable_height() -> None:
    geometry = automatic_tablet_page_geometry(
        source_width_px=2800,
        source_content_height_px=700,
        header_height_px=120,
        current_span=50.0,
        content_width_mm=277.0,
        content_height_mm=190.0,
    )

    assert geometry.target_content_height_px > 700
    assert geometry.units_per_page > 100.0
    assert geometry.page_aspect_ratio == pytest.approx(277.0 / 175.0)
    source_body_height = 700 - 120
    target_body_height = geometry.target_content_height_px - 120
    assert target_body_height / geometry.units_per_page == pytest.approx(
        source_body_height / 50.0
    )
    assert target_body_height * geometry.page_aspect_ratio == pytest.approx(2800, abs=1.0)


def test_auto_interval_keeps_tall_forms_at_the_current_density() -> None:
    geometry = automatic_tablet_page_geometry(
        source_width_px=900,
        source_content_height_px=1400,
        header_height_px=100,
        current_span=50.0,
        content_width_mm=277.0,
        content_height_mm=190.0,
    )

    assert geometry.target_content_height_px == 1400
    assert geometry.units_per_page == pytest.approx(50.0)


@pytest.mark.parametrize(
    "overrides",
    [
        {"source_width_px": 0},
        {"source_content_height_px": 0},
        {"header_height_px": 700},
        {"current_span": 0.0},
        {"content_width_mm": 0.0},
        {"content_height_mm": 0.0},
        {"header_band_mm": -1.0},
    ],
)
def test_auto_interval_rejects_invalid_geometry(overrides: dict[str, float | int]) -> None:
    values: dict[str, float | int] = {
        "source_width_px": 2800,
        "source_content_height_px": 700,
        "header_height_px": 120,
        "current_span": 50.0,
        "content_width_mm": 277.0,
        "content_height_mm": 190.0,
    }
    values.update(overrides)

    with pytest.raises(ValueError):
        automatic_tablet_page_geometry(**values)  # type: ignore[arg-type]


def test_first_page_reduces_interval_for_visible_column_header() -> None:
    geometry = automatic_tablet_first_page_geometry(
        canonical_content_height_px=1000,
        column_header_height_px=200,
        regular_units_per_page=100.0,
        regular_body_height_mm=175.0,
        first_body_height_mm=175.0,
    )

    assert geometry.target_content_height_px == 800
    assert geometry.units_per_page == pytest.approx(75.0)


def test_full_report_header_reduces_first_page_interval_further() -> None:
    geometry = automatic_tablet_first_page_geometry(
        canonical_content_height_px=1000,
        column_header_height_px=200,
        regular_units_per_page=100.0,
        regular_body_height_mm=175.0,
        first_body_height_mm=140.0,
    )

    assert geometry.target_content_height_px == 640
    assert geometry.units_per_page == pytest.approx(55.0)


def test_first_page_preserves_exact_vertical_density_without_minimum_body_clamp() -> None:
    geometry = automatic_tablet_first_page_geometry(
        canonical_content_height_px=1000,
        column_header_height_px=300,
        regular_units_per_page=200.0,
        regular_body_height_mm=175.0,
        first_body_height_mm=87.5,
    )

    canonical_body_height = 700
    first_body_height = geometry.target_content_height_px - 300
    assert geometry.target_content_height_px == 350
    assert geometry.units_per_page == pytest.approx(
        200.0 * first_body_height / canonical_body_height
    )
    assert first_body_height / geometry.units_per_page == pytest.approx(
        canonical_body_height / 200.0
    )


def test_first_page_rejects_headers_that_leave_no_graph_body() -> None:
    with pytest.raises(ValueError, match="не оставляют места"):
        automatic_tablet_first_page_geometry(
            canonical_content_height_px=1000,
            column_header_height_px=400,
            regular_units_per_page=200.0,
            regular_body_height_mm=175.0,
            first_body_height_mm=50.0,
        )


def test_printable_body_height_accounts_for_selected_header_band() -> None:
    assert printable_tablet_body_height_mm(190.0) == pytest.approx(175.0)
    assert printable_tablet_body_height_mm(
        190.0,
        header_band_mm=32.0,
    ) == pytest.approx(150.0)


def test_automatic_capacities_expand_to_bounded_page_count() -> None:
    first, regular = bounded_automatic_page_capacities(
        86_400.0,
        first_units_per_page=500.0,
        regular_units_per_page=650.0,
    )

    assert first > 500.0
    assert regular > 650.0
    covered = first + (MAX_AUTOMATIC_PRINT_PAGE_COUNT - 1) * regular
    assert covered == pytest.approx(86_400.0)


def test_automatic_capacities_preserve_readable_small_job() -> None:
    assert bounded_automatic_page_capacities(
        2_000.0,
        first_units_per_page=500.0,
        regular_units_per_page=650.0,
    ) == (500.0, 650.0)


@pytest.mark.parametrize("mode", (
    PrintRangeMode.FULL, PrintRangeMode.CUSTOM, PrintRangeMode.SELECTION,
))
@pytest.mark.parametrize("length", (5.0, 10.0, 15.0, 50.0))
def test_short_range_fits_one_page_regardless_of_overlap(mode, length) -> None:
    # With length == overlap the old implementation divided by zero.
    interval = (100.0, 100.0 + length)
    full_range = interval if mode is PrintRangeMode.FULL else (0.0, 300.0)
    pages = build_page_slices(
        pagination=PrintPaginationSettings(
            range_mode=mode, units_per_page=50.0, overlap=10.0,
            custom_start=interval[0], custom_end=interval[1],
        ),
        current_range=None, full_range=full_range, selection_range=interval,
    )
    assert [(p.start, p.end, p.index, p.total) for p in pages] == [
        (interval[0], interval[1], 1, 1),
    ]


def test_multi_page_range_still_preserves_requested_overlap() -> None:
    pages = build_page_slices(
        pagination=PrintPaginationSettings(
            range_mode=PrintRangeMode.FULL, units_per_page=50.0, overlap=10.0,
        ),
        current_range=None, full_range=(100.0, 220.0),
    )
    assert [(p.start, p.end, p.index, p.total) for p in pages] == [
        (100.0, 150.0, 1, 3), (140.0, 190.0, 2, 3), (180.0, 220.0, 3, 3),
    ]


def test_automatic_first_page_density_excludes_fixed_non_data_frame():
    geometry = automatic_tablet_first_page_geometry(
        canonical_content_height_px=1175,
        column_header_height_px=520,
        regular_units_per_page=20.,
        regular_body_height_mm=174.16,
        first_body_height_mm=149.69,
        graph_frame_loss_px=4,
    )
    first_body = geometry.target_content_height_px - 520
    assert geometry.units_per_page == pytest.approx(20. * (first_body - 4) / (655 - 4))
    assert geometry.units_per_page < 20. * first_body / 655


def test_automatic_first_page_rejects_frame_consuming_entire_plot():
    with pytest.raises(ValueError, match="positive plotting height"):
        automatic_tablet_first_page_geometry(
            canonical_content_height_px=100,
            column_header_height_px=20,
            regular_units_per_page=20.,
            regular_body_height_mm=100.,
            first_body_height_mm=100.,
            graph_frame_loss_px=60,
        )
