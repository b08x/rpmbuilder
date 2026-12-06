# Execution Plan

This file orders the execution steps for the two `copr-cli` plugin modules and the Forgejo publishing adaptation; [facts.md](./facts.md) supplies the evidence each step rests on, and `goal.md`'s Done Condition defines completion. The three-file structure repeats here: this plan consumes the facts; it does not add new ones.

## Solution Approach

Add `copr-cli` integration as self-contained plugin modules alongside the existing mock workflow. The build stage stays unchanged: `scripts/mock-build.sh` produces SRPMs locally against the three provisioned chroots (`fedora-43-x86_64`, `rocky-10-x86_64`, `almalinux-10-x86_64`), exactly as it does today. A provisioning role (`roles/copr`) installs and configures the client; a submission script (`scripts/copr-build.sh`) submits those SRPMs to a Copr project, where Copr rebuilds them server-side per chroot (Context7 `/fedora-copr/copr`, `backend/docs/source/user_documentation.md`). Phase 2 then adapts the publishing step to a Forgejo RPM registry: the planned publishing script (`scripts/forgejo-publish.sh`, see Phase 2) uploads each built RPM to `PUT /api/packages/{owner}/rpm/{group}/upload` with `{group}` mirroring the three chroots per the mapping in `facts.md` (<https://forgejo.org/docs/latest/user/packages/rpm/>), so Phase 2 changes only the publishing target; the build stage is untouched.

## Phase 1: copr-cli plugin modules

In Phase 1, the work stays inside the existing mock workflow's boundary:

1. **Create the `copr` role:** `roles/copr` with `tasks/`, `defaults/`, and `templates/`, responsible for installing `copr-cli` via `dnf install copr-cli` and nothing else (install path: Context7 `/fedora-copr/copr`, `messaging/docs/user_documentation.md`).
2. **Deploy the authentication config:** template `~/.config/copr` with the `[copr-cli]` INI section — `username`, `login`, `token`, `copr_url` (Context7, `cli/copr_cli/README.rst`); (design decision) the role reads the token (e.g. variable `copr_token`) from Ansible vault or group vars; the value never enters the repository and must never be committed in plaintext. Check with `copr-cli whoami` (the gated subcommand — see first use in `goal.md`'s Done Condition).
3. **Add `scripts/copr-build.sh`:** locate the SRPM in the mock result directory — `scripts/mock-build.sh` leaves build output to mock's default resultdir unless `-o/--resultdir` is passed, and the intermediate SRPM it builds from a spec is staged in a temporary `mktemp -d` directory the script deletes (or build it via `scripts/mock-build.sh` first), then run `copr-cli build <project> <srpm>` with `--chroot` and `--exclude-chroot` passthrough, so a single submission targets or excludes chroots (option semantics: Context7, `doc/release-notes/2021-01-21.rst`).
4. **Wire into playbooks:** call the `copr` role from `rpmbuilder.yml` behind a toggle variable (`copr_enabled: false` by default), so builders without a Copr token provision unchanged. Check with `ansible-playbook --syntax-check rpmbuilder.yml`.
5. **(Optional) Python client path:** where invoking the `copr-cli` binary as a subprocess is undesirable, use `copr.v3.Client.create_from_config_file()` with `project_proxy` / `build_proxy` instead of the CLI binary (Context7, `python/docs/ClientV3.rst`).

## Phase 2: Forgejo publishing adaptation

In Phase 2, the same built RPMs change publishing target, not build stage. Phase 2 rests on two documented relations — the package belongs to the owner (not a repository), and the upload depends on HTTP Basic plus a personal access token (<https://forgejo.org/docs/latest/user/packages/>, v17.0) — and one design decision: the group maps to the chroot (this goal's design, recorded in `facts.md`):

6. **Create `scripts/forgejo-publish.sh` (planned, this goal's design):** the Phase 2 publishing script that wraps the upload and republish handling in steps 7–9 below.
7. **Publish to the Forgejo RPM registry:** after a successful mock build, run `curl --user <user>:<token> --upload-file <rpm> https://<instance>/api/packages/{owner}/rpm/{group}/upload`, with `{group}` set by the chroot-to-group mapping from `facts.md` — `fedora-43-x86_64` → `fedora/43`, `rocky-10-x86_64` → `rocky/el10`, `almalinux-10-x86_64` → `almalinux/el10` (group syntax: <https://forgejo.org/docs/latest/user/packages/rpm/>; the three-chroot mapping is this goal's design).
8. **Document consumer setup:** the served repo file endpoint, `GET https://<instance>/api/packages/{owner}/rpm/{group}.repo`, is the consumer-facing artifact — one URL serves both clients; record the dnf4 (`dnf config-manager --add-repo`) and dnf5 (`dnf config-manager addrepo --from-repofile=`) commands in `scripts/forgejo-publish.sh`'s help text (same page).
9. **Handle republish constraints in `scripts/forgejo-publish.sh`:** on HTTP 409 from the PUT, run `DELETE https://<instance>/api/packages/{owner}/rpm/{group}/package/{name}/{version}/{architecture}` and retry the PUT once; the DELETE-on-missing status is unverified (probe: DELETE a nonexistent package and record the status); treat any other non-2xx as a hard failure (RPM page + <https://forgejo.org/docs/latest/user/packages/>).

## Verification

- `ansible-playbook --syntax-check rpmbuilder.yml` and `ansible-lint` pass on the new role.
- On a provisioned builder: `copr-cli whoami` authenticates (the gated subcommand, per `goal.md`'s Done Condition); `copr-cli build <test-project> <SRPM>` accepts the submission (output format unverified — escape hatch: one real submission, record whether a build URL is printed).
- Against the Forgejo instance: the upload returns HTTP 201, and `dnf config-manager` against the `.repo` URL resolves the uploaded package.
- Endpoint compatibility for the target instance (docs verified at v17.0): the probe — `GET https://<instance>/api/packages/{owner}/rpm/{group}.repo` — returns HTTP 200 and the served `.repo` body matches the v17.0 documented shape before committing to the endpoint shapes.

## Risks and Unknowns

- **Forgejo instance version:** the documented endpoints were verified against docs v17.0 (<https://forgejo.org/docs/latest/user/packages/>); an older self-hosted major may differ. Run the `.repo` probe above before committing to the endpoint shapes.
- **Token expiration:** Copr token expiration behavior is undocumented in the gathered sources; the role aborts at the auth probe (nonzero exit from the verification subcommand) rather than at submit time; whether an expired token actually fails that probe is unknown #3 in `facts.md` until the expiration probe runs. Escape hatch: run the probe with a deliberately expired token, or consult the `/api` page.
- **SRPM transport:** whether `copr-cli build` uploads the SRPM itself (implied by the v3 client's `create_build_from_file`) needs a one-time network trace before relying on SRPM retention semantics — the escape hatch recorded in `facts.md`.
