from __future__ import annotations

from shiboken6 import delete, isValid
from PySide6.QtCore import QSize
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewWidget
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout, QWidget

from geoworkbench.ui.window_geometry import fit_window_to_screen


class StablePrintPreviewDialog(QDialog):
    """Application-owned print preview without QPrintPreviewDialog.

    QPrintPreviewDialog enters a native Windows preview/dialog path that has
    produced unrecoverable access violations on some printer-driver stacks.
    QPrintPreviewWidget keeps preview painting inside our ordinary QDialog and
    leaves printer selection/execution to the existing Print Center.
    """

    def __init__(
        self,
        printer: QPrinter,
        parent: QWidget | None = None,
        *,
        title: str = "",
    ) -> None:
        super().__init__(parent)
        if title:
            self.setWindowTitle(title)
        self.setObjectName("stable-print-preview-dialog")
        # QPrintPreviewWidget borrows the QPrinter; retain it until Qt teardown.
        self._printer = printer
        self.preview_widget = QPrintPreviewWidget(printer, self)
        self.preview_widget.setObjectName("stable-print-preview-widget")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        close_button = buttons.button(QDialogButtonBox.StandardButton.Close)
        if close_button is not None:
            close_button.clicked.connect(self.reject)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.addWidget(self.preview_widget, 1)
        layout.addWidget(buttons)
        fit_window_to_screen(
            self,
            preferred=QSize(1000, 720),
            minimum=QSize(640, 480),
        )


    def exec_and_dispose(self) -> int:
        """Destroy the page cache and borrowed-printer widget after modal exit."""
        try:
            return self.exec()
        finally:
            # The modal loop has returned. Delete synchronously so the preview
            # cannot outlive its printer or remain a child of the main window.
            if isValid(self):
                delete(self)


__all__ = ["StablePrintPreviewDialog"]
