"""Physical depth-scale planning independent of Qt, DPI and screen zoom.

A plan is not a verification of the painted graph. The caller must supply
the available *graph* heights after deducting all headings, legends and
footers, and later verify actual plot coordinates on the output device.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

from geoworkbench.domain.models import IndexType
from geoworkbench.printing.pagination import validate_print_page_count


_METRES_PER_UNIT = {
    "m": 1.0, "м": 1.0, "meter": 1.0, "metre": 1.0,
    "ft": 0.3048, "feet": 0.3048, "foot": 0.3048,
}


@dataclass(frozen=True, slots=True)
class PhysicalDepthPage:
    top_depth: float
    bottom_depth: float
    graph_height_mm: float
    available_graph_height_mm: float
    index: int
    total: int


@dataclass(frozen=True, slots=True)
class PhysicalDepthPlan:
    axis_type: IndexType
    depth_unit: str
    denominator: int
    mm_per_depth_unit: float
    pages: tuple[PhysicalDepthPage, ...]


def _finite_number(value: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a real number")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} must be finite") from exc
    if not isfinite(number) or number != value:
        raise ValueError(f"{name} must be finite and exactly representable")
    return number


def build_physical_depth_plan(
    *,
    axis_type: IndexType,
    depth_unit: str,
    top_depth: float,
    bottom_depth: float,
    denominator: int,
    first_graph_height_mm: float,
    regular_graph_height_mm: float,
) -> PhysicalDepthPlan:
    """Split an explicit depth interval without stretching its final page.

    Input units remain unchanged. No conversion of time or generic axes is
    inferred, and no automatic coarsening is allowed to meet the page limit.
    Negative TVDSS coordinates are valid. All pages use the same physical
    millimetres per unit, including the first and short final interval.
    """
    if not isinstance(axis_type, IndexType) or axis_type not in {
        IndexType.MD, IndexType.TVD, IndexType.TVDSS,
    }:
        raise ValueError("Physical depth scale requires a depth axis")
    if not isinstance(depth_unit, str):
        raise ValueError("Physical depth scale requires an explicit unit")
    metres = _METRES_PER_UNIT.get(depth_unit.strip().casefold())
    if metres is None:
        raise ValueError("Unsupported physical depth unit")
    if (
        isinstance(denominator, bool)
        or not isinstance(denominator, int)
        or not 10 <= denominator <= 10_000
    ):
        raise ValueError("Depth scale denominator must be an integer from 10 to 10000")
    top = _finite_number(top_depth, "Top depth")
    bottom = _finite_number(bottom_depth, "Bottom depth")
    first = _finite_number(first_graph_height_mm, "First graph height")
    regular = _finite_number(regular_graph_height_mm, "Regular graph height")
    if not isfinite(bottom - top) or bottom <= top:
        raise ValueError("Physical depth interval must have a positive finite span")
    if not 0.0 < first <= 5000.0 or not 0.0 < regular <= 5000.0:
        raise ValueError("Physical graph heights must be positive and at most 5000 mm")
    mm_per_unit = 1000.0 * metres / denominator
    raw: list[tuple[float, float, float, float]] = []
    cursor = top
    while cursor < bottom:
        available = first if not raw else regular
        # Derive each boundary from the original coordinate and the cumulative
        # physical capacity rather than repeatedly adding rounded depth steps.
        cumulative_capacity = first + len(raw) * regular
        end = min(bottom, top + cumulative_capacity / mm_per_unit)
        if end <= cursor:
            raise ValueError("Depth interval cannot advance at the requested precision")
        # Absorb only negligible floating-point residue at the requested end.
        # The cap relative to the band also protects very small valid pages.
        tolerance_mm = min(1e-9, available * 1e-9)
        if (bottom - end) * mm_per_unit <= tolerance_mm:
            end = bottom
        height = (end - cursor) * mm_per_unit
        if not isfinite(height) or height <= 0.0:
            raise ValueError("Physical graph height cannot be represented as a positive length")
        if height > available + tolerance_mm:
            raise ValueError("Physical graph height exceeds its available band")
        raw.append((cursor, end, height, available))
        validate_print_page_count(len(raw))
        cursor = end

    total = len(raw)
    return PhysicalDepthPlan(
        axis_type, depth_unit, denominator, mm_per_unit,
        tuple(
            PhysicalDepthPage(start, end, height, available, i, total)
            for i, (start, end, height, available) in enumerate(raw, 1)
        ),
    )


def validate_physical_depth_plan(plan: PhysicalDepthPlan) -> None:
    """Reject contradictory or incomplete externally supplied plan data.

    A frozen dataclass can still be constructed directly or replaced by a caller.
    Rebuild the canonical page sequence from the declared scale, depth range
    and graph capacities instead of trusting its stored derived geometry.
    The page-count bound keeps this check independent of Qt and bounded.
    """
    if not isinstance(plan, PhysicalDepthPlan) or not isinstance(plan.pages, tuple):
        raise ValueError("Physical depth plan is inconsistent: expected a plan and page tuple")
    validate_print_page_count(len(plan.pages))
    for index, page in enumerate(plan.pages, 1):
        if (
            not isinstance(page, PhysicalDepthPage)
            or isinstance(page.index, bool)
            or not isinstance(page.index, int)
            or page.index != index
            or isinstance(page.total, bool)
            or not isinstance(page.total, int)
            or page.total != len(plan.pages)
        ):
            raise ValueError("Physical depth plan is inconsistent: invalid page numbering")
        # Dataclass equality alone treats True as 1 and does not reject
        # non-finite or non-representable numeric values.
        _finite_number(page.top_depth, "Planned top depth")
        _finite_number(page.bottom_depth, "Planned bottom depth")
        _finite_number(page.graph_height_mm, "Planned graph height")
        _finite_number(page.available_graph_height_mm, "Planned available graph height")
    _finite_number(plan.mm_per_depth_unit, "Planned physical depth scale")
    first = plan.pages[0]
    regular = plan.pages[1] if len(plan.pages) > 1 else first
    canonical = build_physical_depth_plan(
        axis_type=plan.axis_type,
        depth_unit=plan.depth_unit,
        denominator=plan.denominator,
        top_depth=first.top_depth,
        bottom_depth=plan.pages[-1].bottom_depth,
        first_graph_height_mm=first.available_graph_height_mm,
        regular_graph_height_mm=regular.available_graph_height_mm,
    )
    if plan != canonical:
        raise ValueError("Physical depth plan is inconsistent with its declared scale and capacity")


def validate_physical_depth_axis(
    plan: PhysicalDepthPlan, *, axis_type: IndexType | None, depth_unit: str,
) -> None:
    """Reject a different coordinate system, allowing only equivalent unit names."""
    validate_physical_depth_plan(plan)
    if axis_type is not plan.axis_type:
        raise ValueError("Physical depth plan axis differs from the active depth axis")
    expected = _METRES_PER_UNIT.get(plan.depth_unit.strip().casefold())
    actual = (
        _METRES_PER_UNIT.get(depth_unit.strip().casefold()) if isinstance(depth_unit, str) else None
    )
    if expected is None or actual != expected:
        raise ValueError("Physical depth plan unit differs from the active depth unit")


def validate_physical_depth_coordinates(
    plan: PhysicalDepthPlan,
    *,
    page_index: int,
    samples: tuple[tuple[float, float], ...],
    tolerance_mm: float,
) -> float:
    """Check measured (depth, downward y in mm) pairs against one planned page.

    Coordinates must come from the actual graph transform, not from the plan
    itself. Both endpoints and at least one interior point are required.
    Return the maximum relative-to-top coordinate error in mm; raise on
    missing coverage, inversion, collapse, or excess error. This checks
    sampled vertical geometry only, not physical printer calibration.
    """
    validate_physical_depth_plan(plan)
    if (
        isinstance(page_index, bool)
        or not isinstance(page_index, int)
        or not 1 <= page_index <= len(plan.pages)
    ):
        raise ValueError("Invalid physical depth page index")
    tolerance = _finite_number(tolerance_mm, "Coordinate tolerance")
    if tolerance <= 0.0:
        raise ValueError("Coordinate tolerance must be positive")
    page = plan.pages[page_index - 1]
    if len(samples) < 3:
        raise ValueError("Physical depth coordinates require endpoints and interior samples")

    scale = _finite_number(plan.mm_per_depth_unit, "Physical depth scale")
    if scale <= 0.0:
        raise ValueError("Physical depth scale must be positive")
    points = tuple(
        (_finite_number(depth, "Measured depth"), _finite_number(y, "Measured y"))
        for depth, y in samples
    )
    if points[0][0] != page.top_depth or points[-1][0] != page.bottom_depth:
        raise ValueError("Physical depth coordinates must cover the exact planned page")

    origin_depth, origin_y = points[0]
    maximum_error = 0.0
    for (previous_depth, previous_y), (depth, y) in zip(points, points[1:]):
        expected_step = (depth - previous_depth) * scale
        measured_step = y - previous_y
        if not isfinite(expected_step) or expected_step <= 0.0:
            raise ValueError("Measured depths must increase in page order")
        if tolerance >= expected_step / 2.0:
            raise ValueError("Coordinate tolerance is too coarse for the sampled depth spacing")
        if not isfinite(measured_step) or measured_step <= 0.0:
            raise ValueError("Measured y coordinates must increase in page order")
        expected_offset = (depth - origin_depth) * scale
        measured_offset = y - origin_y
        error = max(
            abs(measured_step - expected_step),
            abs(measured_offset - expected_offset),
        )
        if not isfinite(error) or error > tolerance:
            raise ValueError("Measured physical depth geometry differs from the requested scale")
        maximum_error = max(maximum_error, error)
    return maximum_error
