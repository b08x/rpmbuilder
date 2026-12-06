---
name: rpmbuilder-conventions
description: Project conventions, modularity baseline, variable scoping, verification commands, and fedora-packages reference contracts for the rpmbuilder Ansible repository. Load before designing, implementing, refactoring, hardening, or verifying roles and playbooks.
---

# rpmbuilder Project Conventions

## 1. Repository Skeleton (`/home/b08x/WorkspaceV3/Syncopated/ansibles/rpmbuilder`)

- **Entry playbooks**:
  - `rpmbuilder.yml` (42 lines, 1 play on `builder`, `become: true`, `gather_facts: true`, invokes role `builder` with tag `["builder"]`)
  - `playbooks/builder.yml` (41 lines, identical play targeting `builder` -> role `builder`)
  - Note: `AGENTS.md` still references `setup_builder.yml` and `build_host`; the actual repository uses `playbooks/builder.yml` and `roles/builder`.
- **Roles**:
  - `roles/builder/`: system prerequisites (`tasks/main.yml`, `install.yml`, `user.yml`, `mock.yml`; `vars/{Fedora,Rocky,AlmaLinux}.yml`; `handlers/main.yml`; `templates/etc/mock/`; `tests/`; no `defaults/main.yml`).
  - `roles/packages/`: user rpmbuild tree + merged RPM build pipeline (`tasks/{main,build_env,sync_files,sources,spec_workspace,build,publish,stage_local_repo}.yml`; `defaults/{main,rubymine,trackboi}.yml`; `templates/{.rpmmacros.j2,artifacts.yml.j2}`; `files/<pkg>/`).
- **Inventory**:
  - `inventory/hosts.yml`: group `builder` with hosts `gir` (`local`, `192.168.41.10`), `tinybot` (SSH `192.168.41.11`), `localhost` (`local`). Default `ansible_user: "{{ lookup('env', 'USER') }}"`, `ansible_connection: ssh`.
  - `inventory/group_vars/all.yml`: defines `user` (`name`, `group`, `home`, `shell: /usr/bin/zsh`) and `mock_cache_dir: /var/cache/mock`.
- **Configuration & Tooling**:
  - `ansible.cfg`: `inventory = ./inventory/hosts.yml`, `roles_path = ./roles:../roles`, `gathering = smart`, `interpreter_python = auto_silent`, `remote_tmp = /tmp`, `local_tmp = /tmp`, `forks = 10`, `host_key_checking = False`, `stdout_callback = default`, `callback_result_format = yaml`, inventory plugins `yaml, ini`.
  - `.ansible-lint`: excludes `.ansible/`, `roles/packages/defaults/trackboi.yml`, `roles/packages/defaults/rubymine.yml`; skips `var-naming[no-role-prefix]`.
  - `.pre-commit-config.yaml`: `mirrors-prettier` (`v3.1.0`, `yaml`/`toml`) + local `ansible-lint` (`always_run: true`, `pass_filenames: false`).
  - `requirements.txt`: `ansible-core>=2.15.0`, `ansible-lint>=6.0.0` (no `requirements.yml` for Galaxy collections; `meta/main.yml` `dependencies: []` on both roles).
  - `scripts/`: `mock-build.sh` (285 lines), `clean-cache.sh` (149 lines).
  - `vars/main.yml`: non-YAML plain-text package URL/version scratch list (107 lines; not valid YAML vars).
  - `goals/`: `copr-plugin-modules/` (`goal.md`, `facts.md`, `plan.md`) and `refactor-fedora-packages/`.

---

## 2. Variable Scoping & Naming Conventions

- **Tier 1 (Global / Group / Playbook)**:
  - `inventory/group_vars/all.yml`: unprefixed `user.*`, `mock_cache_dir`.
  - `rpmbuilder.yml` & `playbooks/builder.yml`: inline play `vars:` set `build_host_user`, `mock_config`, `build_host_*`, and `packages_*` (legacy prefixing from pre-rename `build_host`).
- **Tier 2 (Role-scoped)**:
  - `roles/builder/vars/{Fedora,Rocky,AlmaLinux}.yml`: uses double-underscore grouping (`packages__build_host`, `packages__mock_deps`, `packages__dev_tools`, combined into `packages.build_host`), `mock_configs`, `mock_templates`, `_mock_targets`.
  - `roles/packages/defaults/main.yml`: `packages_*` for build_env (`packages_user`, `packages_create_directories`, `packages_setup_macros`, `packages_home_dir`, `packages_build_dir`, `packages_directories`) and `rpm_pipeline__*` double-underscore family for pipeline state (`rpm_pipeline__package_name`, `rpm_pipeline__mock_targets`, `rpm_pipeline__stage_*`, `rpm_pipeline__copr_*`, etc.).
  - Per-package plan/data YAML files live in `roles/packages/defaults/<pkg>.yml` and MUST be excluded in `.ansible-lint`.
