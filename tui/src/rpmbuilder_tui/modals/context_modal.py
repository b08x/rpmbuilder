from __future__ import annotations

from pathlib import Path

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Static

from rpmbuilder_tui.context import AppContext

__all__ = ["ContextModal"]


class ContextModal(ModalScreen[AppContext | None]):
    """Modal for switching target repository and COPR context at runtime."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, context: AppContext) -> None:
        """Initialize the context switcher with current ``AppContext``."""
        super().__init__()
        self._app_context = context

    def compose(self) -> ComposeResult:
        """Compose context input fields and action buttons."""
        with Vertical(classes="modal-dialog"):
            yield Static("Switch Repository & COPR Context", classes="modal-title")
            yield Static("Repository Directory", classes="modal-label")
            yield Input(value=str(self._app_context.repo_dir), id="ctx-repo-dir")
            yield Static("COPR Owner", classes="modal-label")
            yield Input(value=self._app_context.copr_owner, id="ctx-copr-owner")
            yield Static("COPR Project", classes="modal-label")
            yield Input(value=self._app_context.copr_project, id="ctx-copr-project")
            yield Static("Git Owner", classes="modal-label")
            yield Input(value=self._app_context.git_owner, id="ctx-git-owner")
            yield Static("Git Repo", classes="modal-label")
            yield Input(value=self._app_context.git_repo, id="ctx-git-repo")
            yield Static("Packager", classes="modal-label")
            yield Input(value=self._app_context.packager, id="ctx-packager")
            with Horizontal(classes="modal-actions"):
                yield Button("Apply", id="context-apply", variant="primary")
                yield Button("Cancel", id="context-cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Apply updated context or cancel."""
        if event.button.id != "context-apply":
            self.dismiss(None)
            return

        repo_raw = self.query_one("#ctx-repo-dir", Input).value.strip()
        repo_path = (
            Path(repo_raw).expanduser().resolve() if repo_raw else self._app_context.repo_dir
        )
        updated = self._app_context.model_copy(
            update={
                "repo_dir": repo_path,
                "copr_owner": self.query_one("#ctx-copr-owner", Input).value.strip(),
                "copr_project": self.query_one("#ctx-copr-project", Input).value.strip(),
                "git_owner": self.query_one("#ctx-git-owner", Input).value.strip(),
                "git_repo": self.query_one("#ctx-git-repo", Input).value.strip(),
                "packager": self.query_one("#ctx-packager", Input).value.strip(),
            }
        )
        self.dismiss(updated)

    def action_cancel(self) -> None:
        """Cancel without modifying context."""
        self.dismiss(None)
