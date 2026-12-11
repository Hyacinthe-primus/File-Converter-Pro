"""Helpers for updating the shared progress bar from synchronous code."""

from __future__ import annotations

from PySide6.QtCore import QEventLoop
from PySide6.QtWidgets import QApplication


def update_progress(widget, value, message: str | None = None) -> None:
    """Set the progress bar and repaint without processing user input.

    Synchronous operations block the GUI thread, so setting the value alone
    does not repaint until they return. This helper refreshes paint events at
    each milestone and tolerates harnesses that only provide a progress bar.
    """
    try:
        value = max(0, min(100, int(value)))
    except (TypeError, ValueError):
        return

    bar = getattr(widget, "progress_bar", None)
    if bar is not None:
        bar.setValue(value)

    label = getattr(widget, "progress_pct_label", None)
    if label is not None:
        label.setText(f"{value}%")

    status = getattr(widget, "status_bar", None)
    if message and status is not None:
        status.showMessage(message)

    app = QApplication.instance()
    if app is not None:
        app.processEvents(QEventLoop.ExcludeUserInputEvents)
