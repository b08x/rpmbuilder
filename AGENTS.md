# Agent Guide: `syncopated.rpmbuilder` Collection

## Overview

This repository is the `syncopated.rpmbuilder` Ansible Collection (`galaxy.yml` + `meta/runtime.yml`). It provides repo-agnostic RPM packaging automation through five roles (`tooling`, `scaffold`, `validate`, `vendor`, `copr`), ten custom Python modules (`plugins/modules/`), three shared module utilities (`plugins/module_utils/`), and a Fedora Rawhide Execution Environment v3 (`execution-environment.yml` + `ansible-navigator.yml`).

## Architecture & Layout

```text
├── galaxy.yml                     # Collection manifest (syncopated.rpmbuilder)
├── meta/runtime.yml               # requires_ansible: ">=2.15.0"
├── execution-environment.yml      # EE v3 (registry.fedoraproject.org/fedora:rawhide)
├── ansible-navigator.yml          # Podman EE runner & mounts
├── ansible.cfg                    # collections_path includes ./.ansible/collections
├── .ansible-lint                  # Production profile lint rules
├── inventory/
│   ├── hosts.yml                  # localhost & builder group
│   └── group_vars/all.yml         # Tier 1 rpmbuilder_* variables
├── rpmbuilder.yml                   # Root entrypoint importing playbooks/*.yml
├── playbooks/
│   ├── tooling.yml                # Single-role controller -> tooling
│   ├── scaffold.yml               # Single-role controller -> scaffold
│   ├── validate.yml               # Single-role controller -> validate
│   ├── vendor.yml                 # Single-role controller -> vendor
│   └── copr.yml                   # Single-role controller -> copr
├── plugins/
│   ├── module_utils/
│   │   ├── repo.py                # Git remote URL parser, tracked files, package_dirs
│   │   ├── spec.py                # python3-specfile / rpmspec helpers & template renderer
│   │   └── copr_api.py            # copr.v3 SDK wrapper & check-mode helpers
│   └── modules/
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
│   ├── tooling/                   # Containerized EE verification & opt-in mock escape hatch
│   ├── scaffold/                  # .copr/Makefile, .githooks, .github/workflows, 12 spec templates
│   ├── validate/                  # Per-spec rpmlint, invariants, SRPM build, source pruning
│   ├── vendor/                    # Spec version/release/changelog bump & offline vendoring
│   └── copr/                      # COPR project, SCM packages, builds, pruning & badges
└── tests/unit/                    # Pytest suite for plugins/module_utils and plugins/modules
```

## Design Standards & Modularity Budgets

All roles, playbooks, and modules follow these strict invariants:

- **Sandi Metz Modularity Budgets**:
  - Task files: `<= 100` lines and `<= 10` tasks.
  - Tasks: `<= 5` lines of operational logic and `<= 4` module arguments.
  - Playbooks: Pure controllers with one primary role per play.
- **Variable Scoping**:
  - **Tier 1 (`inventory/group_vars/all.yml`)**: Global `rpmbuilder_*` variables (`rpmbuilder_repo_dir`, `rpmbuilder_copr_owner`, `rpmbuilder_copr_project`, `rpmbuilder_git_owner`, `rpmbuilder_git_repo`, `rpmbuilder_packager`) driven by environment lookups with empty defaults (no hardcoded personal owners).
  - **Tier 2 (`roles/<role>/defaults/main.yml`, `vars/main.yml`)**: Strictly prefixed `<role>_*`. Every role includes `<role>_assert_enabled: true` and `<role>_force: false`.
  - **Registered variables**: Private role-prefixed (`_<role>_*`).
- **Pre-Flight Assertions**: Every role executes `tasks/assert.yml` early to validate required paths, owners, and parameters.
- **No Shell Scripts**: Operational logic lives in Python modules (`plugins/modules/`, `plugins/module_utils/`) and native Ansible modules, never ad-hoc shell scripts.
- **Backup-on-Write**: `template` and `copy` tasks managing existing repository files set `backup: true` where appropriate.

## Verification & Quality Gates

Run all verification checks from the repository root:

```bash
# Ensure local collection path is populated for FQCN resolution
ansible-galaxy collection install . -p ./.ansible/collections --force

# 1. Playbook syntax check
ansible-playbook rpmbuilder.yml playbooks/*.yml --syntax-check

# 2. Pre-flight assertion check (non-mutating)
RPMBUILDER_REPO_DIR=/path/to/repo ansible-playbook playbooks/validate.yml --tags assert --check

# 3. Ansible lint (zero errors, zero warnings)
ansible-lint

# 4. Ansible collection sanity tests
ansible-test sanity

# 5. Python unit tests
PYTHONPATH=. pytest -v tests/unit/

# 6. Collection build validation
ansible-galaxy collection build --force
```

## Execution Environment v3

- **`execution-environment.yml`**: Builds on `registry.fedoraproject.org/fedora:rawhide` via `/usr/bin/dnf5` with `copr-cli`, `python3-copr`, `rpkg`, `rpmdevtools`, `rpmlint`, `mock`, `python3-specfile`, `golang`, `cargo`, `rust-packaging`, `go-vendor-tools`, `pyproject-rpm-macros`, `cargo-rpm-macros`, `git`, `make`, and `curl`.
- **`ansible-navigator.yml`**: Targets `syncopated/rpmbuilder-ee:dev` via Podman, mounting `${HOME}/.config/copr` read-only and `${RPMBUILDER_REPO_DIR:-.}` at `/app`.
- **Host Safety**: Never execute mutating playbooks directly against `localhost` without an isolated target repo or Execution Environment container.
