# Design Specification: `syncopated.rpmbuilder` Collection Refactor (`refactor-fedora-packages`)

**Goal Slug**: `goals/refactor-fedora-packages/`  
**Collection**: `syncopated.rpmbuilder`  
**Contract Sources**: `facts.md`, `facts.meta.json`, `plan.md`, `skills/rpmbuilder-conventions/SKILL.md`

---

## 1. Goal Alignment & Scope

This specification defines the target architecture for transforming `/home/b08x/WorkspaceV3/Syncopated/ansibles/rpmbuilder` from a host-centric playbook repository (`roles/builder`, `roles/packages`, `scripts/`) into a repo-agnostic Ansible Collection (`syncopated.rpmbuilder`) aligned with `fedora-packages` workflows.

### Affected Components

- **Collection Root & EE v3**:
  - `galaxy.yml`, `meta/runtime.yml`, `execution-environment.yml`, `ansible-navigator.yml`, `ansible.cfg`, `.ansible-lint`, `requirements.txt`
- **Shared Python Utilities & Modules**:
  - `plugins/module_utils/{repo,spec,copr_api}.py`
  - `plugins/modules/{rpm_lint,rpm_invariants,rpm_srpm,rpm_prune_sources,rpm_bump,rpm_vendor,copr_project,copr_package,copr_prune_builds,copr_badges}.py`
- **Roles**:
  - `roles/tooling/` — Containerized EE v3 verification & opt-in privileged `mock` escape hatch
  - `roles/scaffold/` — Repo scaffolding (`.copr/Makefile`, `.githooks/`, `.github/workflows/`, 12 spec templates, `packages/<name>/`)
  - `roles/validate/` — Per-spec `rpmlint`, package invariants, local SRPM build, source pruning
  - `roles/vendor/` — Spec version/release/changelog bumping (`python3-specfile`) & offline source vendoring
  - `roles/copr/` — COPR project setup, SCM package registration, build trigger/watch, build pruning, badge/README updates
- **Entry Playbooks (Pure Controllers)**:
  - `playbooks/{tooling,scaffold,validate,vendor,copr}.yml`
  - `rpmbuilder.yml` (optional root entrypoint or removed/replaced per Step 8; if retained, pure controller importing `playbooks/*.yml` or targeting `localhost`)
- **Host Groups**:
  - `localhost` (default controller / EE runner target via `ansible_connection: local`) and `builder` group (`gir`, `tinybot`, `localhost`) for hosts running containerized tooling or privileged `mock` escape-hatch builds.
- **Unit Tests**:
  - `tests/unit/plugins/module_utils/` and `tests/unit/plugins/modules/`
- **Legacy Removals & Preservations**:
  - **Removed**: `roles/builder/`, `roles/packages/`, `scripts/`, `results/`, `vars/main.yml` (non-YAML scratch list), legacy `playbooks/builder.yml`.
  - **Preserved**: `goals/copr-plugin-modules/` (historical record).

---

## 2. Collection Layout

```text
ansibles/rpmbuilder/
├── galaxy.yml                          # namespace: syncopated, name: rpmbuilder
├── meta/
│   └── runtime.yml                     # requires_ansible: ">=2.15.0"
├── execution-environment.yml           # EE v3 (Fedora Rawhide + RPM/COPR toolchain)
├── ansible-navigator.yml               # EE runner defaults, mounts (~/.config/copr:ro, repo_dir)
├── ansible.cfg                         # Collection-aware paths & defaults
├── .ansible-lint                       # Collection lint rules (no var-naming exemptions)
├── .pre-commit-config.yaml
├── requirements.txt
├── inventory/
│   ├── hosts.yml                       # builder group (gir, tinybot, localhost)
│   └── group_vars/
│       └── all.yml                     # Tier 1 repo-agnostic rpmbuilder_* variables
├── playbooks/
│   ├── tooling.yml                     # Pure controller -> role: tooling
│   ├── scaffold.yml                    # Pure controller -> role: scaffold
│   ├── validate.yml                    # Pure controller -> role: validate
│   ├── vendor.yml                      # Pure controller -> role: vendor
│   └── copr.yml                        # Pure controller -> role: copr
├── plugins/
│   ├── module_utils/
│   │   ├── __init__.py
│   │   ├── repo.py                     # Git remote parser, tracked files, package_dirs
│   │   ├── spec.py                     # python3-specfile / rpmspec helpers & template renderer
│   │   └── copr_api.py                 # copr.v3 SDK wrapper + check-mode helpers
│   └── modules/
│       ├── __init__.py
│       ├── rpm_lint.py
│       ├── rpm_invariants.py
│       ├── rpm_srpm.py
│       ├── rpm_prune_sources.py
│       ├── rpm_bump.py
│       ├── rpm_vendor.py
│       ├── copr_project.py
│       ├── copr_package.py
│       ├── copr_prune_builds.py
│       └── copr_badges.py
├── roles/
│   ├── tooling/
│   │   ├── defaults/main.yml
│   │   ├── vars/main.yml
│   │   ├── meta/main.yml
│   │   ├── tasks/{main,assert,container,mock_escape}.yml
│   │   └── templates/{Containerfile.j2,compose.yml.j2}
│   ├── scaffold/
│   │   ├── defaults/main.yml
│   │   ├── vars/main.yml
│   │   ├── meta/main.yml
│   │   ├── tasks/{main,assert,repo_files,workflows,new_package}.yml
│   │   └── templates/
│   │       ├── copr/Makefile.j2
│   │       ├── githooks/{pre-commit,pre-push,prepare-commit-msg,post-checkout,post-merge}.j2
│   │       ├── github/workflows/{validate,autoupdate,badges}.yml.j2
│   │       └── specs/{bin,bun,electron,fish-plugin,font,go,icon-theme,nerd-fonts,python,rust,source,wallpaper}.spec.j2
│   ├── validate/
│   │   ├── defaults/main.yml
│   │   ├── vars/main.yml
│   │   ├── meta/main.yml
│   │   └── tasks/{main,assert,lint,invariants,srpm,prune}.yml
│   ├── vendor/
│   │   ├── defaults/main.yml
│   │   ├── vars/main.yml
│   │   ├── meta/main.yml
│   │   └── tasks/{main,assert,bump,vendor}.yml
│   └── copr/
│       ├── defaults/main.yml
│       ├── vars/main.yml
│       ├── meta/main.yml
│       └── tasks/{main,assert,project,package,build,prune,badges}.yml
├── tests/
│   └── unit/
│       ├── conftest.py
│       ├── plugins/
│       │   ├── module_utils/
│       │   │   ├── test_repo.py
│       │   │   ├── test_spec.py
│       │   │   └── test_copr_api.py
│       │   └── modules/
│       │       ├── test_rpm_lint.py
│       │       ├── test_rpm_invariants.py
│       │       ├── test_rpm_srpm.py
│       │       ├── test_rpm_prune_sources.py
│       │       ├── test_rpm_bump.py
│       │       ├── test_rpm_vendor.py
│       │       ├── test_copr_project.py
│       │       ├── test_copr_package.py
│       │       ├── test_copr_prune_builds.py
│       │       └── test_copr_badges.py
├── goals/
│   ├── copr-plugin-modules/            # Preserved historical record
│   └── refactor-fedora-packages/       # Current goal package
├── README.md
└── AGENTS.md
```

