import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage, QPainter

from geoworkbench.printing.auto_pagination import printable_tablet_body_height_mm
from geoworkbench.printing.document_renderer import (
    PrintDocumentContext,
    _band_heights,
    _planned_full_header_band_height_mm,
    _print_header_band_height,
    _vertical_gap_height,
)
from geoworkbench.printing.header_catalog import resolve_catalog_header
from geoworkbench.project.session import ProjectSession


@pytest.mark.parametrize("dpi", [96, 150, 300, 600])
@pytest.mark.parametrize("height_mm", [190, 277, 400, 1200])
@pytest.mark.parametrize("passport", [False, True])
def test_planned_body_matches_painter_in_physical_units(qapp, dpi, height_mm, passport):
    # Only the device metrics are needed, even for a long roll at 600 dpi.
    image = QImage(16, 16, QImage.Format.Format_RGB32)
    image.setDotsPerMeterX(round(dpi / 0.0254))
    image.setDotsPerMeterY(round(dpi / 0.0254))
    painter = QPainter(image)
    try:
        px = image.logicalDpiY() / 25.4
        rect = QRectF(0, 0, 190 * px, height_mm * px)
        header, footer = _band_heights(painter, rect)
        if passport:
            template = resolve_catalog_header({}, "factory-header:a4_technology_landscape")
            context = PrintDocumentContext("Test", session=ProjectSession(), header_template=template)
            band = _planned_full_header_band_height_mm(
                context, content_width_mm=190, content_height_mm=height_mm,
            )
            assert band is not None
            header = _print_header_band_height(painter, rect, template)
            planned = printable_tablet_body_height_mm(height_mm, header_band_mm=band)
        else:
            planned = printable_tablet_body_height_mm(height_mm)
        painted = (rect.height() - header - footer - _vertical_gap_height(painter)) / px
        assert painted == pytest.approx(planned, abs=1e-6)
    finally:
        painter.end()
