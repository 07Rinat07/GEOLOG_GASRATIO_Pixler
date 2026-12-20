"""Qt ownership adapter for pyqtgraph's plot and ViewBox menus.

pyqtgraph 0.14 creates PlotItem.ctrlMenu as a parentless QMenu even when
the menu is disabled. Its QWidgetActions belong to the PlotItem, but the
menu itself is not part of the native plot tree. ViewBox likewise creates
a parentless menu with its own QWidgetActions. Windows diagnostics showed
both menus surviving destruction of their owning window. Preserve the
actual upstream menus and controls while establishing native ownership.
"""

from __future__ import annotations

from typing import Any

import pyqtgraph as pg
from PySide6.QtWidgets import QMenu
from shiboken6 import isValid


class OwnedPlotWidget(pg.PlotWidget):
    """Bind the native lifetime of both menus to the owning plot widget."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        item = self.getPlotItem()
        for menu in (item.ctrlMenu, item.getViewBox().menu):
            if isinstance(menu, QMenu):
                # Preserve the Popup window type and all upstream actions.
                menu.setParent(self, menu.windowFlags())

    def close(self) -> None:
        item = self.getPlotItem()
        if item is None:
            return
        view_box = item.getViewBox()
        view_menu = view_box.menu if view_box is not None else None
        if isinstance(view_menu, QMenu) and isValid(view_menu):
            view_flags = view_menu.windowFlags()
            # PlotItem.close() detaches the ViewBox, whose wrapper may stay
            # in pyqtgraph's view registry. Disable its menu before teardown
            # so subsequent view-list updates cannot access deleted controls.
            view_box.setMenuEnabled(False)
            view_menu.setParent(self, view_flags)

        menu = item.ctrlMenu
        flags = menu.windowFlags() if isinstance(menu, QMenu) and isValid(menu) else None
        try:
            # PlotItem.close() deliberately detaches the menu before clearing
            # the graphics scene. Do not interfere with its teardown order.
            super().close()
        finally:
            # The menu is no longer reachable through PlotItem.ctrlMenu.
            # Restore native ownership so deleting the plot also deletes it.
            # The caller may still hold a Python reference to the menu.
            if (
                isinstance(menu, QMenu)
                and flags is not None
                and isValid(menu)
                and isValid(self)
            ):
                menu.setParent(self, flags)
