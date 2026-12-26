"""Raster operations using the application's Qt codecs and NumPy.

Keep images in straight (not premultiplied) RGBA for colour corrections. Alpha
is never included in the correction statistics or modified by those operations.
"""
from __future__ import annotations

from pathlib import Path
import os
import tempfile

import numpy as np
import pymupdf as fitz
import tifffile
from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QSaveFile, Qt
from PySide6.QtGui import QColor, QImage, QImageReader, QImageWriter, QPainter, QTransform

RGBA = QImage.Format.Format_RGBA8888
MAX_PIXELS = 250_000_000
BLOCK_ROWS = 128


class RasterError(ValueError):
    pass


def _checked(image: QImage) -> QImage:
    if image.isNull():
        raise RasterError("Не удалось выделить память для изображения")
    return image


def _read_tiff(path: Path) -> QImage:
    """Keep TIFF support even on Qt distributions without a TIFF plugin."""
    try:
        with tifffile.TiffFile(path) as tiff:
            page = tiff.pages[0]
            if not isinstance(page, tifffile.TiffPage):
                raise RasterError("Не удалось прочитать первый лист TIFF")
            width, height = page.imagewidth, page.imagelength
            if not (1 <= width <= 100_000 and 1 <= height <= 100_000 and width * height <= MAX_PIXELS):
                raise RasterError("Изображение слишком большое")
            orientation_tag = page.tags.get("Orientation")
            orientation = int(orientation_tag.value) if orientation_tag is not None else 1
            image = None
            # Preserve straight alpha exactly for common 8-bit RGB/RGBA TIFF.
            if (page.dtype == np.uint8
                    and page.photometric == tifffile.PHOTOMETRIC.RGB
                    and page.planarconfig == tifffile.PLANARCONFIG.CONTIG
                    and (page.samplesperpixel == 3 or (
                        page.samplesperpixel == 4
                        and page.extrasamples == (tifffile.EXTRASAMPLE.UNASSALPHA,)
                    ))):
                try:
                    pixels = page.asarray()
                except ValueError as exc:
                    if "imagecodecs" not in str(exc):
                        raise
                else:
                    if pixels.shape != (height, width, page.samplesperpixel):
                        raise RasterError("Некорректная структура TIFF")
                    fmt = QImage.Format.Format_RGB888 if pixels.shape[-1] == 3 else RGBA
                    image = QImage(pixels.tobytes(), width, height, width * pixels.shape[-1], fmt).copy()
            if image is None:
                # MuPDF already ships with the application. Its native TIFF
                # decoder supports compressed and non-RGB TIFF variants.
                pixmap = fitz.Pixmap(str(path))
                if pixmap.colorspace.n != 3:
                    pixmap = fitz.Pixmap(fitz.csRGB, pixmap)
                fmt = (QImage.Format.Format_RGBA8888_Premultiplied
                       if pixmap.alpha else QImage.Format.Format_RGB888)
                image = QImage(pixmap.samples, pixmap.width, pixmap.height, pixmap.stride, fmt).copy()
    except (ValueError, OSError, RuntimeError, IndexError) as exc:
        raise RasterError(str(exc)) from exc
    # TIFF orientation is metadata; MuPDF returns the original pixel order.
    if orientation in (2, 5, 7):
        image = image.mirrored(True, False)
    elif orientation == 4:
        image = image.mirrored(False, True)
    degrees = {3: 180, 5: 270, 6: 90, 7: 90, 8: 270}.get(orientation, 0)
    if degrees:
        image = image.transformed(QTransform().rotate(degrees))
    return _checked(image.convertToFormat(RGBA))


def read_raster(path: Path) -> QImage:
    with path.open("rb") as source:
        signature = source.read(4)
    if signature in {b"II*\0", b"MM\0*", b"II+\0", b"MM\0+"}:
        return _read_tiff(path)
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and (
        size.width() > 100_000 or size.height() > 100_000
        or size.width() * size.height() > MAX_PIXELS
    ):
        raise RasterError("Изображение слишком большое")
    image = reader.read()
    if image.isNull():
        raise RasterError(reader.errorString())
    return _checked(image.convertToFormat(RGBA))


def decode_png(payload: bytes) -> QImage:
    return _checked(QImage.fromData(payload).convertToFormat(RGBA))


def _write(writer: QImageWriter, image: QImage) -> None:
    if not writer.write(image):
        raise RasterError(writer.errorString())


def encode_png(image: QImage) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
        raise RasterError(buffer.errorString())
    try:
        _write(QImageWriter(buffer, b"png"), image)
    finally:
        buffer.close()
    return data.data()


def _white_background(image: QImage) -> QImage:
    result = _checked(QImage(image.size(), QImage.Format.Format_RGB32))
    result.fill(QColor("white"))
    painter = QPainter(result)
    try:
        painter.drawImage(0, 0, image)
    finally:
        painter.end()
    return result


