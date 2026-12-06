from __future__ import annotations

import shutil

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, DataTable, Static

from rpmbuilder_tui.context import AppContext

__all__ = ["RepoTab"]

_DIAGNOSTIC_TOOLS = (
    "ansible-playbook",
    "ansible-navigator",
    "rpmspec",
    "rpmlint",
    "podman",
    "mock",
)


class RepoTab(Vertical):
    """Tab for repository-level scaffolding and local/EE tooling diagnostics."""

    def __init__(self, *, id: str = "repo-tab-content") -> None:
        """Initialize the Repo & Tooling tab."""
        super().__init__(id=id)

    def compose(self) -> ComposeResult:
        """Compose context summary, action buttons, and local tool table."""
        yield Static("", id="repo-summary")
        with Horizontal(classes="action-bar"):
            yield Button("Sync Repo Scaffolding", id="btn-sync-repo", variant="primary")
            yield Button("Run Tooling / EE Diagnostics", id="btn-run-tooling")
        yield DataTable(id="tools-table", cursor_type="row")

    def on_mount(self) -> None:
        """Configure columns for the local tooling availability table."""
        self.query_one("#tools-table", DataTable).add_columns("Tool", "Status", "Path")

    def refresh_repo(self, context: AppContext) -> None:
        """Refresh repository summary and local binary availability.

        Args:
            context: Active application context.
        """
        summary = (
            f"Repo: {context.repo_dir}\n"
            f"Collection Root: {context.collection_root}\n"
            f"Git Remote: {context.git_owner}/{context.git_repo}  |  "
            f"Packager: {context.packager or '(unset)'}"
        )
        self.query_one("#repo-summary", Static).update(summary)

        table = self.query_one("#tools-table", DataTable)
        table.clear()
        for tool in _DIAGNOSTIC_TOOLS:
            resolved = shutil.which(tool)
            status = "available" if resolved else "missing"
            table.add_row(tool, status, resolved or "-")
