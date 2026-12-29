from __future__ import annotations

from dataclasses import dataclass
import re

from PySide6.QtCore import QRectF
from PySide6.QtGui import QFont, QImage, QTextDocument, QTextLength, QTextTable

from geoworkbench.printing.hydrocarbon_interpretation_pdf_canvas import PageCanvas
from geoworkbench.printing.report_visual_system import ReportVisualProfile, modern_oilfield_report_profile
from geoworkbench.printing.unicode_support import print_font
from geoworkbench.printing.report_rich_text_fonts import apply_explicit_rich_text_font_sizes


_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)
_TAG_PATTERN = re.compile(
    r"<!--.*?-->|<![^>]*>|<\s*(/?)\s*([A-Za-z0-9]+)\b[^>]*>",
    re.S,
)
_STYLE_PATTERN = re.compile(r"<style\b[^>]*>(.*?)</style>", re.I | re.S)
_BODY_PATTERN = re.compile(r"<body\b[^>]*>(.*?)</body>", re.I | re.S)
_ROW_PATTERN = re.compile(r"<tr\b[^>]*>.*?</tr>", re.I | re.S)
_THEAD_PATTERN = re.compile(r"<thead\b[^>]*>.*?</thead>", re.I | re.S)
_TBODY_PATTERN = re.compile(r"<tbody\b[^>]*>(.*?)</tbody>", re.I | re.S)
_COLGROUP_PATTERN = re.compile(r"<colgroup\b[^>]*>.*?</colgroup>", re.I | re.S)
_LIST_ITEM_PATTERN = re.compile(r"<li\b[^>]*>.*?</li>", re.I | re.S)


@dataclass(frozen=True, slots=True)
class _TableParts:
    opening: str
    colgroup: str
    thead: str
    rows: tuple[str, ...]


class _PointDocument(QTextDocument):
    """Keep rich-text measurement and drawing in physical page points.

    Qt otherwise resolves CSS point sizes against the screen's DPI (usually 96).
    Own the measurement device for the entire document/layout lifetime; the PDF
    painter's separate DPI transform already converts page points to device units.
    """

    def __init__(self) -> None:
        super().__init__()
        self._point_device = QImage(1, 1, QImage.Format.Format_ARGB32)
        dots_per_metre = round(72.0 / 0.0254)
        self._point_device.setDotsPerMeterX(dots_per_metre)
        self._point_device.setDotsPerMeterY(dots_per_metre)
        layout = self.documentLayout()
        if layout is None:
            raise RuntimeError("Не удалось рассчитать компоновку текста отчёта")
        layout.setPaintDevice(self._point_device)


def measure_report_html_height(
    html: str,
    width: float,
    *,
    visual: ReportVisualProfile,
) -> float:
    """Measure the printable phase key before allocating its chart area."""
    style = _document_style(html)
    blocks = _top_level_body_blocks(html)
    _, height = _html_document(
        style, "".join(blocks), width, visual=visual, table=True,
    )
    return height


def render_report_html(
    canvas: PageCanvas,
    html: str,
    *,
    leading_block_count: int = 2,
    after_leading_blocks: object | None = None,
    start_body_on_new_page: bool = True,
) -> None:
    """Render top-level report blocks with controlled table-row pagination."""

    style = _document_style(html)
    blocks = _top_level_body_blocks(html)
    split_index = min(max(0, leading_block_count), len(blocks))
    for block in blocks[:split_index]:
        _render_atomic_html(canvas, style, block)

    if callable(after_leading_blocks):
        after_leading_blocks()

    if split_index < len(blocks):
        if canvas.has_content and start_body_on_new_page:
            canvas.new_page()
        _render_html_blocks(canvas, style, blocks[split_index:])


def _render_html_blocks(
    canvas: PageCanvas,
    style: str,
    blocks: tuple[str, ...],
) -> None:
    index = 0
    while index < len(blocks):
        block = blocks[index]
        next_block = blocks[index + 1] if index + 1 < len(blocks) else ""
        while _is_heading(block) and _is_heading(next_block):
            block += next_block
            index += 1
            next_block = blocks[index + 1] if index + 1 < len(blocks) else ""
        following = blocks[index + 2] if index + 2 < len(blocks) else ""
        if (
            _is_heading(block)
            and re.match(r"\s*<p\b", next_block, re.I)
            and following.lstrip().lower().startswith("<table")
        ):
            _render_table(canvas, style, following, heading=block + next_block)
            index += 3
            continue
        if _is_heading(block) and next_block.lstrip().lower().startswith("<table"):
            _render_table(canvas, style, next_block, heading=block)
            index += 2
            continue
        if _is_heading(block) and _is_notice(next_block):
            _render_notice(canvas, style, next_block, heading=block)
            index += 2
            continue
        if block.lstrip().lower().startswith("<table"):
            _render_table(canvas, style, block)
        elif _is_notice(block):
            _render_notice(canvas, style, block)
        elif _is_heading(block) and next_block:
            _render_atomic_html(canvas, style, block + next_block)
            index += 1
        else:
            _render_atomic_html(canvas, style, block)
        index += 1


