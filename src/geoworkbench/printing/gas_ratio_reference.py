from __future__ import annotations

import base64
from collections.abc import Sequence
from math import ceil

import numpy as np
from numpy.typing import NDArray
from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QPainter, QPainterPath, QPen, QPolygonF

from geoworkbench.domain.models import CurveData, CurveMetadata, Dataset
from geoworkbench.services.hydrocarbon_interpretation import HydrocarbonCandidateInterval
from geoworkbench.printing.hydrocarbon_fluid_markers import (
    draw_fluid_marker, fluid_marker_at_depth,
)
from geoworkbench.printing.report_painter_fonts import point_coordinate_font
from geoworkbench.printing.pixler_profile_annotations import (
    pixler_profile_caption, pixler_profile_trend, pixler_visual_tendency,
)
from geoworkbench.printing.report_visual_system import modern_oilfield_report_profile
from geoworkbench.services.gas_curve_presentation import GasRatioScale, gas_ratio_scale
from geoworkbench.services.localization import AppLanguage

_ALIASES = {
    "WH": {"WH", "WETNESS"},
    "BH": {"BH", "BALANCE"},
    "CH": {"CH", "CHARACTER"},
    **{f"C1_C{i}": {f"C1_C{i}", f"PIXLER_C1_C{i}"} for i in range(2, 6)},
}
RATIO_REFERENCE_WIDTH = 1000.0
RATIO_REFERENCE_HEIGHT = 840.0

_DEPTH_COLORS = ("#2563eb", "#16a34a", "#ea580c", "#db2777", "#9333ea", "#0891b2")


def ratio_identifier(curve: CurveData) -> str:
    tokens = {
        str(value or "").strip().upper()
        for value in (
            curve.metadata.original_mnemonic,
            curve.metadata.canonical_mnemonic,
        )
    }
    return next((name for name, aliases in _ALIASES.items() if tokens & aliases), "")


def ratio_minor_ticks(scale: GasRatioScale) -> tuple[float, ...]:
    """Mark subdivisions at their actual positions, including log decades."""
    if not scale.logarithmic:
        return tuple(i / 10 for i in range(1, 10) if i != 5)
    lo, hi = np.log10(scale.minimum), np.log10(scale.maximum)
    if hi - lo > 6:
        return ()
    return tuple(
        float((power + np.log10(value) - lo) / (hi - lo))
        for power in range(int(np.floor(lo)), int(np.ceil(hi)))
        for value in (2, 5) if lo < power + np.log10(value) < hi
    )


def ratio_columns(
    painter: QPainter, rect: QRectF, count: int, *, gap: float, paper: QColor,
) -> tuple[QRectF, ...]:
    """Separate columns across the plot, including highlighted interval bands."""
    if count < 1:
        return ()
    gutter = min(gap, rect.width() * 0.13 / count)
    width = (rect.width() - (count - 1) * gutter) / count
    columns = tuple(
        QRectF(rect.left() + i * (width + gutter), rect.top(), width, rect.height())
        for i in range(count)
    )
    # Anchor the last edge to avoid accumulating fractional-width rounding.
    columns[-1].setRight(rect.right())
    for column in columns[:-1]:
        painter.fillRect(QRectF(column.right(), rect.top(), gutter, rect.height()), paper)
    return columns


def paint_ratio_column_header(
    painter: QPainter, lane: QRectF, height: float, color: QColor,
) -> None:
    """Group each mnemonic and its ticks with a tint and a matching top rule."""
    header = QRectF(lane.left(), lane.top() - height, lane.width(), height)
    tint = QColor(color)
    tint.setAlpha(22)
    painter.fillRect(header, tint)
    painter.fillRect(QRectF(header.left(), header.top(), header.width(), height * 0.045), color)


def ratio_source_label(curve: CurveData, selected_curves: Sequence[CurveData]) -> str | None:
    """Identify a selected source when the same canonical ratio occurs twice."""
    key = ratio_identifier(curve)
    if not key:
        return None
    aliases = tuple(
        other for other in selected_curves
        if ratio_identifier(other) == key and other.metadata.curve_id != curve.metadata.curve_id
    )
    if not aliases:
        return None
    names = tuple(item.metadata.original_mnemonic.strip().casefold() for item in (curve, *aliases))
    # Choose one naming convention for the whole duplicate group; mixing IDs and
    # mnemonics can create a new collision with a third source's name.
    if not all(names) or len(set(names)) != len(names):
        return curve.metadata.curve_id
    return curve.metadata.original_mnemonic


def ratio_lane_label(curve: CurveData, selected_curves: Sequence[CurveData] = ()) -> str:
    key = ratio_identifier(curve)
    label = {"WH": "Wh, %", "BH": "Bh", "CH": "Ch"}.get(
        key, (key or curve.metadata.original_mnemonic).replace("_", "/")
    )
    source = ratio_source_label(curve, selected_curves)
    return f"{label} · {source}" if source is not None else label


