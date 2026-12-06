from __future__ import annotations

import logging

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import RichLog, Static

__all__ = ["OutputDrawer"]

_logger = logging.getLogger(__name__)


class OutputDrawer(Vertical):
    """Collapsible drawer containing a ``RichLog`` for streaming runner output."""

    def __init__(self, *, id: str = "output-drawer", collapsed: bool = True) -> None:
        """Initialize the output drawer.

        Args:
            id: Widget DOM identifier.
            collapsed: Whether the drawer starts collapsed.
        """
        super().__init__(id=id)
        if collapsed:
            self.add_class("collapsed")

    def compose(self) -> ComposeResult:
        """Compose the drawer header and ``RichLog`` widget."""
        yield Static("Ansible Output (press 'l' to toggle)", id="output-drawer-header")
        yield RichLog(id="output-log", highlight=True, markup=False, wrap=True)

    def toggle(self) -> bool:
        """Toggle visibility of the output drawer.

        Returns:
            ``True`` if the drawer is now visible, ``False`` if collapsed.
        """
        self.toggle_class("collapsed")
        is_open = not self.has_class("collapsed")
        _logger.debug("OutputDrawer toggled: open=%s", is_open)
        return is_open

    def open_drawer(self) -> None:
        """Ensure the output drawer is visible."""
        self.remove_class("collapsed")

    def append_line(self, line: str) -> None:
        """Append a single line of text to the ``RichLog``.

        Args:
            line: Output line to append.
        """
        self.query_one("#output-log", RichLog).write(line)

    def clear_log(self) -> None:
        """Clear all lines from the ``RichLog``."""
        self.query_one("#output-log", RichLog).clear()
