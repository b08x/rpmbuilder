# Facts

- The TUI lives in tui/ as a uv-managed Python package (tui/pyproject.toml) exposing the rpmbuilder-tui console script with --repo-dir, --copr-owner, --copr-project, --ee, and --check flags.
- On startup, the app resolves context from CLI flags, environment variables (RPMBUILDER_REPO_DIR, COPR_OWNER, COPR_PROJECT), git remote metadata via plugins/module_utils/repo.py, and ~/.config/copr.
- An in-TUI context switcher modal allows changing the target repository directory or COPR owner/project without restarting the application.
- The workspace has three main tabs (Packages, COPR, Repo & Tooling) and a collapsible live Ansible output drawer that streams stdout/stderr from playbook runs.
- The Packages tab lists discovered packages in RPMBUILDER_REPO_DIR (name, version, release, template/type) using plugins/module_utils/ and supports Add Package (picking from the 12 scaffold templates), Validate, Bump & Vendor, and Prune Sources.
- The COPR tab lists COPR projects for the active owner, supports creating or updating a project (chroots, description, instructions), managing SCM packages and triggering builds, pruning old builds, and syncing badges.
- The Repo & Tooling tab initializes or syncs repo-level scaffolding (.copr/Makefile, .githooks, .github/workflows) and runs tooling / Execution Environment diagnostics.
- Mutating operations execute via the collection's playbooks (ansible-playbook by default, or ansible-navigator EE when --ee or the in-TUI EE toggle is active), never duplicating role logic in the TUI.
- Global Check Mode (--check --diff) defaults to OFF and can be toggled with a keybinding (c) with a visible status badge; destructive bulk actions (Prune Sources, Prune Builds) always open a confirmation modal with a Dry-run first option.
- When ~/.config/copr is missing or COPR is unreachable, the COPR tab shows a non-fatal status banner and disables COPR mutations while keeping Packages and Repo & Tooling fully functional.
- All TUI screens, modals, and runner integrations are covered by headless pytest tests using Textual Pilot (app.run_test()) against temporary fixture repos and mocked COPR/Ansible runners.
