from __future__ import annotations

import logging
from typing import Protocol

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, DataTable, Static

from rpmbuilder_tui.context import AppContext
from rpmbuilder_tui.services.copr_client import (
    CoprBuildSummary,
    CoprClientError,
    CoprPackageSummary,
    CoprProjectSummary,
    CoprStatus,
)

__all__ = ["CoprClientProtocol", "CoprTab"]

_logger = logging.getLogger(__name__)

_MUTATION_BUTTON_IDS = (
    "#btn-copr-project",
    "#btn-copr-sync-pkgs",
    "#btn-copr-trigger-build",
    "#btn-copr-prune-builds",
    "#btn-copr-badges",
)


class CoprClientProtocol(Protocol):
    """Structural interface for read-only COPR client implementations."""

    def check_status(self, owner: str) -> CoprStatus:
        """Check COPR availability for ``owner``."""
        ...

    def list_projects(self, owner: str) -> list[CoprProjectSummary]:
        """List COPR projects for ``owner``."""
        ...

    def list_packages(self, owner: str, project: str) -> list[CoprPackageSummary]:
        """List packages in ``owner/project``."""
        ...

    def list_builds(self, owner: str, project: str, limit: int = 25) -> list[CoprBuildSummary]:
        """List recent builds in ``owner/project``."""
        ...


class CoprTab(Vertical):
    """Tab displaying COPR projects, SCM packages, builds, and offline status."""

    def __init__(self, *, id: str = "copr-tab-content") -> None:
        """Initialize the COPR tab."""
        super().__init__(id=id)

    def compose(self) -> ComposeResult:
        """Compose status banner, action buttons, and COPR tables."""
        yield Static("COPR status: checking...", id="copr-status-banner")
        with Horizontal(classes="action-bar"):
            yield Button("Create/Update Project", id="btn-copr-project", variant="primary")
            yield Button("Sync Packages", id="btn-copr-sync-pkgs")
            yield Button("Trigger Build", id="btn-copr-trigger-build")
            yield Button("Prune Builds", id="btn-copr-prune-builds", variant="warning")
            yield Button("Sync Badges", id="btn-copr-badges")
        yield Static("Projects", classes="copr-section-title")
        yield DataTable(id="copr-projects-table", cursor_type="row")
        yield Static("SCM Packages", classes="copr-section-title")
        yield DataTable(id="copr-packages-table", cursor_type="row")
        yield Static("Recent Builds", classes="copr-section-title")
        yield DataTable(id="copr-builds-table", cursor_type="row")

    def on_mount(self) -> None:
        """Configure table columns for projects, packages, and builds."""
        self.query_one("#copr-projects-table", DataTable).add_columns(
            "Name", "Owner", "Chroots", "Description"
        )
        self.query_one("#copr-packages-table", DataTable).add_columns(
            "Name", "Source Type", "Auto Rebuild"
        )
        self.query_one("#copr-builds-table", DataTable).add_columns(
            "Build ID", "Package", "Version", "State"
        )

    def _set_mutations_disabled(self, disabled: bool) -> None:
        for btn_id in _MUTATION_BUTTON_IDS:
            self.query_one(btn_id, Button).disabled = disabled

    def _clear_tables(self) -> None:
        for table_id in ("#copr-projects-table", "#copr-packages-table", "#copr-builds-table"):
            self.query_one(table_id, DataTable).clear()

    def _apply_offline_state(self, reason: str) -> None:
        banner = self.query_one("#copr-status-banner", Static)
        banner.add_class("warning")
        banner.update(f"COPR unavailable (offline mode): {reason}")
        self._set_mutations_disabled(True)
        self._clear_tables()

    def _populate_projects_table(self, owner: str, copr_client: CoprClientProtocol) -> None:
        proj_table = self.query_one("#copr-projects-table", DataTable)
        for proj in copr_client.list_projects(owner):
            proj_table.add_row(proj.name, proj.owner, ", ".join(proj.chroots), proj.description)

    def _populate_project_details(
        self,
        owner: str,
        project: str,
        copr_client: CoprClientProtocol,
    ) -> None:
        pkg_table = self.query_one("#copr-packages-table", DataTable)
        for pkg in copr_client.list_packages(owner, project):
            pkg_table.add_row(pkg.name, pkg.source_type, "yes" if pkg.auto_rebuild else "no")

        build_table = self.query_one("#copr-builds-table", DataTable)
        for build in copr_client.list_builds(owner, project):
            build_table.add_row(
                str(build.build_id),
                build.package_name,
                build.version,
                build.state,
            )

    def _populate_tables(
        self,
        context: AppContext,
        copr_client: CoprClientProtocol,
    ) -> None:
        self._clear_tables()
        if not context.copr_owner:
            return
        self._populate_projects_table(context.copr_owner, copr_client)
        if context.copr_project:
            self._populate_project_details(context.copr_owner, context.copr_project, copr_client)

    def refresh_copr(self, context: AppContext, copr_client: CoprClientProtocol) -> CoprStatus:
        """Refresh COPR status banner, button states, and data tables.

        Args:
            context: Active application context.
            copr_client: Read-only COPR client.

        Returns:
            Resolved ``CoprStatus``.
        """
        status = copr_client.check_status(context.copr_owner)
        if not status.available:
            self._apply_offline_state(status.reason)
            return status

        banner = self.query_one("#copr-status-banner", Static)
        banner.remove_class("warning")
        target = f"{context.copr_owner}/{context.copr_project}".strip("/") or "(no project)"
        banner.update(f"COPR connected: {target}")
        self._set_mutations_disabled(False)

        try:
            self._populate_tables(context, copr_client)
        except CoprClientError as exc:
            _logger.warning("COPR query failed: %s", exc)
            self._apply_offline_state(str(exc))
            return CoprStatus(available=False, reason=str(exc), owner=context.copr_owner)

        return status
