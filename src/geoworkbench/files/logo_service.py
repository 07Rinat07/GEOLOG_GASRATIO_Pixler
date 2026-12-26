from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QImage, QPainter

from geoworkbench.files.image_processing import RGBA, RasterError, save_raster


class LogoDesignError(ValueError):
    """Raised when a logo design contains invalid dimensions or colours."""


@dataclass(frozen=True, slots=True)
class LogoDesign:
    text: str
    width: int = 1200
    height: int = 360
    font_size: int = 120
    foreground: str = "#0f172a"
    background: str = "#ffffff"
    transparent_background: bool = False
    border_width: int = 0
    border_color: str = "#0f172a"
    padding: int = 24


def _color(value: str) -> QColor:
    value = value.strip().lower()
    # CSS/Pillow hex order is RRGGBBAA, unlike Qt's AARRGGBB.
    if re.fullmatch(r"#[0-9a-f]{4}", value):
        value = "#" + "".join(c * 2 for c in value[1:])
    if re.fullmatch(r"#[0-9a-f]{8}", value):
        color = QColor.fromRgb(*(int(value[i:i + 2], 16) for i in (1, 3, 5, 7)))
    elif match := re.fullmatch(r"(rgb|rgba|hsl|hsv|hsb)\(([^()]*)\)", value):
        kind, raw = match.groups()
        parts = [part.strip() for part in raw.split(",")]
        try:
            if kind in {"rgb", "rgba"} and len(parts) == (4 if kind == "rgba" else 3):
                channels = [
                    round(float(part[:-1]) * 255 / 100) if part.endswith("%") else int(part)
                    for part in parts
                ]
                if any(not 0 <= channel <= 255 for channel in channels):
                    raise ValueError
                color = QColor.fromRgb(*channels)
            elif kind in {"hsl", "hsv", "hsb"} and len(parts) == 3:
                if not parts[1].endswith("%") or not parts[2].endswith("%"):
                    raise ValueError
                hue = float(parts[0]) % 360 / 360
                sat, light = (float(part[:-1]) / 100 for part in parts[1:])
                if not 0 <= sat <= 1 or not 0 <= light <= 1:
                    raise ValueError
                color = (QColor.fromHslF if kind == "hsl" else QColor.fromHsvF)(hue, sat, light)
            else:
                raise ValueError
        except (ValueError, OverflowError) as exc:
            raise LogoDesignError("Некорректный цвет") from exc
    else:
        color = QColor.fromString(value)
    if not color.isValid():
        raise LogoDesignError("Некорректный цвет")
    return color


class LogoService:
    """Create a reusable raster logo with the existing Qt font and image backend."""

    MAX_PIXELS = 50_000_000

    def render(self, design: LogoDesign) -> QImage:
        self._validate(design)
        foreground = _color(design.foreground)
        background = (
            QColor(255, 255, 255, 0)
            if design.transparent_background
            else _color(design.background)
        )
        border = _color(design.border_color)
        image = QImage(design.width, design.height, RGBA)
        if image.isNull():
            raise LogoDesignError("Не удалось выделить память для логотипа")
        image.fill(background)
        painter = QPainter(image)
        try:
            width, height, line = design.width, design.height, design.border_width
            if line:
                painter.fillRect(0, 0, width, line, border)
                painter.fillRect(0, max(line, height - line), width, line, border)
                painter.fillRect(0, line, line, max(0, height - 2 * line), border)
                painter.fillRect(max(line, width - line), line, line, max(0, height - 2 * line), border)
            text = design.text.strip()
            if text:
                if QGuiApplication.instance() is None:
                    raise LogoDesignError("Для отрисовки шрифта требуется запущенное приложение Qt")
                painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
                painter.setPen(foreground)
                available = QRectF(
                    design.padding, design.padding,
                    max(1, width - 2 * design.padding),
                    max(1, height - 2 * design.padding),
                )
                flags = int(Qt.AlignmentFlag.AlignCenter)
                font = self._fit_font(text, design, painter, available, flags)
                painter.setFont(font)
                painter.setClipRect(available)
                painter.drawText(available, flags, text)
        finally:
            painter.end()
        return image

    def save(self, design: LogoDesign, target: Path) -> Path:
        destination = Path(target).resolve()
        formats = {
            ".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG",
            ".bmp": "BMP", ".tif": "TIFF", ".tiff": "TIFF",
        }
        if destination.suffix.casefold() not in formats:
            destination = destination.with_suffix(".png")
        destination.parent.mkdir(parents=True, exist_ok=True)
        image = self.render(design)
        try:
            save_raster(image, destination, formats[destination.suffix.casefold()])
        except (OSError, RasterError) as exc:
            raise LogoDesignError(f"Логотип не сохранён: {exc}") from exc
        return destination

    @staticmethod
    def _fit_font(
        text: str, design: LogoDesign, painter: QPainter, available: QRectF, flags: int,
    ) -> QFont:
        families = QFontDatabase.families()
        family = next((name for name in ("Arial", "Segoe UI", "DejaVu Sans") if name in families), "")
        best = QFont(family)
        best.setPixelSize(6)
        low, high = 6, design.font_size
        while low <= high:
            middle = (low + high) // 2
            candidate = QFont(family)
            candidate.setPixelSize(middle)
            painter.setFont(candidate)
            bounds = painter.boundingRect(available, flags, text)
            if bounds.width() <= available.width() and bounds.height() <= available.height():
                best = candidate
                low = middle + 1
            else:
                high = middle - 1
        return best

    def _validate(self, design: LogoDesign) -> None:
        if not 16 <= design.width <= 20_000 or not 16 <= design.height <= 20_000:
            raise LogoDesignError("Размер логотипа должен быть от 16 до 20000 пикселей")
        if design.width * design.height > self.MAX_PIXELS:
            raise LogoDesignError("Логотип содержит слишком много пикселей")
        if not 6 <= design.font_size <= 2_000:
            raise LogoDesignError("Размер шрифта должен быть от 6 до 2000")
        if not 0 <= design.border_width <= 200:
            raise LogoDesignError("Толщина рамки должна быть от 0 до 200")
        if not 0 <= design.padding <= min(design.width, design.height) // 2:
            raise LogoDesignError("Некорректный внутренний отступ")
        for value in (design.foreground, design.background, design.border_color):
            _color(value)
