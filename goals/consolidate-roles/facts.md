# Facts

- The roles/setup_server directory is renamed to roles/build_host.
- All setup_server_* variables are renamed to build_host_* across defaults/main.yml, vars/*.yml, tasks/*.yml, and playbook vars in rpmbuild.yml and playbooks/setup_builder.yml.
- The Ansible tag 'setup_server' is renamed to 'build_host' in all task files and playbook role references.
- The roles/rpm_pipeline directory is removed; its tasks/ (sources.yml, spec_workspace.yml, build.yml, publish.yml, main.yml), templates/ (artifacts.yml.j2), defaults/, meta/, and README.md are merged into roles/packages/.
- The root-level tasks/trackboi.yml is moved to roles/packages/defaults/trackboi.yml, and all references to it are updated.
- The root-level files/src/trackboi/ directory (reference git clone) is removed from the repository.
- The merged roles/packages/tasks/main.yml imports both the former packages tasks (build_env.yml, sync_files.yml) and the former rpm_pipeline tasks (sources.yml, spec_workspace.yml, build.yml, publish.yml) with appropriate when-conditions and tags.
- rpmbuild.yml and playbooks/setup_builder.yml reference 'role: build_host' and 'role: packages' instead of 'setup_server' and 'packages'/'rpm_pipeline'.
- playbooks/trackboi.yml references 'role: packages' instead of 'role: rpm_pipeline'.
- AGENTS.md and README.md are updated to reflect the new role names (build_host, packages) and directory structure.
- ansible-playbook --syntax-check passes on rpmbuild.yml, playbooks/setup_builder.yml, and playbooks/trackboi.yml after the refactor.
- ansible-lint passes without errors on roles/build_host and roles/packages.
- No references to 'setup_server', 'rpm_pipeline', 'tasks/trackboi.yml', or 'files/src/trackboi' remain in any .yml, .yaml, .j2, .cfg, or .md file outside goals/ historical docs.
