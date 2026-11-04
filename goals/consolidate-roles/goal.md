# Goal: Consolidate roles — setup_server→build_host, merge rpm_pipeline+packages+root into packages

Rename the `setup_server` role to `build_host` and merge `rpm_pipeline`, the existing `packages` role, root-level `tasks/`, and root-level `files/` into a single `packages` role. The result is two clean roles: `build_host` (system prerequisites) and `packages` (RPM build environment + pipeline + spec/source files).

## Specifications
- **Facts:** See [facts.md](./facts.md) for the 13 accepted facts.
- **Plan:** See [plan.md](./plan.md) for the ordered execution steps.

## Done Condition
This goal is complete when:
1. `roles/` contains only `build_host/` and `packages/`.
2. All `setup_server_*` variables and tags are renamed to `build_host_*` across the codebase.
3. All `rpm_pipeline` tasks, templates, defaults, and meta are merged into `roles/packages/`.
4. Root `tasks/trackboi.yml` lives at `roles/packages/defaults/trackboi.yml`; root `files/src/trackboi/` is removed.
5. `rpmbuild.yml`, `playbooks/setup_builder.yml`, and `playbooks/trackboi.yml` pass `ansible-playbook --syntax-check`.
6. `ansible-lint` passes on both roles.
7. No stale references to `setup_server`, `rpm_pipeline`, `tasks/trackboi.yml`, or `files/src/trackboi` remain outside `goals/` historical docs.