- **Registered variables**:
  - `roles/packages` pipeline tasks use `__rpm_pipeline__<name>` (e.g. `__rpm_pipeline__mock_cfg`, `__rpm_pipeline__copr_check`), while `stage_local_repo.yml` uses `_createrepo_check` / `_createrepo_exec` and `sync_files.yml` uses unprefixed `files_dir_stat` / `packages_files`.
  - **Standard for new/refactored roles**: Tier 1 unprefixed in `group_vars/`; Tier 2 `<role>_<var>` (or `<role>__<group>_<var>`) in `defaults/main.yml` and `vars/main.yml`; registered variables `_<role>_<action>_result`.

---

## 3. Task Conventions, Tagging & Modularity Baseline

- **Task Dispatcher pattern**: Both `roles/builder/tasks/main.yml` and `roles/packages/tasks/main.yml` dispatch to sub-files via `ansible.builtin.import_tasks` with `when: <flag> | default(...) | bool` and family tags (`["build-host", ...]`, `["packages", ...]`).
- **Backup-on-write**: `template` and `copy` tasks managing `/etc/mock/*` and `~/.rpmmacros` set `backup: true`.
- **Pre-flight assertions**:
  - `roles/builder` currently has **no** `tasks/assert.yml`.
  - `roles/packages` embeds inline `ansible.builtin.assert` checks inside `sources.yml`, `spec_workspace.yml`, `build.yml`, and `publish.yml`, but has **no** dedicated `tasks/assert.yml` gated by `<role>_assert_enabled | default(true) | bool`.
- **Sandi Metz Modularity Baseline (measured)**:
  - Budget limits: task files `<= 100` lines and `<= 10` tasks; tasks `<= 5` operational lines and `<= 4` module args; root playbooks 1 primary role per play.
  - Current violations in `roles/packages/tasks/`:
    - `sources.yml`: **155 lines, 17 tasks** (over both limits)
    - `publish.yml`: **131 lines, 11 tasks** (over both limits)
    - `spec_workspace.yml`: **115 lines**, 8 tasks (over line limit)
    - `build.yml`: **101 lines**, 10 tasks (1 line over limit)
  - Compliant files: `roles/builder/tasks/{main:30L/5T, install:8L/1T, user:13L/2T, mock:33L/3T}`, `roles/packages/tasks/{main:50L/7T, build_env:23L/2T, sync_files:66L/5T, stage_local_repo:48L/4T}`.

---

## 4. Platform, Layer Boundaries & Verification Commands

- **Target platforms**: Fedora (43/44+), Rocky Linux 10, AlmaLinux 10 (`x86_64`, `aarch64`); package manager `dnf` (`dnf4`/`dnf5`); `mock` chroots with `systemd-container`.
- **Layer boundaries**:
  - **Ansible manages**: host RPM dev packages (`dnf`), `mock` group membership, `/etc/mock/*.cfg` & `/etc/mock/templates/*.tpl`, `/var/cache/mock`, user `~/rpmbuild/{BUILD,RPMS,SOURCES,SPECS,SRPMS}` and `~/.rpmmacros`, and pipeline orchestration (`sources` -> `spec_workspace` -> `build` -> `publish`).
  - **Mock chroots / container layers manage**: clean-chroot buildroot sysroots (`/var/lib/mock/<target>`), `BuildRequires` installation inside chroots, and `rpmbuild` execution via `scripts/mock-build.sh`.
- **Project verification commands** (non-mutating on controller/localhost):
  - `ansible-playbook rpmbuilder.yml --syntax-check`
  - `ansible-lint` (version 25 / `ansible-core` 2.18+)
  - `pre-commit run --all-files`
  - `ansible-playbook rpmbuilder.yml --limit localhost --check --diff` (never run mutating plays on host workstation)
- **Existing `goals/copr-plugin-modules/` plan**:
  - Phase 1: `roles/copr` (install `copr-cli`, template `~/.config/copr` `[copr-cli]` INI with `username`, `login`, `token`, `copr_url`; verify with `copr-cli whoami`; wired into `rpmbuilder.yml` behind `copr_enabled: false`) + `scripts/copr-build.sh` (`--chroot` / `--exclude-chroot`).
  - Phase 2: `scripts/forgejo-publish.sh` (`PUT /api/packages/{owner}/rpm/{group}/upload`, HTTP 409 delete-then-reupload via `DELETE .../package/{name}/{version}/{architecture}`, `.repo` consumer URL).

