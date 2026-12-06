from __future__ import annotations

import pytest
from textual.widgets import Button, Checkbox, DataTable, Input, Static, TabbedContent

from rpmbuilder_tui.app import RpmbuildApp
from rpmbuilder_tui.context import AppContext
from rpmbuilder_tui.modals.confirm_modal import ConfirmModal
from rpmbuilder_tui.modals.copr_package_modal import CoprPackageModal
from rpmbuilder_tui.modals.copr_project_modal import CoprProjectModal
from rpmbuilder_tui.services.copr_client import (
    CoprBuildSummary,
    CoprClientError,
    CoprPackageSummary,
    CoprProjectSummary,
    CoprStatus,
)


async def test_copr_tab_connected_populates_tables_and_runs_actions(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        app.query_one("#main-tabs", TabbedContent).active = "tab-copr"
        await pilot.pause()

        banner = app.query_one("#copr-status-banner", Static)
        assert not banner.has_class("warning")

        assert app.query_one("#copr-projects-table", DataTable).row_count == 1
        assert app.query_one("#copr-packages-table", DataTable).row_count == 1
        assert app.query_one("#copr-builds-table", DataTable).row_count == 1

        # Create / Update Project modal
        await pilot.click("#btn-copr-project")
        await pilot.pause()
        assert isinstance(app.screen, CoprProjectModal)
        app.screen.query_one("#copr-proj-chroots", Input).value = "fedora-rawhide-x86_64"
        await pilot.click("#copr-proj-submit")
        await pilot.pause()

        assert fake_runner.calls[-1]["playbook"] == "copr.yml"
        assert fake_runner.calls[-1]["extra_vars"]["copr_setup_project"] is True

        # Sync Packages / Trigger Build modal
        await pilot.click("#btn-copr-sync-pkgs")
        await pilot.pause()
        assert isinstance(app.screen, CoprPackageModal)
        await pilot.click("#copr-pkg-submit")
        await pilot.pause()

        assert fake_runner.calls[-1]["playbook"] == "copr.yml"
        assert fake_runner.calls[-1]["extra_vars"]["copr_sync_packages"] is True

        # Prune Builds -> ConfirmModal -> Dry-run First
        await pilot.click("#btn-copr-prune-builds")
        await pilot.pause()
        assert isinstance(app.screen, ConfirmModal)
        await pilot.click("#confirm-check")
        await pilot.pause()

        assert fake_runner.calls[-1]["playbook"] == "copr.yml"
        assert fake_runner.calls[-1]["extra_vars"]["copr_prune_builds"] is True
        assert fake_runner.calls[-1]["check_mode"] is True

        # Sync Badges
        await pilot.click("#btn-copr-badges")
        await pilot.pause()
        assert fake_runner.calls[-1]["playbook"] == "copr.yml"
        assert fake_runner.calls[-1]["extra_vars"]["copr_update_badges"] is True


async def test_copr_tab_offline_shows_banner_and_disables_mutations(
    app_context: AppContext,
    fake_runner,
    fake_copr_offline,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_offline)
    async with app.run_test(size=(120, 40)) as pilot:
        app.query_one("#main-tabs", TabbedContent).active = "tab-copr"
        await pilot.pause()

        banner = app.query_one("#copr-status-banner", Static)
        assert banner.has_class("warning")
        assert "COPR config not found" in str(banner.content)

        for btn_id in (
            "#btn-copr-project",
            "#btn-copr-sync-pkgs",
            "#btn-copr-trigger-build",
            "#btn-copr-prune-builds",
            "#btn-copr-badges",
        ):
            assert app.query_one(btn_id, Button).disabled is True

        # Packages tab remains functional
        app.query_one("#main-tabs", TabbedContent).active = "tab-packages"
        await pilot.pause()
        assert app.query_one("#packages-table", DataTable).row_count == 2


@pytest.mark.parametrize(
    ("action", "expected_calls", "expected_check"),
    [
        ("#confirm-cancel", 0, None),
        ("escape", 0, None),
        ("#confirm-live", 1, False),
    ],
)
async def test_copr_tab_prune_builds_cancel_and_live_flows(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
    action: str,
    expected_calls: int,
    expected_check: bool | None,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        app.query_one("#main-tabs", TabbedContent).active = "tab-copr"
        await pilot.pause()

        await pilot.click("#btn-copr-prune-builds")
        await pilot.pause()
        assert isinstance(app.screen, ConfirmModal)

        if action == "escape":
            await pilot.press("escape")
        else:
            await pilot.click(action)
        await pilot.pause()

        assert len(fake_runner.calls) == expected_calls
        if expected_calls:
            assert fake_runner.calls[0]["playbook"] == "copr.yml"
            assert fake_runner.calls[0]["extra_vars"]["copr_prune_builds"] is True
            assert fake_runner.calls[0]["check_mode"] is expected_check


async def test_copr_tab_trigger_build_and_modal_cancellations(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        app.query_one("#main-tabs", TabbedContent).active = "tab-copr"
        await pilot.pause()

        # Cancel CoprProjectModal via button
        await pilot.click("#btn-copr-project")
        await pilot.pause()
        assert isinstance(app.screen, CoprProjectModal)
        await pilot.click("#copr-proj-cancel")
        await pilot.pause()
        assert fake_runner.calls == []

        # Cancel CoprPackageModal via Escape
        await pilot.click("#btn-copr-trigger-build")
        await pilot.pause()
        assert isinstance(app.screen, CoprPackageModal)
        await pilot.press("escape")
        await pilot.pause()
        assert fake_runner.calls == []

        # Submit Trigger Build with watch_build=True and custom comma-separated packages
        await pilot.click("#btn-copr-trigger-build")
        await pilot.pause()
        assert isinstance(app.screen, CoprPackageModal)
        app.screen.query_one("#copr-pkg-names", Input).value = "alpha, , beta"
        app.screen.query_one("#copr-pkg-watch", Checkbox).value = True
        await pilot.click("#copr-pkg-submit")
        await pilot.pause()

        assert len(fake_runner.calls) == 1
        extra = fake_runner.calls[0]["extra_vars"]
        assert extra["copr_packages"] == ["alpha", "beta"]
        assert extra["copr_sync_packages"] is False
        assert extra["copr_trigger_build"] is True
        assert extra["copr_watch_build"] is True


async def test_copr_tab_project_modal_strips_empty_chroots(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        app.query_one("#main-tabs", TabbedContent).active = "tab-copr"
        await pilot.pause()

        await pilot.click("#btn-copr-project")
        await pilot.pause()
        assert isinstance(app.screen, CoprProjectModal)
        app.screen.query_one("#copr-proj-chroots", Input).value = (
            "fedora-rawhide-x86_64, , fedora-41-x86_64,"
        )
        app.screen.query_one("#copr-proj-desc", Input).value = "  Custom desc  "
        await pilot.click("#copr-proj-submit")
        await pilot.pause()

        extra = fake_runner.calls[-1]["extra_vars"]
        assert extra["copr_arches"] == ["fedora-rawhide-x86_64", "fedora-41-x86_64"]
        assert extra["copr_description"] == "Custom desc"


async def test_copr_tab_query_error_falls_back_to_offline_state(
    app_context: AppContext,
    fake_runner,
) -> None:
    class _ErrorCoprClient:
        def check_status(self, owner: str) -> CoprStatus:
            return CoprStatus(available=True, reason="connected", owner=owner)

        def list_projects(self, owner: str) -> list[CoprProjectSummary]:
            raise CoprClientError("COPR API timeout")

        def list_packages(self, owner: str, project: str) -> list[CoprPackageSummary]:
            return []

        def list_builds(self, owner: str, project: str, limit: int = 25) -> list[CoprBuildSummary]:
            return []

    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=_ErrorCoprClient())
    async with app.run_test(size=(120, 40)) as pilot:
        app.query_one("#main-tabs", TabbedContent).active = "tab-copr"
        await pilot.pause()

        banner = app.query_one("#copr-status-banner", Static)
        assert banner.has_class("warning")
        assert "COPR API timeout" in str(banner.content)
        assert app.query_one("#btn-copr-badges", Button).disabled is True


async def test_copr_tab_empty_owner_or_project_skips_child_queries(
    app_context: AppContext,
    fake_runner,
) -> None:
    calls: list[str] = []

    class _TrackingCoprClient:
        def check_status(self, owner: str) -> CoprStatus:
            return CoprStatus(available=True, reason="connected", owner=owner)

        def list_projects(self, owner: str) -> list[CoprProjectSummary]:
            calls.append(f"projects:{owner}")
            return []

        def list_packages(self, owner: str, project: str) -> list[CoprPackageSummary]:
            calls.append(f"packages:{owner}/{project}")
            return []

        def list_builds(self, owner: str, project: str, limit: int = 25) -> list[CoprBuildSummary]:
            calls.append(f"builds:{owner}/{project}")
            return []

    no_owner_ctx = app_context.model_copy(update={"copr_owner": "", "copr_project": ""})
    app = RpmbuildApp(context=no_owner_ctx, runner=fake_runner, copr_client=_TrackingCoprClient())
    async with app.run_test(size=(120, 40)) as pilot:
        app.query_one("#main-tabs", TabbedContent).active = "tab-copr"
        await pilot.pause()

        banner = app.query_one("#copr-status-banner", Static)
        assert "(no project)" in str(banner.content)
        assert calls == []


async def test_copr_package_modal_rejects_empty_packages(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        app.query_one("#main-tabs", TabbedContent).active = "tab-copr"
        await pilot.pause()

        await pilot.click("#btn-copr-sync-pkgs")
        await pilot.pause()
        assert isinstance(app.screen, CoprPackageModal)

        app.screen.query_one("#copr-pkg-names", Input).value = " , "
        await pilot.click("#copr-pkg-submit")
        await pilot.pause()

        assert isinstance(app.screen, CoprPackageModal)
        err = app.screen.query_one("#copr-pkg-error", Static)
        assert str(err.content).strip() != ""
        assert fake_runner.calls == []


@pytest.mark.parametrize(
    ("git_owner", "git_repo"),
    [
        ("", "demo-repo"),
        ("testowner", ""),
    ],
)
async def test_copr_package_modal_requires_git_owner_and_repo_when_syncing(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
    git_owner: str,
    git_repo: str,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        app.query_one("#main-tabs", TabbedContent).active = "tab-copr"
        await pilot.pause()

        await pilot.click("#btn-copr-sync-pkgs")
        await pilot.pause()
        assert isinstance(app.screen, CoprPackageModal)

        app.screen.query_one("#copr-pkg-git-owner", Input).value = git_owner
        app.screen.query_one("#copr-pkg-git-repo", Input).value = git_repo
        await pilot.click("#copr-pkg-submit")
        await pilot.pause()

        assert isinstance(app.screen, CoprPackageModal)
        err = app.screen.query_one("#copr-pkg-error", Static)
        assert str(err.content).strip() != ""
        assert fake_runner.calls == []


async def test_copr_package_modal_allows_empty_git_owner_repo_when_not_syncing(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        app.query_one("#main-tabs", TabbedContent).active = "tab-copr"
        await pilot.pause()

        await pilot.click("#btn-copr-trigger-build")
        await pilot.pause()
        assert isinstance(app.screen, CoprPackageModal)

        app.screen.query_one("#copr-pkg-git-owner", Input).value = ""
        app.screen.query_one("#copr-pkg-git-repo", Input).value = ""
        await pilot.click("#copr-pkg-submit")
        await pilot.pause()

        assert len(fake_runner.calls) == 1
        extra = fake_runner.calls[0]["extra_vars"]
        assert extra["copr_packages"] == ["alpha"]
        assert extra["copr_sync_packages"] is False
        assert extra["copr_trigger_build"] is True
        assert extra["copr_git_owner"] == ""
        assert extra["copr_git_repo"] == ""


async def test_copr_package_modal_defaults_git_owner_and_repo_from_context(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
) -> None:
    fallback_ctx = app_context.model_copy(
        update={"git_owner": "", "git_repo": "", "copr_owner": "fallback-owner"}
    )
    app = RpmbuildApp(context=fallback_ctx, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        app.query_one("#main-tabs", TabbedContent).active = "tab-copr"
        await pilot.pause()

        await pilot.click("#btn-copr-sync-pkgs")
        await pilot.pause()
        assert isinstance(app.screen, CoprPackageModal)
        assert app.screen.query_one("#copr-pkg-git-owner", Input).value == "fallback-owner"
        assert app.screen.query_one("#copr-pkg-git-repo", Input).value == fallback_ctx.repo_dir.name

        await pilot.click("#copr-pkg-submit")
        await pilot.pause()

        extra = fake_runner.calls[-1]["extra_vars"]
        assert extra["copr_git_owner"] == "fallback-owner"
        assert extra["copr_git_repo"] == fallback_ctx.repo_dir.name
