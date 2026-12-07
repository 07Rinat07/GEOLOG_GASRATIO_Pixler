import pytest

from geoworkbench.domain.models import IndexType
from geoworkbench.printing.physical_depth_scale import (
    build_physical_depth_plan,
    validate_physical_depth_coordinates,
)


def _plan(**changes):
    options = dict(
        axis_type=IndexType.MD, depth_unit="m", top_depth=51., bottom_depth=251.,
        denominator=500, first_graph_height_mm=150., regular_graph_height_mm=170.,
    )
    options.update(changes)
    return build_physical_depth_plan(**options)


def test_a4_graph_uses_physical_scale_without_stretching_or_losing_depth():
    plan = _plan()
    assert plan.mm_per_depth_unit == 2.
    assert [(p.top_depth, p.bottom_depth) for p in plan.pages] == [
        (51., 126.), (126., 211.), (211., 251.),
    ]
    assert [p.graph_height_mm for p in plan.pages] == [150., 170., 80.]
    assert sum(p.graph_height_mm for p in plan.pages) == 400.
    assert [p.index for p in plan.pages] == [1, 2, 3]
    assert all(p.total == 3 for p in plan.pages)


@pytest.mark.parametrize("denominator", (100, 200, 500, 1000, 2000))
def test_denominator_defines_same_scale_on_every_page(denominator):
    plan = _plan(denominator=denominator)
    assert plan.pages[0].top_depth == 51.
    assert plan.pages[-1].bottom_depth == 251.
    for p in plan.pages:
        assert p.graph_height_mm == pytest.approx(
            (p.bottom_depth - p.top_depth) * 1000 / denominator,
        )
        assert p.graph_height_mm <= p.available_graph_height_mm + 1e-9
    assert all(a.bottom_depth == b.top_depth for a, b in zip(plan.pages, plan.pages[1:]))


def test_tvdss_feet_keep_original_coordinates_and_convert_only_physical_length():
    plan = _plan(axis_type=IndexType.TVDSS, depth_unit="ft",
                 top_depth=-100., bottom_depth=100.,
                 denominator=500, first_graph_height_mm=60.96,
                 regular_graph_height_mm=60.96)
    assert plan.depth_unit == "ft"
    assert plan.mm_per_depth_unit == pytest.approx(0.6096)
    assert len(plan.pages) == 2
    assert plan.pages[0].bottom_depth == pytest.approx(0.)
    assert plan.pages[-1].bottom_depth == 100.
    assert sum(p.graph_height_mm for p in plan.pages) == pytest.approx(121.92)


def test_single_short_interval_uses_only_its_required_height():
    plan = _plan(top_depth=100., bottom_depth=102.)
    assert len(plan.pages) == 1
    assert plan.pages[0].graph_height_mm == 4.


@pytest.mark.parametrize("changes", (
    {"axis_type": IndexType.DATETIME}, {"axis_type": IndexType.RELATIVE_TIME},
    {"axis_type": "MD"}, {"depth_unit": "s"}, {"depth_unit": ""},
    {"denominator": True}, {"denominator": 500.0}, {"denominator": 0},
    {"top_depth": float("nan")}, {"bottom_depth": float("inf")},
    {"bottom_depth": 51.}, {"bottom_depth": 50.},
    {"first_graph_height_mm": 0.}, {"regular_graph_height_mm": -1.},
    {"regular_graph_height_mm": 5001.}, {"first_graph_height_mm": True},
))
def test_unsupported_or_invalid_physical_depth_plan_fails_closed(changes):
    with pytest.raises(ValueError):
        _plan(**changes)


def test_page_limit_does_not_silently_change_requested_scale():
    with pytest.raises(ValueError, match="200"):
        _plan(top_depth=0., bottom_depth=6000., denominator=100)


def test_sub_resolution_depth_step_does_not_loop():
    with pytest.raises(ValueError, match="advance"):
        _plan(top_depth=1e15, bottom_depth=1e15 + 1.,
              first_graph_height_mm=0.001, denominator=10)


