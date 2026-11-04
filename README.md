<div align="left">

# Ansible Collection: An RPM Packaging Exercise

This repository is a working exercise in current RPM build practice. You take custom software the distros do not ship — `yaru-theme`, `ydotool`, `input-remapper`, `gtk-layer-shell`, and others — and package it the way upstream Fedora and EL do: spec-driven `rpm-build` trees, clean-chroot reproducible builds under `mock`, `rpmlint` hygiene, and the modern toolchain (`rpm-build`, `rpmdevtools`, `koji`, `fedpkg`, `copr`).

It is the packaging limb of the three-repository stack. The same builder hosts (`gir`, `tinybot`) that compose images and converge workstations also produce the packages those layers draw on. This README is written for both humans and AI coding agents working in the stack.

</div>

## Stack

Three repositories provision one machine, in order:

| Repository | Layer | Role |
|---|---|---|
| [`../osbuild`](../osbuild) | Layer 0 | Compose base images (installer ISOs, bootc containers, Vagrant boxes) via Red Hat image-builder/osbuild |
| [`../workstation`](../workstation) | Layer 1 | Converge Fedora 44 / AlmaLinux 10 / Rocky 10 hosts with ten Ansible roles |
| [`dotfiles` (via yadm)](https://gitlab.com/syncopatedX) | Layer 2 | User-level configuration |
| **this repo** | packaging limb | Provision builders and produce custom RPMs the other layers draw on |

The levels feed forward: Ansible describes the builder → the builder runs `mock` → `mock` instantiates a clean chroot from a declared package set → the chroot builds the RPM → the RPM installs into the hosts and images the other layers compose.

Honest seam status: the tie-in today is the shared stack and the shared builder hosts (`gir`, `tinybot`) — not a wired pipeline. The Forgejo publishing phase on the roadmap would make these RPMs consumable as a hosted `.repo` that workstation's `repositories` playbook could consume. That seam is intent, not reality. (Workstation's README describes this repo as an "rpm_dev role"; the actual roles are `build_host` and `packages` — consider this the current record.)

## What This Repo Provisions

1. **A builder.** One playbook run installs the toolchain and creates the `~/rpmbuild` hierarchy (`BUILD`, `RPMS`, `SOURCES`, `SPECS`, `SRPMS`), generates `.rpmmacros`, and adds your user to the `mock` group.
2. **Custom package specs in-tree.** Managed specs and sources live under `roles/packages/files/<pkg>/` and sync to the builder.
3. **Six reproducible build targets.** The same spec builds under multiple distributions — see the targets table below.

### Toolchain

| Tool | What it's for |
|---|---|
| `rpm-build`, `rpmdevtools` | Spec-driven builds and the `rpmbuild` tree |
| `rpmlint` | Spec and package hygiene |
| `mock` | Clean-chroot reproducible builds |
| `koji`, `fedpkg`, `fedora-packager` | The upstream Fedora build workflow this repo practices |
| `createrepo_c` | Repository metadata |
| `rpmspectool` | Download spec sources (Fedora builders only; not in the Rocky/AlmaLinux package lists) |
| `rpm-sign` | Package signing |

### One spec, three formal systems

The point of the exercise is that a single `.spec` file is interpreted by three different build systems — `fedora-43-x86_64`, `rocky-10-x86_64`, `almalinux-10-x86_64` — from the same sources, yielding three comparable verdicts. If no `-r` target is given, `mock-build.sh` reads the host's `/etc/os-release` and selects the matching chroot as the default branch — the build script selects its formal system by inspecting the machine it runs on.

"Reproducible" here has a concrete meaning: each build re-instantiates the build system from its declared package set (`enable_bootstrap: true`, `cache_topdir: /var/cache/mock`, `cleanup_on_success: true`, `cleanup_on_failure: false`) rather than inheriting prior state.

### Packaged Software

Custom implementations the distros do not ship, packaged here instead:

