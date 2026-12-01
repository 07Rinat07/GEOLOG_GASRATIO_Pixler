"""Read-only MD track for a calibrated profile: exact points, not interpolation."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Generic, TypeVar

from PySide6.QtCore import QPointF, QRectF, QSize
from PySide6.QtGui import QColor, QPaintEvent, QPainter, QPalette, QPen
from PySide6.QtWidgets import QWidget

from geoworkbench.data.number_format import format_round_trip_number
from geoworkbench.services.gis_reference_calibration import (
    CalibratedGisProfile, CalibratedGisProfileRow, GisProfileRowStatus,
)
from geoworkbench.services.gis_vsh_profile import GisVshProfile
from geoworkbench.services.gis_archie_profile import ArchieProfile, ArchieProfileRow, ArchieRowStatus
from geoworkbench.services.localization import Localizer
from geoworkbench.services.petrophysical_reference_models import PetrophysicalQuality


_ProfileT = TypeVar(
    "_ProfileT", bound=CalibratedGisProfile | GisVshProfile | ArchieProfile,
)


@dataclass(frozen=True, slots=True)
class ProfileTrackPoint:
    """A single original row; a missing estimate has no horizontal coordinate."""

    row_index: int
    depth_fraction: float
    value_fraction: float | None
    status: GisProfileRowStatus | ArchieRowStatus
    quality: PetrophysicalQuality | None


@dataclass(frozen=True, slots=True)
class ProfileTrackProjection:
    value_bounds: tuple[float, float]
    points: tuple[ProfileTrackPoint, ...]


def _fraction(value: float, lower: float, upper: float) -> float:
    if lower == upper:
        return 0.5
    # Avoid overflow for finite opposite-signed extremes. The ordinary path
    # retains precision for adjacent floats at large positive MD.
    span = upper - lower
    if span == float("inf"):
        scale = max(abs(lower), abs(upper))
        return (value / scale - lower / scale) / (upper / scale - lower / scale)
    return (value - lower) / span


def project_profile_track(
    profile: CalibratedGisProfile | GisVshProfile | ArchieProfile, *,
    visible_md_bounds: tuple[float, float] | None = None,
) -> ProfileTrackProjection:
    """Project exact rows into the requested metre-MD viewport.

    The horizontal scale includes [0,1] and all actual profile outliers, so
    panning or zooming never changes the meaning of a plotted value. No lines
    join rows; their count or endpoints do not assert coverage. A singleton
    full-profile MD is shown at mid-height. Source order and row IDs persist.
    A viewport outside the calibrated interval contains no invented rows.
    """
    # Both reviewed calibration/Vsh rows and Archie rows expose the same
    # structural projection fields. Widen element types, not the tablet's
    # calibration-only profile contract.
    rows: tuple[CalibratedGisProfileRow | ArchieProfileRow, ...] = profile.rows
    values = [row.estimate.value for row in rows if row.estimate is not None]
    lower, upper = min(0.0, min(values, default=0.0)), max(1.0, max(values, default=1.0))
    top, base = profile.md_bounds if visible_md_bounds is None else visible_md_bounds
    if not (isfinite(top) and isfinite(base)) or top > base or (
        visible_md_bounds is not None and top == base
    ):
        raise ValueError("Profile viewport requires finite ordered MD bounds with positive span")
    points = tuple(
        ProfileTrackPoint(
            index, _fraction(row.md_m, top, base),
            _fraction(row.estimate.value, lower, upper) if row.estimate is not None else None,
            row.status, row.estimate.quality if row.estimate is not None else None,
        )
        for index, row in enumerate(rows)
        if top <= row.md_m <= base
    )
    return ProfileTrackProjection((lower, upper), points)


class GisReferenceProfileTrack(QWidget, Generic[_ProfileT]):
    """QPainter value-only track, avoiding PlotItem/menu ownership and project edits."""

    def __init__(self, profile: _ProfileT, localizer: Localizer,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.profile = profile
        self.localizer = localizer
        self.projection = project_profile_track(profile)
        self._visible_md_bounds: tuple[float, float] | None = None
        self.selected_row: int | None = None
        self.setObjectName("gis-reference-profile-track")
        self.setMinimumSize(220, 180)
        self.setAccessibleName(self._title())
        legend = localizer.text("petro_reference.profile_track_legend")
        self.setAccessibleDescription(legend)
        self.setToolTip(legend)

    def _title(self) -> str:
        return self.localizer.text(
            "petro_reference.archie_title"
            if isinstance(self.profile, ArchieProfile)
            else "petro_reference.profile_track_title"
        )

    def sizeHint(self) -> QSize:
        return QSize(340, 420)

    def set_visible_md_bounds(self, bounds: tuple[float, float] | None) -> None:
        """Set an explicit display window; None restores the whole profile.

        The caller must verify live source/axis before displaying a snapshot.
        Selection remains an original profile row, even when off-screen.
        """
        projection = project_profile_track(self.profile, visible_md_bounds=bounds)
        self._visible_md_bounds = bounds
        self.projection = projection
        self.update()

    def select_row(self, row: int | None) -> None:
        self.selected_row = row if row is not None and 0 <= row < len(self.profile.rows) else None
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            palette = self.palette()
            foreground = palette.color(QPalette.ColorRole.Text)
            muted = palette.color(QPalette.ColorRole.Mid)
            highlight = palette.color(QPalette.ColorRole.Highlight)
            painter.fillRect(self.rect(), palette.color(QPalette.ColorRole.Base))
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            metrics = painter.fontMetrics()
            line_height = float(metrics.height())
            top_md, base_md = (
                self.profile.md_bounds if self._visible_md_bounds is None else self._visible_md_bounds
            )
            top_text = format_round_trip_number(top_md)
            base_text = format_round_trip_number(base_md)
            plot = QRectF(22, line_height * 3 + 12, max(1, self.width() - 36),
                          max(1.0, self.height() - line_height * 5 - 24))
            def draw_fitted_text(text: str, x: float, baseline: float, width: float) -> None:
                # Include glyph overhangs, not only the logical advance.
                ink = metrics.tightBoundingRect(text)
                left = min(0, ink.left())
                right = max(metrics.horizontalAdvance(text), ink.right() + 1)
                scale = min(1.0, max(1.0, width) / max(1, right - left))
                painter.save()
                painter.translate(x - left * scale, baseline)
                painter.scale(scale, 1.0)
                painter.drawText(QPointF(0, 0), text)
                painter.restore()

            painter.setPen(foreground)
            draw_fitted_text(self._title(), 8, line_height, self.width() - 16)
            lower, upper = self.projection.value_bounds
            low_text, high_text = format_round_trip_number(lower), format_round_trip_number(upper)
            low_width = max(1, metrics.horizontalAdvance(low_text))
            high_width = max(1, metrics.horizontalAdvance(high_text))
            scale = min(1.0, max(1.0, plot.width() - 8) / (low_width + high_width))
            # Keep both exact endpoint labels apart without changing the plotted scale.
            for text, x in ((low_text, plot.left()), (high_text, plot.right() - high_width * scale)):
                painter.save()
                painter.translate(x, 0)
                painter.scale(scale, 1.0)
                painter.drawText(QPointF(0, plot.top() - 5), text)
                painter.restore()
            # Fit both depth labels without narrowing or shifting the estimate scale.
            label_width = max(metrics.horizontalAdvance(top_text), metrics.horizontalAdvance(base_text))
            painter.save()
            painter.translate(8, 0)
            painter.scale(min(1.0, (self.width() - 16) / label_width), 1.0)
            painter.drawText(QPointF(0, line_height * 2), top_text)
            if top_md != base_md:
                painter.drawText(QPointF(0, plot.bottom() + line_height + 4), base_text)
            painter.restore()
            draw_fitted_text(
                self.localizer.text("petro_reference.profile_track_axis"),
                8, self.height() - 7, self.width() - 16,
            )
            painter.setPen(QPen(muted, 1.0))
            painter.drawRect(plot)
            for reference in (0.0, 1.0):
                x = plot.left() + _fraction(reference, lower, upper) * plot.width()
                painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
            selected_point = next(
                (point for point in self.projection.points if point.row_index == self.selected_row), None,
            )
            if selected_point is not None:
                y = plot.top() + selected_point.depth_fraction * plot.height()
                pen = QPen(highlight, 1.5)
                painter.setPen(pen)
                painter.drawLine(QPointF(plot.left() - 14, y), QPointF(plot.right(), y))
            for point in self.projection.points:
                y = plot.top() + point.depth_fraction * plot.height()
                if point.value_fraction is None:
                    # Marks in a separate gutter, never at x=0 or a fabricated value.
                    x = plot.left() - 9
                    painter.setPen(QPen(muted, 1.8))
                    painter.drawLine(QPointF(x - 3, y), QPointF(x + 3, y))
                    if point.status in (GisProfileRowStatus.INVALID_MEASUREMENT, ArchieRowStatus.INVALID_INPUT):
                        painter.drawLine(QPointF(x, y - 3), QPointF(x, y + 3))
                    continue
                x = plot.left() + point.value_fraction * plot.width()
                if point.quality is PetrophysicalQuality.VALID:
                    painter.setPen(QPen(foreground, 1.8))
                    painter.drawEllipse(QPointF(x, y), 2.5, 2.5)
                else:
                    painter.setPen(QPen(QColor("#d97706"), 2.0))
                    painter.drawLine(QPointF(x - 3, y - 3), QPointF(x + 3, y + 3))
                    painter.drawLine(QPointF(x - 3, y + 3), QPointF(x + 3, y - 3))
            if not self.projection.points:
                painter.setPen(foreground)
                draw_fitted_text(
                    self.localizer.text("petro_reference.profile_track_empty"),
                    plot.left() + 4, plot.center().y(), plot.width() - 8,
                )
        finally:
            painter.end()