### Collection Metadata & EE v3 Contracts

- **`galaxy.yml`**:
  - `namespace: syncopated`, `name: rpmbuilder`, `version: 1.0.0`, `readme: README.md`
  - `dependencies`: `containers.podman: ">=1.15.0"`
- **`meta/runtime.yml`**:
  - `requires_ansible: ">=2.15.0"`
- **`execution-environment.yml`** (version 3):
  - `images.base_image.name: registry.fedoraproject.org/fedora:rawhide`
  - `dependencies.galaxy`: `containers.podman >= 1.15.0`, `ansible.posix >= 1.5.0`
  - `dependencies.python`: `copr`, `specfile`, `pytest` (or DNF-installed `python3-copr`, `python3-specfile`)
  - `dependencies.system`: `copr-cli`, `python3-copr`, `rpkg`, `rpmdevtools`, `rpmlint`, `mock`, `python3-specfile`, `golang`, `cargo`, `rust-packaging`, `go-vendor-tools`, `pyproject-rpm-macros`, `cargo-rpm-macros`, `git`, `make`, `curl` (with `dnf` `--nodocs --setopt=install_weak_deps=0`)
  - `options.package_manager_path: /usr/bin/dnf5`
- **`ansible-navigator.yml`**:
  - `execution-environment.image: syncopated/rpmbuilder-ee:dev`
  - `execution-environment.pull.policy: missing`
  - `execution-environment.container-engine: podman`
  - `execution-environment.volume-mounts`:
    - `${HOME}/.config/copr:/root/.config/copr:ro,Z` (read-only COPR credentials)
    - `${RPMBUILDER_REPO_DIR:-.}:/workspace/repo:Z` (target package repository)

---

## 3. Fact Mapping (`goals/refactor-fedora-packages/facts.md`)

