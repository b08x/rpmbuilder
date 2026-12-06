from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from textual.widgets import Input, RichLog, Static, TabbedContent

from rpmbuilder_tui import cli
from rpmbuilder_tui.app import RpmbuildApp
from rpmbuilder_tui.context import AppContext
from rpmbuilder_tui.modals.bump_vendor_modal import BumpVendorModal
from rpmbuilder_tui.modals.confirm_modal import ConfirmModal
from rpmbuilder_tui.modals.context_modal import ContextModal
from rpmbuilder_tui.services.runner import RunnerError
from rpmbuilder_tui.widgets.output_drawer import OutputDrawer


async def test_app_shell_tabs_and_keybinding_toggles(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        tabs = app.query_one("#main-tabs", TabbedContent)
        assert tabs.active == "tab-packages"

        check_badge = app.query_one("#badge-check", Static)
        ee_badge = app.query_one("#badge-ee", Static)
        drawer = app.query_one("#output-drawer", OutputDrawer)

        assert not app.context.check_mode
        assert not check_badge.has_class("active")
        assert not app.context.ee_mode
        assert not ee_badge.has_class("active")
        assert drawer.has_class("collapsed")

        await pilot.press("c")
        assert app.context.check_mode
        assert check_badge.has_class("active")

        await pilot.press("e")
        assert app.context.ee_mode
        assert ee_badge.has_class("active")

        await pilot.press("l")
        assert not drawer.has_class("collapsed")

        await pilot.press("l")
        assert drawer.has_class("collapsed")


async def test_context_switcher_modal_updates_app_context(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
    tmp_path: Path,
) -> None:
    new_repo = tmp_path / "other-repo"
    (new_repo / "packages" / "gamma").mkdir(parents=True)
    (new_repo / "packages" / "gamma" / "gamma.spec").write_text(
        "Name: gamma\nVersion: 0.2.0\nRelease: 1\nSummary: Gamma\n",
        encoding="utf-8",
    )

    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("x")
        await pilot.pause()
        assert isinstance(app.screen, ContextModal)

        app.screen.query_one("#ctx-repo-dir", Input).value = str(new_repo)
        app.screen.query_one("#ctx-copr-owner", Input).value = "newowner"
        app.screen.query_one("#ctx-copr-project", Input).value = "newproj"
        await pilot.click("#context-apply")
        await pilot.pause()

        assert app.context.repo_dir == new_repo.resolve()
        assert app.context.copr_owner == "newowner"
        assert app.context.copr_project == "newproj"
        status_text = str(app.query_one("#status-context", Static).content)
        assert "newowner/newproj" in status_text


async def test_confirm_modal_returns_selected_choice(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    results: list[str | None] = []

    async with app.run_test(size=(120, 40)) as pilot:
        app.push_screen(
            ConfirmModal(title="Confirm Action", message="Proceed?"),
            callback=results.append,
        )
        await pilot.pause()
        assert isinstance(app.screen, ConfirmModal)
        await pilot.click("#confirm-check")
        await pilot.pause()

        assert results == ["check"]


async def test_output_drawer_appends_lines(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("l")
        drawer = app.query_one("#output-drawer", OutputDrawer)
        drawer.append_line("TASK [validate] ***")
        await pilot.pause()
        rich_log = drawer.query_one("#output-log", RichLog)
        assert len(rich_log.lines) >= 1


def test_cli_main_launches_rpmbuilder_app(tmp_path: Path) -> None:
    fake_app = MagicMock()
    with patch("rpmbuilder_tui.cli.RpmbuildApp", return_value=fake_app) as app_cls:
        exit_code = cli.main(
            [
                "--repo-dir",
                str(tmp_path),
                "--copr-owner",
                "alice",
                "--copr-project",
                "tools",
                "--ee",
                "--check",
            ]
        )
    assert exit_code == 0
    app_cls.assert_called_once()
    passed_ctx = app_cls.call_args.kwargs["context"]
    assert passed_ctx.copr_owner == "alice"
    assert passed_ctx.copr_project == "tools"
    assert passed_ctx.ee_mode is True
    assert passed_ctx.check_mode is True
    fake_app.run.assert_called_once_with()


@pytest.mark.parametrize("cancel_action", ["#context-cancel", "escape"])
async def test_context_switcher_modal_cancel_preserves_context(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
    cancel_action: str,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        original = app.context
        await pilot.press("x")
        await pilot.pause()
        assert isinstance(app.screen, ContextModal)

        app.screen.query_one("#ctx-copr-owner", Input).value = "changed-owner"
        if cancel_action == "escape":
            await pilot.press("escape")
        else:
            await pilot.click(cancel_action)
        await pilot.pause()

        assert not isinstance(app.screen, ContextModal)
        assert app.context == original


async def test_context_switcher_modal_blank_repo_dir_keeps_existing(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        original_repo = app.context.repo_dir
        await pilot.press("x")
        await pilot.pause()
        assert isinstance(app.screen, ContextModal)

        app.screen.query_one("#ctx-repo-dir", Input).value = "   "
        app.screen.query_one("#ctx-packager", Input).value = "  New Packager  "
        await pilot.click("#context-apply")
        await pilot.pause()

        assert app.context.repo_dir == original_repo
        assert app.context.packager == "New Packager"


async def test_run_playbook_runner_error_logs_to_drawer_without_crashing(
    app_context: AppContext,
    fake_copr_connected,
) -> None:
    class _FailingRunner:
        async def run_playbook(self, *_args: Any, **_kwargs: Any) -> Any:
            raise RunnerError("ansible-playbook not found")

    app = RpmbuildApp(
        context=app_context,
        runner=_FailingRunner(),
        copr_client=fake_copr_connected,
    )
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("v")
        await pilot.pause()

        drawer = app.query_one("#output-drawer", OutputDrawer)
        assert not drawer.has_class("collapsed")
        rich_log = drawer.query_one("#output-log", RichLog)
        rendered = "\n".join(str(line.text) for line in rich_log.lines)
        assert "ERROR: ansible-playbook not found" in rendered


async def test_empty_repo_bump_and_validate_edge_cases(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
    tmp_path: Path,
) -> None:
    empty_repo = tmp_path / "empty-repo"
    empty_repo.mkdir()
    ctx = app_context.model_copy(update={"repo_dir": empty_repo})

    app = RpmbuildApp(context=ctx, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("b")
        await pilot.pause()
        assert not isinstance(app.screen, BumpVendorModal)
        assert fake_runner.calls == []

        await pilot.press("v")
        await pilot.pause()
        assert len(fake_runner.calls) == 1
        assert fake_runner.calls[0]["playbook"] == "validate.yml"
        assert fake_runner.calls[0]["extra_vars"]["validate_packages"] == []


@pytest.mark.parametrize("ee_mode", [False, True])
async def test_run_playbook_maps_repo_dir_and_passes_env_for_ee_mode(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
    ee_mode: bool,
) -> None:
    ctx = app_context.model_copy(update={"ee_mode": ee_mode})
    app = RpmbuildApp(context=ctx, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("v")
        await pilot.pause()

        assert len(fake_runner.calls) == 1
        call = fake_runner.calls[0]
        assert call["ee_mode"] is ee_mode
        expected_repo_var = "/app" if ee_mode else str(ctx.repo_dir)
        assert call["extra_vars"]["rpmbuilder_repo_dir"] == expected_repo_var
        assert call["extra_vars"]["validate_repo_dir"] == expected_repo_var
        assert call["env"] == {"RPMBUILDER_REPO_DIR": str(ctx.repo_dir)}


@pytest.mark.parametrize("ee_mode", [False, True])
async def test_repo_tab_buttons_map_role_repo_dir_for_ee_mode(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
    ee_mode: bool,
) -> None:
    ctx = app_context.model_copy(update={"ee_mode": ee_mode})
    app = RpmbuildApp(context=ctx, runner=fake_runner, copr_client=fake_copr_connected)
    expected_repo_var = "/app" if ee_mode else str(ctx.repo_dir)
    expected_env = {"RPMBUILDER_REPO_DIR": str(ctx.repo_dir)}

    async with app.run_test(size=(120, 40)) as pilot:
        app.query_one("#main-tabs", TabbedContent).active = "tab-repo"
        await pilot.pause()

        await pilot.click("#btn-sync-repo")
        await pilot.pause()
        sync_call = fake_runner.calls[-1]
        assert sync_call["playbook"] == "scaffold.yml"
        assert sync_call["extra_vars"]["rpmbuilder_repo_dir"] == expected_repo_var
        assert sync_call["extra_vars"]["scaffold_repo_dir"] == expected_repo_var
        assert sync_call["env"] == expected_env

        await pilot.click("#btn-run-tooling")
        await pilot.pause()
        tooling_call = fake_runner.calls[-1]
        assert tooling_call["playbook"] == "tooling.yml"
        assert tooling_call["extra_vars"]["rpmbuilder_repo_dir"] == expected_repo_var
        assert tooling_call["extra_vars"]["tooling_repo_dir"] == expected_repo_var
        assert tooling_call["env"] == expected_env