def _render_table(
    canvas: PageCanvas,
    style: str,
    table_html: str,
    *,
    heading: str = "",
) -> None:
    parts = _table_parts(table_html)
    if not parts.rows:
        _render_atomic_html(canvas, style, heading + table_html, table=True)
        return

    if "interval-measurements" in parts.opening:
        # Keep the interpretation and its component readings on one page whenever possible.
        document, height = _html_document(
            style, heading + _table_html(parts, parts.rows), canvas.content_rect.width(),
            visual=canvas.visual, table=True,
        )
        if height <= canvas.content_rect.height():
            if height > canvas.remaining_height and canvas.has_content:
                canvas.new_page()
            _draw_document(canvas, document, height)
            return
    row_index = 0
    first_chunk = True
    while row_index < len(parts.rows):
        prefix = heading if first_chunk else ""
        available = canvas.remaining_height
        if available < 80.0 and canvas.has_content:
            canvas.new_page()
            available = canvas.remaining_height
        best_end = row_index
        best_html = ""
        best_height = 0.0
        end = row_index + 1
        while end <= len(parts.rows):
            candidate = prefix + _table_html(parts, parts.rows[row_index:end])
            _document, height = _html_document(
                style,
                candidate,
                canvas.content_rect.width(),
                visual=canvas.visual,
                table=True,
            )
            if height <= available + 0.5:
                best_end = end
                best_html = candidate
                best_height = height
                end += 1
                continue
            break
        if best_end == row_index:
            if canvas.has_content:
                canvas.new_page()
                continue
            candidate = prefix + _table_html(parts, (parts.rows[row_index],))
            compact_document, compact_height = _html_document(
                style,
                candidate,
                canvas.content_rect.width(),
                visual=canvas.visual,
                table=True,
                compact_table=True,
            )
            if compact_height <= canvas.remaining_height + 0.5:
                _draw_document(canvas, compact_document, compact_height)
            else:
                _render_atomic_html(
                    canvas,
                    style,
                    candidate,
                    table=True,
                    allow_scale=True,
                    compact_table=True,
                )
            row_index += 1
            first_chunk = False
            continue
        _draw_html(canvas, style, best_html, best_height, table=True)
        row_index = best_end
        first_chunk = False
        if row_index < len(parts.rows):
            canvas.new_page()


def _render_notice(
    canvas: PageCanvas,
    style: str,
    notice_html: str,
    *,
    heading: str = "",
) -> None:
    items = tuple(_LIST_ITEM_PATTERN.findall(notice_html))
    if not items:
        _render_atomic_html(canvas, style, heading + notice_html)
        return
    open_match = re.match(r"\s*(<div\b[^>]*>)", notice_html, re.I | re.S)
    opening = open_match.group(1) if open_match else "<div class='notice'>"
    inner_heading = "".join(
        re.findall(r"<h2\b[^>]*>.*?</h2>", notice_html, re.I | re.S)
    )
    item_index = 0
    first_chunk = True
    while item_index < len(items):
        prefix = heading if first_chunk else ""
        available = canvas.remaining_height
        if available < 70.0 and canvas.has_content:
            canvas.new_page()
            available = canvas.remaining_height
        best_end = item_index
        best_html = ""
        best_height = 0.0
        end = item_index + 1
        while end <= len(items):
            candidate = (
                prefix
                + opening
                + inner_heading
                + "<ul>"
                + "".join(items[item_index:end])
                + "</ul></div>"
            )
            _document, height = _html_document(
                style,
                candidate,
                canvas.content_rect.width(),
                visual=canvas.visual,
            )
            if height <= available + 0.5:
                best_end = end
                best_html = candidate
                best_height = height
                end += 1
                continue
            break
        if best_end == item_index:
            if canvas.has_content:
                canvas.new_page()
                continue
            candidate = (
                prefix
                + opening
                + inner_heading
                + "<ul>"
                + items[item_index]
                + "</ul></div>"
            )
            _render_atomic_html(canvas, style, candidate, allow_scale=True)
            item_index += 1
            first_chunk = False
            continue
        _draw_html(canvas, style, best_html, best_height)
        item_index = best_end
        first_chunk = False
        if item_index < len(items):
            canvas.new_page()


