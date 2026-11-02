# Facts

This file carries only verified evidence for the two `copr-cli` plugin modules and the Forgejo publishing adaptation, staged as reference bullets: every factual bullet names its source — a Context7 `/fedora-copr/copr` doc path for Copr, or a `forgejo.org/docs/latest` page (v17.0) for the registry — and the four unverified items sit at the end, each bound to an exact escape hatch. The three-file goal structure depends on this file: `goal.md` states the objective, this file carries the evidence, and `plan.md` orders the steps.

## copr-cli

- **Install.** `sudo dnf install copr-cli` installs the `copr-cli` binary (Context7 `/fedora-copr/copr`, `messaging/docs/user_documentation.md`, Quick start).
- **Create a project.** `copr-cli create first-project --chroot fedora-rawhide-x86_64` creates a project; `--chroot` selects its build targets (Context7, `backend/docs/source/user_documentation.md`). `copr-cli` authenticates API calls with the token configured in `~/.config/copr` (Context7, `cli/copr_cli/README.rst`); the fetched pages do not state whether unauthenticated project creation is possible — treat anonymous creation as unavailable until probed (`copr-cli create` without `~/.config/copr`).
- **Submit a build.** `copr-cli build <project> <path-to-SRPM>` submits a build from a local source path; mock or rpmbuild produce the SRPM locally, and Copr rebuilds it server-side per chroot (Context7, `backend/docs/source/user_documentation.md`). The SRPM `scripts/mock-build.sh` produces is the local source path `copr-cli build` submits.
- **Select chroots.** `--chroot` selects the build targets; `--exclude-chroot` removes chroots from the enabled set (Context7, `doc/release-notes/2021-01-21.rst`).
- **Authenticate.** `copr-cli` authenticates with an HTTP API token — not SSH keys — configured in `~/.config/copr`, an INI file whose `[copr-cli]` section carries `username`, `login`, `token`, and `copr_url` (Context7, `cli/copr_cli/README.rst`). At the token page <https://copr.fedorainfracloud.org/api/>, the Fedora Copr instance generates the token (Context7, `messaging/docs/client_v3/client_initialization.md`).
- **Reproduce builds locally.** `copr-rpmbuild` reproduces a Copr build locally (`dnf install copr-rpmbuild`, then `copr-rpmbuild --task-url <backend get-build-task URL> --chroot <chroot>`) and requires mock configured (Context7, `doc/user_documentation/reproducing_builds.rst`) against the three provisioned chroots this repository already configures (`fedora-43-x86_64`, `rocky-10-x86_64`, `almalinux-10-x86_64`).
- **Python alternative.** `copr.v3.Client.create_from_config_file()` exposes client proxies including `build_proxy.create_build_from_file`, which submits from a local SRPM `file_path` (Context7, `python/docs/ClientV3.rst`).

## Forgejo package registry

All bullets below come from <https://forgejo.org/docs/latest/user/packages/rpm/> unless noted; overview: <https://forgejo.org/docs/latest/user/packages/>, docs version v17.0.

- **RPM support.** The Forgejo package registry supports RPM packages consumed with `yum` / `dnf` (overview page, v17.0).
- **Publish.** `PUT https://<instance>/api/packages/{owner}/rpm/{group}/upload` publishes a package, with the RPM file in the request body, authenticated with HTTP Basic and a personal access token; the documented form is `curl --user your_username:your_token --upload-file path/to/file.rpm .../api/packages/testuser/rpm/upload`.
- **Group.** The optional `{group}` path segment accepts layout paths such as `el7`, `rocky/el9`, `test/fc38` — or empty (same page). This goal reads the group syntax as a partition of one owner's packages into layout-compatible groups — a design reading, not a doc-sourced statement; only the syntax examples are doc-sourced. This goal's design maps the three provisioned chroots onto that syntax (design decision, not doc-sourced): `fedora-43-x86_64` → `fedora/43`, `rocky-10-x86_64` → `rocky/el10`, `almalinux-10-x86_64` → `almalinux/el10`.
- **Consume.** dnf5: `dnf config-manager addrepo --from-repofile=https://<instance>/api/packages/{owner}/rpm/{group}.repo`; dnf4: `dnf config-manager --add-repo <same URL>`; private registries accept credentials embedded as `https://{username}:{token}@...` in the URL (same page).
- **Republish constraint.** A file with the same name cannot be published twice; at the upload endpoint, a same-named PUT returns HTTP 409 — which sounds like a retryable error, but is a documented design boundary: the only path to a re-publish is delete-first, via `DELETE https://<instance>/api/packages/{owner}/rpm/{group}/package/{name}/{version}/{architecture}`, then upload again (RPM page + overview page).
- **Negative capability.** The registry cannot edit a published package in place, and a same-named upload returns HTTP 409 (Republish constraint above) — delete-and-recreate is therefore the only mechanism (overview page).
- **Ownership and access.** A package belongs to an owner — a user or an organisation — not to a repository; write access belongs to the owner or to org members with admin/write permission (overview page).

## Unknowns (Escape Hatches)

Four items sit outside the verified ledger; each stays at Low confidence until its escape hatch runs:

- **Instance version (Low confidence).** Unverified whether the target self-hosted instance serves the same RPM endpoints as docs v17.0. Escape hatch: probe `GET https://<instance>/api/packages/{owner}/rpm/{group}.repo` against the actual instance — HTTP 200 with the served `.repo` body matching the v17.0 documented shape confirms compatibility; 401/403 indicates auth/ownership failure, not version skew; 404 indicates the endpoint is absent on that instance — fall back to a diff of `user/packages/rpm/` between doc versions.
- **SRPM transport (Low confidence).** Unverified whether `copr-cli build` uploads the SRPM over HTTP itself; the v3 client's `create_build_from_file` ("submits a new build from a local SRPM file") implies it, but the fetched docs do not state it verbatim. Escape hatch: a network trace of `copr-cli build <project> <SRPM>`, or reading the build handling under `cli/copr_cli/`.
- **Token expiration (Low confidence).** The Copr token expiration policy is not documented in the fetched pages (config examples carry an `# expiration date:` comment). Escape hatch: `copr-cli whoami` with an expired token, or the `/api` page on the Fedora Copr instance.
- **Repodata signing (Low confidence).** Forgejo RPM `repodata/` signing-key behavior is not documented on the RPM page. Escape hatch: inspect the served `.repo` file and `repodata/` on a live instance.