def _lane_scale(curve: CurveData, name: str, mode: str) -> GasRatioScale:
    if name != "CH" and mode != "auto":
        return GasRatioScale(0.01, 1000.0, True) if mode == "wide" else GasRatioScale(0.1, 100.0, True)
    values = curve.values[np.isfinite(curve.values) & (curve.values >= 0)]
    if name == "CH":
        return GasRatioScale(0.0, max(5.0, float(np.ceil(values.max()))) if values.size else 5.0)
    # Wh and Bh use logarithmic tracks. A zero must not change the axis type.
    values = values[values > 0]
    if not values.size:
        return GasRatioScale(0.1, 100.0, True)
    low, high = float(values.min()), float(values.max())
    left, right = int(np.floor(np.log10(low))), int(np.ceil(np.log10(high)))
    return GasRatioScale(10.0 ** min(307, max(-323, left)), 10.0 ** min(308, max(left + 1, right)), True)


def ratio_reference_tracks(
    curves: Sequence[CurveData], mode: str = "auto",
) -> tuple[tuple[CurveData, GasRatioScale, int], ...]:
    """Keep independent lanes even where the reference ranges coincide."""
    recognized = [(curve, ratio_identifier(curve)) for curve in curves]
    haworth = [(curve, name) for curve, name in recognized if name in {"WH", "BH", "CH"}]
    if haworth:
        groups = {"WH": 0, "BH": 1, "CH": 2}
        used = sorted({groups[name] for _, name in haworth})
        return tuple(
            (
                curve,
                _lane_scale(curve, name, mode),
                used.index(groups[name]),
            )
            for curve, name in haworth
        )
    # A dataset containing only Pixler ratios still retains a depth display.
    return tuple(
        (curve, scale, index)
        for index, curve in enumerate(curves)
        if (
            scale := gas_ratio_scale(
                (curve.metadata.original_mnemonic, curve.metadata.canonical_mnemonic)
            )
        )
        is not None
    )



def ratio_plot_tracks(
    curves: Sequence[CurveData], mode: str = "auto",
) -> tuple[tuple[CurveData, GasRatioScale, int], ...]:
    """Draw every selected, recognized depth ratio, not only the reference trio.

    The reference method summary is separate and uses calculated interval values.
    A mixed depth-panel selection must not silently discard a selected Pixler ratio.
    Each appended curve has a dedicated lane and the existing factual ratio scale.
    """
    # The reference summary can group the same named method. A depth plot
    # must instead use one lane per selected source: two aliases may have
    # different auto scales and cannot share a labelled transform.
    tracks = [
        (curve, scale, index)
        for index, (curve, scale, _) in enumerate(
            sorted(ratio_reference_tracks(curves, mode), key=lambda item: item[2])
        )
    ]
    shown = {id(curve) for curve, _, _ in tracks}
    lane = max((group for _, _, group in tracks), default=-1) + 1
    for curve in curves:
        if id(curve) in shown:
            continue
        scale = gas_ratio_scale((curve.metadata.original_mnemonic, curve.metadata.canonical_mnemonic))
        if scale is not None:
            tracks.append((curve, scale, lane))
            shown.add(id(curve))
            lane += 1
    return tuple(tracks)


def ratio_reference_color(curve: CurveData) -> QColor:
    return QColor(
        {
            "WH": "#ef4444", "BH": "#1d4ed8", "CH": "#15803d",
            "C1_C2": "#7c3aed", "C1_C3": "#ea580c", "C1_C4": "#0891b2", "C1_C5": "#854d0e",
        }.get(ratio_identifier(curve), "#7c3aed")
    )


def interval_ratio_dataset(
    dataset: Dataset, candidates: Sequence[HydrocarbonCandidateInterval],
) -> Dataset:
    """One row per calculated interval. Never pair independent sample statistics."""
    depth = dataset.depth[np.isfinite(dataset.depth)]
    lo, hi = (depth.min(), depth.max()) if depth.size else (np.inf, -np.inf)
    rows = []
    for candidate in candidates:
        midpoint = (candidate.top_depth + candidate.bottom_depth) / 2
        if not lo <= midpoint <= hi:
            continue
        pixler = candidate.pixler_assessment
        rows.append((midpoint, candidate.interval_wetness, candidate.interval_balance,
                     candidate.interval_character, pixler.c1_c2 if pixler else None,
                     pixler.c1_c3 if pixler else None, pixler.c1_c4 if pixler else None,
                     pixler.c1_c5 if pixler else None))
    matrix = np.asarray(rows, dtype=np.float64).reshape(-1, 8)
    result = Dataset(dataset.dataset_id, dataset.name, dataset.kind, dataset.depth_domain,
                     matrix[:, 0])
    result.active_index.unit = dataset.active_index.unit
    for column, name in enumerate(("WH", "BH", "CH", "C1_C2", "C1_C3", "C1_C4", "C1_C5"), 1):
        if np.any(np.isfinite(matrix[:, column])):
            result.curves[name] = CurveData(
                CurveMetadata(name, name, name, "%" if name == "WH" else None,
                              None, dataset.dataset_id, provenance="interval"),
                matrix[:, column],
            )
    return result


