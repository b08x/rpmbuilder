from __future__ import annotations

from pydantic import BaseModel, ConfigDict
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Static

__all__ = ["BumpVendorModal", "BumpVendorRequest"]


class BumpVendorRequest(BaseModel):
    """Validated parameters for ``playbooks/vendor.yml``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    package_name: str
    version: str
    packager: str
    bump_enabled: bool
    sources_enabled: bool


class BumpVendorModal(ModalScreen[BumpVendorRequest | None]):
    """Modal for bumping spec version/release and vendoring sources."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(
        self,
        *,
        package_name: str,
        current_version: str,
        default_packager: str = "",
    ) -> None:
        """Initialize modal with target package and defaults."""
        super().__init__()
        self._package_name = package_name
        self._current_version = current_version
        self._default_packager = default_packager

    def compose(self) -> ComposeResult:
        """Compose version, packager, and toggle checkboxes."""
        with Vertical(classes="modal-dialog"):
            yield Static(f"Bump & Vendor: {self._package_name}", classes="modal-title")
            yield Static("Target Version", classes="modal-label")
            yield Input(value=self._current_version, id="bv-version")
            yield Static("Packager", classes="modal-label")
            yield Input(value=self._default_packager, id="bv-packager")
            yield Checkbox("Bump spec version/release/changelog", value=True, id="bv-bump")
            yield Checkbox("Download / vendor offline sources", value=True, id="bv-sources")
            with Horizontal(classes="modal-actions"):
                yield Button("Run Vendor", id="bv-submit", variant="primary")
                yield Button("Cancel", id="bv-cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Submit ``BumpVendorRequest`` or cancel."""
        if event.button.id != "bv-submit":
            self.dismiss(None)
            return

        self.dismiss(
            BumpVendorRequest(
                package_name=self._package_name,
                version=self.query_one("#bv-version", Input).value.strip(),
                packager=self.query_one("#bv-packager", Input).value.strip(),
                bump_enabled=self.query_one("#bv-bump", Checkbox).value,
                sources_enabled=self.query_one("#bv-sources", Checkbox).value,
            )
        )

    def action_cancel(self) -> None:
        """Cancel bump/vendor action."""
        self.dismiss(None)