def _render_atomic_html(
    canvas: PageCanvas,
    style: str,
    fragment: str,
    *,
    table: bool = False,
    allow_scale: bool = False,
    compact_table: bool = False,
) -> None:
    document, height = _html_document(
        style,
        fragment,
        canvas.content_rect.width(),
        visual=canvas.visual,
        table=table,
        compact_table=compact_table,
    )
    canvas.reserve(height)
    if height <= canvas.remaining_height + 0.5:
        _draw_document(canvas, document, height)
        return
    if canvas.has_content:
        canvas.new_page()
    if height <= canvas.remaining_height + 0.5:
        _draw_document(canvas, document, height)
        return

    # ``allow_scale`` is kept for compatibility with the row/list fallback
    # callers. Oversized fragments keep the physical A4 width; only an
    # exceptional oversized table row may use the compact table typography
    # selected above before it is vertically paginated.
    _ = allow_scale
    _draw_document_paginated(canvas, document, height)


def _draw_html(
    canvas: PageCanvas,
    style: str,
    fragment: str,
    height: float,
    *,
    table: bool = False,
) -> None:
    document, measured = _html_document(
        style,
        fragment,
        canvas.content_rect.width(),
        visual=canvas.visual,
        table=table,
    )
    _draw_document(canvas, document, max(height, measured))


def _draw_document(
    canvas: PageCanvas,
    document: QTextDocument,
    height: float,
) -> None:
    painter = canvas.painter
    painter.save()
    try:
        painter.translate(canvas.content_rect.left(), canvas.y)
        document.drawContents(
            painter,
            QRectF(
                0.0,
                0.0,
                canvas.content_rect.width(),
                height,
            ),
        )
    finally:
        painter.restore()
    canvas.advance(height)


def _draw_document_paginated(
    canvas: PageCanvas,
    document: QTextDocument,
    height: float,
) -> None:
    """Draw a tall document at full width without leaving tiny tail pages."""

    offset = 0.0
    epsilon = 0.5
    page_capacity = max(1.0, float(canvas.content_rect.height()))
    minimum_final_slice = min(
        page_capacity * 0.30,
        max(24.0, page_capacity * 0.20),
    )
    while offset < height - epsilon:
        if canvas.remaining_height <= epsilon:
            canvas.new_page()
            continue

        available = canvas.remaining_height
        remaining = height - offset
        slice_height = min(available, remaining)
        if remaining > available + epsilon:
            tail_height = remaining - available
            if 0.0 < tail_height < minimum_final_slice:
                borrow = min(
                    minimum_final_slice - tail_height,
                    available * 0.35,
                )
                slice_height = max(available * 0.55, available - borrow)

        painter = canvas.painter
        painter.save()
        try:
            painter.translate(
                canvas.content_rect.left(),
                canvas.y - offset,
            )
            document.drawContents(
                painter,
                QRectF(
                    0.0,
                    offset,
                    canvas.content_rect.width(),
                    slice_height,
                ),
            )
        finally:
            painter.restore()

        offset += slice_height
        canvas.advance(slice_height, spacing=0.0)
        if offset < height - epsilon:
            canvas.new_page()

    canvas.advance(0.0, spacing=5.0)


def _html_document(
    style: str,
    fragment: str,
    width: float,
    *,
    table: bool = False,
    compact_table: bool = False,
    visual: ReportVisualProfile | None = None,
) -> tuple[QTextDocument, float]:
    visual = visual or modern_oilfield_report_profile()
    typography, palette = visual.typography, visual.palette
    overrides = f"""
html, body {{ background: {palette.page}; color: {palette.text}; }}
body {{ margin: 0; font-size: {typography.body_pt:g}pt; }}
h1 {{ margin: 0 0 8px 0; font-size: {typography.title_pt:g}pt; }}
h2 {{ margin: 8px 0 5px 0; font-size: {typography.section_pt:g}pt; page-break-before: auto; break-before: auto; }}
.interval-details-heading {{ page-break-before: auto; break-before: auto; }}
.candidate-detail {{ page-break-inside: avoid; break-inside: avoid; }}
"""
    if table:
        table_font = "6.8pt" if compact_table else f"{typography.table_pt:g}pt"
        table_padding = "2px" if compact_table else "3px"
        overrides += f"""
table {{ font-size: {table_font}; border-collapse: collapse; }}
th, td {{ padding: {table_padding}; font-size: {table_font}; }}
tr {{ page-break-inside: avoid; break-inside: avoid; }}
"""
    html = (
        "<html><head><meta charset='utf-8'><style>"
        + style
        + "\n"
        + overrides
        + "</style></head><body>"
        + fragment
        + "</body></html>"
    )
    document = _PointDocument()
    document.setDocumentMargin(4.0 if table else 0.0)
    body_font = print_font(typography.body_pt, text=html)
    # Optional Latin ligatures can be encoded as compatibility characters by
    # Qt's PDF writer, breaking literal search and copy of operator labels.
    # Leave required shaping (including complex scripts) enabled.
    # Font features were added in Qt 6.7; retain rendering on older Qt.
    if hasattr(QFont, "Tag") and hasattr(body_font, "setFeature"):
        body_font.setFeature(QFont.Tag("liga"), 0)
    document.setDefaultFont(body_font)
    document.setTextWidth(width)
    document.setHtml(html)
    apply_explicit_rich_text_font_sizes(document)
    # Keep table strokes inside the document. FixedLength is expressed in Qt
    # layout pixels, not physical points: at 72 DPI it shrinks width to 75%.
    # Percentage width follows the available document width on every device.
    for frame in document.rootFrame().childFrames():
        if isinstance(frame, QTextTable):
            table_format = frame.format()
            table_format.setWidth(QTextLength(QTextLength.Type.PercentageLength, 100.0))
            frame.setFormat(table_format)
    layout = document.documentLayout()
    if layout is None:
        raise RuntimeError("Не удалось рассчитать компоновку текста отчёта")
    return document, float(layout.documentSize().height())


