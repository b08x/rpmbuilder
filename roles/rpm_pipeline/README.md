# rpm_pipeline

Builds and publishes a single RPM release end to end, staged and tagged. The
playbook `playbooks/trackboi.yml` drives this role against the build host
(`tinybot`). The per-RPM plan, facts, and phase state live in
`tasks/trackboi.yml`.

## Stages

| Stage       | Purpose                                                                                     | Tags                                  |
|-------------|---------------------------------------------------------------------------------------------|---------------------------------------|
| `sources`   | Clone/checkout upstream at the release tag on the builder, build the Electron payload bundle outside mock (`bun install`, `bun run build`, `bunx electron-builder --linux --dir --publish never`), wrap it as a payload tarball, fetch it plus the upstream Source0 tag archive into `roles/packages/files/trackboi/sources/`. | `packages, trackboi, sources` |
| `spec`      | Ensure the `~/rpmbuild` tree + `.rpmmacros` on the builder (packages role template, `backup: true`), sync `roles/packages/files/trackboi/*` into `SPECS`/`SOURCES`. Does **not** author the spec (Phase 4). | `packages, trackboi, spec` |
| `build`     | Run `scripts/mock-build.sh` per declared chroot (SRPM + RPM per chroot), fetch artifacts into `results/trackboi/<chroot>/`, write `results/trackboi/artifacts.yml`. | `packages, trackboi, build` |
| `publish`   | Submit SRPMs to the **existing** COPR project, invoked by its **bare** CLI name `syncopated` (copr-cli resolves the user; repo results at `https://download.copr.fedorainfracloud.org/results/b08x/syncopated/`). Never created — the stage asserts the project exists; `rpm_pipeline__copr_user` keeps URL derivation fully-qualified. Each submission restricts the build to its own chroot via `--exclude-chroot` for every other project chroot (fedora-44 submission excludes f43+f45+epel-9+epel-10; epel-10 submission excludes f43+f44+f45+epel-9). **Opt-in**: default off; run only after Phase 5 verification. | `packages, trackboi, publish` |

## Usage

```bash
# Stage-by-stage (from the repository root, all target tinybot)
ansible-playbook playbooks/trackboi.yml --tags sources
ansible-playbook playbooks/trackboi.yml --tags spec
ansible-playbook playbooks/trackboi.yml --tags build
# Publish — only after the Phase 5 gate has passed
ansible-playbook playbooks/trackboi.yml --tags publish -e rpm_pipeline__stage_publish=true
```

Stage flags `rpm_pipeline__stage_sources`, `rpm_pipeline__stage_spec`,
`rpm_pipeline__stage_build` (default `true`) and `rpm_pipeline__stage_publish`
(default `false`) additionally gate each import, so a plain run executes
sources → spec → build and never publishes.

## Variables

All defaults live in `defaults/main.yml` under the repo's double-underscore
family `rpm_pipeline__*`. They mirror the plan facts recorded in
`tasks/trackboi.yml` — keep the two in sync.

Key knobs:

- `rpm_pipeline__mock_targets` — mock chroots (plan: `fedora-44-x86_64`,
  `almalinux+epel-10-x86_64`, `rocky+epel-10-x86_64`)
- `rpm_pipeline__epel_srpm_source` — which EL10 mock build's SRPM is published
  for the single `epel-10-x86_64` COPR chroot
- `rpm_pipeline__payload_build_timeout` / `rpm_pipeline__mock_build_timeout` —
  per-task timeouts for the payload bundle and clean-chroot builds

## Host prerequisites (provisioned elsewhere — setup_server / operator)

- bun toolchain on the builder (payload build happens outside mock)
- `mock` + the `/etc/mock/<chroot>.cfg` configs for every declared target
  (note: stock mock on EL10 names the Alma+EPEL target `alma+epel-10-x86_64`)
- `copr-cli` + `~/.config/copr` credentials for the publish stage
