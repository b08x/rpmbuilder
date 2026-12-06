from __future__ import annotations

from textual.widgets import DataTable, TabbedContent

from rpmbuilder_tui.app import RpmbuildApp
from rpmbuilder_tui.context import AppContext


async def test_repo_tab_lists_tools_and_runs_scaffold_and_tooling_playbooks(
    app_context: AppContext,
    fake_runner,
    fake_copr_connected,
) -> None:
    app = RpmbuildApp(context=app_context, runner=fake_runner, copr_client=fake_copr_connected)
    async with app.run_test(size=(120, 40)) as pilot:
        app.query_one("#main-tabs", TabbedContent).active = "tab-repo"
        await pilot.pause()

        tools_table = app.query_one("#tools-table", DataTable)
        assert tools_table.row_count >= 4

        await pilot.click("#btn-sync-repo")
        await pilot.pause()
        assert fake_runner.calls[-1]["playbook"] == "scaffold.yml"
        assert fake_runner.calls[-1]["extra_vars"]["scaffold_sync_repo_files"] is True

        await pilot.click("#btn-run-tooling")
        await pilot.pause()
        assert fake_runner.calls[-1]["playbook"] == "tooling.yml"
        assert fake_runner.calls[-1]["extra_vars"]["tooling_verify_ee"] is True
