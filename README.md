# `syncopated.rpmbuilder`

A repo-agnostic Ansible Collection for RPM packaging, validation, offline source vendoring, and Fedora COPR publishing.

## Collection Structure

```text
.
├── galaxy.yml                     # Collection manifest (syncopated.rpmbuilder)
├── LICENSE                        # MIT license
├── meta/runtime.yml               # Minimum Ansible version (>=2.15.0)
├── execution-environment.yml      # Execution Environment v3 (Fedora Rawhide)
├── ansible-navigator.yml          # Navigator runner & volume mount defaults
├── ansible.cfg                    # Collection-aware paths and inventory
├── .ansible-lint                  # Production profile lint rules
├── inventory/
│   ├── hosts.yml                  # Target hosts (localhost, builder group)
│   └── group_vars/all.yml         # Tier 1 global rpmbuilder_* variables
├── playbooks/
│   ├── tooling.yml                # Pure controller -> syncopated.rpmbuilder.tooling
│   ├── scaffold.yml               # Pure controller -> syncopated.rpmbuilder.scaffold
│   ├── validate.yml               # Pure controller -> syncopated.rpmbuilder.validate
│   ├── vendor.yml                 # Pure controller -> syncopated.rpmbuilder.vendor
│   └── copr.yml                   # Pure controller -> syncopated.rpmbuilder.copr
├── rpmbuilder.yml                   # Root entrypoint importing all 5 playbooks
├── plugins/
│   ├── module_utils/
│   │   ├── repo.py                # Git remote parser, tracked files, package dirs
│   │   ├── spec.py                # python3-specfile / rpmspec helpers & rendering
│   │   └── copr_api.py            # copr.v3 SDK wrapper & check-mode helpers
│   └── modules/
│       ├── rpm_lint.py            # Per-spec rpmlint runner
│       ├── rpm_invariants.py      # Package policy & invariant checks
│       ├── rpm_srpm.py            # .copr/Makefile SRPM builder
│       ├── rpm_prune_sources.py   # Prune untracked source archives
│       ├── rpm_bump.py            # Spec Version/Release/%changelog bumper
│       ├── rpm_vendor.py          # Offline vendoring (Rust/Go/Node/Python/Zig)
│       ├── copr_project.py        # COPR project & chroot lifecycle
│       ├── copr_package.py        # SCM package registration, build & watch
│       ├── copr_prune_builds.py   # COPR build history pruning
│       └── copr_badges.py         # Shields JSON & README status block updater
├── roles/
│   ├── tooling/                   # EE v3 verification & opt-in mock escape hatch
│   ├── scaffold/                  # Repo scaffolding, workflows & 12 spec templates
│   ├── validate/                  # Lint, invariants, SRPM build & source pruning
│   ├── vendor/                    # Spec bumping & offline source vendoring
│   └── copr/                      # COPR project, packages, builds & badges
└── tests/unit/                    # Pytest unit suite for modules & utils
```

## Roles

| Role | Playbook | Purpose |
|---|---|---|
| `tooling` | `playbooks/tooling.yml` | Verifies the Podman/Execution Environment setup and provides an opt-in privileged `mock` escape hatch (`tooling_mock_escape_enabled: false`) for reproducing inconclusive COPR build failures. |
| `scaffold` | `playbooks/scaffold.yml` | Initializes and syncs `.copr/Makefile`, `.githooks/*`, `.github/workflows/{validate,autoupdate,badges}.yml`, and 12 spec templates (`bin`, `bun`, `electron`, `fish-plugin`, `font`, `go`, `icon-theme`, `nerd-fonts`, `python`, `rust`, `source`, `wallpaper`), and scaffolds `packages/<name>/`. |
| `validate` | `playbooks/validate.yml` | Runs per-spec `rpmlint`, enforces package invariants, builds SRPMs via `.copr/Makefile`, and prunes stale source archives. |
| `vendor` | `playbooks/vendor.yml` | Bumps spec `Version`/`Release`/`%changelog` via `python3-specfile` and generates offline vendored source bundles for Rust, Go, Node/Bun, Python, and Zig. |
| `copr` | `playbooks/copr.yml` | Manages COPR project chroots (Fedora stable, Rawhide, EPEL), SCM package registration (`make_srpm` + webhook rebuilds), build triggering/watching, build pruning, and README/badge status updates. |

## Custom Python Modules

All operational logic is implemented in Python modules under `plugins/modules/` backed by shared helpers in `plugins/module_utils/`:

