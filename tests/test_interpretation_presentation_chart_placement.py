from __future__ import annotations

import pytest

from geoworkbench.services.interpretation_presentation_chart_placement import (
    PlacementRect,
    fit_chart_image,
)


@pytest.mark.parametrize(
    ("viewport", "expected"),
    [
        (PlacementRect(10, 20, 410, 420), PlacementRect(110, 20, 310, 420)),
        (PlacementRect(10, 20, 210, 820), PlacementRect(10, 220, 210, 620)),
        (PlacementRect(10, 20, 210, 420), PlacementRect(10, 20, 210, 420)),
    ],
)
def test_aspect_preserving_fit_maps_actual_plot_not_entire_image(viewport, expected):
    placement = fit_chart_image(1000, 2000, viewport)
    assert placement.destination == expected
    assert placement.map_point(0, 0) == (expected.left, expected.top)
    assert placement.map_point(1000, 2000) == (expected.right, expected.bottom)
    # Actual plot is below the chart header and above its legend.
    plot = placement.map_rect(PlacementRect(100, 400, 900, 1600))
    assert plot is not None
    assert plot.top == pytest.approx(expected.top + expected.height * 0.2)
    assert plot.bottom == pytest.approx(expected.top + expected.height * 0.8)
    assert plot.left == pytest.approx(expected.left + expected.width * 0.1)
    assert plot.right == pytest.approx(expected.left + expected.width * 0.9)
    assert plot.width / plot.height == pytest.approx(800 / 1200)


def test_explicit_crop_clips_overlays_and_omits_invisible_points():
    crop = PlacementRect(100, 500, 900, 1500)
    placement = fit_chart_image(1000, 2000, PlacementRect(0, 0, 960, 540), crop=crop)
    assert placement.source == crop
    assert placement.destination == PlacementRect(264, 0, 696, 540)
    assert placement.map_point(500, 1000) == (480, 270)
    assert placement.map_point(100, 500) == (264, 0)
    assert placement.map_point(900, 1500) == (696, 540)
    for point in ((500, 499.999), (901, 1000), (float("nan"), 1000), (500, float("inf"))):
        assert placement.map_point(*point) is None
    assert placement.map_rect(PlacementRect(0, 0, 90, 400)) is None
    assert placement.map_rect(PlacementRect(0, 0, 100, 500)) is None
    assert placement.map_rect(PlacementRect(0, 300, 1000, 1700)) == placement.destination
    thin = placement.map_rect(PlacementRect(100, 1000, 900, 1000.001))
    assert thin is not None
    assert thin.height == pytest.approx(0.00054)


@pytest.mark.parametrize("width,height", [(0, 200), (100, -1), (True, 200), (100.5, 200)])
def test_invalid_image_size_rejected(width, height):
    with pytest.raises(ValueError):
        fit_chart_image(width, height, PlacementRect(0, 0, 960, 540))


@pytest.mark.parametrize("rect", [(0, 0, 0, 1), (0, 2, 1, 1), (0, 0, float("inf"), 1),
                                  (float("nan"), 0, 1, 1)])
def test_invalid_rect_rejected(rect):
    with pytest.raises(ValueError):
        PlacementRect(*rect)


@pytest.mark.parametrize("crop", [(-1, 0, 99, 100), (0, -1, 100, 99),
                                  (0, 0, 101, 100), (0, 0, 100, 101)])
def test_crop_must_be_inside_actual_raster(crop):
    with pytest.raises(ValueError):
        fit_chart_image(100, 100, PlacementRect(0, 0, 960, 540), crop=PlacementRect(*crop))


@pytest.mark.parametrize("cropped", [False, True])
def test_projected_overlay_matches_pixels_painted_into_page(qapp, cropped):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter

    # Simulated chart: white header/legend, narrow coloured depth band.
    source = QImage(100, 200, QImage.Format.Format_RGB32)
    source.fill(QColor("white"))
    band = PlacementRect(10, 90, 90, 110)
    painter = QPainter(source)
    painter.fillRect(QRectF(band.left, band.top, band.width, band.height), QColor("red"))
    painter.end()
    crop = PlacementRect(20, 70, 80, 130) if cropped else None
    placement = fit_chart_image(source.width(), source.height(),
                                PlacementRect(20, 20, 380, 260), crop=crop)
    page = QImage(400, 280, QImage.Format.Format_RGB32)
    page.fill(QColor("blue"))
    painter = QPainter(page)
    dest, src = placement.destination, placement.source
    painter.drawImage(QRectF(dest.left, dest.top, dest.width, dest.height),
                      source, QRectF(src.left, src.top, src.width, src.height))
    painter.end()
    mapped = placement.map_rect(band)
    assert mapped is not None
    cx = int((mapped.left + mapped.right) / 2)
    cy = int((mapped.top + mapped.bottom) / 2)
    assert page.pixelColor(cx, cy) == QColor("red")
    assert page.pixelColor(cx, int(mapped.top) - 2) == QColor("white")
    assert page.pixelColor(cx, int(mapped.bottom) + 2) == QColor("white")
    assert page.pixelColor(0, 0) == QColor("blue")
    # The full-width cropped band is bounded by the actual drawn image.
    if cropped:
        assert mapped.left == dest.left and mapped.right == dest.right
        assert page.pixelColor(int(mapped.left) - 2, cy) == QColor("blue")
