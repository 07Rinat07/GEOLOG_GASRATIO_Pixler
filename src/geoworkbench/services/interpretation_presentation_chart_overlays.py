"""Map confirmed chart objects onto the exact image/plot placement.

This is writer-neutral geometry, not export permission or live-source validation.
A nonvisible selected object keeps its ID and has no drawable geometry.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Literal

from geoworkbench.domain.report_annotations import ReportAnnotationAnchor
from geoworkbench.services.interpretation_presentation_chart_capture import PresentationChartCapture
from geoworkbench.services.interpretation_presentation_chart_placement import (
    ChartPlacement, PlacementRect, fit_chart_image,
)
from geoworkbench.services.interpretation_presentation_content import PresentationAnnotationCard
from geoworkbench.services.interpretation_presentation_intervals import PresentationReportInterval


@dataclass(frozen=True, slots=True)
class PresentationChartOverlay:
    object_id: str
    kind: Literal["interval", "point"]
    band: PlacementRect | None = None
    line: tuple[tuple[float, float], tuple[float, float]] | None = None


@dataclass(frozen=True, slots=True)
class PresentationChartLayout:
    placement: ChartPlacement
    overlays: tuple[PresentationChartOverlay, ...]


def layout_presentation_chart(
    capture: PresentationChartCapture, viewport: PlacementRect, *,
    crop: PlacementRect | None = None,
) -> PresentationChartLayout:
    """Clip only the drawable geometry; preserve original selected IDs/order.

    The caller must draw the same image crop into placement.destination.
    The capture already contains its reviewed objects, never a separately
    supplied selection that could disagree with the rendered chart.
    """
    g = capture.geometry
    placement = fit_chart_image(g.image_width, g.image_height, viewport, crop=crop)
    return PresentationChartLayout(placement, project_presentation_chart_overlays(capture, placement))


def project_presentation_chart_overlays(
    capture: PresentationChartCapture, placement: ChartPlacement,
) -> tuple[PresentationChartOverlay, ...]:
    """Project reviewed depths through the exact image transform used by a writer."""
    g = capture.geometry
    plot = PlacementRect(g.plot_left, g.plot_top, g.plot_right, g.plot_bottom)
    full = PlacementRect(0, 0, g.image_width, g.image_height)
    if (
        full.intersection(plot) != plot or full.intersection(placement.source) != placement.source
        or not all(isfinite(x) for x in (g.top_depth, g.bottom_depth, g.bottom_depth - g.top_depth))
        or g.top_depth >= g.bottom_depth
    ):
        raise ValueError("Invalid verified presentation plot geometry")

    overlays = []
    seen = set()
    for obj in capture.objects:
        if isinstance(obj, PresentationReportInterval):
            kind: Literal["interval", "point"] = "interval"
            top, bottom = obj.top_depth, obj.bottom_depth
        elif isinstance(obj, PresentationAnnotationCard):
            annotation = obj.annotation
            if annotation.anchor is ReportAnnotationAnchor.DEPTH:
                kind = "point"
            elif annotation.anchor is ReportAnnotationAnchor.INTERVAL:
                kind = "interval"
            else:
                raise ValueError("Unsupported presentation overlay anchor")
            top, bottom = annotation.top_depth, annotation.bottom_depth
        else:
            raise ValueError("Unsupported presentation overlay object")
        if not obj.object_id or obj.object_id in seen:
            raise ValueError("Invalid or duplicate presentation overlay ID")
        seen.add(obj.object_id)
        if not all(isfinite(x) for x in (top, bottom)) or (
            kind == "point" and top != bottom
        ) or (kind == "interval" and top > bottom):
            raise ValueError("Invalid presentation overlay depth")
        band = None
        line = None
        # A legitimate single-depth interval retains its interval kind, but
        # has a line rather than an invented finite-thickness band.
        if kind == "point" or top == bottom:
            y = g.depth_y(top)
            left = max(plot.left, placement.source.left)
            right = min(plot.right, placement.source.right)
            if y is not None and left < right:
                start = placement.map_point(left, y)
                end = placement.map_point(right, y)
                if start is not None and end is not None and start != end:
                    line = (start, end)
        else:
            clipped_top = max(top, g.top_depth)
            clipped_bottom = min(bottom, g.bottom_depth)
            if clipped_top < clipped_bottom:
                y1, y2 = g.depth_y(clipped_top), g.depth_y(clipped_bottom)
                if y1 is not None and y2 is not None and y1 < y2:
                    band = placement.map_rect(PlacementRect(plot.left, y1, plot.right, y2))
        overlays.append(PresentationChartOverlay(obj.object_id, kind, band, line))
    return tuple(overlays)
