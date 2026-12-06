# Execution Plan: Textual TUI for `syncopated.rpmbuilder`

## Solution Approach

Build a `uv`-managed Python package in `tui/` (`tui/pyproject.toml`, `tui/src/rpmbuilder_tui/`) that provides a 3-tab Textual TUI (`Packages`, `COPR`, `Repo & Tooling`) with a collapsible live Ansible output drawer, global Check Mode (`c`) and EE runner toggles, and an in-TUI context switcher modal.

- **Read-only discovery & state** reuse `plugins/module_utils/` (`repo.py`, `spec.py`, `copr_api.py`) directly in Python (with graceful fallback when `python3-copr`, `python3-specfile`, or `~/.config/copr` are absent).
- **Mutating operations** delegate strictly to the collection's playbooks (`playbooks/{scaffold,validate,vendor,copr,tooling}.yml`) via `ansible-playbook` (default) or `ansible-navigator run ... --mode stdout` (`--ee`), passing role variables via `-e` JSON extra-vars so no role logic is duplicated in the TUI.

## Ordered Steps

### Step 1: Package & CLI Skeleton (`tui/`)
- **Touches:** `tui/pyproject.toml`, `tui/src/rpmbuilder_tui/__init__.py`, `tui/src/rpmbuilder_tui/cli.py`, `tui/src/rpmbuilder_tui/context.py`
- **Details:**
  - Create `uv` package with `textual`, `pydantic` (for config/state models), and dev dependencies (`pytest`, `pytest-asyncio`, `ruff`, `pyright`).
  - Expose console script `rpmbuilder-tui` accepting `--repo-dir`, `--copr-owner`, `--copr-project`, `--ee`, `--check`.
  - Implement `AppContext` resolution from CLI flags -> env vars (`RPMBUILDER_REPO_DIR`, `COPR_OWNER`, `COPR_PROJECT`, `GITHUB_OWNER`, `GITHUB_REPO`, `RPMBUILDER_PACKAGER`) -> `repo.parse_git_remote()` -> `~/.config/copr` INI parsing (for default COPR owner, non-fatal if missing).
- **Verification:**
  - `uv run --project tui rpmbuilder-tui --help` exits 0 and prints all 5 flags.
  - `uv run --project tui pytest tui/tests/test_context.py` passes.

### Step 2: Services Layer (Discovery, COPR Read Client, Ansible Subprocess Runner)
- **Touches:** `tui/src/rpmbuilder_tui/services/__init__.py`, `tui/src/rpmbuilder_tui/services/discovery.py`, `tui/src/rpmbuilder_tui/services/copr_client.py`, `tui/src/rpmbuilder_tui/services/runner.py`
- **Details:**
  - `discovery.py`: Uses `plugins/module_utils/repo.py` (`discover_package_dirs`) and `spec.py` (`query_spec_tags` / `load_spec` with regex fallback when `rpmspec`/`specfile` unavailable) to return typed `PackageInfo` records and list the 12 scaffold templates from `roles/scaffold/defaults/main.yml` / `roles/scaffold/templates/*.spec.j2`.
  - `copr_client.py`: Wraps `plugins/module_utils/copr_api.py` (`create_copr_client`, `get_project_safe`, `get_package_safe`) plus project/package/build listing; returns a structured `CoprStatus(available, reason, ...)` when `~/.config/copr` is missing or COPR is unreachable.
  - `runner.py`: Async `AnsibleRunner` streaming stdout/stderr lines from `ansible-playbook` or `ansible-navigator run` (with `--check --diff` when Check Mode is ON) and returning exit code + command summary.
- **Verification:**
  - `uv run --project tui pytest tui/tests/test_discovery.py tui/tests/test_copr_client.py tui/tests/test_runner.py` passes with fixture repos and mocked subprocesses/COPR SDK.

### Step 3: Core App Shell, Keybindings, Context Switcher & Output Drawer
- **Touches:** `tui/src/rpmbuilder_tui/app.py`, `tui/src/rpmbuilder_tui/widgets/output_drawer.py`, `tui/src/rpmbuilder_tui/modals/context_modal.py`, `tui/src/rpmbuilder_tui/modals/confirm_modal.py`, `tui/src/rpmbuilder_tui/styles.tcss`
- **Details:**
  - `RpmbuildApp` with `Header`, `TabbedContent` (`Packages`, `COPR`, `Repo & Tooling`), `OutputDrawer` (collapsible `RichLog` streaming runner output), and `Footer` / status bar showing active repo, COPR `owner/project`, `CHECK MODE` badge, and `EE` badge.
  - Global bindings: `c` (toggle Check Mode), `e` (toggle EE runner), `l` (toggle Output Drawer), `x` (open Context Switcher modal), `r` (refresh), `q` (quit).
  - `ConfirmModal` for destructive bulk actions (`Prune Sources`, `Prune Builds`) offering **Run Live**, **Dry-run First (`--check`)**, and **Cancel**.