---

## 5. Reference Repository Contracts (`/home/b08x/WorkspaceV3/Syncopated/fedora-packages`)

### 5.1 Container, Compose, Justfile, COPR Makefile, Hooks & CI

- **`Containerfile`**: `FROM registry.fedoraproject.org/fedora:rawhide`; installs `copr-cli rpkg rpmdevtools rpmlint mock git make curl pyproject-rpm-macros cargo-rpm-macros python3-specfile golang cargo rust-packaging go-vendor-tools` with `--nodocs --setopt=install_weak_deps=0`; `WORKDIR /app`.
- **`compose.yml`**:
  - Service `tooling`: `image: fedora-packages/tooling:dev`, `user: "0:0"`, `working_dir: /app`, `HOME: /tmp` (ephemeral copr cache), volumes `.:/app:z` and `${HOME}/.config/copr:/tmp/.config/copr:ro,Z`.
  - Service `mock`: same image/mounts with `privileged: true` (rootless podman `CAP_SYS_ADMIN` for `mock --isolation=simple`).
- **`justfile`**: `owner` (`COPR_OWNER`, default `caiobruno`), `github_owner` (`GITHUB_OWNER`, default `c4i0b`), `project := owner/fedora-packages`. `runner` runs `podman compose run --rm tooling` unless `FEDORA_PACKAGES_DIRECT=1`. Recipes: `image`, `shell`, `lint`, `srpm name`, `test`, `validate *pkgs`, `prune-sources`, `build-local name chroot="default"`, `bump name version`, `status`, `prune-builds dry=""`, `watch name="" interval="90"`, `setup`, `new-package name kind="source"`, `add-package name`, `analyze-logs`, `badges`, `build name`.
- **`.copr/Makefile`**:
  - Targets `srpm` (depends on `vendor`) and `vendor`.
  - `srpm`: runs `rpmbuild -bs --define "_sourcedir $(srcdir)" --define "_srcrpmdir $(abspath $(outdir))" --define "_disable_source_fetch 0" --define "_source_payload w1T.zstdio" $(specfile)`.
  - `vendor`: if spec matches `^%goprep|go-vendor-tools`, `^%cargo_prep`, or `^Source[0-9]*:.*zig-pkg.tar`, ensures `python3` and runs `python3 $(selfdir)../tools/vendor-sources.py $(srcdir) $(specfile)`.
- **`.githooks/`**: `pre-commit` runs `tools/pre-commit.sh` (directly if `rpmspec` is present, else via `podman compose run --rm tooling`) plus `bd` (beads) hook if `bd` is installed. `pre-push`, `prepare-commit-msg`, `post-checkout`, `post-merge` are beads v1.3.1 hook wrappers.
- **`.github/workflows/`**:
  - `validate.yml`: runs on `registry.fedoraproject.org/fedora:43` (`dnf install git make rpmdevtools rpmlint just curl`), restores `sources-v4-` cache (`packages/**/*.{tar.*,tgz,zip}` + `.vendor-ok`), computes scope via `tools/validate-scope.sh`, runs `just test` and `just validate <pkgs>` with `FEDORA_PACKAGES_DIRECT=1 KEEP_SOURCES=1`, prunes unreferenced sources (`just prune-sources`), emits `tools/ci-summary.sh`, saves cache on `full` scope when `srcs_epoch` changed, trims stale caches via `tools/trim-caches.sh`.
  - `autoupdate.yml`: cron `23 1-21/4 * * *` + `workflow_dispatch`, runs `.github/scripts/autoupdate.sh` and pushes `main` with rebase retry.
  - `badges.yml`: cron `41 2,6,10,14,18,22 * * *` + `workflow_dispatch`, runs `tools/update-badges.sh`, commits `badges README.md` with `[skip ci]`.

### 5.2 `tools/` Scripts Contract Summary

