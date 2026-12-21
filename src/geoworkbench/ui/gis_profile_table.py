"""Initial column widths for GIS measurements and ranges."""

from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QStyle, QTableView


def reserve_numeric_columns(
    table: QTableView, columns: tuple[int, ...], *, ranges: bool = False,
) -> bool:
    """Reserve full numeric widths only when Qt would sample a subset of rows."""
    header = table.horizontalHeader()
    precision = header.resizeContentsPrecision()
    if precision < 0 or table.model().rowCount() <= precision:
        return False

    # A signed binary64 value can have 17 significant digits and a signed
    # three-digit exponent. Inventory uses spaces around the range separator.
    metrics = table.fontMetrics()
    digit = max("0123456789", key=metrics.horizontalAdvance)
    sign = max("+-", key=metrics.horizontalAdvance)
    number = f"-{digit}.{digit * 16}e{sign}{digit * 3}"
    sample = f"{number} – {number}" if ranges else number
    margin = table.style().pixelMetric(QStyle.PixelMetric.PM_FocusFrameHMargin, None, table)
    width = metrics.horizontalAdvance(sample) + 2 * (margin + 1) + 1
    for column in columns:
        header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
        table.setColumnWidth(column, max(width, header.sectionSizeHint(column)))
    return True


def configure_profile_table(table: QTableView, source_columns: tuple[int, ...]) -> None:
    """Keep MD and source values readable without measuring every cell in a long log."""
    table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    if not reserve_numeric_columns(table, source_columns):
        for column in source_columns:
            table.resizeColumnToContents(column)
    header.setStretchLastSection(True)