- **Verification:**
  - `uv run --project tui pytest tui/tests/test_app_shell.py` (Textual Pilot `app.run_test()`) verifies tab switching, `c` check-mode badge toggle, `l` drawer toggle, and context switcher updates.

### Step 4: Packages Tab & Package Action Modals
- **Touches:** `tui/src/rpmbuilder_tui/tabs/packages_tab.py`, `tui/src/rpmbuilder_tui/modals/add_package_modal.py`, `tui/src/rpmbuilder_tui/modals/bump_vendor_modal.py`
- **Details:**
  - `DataTable` of discovered packages (`name`, `version`, `release`, `spec_path`).
  - **Add Package (`a`)**: Modal with package name, template selector (all 12 `scaffold_template_kinds`), and optional `scaffold_package_vars` fields; invokes `playbooks/scaffold.yml` with `scaffold_sync_repo_files: false` (or configurable).
  - **Validate (`v`)**: Runs `playbooks/validate.yml` on selected package(s) (`validate_run_lint`, `validate_run_invariants`, optional `validate_build_srpm`).
  - **Bump & Vendor (`b`)**: Modal for version, `vendor_bump_enabled`, `vendor_sources_enabled`, `vendor_packager`; runs `playbooks/vendor.yml`.
  - **Prune Sources (`p`)**: Opens `ConfirmModal`, then runs `playbooks/validate.yml` with `validate_prune_sources: true`.
- **Verification:**
  - `uv run --project tui pytest tui/tests/test_packages_tab.py` verifies table population, Add Package modal (all 12 templates), Validate, Bump/Vendor, and Prune Sources confirmation flow with mocked runner.

### Step 5: COPR Tab, Project/Package Modals & Degraded Offline State
- **Touches:** `tui/src/rpmbuilder_tui/tabs/copr_tab.py`, `tui/src/rpmbuilder_tui/modals/copr_project_modal.py`, `tui/src/rpmbuilder_tui/modals/copr_package_modal.py`
- **Details:**
  - Displays non-fatal warning banner and disables COPR mutation buttons when `~/.config/copr` is missing or COPR is unreachable.
  - Sub-views/tables for **Projects** (list for `copr_owner`, **Create/Update Project** modal setting chroots/arches via `playbooks/copr.yml` `copr_setup_project: true`), **SCM Packages** (**Sync Packages** / **Trigger Build**), **Recent Builds** (**Prune Builds** via `ConfirmModal`), and **Sync Badges** (`copr_update_badges: true`).
- **Verification:**
  - `uv run --project tui pytest tui/tests/test_copr_tab.py` verifies both connected (mocked COPR client) and missing-config degraded states.

### Step 6: Repo & Tooling Tab + End-to-End Quality Checks
- **Touches:** `tui/src/rpmbuilder_tui/tabs/repo_tab.py`, `tui/tests/conftest.py`
- **Details:**
  - Repo-level actions: **Sync Repo Scaffolding** (`playbooks/scaffold.yml` with `scaffold_sync_repo_files: true`) and **Run Tooling / EE Diagnostics** (`playbooks/tooling.yml` + local binary availability summary for `ansible-playbook`, `ansible-navigator`, `rpmspec`, `rpmlint`).
- **Verification:**
  - `uv run --project tui pytest` (full headless Pilot + unit suite passes).
  - `uv run --project tui ruff check tui/` and `uv run --project tui pyright tui/` pass cleanly.

## Risks & Open Questions

1. **`python3-copr` / `python3-specfile` inside `uv` venv:** On Fedora, `python3-specfile` and `python3-copr` may be system RPM packages rather than PyPI wheels (or have C-extension deps like `librpm`). The `discovery.py` and `copr_client.py` services will import them gracefully when available and provide clean fallbacks (e.g., `rpmspec -q` / regex spec header parsing and INI/CLI fallback or clear status banner) so `tui/` installs cleanly with `uv` on any host.
2. **Collection path resolution:** When invoking `ansible-playbook` from `tui/`, `ANSIBLE_CONFIG` or working directory must resolve to the collection root (`ansible.cfg` -> `./.ansible/collections`) so `syncopated.rpmbuilder` FQCNs resolve reliably. `runner.py` will set `cwd` to the collection root explicitly.
