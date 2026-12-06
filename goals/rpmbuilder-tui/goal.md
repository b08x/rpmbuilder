# Goal: Textual TUI for `syncopated.rpmbuilder`

Build a `uv`-managed Textual TUI (`tui/`, console script `rpmbuilder-tui`) for the `syncopated.rpmbuilder` Ansible collection that lets users add and manage RPM packages, manage COPR projects/builds, and run repo-level scaffolding and tooling diagnostics. It reuses `plugins/module_utils/` for fast read-only discovery and delegates all mutations to the collection's playbooks (`ansible-playbook` or `ansible-navigator` EE) with global Check Mode and graceful offline/missing-COPR handling.

## References

- **Shared Understanding:** [facts.md](facts.md) (provenance in [facts.meta.json](facts.meta.json))
- **Execution Plan:** [plan.md](plan.md)

## Done Condition

All 11 accepted facts in [facts.md](facts.md) are implemented across `tui/`, `uv run --project tui rpmbuilder-tui --help` succeeds, and the full headless `pytest` (Textual Pilot), `ruff check`, and `pyright` suites pass cleanly without mutating `localhost` or requiring live COPR access.