| Fact ID | Accepted Fact Summary | Satisfying Design Component |
|---|---|---|
| `fact-1` | Valid Ansible Collection (`galaxy.yml` `syncopated.rpmbuilder`, `meta/runtime.yml`, `roles/`, `playbooks/`, `plugins/modules/`, `plugins/module_utils/`) | Section 2 collection skeleton; verified via `ansible-galaxy collection build --force` and `ansible-test sanity`. |
| `fact-2` | Legacy `roles/builder`, `roles/packages`, `scripts/` removed and replaced by `tooling`, `scaffold`, `validate`, `vendor`, `copr`; `goals/copr-plugin-modules/` preserved | Section 1 & Step 8 cleanup; 5 new roles + 5 entry playbooks; `goals/copr-plugin-modules/` untouched. |
| `fact-3` | All roles repo-agnostic (`rpmbuilder_repo_dir`), parameterized COPR/GitHub owners/projects (no hardcoded personal owners), validated in `tasks/assert.yml` | Section 4 Tier 1 variables (`rpmbuilder_*`, empty/env-driven defaults, no hardcoded personal owners) + Section 7 `tasks/assert.yml` in every role. |
| `fact-4` | EE v3 (`execution-environment.yml` + `ansible-navigator.yml`) packaging Fedora Rawhide RPM toolchain matching `fedora-packages/Containerfile` | Section 2 EE v3 spec with `fedora:rawhide` base and all 12+ required RPM/language toolchain packages. |
| `fact-5` | `tooling` role manages containerized execution (`containers.podman` / EE verification) + opt-in privileged `mock` escape-hatch | `roles/tooling/` (`container.yml` + `mock_escape.yml` gated by `tooling_mock_escape_enabled: false`). |
| `fact-6` | `scaffold` role initializes/syncs `.copr/Makefile`, `.githooks/`, `.github/workflows/` (`validate`, `autoupdate`, `badges`), 12 spec templates, and scaffolds `packages/<name>/` | `roles/scaffold/` (`repo_files.yml`, `workflows.yml`, `new_package.yml`) + 12 Jinja2 spec templates matching `fedora-packages/templates/*.spec.tpl`. |
| `fact-7` | `validate` role + custom Python modules perform per-spec `rpmlint`, invariant checks, `.copr/Makefile` SRPM build, and `prune_sources` without shell scripts | `roles/validate/` + `rpm_lint`, `rpm_invariants`, `rpm_srpm`, `rpm_prune_sources` modules using `module_utils/repo.py` & `spec.py`. |
| `fact-8` | `vendor` role + custom Python modules handle spec bump (`python3-specfile`) and offline source vendoring (Rust/Go/Node/Python/Zig) without shell scripts | `roles/vendor/` + `rpm_bump`, `rpm_vendor` modules using `module_utils/spec.py` & `repo.py`. |
| `fact-9` | `copr` role + custom Python modules handle COPR project setup/update, SCM package registration (`make_srpm` + webhook), build trigger/watch, build pruning (check-mode safe), and badge/README updates without shell scripts | `roles/copr/` + `copr_project`, `copr_package`, `copr_prune_builds`, `copr_badges` modules using `module_utils/copr_api.py` & `repo.py`. |
| `fact-10` | All roles and entry playbooks satisfy Sandi Metz budgets and pass `ansible-lint`, `ansible-playbook --syntax-check`, and `ansible-test sanity` | Section 6 per-file/per-task budgets (`<= 100L`, `<= 10T`, `<= 5 op lines`, `<= 4 args`, 1 role/play) + Section 9 Gherkin gates. |

---

## 4. Variable Schema (Tier 1 vs Tier 2)

### Tier 1: Global / Inventory / Play-Level (`inventory/group_vars/all.yml`)

Unprefixed/repo-global `rpmbuilder_*` variables (no hardcoded personal owners; empty string defaults or env lookups so `tasks/assert.yml` fails fast if unset when required):

| Variable | Type | Default | Description |
|---|---|---|---|
| `rpmbuilder_repo_dir` | `path` | `{{ lookup('env', 'RPMBUILDER_REPO_DIR') \| default('', true) }}` | Absolute path to target RPM spec repository |
| `rpmbuilder_copr_owner` | `str` | `{{ lookup('env', 'COPR_OWNER') \| default('', true) }}` | COPR owner / FAS username |
| `rpmbuilder_copr_project` | `str` | `{{ lookup('env', 'COPR_PROJECT') \| default('', true) }}` | COPR project name |
| `rpmbuilder_git_owner` | `str` | `{{ lookup('env', 'GITHUB_OWNER') \| default('', true) }}` | Git host owner/organization |
| `rpmbuilder_git_repo` | `str` | `{{ lookup('env', 'GITHUB_REPO') \| default('', true) }}` | Git repository name |
| `rpmbuilder_packager` | `str` | `{{ lookup('env', 'RPMBUILDER_PACKAGER') \| default('', true) }}` | Packager identity (`Name <email>`) for `%changelog` |

### Tier 2: Role-Scoped Variables (`roles/<role>/defaults/main.yml` & `vars/main.yml`)

Every role-scoped variable is strictly prefixed with `<role>_`. Every role defines `<role>_assert_enabled: true` and idempotency override flags (`*_force`).

#### `roles/tooling/` (`tooling_`)
- `tooling_assert_enabled: true`
- `tooling_repo_dir: "{{ rpmbuilder_repo_dir }}"`
- `tooling_ee_image: "syncopated/rpmbuilder-ee:dev"`
- `tooling_container_engine: "podman"`
- `tooling_verify_ee: true`
- `tooling_sync_container_files: false` (opt-in sync of `Containerfile` / `compose.yml` into `tooling_repo_dir`)
- `tooling_mock_escape_enabled: false` (opt-in privileged `mock` escape hatch)
- `tooling_mock_package: ""`
- `tooling_mock_chroot: "default"` (`default`, `all`, or explicit chroot)
- `tooling_mock_arch: "x86_64"`
- `tooling_mock_force: false`
- `vars/main.yml`: `tooling_required_binaries` (`[podman, ansible-navigator]`), `tooling_ee_packages` (Fedora Rawhide toolchain list)

