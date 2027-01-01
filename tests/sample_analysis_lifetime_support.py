"""Own test-created analysis GUI objects without touching other Qt windows."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import TypeVar

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QWidget
from shiboken6 import isValid


_Widget = TypeVar("_Widget", bound=QWidget)


@pytest.fixture(name="own_analysis_widget")
def own_analysis_widget(qapp) -> Iterator[Callable[[_Widget], _Widget]]:
    owned: list[QWidget] = []

    def register(widget: _Widget) -> _Widget:
        owned.append(widget)
        return widget

    try:
        yield register
    finally:
        for widget in reversed(owned):
            if not isValid(widget):
                continue
            children = widget.findChildren(QWidget)
            widget.close()
            widget.deleteLater()
            # Deliver only this test-owned root's deferred deletion, not
            # the application's global queue or unrelated print scenes.
            QCoreApplication.sendPostedEvents(widget, QEvent.Type.DeferredDelete)
            assert not isValid(widget)
            assert not any(isValid(child) for child in children)
