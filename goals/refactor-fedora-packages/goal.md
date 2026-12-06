# Goal: Refactor `syncopated.rpmbuilder` Collection to Mirror `fedora-packages`

Refactor `ansibles/rpmbuilder` into a repo-agnostic Ansible Collection (`syncopated.rpmbuilder`) that mirrors the package-lifecycle capabilities of `fedora-packages` using pure Ansible YAML roles (`tooling`, `scaffold`, `validate`, `vendor`, `copr`), custom Python Ansible modules (including `copr.v3` API integration), and a Fedora Rawhide Execution Environment v3. Legacy host-centric roles (`roles/builder`, `roles/packages`), `scripts/`, and `results/` are removed, while `goals/copr-plugin-modules/` is preserved as historical record.

## Specifications

- **Facts:** [facts.md](./facts.md) (with metadata in [facts.meta.json](./facts.meta.json)) — the accepted, testable outcomes of this goal.
- **Plan:** [plan.md](./plan.md) — the approved, ordered execution plan and verification gates.

## Done Condition

This goal is complete when:
1. `galaxy.yml` (`syncopated.rpmbuilder`), `meta/runtime.yml`, `execution-environment.yml` (EE v3), and `ansible-navigator.yml` build cleanly (`ansible-galaxy collection build --force` and `ansible-builder build`).
2. All five roles (`tooling`, `scaffold`, `validate`, `vendor`, `copr`) and their custom Python modules (`plugins/modules/`, `plugins/module_utils/`) are implemented without shell scripts, operate repo-agnostically on `rpmbuilder_repo_dir` with parameterized defaults, and include `tasks/assert.yml` pre-flight checks.
3. Legacy `roles/builder`, `roles/packages`, `scripts/`, and `results/` are removed, and `README.md` / `AGENTS.md` are cleanly updated for `syncopated.rpmbuilder`.
4. All roles and playbooks satisfy Sandi Metz modularity budgets and pass `ansible-lint`, `ansible-playbook --syntax-check`, `ansible-test sanity`, and `pytest` unit tests.