#### `roles/scaffold/` (`scaffold_`)
- `scaffold_assert_enabled: true`
- `scaffold_repo_dir: "{{ rpmbuilder_repo_dir }}"`
- `scaffold_copr_owner: "{{ rpmbuilder_copr_owner }}"`
- `scaffold_copr_project: "{{ rpmbuilder_copr_project }}"`
- `scaffold_git_owner: "{{ rpmbuilder_git_owner }}"`
- `scaffold_git_repo: "{{ rpmbuilder_git_repo }}"`
- `scaffold_packager: "{{ rpmbuilder_packager }}"`
- `scaffold_sync_repo_files: true` (`.copr/Makefile`, `.githooks/*`)
- `scaffold_sync_workflows: true` (`.github/workflows/{validate,autoupdate,badges}.yml`)
- `scaffold_sync_templates: true` (12 spec templates)
- `scaffold_package_name: ""` (when non-empty, scaffolds `packages/<name>/<name>.spec`)
- `scaffold_package_kind: "source"` (one of the 12 template kinds)
- `scaffold_package_vars: {}` (extra metadata: `version`, `summary`, `license`, `url`, `source0`, etc.)
- `scaffold_force: false` (overwrite existing files/specs when `true`)
- `vars/main.yml`: `scaffold_template_kinds` (`[bin, bun, electron, fish-plugin, font, go, icon-theme, nerd-fonts, python, rust, source, wallpaper]`), `scaffold_githooks_list`, `scaffold_workflow_list`

#### `roles/validate/` (`validate_`)
- `validate_assert_enabled: true`
- `validate_repo_dir: "{{ rpmbuilder_repo_dir }}"`
- `validate_packages: []` (empty = all git-tracked packages)
- `validate_run_lint: true`
- `validate_run_invariants: true`
- `validate_run_srpm: false`
- `validate_run_prune_sources: false`
- `validate_srpm_outdir: "/tmp/srpm"`
- `validate_keep_sources: true`
- `validate_force: false`
- `vars/main.yml`: `validate_forbidden_extensions` (`.tgz`, `.tar.gz`, `.tar.bz2`, `.tar.xz`, `.tar.zst`, `.zip`, `.src.rpm`, `.ttf`, `.otf`, `.ttc`, `.woff2`)

#### `roles/vendor/` (`vendor_`)
- `vendor_assert_enabled: true`
- `vendor_repo_dir: "{{ rpmbuilder_repo_dir }}"`
- `vendor_package: ""` (target package name for bump/vendor)
- `vendor_bump_version: ""` (when non-empty, runs `rpm_bump`)
- `vendor_packager: "{{ rpmbuilder_packager }}"`
- `vendor_run_vendor: true` (runs `rpm_vendor` when vendoring is applicable)
- `vendor_force: false` (ignores `.vendor-ok` fingerprint cache and forces re-vendor / re-bump)
- `vars/main.yml`: `vendor_supported_ecosystems` (`[rust, go, node, python, zig]`)

#### `roles/copr/` (`copr_`)
- `copr_assert_enabled: true`
- `copr_repo_dir: "{{ rpmbuilder_repo_dir }}"`
- `copr_owner: "{{ rpmbuilder_copr_owner }}"`
- `copr_project: "{{ rpmbuilder_copr_project }}"`
- `copr_git_owner: "{{ rpmbuilder_git_owner }}"`
- `copr_git_repo: "{{ rpmbuilder_git_repo }}"`
- `copr_config_file: "{{ lookup('env', 'HOME') }}/.config/copr"`
- `copr_arches: ["x86_64"]`
- `copr_setup_project: false`
- `copr_package_name: ""`
- `copr_register_package: false`
- `copr_trigger_build: false`
- `copr_watch_build: false`
- `copr_watch_interval: 90`
- `copr_prune_builds: false`
- `copr_update_badges: false`
- `copr_force: false`
- `vars/main.yml`: `copr_project_options` (`follow_fedora_branching: true`, `fedora_review: true`, `appstream: false`, `auto_prune: true`, `enable_net: true`)

### Private Registered Variables

All registered variables follow `_<role>_<action>_result`:
- `_tooling_podman_info_result`, `_tooling_ee_inspect_result`, `_tooling_mock_build_result`
- `_scaffold_repo_files_result`, `_scaffold_new_package_result`
- `_validate_lint_result`, `_validate_invariants_result`, `_validate_srpm_result`, `_validate_prune_result`
- `_vendor_bump_result`, `_vendor_sources_result`
- `_copr_project_result`, `_copr_package_result`, `_copr_build_result`, `_copr_prune_result`, `_copr_badges_result`

---

## 5. Custom Python Module Contracts (`plugins/module_utils/` & `plugins/modules/`)

All shell scripts in `fedora-packages/tools/*.sh` and `scripts/*.sh` are replaced by pure-Python `module_utils` and Ansible modules using `AnsibleModule`.

### 5.1 Shared `plugins/module_utils/`

1. **`plugins/module_utils/repo.py`**:
   - `parse_git_remote(remote_url: str) -> dict`: Parses `https://`, `git@`, `ssh://` URLs; extracts `git_host` (fallback `github.com`), `git_owner`, `git_repo`, `git_repo_clean`, `git_slug`, `git_web_base`, `git_raw_base`, `git_api_base` (supports GitHub, GitLab, Codeberg, generic Forgejo `/api/v1`).
   - `list_tracked_files(repo_dir: str, pattern: str | None = None) -> list[str]`: Wraps `git -C <repo_dir> ls-files`.
   - `discover_package_dirs(repo_dir: str, packages: list[str] | None = None) -> list[Path]`: Returns `packages/<name>` directories containing git-tracked `*.spec` files (filtered by `packages` if non-empty).
