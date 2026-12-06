from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any, Protocol

from textual.app import App, ComposeResult
from textual.containers import Horizontal
from textual.widgets import Button, Footer, Header, Static, TabbedContent, TabPane

from rpmbuilder_tui.context import AppContext
from rpmbuilder_tui.modals.add_package_modal import AddPackageModal, AddPackageRequest
from rpmbuilder_tui.modals.bump_vendor_modal import BumpVendorModal, BumpVendorRequest
from rpmbuilder_tui.modals.confirm_modal import ConfirmModal
from rpmbuilder_tui.modals.context_modal import ContextModal
from rpmbuilder_tui.modals.copr_package_modal import CoprPackageModal, CoprPackageRequest
from rpmbuilder_tui.modals.copr_project_modal import CoprProjectModal, CoprProjectRequest
from rpmbuilder_tui.services.copr_client import CoprReadClient
from rpmbuilder_tui.services.discovery import list_scaffold_templates
from rpmbuilder_tui.services.runner import AnsibleRunner, LineCallback, RunnerError, RunnerResult
from rpmbuilder_tui.tabs.copr_tab import CoprClientProtocol, CoprTab
from rpmbuilder_tui.tabs.packages_tab import PackagesTab
from rpmbuilder_tui.tabs.repo_tab import RepoTab
from rpmbuilder_tui.widgets.output_drawer import OutputDrawer

__all__ = ["RpmbuildApp", "RunnerProtocol"]

_logger = logging.getLogger(__name__)


class RunnerProtocol(Protocol):
    """Structural interface for async Ansible playbook runners."""

    async def run_playbook(
        self,
        playbook: str,
        *,
        extra_vars: Mapping[str, Any] | None = None,
        check_mode: bool = False,
        ee_mode: bool = False,
        tags: Sequence[str] | None = None,
        on_line: LineCallback | None = None,
        env: Mapping[str, str] | None = None,
    ) -> RunnerResult:
        """Execute a playbook and stream output lines."""
        ...


