# Execution Plan

## Solution Approach
Consolidate three roles plus root-level dirs into two roles. Rename `setup_server` → `build_host` (directory + all variable/tag references). Merge `rpm_pipeline` into `packages` (tasks, templates, defaults, meta), move root `tasks/trackboi.yml` into `roles/packages/defaults/trackboi.yml`, remove root `files/src/trackboi/`, and update all playbooks and docs.

## Ordered Steps

### Part A — Rename setup_server → build_host

1. **Rename the role directory:**
   `git mv roles/setup_server roles/build_host`

2. **Rename variables in `roles/build_host/defaults/main.yml`:**
   `setup_server_user` → `build_host_user`, `setup_server_install_packages` → `build_host_install_packages`, `setup_server_setup_user` → `build_host_setup_user`, `setup_server_setup_mock` → `build_host_setup_mock`

3. **Rename variables in `roles/build_host/tasks/main.yml`:**
   Update all `when:` conditions and tags from `setup_server_*` → `build_host_*`, tags `setup-server` → `build-host`

4. **Rename variables in `roles/build_host/tasks/user.yml`:**
   `setup_server_user.name` → `build_host_user.name`, `setup_server_user.groups` → `build_host_user.groups`, tags `setup-server` → `build-host`

5. **Update `roles/build_host/tasks/install.yml`:**
   `packages.setup_server` → `packages.build_host` (the vars/*.yml key), tags `setup-server` → `build-host`

6. **Update `roles/build_host/vars/{Fedora,AlmaLinux,Rocky}.yml`:**
   Rename `packages.setup_server` key → `packages.build_host` (keep `packages__setup_server` list name or rename to `packages__build_host` for consistency — recommend renaming to `packages__build_host`)

7. **Update `roles/build_host/tests/test.yml`:**
   `role: setup_server` → `role: build_host`

8. **Update `roles/build_host/README.md`:**
   All `setup_server_*` → `build_host_*`

9. **Update playbooks `rpmbuild.yml` and `playbooks/setup_builder.yml`:**
   - `setup_server_user` → `build_host_user`
   - `setup_server_install_packages` → `build_host_install_packages`
   - `setup_server_setup_user` → `build_host_setup_user`
   - `setup_server_setup_mock` → `build_host_setup_mock`
   - `role: setup_server` → `role: build_host`
   - `tags: ["setup_server"]` → `tags: ["build_host"]`

10. **Update `roles/packages/defaults/main.yml`:**
    `setup_server_user.name` → `build_host_user.name` in the `packages_user` default expression

### Part B — Merge rpm_pipeline into packages

11. **Move rpm_pipeline task files into packages:**
    `git mv roles/rpm_pipeline/tasks/{sources,spec_workspace,build,publish}.yml roles/packages/tasks/`
    Update `roles/rpm_pipeline/tasks/main.yml` content into `roles/packages/tasks/main.yml` as additional import_tasks entries (with when-conditions for stage gating). Remove the old `roles/rpm_pipeline/tasks/main.yml`.

12. **Move rpm_pipeline template:**
    `git mv roles/rpm_pipeline/templates/artifacts.yml.j2 roles/packages/templates/`

13. **Merge defaults:**
    Append all `rpm_pipeline__*` defaults from `roles/rpm_pipeline/defaults/main.yml` into `roles/packages/defaults/main.yml`. Keep the `rpm_pipeline__*` variable names as-is (they are a distinct family; renaming them is out of scope for this consolidation — they live inside the merged role now).

14. **Move meta:**
    Merge `roles/rpm_pipeline/meta/main.yml` dependencies into `roles/packages/meta/main.yml`.

15. **Update `roles/packages/tasks/main.yml`:**
    Rewrite to import both the original packages tasks (build_env.yml, sync_files.yml) and the pipeline tasks (sources.yml, spec_workspace.yml, build.yml, publish.yml) with proper when-conditions and tags. Tags: keep `["packages", ...]` family; the `rpm_pipeline` tag is dropped.

16. **Update internal references in moved pipeline task files:**
    `roles/packages/tasks/{sources,spec_workspace,build,publish}.yml` — update comments referencing `roles/rpm_pipeline/` → `roles/packages/`, and `setup_server` → `build_host` where mentioned.

17. **Remove `roles/rpm_pipeline/` directory:**
    After all files are moved/merged.

### Part C — Root-level files

18. **Move root `tasks/trackboi.yml`:**
    `git mv tasks/trackboi.yml roles/packages/defaults/trackboi.yml`
    Update references in `roles/packages/defaults/main.yml` comments (was referencing `tasks/trackboi.yml`).
    Remove the now-empty root `tasks/` directory.

19. **Remove root `files/src/trackboi/`:**
    `git rm -r files/src/trackboi/`
    Remove the now-empty root `files/` directory if empty.

### Part D — Playbooks and docs

20. **Update `playbooks/trackboi.yml`:**
    `role: rpm_pipeline` → `role: packages`, tags `["packages", "trackboi"]` stays. Update comments referencing `roles/rpm_pipeline/` → `roles/packages/`.

21. **Update `AGENTS.md`:**
    All `setup_server` → `build_host`, `rpm_pipeline` → `packages`, directory tree diagram updated.

22. **Update `README.md`:**
    Same renames as AGENTS.md.

## Verification

- `ansible-playbook rpmbuild.yml --syntax-check`
- `ansible-playbook playbooks/setup_builder.yml --syntax-check`
- `ansible-playbook playbooks/trackboi.yml --syntax-check`
- `ansible-lint roles/build_host roles/packages`
- `grep -rn 'setup_server\|rpm_pipeline\|tasks/trackboi\.yml\|files/src/trackboi' --include='*.yml' --include='*.yaml' --include='*.j2' --include='*.cfg' --include='*.md' . | grep -v goals/` returns no results
- `ls roles/` shows only `build_host` and `packages`

## Risks and Unknowns

- **Variable family `rpm_pipeline__*`:** Kept as-is inside the merged role. Renaming to `packages__*` would be a larger change and risks breaking the trackboi playbook's `-e` overrides. Documented as a future cleanup.
- **`packages.setup_server` → `packages.build_host` key in vars/*.yml:** The `packages` dict in vars files uses `setup_server` as a key consumed by `install.yml`. Must rename consistently or install.yml breaks.
- **Root `tasks/` and `files/` dirs may become empty** — remove them to keep the repo root clean.
- **Empty root `templates/` and `vars/`** — leave as-is (they were already empty before this refactor).