2. **`plugins/module_utils/spec.py`**:
   - `load_spec(spec_path: Path)`: Wraps `python3-specfile` (`specfile.Specfile`) for reading/mutating `Version`, `Release`, `%global tag`, `Source*`, `Patch*`, and `%changelog`.
   - `expand_spec(spec_path: Path) -> str`: Runs `rpmspec -P` safely and returns expanded spec text.
   - `query_spec_tags(spec_path: Path, query_fmt: str) -> list[str]`: Runs `rpmspec -q --qf ...` for `Name`, `Version`, `Release`, `Source`, `Patch`.
3. **`plugins/module_utils/copr_api.py`**:
   - `create_copr_client(config_file: str | None = None)`: Instantiates `copr.v3.Client.create_from_config_file(config_file)`.
   - `discover_chroots(client, arches: list[str]) -> list[str]`: Discovers 3 latest `fedora-[0-9]+-<arch>`, `fedora-rawhide-<arch>`, and latest `epel-[0-9]+-<arch>`.
   - Provides check-mode-safe wrappers for project/package/build/monitor queries.

### 5.2 Custom Modules (`plugins/modules/`)

| Module | Replaces | `argument_spec` (Key Params) | `supports_check_mode` | Return Values |
|---|---|---|---|---|
| `rpm_lint` | `tools/lint.sh`, `lint_spec` | `repo_dir` (`path`, req), `packages` (`list/str`, `[]`), `ignore_vendor_url` (`bool`, `True`) | `True` (read-only) | `changed: false`, `results: [{package, spec, passed, errors, warnings, output}]`, `failed_packages: []` |
| `rpm_invariants` | `tools/test.sh`, `check_package` | `repo_dir` (`path`, req), `packages` (`list/str`, `[]`), `check_templates` (`bool`, `True`) | `True` (read-only) | `changed: false`, `checks: {archives, binaries, shell_syntax, cargo_prep, zig_build, packages, templates}`, `violations: []` |
| `rpm_srpm` | `.copr/Makefile` `srpm` | `repo_dir` (`path`, req), `packages` (`list/str`, `[]`), `outdir` (`path`, `/tmp/srpm`), `makefile` (`str`, `.copr/Makefile`) | `True` (reports planned builds) | `changed: bool`, `srpms: [{package, srpm_path}]` |
| `rpm_prune_sources` | `tools/prune-sources.sh` | `repo_dir` (`path`, req), `packages` (`list/str`, `[]`), `delete_volatile` (`bool`, `True`) | `True` (returns `would_remove` + `diff`) | `changed: bool`, `removed_files: []`, `removed_dirs: []`, `diff: {...}` |
| `rpm_bump` | `tools/bump.sh` | `repo_dir` (`path`, req), `package` (`str`, req), `version` (`str`, req), `packager` (`str`, req), `force` (`bool`, `False`) | `True` (returns unified `diff`) | `changed: bool`, `previous_version`, `new_version`, `spec_path`, `diff: {before, after}` |
| `rpm_vendor` | `tools/vendor-sources.py` | `repo_dir` (`path`, req), `package` (`str`, req), `force` (`bool`, `False`), `stats` (`bool`, `False`) | `True` (checks `.vendor-ok` fingerprint) | `changed: bool`, `ecosystem` (`rust\|go\|node\|python\|zig\|none`), `skipped: bool`, `artifacts: []`, `fingerprint` |
| `copr_project` | `tools/setup-project.sh` | `owner` (`str`, req), `project` (`str`, req), `arches` (`list/str`, `['x86_64']`), `options` (`dict`), `config_file` (`path`), `state` (`present`) | `True` (computes chroot/option diff) | `changed: bool`, `chroots: []`, `created: bool`, `modified: bool`, `diff: {...}` |
| `copr_package` | SCM register + `watch-build.sh` | `owner` (`str`, req), `project` (`str`, req), `package` (`str`, req), `clone_url` (`str`), `subdir` (`str`), `state` (`present\|built`), `watch` (`bool`, `False`), `interval` (`int`, `90`), `config_file` (`path`) | `True` (for `present`; dry-runs registration) | `changed: bool`, `package_id`, `build_ids: []`, `build_status`, `chroot_results: {}` |
| `copr_prune_builds` | `tools/prune-builds.sh` | `owner` (`str`, req), `project` (`str`, req), `keep_per_package` (`int`, `1`), `config_file` (`path`) | `True` (replaces `[dry]` mode) | `changed: bool`, `deleted_build_ids: []`, `kept_build_ids: []`, `diff: {...}` |
| `copr_badges` | `tools/update-badges.sh` | `repo_dir` (`path`, req), `owner` (`str`, req), `project` (`str`, req), `git_owner` (`str`, req), `git_repo` (`str`, req) | `True` (computes JSON/README diff) | `changed: bool`, `badge_files: []`, `readme_updated: bool`, `diff: {...}` |

---

## 6. Sandi Metz Modularity Design

