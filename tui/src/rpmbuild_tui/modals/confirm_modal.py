from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Static

__all__ = ["ConfirmModal"]


class ConfirmModal(ModalScreen[str]):
    """Confirmation modal for destructive bulk actions."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, *, title: str, message: str) -> None:
        """Initialize the confirmation modal.

        Args:
            title: Modal heading text.
            message: Descriptive warning message.
        """
        super().__init__()
        self._title = title
        self._message = message

    def compose(self) -> ComposeResult:
        """Compose the confirmation dialog."""
        with Vertical(classes="modal-dialog"):
            yield Static(self._title, classes="modal-title")
            yield Static(self._message)
            with Horizontal(classes="modal-actions"):
                yield Button("Run Live", id="confirm-live", variant="error")
                yield Button("Dry-run First (--check)", id="confirm-check", variant="warning")
                yield Button("Cancel", id="confirm-cancel", variant="default")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Dismiss with ``live``, ``check``, or ``cancel``."""
        mapping = {
            "confirm-live": "live",
            "confirm-check": "check",
            "confirm-cancel": "cancel",
        }
        self.dismiss(mapping.get(event.button.id or "", "cancel"))

    def action_cancel(self) -> None:
        """Dismiss with ``cancel`` on Escape."""
        self.dismiss("cancel")
