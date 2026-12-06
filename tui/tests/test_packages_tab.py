from __future__ import annotations

import pytest
from textual.widgets import DataTable, Input, Select

from rpmbuilder_tui.app import RpmbuildApp
from rpmbuilder_tui.context import AppContext
from rpmbuilder_tui.modals.add_package_modal import AddPackageModal
from rpmbuilder_tui.modals.bump_vendor_modal import BumpVendorModal
from rpmbuilder_tui.modals.confirm_modal import ConfirmModal


async def test_packages_tab_populates_discovered_packages(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test():
        table = app.query_one("#packages-table", DataTable)
        assert table.row_count == 2
        row0 = table.get_row_at(0)
        row1 = table.get_row_at(1)
        assert row0[0] == "alpha"
        assert row0[1] == "1.0.0"
        assert row1[0] == "beta"
        assert row1[3] == "rust"


async def test_add_package_modal_lists_all_twelve_templates_and_runs_scaffold(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("a")
        await pilot.pause()
        assert isinstance(app.screen, AddPackageModal)

        select = app.screen.query_one("#add-pkg-template", Select)
        assert len(app.screen.templates) == 12

        app.screen.query_one("#add-pkg-name", Input).value = "mytool"
        select.value = "rust"
        app.screen.query_one("#add-pkg-summary", Input).value = "My Rust tool"
        await pilot.click("#add-pkg-submit")
        await pilot.pause()

        assert len(fake_runner.calls) == 1
        call = fake_runner.calls[0]
        assert call["playbook"] == "scaffold.yml"
        assert call["extra_vars"]["scaffold_package_name"] == "mytool"
        assert call["extra_vars"]["scaffold_package_kind"] == "rust"
        assert call["extra_vars"]["scaffold_sync_repo_files"] is False
        assert call["extra_vars"]["scaffold_package_vars"]["summary"] == "My Rust tool"


async def test_validate_selected_package_runs_validate_playbook(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("v")
        await pilot.pause()

        assert len(fake_runner.calls) == 1
        call = fake_runner.calls[0]
        assert call["playbook"] == "validate.yml"
        assert call["extra_vars"]["validate_packages"] == ["alpha"]
        assert call["extra_vars"]["validate_run_lint"] is True
        assert call["extra_vars"]["validate_run_invariants"] is True


async def test_bump_vendor_modal_runs_vendor_playbook(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("b")
        await pilot.pause()
        assert isinstance(app.screen, BumpVendorModal)

        app.screen.query_one("#bv-version", Input).value = "1.1.0"
        await pilot.click("#bv-submit")
        await pilot.pause(0.1)

        assert len(fake_runner.calls) == 1
        call = fake_runner.calls[0]
        assert call["playbook"] == "vendor.yml"
        assert call["extra_vars"]["vendor_package_name"] == "alpha"
        assert call["extra_vars"]["vendor_version"] == "1.1.0"
        assert call["extra_vars"]["vendor_bump_enabled"] is True
        assert call["extra_vars"]["vendor_sources_enabled"] is True


@pytest.mark.parametrize(
    ("button_id", "expected_calls", "expected_check"),
    [
        ("#confirm-cancel", 0, None),
        ("#confirm-check", 1, True),
        ("#confirm-live", 1, False),
    ],
)
async def test_prune_sources_confirmation_flow(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
    button_id: str,
    expected_calls: int,
    expected_check: bool | None,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("p")
        await pilot.pause()
        assert isinstance(app.screen, ConfirmModal)

        await pilot.click(button_id)
        await pilot.pause()

        assert len(fake_runner.calls) == expected_calls
        if expected_calls:
            call = fake_runner.calls[0]
            assert call["playbook"] == "validate.yml"
            assert call["extra_vars"]["validate_prune_sources"] is True
            assert call["check_mode"] is expected_check


async def test_add_package_modal_empty_name_url_and_cancel(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("a")
        await pilot.pause()
        assert isinstance(app.screen, AddPackageModal)

        app.screen.query_one("#add-pkg-name", Input).value = "url-pkg"
        app.screen.query_one("#add-pkg-url", Input).value = "https://example.com/url-pkg"
        await pilot.click("#add-pkg-submit")
        await pilot.pause()
        assert len(fake_runner.calls) == 1
        assert (
            fake_runner.calls[0]["extra_vars"]["scaffold_package_vars"]["url"]
            == "https://example.com/url-pkg"
        )

        await pilot.press("a")
        await pilot.pause()
        assert isinstance(app.screen, AddPackageModal)
        await pilot.click("#add-pkg-submit")
        await pilot.pause()
        assert isinstance(app.screen, AddPackageModal)
        assert len(fake_runner.calls) == 1

        await pilot.click("#add-pkg-cancel")
        await pilot.pause()
        assert not isinstance(app.screen, AddPackageModal)
        assert len(fake_runner.calls) == 1