| Script | CLI Signature / Env | Exact Logic & Invariants |
|---|---|---|
| `tools/host.sh` | `host_detect [remote_url]` (auto-runs argless on source) | Parses `origin` remote (`https://`, `git@`, `ssh://`); sets `GIT_HOST` (fallback `github.com`), `GIT_OWNER` (last path segment), `GIT_REPO`, `GIT_REPO_CLEAN`, `GIT_SLUG`, `GIT_WEB_BASE`, `GIT_RAW_BASE`, `GIT_API_BASE` (supports `github.com`, `gitlab.com`, `codeberg.org`, generic Forgejo `/api/v1`). |
| `tools/lib.sh` | Sourced library (`upstream_home`, `package_dirs`, `srcs_find`, `lint_spec`, `render_spec`, `check_package`) | `package_dirs`: only dirs with git-tracked `packages/*/*.spec`. `lint_spec`: filters `invalid-url Source[0-9]*: .*vendor\.tar`, fails on `grep -c 'E: ' > 0`. `check_package`: enforces single `.spec`, `Name:` == dirname, changelog `ver-rel` + weekday match, `BuildRequires` for `%go_vendor_license`/`%cargo_`/`%pyproject_`/`uv pip install`, `__requires_exclude` for `pip`/`venv`, no undefined scriptlet macros (`rpmspec -P`), no bare `%macro` in comments (`rpm < 4.20`), no `install -D .../` trailing slash, `gtk-update-icon-cache` stripped for `./install.sh`, wallpaper 5-DE entries + flat `wallpapers/%{name}-<img/>` + `WxH`, fish `vendor_*.d`, no arch-dependent `Source` URLs, no scriptlet writes outside `%{buildroot}`, `BuildRequires` for `python3/node/npm/cargo/go`, valid `upstream` file. |
| `tools/test.sh` | No args | Checks: no committed archives/fonts (`.tgz`, `.tar.*`, `.zip`, `.src.rpm`, `.ttf/.otf/.ttc/.woff2`), no extensionless binary payloads (`file -b --mime-type`), `sh -n` on shebang scripts, no `%cargo_prep -v vendor` (must use `vendor-deps/`), `zig build --system` when `zig-pkg.tar` present, `host.sh` self-tests, `check_package` on all `package_dirs`, renders all `templates/*.spec.tpl` via `render_spec ... 1` and verifies `check_package` + `lint_spec`. |
| `tools/lint.sh` | `[pkg ...]` | Runs `lint_spec` per `.spec` (all `packages/*/*.spec` if no args, else restricted to given package names). One `rpmlint` process per spec. |
| `tools/prune-sources.sh` | No args | Removes untracked archives (`*.tar.*`, `*.tgz`, `*.zip`) in `packages/*/` not referenced by `rpmspec -P` `Source`/`Patch` tags (fallback `%{name}`/`%{version}`), deletes phantom dirs without specs, and deletes volatile `latest/download` payloads so they re-fetch. |
| `tools/bump.sh` | `<package> <version>` | Replaces `-` / space with `.` in `Version:`; preserves raw version in `%global tag` if present; runs `rpmdev-bumpspec -n <ver> -c "Update to <ver>"` or Python fallback updating `Version:`, `Release: 1%{?dist}`, and `%changelog` using `git config user.name`/`user.email`. |
| `tools/vendor-sources.py` | `<source-dir> <spec>` (`VENDOR_STATS` env optional) | Stdlib-only Python 3. Detects Go (`%goprep`/`go-vendor-tools`), Cargo (`%cargo_prep`), Zig (`Source*:.*zig-pkg.tar`). Uses `.vendor-ok` SHA-256 fingerprint (spec + script + source archive sizes + `rpm -q` toolchain) to skip unchanged vendoring. Fetches GitHub submodules via API, builds `zig-pkg.tar.zst` (Zig closure), `*-vendor.tar.*` (`go_vendor_archive`), or `vendor.tar.zst` (`cargo vendor --locked vendor-deps` + `git-sources.conf`). Verifies `Source0` topdir matches `%setup -n`/`%autosetup -n`. |
| `tools/setup-project.sh` | `<owner>/<project>` (`CHROOT_ARCHES` default `x86_64`) | Discovers 3 latest `fedora-[0-9]+-$arch`, `fedora-rawhide-$arch`, and latest `epel-[0-9]+-$arch` via `copr-cli list-chroots`; runs `copr-cli create` (idempotent `\|\| true`) + `copr-cli modify --follow-fedora-branching on --fedora-review on --appstream off --auto-prune on --enable-net on`. |
| `tools/watch-build.sh` | `<owner/project> [package] [interval=90]` | Queries `copr.fedorainfracloud.org/api_3/build/list`; locks onto newest in-flight (`pending`/`starting`/`running`) build IDs on first poll; fails fast (exit 1) if any chroot enters `failed`; exits 0 only if all watched builds finish `succeeded`. |
| `tools/prune-builds.sh` | `<owner/project> [dry]` | Lists builds via `copr-cli list-builds`; keeps newest finished build per package plus all `running/starting/pending/importing` builds; deletes older builds via `copr-cli delete-build` (or prints `would delete:` when `dry` is non-empty). |
| `tools/update-badges.sh` | `[owner/project] [git_owner/repo]` | Queries `api_3/monitor` + chroot `repodata/primary.xml.gz`; writes `badges/<chroot>.json`, `badges/packages.json`, `badges/<pkg>.json`; updates `<!-- chroot-badges -->`, `<!-- package-badges -->`, and `<!-- build-status -->` blocks in `README.md` (preserving timestamp if status unchanged). |
| `tools/new-package.sh` | `<name> [kind=bin]` | Renders `templates/<kind>.spec.tpl` to `packages/<name>/<name>.spec` via `render_spec`; lists remaining `__[A-Z]+__` placeholders; runs `check_package \|\| true`. |
| `tools/build-local.sh` | `<package> [chroot\|all\|default]` (`COPR_OWNER`, `MOCK_ARCH`) | Builds SRPM via `make -f .copr/Makefile srpm` into `/tmp/srpm`, then runs `mock --isolation=simple --rebuild --no-bootstrap-chroot --uniqueext="fp$$" --enable-network -r <chroot>`. `default` targets `fedora-rawhide-$arch` + oldest stable Fedora chroot in COPR project. |

