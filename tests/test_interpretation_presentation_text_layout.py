from __future__ import annotations

import pytest

from PySide6.QtGui import QFont, QImage

from geoworkbench.printing.interpretation_presentation_text_layout import (
    MAX_PRESENTATION_TEXT_CHARS,
    paginate_presentation_text,
)


def _device():
    image = QImage(1, 1, QImage.Format.Format_RGB32)
    font = QFont("DejaVu Sans")
    font.setPixelSize(16)
    return font, image


def _source(pages):
    return "".join(line.text + line.break_after for page in pages for line in page.lines)


@pytest.mark.parametrize("text", [
    "Известняк плотный, микротрещины залечены кальцитом.  " * 16,
    "Әктас тығыз, ұсақ жарықтар кальцитпен толтырылған.  " * 16,
    "Dense limestone, calcite-healed microfractures.  " * 16,
    "  A😀Б e\u0301  \r\n\r\n  Қабат\u2028Depth\u2029\n",
    "ОченьДлинныйИдентификаторБезПробелов1234567890" * 8,
])
def test_multilingual_continuations_preserve_exact_text(qapp, text):
    font, image = _device()
    result = paginate_presentation_text(
        text, font, image, width=130, first_page_height=70, continuation_height=100,
    )
    assert _source(result) == text
    assert len(result) > 1
    for index, page in enumerate(result):
        assert page.lines
        assert page.used_height == sum(line.height for line in page.lines)
        assert page.used_height <= (70 if index == 0 else 100)
        assert all(line.natural_width <= 130 and line.height > 0 for line in page.lines)
    assert result == paginate_presentation_text(
        text, font, image, width=130, first_page_height=70, continuation_height=100,
    )


def test_empty_and_explicit_blank_paragraphs(qapp):
    font, image = _device()
    def plan(text):
        return paginate_presentation_text(
            text, font, image, width=180, first_page_height=100, continuation_height=100,
        )

    assert plan("") == ()
    result = plan("\r\n\n")
    assert _source(result) == "\r\n\n"
    assert sum(len(page.lines) for page in result) == 3
    assert all(line.text == "" and line.height > 0 for page in result for line in page.lines)


def test_exact_glyph_capacity_and_no_silent_shrink(qapp):
    font, image = _device()
    kwargs = dict(width=200, first_page_height=100, continuation_height=100)
    result = paginate_presentation_text("One\nTwo", font, image, **kwargs)
    pitch = result[0].lines[0].height
    exact = paginate_presentation_text(
        "One\nTwo", font, image, width=200, first_page_height=pitch,
        continuation_height=pitch,
    )
    assert len(exact) == 2
    assert all(page.used_height == pitch for page in exact)
    with pytest.raises(ValueError, match="cannot fit"):
        paginate_presentation_text("One", font, image, width=200,
                                   first_page_height=pitch - 0.1, continuation_height=pitch)
    with pytest.raises(ValueError, match="cannot fit"):
        paginate_presentation_text("One\nTwo", font, image, width=200,
                                   first_page_height=pitch, continuation_height=pitch - 0.1)
    with pytest.raises(ValueError, match="without loss"):
        paginate_presentation_text("W", font, image, width=1,
                                   first_page_height=100, continuation_height=100)


@pytest.mark.parametrize("changes", [
    {"width": float("nan")}, {"width": 0}, {"first_page_height": -1},
    {"continuation_height": float("inf")}, {"max_pages": 0}, {"max_pages": True},
    {"max_pages": 1001},
])
def test_bad_geometry_or_page_limit_rejected(qapp, changes):
    font, image = _device()
    kwargs = dict(width=180, first_page_height=100, continuation_height=100)
    kwargs.update(changes)
    with pytest.raises(ValueError):
        paginate_presentation_text("Text", font, image, **kwargs)


def test_page_and_character_limits_reject_instead_of_truncating(qapp):
    font, image = _device()
    kwargs = dict(width=160, first_page_height=50, continuation_height=50)
    with pytest.raises(ValueError, match="page limit"):
        paginate_presentation_text("Text\n" * 20, font, image, max_pages=1, **kwargs)
    with pytest.raises(ValueError, match="character limit"):
        paginate_presentation_text("x" * (MAX_PRESENTATION_TEXT_CHARS + 1), font, image, **kwargs)


@pytest.mark.parametrize("text", [
    "Плотный известняк. Трещины залечены кальцитом. " * 6,
    "Ұсақ жарықтар кальцитпен толтырылған. " * 6,
    "Dense limestone with mineral-filled fractures. " * 6,
])
def test_measured_pages_can_be_drawn_in_fixed_font_without_clipping(qapp, text):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QFontMetricsF, QPainter

    font, _ = _device()
    width, height, margin = 180, 100, 8
    canvas = QImage(width + 2 * margin, height + 2 * margin, QImage.Format.Format_RGB32)
    pages = paginate_presentation_text(
        text, font, canvas, width=width, first_page_height=height, continuation_height=height,
    )
    assert len(pages) > 1
    for page in pages:
        canvas.fill(QColor("white"))
        metrics = QFontMetricsF(font, canvas)
        painter = QPainter(canvas)
        painter.setFont(font)
        painter.setPen(QColor("black"))
        top = margin
        for line in page.lines:
            # Draw without a clip rectangle; an overflowing line would be
            # visible in the outer margin, not silently clipped by QPainter.
            painter.drawText(QPointF(margin, top + metrics.ascent()), line.text)
            top += line.height
        painter.end()
        dark_pixels = [
            (x, y) for y in range(canvas.height()) for x in range(canvas.width())
            if canvas.pixelColor(x, y) != QColor("white")
        ]
        assert dark_pixels
        # Small bearing/antialiasing tolerance, well inside the allocated margin.
        assert all(margin - 2 <= x <= margin + width + 2 for x, _ in dark_pixels)
        assert all(margin - 2 <= y < margin + height for _, y in dark_pixels)