Strict build lines enforced across all roles and playbooks:
- **Task files**: `<= 100` lines AND `<= 10` tasks per file.
- **Individual tasks**: `<= 5` operational lines (exempting large static multiline content) AND `<= 4` module arguments (complex parameters live in `defaults/main.yml` / `vars/main.yml`).
- **Entry playbooks**: Pure controllers with `1` primary role per play, `gather_facts: true`, `connection: local` (or inventory-driven), and zero inline operational tasks.

### Per-Role Task File Budget Plan

| Role | Task File | Purpose | Est. Tasks | Est. Lines |
|---|---|---|---|---|
| `tooling` | `main.yml` | Dispatches `assert`, `container`, `mock_escape` | 3 | ~25 |
| `tooling` | `assert.yml` | Validates `tooling_repo_dir`, container engine, `mock` vars | 4 | ~35 |
| `tooling` | `container.yml` | Verifies Podman/EE image; optional `Containerfile`/`compose.yml` sync | 4 | ~40 |
| `tooling` | `mock_escape.yml` | Opt-in privileged `mock` chroot rebuild for inconclusive COPR failures | 4 | ~45 |
| `scaffold` | `main.yml` | Dispatches `assert`, `repo_files`, `workflows`, `new_package` | 4 | ~35 |
| `scaffold` | `assert.yml` | Validates `scaffold_repo_dir`, owners, `scaffold_package_kind` in allowed list | 5 | ~45 |
| `scaffold` | `repo_files.yml` | Templates `.copr/Makefile` and `.githooks/*` (loop) | 3 | ~35 |
| `scaffold` | `workflows.yml` | Templates `.github/workflows/*.yml` and `templates/*.spec.tpl` (loops) | 3 | ~40 |
| `scaffold` | `new_package.yml` | Creates `packages/<name>/` and renders `<kind>.spec.j2` | 3 | ~35 |
| `validate` | `main.yml` | Dispatches `assert`, `lint`, `invariants`, `srpm`, `prune` | 5 | ~40 |
| `validate` | `assert.yml` | Validates `validate_repo_dir` exists and is a git repo | 4 | ~35 |
| `validate` | `lint.yml` | Invokes `syncopated.rpmbuilder.rpm_lint` | 2 | ~20 |
| `validate` | `invariants.yml` | Invokes `syncopated.rpmbuilder.rpm_invariants` | 2 | ~20 |
| `validate` | `srpm.yml` | Invokes `syncopated.rpmbuilder.rpm_srpm` | 2 | ~20 |
| `validate` | `prune.yml` | Invokes `syncopated.rpmbuilder.rpm_prune_sources` | 2 | ~20 |
| `vendor` | `main.yml` | Dispatches `assert`, `bump`, `vendor` | 3 | ~25 |
| `vendor` | `assert.yml` | Validates `vendor_repo_dir`, `vendor_package`, `vendor_packager` (when bumping) | 4 | ~35 |
| `vendor` | `bump.yml` | Invokes `syncopated.rpmbuilder.rpm_bump` | 2 | ~20 |
| `vendor` | `vendor.yml` | Invokes `syncopated.rpmbuilder.rpm_vendor` | 2 | ~20 |
| `copr` | `main.yml` | Dispatches `assert`, `project`, `package`, `build`, `prune`, `badges` | 6 | ~50 |
| `copr` | `assert.yml` | Validates `copr_owner`, `copr_project`, `copr_config_file`, git owner/repo | 5 | ~45 |
| `copr` | `project.yml` | Invokes `syncopated.rpmbuilder.copr_project` | 2 | ~20 |
| `copr` | `package.yml` | Invokes `syncopated.rpmbuilder.copr_package` (`state: present`) | 2 | ~20 |
| `copr` | `build.yml` | Invokes `syncopated.rpmbuilder.copr_package` (`state: built`, `watch`) | 2 | ~20 |
| `copr` | `prune.yml` | Invokes `syncopated.rpmbuilder.copr_prune_builds` | 2 | ~20 |
| `copr` | `badges.yml` | Invokes `syncopated.rpmbuilder.copr_badges` | 2 | ~20 |

### Entry Playbooks (Pure Controllers)

- `playbooks/tooling.yml` -> `roles: [syncopated.rpmbuilder.tooling]`
- `playbooks/scaffold.yml` -> `roles: [syncopated.rpmbuilder.scaffold]`
- `playbooks/validate.yml` -> `roles: [syncopated.rpmbuilder.validate]`
- `playbooks/vendor.yml` -> `roles: [syncopated.rpmbuilder.vendor]`
- `playbooks/copr.yml` -> `roles: [syncopated.rpmbuilder.copr]`

---

## 7. Distro Strategy, Assertions, Tags, Handlers & Security

### Platform Matrix & Distro Strategy
- **Execution Environment (EE v3)**: `registry.fedoraproject.org/fedora:rawhide` (`dnf5`, Python 3.12+/3.13+, `python3-specfile`, `python3-copr`, `rpmlint`, `rpmdevtools`, `mock`, Rust/Go/Node/Python/Zig packaging macros).
- **Controller / Host**: Fedora 43+, Rocky Linux 10, AlmaLinux 10 (`x86_64`, `aarch64`) running `podman` + `ansible-navigator` (unprivileged by default).
- **Distro-vars switching**: Not required per-OS inside `validate`/`vendor`/`copr`/`scaffold` because RPM tooling executes inside the uniform Fedora Rawhide EE v3; `tooling` checks `ansible_os_family == 'RedHat'` or container runtime availability.