### 5.3 Spec Templates (`templates/*.spec.tpl`) & Placeholder Tokens

1. `bin.spec.tpl`: `___NAME__`, `__NAME__`, `__VERSION__`, `__SUMMARY__`, `__LICENSE__`, `__URL__`, `__SOURCE0__`, `__APPID__`, `__DATE__`, `__PACKAGER__`
2. `bun.spec.tpl`: `___NAME__`, `__NAME__`, `__VERSION__`, `__SUMMARY__`, `__LICENSE__`, `__URL__`, `__SOURCE0__`, `__BUILD_CMD__`, `__BUILD_OUTPUT__`, `__DATE__`, `__PACKAGER__`
3. `electron.spec.tpl`: `__NAME__`, `__VERSION__`, `__SUMMARY__`, `__LICENSE__`, `__URL__`, `__SOURCE0__`, `__SOURCE1__`, `__PAYLOAD_DIR__`, `__BIN__`, `__APPID__`, `__DATE__`, `__PACKAGER__`
4. `fish-plugin.spec.tpl`: `__NAME__`, `__VERSION__`, `__SUMMARY__`, `__LICENSE__`, `__URL__`, `__SOURCE0__`, `__PAYLOADDIR__`, `__EXTRAREQ__`, `__EXTRAINSTALL__`, `__EXTRAFILES__`, `__LICENSEFILE__`, `__DATE__`, `__PACKAGER__`
5. `font.spec.tpl`: `__NAME__`, `__VERSION__`, `__SUMMARY__`, `__LICENSE__`, `__URL__`, `__SOURCE0__`, `__SOURCE1__`, `__DATE__`, `__PACKAGER__`
6. `go.spec.tpl`: `__NAME__`, `__VERSION__`, `__SUMMARY__`, `__LICENSE__`, `__URL__`, `__GOIPATH__`, `__DATE__`, `__PACKAGER__`
7. `icon-theme.spec.tpl`: `__NAME__`, `__VERSION__`, `__SUMMARY__`, `__LICENSE__`, `__URL__`, `__SOURCE0__`, `__TAG__`, `__THEMEPREFIX__`, `__PAYLOAD_DIR__`, `__LICENSEFILE__`, `__DATE__`, `__PACKAGER__`
8. `nerd-fonts.spec.tpl`: `__NAME__`, `__VERSION__`, `__SUMMARY__`, `__LICENSE__`, `__URL__`, `__SOURCE0__`, `__SOURCE1__`, `__DATE__`, `__PACKAGER__`
9. `python.spec.tpl`: `__NAME__`, `__VERSION__`, `__SUMMARY__`, `__LICENSE__`, `__URL__`, `__SOURCE0__`, `__APPID__`, `__DATE__`, `__PACKAGER__`
10. `rust.spec.tpl`: `__NAME__`, `__VERSION__`, `__SUMMARY__`, `__LICENSE__`, `__URL__`, `__DATE__`, `__PACKAGER__`
11. `source.spec.tpl`: `__NAME__`, `__VERSION__`, `__SUMMARY__`, `__LICENSE__`, `__URL__`, `__SOURCE0__`, `__DATE__`, `__PACKAGER__`
12. `wallpaper.spec.tpl`: `__NAME__`, `__VERSION__`, `__SUMMARY__`, `__LICENSE__`, `__URL__`, `__COMMIT__`, `__SNAPSHOT__`, `__AUTHOR__`, `__SKIP__`, `__LICENSEFILE__`, `__DATE__`, `__PACKAGER__`