class RpmbuildApp(App[None]):
    """Textual TUI for the ``syncopated.rpmbuilder`` Ansible collection."""

    CSS_PATH = "styles.tcss"
    TITLE = "rpmbuilder-tui"
    BINDINGS = [
        ("c", "toggle_check_mode", "Check Mode"),
        ("e", "toggle_ee_mode", "EE Mode"),
        ("l", "toggle_output_drawer", "Logs"),
        ("x", "open_context_modal", "Context"),
        ("r", "refresh_all", "Refresh"),
        ("a", "add_package", "Add Pkg"),
        ("v", "validate_package", "Validate"),
        ("b", "bump_vendor_package", "Bump/Vendor"),
        ("p", "prune_sources", "Prune Src"),
        ("q", "quit", "Quit"),
    ]

    def __init__(
        self,
        context: AppContext,
        runner: RunnerProtocol | None = None,
        copr_client: CoprClientProtocol | None = None,
    ) -> None:
        """Initialize ``RpmbuildApp`` with resolved context and optional services.

        Args:
            context: Resolved ``AppContext``.
            runner: Optional injected playbook runner (defaults to ``AnsibleRunner``).
            copr_client: Optional injected COPR client (defaults to ``CoprReadClient``).
        """
        super().__init__()
        self.context = context
        self.runner: RunnerProtocol = runner or AnsibleRunner(
            collection_root=context.collection_root
        )
        self.copr_client: CoprClientProtocol = copr_client or CoprReadClient(
            collection_root=context.collection_root
        )

    def compose(self) -> ComposeResult:
        """Compose header, status bar, 3-tab workspace, output drawer, and footer."""
        yield Header()
        with Horizontal(id="status-bar"):
            yield Static("", id="status-context")
            yield Static("CHECK MODE", id="badge-check", classes="badge")
            yield Static("EE", id="badge-ee", classes="badge")
        with TabbedContent(initial="tab-packages", id="main-tabs"):
            with TabPane("Packages", id="tab-packages"):
                yield PackagesTab()
            with TabPane("COPR", id="tab-copr"):
                yield CoprTab()
            with TabPane("Repo & Tooling", id="tab-repo"):
                yield RepoTab()
        yield OutputDrawer(id="output-drawer", collapsed=True)
        yield Footer()

    def on_mount(self) -> None:
        """Populate initial status bar and all tab views."""
        self._sync_status_bar()
        self.action_refresh_all()

    def _sync_status_bar(self) -> None:
        copr_target = f"{self.context.copr_owner}/{self.context.copr_project}".strip("/") or "unset"
        status = f"Repo: {self.context.repo_dir}  |  COPR: {copr_target}"
        self.query_one("#status-context", Static).update(status)

        check_badge = self.query_one("#badge-check", Static)
        ee_badge = self.query_one("#badge-ee", Static)
        check_badge.set_class(self.context.check_mode, "active")
        ee_badge.set_class(self.context.ee_mode, "active")

    def _target_repo_dir(self) -> str:
        return "/app" if self.context.ee_mode else str(self.context.repo_dir)

    def _base_extra_vars(self) -> dict[str, Any]:
        return {
            "rpmbuilder_repo_dir": self._target_repo_dir(),
            "rpmbuilder_copr_owner": self.context.copr_owner,
            "rpmbuilder_copr_project": self.context.copr_project,
            "rpmbuilder_git_owner": self.context.git_owner,
            "rpmbuilder_git_repo": self.context.git_repo,
            "rpmbuilder_packager": self.context.packager,
        }

    async def _run_playbook(
        self,
        playbook: str,
        role_vars: Mapping[str, Any],
        *,
        force_check: bool | None = None,
    ) -> RunnerResult | None:
        drawer = self.query_one("#output-drawer", OutputDrawer)
        drawer.open_drawer()
        check = self.context.check_mode if force_check is None else force_check
        extra = {**self._base_extra_vars(), **role_vars}
        drawer.append_line(f"==> Running {playbook} (check={check}, ee={self.context.ee_mode})")

        try:
            result = await self.runner.run_playbook(
                playbook,
                extra_vars=extra,
                check_mode=check,
                ee_mode=self.context.ee_mode,
                on_line=drawer.append_line,
                env={"RPMBUILDER_REPO_DIR": str(self.context.repo_dir)},
            )
        except RunnerError as exc:
            _logger.error("Playbook execution failed: %s", exc)
            drawer.append_line(f"ERROR: {exc}")
            self.notify(str(exc), severity="error")
            return None

        drawer.append_line(f"==> Finished {playbook} with exit code {result.returncode}")
        self.action_refresh_all()
        return result

    def action_toggle_check_mode(self) -> None:
        """Toggle global Ansible Check Mode (``--check --diff``)."""
        self.context = self.context.model_copy(update={"check_mode": not self.context.check_mode})
        self._sync_status_bar()

    def action_toggle_ee_mode(self) -> None:
        """Toggle Execution Environment runner mode (``ansible-navigator``)."""
        self.context = self.context.model_copy(update={"ee_mode": not self.context.ee_mode})
        self._sync_status_bar()

    def action_toggle_output_drawer(self) -> None:
        """Toggle the collapsible Ansible output drawer."""
        self.query_one("#output-drawer", OutputDrawer).toggle()

    def action_refresh_all(self) -> None:
        """Refresh package discovery, COPR status/tables, and repo tooling."""
        self.query_one(PackagesTab).refresh_packages(self.context)
        self.query_one(CoprTab).refresh_copr(self.context, self.copr_client)
        self.query_one(RepoTab).refresh_repo(self.context)

    def action_open_context_modal(self) -> None:
        """Open the Context Switcher modal."""

        def _on_dismiss(updated: AppContext | None) -> None:
            if updated is None:
                return
            self.context = updated
            self._sync_status_bar()
            self.action_refresh_all()

        self.push_screen(ContextModal(self.context), callback=_on_dismiss)

    def action_add_package(self) -> None:
        """Open ``AddPackageModal`` and run ``playbooks/scaffold.yml``."""
        templates = list_scaffold_templates(self.context.collection_root)

        async def _on_dismiss(req: AddPackageRequest | None) -> None:
            if req is None:
                return
            await self._run_playbook(
                "scaffold.yml",
                {
                    "scaffold_repo_dir": self._target_repo_dir(),
                    "scaffold_package_name": req.package_name,
                    "scaffold_package_kind": req.template_kind,
                    "scaffold_sync_repo_files": req.sync_repo_files,
                    "scaffold_package_vars": req.package_vars,
                },
            )

        self.push_screen(AddPackageModal(templates), callback=_on_dismiss)

    async def action_validate_package(self) -> None:
        """Run ``playbooks/validate.yml`` for the selected package."""
        pkg_tab = self.query_one(PackagesTab)
        pkg = pkg_tab.selected_package()
        packages = [pkg.name] if pkg is not None else []
        await self._run_playbook(
            "validate.yml",
            {
                "validate_repo_dir": self._target_repo_dir(),
                "validate_packages": packages,
                "validate_run_lint": True,
                "validate_run_invariants": True,
                "validate_build_srpm": pkg_tab.build_srpm_enabled(),
            },
        )

    def action_bump_vendor_package(self) -> None:
        """Open ``BumpVendorModal`` and run ``playbooks/vendor.yml``."""
        pkg = self.query_one(PackagesTab).selected_package()
        if pkg is None:
            self.notify("No package selected", severity="warning")
            return

        async def _on_dismiss(req: BumpVendorRequest | None) -> None:
            if req is None:
                return
            await self._run_playbook(
                "vendor.yml",
                {
                    "vendor_repo_dir": self._target_repo_dir(),
                    "vendor_package_name": req.package_name,
                    "vendor_version": req.version,
                    "vendor_packager": req.packager,
                    "vendor_bump_enabled": req.bump_enabled,
                    "vendor_sources_enabled": req.sources_enabled,
                },
            )

        self.push_screen(
            BumpVendorModal(
                package_name=pkg.name,
                current_version=pkg.version,
                default_packager=self.context.packager,
            ),
            callback=_on_dismiss,
        )

    def action_prune_sources(self) -> None:
        """Confirm via ``ConfirmModal`` before pruning unused sources."""

        async def _on_confirm(choice: str | None) -> None:
            if not choice or choice == "cancel":
                return
            await self._run_playbook(
                "validate.yml",
                {
                    "validate_repo_dir": self._target_repo_dir(),
                    "validate_run_lint": False,
                    "validate_run_invariants": False,
                    "validate_prune_sources": True,
                },
                force_check=(choice == "check"),
            )

        self.push_screen(
            ConfirmModal(
                title="Prune Unused Sources",
                message="Remove untracked source tarballs from package directories?",
            ),
            callback=_on_confirm,
        )

    def _open_copr_project_modal(self) -> None:
        async def _on_dismiss(req: CoprProjectRequest | None) -> None:
            if req is None:
                return
            await self._run_playbook(
                "copr.yml",
                {
                    "copr_owner": req.owner,
                    "copr_project": req.project,
                    "copr_arches": req.chroots,
                    "copr_description": req.description,
                    "copr_setup_project": True,
                },
            )

        self.push_screen(
            CoprProjectModal(
                owner=self.context.copr_owner,
                project=self.context.copr_project,
            ),
            callback=_on_dismiss,
        )

    def _open_copr_package_modal(self, *, trigger_build: bool) -> None:
        pkg = self.query_one(PackagesTab).selected_package()
        defaults = [pkg.name] if pkg is not None else []

        async def _on_dismiss(req: CoprPackageRequest | None) -> None:
            if req is None:
                return
            await self._run_playbook(
                "copr.yml",
                {
                    "copr_packages": req.packages,
                    "copr_sync_packages": req.sync_packages,
                    "copr_trigger_build": req.trigger_build,
                    "copr_watch_build": req.watch_build,
                    "copr_git_owner": req.git_owner,
                    "copr_git_repo": req.git_repo,
                },
            )

        self.push_screen(
            CoprPackageModal(
                packages=defaults,
                sync_packages=not trigger_build,
                trigger_build=trigger_build,
                git_owner=self.context.git_owner or self.context.copr_owner,
                git_repo=self.context.git_repo or self.context.repo_dir.name,
            ),
            callback=_on_dismiss,
        )

    def _confirm_prune_builds(self) -> None:
        async def _on_confirm(choice: str | None) -> None:
            if not choice or choice == "cancel":
                return
            await self._run_playbook(
                "copr.yml",
                {"copr_prune_builds": True},
                force_check=(choice == "check"),
            )

        self.push_screen(
            ConfirmModal(
                title="Prune Old COPR Builds",
                message="Delete superseded COPR builds while keeping latest per package?",
            ),
            callback=_on_confirm,
        )

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        """Dispatch tab action button clicks."""
        btn_id = event.button.id or ""
        sync_actions = {
            "btn-pkg-add": self.action_add_package,
            "btn-pkg-bump": self.action_bump_vendor_package,
            "btn-pkg-prune": self.action_prune_sources,
            "btn-copr-project": self._open_copr_project_modal,
            "btn-copr-sync-pkgs": lambda: self._open_copr_package_modal(trigger_build=False),
            "btn-copr-trigger-build": lambda: self._open_copr_package_modal(trigger_build=True),
            "btn-copr-prune-builds": self._confirm_prune_builds,
        }
        if btn_id in sync_actions:
            sync_actions[btn_id]()
            return

        async_actions: dict[str, Callable[[], Awaitable[Any]]] = {
            "btn-pkg-validate": self.action_validate_package,
            "btn-copr-badges": lambda: self._run_playbook("copr.yml", {"copr_update_badges": True}),
            "btn-sync-repo": lambda: self._run_playbook(
                "scaffold.yml",
                {
                    "scaffold_repo_dir": self._target_repo_dir(),
                    "scaffold_sync_repo_files": True,
                },
            ),
            "btn-run-tooling": lambda: self._run_playbook(
                "tooling.yml",
                {
                    "tooling_repo_dir": self._target_repo_dir(),
                    "tooling_verify_ee": True,
                },
            ),
        }
        if btn_id in async_actions:
            await async_actions[btn_id]()