### Fail-Fast Pre-Flight Assertions (`tasks/assert.yml`)
Every role's `tasks/assert.yml` is imported first in `tasks/main.yml` and gated by `when: <role>_assert_enabled | default(true) | bool` with `tags: ["<role>", "assert"]`:
- Verifies `<role>_repo_dir` is defined, non-empty, and exists as a directory.
- Verifies no hardcoded personal owners remain: `copr_owner`, `copr_project`, `git_owner`, `git_repo` must be non-empty when the corresponding feature is enabled.
- `scaffold`: verifies `scaffold_package_kind in scaffold_template_kinds`.
- `vendor`: verifies `vendor_package` is non-empty when `vendor_bump_version` or `vendor_run_vendor` is active, and `vendor_packager` is non-empty when bumping.
- `copr`: verifies `copr_config_file` exists when mutating COPR state.

### Tag Taxonomy & Handlers
- **Tags**: `["<role>", "<feature>"]` (e.g., `["validate", "lint"]`, `["validate", "invariants"]`, `["copr", "badges"]`, `["tooling", "mock-escape"]`, plus `["<role>", "assert"]`).
- **Handlers**: None required for stateless repo/API operations (`scaffold` writes static repo files; `tooling` uses `containers.podman` / on-demand containers rather than persistent systemd services).

### Security & Privilege Boundaries
- **Unprivileged default**: Everyday EE runs mount `~/.config/copr` read-only (`:ro,Z`) and `rpmbuilder_repo_dir` at `/workspace/repo:Z`.
- **Privileged `mock` isolation**: `tooling_mock_escape_enabled` defaults to `false`; privileged `mock` (`CAP_SYS_ADMIN`) is never invoked by `validate`, `vendor`, `scaffold`, or `copr`.
- **No hardcoded credentials or personal owners**: All identities (`rpmbuilder_copr_owner`, `rpmbuilder_git_owner`, `rpmbuilder_packager`) are parameterized in Tier 1/env.
- **Check-mode safety**: All 10 custom modules implement `supports_check_mode=True` with structured `diff` output for mutating operations (`rpm_prune_sources`, `rpm_bump`, `copr_project`, `copr_package`, `copr_prune_builds`, `copr_badges`).

---

## 8. Gherkin Acceptance Criteria

```gherkin
Feature: syncopated.rpmbuilder Collection Structure & Legacy Cleanup (fact-1, fact-2)

  Scenario: Collection builds cleanly with galaxy.yml and meta/runtime.yml
    Given the repository contains galaxy.yml with namespace "syncopated" and name "rpmbuilder"
    And meta/runtime.yml specifies requires_ansible ">=2.15.0"
    When I run "ansible-galaxy collection build --force"
    Then the build exits 0 and produces a syncopated-rpmbuilder-*.tar.gz archive

  Scenario: Legacy roles and scripts are removed while historical goals remain
    Given the refactor is complete
    Then roles/builder, roles/packages, scripts/, and playbooks/builder.yml do not exist
    And roles/tooling, roles/scaffold, roles/validate, roles/vendor, and roles/copr exist
    And goals/copr-plugin-modules/ is preserved intact

Feature: Repo-Agnostic Parameterization & Pre-Flight Assertions (fact-3)

  Scenario: Roles fail fast when rpmbuilder_repo_dir or required owners are unset
    Given rpmbuilder_repo_dir is empty or points to a nonexistent path
    When I run any entry playbook with "--tags assert"
    Then tasks/assert.yml fails with a clear assertion error before any mutation occurs

  Scenario: No hardcoded personal owners exist in role defaults or modules
    Given all files under roles/ and plugins/
    When searched for personal owner strings ("caiobruno", "c4i0b", "b08x")
    Then zero hardcoded occurrences exist

Feature: Execution Environment v3 & Tooling Role (fact-4, fact-5)

  Scenario: EE v3 definition matches Fedora Rawhide RPM toolchain
    Given execution-environment.yml (version 3) and ansible-navigator.yml
    When I run "ansible-builder create" or "ansible-builder build --tag syncopated/rpmbuilder-ee:dev"
    Then the Containerfile uses fedora:rawhide and includes copr-cli, rpkg, rpmdevtools, rpmlint, mock, python3-specfile, golang, cargo, rust-packaging, go-vendor-tools, pyproject-rpm-macros, and cargo-rpm-macros

  Scenario: Tooling role verifies EE and keeps privileged mock opt-in
    Given tooling_mock_escape_enabled is false (default)
    When I run playbooks/tooling.yml against a valid rpmbuilder_repo_dir
    Then container/EE verification executes without privileged mock escalation
    And rerunning playbooks/tooling.yml produces changed=0 (idempotent)

Feature: Scaffold Role (fact-6)

  Scenario: Scaffold initializes repo files, hooks, workflows, and all 12 spec templates
    Given an empty temporary git repository as scaffold_repo_dir
    When I run playbooks/scaffold.yml
    Then .copr/Makefile, .githooks/*, .github/workflows/{validate,autoupdate,badges}.yml are created
    And all 12 spec templates render without unreplaced "__PLACEHOLDER__" tokens when scaffolded
    And rerunning playbooks/scaffold.yml with scaffold_force=false produces changed=0

Feature: Validate Role & Custom Modules (fact-7)

  Scenario: Validate checks rpmlint per-spec, invariants, SRPM build, and source pruning
    Given a fixture package repository with valid and invalid specs
    When rpm_lint, rpm_invariants, rpm_srpm, and rpm_prune_sources run via playbooks/validate.yml
    Then rpm_lint invokes one rpmlint process per spec without macro cross-leak
    And rpm_invariants detects committed archives, extensionless binaries, and spec policy violations
    And rpm_prune_sources in check_mode reports unreferenced archives without deleting files

Feature: Vendor Role & Custom Modules (fact-8)

  Scenario: Vendor bumps spec version/release/changelog and vendors offline sources
    Given a fixture Rust/Go/Python/Zig package spec in rpmbuilder_repo_dir
    When rpm_bump runs with a target version and rpmbuilder_packager
    Then Version, Release, and %changelog are updated via python3-specfile and check_mode returns a unified diff
    And rpm_vendor generates offline vendor archives and skips unchanged inputs via .vendor-ok unless vendor_force=true

Feature: COPR Role & Custom Modules (fact-9)

  Scenario: COPR role manages projects, packages, builds, pruning, and badges
    Given mocked copr.v3 client responses in unit tests
    When copr_project, copr_package, copr_prune_builds, and copr_badges execute
    Then copr_project configures Fedora stable, Rawhide, and EPEL chroots idempotently
    And copr_package registers SCM make_srpm packages with webhook rebuild
    And copr_prune_builds in check_mode reports deletions without mutating builds
    And copr_badges updates badges/*.json and README.md status blocks idempotently

Feature: Modularity Budgets & Collection Quality Gates (fact-10)

  Scenario: All roles and playbooks pass lint, syntax, sanity, and Sandi Metz budgets
    Given the complete syncopated.rpmbuilder collection
    When I run "ansible-lint", "ansible-playbook playbooks/*.yml --syntax-check", and "ansible-test sanity"
    Then all checks exit 0 with zero errors
    And every role task file has <= 100 lines and <= 10 tasks
    And every task has <= 5 operational lines and <= 4 module arguments
    And every entry playbook instantiates exactly 1 primary role per play
```