def save_raster(image: QImage, target: Path, image_format: str) -> None:
    fmt = image_format.lower().encode("ascii")
    if fmt == b"tiff":
        # Store standard straight RGBA TIFF with a real alpha tag. No optional
        # codecs are needed and an existing destination is replaced atomically.
        fd, temporary = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tiff", dir=target.parent)
        os.close(fd)
        try:
            rgba = _checked(image.convertToFormat(RGBA))
            tifffile.imwrite(temporary, _pixels(rgba), photometric="rgb",
                             extrasamples="unassalpha", metadata=None)
            os.replace(temporary, target)
        except (ValueError, OSError, RuntimeError) as exc:
            raise RasterError(str(exc)) from exc
        finally:
            Path(temporary).unlink(missing_ok=True)
        return
    output = _white_background(image) if fmt in (b"jpeg", b"bmp") else image
    # Never replace the original with a partial/corrupt file after an encoder error.
    device = QSaveFile(str(target))
    if not device.open(QIODevice.OpenModeFlag.WriteOnly):
        raise RasterError(device.errorString())
    try:
        writer = QImageWriter(device, fmt)
        if fmt == b"jpeg":
            writer.setQuality(95)
        _write(writer, output)
        del writer
        if not device.commit():
            raise RasterError(device.errorString())
    except Exception:
        device.cancelWriting()
        raise


def scale_raster(image: QImage, width: int, height: int) -> QImage:
    if not (1 <= width <= 100_000 and 1 <= height <= 100_000):
        raise RasterError("Размер изображения должен быть от 1 до 100000 пикселей")
    if width * height > MAX_PIXELS:
        raise RasterError("Изображение слишком большое")
    return _checked(image.scaled(
        width, height, Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    ).convertToFormat(RGBA))


def _pixels(image: QImage) -> np.ndarray:
    return np.frombuffer(image.bits(), dtype=np.uint8).reshape(
        image.height(), image.bytesPerLine()
    )[:, :image.width() * 4].reshape(image.height(), image.width(), 4)


def _luma(rgb: np.ndarray) -> np.ndarray:
    # ITU-R BT.601, with the same rounding used for ordinary 8-bit grayscale.
    return ((rgb[..., 0].astype(np.uint32) * 299
             + rgb[..., 1].astype(np.uint32) * 587
             + rgb[..., 2].astype(np.uint32) * 114 + 500) // 1000).astype(np.uint8)


def _mix(base: np.ndarray | float, source: np.ndarray, factor: float) -> np.ndarray:
    return np.clip(base + factor * (source.astype(np.float64) - base), 0, 255).astype(np.uint8)


def correct_raster(
    image: QImage, *, brightness: float, contrast: float, color: float,
    sharpness: float, grayscale: bool, autocontrast: bool,
) -> QImage:
    if not any((brightness != 1.0, contrast != 1.0, color != 1.0,
                sharpness != 1.0, grayscale, autocontrast)):
        return image
    result = _checked(image.convertToFormat(RGBA).copy())
    rgb = _pixels(result)[..., :3]
    height = result.height()

    if autocontrast:
        for channel in range(3):
            data = rgb[..., channel]
            lo, hi = int(data.min()), int(data.max())
            if hi > lo:
                lut = np.clip((np.arange(256) - lo) * (255.0 / (hi - lo)), 0, 255).astype(np.uint8)
                for start in range(0, height, BLOCK_ROWS):
                    block = data[start:start + BLOCK_ROWS]
                    block[:] = lut[block]

    if grayscale or brightness != 1.0:
        lut = np.clip(np.arange(256) * brightness, 0, 255).astype(np.uint8)
        for start in range(0, height, BLOCK_ROWS):
            block = rgb[start:start + BLOCK_ROWS]
            if grayscale:
                block[:] = _luma(block)[..., None]
            if brightness != 1.0:
                block[:] = lut[block]

    if contrast != 1.0:
        luma_total = sum(int(_luma(rgb[start:start + BLOCK_ROWS]).sum(dtype=np.uint64))
                    for start in range(0, height, BLOCK_ROWS))
        mean = float(int(luma_total / (result.width() * height) + 0.5))
        for start in range(0, height, BLOCK_ROWS):
            block = rgb[start:start + BLOCK_ROWS]
            block[:] = _mix(mean, block, contrast)

    if color != 1.0:
        for start in range(0, height, BLOCK_ROWS):
            block = rgb[start:start + BLOCK_ROWS]
            block[:] = _mix(_luma(block)[..., None].astype(np.float64), block, color)

    if sharpness != 1.0 and height >= 3 and result.width() >= 3:
        # 3x3 smoothing kernel, centre weight 5 and neighbour weights 1.
        # Preserve the original boundary pixels and process in bounded stripes.
        for channel in range(3):
            data = rgb[..., channel]
            previous = data[0].copy()
            for start in range(1, height - 1, BLOCK_ROWS):
                end = min(height - 1, start + BLOCK_ROWS)
                stripe = data[start - 1:end + 1].astype(np.uint16)
                stripe[0] = previous
                previous = data[end - 1].copy()
                center = stripe[1:-1, 1:-1]
                total = 5 * center
                for dy in range(3):
                    for dx in range(3):
                        if (dy, dx) != (1, 1):
                            total += stripe[dy:dy + end - start, dx:dx + result.width() - 2]
                smooth = ((total + 6) // 13).astype(np.float64)
                data[start:end, 1:-1] = _mix(smooth, center, sharpness)
    return result