def reference_pairs(
    dataset: Dataset, name: str
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    """Pair values by source row; never join independently sampled arrays."""
    ratio = next(
        (curve for curve in dataset.curves.values() if ratio_identifier(curve) == name), None
    )
    methane = dataset.curve_by_mnemonic("C1")
    wetness = next(
        (curve for curve in dataset.curves.values() if ratio_identifier(curve) == "WH"), None
    )
    if ratio is None:
        return np.array([]), np.array([]), np.array([])
    if wetness is not None:
        # Wh = 100 * heavy / sumHC, hence C1/sumHC = 1 - Wh/100.
        fraction = 1.0 - np.asarray(wetness.values, dtype=float) / 100.0
    elif methane is not None:
        components = [methane, dataset.curve_by_mnemonic("C2"), dataset.curve_by_mnemonic("C3")]
        for number in (4, 5):
            iso, normal = (dataset.curve_by_mnemonic(f"{prefix}C{number}") for prefix in ("I", "N"))
            components.extend(
                [iso, normal]
                if iso is not None and normal is not None
                else [dataset.curve_by_mnemonic(f"C{number}")]
            )
        if any(component is None for component in components):
            return np.array([]), np.array([]), np.array([])
        total = np.sum(
            [component.values for component in components if component is not None], axis=0
        )
        fraction = np.divide(
            methane.values, total, out=np.full(total.shape, np.nan), where=total > 0
        )
    else:
        return np.array([]), np.array([]), np.array([])
    values, depth = np.asarray(ratio.values, dtype=float), np.asarray(dataset.depth, dtype=float)
    if values.shape != depth.shape or fraction.shape != depth.shape:
        return np.array([]), np.array([]), np.array([])
    valid = np.isfinite(values) & np.isfinite(fraction) & np.isfinite(depth)
    valid &= (fraction >= 0) & (fraction <= 1) & (values >= 0)
    return values[valid], fraction[valid], depth[valid]


def has_ratio_reference_summary(dataset: Dataset) -> bool:
    if any(reference_pairs(dataset, name)[0].size for name in ("BH", "CH")):
        return True
    ratios = {ratio_identifier(curve): curve for curve in dataset.curves.values()}
    keys = [f"C1_C{i}" for i in range(2, 6)]
    if not all(key in ratios for key in keys):
        return False
    matrix = np.column_stack([ratios[key].values for key in keys])
    return bool(np.any(np.all(np.isfinite(matrix) & (matrix > 0), axis=1)))


def _depth_pen(index: int, width: float) -> QPen:
    styles = (Qt.PenStyle.SolidLine, Qt.PenStyle.DashLine, Qt.PenStyle.DotLine,
              Qt.PenStyle.DashDotLine, Qt.PenStyle.DashDotDotLine, Qt.PenStyle.CustomDashLine)
    pen = QPen(QColor(_DEPTH_COLORS[index]), width, styles[index])
    if index == 5:
        pen.setDashPattern([6, 2, 1, 2, 1, 2, 1, 2])
    return pen


def _depth_marker(painter: QPainter, center: QPointF, index: int, radius: float = 2.0) -> None:
    path = QPainterPath()
    if index == 0:
        path.addEllipse(center, radius, radius)
    else:
        vertices = {
            1: ((-1, -1), (1, -1), (1, 1), (-1, 1)),
            2: ((0, -1), (1, 0), (0, 1), (-1, 0)),
            3: ((0, -1), (1, 1), (-1, 1)),
            4: ((-1, -1), (1, -1), (0, 1)),
            5: ((-1, 0), (-0.5, -1), (0.5, -1), (1, 0), (0.5, 1), (-0.5, 1)),
        }[index]
        path.addPolygon(QPolygonF([QPointF(center.x() + x * radius, center.y() + y * radius) for x, y in vertices]))
        path.closeSubpath()
    painter.save()
    try:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(_DEPTH_COLORS[index]))
        painter.drawPath(path)
    finally:
        painter.restore()