---

## 9. Determined Task Breakdown

Ordered execution breakdown mapped to `goals/refactor-fedora-packages/plan.md` for kanban distillation:

1. **[Phase 2 / Step 1] Collection Skeleton & EE v3**: Create `galaxy.yml`, `meta/runtime.yml`, `execution-environment.yml`, `ansible-navigator.yml`; update `ansible.cfg` and `.ansible-lint`; verify `ansible-galaxy collection build --force`.
2. **[Phase 2 / Step 2] Shared `plugins/module_utils/`**: Implement `repo.py`, `spec.py`, `copr_api.py` and unit tests in `tests/unit/plugins/module_utils/`.
3. **[Phase 2 / Step 3] `tooling` Role & Playbook**: Implement `roles/tooling/` (`assert.yml`, `container.yml`, `mock_escape.yml`, templates) and `playbooks/tooling.yml`.
4. **[Phase 2 / Step 4] `scaffold` Role & Playbook**: Implement `roles/scaffold/` (`assert.yml`, `repo_files.yml`, `workflows.yml`, `new_package.yml`, 12 spec templates) and `playbooks/scaffold.yml`.
5. **[Phase 2 / Step 5] `validate` Modules, Role & Playbook**: Implement `rpm_lint.py`, `rpm_invariants.py`, `rpm_srpm.py`, `rpm_prune_sources.py`, unit tests, `roles/validate/`, and `playbooks/validate.yml`.
6. **[Phase 2 / Step 6] `vendor` Modules, Role & Playbook**: Implement `rpm_bump.py`, `rpm_vendor.py`, unit tests, `roles/vendor/`, and `playbooks/vendor.yml`.
7. **[Phase 2 / Step 7] `copr` Modules, Role & Playbook**: Implement `copr_project.py`, `copr_package.py`, `copr_prune_builds.py`, `copr_badges.py`, unit tests, `roles/copr/`, and `playbooks/copr.yml`.
8. **[Phase 2-3 / Step 8] Legacy Cleanup & Docs**: Remove `roles/builder/`, `roles/packages/`, `scripts/`, `results/`, `vars/main.yml`, `playbooks/builder.yml`; preserve `goals/copr-plugin-modules/`; update `README.md` and `AGENTS.md`.
9. **[Phase 3-4] Cleaner & Hardener Pass**: Enforce Sandi Metz modularity budgets, `tasks/assert.yml` fail-fast coverage, `check_mode` diff accuracy, and idempotency (`*_force` overrides).
10. **[Phase 5-6] QA & Architect Verification**: Run `pytest`, `ansible-lint`, `ansible-playbook playbooks/*.yml --syntax-check`, `ansible-test sanity`, and container smoke tests; perform final architectural audit.