def _document_style(html: str) -> str:
    match = _STYLE_PATTERN.search(html)
    return match.group(1) if match else ""


def _top_level_body_blocks(html: str) -> tuple[str, ...]:
    match = _BODY_PATTERN.search(html)
    body = match.group(1) if match else html
    blocks: list[str] = []
    depth = 0
    start: int | None = None
    for tag in _TAG_PATTERN.finditer(body):
        token = tag.group(0)
        if token.startswith(("<!--", "<!")):
            continue
        closing = bool(tag.group(1))
        name = tag.group(2).casefold()
        self_closing = token.rstrip().endswith("/>") or name in _VOID_TAGS
        if not closing:
            if depth == 0:
                start = tag.start()
            if not self_closing:
                depth += 1
            elif depth == 0 and start is not None:
                blocks.append(body[start : tag.end()].strip())
                start = None
        else:
            depth = max(0, depth - 1)
            if depth == 0 and start is not None:
                blocks.append(body[start : tag.end()].strip())
                start = None
    return tuple(block for block in blocks if block)


def _table_parts(table_html: str) -> _TableParts:
    opening_match = re.match(r"\s*(<table\b[^>]*>)", table_html, re.I | re.S)
    opening = opening_match.group(1) if opening_match else "<table>"
    colgroup_match = _COLGROUP_PATTERN.search(table_html)
    thead_match = _THEAD_PATTERN.search(table_html)
    tbody_match = _TBODY_PATTERN.search(table_html)
    body = tbody_match.group(1) if tbody_match else table_html
    colgroup = colgroup_match.group(0) if colgroup_match else ""
    thead = thead_match.group(0) if thead_match else ""
    # QTextDocument does not apply HTML colgroup widths. Its supported width
    # attribute on header cells preserves the same column layout on every page.
    widths = re.findall(r"\bwidth\s*:\s*(\d+(?:\.\d+)?%)", colgroup, re.I)
    headers = tuple(re.finditer(r"<th\b[^>]*>", thead, re.I))
    if widths and len(widths) == len(headers):
        width_index = 0

        def with_width(match: re.Match[str]) -> str:
            nonlocal width_index
            width = widths[width_index]
            width_index += 1
            tag = match.group(0)
            if re.search(r"\bwidth\s*=", tag, re.I):
                return tag
            return tag[:-1] + f' width="{width}">'

        thead = re.sub(r"<th\b[^>]*>", with_width, thead, flags=re.I)
    return _TableParts(
        opening,
        colgroup,
        thead,
        tuple(_ROW_PATTERN.findall(body)),
    )


def _table_html(parts: _TableParts, rows: tuple[str, ...]) -> str:
    return (
        parts.opening
        + parts.colgroup
        + parts.thead
        + "<tbody>"
        + "".join(rows)
        + "</tbody></table>"
    )


def _is_heading(block: str) -> bool:
    # OPUS uses styled divs for interval headings. Keep them with their basis
    # just like semantic headings, otherwise a title can end the previous page.
    return bool(
        re.match(r"\s*<h[1-6]\b", block, re.I)
        or re.match(
            r"\s*<div\b[^>]*class=[\"'][^\"']*\bcandidate-detail-heading\b",
            block,
            re.I,
        )
    )


def _is_notice(block: str) -> bool:
    return bool(
        re.match(
            r"\s*<div\b[^>]*class=[\"'][^\"']*notice",
            block,
            re.I,
        )
    )


__all__ = ["render_report_html", "measure_report_html_height"]
