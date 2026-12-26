"""Independent raster assertions using the existing PyMuPDF PNG decoder."""
from pathlib import Path

import numpy as np
import pymupdf as fitz


def png_rgba(source: bytes | Path) -> np.ndarray:
    data = source.read_bytes() if isinstance(source, Path) else source
    pixmap = fitz.Pixmap(data)
    if pixmap.colorspace.n != 3:
        pixmap = fitz.Pixmap(fitz.csRGB, pixmap)
    pixels = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(
        pixmap.height, pixmap.width, pixmap.n
    )
    if pixmap.alpha:
        # PyMuPDF uses premultiplied colour. Preserve alpha exactly. Tests only
        # compare RGB values on opaque report images.
        return pixels.copy()
    return np.concatenate(
        (pixels, np.full((pixmap.height, pixmap.width, 1), 255, dtype=np.uint8)), axis=2
    )


def png_rgb(source: bytes | Path) -> np.ndarray:
    return png_rgba(source)[..., :3]


def png_gray(source: bytes | Path) -> np.ndarray:
    rgb = png_rgb(source).astype(np.uint32)
    return ((rgb[..., 0] * 299 + rgb[..., 1] * 587 + rgb[..., 2] * 114 + 500) // 1000).astype(np.uint8)


def png_size(source: bytes | Path) -> tuple[int, int]:
    pixmap = fitz.Pixmap(source.read_bytes() if isinstance(source, Path) else source)
    return pixmap.width, pixmap.height
