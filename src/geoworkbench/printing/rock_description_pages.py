"""Full-text rock appendix pages, measured in physical point coordinates.

The plan retains original record identities and text (including paragraph
breaks). Each record starts with its depth/source heading, repeated whenever
its description spans another page. No shrinking, eliding or graph stretching.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import ceil, isfinite

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QTextLayout, QTextOption

from geoworkbench.printing.pagination import validate_print_page_count
from geoworkbench.printing.rock_description_appendix import RockDescriptionEntry
from geoworkbench.printing.rock_description_presentation import ROCK_DESCRIPTION_POINT_SIZE
from geoworkbench.printing.unicode_support import print_font
from geoworkbench.services.localization import AppLanguage


_POINTS_PER_MM = 72.0 / 25.4
_MARGIN = 18.0
_TITLE_PITCH = 22.0
_FOOTER_PITCH = 20.0


@dataclass(frozen=True, slots=True)
class RockAppendixBlock:
    entry: RockDescriptionEntry
    heading_lines: tuple[str, ...]
    text_lines: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RockAppendixPage:
    blocks: tuple[RockAppendixBlock, ...]


@dataclass(frozen=True, slots=True)
class RockAppendixPlan:
    width_pt: float
    height_pt: float
    line_pitch_pt: float
    title: str
    font_families: tuple[str, ...]
    pages: tuple[RockAppendixPage, ...]


def _font(families: tuple[str, ...], *, bold: bool = False) -> QFont:
    font = QFont()
    font.setFamilies(list(families))
    font.setPixelSize(round(ROCK_DESCRIPTION_POINT_SIZE))
    font.setBold(bold)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return font


def _text_layout(text: str, font: QFont, *, wrap: bool) -> QTextLayout:
    layout = QTextLayout(text, font)
    option = QTextOption()
    option.setUseDesignMetrics(True)
    option.setWrapMode(
        QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere if wrap
        else QTextOption.WrapMode.NoWrap
    )
    layout.setTextOption(option)
    return layout


def _wrap(text: str, width: float, font: QFont) -> tuple[str, ...]:
    """Preserve every UTF-16 span; don't index Qt positions as Python characters."""
    result: list[str] = []
    paragraphs = text.split("\n")
    for index, paragraph in enumerate(paragraphs):
        start_count = len(result)
        if paragraph:
            encoded = paragraph.encode("utf-16-le")
            layout = _text_layout(paragraph, font, wrap=True)
            layout.beginLayout()
            try:
                while True:
                    line = layout.createLine()
                    if not line.isValid():
                        break
                    line.setLineWidth(width)
                    if line.naturalTextWidth() > width + 0.01:
                        raise ValueError("A description glyph cannot fit the available page width")
                    start = line.textStart() * 2
                    end = start + line.textLength() * 2
                    result.append(encoded[start:end].decode("utf-16-le"))
            finally:
                layout.endLayout()
        else:
            result.append("")
        if len(result) == start_count or "".join(result[start_count:]) != paragraph:
            raise ValueError("Description text layout did not preserve the complete paragraph")
        if index < len(paragraphs) - 1:
            result[-1] += "\n"
    return tuple(result)


