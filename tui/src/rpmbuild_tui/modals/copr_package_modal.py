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


class CoprPackageModal(ModalScreen[CoprPackageRequest | None]):
    """Modal for syncing SCM packages or triggering COPR builds."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(
        self,
        *,
        packages: list[str] | None = None,
        sync_packages: bool = True,
        trigger_build: bool = False,
    ) -> None:
        """Initialize the COPR package action modal."""
        super().__init__()
        self._packages = packages or []
        self._sync_packages = sync_packages
        self._trigger_build = trigger_build

    def compose(self) -> ComposeResult:
        """Compose package list and sync/build checkboxes."""
        with Vertical(classes="modal-dialog"):
            yield Static("COPR SCM Packages & Builds", classes="modal-title")
            yield Static("Packages (comma-separated; blank for all)", classes="modal-label")
            yield Input(value=",".join(self._packages), id="copr-pkg-names")
            yield Checkbox("Sync SCM packages", value=self._sync_packages, id="copr-pkg-sync")
            yield Checkbox("Trigger build", value=self._trigger_build, id="copr-pkg-build")
            yield Checkbox("Watch build progress", value=False, id="copr-pkg-watch")
            with Horizontal(classes="modal-actions"):
                yield Button("Execute", id="copr-pkg-submit", variant="primary")
                yield Button("Cancel", id="copr-pkg-cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Submit ``CoprPackageRequest`` or cancel."""
        if event.button.id != "copr-pkg-submit":
            self.dismiss(None)
            return

        raw_names = self.query_one("#copr-pkg-names", Input).value
        packages = [item.strip() for item in raw_names.split(",") if item.strip()]
        self.dismiss(
            CoprPackageRequest(
                packages=packages,
                sync_packages=self.query_one("#copr-pkg-sync", Checkbox).value,
                trigger_build=self.query_one("#copr-pkg-build", Checkbox).value,
                watch_build=self.query_one("#copr-pkg-watch", Checkbox).value,
            )
        )

    def action_cancel(self) -> None:
        """Cancel COPR package action."""
        self.dismiss(None)