`cpulimit`, `gtk-layer-shell`, `gtk4-layer-shell`, `input-remapper`, `omega13`, `python-JACK-Client`, `python-dbus-next`, `python-evdev`, `python-scikit-build-core`, `python-transcribe-cpp`, `yaru-theme`, `ydotool`

Two have verified consumers in Layer 1: `yaru-theme` → workstation's `desktop_ui` role; `input-remapper` → workstation's `tools` role. The rest are components of the kind workstation roles and osbuild component files reference.

## Quickstart

### 1. Provision a builder

**Start here** — the canonical first command provisions the local machine:

```bash
# Provision local machine (default target: gir / localhost)
ansible-playbook rpmbuild.yml --limit gir --ask-become-pass

# Provision remote builder (e.g., tinybot)
ansible-playbook rpmbuild.yml --limit tinybot --ask-become-pass

# Standalone execution on localhost
ansible-playbook rpmbuild.yml --limit localhost --ask-become-pass
```

Verify your user is in the `mock` group (log out and back in, or run):

```bash
newgrp mock
```

> **Note:** mock group errors are the most common first-run failure. If a build fails with a permission error about the mock group, re-run `newgrp mock` (or re-login) and retry.

### 2. Verify the provisioning

```bash
mock --version && rpmlint --version
```

Expect both to print version strings with no errors. If so, the builder is ready.

### 3. First build of a real managed spec

```bash
./scripts/mock-build.sh -r rocky-10-x86_64 roles/packages/files/ydotool/ydotool.spec
```

Expect a result directory containing the built RPM and SRPM alongside the build logs.

## Packaging a Custom Application

This is the repo's central workflow — the exercise itself:

1. **Create the spec**: add `roles/packages/files/<pkg>/<pkg>.spec`.
2. **Place sources**: put tarballs and patches in `roles/packages/files/<pkg>/sources/`.
3. **Sync to the builder**: run the `packages` role's sync task (`sync_files.yml` syncs specs and sources into the target tree).
4. **Build**: `./scripts/mock-build.sh -r <target> <pkg>.spec`, then repeat for the other chroots.

See any package under `roles/packages/files/` for a working in-tree example — `ydotool` is a small one to start from.

## Script Reference

### `scripts/mock-build.sh`

Builds binary and source RPMs inside clean chroots, from a `.spec` or an existing `.src.rpm`. Auto-detects the host distribution if no target is specified:

```bash
# Build from a spec file (automatically finds SOURCES and builds SRPM + RPM)
./scripts/mock-build.sh /path/to/package.spec

# Rebuild an existing SRPM
./scripts/mock-build.sh mypackage-1.0-1.el10.src.rpm

# Target a specific distribution chroot
./scripts/mock-build.sh -r rocky-10-x86_64 mypackage.spec
./scripts/mock-build.sh -r almalinux-10-x86_64 mypackage.spec
./scripts/mock-build.sh -r fedora-43-x86_64 mypackage.spec

# Initialize a chroot without building
./scripts/mock-build.sh -r rocky+epel-10-x86_64 --init

# Drop into an interactive shell inside the chroot
./scripts/mock-build.sh -r rocky-10-x86_64 --shell

# Specify custom sources directory and output destination
./scripts/mock-build.sh -s ./SOURCES -o ./output mypackage.spec
```

Additional flags: `--clean` scrubs the chroot before building; `--no-clean` skips cleaning after the build. `--enable-network` permits network access during the build, and `--with-srpm-only` produces just the source RPM.

### `scripts/clean-cache.sh`

Reclaims disk space or purges contaminated caches:

```bash
# Scrub all mock caches and chroots across all targets
./scripts/clean-cache.sh --all

# Clean specific target chroot
./scripts/clean-cache.sh -r fedora-43-x86_64

# Clean package manager cache only (dnf/yum)
./scripts/clean-cache.sh --dnf-cache

# Scrub mock caches and also wipe local ~/rpmbuild/BUILD and BUILDROOT workspace
./scripts/clean-cache.sh --all --rpmbuild
```

## Mock Configuration Targets

