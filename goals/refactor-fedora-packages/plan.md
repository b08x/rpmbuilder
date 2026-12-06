# Plan: Refactor `syncopated.rpmbuilder` Collection to Mirror `fedora-packages`

## Solution Approach

Transform `ansibles/rpmbuilder` from a host-centric playbook repository (`roles/builder`, `roles/packages`, `scripts/`) into a repo-agnostic Ansible Collection (`syncopated.rpmbuilder`) that mirrors `fedora-packages` using pure Ansible YAML roles, custom Python Ansible modules (`plugins/modules/`, `plugins/module_utils/`), and a Fedora Rawhide Execution Environment v3 (`execution-environment.yml`). All roles operate on a parameterized `rpmbuilder_repo_dir` with no hardcoded personal owners, enforce Sandi Metz modularity budgets (task files <= 100 lines / <= 10 tasks, tasks <= 5 operational lines / <= 4 module args, one primary role per play), and include `tasks/assert.yml` pre-flight validation.

## Ordered Execution Steps

### Step 1: Collection Skeleton & Execution Environment v3
- **Files/Systems**:
  - `galaxy.yml` (`namespace: syncopated`, `name: rpmbuilder`, `dependencies: {containers.podman: ">=1.15.0"}`)
  - `meta/runtime.yml` (`requires_ansible: ">=2.15.0"`)
  - `execution-environment.yml` (EE v3 matching `fedora-packages/Containerfile`: `fedora:rawhide` base + `copr-cli`, `python3-copr`, `rpkg`, `rpmdevtools`, `rpmlint`, `mock`, `python3-specfile`, `golang`, `cargo`, `rust-packaging`, `go-vendor-tools`, `pyproject-rpm-macros`, `cargo-rpm-macros`, `ansible.posix`, `containers.podman`)
  - `ansible-navigator.yml` (EE execution defaults, read-only `~/.config/copr` mount, `rpmbuilder_repo_dir` volume mount)
  - `ansible.cfg` / `.ansible-lint` updates for collection layout
- **Verification**:
  - `ansible-galaxy collection build --force` (validates `galaxy.yml` and collection metadata)
  - `ansible-builder build --tag syncopated/rpmbuilder-ee:dev --verbosity 2` (validates EE v3 build in Podman)

### Step 2: Shared Python Module Utilities (`plugins/module_utils/`)
- **Files/Systems**:
  - `plugins/module_utils/repo.py`: Git remote URL parser (mirroring `fedora-packages/tools/host.sh` for HTTPS/SSH/GitLab/Codeberg), tracked file discovery (`git ls-files`), and package directory enumeration.
  - `plugins/module_utils/spec.py`: Specfile helpers wrapping `python3-specfile` / `rpmspec` queries and template placeholder rendering.
  - `plugins/module_utils/copr_api.py`: Wrapper around the `copr.v3` Python SDK (`Client.create_from_config_file()`) with structured JSON output and check-mode support.
- **Verification**:
  - `python3 -m py_compile plugins/module_utils/*.py`
  - Unit tests in `tests/unit/plugins/module_utils/` via `pytest` (including all 5 remote URL syntax test cases from `fedora-packages/tools/test.sh`)

### Step 3: `tooling` Role & Entry Playbook
- **Files/Systems**:
  - `roles/tooling/{defaults,vars,meta,tasks}/main.yml`, `roles/tooling/tasks/assert.yml`, `roles/tooling/tasks/container.yml`, `roles/tooling/tasks/mock_escape.yml`
  - `roles/tooling/templates/{Containerfile.j2,compose.yml.j2}` (optional repo-local container/privileged `mock` escape-hatch files)
  - `playbooks/tooling.yml` (pure controller, single role `tooling`)
- **Verification**:
  - `ansible-playbook playbooks/tooling.yml --syntax-check`
  - `ansible-playbook playbooks/tooling.yml --tags assert --check`
  - `ansible-lint roles/tooling playbooks/tooling.yml`

### Step 4: `scaffold` Role & Entry Playbook
- **Files/Systems**:
  - `roles/scaffold/{defaults,meta,tasks}/main.yml`, `roles/scaffold/tasks/assert.yml`, `roles/scaffold/tasks/repo_files.yml`, `roles/scaffold/tasks/new_package.yml`
  - `roles/scaffold/templates/` (`.copr/Makefile.j2`, `.github/workflows/{validate,autoupdate,badges}.yml.j2`, `.githooks/*`, and the 12 `*.spec.j2` templates from `fedora-packages/templates/`)
  - `playbooks/scaffold.yml` (pure controller, single role `scaffold`)
- **Verification**:
  - `ansible-playbook playbooks/scaffold.yml --syntax-check`
  - `ansible-playbook playbooks/scaffold.yml --tags assert --check`
  - `ansible-lint roles/scaffold playbooks/scaffold.yml`
  - Molecule/container test: scaffold a temp repo and verify all 12 spec templates render with zero unreplaced `__PLACEHOLDER__` tokens.

