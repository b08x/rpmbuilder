from __future__ import annotations

from pydantic import BaseModel, ConfigDict
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Static

__all__ = ["CoprProjectModal", "CoprProjectRequest"]


class CoprProjectRequest(BaseModel):
    """Validated parameters for creating or updating a COPR project."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    owner: str
    project: str
    chroots: list[str]
    description: str


class CoprProjectModal(ModalScreen[CoprProjectRequest | None]):
    """Modal for configuring COPR project settings."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(
        self,
        *,
        owner: str,
        project: str,
        chroots: list[str] | None = None,
        description: str = "",
    ) -> None:
        """Initialize the COPR project configuration modal."""
        super().__init__()
        self._owner = owner
        self._project = project
        self._chroots = chroots or ["fedora-rawhide-x86_64"]
        self._description = description

    def compose(self) -> ComposeResult:
        """Compose project owner, name, chroots, and description inputs."""
        with Vertical(classes="modal-dialog"):
            yield Static("Create / Update COPR Project", classes="modal-title")
            yield Static("COPR Owner", classes="modal-label")
            yield Input(value=self._owner, id="copr-proj-owner")
            yield Static("COPR Project", classes="modal-label")
            yield Input(value=self._project, id="copr-proj-name")
            yield Static("Chroots / Arches (comma-separated)", classes="modal-label")
            yield Input(value=",".join(self._chroots), id="copr-proj-chroots")
            yield Static("Description", classes="modal-label")
            yield Input(value=self._description, id="copr-proj-desc")
            with Horizontal(classes="modal-actions"):
                yield Button("Apply Project", id="copr-proj-submit", variant="primary")
                yield Button("Cancel", id="copr-proj-cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Submit ``CoprProjectRequest`` or cancel."""
        if event.button.id != "copr-proj-submit":
            self.dismiss(None)
            return

        raw_chroots = self.query_one("#copr-proj-chroots", Input).value
        chroots = [item.strip() for item in raw_chroots.split(",") if item.strip()]
        self.dismiss(
            CoprProjectRequest(
                owner=self.query_one("#copr-proj-owner", Input).value.strip(),
                project=self.query_one("#copr-proj-name", Input).value.strip(),
                chroots=chroots,
                description=self.query_one("#copr-proj-desc", Input).value.strip(),
            )
        )

    def action_cancel(self) -> None:
        """Cancel COPR project configuration."""
        self.dismiss(None)