| Distribution | Target Root | Configuration Source |
|---|---|---|
| **Fedora** | `fedora-43-x86_64`, `fedora-43-aarch64` | `custom-fedora-branched.tpl`, `custom-fedora-43.cfg` |
| **Rocky Linux** | `rocky-10-x86_64` | `custom-rocky-10.tpl`, `rocky-10-x86_64.cfg` |
| **Rocky + EPEL** | `rocky+epel-10-x86_64` | `custom-epel-z-10.tpl`, `rocky+epel-10-x86_64.cfg` |
| **AlmaLinux** | `almalinux-10-x86_64` | Native `/etc/mock/almalinux-10-x86_64.cfg` |
| **AlmaLinux + EPEL** | `almalinux+epel-10-x86_64` | `almalinux+epel.cfg.j2` — template in-tree, not wired to a vars file — chroot not provisioned by the playbook |

Pre-configured chroots pin Fedora 43; AlmaLinux ships stock mock configs referenced directly by name. The six provisioned targets come from the `_mock_targets` entries — two per distribution (`x86_64` and `aarch64`).

## Roadmap

The design principle is chroot mirroring: the same primary targets — one per distribution (`fedora-43-x86_64`, `rocky-10-x86_64`, `almalinux-10-x86_64`) — echo through every extension.

- **Copr submission** — a `copr-cli` role and script that send mock-built SRPMs to Fedora Copr for server-side rebuilds, with `--chroot` / `--exclude-chroot` selection mirroring the mock targets. Detail: [goals/copr-plugin-modules](./goals/copr-plugin-modules/).
- **Forgejo publishing** — upload built RPMs to a self-hosted [Forgejo package registry](https://forgejo.org/docs/latest/user/packages/) with group layout mirroring the chroots (`fedora/43`, `rocky/el10`, `almalinux/el10`).
- **Consumer seam** — the served `.repo` file is the intended handoff: workstation's `repositories` playbook (`playbooks/repositories.yml`) would consume it, closing the producer/consumer loop across the stack. Roadmap, not reality.

## Repository Structure

```text
├── rpmbuild.yml                  # Root entrypoint playbook for builder provisioning
├── ansible.cfg                   # Ansible configuration (roles, inventory, callbacks)
├── inventory/                    # Host inventory & group variables
│   ├── hosts.yml                 # Target builders: gir (local), tinybot (remote), localhost
│   └── group_vars/
│       └── all.yml               # User identity SSOT and mock cache configurations
├── playbooks/
│   └── setup_builder.yml         # Builder provisioning playbook calling build_host and packages
├── roles/
│   ├── build_host/             # System-level prerequisites (packages, user, mock)
│   └── packages/                 # User rpmbuild tree, macros, and spec/source sync
│       ├── defaults/main.yml     # User & build path configurations
│       ├── tasks/                # Build env & file sync tasks
│       ├── templates/            # User .rpmmacros template
│       └── files/                # Managed package specs and sources (<pkg>/*.spec, <pkg>/sources/*)
├── scripts/
│   ├── mock-build.sh             # Workflow automation script for isolated builds
│   └── clean-cache.sh            # Mock cache & chroot cleanup utility
├── goals/                        # Self-directed planning: goal/facts/plan triads per objective
│   ├── refactor-rpm-roles/       # Completed role-split objective
│   └── copr-plugin-modules/      # Roadmap: copr-cli modules & Forgejo publishing
├── requirements.txt              # Python & tooling requirements
├── .pre-commit-config.yaml       # Pre-commit quality hooks (prettier, ansible-lint)
└── README.md
```

Maps of this repo: [AGENTS.md](./AGENTS.md) is the agent-facing guide (onboarding, commands, gotchas); `goals/` holds the goal/facts/plan triads used to plan work on this repo itself.

## Development

To run syntax and quality checks:

```bash
# Syntax check
ansible-playbook rpmbuild.yml --syntax-check

# Run ansible-lint
ansible-lint

# Run pre-commit hooks
pre-commit run --all-files
```

**License:** MIT — see [`LICENSE`](LICENSE). Specs, scripts, and playbooks in this repository may be shared and reused under its terms.
