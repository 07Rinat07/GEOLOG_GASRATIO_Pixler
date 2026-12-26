"""Regression coverage for the Pillow-free image backend."""
from base64 import b64decode
from pathlib import Path
import struct

import numpy as np
import pytest
import tifffile
from PySide6.QtGui import QColor, QImage

from geoworkbench.files.document_service import DocumentError, DocumentKind, DocumentService
from geoworkbench.files.image_processing import decode_png, read_raster, save_raster
from geoworkbench.files.logo_service import LogoDesign, LogoDesignError, LogoService


def _fixture(path: Path) -> QImage:
    image = QImage(5, 4, QImage.Format.Format_RGBA8888)
    image.fill(QColor(120, 20, 40, 80))
    image.setPixelColor(0, 0, QColor(200, 100, 50, 255))
    assert image.save(str(path), "PNG")
    return image


@pytest.mark.parametrize("suffix", [".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"])
def test_document_roundtrip_preserves_dimensions_and_alpha(tmp_path, suffix):
    source = tmp_path / "source.png"
    _fixture(source)
    service = DocumentService()
    assert service.open(source) is DocumentKind.IMAGE
    service.resize_image(10, 8)
    service.crop_image((1, 1, 9, 7))
    assert service.image_size == (8, 6)
    service.undo()
    assert service.image_size == (10, 8)
    service.redo()
    assert service.image_size == (8, 6)
    target = service.save_as(tmp_path / ("image" + suffix))
    decoded = read_raster(target)
    assert (decoded.width(), decoded.height()) == (8, 6)
    if suffix in {".png", ".tif", ".tiff"}:
        assert decoded.pixelColor(6, 4).alpha() == 80
    else:
        r, g, b, a = decoded.pixelColor(6, 4).getRgb()
        assert a == 255 and min(r, g, b) >= 170
    assert not service.dirty


def test_corrections_preserve_alpha_and_undo_exactly(tmp_path):
    source = tmp_path / "source.png"
    _fixture(source)
    service = DocumentService()
    service.open(source)
    original = decode_png(service.render(1).payload)
    service.correct_image(brightness=0.5)
    corrected = decode_png(service.render(1).payload)
    assert corrected.pixelColor(0, 0).getRgb() == (100, 50, 25, 255)
    assert corrected.pixelColor(2, 2).getRgb() == (60, 10, 20, 80)
    service.undo()
    restored = decode_png(service.render(1).payload)
    assert restored == original
    service.redo()
    assert decode_png(service.render(1).payload) == corrected
    service.correct_image(grayscale=True, autocontrast=True, contrast=1.2, color=0, sharpness=2)
    updated = decode_png(service.render(1).payload)
    for y in range(4):
        for x in range(5):
            r, g, b, a = updated.pixelColor(x, y).getRgb()
            assert r == g == b
            assert a == original.pixelColor(x, y).alpha()


def test_sharpness_covers_stripe_boundary(tmp_path):
    source = tmp_path / "source.png"
    image = QImage(5, 260, QImage.Format.Format_RGBA8888)
    image.fill(QColor(100, 100, 100, 200))
    for y in (127, 128, 129, 256, 257):
        image.setPixelColor(2, y, QColor(230, 230, 230, 200))
    assert image.save(str(source))
    service = DocumentService()
    service.open(source)
    service.correct_image(sharpness=0)
    out = decode_png(service.render(1).payload)
    for y in (127, 128, 129, 256, 257):
        expected = round((5 * 230 + sum(
            image.pixelColor(x, yy).red()
            for yy in range(y - 1, y + 2) for x in range(1, 4) if (x, yy) != (2, y)
        )) / 13)
        assert out.pixelColor(2, y).getRgb() == (expected, expected, expected, 200)


def test_jpeg_exif_orientation_is_applied(tmp_path):
    filename = tmp_path / "orientation.jpg"
    image = QImage(4, 2, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    assert image.save(str(filename), "JPEG")
    data = filename.read_bytes()
    # EXIF IFD0 Orientation=6 (90 degrees clockwise).
    # Emit the IFD entry explicitly to avoid depending on an EXIF library.
    exif = b"Exif\0\0II" + struct.pack("<HIH", 42, 8, 1) + struct.pack("<HHIHHI", 274, 3, 1, 6, 0, 0)
    filename.write_bytes(data[:2] + b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif + data[2:])
    assert (read_raster(filename).width(), read_raster(filename).height()) == (2, 4)


def test_tiff_orientation_and_alpha_roundtrip(tmp_path):
    source = tmp_path / "orientation.tif"
    data = np.zeros((2, 3, 4), dtype=np.uint8)
    data[:] = (20, 60, 90, 80)
    data[0, 0] = (255, 0, 0, 255)
    tifffile.imwrite(source, data, photometric="rgb", extrasamples="unassalpha",
                     extratags=[(274, "H", 1, 6, False)])
    result = read_raster(source)
    assert (result.width(), result.height()) == (2, 3)
    assert result.pixelColor(1, 0).getRgb() == (255, 0, 0, 255)
    assert result.pixelColor(0, 2).getRgb() == (20, 60, 90, 80)
    target = tmp_path / "saved.tiff"
    save_raster(result, target, "TIFF")
    with tifffile.TiffFile(target) as tiff:
        assert tiff.pages[0].extrasamples == (tifffile.EXTRASAMPLE.UNASSALPHA,)
        assert tiff.pages[0].asarray()[2, 0].tolist() == [20, 60, 90, 80]


def test_lzw_tiff_fallback(tmp_path):
    # A small standard RGBA TIFF, encoded with LZW, independent of the tested writers.
    data = b64decode(
        "SUkqACYAAACAHgKCgoQKCQaCwOEweFQiHQ2IQyJQuKQ+JxYoQEALAAABAwABAAAABQAAAAEBAwABAAAABAAAAAIBAwAEAAAAsAAAAAMBAwABAAAABQAAAAYBAwABAAAAAgAAABEBBAABAAAACAAAABUBAwABAAAABAAAABYBAwABAAAABAAAABcBBAABAAAAHgAAABwBAwABAAAAAQAAAFIBAwABAAAAAgAAAAAAAAAIAAgACAAIAA=="
    )
    source = tmp_path / "lzw.tif"
    source.write_bytes(data)
    result = read_raster(source)
    assert (result.width(), result.height()) == (5, 4)
    r, g, b, a = result.pixelColor(0, 0).getRgb()
    assert a == 80
    assert all(abs(got - expected) <= 2 for got, expected in zip((r, g, b), (120, 20, 40)))


def test_logo_qt_text_and_opacity(tmp_path, qapp):
    logo = LogoService()
    design = LogoDesign("BP Services\nГеология", width=160, height=100, font_size=72,
                        padding=8, foreground="#203040", transparent_background=True)
    image = logo.render(design)
    assert image.pixelColor(0, 0).alpha() == 0
    assert any(image.pixelColor(x, y).alpha() > 0 for y in range(8, 92) for x in range(8, 152))
    target = logo.save(design, tmp_path / "logo.tiff")
    assert read_raster(target).size() == image.size()
    with pytest.raises(LogoDesignError, match="Некорректный цвет"):
        logo.render(LogoDesign("bad", foreground="not-a-colour"))


def test_invalid_image_leaves_service_closed(tmp_path):
    source = tmp_path / "broken.png"
    source.write_bytes(b"not an image")
    service = DocumentService()
    with pytest.raises(DocumentError):
        service.open(source)
    assert not service.is_open
