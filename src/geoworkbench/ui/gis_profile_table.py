"""Initial column widths for the read-only GIS profile previews."""

from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QStyle, QTableView


def configure_profile_table(table: QTableView, source_columns: tuple[int, ...]) -> None:
    """Keep MD and source values readable without measuring every cell in a long log."""
    table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    precision = header.resizeContentsPrecision()
    width = 0
    if 0 <= precision < table.model().rowCount():
        # Qt samples only part of a long table. Allow for a signed binary64
        # value with 17 significant digits and a signed three-digit exponent.
        metrics = table.fontMetrics()
        digit = max("0123456789", key=metrics.horizontalAdvance)
        sign = max("+-", key=metrics.horizontalAdvance)
        number = f"-{digit}.{digit * 16}e{sign}{digit * 3}"
        margin = table.style().pixelMetric(QStyle.PixelMetric.PM_FocusFrameHMargin, None, table)
        width = metrics.horizontalAdvance(number) + 2 * (margin + 1) + 1
    for column in source_columns:
        if width:
            table.setColumnWidth(column, max(width, header.sectionSizeHint(column)))
        else:
            table.resizeColumnToContents(column)
    header.setStretchLastSection(True)