def test_exact_two_page_foot_range_does_not_create_rounding_residue_page():
    plan = _plan(depth_unit="ft", denominator=200, top_depth=1000.,
                 bottom_depth=1196.8503937007874,
                 first_graph_height_mm=150., regular_graph_height_mm=150.)
    assert len(plan.pages) == 2
    assert plan.pages[-1].bottom_depth == 1196.8503937007874
    assert [p.graph_height_mm for p in plan.pages] == pytest.approx([150., 150.])


def test_exact_capacity_at_page_limit_keeps_all_depths_without_extra_page():
    top = 1000.
    mm_per_unit = 1000 * 0.3048 / 200
    bottom = top + (150. + 199 * 170.) / mm_per_unit
    plan = _plan(depth_unit="ft", denominator=200, top_depth=top,
                 bottom_depth=bottom, first_graph_height_mm=150.,
                 regular_graph_height_mm=170.)
    assert len(plan.pages) == 200
    assert plan.pages[-1].bottom_depth == bottom
    assert all(a.bottom_depth == b.top_depth for a, b in zip(plan.pages, plan.pages[1:]))
    assert sum(p.graph_height_mm for p in plan.pages) == pytest.approx(150. + 199 * 170.)


def test_genuinely_short_final_interval_is_not_discarded():
    bottom = 1196.8503937007874 + 0.0001
    plan = _plan(depth_unit="ft", denominator=200, top_depth=1000.,
                 bottom_depth=bottom, first_graph_height_mm=150.,
                 regular_graph_height_mm=150.)
    assert len(plan.pages) == 3
    assert plan.pages[-1].bottom_depth == bottom
    assert plan.pages[-1].graph_height_mm == pytest.approx(0.0001524, abs=1e-10)


def test_measured_physical_geometry_preserves_scale_on_short_final_page():
    plan = _plan()
    # Page 3 is 40 m / 80 mm; a document header shifts its origin.
    error = validate_physical_depth_coordinates(
        plan, page_index=3,
        samples=((211., 34.), (231., 74.), (251., 114.)),
        tolerance_mm=0.01,
    )
    assert error == 0.


def test_measured_foot_geometry_with_negative_tvdss_and_rounding():
    plan = _plan(axis_type=IndexType.TVDSS, depth_unit="ft",
                 top_depth=-100., bottom_depth=0.,
                 first_graph_height_mm=61.)
    error = validate_physical_depth_coordinates(
        plan, page_index=1,
        samples=((-100., 12.), (-50., 42.481), (0., 72.96)),
        tolerance_mm=0.01,
    )
    assert error == pytest.approx(0.001)


@pytest.mark.parametrize("samples", (
    ((211., 34.), (231., 74.), (251., 204.)),  # stretched final graph
    ((211., 34.), (231., 84.), (251., 114.)),  # endpoints alone would pass
    ((211., 114.), (231., 74.), (251., 34.)),  # inverted axis
    ((211., 34.), (231., 34.), (251., 114.)),  # collapsed segment
    ((211., 34.), (211., 35.), (251., 114.)),  # duplicate depth
    ((212., 34.), (231., 72.), (251., 112.)),  # missing top
    ((211., 34.), (231., 74.), (250., 112.)),  # missing bottom
    ((211., 34.), (251., 114.)),  # missing interior
    ((211., 34.), (231., float("nan")), (251., 114.)),
))
def test_measured_geometry_rejects_invalid_or_distorted_graph(samples):
    with pytest.raises(ValueError):
        validate_physical_depth_coordinates(
            _plan(), page_index=3, samples=samples, tolerance_mm=0.01,
        )


@pytest.mark.parametrize("tolerance", (0., -1., float("inf"), True, 20.))
def test_measured_geometry_rejects_invalid_or_coarse_tolerance(tolerance):
    with pytest.raises(ValueError):
        validate_physical_depth_coordinates(
            _plan(), page_index=3,
            samples=((211., 34.), (231., 74.), (251., 114.)),
            tolerance_mm=tolerance,
        )


@pytest.mark.parametrize("page_index", (0, 4, True, 1.5))
def test_measured_geometry_requires_existing_integer_page_index(page_index):
    with pytest.raises(ValueError):
        validate_physical_depth_coordinates(
            _plan(), page_index=page_index,
            samples=((211., 34.), (231., 74.), (251., 114.)),
            tolerance_mm=0.01,
        )
