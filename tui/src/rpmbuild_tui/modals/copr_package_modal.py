from __future__ import annotations

from pydantic import BaseModel, ConfigDict
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Static

__all__ = ["CoprPackageModal", "CoprPackageRequest"]


class CoprPackageRequest(BaseModel):
    """Validated parameters for syncing COPR SCM packages and builds."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    packages: list[str]
    sync_packages: bool
    trigger_build: bool
    watch_build: bool
    git_owner: str = ""
    git_repo: str = ""


class CoprPackageModal(ModalScreen[CoprPackageRequest | None]):
    """Modal for syncing SCM packages or triggering COPR builds."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(
        self,
        *,
        packages: list[str] | None = None,
        sync_packages: bool = True,
        trigger_build: bool = False,
        git_owner: str = "",
        git_repo: str = "",
    ) -> None:
        """Initialize the COPR package action modal."""
        super().__init__()
        self._packages = packages or []
        self._sync_packages = sync_packages
        self._trigger_build = trigger_build
        self._git_owner = git_owner
        self._git_repo = git_repo

    def compose(self) -> ComposeResult:
        """Compose package list, git coordinates, and sync/build checkboxes."""
        with Vertical(classes="modal-dialog"):
            yield Static("COPR SCM Packages & Builds", classes="modal-title")
            yield Static("Packages (comma-separated, required)", classes="modal-label")
            yield Input(value=",".join(self._packages), id="copr-pkg-names")
            yield Static("Git Owner (required for SCM sync)", classes="modal-label")
            yield Input(value=self._git_owner, id="copr-pkg-git-owner")
            yield Static("Git Repo (required for SCM sync)", classes="modal-label")
            yield Input(value=self._git_repo, id="copr-pkg-git-repo")
            yield Checkbox("Sync SCM packages", value=self._sync_packages, id="copr-pkg-sync")
            yield Checkbox("Trigger build", value=self._trigger_build, id="copr-pkg-build")
            yield Checkbox("Watch build progress", value=False, id="copr-pkg-watch")
            yield Static("", id="copr-pkg-error", classes="modal-error")
            with Horizontal(classes="modal-actions"):
                yield Button("Execute", id="copr-pkg-submit", variant="primary")
                yield Button("Cancel", id="copr-pkg-cancel")

    def _validate_request(
        self,
        packages: list[str],
        sync_packages: bool,
        git_owner: str,
        git_repo: str,
    ) -> str | None:
        if not packages:
            return "At least one package name is required."
        if sync_packages and (not git_owner or not git_repo):
            return "Git owner and Git repo are required when syncing SCM packages."
        return None

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Submit ``CoprPackageRequest`` or cancel."""
        if event.button.id != "copr-pkg-submit":
            self.dismiss(None)
            return

        raw_names = self.query_one("#copr-pkg-names", Input).value
        packages = [item.strip() for item in raw_names.split(",") if item.strip()]
        sync_packages = self.query_one("#copr-pkg-sync", Checkbox).value
        git_owner = self.query_one("#copr-pkg-git-owner", Input).value.strip()
        git_repo = self.query_one("#copr-pkg-git-repo", Input).value.strip()
        error_widget = self.query_one("#copr-pkg-error", Static)

        error_msg = self._validate_request(packages, sync_packages, git_owner, git_repo)
        if error_msg is not None:
            error_widget.update(error_msg)
            return

        error_widget.update("")
        self.dismiss(
            CoprPackageRequest(
                packages=packages,
                sync_packages=sync_packages,
                trigger_build=self.query_one("#copr-pkg-build", Checkbox).value,
                watch_build=self.query_one("#copr-pkg-watch", Checkbox).value,
                git_owner=git_owner,
                git_repo=git_repo,
            )
        )

    def action_cancel(self) -> None:
        """Cancel COPR package action."""
        self.dismiss(None)
