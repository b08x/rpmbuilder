from __future__ import annotations

import logging

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Checkbox, DataTable

from rpmbuilder_tui.context import AppContext
from rpmbuilder_tui.services.discovery import PackageInfo, discover_packages

__all__ = ["PackagesTab"]

_logger = logging.getLogger(__name__)


class PackagesTab(Vertical):
    """Tab displaying discovered RPM packages and package-level actions."""

    def __init__(self, *, id: str = "packages-tab-content") -> None:
        """Initialize the packages tab."""
        super().__init__(id=id)
        self._packages: list[PackageInfo] = []

    def compose(self) -> ComposeResult:
        """Compose the action bar and packages ``DataTable``."""
        with Horizontal(classes="action-bar"):
            yield Button("Add Package (a)", id="btn-pkg-add", variant="primary")
            yield Button("Validate (v)", id="btn-pkg-validate")
            yield Button("Bump & Vendor (b)", id="btn-pkg-bump")
            yield Button("Prune Sources (p)", id="btn-pkg-prune", variant="warning")
            yield Checkbox("Build SRPM", value=False, id="validate-build-srpm")
        yield DataTable(id="packages-table", cursor_type="row")

    def on_mount(self) -> None:
        """Configure columns on the packages table."""
        table = self.query_one("#packages-table", DataTable)
        table.add_columns("Name", "Version", "Release", "Template", "Spec Path")

    def refresh_packages(self, context: AppContext) -> list[PackageInfo]:
        """Discover packages in ``context.repo_dir`` and populate the table.

        Args:
            context: Active application context.

        Returns:
            List of discovered ``PackageInfo`` records.
        """
        self._packages = discover_packages(
            context.repo_dir,
            collection_root=context.collection_root,
        )
        table = self.query_one("#packages-table", DataTable)
        table.clear()
        for pkg in self._packages:
            try:
                rel_spec = str(pkg.spec_path.relative_to(context.repo_dir))
            except ValueError:
                rel_spec = str(pkg.spec_path)
            table.add_row(pkg.name, pkg.version, pkg.release, pkg.template_kind, rel_spec)
        _logger.debug("Loaded %d packages from %s", len(self._packages), context.repo_dir)
        return list(self._packages)

    def selected_package(self) -> PackageInfo | None:
        """Return the currently highlighted ``PackageInfo``, if any."""
        if not self._packages:
            return None
        table = self.query_one("#packages-table", DataTable)
        row_idx = table.cursor_row
        if 0 <= row_idx < len(self._packages):
            return self._packages[row_idx]
        return self._packages[0]

    def build_srpm_enabled(self) -> bool:
        """Return whether the ``Build SRPM`` checkbox is checked."""
        return self.query_one("#validate-build-srpm", Checkbox).value