- **`syncopated.rpmbuilder.rpm_lint`**: Executes `rpmlint` one spec file at a time to avoid macro cross-leakage, with `check_mode` support.
- **`syncopated.rpmbuilder.rpm_invariants`**: Validates repository hygiene (no committed archives/fonts/extensionless binaries, `sh -n` syntax on shell scripts, `%cargo_prep -v vendor`, `zig build --system`, naming, changelog sync, arch-safe sources).
- **`syncopated.rpmbuilder.rpm_srpm`**: Runs `make -f .copr/Makefile srpm` for targeted or changed packages.
- **`syncopated.rpmbuilder.rpm_prune_sources`**: Removes untracked or stale downloaded source archives with `check_mode` support.
- **`syncopated.rpmbuilder.rpm_bump`**: Updates `Version`, `Release`, and `%changelog` in `.spec` files using `python3-specfile` with diff output in `check_mode`.
- **`syncopated.rpmbuilder.rpm_vendor`**: Generates offline vendor tarballs and lockfiles for Rust, Go, Node/Bun, Python, and Zig packages.
- **`syncopated.rpmbuilder.copr_project`**: Discovers active Fedora/Rawhide/EPEL chroots and creates or updates COPR projects via `copr.v3`.
- **`syncopated.rpmbuilder.copr_package`**: Registers SCM packages (`make_srpm`, `--subdir packages/<name>`, `--webhook-rebuild`), triggers builds, and watches build completion.
- **`syncopated.rpmbuilder.copr_prune_builds`**: Prunes superseded COPR builds with `check_mode` dry-run support.
- **`syncopated.rpmbuilder.copr_badges`**: Generates shields endpoint JSON and updates README build-status blocks.

## Variable Scoping

### Tier 1: Global Variables (`inventory/group_vars/all.yml`)

All roles operate repo-agnostically using `rpmbuilder_*` variables populated from environment variables or inventory overrides (no hardcoded personal owners):

| Variable | Environment Fallback | Description |
|---|---|---|
| `rpmbuilder_repo_dir` | `RPMBUILDER_REPO_DIR` | Absolute path to the target RPM spec repository |
| `rpmbuilder_copr_owner` | `COPR_OWNER` | COPR owner / FAS username |
| `rpmbuilder_copr_project` | `COPR_PROJECT` | COPR project name |
| `rpmbuilder_git_owner` | `GITHUB_OWNER` | Git host owner or organization |
| `rpmbuilder_git_repo` | `GITHUB_REPO` | Git repository name |
| `rpmbuilder_packager` | `RPMBUILDER_PACKAGER` | Packager identity (`Name <email>`) for `%changelog` |

### Tier 2: Role-Scoped Variables (`roles/<role>/defaults/main.yml`)

Every role variable is prefixed with `<role>_` (`tooling_`, `scaffold_`, `validate_`, `vendor_`, `copr_`), includes `<role>_assert_enabled: true` for pre-flight validation in `tasks/assert.yml`, and provides idempotency overrides (`<role>_force: false` for `scaffold`, `validate`, `vendor`, `copr`; `tooling_force_render: false` for `tooling`). Registered task variables use `_<role>_*`.

## Execution Environment v3

`execution-environment.yml` defines an EE v3 image based on `registry.fedoraproject.org/fedora:rawhide` with `copr-cli`, `python3-copr`, `rpkg`, `rpmdevtools`, `rpmlint`, `mock`, `python3-specfile`, `golang`, `cargo`, `rust-packaging`, `go-vendor-tools`, `pyproject-rpm-macros`, `cargo-rpm-macros`, `git`, `make`, and `curl`.

`ansible-navigator.yml` configures Podman execution with `syncopated/rpmbuilder-ee:dev`, mounting `~/.config/copr` read-only and `${RPMBUILDER_REPO_DIR:-.}` into `/app`.

```bash
# Build the Execution Environment image
ansible-builder build --tag syncopated/rpmbuilder-ee:dev --verbosity 2

# Run a playbook inside the Execution Environment
RPMBUILDER_REPO_DIR=/path/to/repo ansible-navigator run playbooks/validate.yml
```

## Quickstart & Verification

```bash
# Install local collection reference for FQCN resolution (if ./.ansible/collections is empty)
ansible-galaxy collection install . -p ./.ansible/collections --force

# Syntax check root entrypoint and all role playbooks
ansible-playbook rpmbuilder.yml playbooks/*.yml --syntax-check

# Run pre-flight assertions in check mode
RPMBUILDER_REPO_DIR=/path/to/repo ansible-playbook playbooks/validate.yml --tags assert --check

# Lint the entire collection
ansible-lint

# Run Ansible collection sanity tests
ansible-test sanity

# Run Python unit tests
PYTHONPATH=. pytest -v tests/unit/

# Build collection tarball
ansible-galaxy collection build --force
```
