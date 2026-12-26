"""Measured continuation pages for future PPTX and interactive PDF cards.

Width and height budgets are logical coordinates of the supplied paint device;
use the same font/device metrics when planning both formats. The writer must
preserve these line and page breaks and separately check its rendered output.
No report data selection or export authorization happens here.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil, isfinite
import re

from PySide6.QtGui import QFont, QFontMetricsF, QPaintDevice, QTextLayout, QTextOption

MAX_PRESENTATION_TEXT_PAGES = 1000
MAX_PRESENTATION_TEXT_CHARS = 200_000
_PARAGRAPH_BREAK = re.compile(r"(\r\n|[\r\n\u2028\u2029])")


@dataclass(frozen=True, slots=True)
class PresentationTextLine:
    text: str
    break_after: str
    height: float
    natural_width: float


@dataclass(frozen=True, slots=True)
class PresentationTextPage:
    lines: tuple[PresentationTextLine, ...]
    used_height: float


def paginate_presentation_text(
    text: str,
    font: QFont,
    paint_device: QPaintDevice,
    *,
    width: float,
    first_page_height: float,
    continuation_height: float,
    max_pages: int = MAX_PRESENTATION_TEXT_PAGES,
) -> tuple[PresentationTextPage, ...]:
    """Wrap measured text and paginate without truncation or font shrinking.

    The source can be reconstructed from each line's text and literal explicit
    break_after (including CRLF). Soft wraps add no characters. Empty text
    needs no text page; explicit blank paragraphs retain line height.
    """
    sizes = (width, first_page_height, continuation_height)
    if not all(isfinite(value) and value > 0 for value in sizes):
        raise ValueError("Text layout dimensions must be finite and positive")
    if type(max_pages) is not int or not 1 <= max_pages <= MAX_PRESENTATION_TEXT_PAGES:
        raise ValueError("Invalid presentation text page limit")
    if len(text) > MAX_PRESENTATION_TEXT_CHARS:
        raise ValueError("Presentation text exceeds character limit")
    if not text:
        return ()

    metrics = QFontMetricsF(font, paint_device)
    minimum_height = float(ceil(max(metrics.height(), metrics.lineSpacing()) + 2.0))
    if not isfinite(minimum_height) or minimum_height <= 0:
        raise ValueError("Invalid presentation font metrics")
    pages: list[PresentationTextPage] = []
    lines: list[PresentationTextLine] = []
    height = 0.0

    def append_line(line: PresentationTextLine) -> None:
        nonlocal height, lines
        budget = continuation_height if pages else first_page_height
        if line.height > budget - height:
            if not lines:
                raise ValueError("A text line cannot fit on a presentation page")
            pages.append(PresentationTextPage(tuple(lines), height))
            if len(pages) >= max_pages:
                raise ValueError("Presentation text exceeds page limit")
            lines = []
            height = 0.0
            if line.height > continuation_height:
                raise ValueError("A text line cannot fit on a continuation page")
        lines.append(line)
        height += line.height

    parts = _PARAGRAPH_BREAK.split(text)
    for index in range(0, len(parts), 2):
        paragraph = parts[index]
        terminator = parts[index + 1] if index + 1 < len(parts) else ""
        if not paragraph:
            append_line(PresentationTextLine("", terminator, minimum_height, 0.0))
            continue

        # QTextLayout indexes UTF-16 units, not Python code points. Preserve
        # exact source slices (including whitespace and supplementary glyphs).
        encoded = paragraph.encode("utf-16-le")
        layout = QTextLayout(paragraph, font, paint_device)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        consumed = 0
        layout.beginLayout()
        try:
            while True:
                line = layout.createLine()
                if not line.isValid():
                    break
                line.setLineWidth(width)
                start = line.textStart() * 2
                end = start + line.textLength() * 2
                natural_width = line.naturalTextWidth()
                line_height = float(ceil(max(minimum_height, line.height() + 2.0)))
                if (
                    start != consumed or end <= start or end > len(encoded)
                    or not isfinite(natural_width) or natural_width < 0
                    or natural_width > width or not isfinite(line_height)
                ):
                    raise ValueError("Text line does not fit without loss")
                append_line(PresentationTextLine(
                    encoded[start:end].decode("utf-16-le"),
                    terminator if end == len(encoded) else "",
                    line_height,
                    natural_width,
                ))
                consumed = end
        finally:
            layout.endLayout()
        if consumed != len(encoded):
            raise ValueError("Text layout did not preserve the complete paragraph")
    if lines:
        pages.append(PresentationTextPage(tuple(lines), height))
    return tuple(pages)
