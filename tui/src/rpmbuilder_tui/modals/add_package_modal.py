from __future__ import annotations

from pydantic import BaseModel, ConfigDict
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Select, Static

__all__ = ["AddPackageModal", "AddPackageRequest"]


class AddPackageRequest(BaseModel):
    """Validated parameters for scaffolding a new RPM package."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    package_name: str
    template_kind: str
    sync_repo_files: bool
    package_vars: dict[str, str]


class AddPackageModal(ModalScreen[AddPackageRequest | None]):
    """Modal for scaffolding a new package from one of the 12 spec templates."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, templates: list[str]) -> None:
        """Initialize the modal with available scaffold template kinds."""
        super().__init__()
        self.templates = list(templates) or ["bin"]

    def compose(self) -> ComposeResult:
        """Compose package name, template selector, and optional vars inputs."""
        options = [(kind, kind) for kind in self.templates]
        with Vertical(classes="modal-dialog"):
            yield Static("Add New RPM Package", classes="modal-title")
            yield Static("Package Name", classes="modal-label")
            yield Input(placeholder="e.g. my-tool", id="add-pkg-name")
            yield Static("Template Kind", classes="modal-label")
            yield Select(options, value=self.templates[0], id="add-pkg-template")
            yield Static("Summary (optional)", classes="modal-label")
            yield Input(placeholder="Short package summary", id="add-pkg-summary")
            yield Static("Upstream URL (optional)", classes="modal-label")
            yield Input(placeholder="https://github.com/owner/repo", id="add-pkg-url")
            yield Checkbox(
                "Sync repo-level scaffolding files",
                value=False,
                id="add-pkg-sync-repo",
            )
            with Horizontal(classes="modal-actions"):
                yield Button("Create Package", id="add-pkg-submit", variant="primary")
                yield Button("Cancel", id="add-pkg-cancel")

    def _collect_package_vars(self) -> dict[str, str]:
        pkg_vars: dict[str, str] = {}
        summary = self.query_one("#add-pkg-summary", Input).value.strip()
        url = self.query_one("#add-pkg-url", Input).value.strip()
        if summary:
            pkg_vars["summary"] = summary
        if url:
            pkg_vars["url"] = url
        return pkg_vars

    def _build_request(self) -> AddPackageRequest | None:
        name = self.query_one("#add-pkg-name", Input).value.strip()
        if not name:
            self.notify("Package name is required", severity="warning")
            return None

        selected = self.query_one("#add-pkg-template", Select).value
        template_kind = str(selected) if selected != Select.BLANK else self.templates[0]
        sync_repo = self.query_one("#add-pkg-sync-repo", Checkbox).value
        return AddPackageRequest(
            package_name=name,
            template_kind=template_kind,
            sync_repo_files=sync_repo,
            package_vars=self._collect_package_vars(),
        )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Submit validated ``AddPackageRequest`` or cancel."""
        if event.button.id != "add-pkg-submit":
            self.dismiss(None)
            return

        request = self._build_request()
        if request is not None:
            self.dismiss(request)

    def action_cancel(self) -> None:
        """Cancel package creation."""
        self.dismiss(None)
