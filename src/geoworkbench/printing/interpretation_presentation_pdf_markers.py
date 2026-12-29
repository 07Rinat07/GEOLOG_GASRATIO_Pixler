"""Visible page-number links alongside the measured overview chart."""

from collections.abc import Mapping

import pymupdf as fitz

from geoworkbench.services.interpretation_presentation_chart_pages import PresentationChartPages
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect

_INK = (0.08, 0.28, 0.52)
_STEP = 22


def draw_overview_markers(
    document: fitz.Document, layout: PresentationChartPages, rows: Mapping[str, PlacementRect],
) -> dict[str, PlacementRect]:
    """Keep coincident depths selectable without moving their actual highlights."""
    targets = {entry.object_id: entry.first_card_index + 1 for entry in layout.navigation}
    areas: dict[str, PlacementRect] = {}
    for item in layout.pages:
        chart = item.chart
        if item.page.kind != "overview" or chart is None or not item.page.object_ids:
            continue
        box = chart.placement.destination
        right = min(rows[key].left for key in item.page.object_ids) - 1
        left = right - 17
        if left < box.right + 2:
            # Custom layouts without a marker gutter keep the full text links.
            continue
        anchors: list[tuple[float, str]] = []
        for overlay in chart.overlays:
            if overlay.band is not None:
                depth_y = (overlay.band.top + overlay.band.bottom) / 2
            elif overlay.line is not None:
                depth_y = overlay.line[0][1]
            else:
                continue
            anchors.append((depth_y, overlay.object_id))
        page = document[item.page.index]
        if len(anchors) * _STEP > page.rect.height:
            raise ValueError("Not enough room for PDF chart markers")
        bottom = page.rect.height - _STEP / 2
        next_y = _STEP / 2
        # Coincident band midpoints and point projections can differ by a
        # floating-point rounding unit. Sort visually identical depths by page.
        anchors.sort(key=lambda pair: (round(pair[0], 6), targets[pair[1]]))
        for index, (depth_y, key) in enumerate(anchors):
            limit = bottom - (len(anchors) - index - 1) * _STEP
            center = min(max(next_y, depth_y), limit)
            next_y = center + _STEP
            area = PlacementRect(left, center - 9, right, center + 9)
            areas[key] = area
            page.draw_line((box.right, depth_y), (left, center), color=_INK, width=0.8)
            page.draw_rect(fitz.Rect(left, area.top, right, area.bottom), color=_INK, fill=_INK)
            label = str(targets[key])
            size = min(10.0, 15 / fitz.get_text_length(label, fontname="hebo", fontsize=1))
            width = fitz.get_text_length(label, fontname="hebo", fontsize=size)
            page.insert_text((left + (area.width - width) / 2, center + size * 0.34),
                             label, fontname="hebo", fontsize=size, color=(1, 1, 1))
    return areas