def build_rock_appendix_plan(
    entries: tuple[RockDescriptionEntry, ...],
    *,
    width_mm: float,
    height_mm: float,
    language: AppLanguage,
) -> RockAppendixPlan:
    if not isinstance(language, AppLanguage):
        raise ValueError("Unsupported appendix language")
    if any(not isfinite(value) or value <= 0 or value > 5000
           for value in (width_mm, height_mm)):
        raise ValueError("Invalid appendix media geometry")
    width, height = width_mm * _POINTS_PER_MM, height_mm * _POINTS_PER_MM
    title, cuttings_label, lithology_label, unit = {
        AppLanguage.RU: ("Полные описания пород (MD)", "Шлам", "Литология", "м"),
        AppLanguage.KK: ("Тау жыныстарының толық сипаттамасы (MD)", "Шлам", "Литология", "м"),
        AppLanguage.EN: ("Full rock descriptions (MD)", "Cuttings", "Lithology", "m"),
    }[language]
    # Resolve a common font stack once, using the actual content rather than
    # a default Latin font. Keep only the unique characters for font probing.
    characters = set(title + cuttings_label + lithology_label + unit + "0123456789–. |")
    for entry in entries:
        characters.update(entry.text)
        characters.update(entry.record_id)
    families = tuple(print_font(
        ROCK_DESCRIPTION_POINT_SIZE, text="".join(sorted(characters)),
    ).families())
    normal, bold = _font(families), _font(families, bold=True)
    pitch = float(ceil(max(QFontMetricsF(normal).height(), QFontMetricsF(bold).height()) + 3))
    body_width = width - 2 * _MARGIN
    capacity = int((height - 2 * _MARGIN - _TITLE_PITCH - _FOOTER_PITCH) // pitch)
    if body_width <= 0 or capacity < 2:
        raise ValueError("Appendix media leaves no room for readable text")
    if len(_wrap(title, body_width, bold)) != 1:
        raise ValueError("Appendix title does not fit the selected media")
    pages: list[RockAppendixPage] = []
    blocks: list[RockAppendixBlock] = []
    used = 0

    def finish_page() -> None:
        nonlocal used
        if blocks:
            pages.append(RockAppendixPage(tuple(blocks)))
            validate_print_page_count(len(pages))
            blocks.clear()
            used = 0

    for entry in entries:
        label = cuttings_label if entry.source == "cuttings" else lithology_label
        heading = (
            f"{entry.top_depth:.15g}–{entry.bottom_depth:.15g} {unit} | "
            f"{label} | {entry.record_id}"
        )
        heading_lines = _wrap(heading, body_width, bold)
        lines = _wrap(entry.text, body_width, normal)
        if len(heading_lines) + 1 > capacity:
            raise ValueError("Appendix record heading leaves no room for its description")
        offset = 0
        while offset < len(lines):
            separator = 1 if blocks else 0
            room = capacity - used - separator - len(heading_lines)
            if room <= 0:
                finish_page()
                continue
            selected = lines[offset:offset + room]
            blocks.append(RockAppendixBlock(entry, heading_lines, selected))
            used += separator + len(heading_lines) + len(selected)
            offset += len(selected)
            if offset < len(lines):
                finish_page()
    finish_page()
    return RockAppendixPlan(width, height, pitch, title, families, tuple(pages))


def _draw_line(painter: QPainter, text: str, font: QFont,
               x: float, y: float, width: float) -> None:
    # Keep source line terminators in the plan, not as extra rendered lines.
    text = text.removesuffix("\n")
    if not text:
        return
    layout = _text_layout(text, font, wrap=False)
    layout.beginLayout()
    try:
        line = layout.createLine()
        if not line.isValid():
            raise ValueError("Could not render an appendix line")
        line.setLineWidth(width)
        if line.naturalTextWidth() > width + 0.01:
            raise ValueError("Appendix line no longer fits its planned width")
        line.setPosition(QPointF(0, 0))
    finally:
        layout.endLayout()
    layout.draw(painter, QPointF(x, y))


def paint_rock_appendix_page(
    painter: QPainter,
    rect: QRectF,
    plan: RockAppendixPlan,
    page_index: int,
    *,
    footer: str,
) -> None:
    """Paint one planned full-text page using the same geometry in all outputs."""
    if not 0 <= page_index < len(plan.pages) or rect.width() <= 0 or rect.height() <= 0:
        raise ValueError("Invalid rock appendix page or target rectangle")
    scale = min(rect.width() / plan.width_pt, rect.height() / plan.height_pt)
    normal = _font(plan.font_families)
    bold = _font(plan.font_families, bold=True)
    width = plan.width_pt - 2 * _MARGIN
    painter.save()
    try:
        painter.fillRect(rect, Qt.GlobalColor.white)
        painter.setClipRect(rect)
        painter.translate(rect.left() + (rect.width() - plan.width_pt * scale) / 2,
                          rect.top() + (rect.height() - plan.height_pt * scale) / 2)
        painter.scale(scale, scale)
        painter.setPen(QColor("#202020"))
        _draw_line(painter, plan.title, bold, _MARGIN, _MARGIN, width)
        y = _MARGIN + _TITLE_PITCH
        for index, block in enumerate(plan.pages[page_index].blocks):
            if index:
                y += plan.line_pitch_pt
            for text, font in (
                *((line, bold) for line in block.heading_lines),
                *((line, normal) for line in block.text_lines),
            ):
                _draw_line(painter, text, font, _MARGIN, y, width)
                y += plan.line_pitch_pt
        if y > plan.height_pt - _MARGIN - _FOOTER_PITCH + 1e-6:
            raise ValueError("Appendix content exceeds the planned page")
        _draw_line(painter, footer, normal, _MARGIN,
                   plan.height_pt - _MARGIN - _FOOTER_PITCH + 3, width)
    finally:
        painter.restore()