def _text(painter: QPainter, rect: QRectF, text: str, size: float | None = None,
          *, color: str | None = None) -> None:
    visual = modern_oilfield_report_profile()
    painter.setPen(QColor(color or visual.palette.text))
    fitted_size = visual.typography.body_pt if size is None else size
    # Ratio plots use a virtual 1000-unit canvas so a portrait PDF scales its
    # labels to half-size. Font sizes must remain readable in *physical* points
    # after that fit. Account for the printer's independent DPI transform.
    device = painter.device()
    printer_scale = max(1.0, float(device.logicalDpiX())) / 72.0
    canvas_scale = abs(painter.worldTransform().m11()) / printer_scale
    fitted_size = max(fitted_size, 7.2 / max(canvas_scale, 0.01))
    font = point_coordinate_font(fitted_size, text=text, paint_device=device)
    # Fit in virtual layout coordinates; the font adapter handles print DPI.
    for _ in range(8):
        metrics = QFontMetricsF(font, device)
        factor = min(rect.width() / max(1.0, metrics.horizontalAdvance(text)), rect.height() / max(1.0, metrics.height()))
        if factor >= 1.0 or fitted_size <= 1.0:
            break
        fitted_size = max(1.0, fitted_size * factor * 0.98)
        font = point_coordinate_font(fitted_size, text=text, paint_device=device)
    painter.setFont(font)
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)


def _compact_tick(value: float) -> str:
    """Avoid 3.61-pt scientific notation in narrow ratio-axis tick slots."""
    if abs(value) >= 1_000:
        return f"{value / 1_000:.2g}k"
    if abs(value) >= 100:
        return f"{value:.0f}"
    return f"{value:.2g}"


def _scatter_axis(values: NDArray[np.float64]) -> tuple[float, bool]:
    """Choose an explicitly labelled log1p axis when outliers compress the cloud."""
    if not values.size:
        return 1.0, False
    peak = float(np.max(values))
    maximum = max(1.0, peak * 1.05 if peak <= np.finfo(float).max / 1.05 else peak)
    typical = max(1.0, float(np.quantile(values, 0.95)))
    return maximum, maximum / typical > 20.0


def _scatter_fraction(values: NDArray[np.float64], maximum: float, logarithmic: bool) -> NDArray[np.float64]:
    if logarithmic:
        return np.log1p(values) / np.log1p(maximum)
    return values / maximum


def _paired_x_tick_rect(plot: QRectF, tick: int) -> QRectF:
    """Keep the first X tick clear of the Y=0 label at both plot origins."""
    x = plot.left() + tick / 5 * plot.width()
    if tick == 0:
        # Keep zero centred on its gridline without touching the Y-axis label.
        return QRectF(x - 6.0, plot.bottom() + 1.0, 12.0, 21.0)
    return QRectF(x - 23.0, plot.bottom() + 1.0, 46.0, 21.0)


