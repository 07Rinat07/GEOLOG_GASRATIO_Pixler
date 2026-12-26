"""Shared placement of rendered chart pixels for presentation page layouts.

The source rectangle is in the actual PNG's pixel-edge coordinates. The page
rectangle is in the writer's logical units (for example, points), not device
pixels. Both the image and its highlights must use this same placement.
This module validates geometry only; it does not establish source-axis
identity, depth coordinates, document consent, or permission to export.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True, slots=True)
class PlacementRect:
    left: float
    top: float
    right: float
    bottom: float

    def __post_init__(self) -> None:
        if not all(isfinite(value) for value in (
            self.left, self.top, self.right, self.bottom, self.width, self.height,
        )) or self.width <= 0 or self.height <= 0:
            raise ValueError("Invalid placement rectangle")

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.bottom - self.top

    def intersection(self, other: PlacementRect) -> PlacementRect | None:
        left = max(self.left, other.left)
        top = max(self.top, other.top)
        right = min(self.right, other.right)
        bottom = min(self.bottom, other.bottom)
        if right <= left or bottom <= top:
            return None
        return PlacementRect(left, top, right, bottom)


@dataclass(frozen=True, slots=True)
class ChartPlacement:
    """Aspect-preserving image fit and the exact transform for overlays.

    The image writer must draw `source` into `destination`, not into the
    entire allocated viewport. Cropping is explicit in source pixels; there
    is no implicit cover/stretch policy or guessed DPI conversion.
    """

    source: PlacementRect
    destination: PlacementRect

    def map_point(self, x: float, y: float) -> tuple[float, float] | None:
        """Map a source point, returning None rather than clamping outside."""
        if not (
            isfinite(x) and isfinite(y)
            and self.source.left <= x <= self.source.right
            and self.source.top <= y <= self.source.bottom
        ):
            return None
        # Fractions avoid intermediate overflow and preserve both edge anchors.
        return (
            self.destination.left
            + (x - self.source.left) / self.source.width * self.destination.width,
            self.destination.top
            + (y - self.source.top) / self.source.height * self.destination.height,
        )

    def map_rect(self, rect: PlacementRect) -> PlacementRect | None:
        """Clip an overlay to visible source pixels before mapping it."""
        visible = self.source.intersection(rect)
        if visible is None:
            return None
        top_left = self.map_point(visible.left, visible.top)
        bottom_right = self.map_point(visible.right, visible.bottom)
        assert top_left is not None and bottom_right is not None
        # A numerically unrepresentable projected rectangle has no visible area.
        if top_left[0] >= bottom_right[0] or top_left[1] >= bottom_right[1]:
            return None
        return PlacementRect(*top_left, *bottom_right)


def fit_chart_image(
    image_width: int,
    image_height: int,
    viewport: PlacementRect,
    *,
    crop: PlacementRect | None = None,
) -> ChartPlacement:
    """Fit a full image or explicit crop within a page's chart viewport."""
    if (
        type(image_width) is not int or type(image_height) is not int
        or image_width <= 0 or image_height <= 0
    ):
        raise ValueError("Invalid chart image dimensions")
    full = PlacementRect(0.0, 0.0, float(image_width), float(image_height))
    source = full if crop is None else crop
    if full.intersection(source) != source:
        raise ValueError("Chart crop extends outside the image")

    # Compute from a single uniform scale. Retain the actual destination
    # edges for the same draw-image / overlay transform in both writers.
    scale = min(viewport.width / source.width, viewport.height / source.height)
    width, height = source.width * scale, source.height * scale
    left = viewport.left + (viewport.width - width) / 2
    top = viewport.top + (viewport.height - height) / 2
    destination = PlacementRect(left, top, left + width, top + height)
    return ChartPlacement(source, destination)