### Step 5: `validate` Role, Custom Modules & Entry Playbook
- **Files/Systems**:
  - `plugins/modules/rpm_lint.py`: Runs `rpmlint` one spec at a time (no macro cross-leak), supports `check_mode`.
  - `plugins/modules/rpm_invariants.py`: Reimplements `fedora-packages/tools/test.sh` invariants in pure Python (no committed archives/fonts/extensionless binaries, shell script `sh -n` syntax, `%cargo_prep -v vendor` check, `zig build --system` check, naming, changelog sync, arch-safe sources).
  - `plugins/modules/rpm_srpm.py`: Invokes `make -f .copr/Makefile srpm` contract for a package or changed packages.
  - `plugins/modules/rpm_prune_sources.py`: Reimplements `fedora-packages/tools/prune-sources.sh` in Python with `check_mode` support.
  - `roles/validate/{defaults,meta,tasks}/main.yml`, `tasks/{assert,lint,invariants,srpm,prune}.yml`
  - `playbooks/validate.yml`
- **Verification**:
  - `ansible-test sanity --python 3.12` (or `ansible-lint` + `pytest` unit tests for each module)
  - `ansible-playbook playbooks/validate.yml --syntax-check`
  - Container smoke test against a temporary fixture package repo.

### Step 6: `vendor` Role, Custom Modules & Entry Playbook
- **Files/Systems**:
  - `plugins/modules/rpm_bump.py`: Reimplements `fedora-packages/tools/bump.sh` using `python3-specfile` (`Version`, `Release`, `%changelog` sync) with `check_mode` diff output.
  - `plugins/modules/rpm_vendor.py`: Reimplements `fedora-packages/tools/vendor-sources.py` (Rust `vendor-deps/` + `git-sources.conf`, Go `go-vendor-tools`, Node/Bun, Python, Zig `zig-pkg.tar.*`) as a pure Ansible module.
  - `roles/vendor/{defaults,meta,tasks}/main.yml`, `tasks/{assert,bump,vendor}.yml`
  - `playbooks/vendor.yml`
- **Verification**:
  - `ansible-test sanity` + `pytest` unit tests for `rpm_bump` and `rpm_vendor`
  - `ansible-playbook playbooks/vendor.yml --syntax-check`
  - `ansible-lint roles/vendor playbooks/vendor.yml`

### Step 7: `copr` Role, Custom Modules & Entry Playbook
- **Files/Systems**:
  - `plugins/modules/copr_project.py`: Reimplements `tools/setup-project.sh` (discovers 3 latest Fedora chroots + Rawhide + latest EPEL per arch; creates/modifies project with `--follow-fedora-branching on --fedora-review on --appstream off --auto-prune on --enable-net on`).
  - `plugins/modules/copr_package.py`: SCM package registration (`make_srpm`, `--subdir packages/<name>`, `--webhook-rebuild on`), build trigger, and build watching (`tools/watch-build.sh`).
  - `plugins/modules/copr_prune_builds.py`: Reimplements `tools/prune-builds.sh` with `check_mode` (dry-run) support.
  - `plugins/modules/copr_badges.py`: Reimplements `tools/update-badges.sh` (shields JSON + README build-status block).
  - `roles/copr/{defaults,meta,tasks}/main.yml`, `tasks/{assert,project,package,build,prune,badges}.yml`
  - `playbooks/copr.yml`
- **Verification**:
  - `ansible-test sanity` + `pytest` unit tests (mocked `copr.v3` client responses)
  - `ansible-playbook playbooks/copr.yml --syntax-check`
  - `ansible-lint roles/copr playbooks/copr.yml`

### Step 8: Legacy Cleanup, Root Entrypoint & Collection QA
- **Files/Systems**:
  - Remove legacy `roles/builder/`, `roles/packages/`, `scripts/`, `results/`, and legacy `playbooks/builder.yml` / `rpmbuilder.yml` (replace `rpmbuilder.yml` or `playbooks/site.yml` as clean collection entrypoint if desired).
  - Preserve `goals/copr-plugin-modules/` as historical record.
  - Cleanly update `README.md` and `AGENTS.md` to document `syncopated.rpmbuilder` roles, modules, EE v3 usage, and test commands (clean rewrite with no legacy provenance or migration history).
- **Verification**:
  - `ansible-lint` across entire collection (0 errors, 0 warnings)
  - `ansible-test sanity` across `plugins/` and `roles/`
  - `ansible-playbook playbooks/*.yml --syntax-check`
  - Modularity budget audit (every task file <= 100 lines & <= 10 tasks; every task <= 5 operational lines & <= 4 module args)

## Risks & Open Questions

1. **Privileged `mock` escape hatch inside EE**: Running `mock` inside a container requires `CAP_SYS_ADMIN` (`--privileged` under rootless Podman). `tooling` must isolate privileged `mock` runs from everyday unprivileged EE runs.