def _pixler_log_tick_powers(minimum: float, maximum: float, plot_height: float) -> tuple[int, ...]:
    """Bound label density: neighbouring 24-unit tick boxes never intersect."""
    start, end = int(minimum), int(maximum)
    if end <= start or plot_height < 24.0:
        return (start,)
    label_slots = max(2, int(plot_height // 32.0) + 1)
    span = end - start
    # Check spacing after choosing integer powers, not before rounding.
    spacing_step = ceil(24.0 * span / plot_height)
    budget_step = ceil(span / (label_slots - 1))
    step = max(1, spacing_step, budget_step)
    powers = list(range(start, end, step))
    if len(powers) > 1 and end - powers[-1] < step:
        powers.pop()
    powers.append(end)
    return tuple(powers)


def _axes(painter: QPainter, rect: QRectF) -> None:
    palette = modern_oilfield_report_profile().palette
    painter.setPen(QPen(QColor(palette.border), 0.6))
    for index in range(6):
        fraction = index / 5
        painter.drawLine(
            QLineF(
                rect.left() + fraction * rect.width(),
                rect.top(),
                rect.left() + fraction * rect.width(),
                rect.bottom(),
            )
        )
        painter.drawLine(
            QLineF(
                rect.left(),
                rect.top() + fraction * rect.height(),
                rect.right(),
                rect.top() + fraction * rect.height(),
            )
        )
    painter.setPen(QPen(QColor(palette.border_strong), 1))
    painter.drawRect(rect)


def paint_ratio_reference_summary(
    painter: QPainter,
    target: QRectF,
    dataset: Dataset,
    language: AppLanguage,
    *,
    candidates: Sequence[HydrocarbonCandidateInterval] = (),
) -> bool:
    ratios = {
        ratio_identifier(curve): curve
        for curve in dataset.curves.values()
        if ratio_identifier(curve)
    }
    if not ratios or not has_ratio_reference_summary(dataset):
        return False
    painter.save()
    try:
        scale = min(target.width() / RATIO_REFERENCE_WIDTH, target.height() / RATIO_REFERENCE_HEIGHT)
        painter.translate(target.left() + (target.width() - RATIO_REFERENCE_WIDTH * scale) / 2.0,
                          target.top())
        painter.scale(scale, scale)
        visual = modern_oilfield_report_profile()
        palette, typography = visual.palette, visual.typography
        painter.fillRect(QRectF(0, 0, RATIO_REFERENCE_WIDTH, RATIO_REFERENCE_HEIGHT), QColor(palette.page))
        title = {
            AppLanguage.RU: "Газовые отношения: корреляция и профиль Пикслера",
            AppLanguage.KK: "Газ қатынастары: корреляция және Pixler профилі",
            AppLanguage.EN: "Gas ratios: correlation and Pixler profile",
        }[language]
        _text(painter, QRectF(0, 0, 1000, 35), title, typography.title_pt)
        depth_unit = dataset.active_index.unit or ""
        all_depth = np.asarray(dataset.depth, dtype=float)
        finite_depth = all_depth[np.isfinite(all_depth)]
        low_depth = float(finite_depth.min()) if finite_depth.size else 0.0
        high_depth = float(finite_depth.max()) if finite_depth.size else 1.0
        for index, name in enumerate(("BH", "CH")):
            plot = QRectF(65 + index * 490, 80, 395, 205)
            _axes(painter, plot)
            x, y, depth = reference_pairs(dataset, name)
            maximum, logarithmic = _scatter_axis(x)
            if not x.size:
                _text(
                    painter,
                    plot,
                    {
                        AppLanguage.RU: "Нет парных измерений",
                        AppLanguage.KK: "Жұп өлшемдер жоқ",
                        AppLanguage.EN: "Paired observations unavailable",
                    }[language],
                )
            _text(
                painter,
                QRectF(plot.left(), 309, plot.width(), 21),
                {"BH": "Bh = (C1 + C2) / (C3 + C4 + C5)", "CH": "Ch = (C4 + C5) / C3"}[name],
            )
            _text(painter, QRectF(plot.left(), 46, 145, 28), "C1 / ΣHC")
            # Pick actual observations, one per symbol-sized cell in screen coordinates.
            cells = np.column_stack((_scatter_fraction(x, maximum, logarithmic) * plot.width(),
                                     y * plot.height()))
            selection = np.sort(np.unique(np.floor(cells / 6), axis=0, return_index=True)[1])
            shown = selection.size
            summary = {
                AppLanguage.RU: f"Точек {shown}/{x.size} · медиана X: {_compact_tick(float(np.median(x)))}" if x.size else "Точек 0",
                AppLanguage.KK: f"Нүктелер {shown}/{x.size} · X медианасы: {_compact_tick(float(np.median(x)))}" if x.size else "Нүктелер 0",
                AppLanguage.EN: f"Points {shown}/{x.size} · median X: {_compact_tick(float(np.median(x)))}" if x.size else "Points 0",
            }[language]
            _text(painter, QRectF(plot.left() + 148, 40, plot.width() - 148, 18), summary, typography.caption_pt)
            scale_label = {
                AppLanguage.RU: "X: log(1+x)" if logarithmic else "X: линейная шкала",
                AppLanguage.KK: "X: log(1+x)" if logarithmic else "X: сызықтық шкала",
                AppLanguage.EN: "X: log(1+x)" if logarithmic else "X: linear scale",
            }[language]
            _text(painter, QRectF(plot.left() + 148, 59, plot.width() - 148, 18), scale_label, typography.caption_pt)
            for tick in range(6):
                tick_value = np.expm1(np.log1p(maximum) * tick / 5) if logarithmic else maximum * tick / 5
                _text(
                    painter,
                    _paired_x_tick_rect(plot, tick),
                    _compact_tick(float(tick_value)),
                    typography.caption_pt,
                )
                _text(
                    painter,
                    QRectF(plot.left() - 43, plot.bottom() - tick / 5 * plot.height() - 12, 37, 24),
                    f"{tick / 5:.1f}",
                    typography.caption_pt,
                )
            x_positions = _scatter_fraction(x[selection], maximum, logarithmic)
            painter.save()
            painter.setClipRect(plot)
            painter.setPen(Qt.PenStyle.NoPen)
            for position, row in zip(x_positions, selection, strict=True):
                bin_index = min(
                    5, int((depth[row] - low_depth) / max(1e-9, high_depth - low_depth) * 6)
                )
                _depth_marker(
                    painter,
                    QPointF(
                        plot.left() + position * plot.width(),
                        plot.bottom() - y[row] * plot.height(),
                    ),
                    max(0, bin_index),
                )
            painter.restore()
        bin_width = abs(high_depth - low_depth) / 6.0
        depth_decimals = 0 if bin_width >= 1.0 else min(
            6, max(1, int(np.ceil(-np.log10(max(bin_width, 1e-6)))) + 1),
        )
        for index in range(len(_DEPTH_COLORS)):
            start = low_depth + (high_depth - low_depth) * index / 6
            end = low_depth + (high_depth - low_depth) * (index + 1) / 6
            painter.setPen(_depth_pen(index, 1.5))
            painter.drawLine(QLineF(65 + index * 150, 346, 100 + index * 150, 346))
            _depth_marker(painter, QPointF(82.5 + index * 150, 346), index, 3)
            _text(painter, QRectF(101 + index * 150, 335, 113, 24), f"{start:.{depth_decimals}f}–{end:.{depth_decimals}f} {depth_unit}", typography.caption_pt)
        plot = QRectF(65, 385, 610, 295)
        _axes(painter, plot)
        _text(painter, QRectF(65, 362, 920, 20), {AppLanguage.RU: "Pixler · предварительная фазовая интерпретация C1/C2 – C1/C5",
                  AppLanguage.KK: "Pixler · C1/C2 – C1/C5 алдын ала фазалық түсіндіру",
                  AppLanguage.EN: "Pixler · preliminary phase interpretation C1/C2 – C1/C5"}[language], typography.section_pt)
        keys = [f"C1_C{i}" for i in range(2, 6)]
        if all(key in ratios for key in keys):
            matrix = np.column_stack([ratios[key].values for key in keys])
            valid = np.flatnonzero(
                np.all(np.isfinite(matrix) & (matrix > 0), axis=1) & np.isfinite(all_depth)
            )
            valid = valid[np.argsort(all_depth[valid], kind="stable")]
            distinct = valid[np.sort(np.unique(matrix[valid], axis=0, return_index=True)[1])]
            selected = (
                distinct[np.linspace(0, distinct.size - 1, min(6, distinct.size), dtype=int)]
                if valid.size
                else np.array([], dtype=int)
            )
            maximum = (
                max(3.0, float(np.ceil(np.log10(np.max(matrix[valid]))))) if valid.size else 3.0
            )
            minimum = (
                min(0.0, float(np.floor(np.log10(np.min(matrix[valid]))))) if valid.size else 0.0
            )
            # These decade bands orient the logarithmic scale only. They are not
            # universal phase boundaries; phase labels use interval evidence.
            for lower, upper, shade in (
                (minimum, min(1.0, maximum), "#e7f6ea"),
                (max(1.0, minimum), min(2.0, maximum), "#e8f1ff"),
                (max(2.0, minimum), maximum, "#fff0ed"),
            ):
                if upper <= lower:
                    continue
                top = plot.bottom() - (upper - minimum) / (maximum - minimum) * plot.height()
                bottom = plot.bottom() - (lower - minimum) / (maximum - minimum) * plot.height()
                painter.fillRect(QRectF(plot.left(), top, plot.width(), bottom - top), QColor(shade))
            for power in _pixler_log_tick_powers(minimum, maximum, plot.height()):
                tick_y = plot.bottom() - (power - minimum) / (maximum - minimum) * plot.height()
                painter.setPen(QPen(QColor(palette.border), 0.7))
                painter.drawLine(QLineF(plot.left(), tick_y, plot.right(), tick_y))
                _text(painter, QRectF(12, tick_y - 12, 45, 24), f"{10.0**power:g}", typography.caption_pt)
            guide_labels = {
                AppLanguage.RU: (
                    ("Газовая перспектива*",),
                    ("Газоконденсатная /", "переходная", "тенденция*"),
                    ("Жидкая УВ /", "нефтяная перспектива*"),
                    ("Рост C1/C3–C1/C5 →", "более газовая, «сухая» тенденция"),
                    ("Снижение C1/C3–C1/C5 →", "более жидкая УВ-тенденция"),
                ),
                AppLanguage.KK: (
                    ("Газ перспективасы*",),
                    ("Газ-конденсат /", "өтпелі", "үрдіс*"),
                    ("Сұйық КС /", "мұнай перспективасы*"),
                    ("C1/C3–C1/C5 өсуі →", "құрғақ газға бейім үрдіс"),
                    ("C1/C3–C1/C5 төмендеуі →", "сұйық КС-ке бейім үрдіс"),
                ),
                AppLanguage.EN: (
                    ("Gas prospectivity*",),
                    ("Gas-condensate /", "transitional", "tendency*"),
                    ("Liquid HC /", "oil prospectivity*"),
                    ("Rising C1/C3–C1/C5 →", "more gas-like, drier tendency"),
                    ("Falling C1/C3–C1/C5 →", "more liquid-HC-like tendency"),
                ),
            }[language]
            # Schematic shape explanations, explicitly not numerical phase limits.
            guide_cards = (
                (QRectF(72, 405, 215, 24), "#c62828", guide_labels[0]),
                (QRectF(72, 450, 180, 54), "#1d4ed8", guide_labels[1]),
                (QRectF(72, 630, 240, 40), "#15803d", guide_labels[2]),
                (QRectF(350, 400, 305, 40), "#c62828", guide_labels[3]),
                (QRectF(345, 632, 315, 40), "#15803d", guide_labels[4]),
            )
            for card, guide_color, lines in guide_cards:
                painter.setPen(QPen(QColor(guide_color), 0.8))
                card_fill = QColor(palette.page)
                card_fill.setAlpha(235)
                painter.setBrush(card_fill)
                painter.drawRoundedRect(card, 3, 3)
                for line_index, line in enumerate(lines):
                    line_height = card.height() / len(lines)
                    _text(painter, QRectF(card.left() + 5, card.top() + line_index * line_height,
                                         card.width() - 10, line_height), line,
                          typography.body_pt, color=guide_color)
            for guide_start, guide_end, arrow_color in (
                (QPointF(320, 484), QPointF(540, 452), "#c62828"),
                (QPointF(315, 607), QPointF(550, 624), "#15803d"),
            ):
                painter.setPen(QPen(QColor(arrow_color), 1.8))
                painter.drawLine(QLineF(guide_start, guide_end))
                direction = guide_end - guide_start
                length = (direction.x() ** 2 + direction.y() ** 2) ** 0.5
                unit = direction / length
                normal = QPointF(-unit.y(), unit.x())
                painter.drawLine(QLineF(guide_end, guide_end - unit * 10 + normal * 4))
                painter.drawLine(QLineF(guide_end, guide_end - unit * 10 - normal * 4))
            # Order callouts by endpoint height so neighbouring leader lines do not cross.
            label_order = sorted((int(row) for row in selected), key=lambda row: -matrix[row, -1])
            label_slots = {row: index for index, row in enumerate(label_order)}
            for profile_index, row in enumerate(selected):
                depth_bin = min(
                    5,
                    max(
                        0, int((all_depth[row] - low_depth) / max(1e-9, high_depth - low_depth) * 6)
                    ),
                )
                painter.setPen(_depth_pen(depth_bin, 1.5))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                points = [
                    QPointF(
                        plot.left() + index / 3 * plot.width(),
                        plot.bottom()
                        - (np.log10(value) - minimum) / (maximum - minimum) * plot.height(),
                    )
                    for index, value in enumerate(matrix[row])
                ]
                path = QPainterPath(points[0])
                for point in points[1:]:
                    path.lineTo(point)
                painter.drawPath(path)
                phase = fluid_marker_at_depth(float(all_depth[row]), candidates)
                for point in points:
                    _depth_marker(painter, point, depth_bin)
                    # Keep the source coordinate and monochrome depth key intact.
                    # A separate adjacent symbol encodes interval phase evidence.
                    draw_fluid_marker(
                        painter, QPointF(point.x() + 9.0, point.y()), phase, size=7.0,
                    )
                trend = pixler_profile_trend(matrix[row].tolist())
                phase_caption, _trend_caption = pixler_profile_caption(phase.phase, trend, language)
                label_y = 386 + label_slots[int(row)] * 49
                label_rect = QRectF(704, label_y, 282, 47)
                color = _DEPTH_COLORS[depth_bin]
                cue_fill = QColor(color)
                cue_fill.setAlpha(22)
                painter.setPen(QPen(QColor(color), 0.9))
                painter.setBrush(cue_fill)
                painter.drawRoundedRect(label_rect, 3, 3)
                painter.setPen(_depth_pen(depth_bin, 1.5))
                painter.drawLine(QLineF(712, label_y + 8, 744, label_y + 8))
                _depth_marker(painter, QPointF(728, label_y + 8), depth_bin, 3)
                _text(painter, QRectF(749, label_y + 1, 232, 15),
                      f"{all_depth[row]:.2f} {depth_unit} · {phase.code}", typography.body_pt, color=color)
                _text(painter, QRectF(709, label_y + 16, 272, 15),
                      pixler_visual_tendency(trend, language), typography.caption_pt, color=color)
                _text(painter, QRectF(709, label_y + 31, 272, 15),
                      phase_caption, typography.caption_pt, color=color)
                painter.setPen(QPen(QColor(color), 1.1))
                endpoint = points[-1]
                elbow = QPointF(695, label_rect.center().y())
                painter.drawLine(QLineF(endpoint, elbow))
                painter.drawLine(QLineF(elbow, QPointF(label_rect.left(), elbow.y())))
                direction = elbow - endpoint
                length = max(1.0, (direction.x() ** 2 + direction.y() ** 2) ** 0.5)
                unit = direction / length
                normal = QPointF(-unit.y(), unit.x())
                painter.drawLine(QLineF(endpoint, endpoint + unit * 7.0 + normal * 3.0))
                painter.drawLine(QLineF(endpoint, endpoint + unit * 7.0 - normal * 3.0))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(endpoint, 4.0, 4.0)

        else:
            _text(
                painter,
                plot,
                {
                    AppLanguage.RU: "Нет полного набора C1/C2–C1/C5",
                    AppLanguage.KK: "C1/C2–C1/C5 толық жиыны жоқ",
                    AppLanguage.EN: "Complete C1/C2–C1/C5 profiles unavailable",
                }[language],
                typography.body_pt,
            )
        for index, key in enumerate(keys):
            _text(
                painter,
                QRectF(
                    plot.left() + index / 3 * plot.width() - 35,
                    695, 70, 19,
                ),
                key.replace("_", "/"),
                typography.caption_pt,
            )
        caution = QRectF(65, 724, 920, 58)
        painter.setPen(QPen(QColor("#d99a16"), 0.8))
        painter.setBrush(QColor("#fff7df"))
        painter.drawRoundedRect(caution, 4, 4)
        caution_lines = {
            AppLanguage.RU: (
                "Важно: предварительная схема по форме профиля; не доказательство фазы и промышленного притока.",
                "Подписи не задают численных границ фаз. Фон — порядок отношений; ? — фаза не определена.",
            ),
            AppLanguage.KK: (
                "Маңызды: профиль пішіні бойынша алдын ала сұлба; фаза мен өнеркәсіптік ағын дәлелі емес.",
                "Жазулар сандық фаза шекараларын белгілемейді. Фон — қатынастар реті; ? — фаза анықталмаған.",
            ),
            AppLanguage.EN: (
                "Important: preliminary shape-based tendencies, not proof of phase or commercial flow.",
                "Labels do not define numerical phase boundaries. Background: ratio decades; ? — phase undetermined.",
            ),
        }[language]
        for line_index, line in enumerate(caution_lines):
            _text(painter, QRectF(73, 729 + line_index * 24, 904, 24), line, typography.footer_pt)
        if all(key in ratios for key in keys) and valid.size:
            coverage = {
                AppLanguage.RU: "Полные профили: {start:.2f}–{end:.2f} м; данные проекта: {low:.2f}–{high:.2f} м. Показано {count} глубин.",
                AppLanguage.KK: "Толық профильдер: {start:.2f}–{end:.2f} м; жоба: {low:.2f}–{high:.2f} м. {count} тереңдік көрсетілген.",
                AppLanguage.EN: "Complete profiles: {start:.2f}–{end:.2f} m; project data: {low:.2f}–{high:.2f} m. {count} depths shown.",
            }[language].format(start=all_depth[valid[0]], end=all_depth[valid[-1]],
                               low=low_depth, high=high_depth, count=len(selected))
            if any(c.metadata.provenance == "interval" for c in ratios.values()):
                coverage = {
                    AppLanguage.RU: f"Профили Пикслера · показано {len(selected)} из {valid.size} · глубина середины интервала, {depth_unit}",
                    AppLanguage.KK: f"Pixler · {len(selected)} / {valid.size} · аралық ортасының тереңдігі, {depth_unit}",
                    AppLanguage.EN: f"Pixler profiles · {len(selected)} of {valid.size} · interval midpoint, {depth_unit}",
                }[language]
            _text(painter, QRectF(65, 798, 920, 24), coverage, typography.footer_pt)

    finally:
        painter.restore()
    return True


def ratio_reference_summary_uri(
    dataset: Dataset, language: AppLanguage,
    *, candidates: Sequence[HydrocarbonCandidateInterval] = (),
) -> str:
    image = QImage(1600, 1344, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor(modern_oilfield_report_profile().palette.page))
    painter = QPainter(image)
    try:
        if not paint_ratio_reference_summary(painter, QRectF(image.rect()), dataset, language, candidates=candidates):
            return ""
    finally:
        painter.end()
    buffer_data = QByteArray()
    buffer = QBuffer(buffer_data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):  # type: ignore[call-overload]
        raise RuntimeError("Не удалось создать диаграммы газовых отношений")
    return "data:image/png;base64," + base64.b64encode(buffer_data.data()).decode("ascii")


def interval_ratio_summary_uri(
    dataset: Dataset, language: AppLanguage,
    *, candidates: Sequence[HydrocarbonCandidateInterval],
) -> str:
    """Report-specific summary, using only paired calculated interval values.

    Keep raw measured sample diagrams available to the standalone renderer.
    The report adapter never falls back to raw samples when no interval exists.
    """
    return ratio_reference_summary_uri(
        interval_ratio_dataset(dataset, candidates), language, candidates=candidates,
    )
