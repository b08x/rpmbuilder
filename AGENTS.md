# Agent Guide: RPMBuild & Packaging Automation Repository

## Overview
This repository is an Ansible-based automation system for setting up RPM development workstations and building RPM packages across multiple distributions (Fedora, AlmaLinux, Rocky Linux). The project provides a complete toolchain for RPM packaging with isolated mock chroots, workflow automation, and deployment capabilities.

## Quickstart for Agents

### 1. Initial Setup
```bash
# Provision build environment (choose one)
ansible-playbook rpmbuild.yml --limit gir --ask-become-pass
ansible-playbook rpmbuild.yml --limit tinybot --ask-become-pass
ansible-playbook rpmbuild.yml --limit localhost --ask-become-pass

# Ensure mock group membership (logout/login or run)
newgrp mock
```

### 2. Verify Environment
```bash
# Check if mock is available
if ! command -v mock >/dev/null 2>&1; then
    ansible-playbook rpmbuild.yml --syntax-check
fi
```

### 3. Build Packages
```bash
# Build from spec file
./scripts/mock-build.sh /path/to/package.spec

# Rebuild existing SRPM
./scripts/mock-build.sh mypackage-1.0-1.el10.src.rpm

# Initialize a chroot without building
./scripts/mock-build.sh -r fedora-43-x86_64 --init

# Enter interactive shell in chroot
./scripts/mock-build.sh -r fedora-43-x86_64 --shell
```

### 4. Clean Cache
```bash
# Clean all caches
./scripts/clean-cache.sh --all

# Clean specific target
./scripts/clean-cache.sh -r fedora-43-x86_64

# Clean local rpmbuild workspace
./scripts/clean-cache.sh --rpmbuild
```

## Architecture and Structure

### Project Layout
```
├── rpmbuild.yml              # Root entrypoint playbook
├── ansible.cfg               # Ansible configuration
├── inventory/                # Host inventory and group variables
│   ├── hosts.yml             # Target builders (gir, tinybot, localhost)
│   └── group_vars/all.yml    # User identity and mock cache configs
├── playbooks/                # High-level playbooks
│   └── setup_builder.yml     # Calls build_host and packages roles
├── roles/                    # Ansible roles
│   ├── build_host/         # System-level prerequisites
│   │   ├── tasks/           # install.yml, user.yml, mock.yml
│   │   └── templates/       # Mock configuration templates
│   └── packages/            # User rpmbuild environment + RPM build pipeline
│       ├── tasks/           # build_env.yml, sync_files.yml, sources.yml, spec_workspace.yml, build.yml, publish.yml
│       └── templates/       # .rpmmacros, artifacts.yml.j2
├── scripts/                  # Workflow automation
│   ├── mock-build.sh        # RPM building automation
│   └── clean-cache.sh       # Cache cleanup utility
├── goals/                    # Tracked objectives
│   ├── copr-plugin-modules/  # Future Copr integration goal
│   └── refactor-rpm-roles/   # Role split objective
└── roles/packages/files/     # Managed package specs and sources
```

### Key Components

#### 1. `build_host` Role
- **Purpose**: System-level prerequisites (packages, user, mock config)
- **Main Tasks**:
  - `install.yml`: Install RPM development packages
  - `user.yml`: Create and configure user with mock group
  - `mock.yml`: Deploy custom mock configurations and templates
- **Distribution-specific**: Vars/ directories for Fedora, Rocky, AlmaLinux
- **Mock Configuration**: Custom templates in `templates/etc/mock/` and `files/etc/mock/templates/`

#### 2. `packages` Role  
- **Purpose**: User rpmbuild environment setup, file synchronization, and RPM build pipeline
- **Main Tasks**:
  - `build_env.yml`: Create rpmbuild directories and deploy .rpmmacros
  - `sync_files.yml`: Sync .spec files and sources from VCS to target directories
  - `sources.yml`: Pipeline sources stage — upstream checkout + payload bundle
  - `spec_workspace.yml`: Pipeline spec stage — sync package files to builder
  - `build.yml`: Pipeline build stage — mock clean-chroot builds
  - `publish.yml`: Pipeline publish stage — COPR SRPM submission (opt-in)

#### 3. Core Scripts

##### `mock-build.sh`
- **Purpose**: Build RPMs inside isolated mock chroots
- **Key Features**:
  - Auto-detects host distribution for default target
  - Supports multiple operations: build, rebuild, init, shell
  - Manages temporary SRPM builds (creates, rebuilds, cleans up)
  - Handles multiple package formats (.spec and .src.rpm)
  - Supports custom sources directories and result directories

##### `clean-cache.sh`
- **Purpose**: Clean mock caches and build environments
- **Key Features**:
  - Multiple scrub types: cache, chroot, root-cache, yum/dnf-cache, ccache
  - Target-specific or global cleaning
  - Cleans local ~/rpmbuild/BUILD and ~/rpmbuild/BUILDROOT directories
  - Safe operation with proper error handling

#### 4. Mock Configuration
- **Targets**: `fedora-43-x86_64`, `fedora-43-aarch64`, `rocky-10-x86_64`, `rocky+epel-10-x86_64`, `almalinux-10-x86_64`, `almalinux+epel-10-x86_64`
- **Template System**: Jinja2 templates for distribution-specific configurations
- **Custom Templates**: Located in `roles/build_host/templates/etc/mock/`

## Build/Test/Lint Commands

### Quality Checks
```bash
# Syntax check Ansible playbooks
ansible-playbook rpmbuild.yml --syntax-check

# Run ansible-lint
ansible-lint

# Run pre-commit hooks (for staged files)
pre-commit run

# Run all pre-commit hooks
pre-commit run --all-files
```

### Testing
- The repository includes goals with facts and verification commands
- `ansible-lint` is used for quality validation
- Each goal has a Done Condition with verification commands

### Dependencies
```bash
# Install Python dependencies
pip install -r requirements.txt

# Install pre-commit hooks
pre-commit install
```

## Code Patterns and Conventions

### Ansible Patterns
1. **Role Organization**: Clear separation between `build_host` (system) and `packages` (user environment) roles
2. **Conditional Imports**: Tasks are imported conditionally based on variables (e.g., `when: packages_create_directories | default(true) | bool`)
3. **Variable System**: Use of underscores and double underscore patterns for variable grouping
4. **Tags**: Consistent tagging across tasks for selective execution (e.g., `["build-host", "mock-setup", "mock-config"]`)
5. **Template Usage**: Jinja2 templates for Mock configuration with proper variable substitution

### Bash Script Patterns
1. **Error Handling**: `set -euo pipefail` for robust error handling
2. **ANSI Colors**: Standardized color codes for log levels (blue=info, green=success, yellow=warn, red=error)
3. **Functions**: Modular functions with clear purposes and logging
4. **Option Parsing**: Comprehensive case statement for option handling
5. **Path Resolution**: Robust path detection and resolution logic (e.g., finding SOURCES directory)

### File Management
1. **Directory Structure**: Strict hierarchy under `~/rpmbuild/` with BUILD, RPMS, SOURCES, SPECS, SRPMS
2. **Permission Management**: Consistent ownership and permissions (755 for directories, 644 for files)
3. **Backup Strategy**: Ansible templates use `backup: true` for configuration management

## Testing Approach

### Goal-Based Testing
The repository uses a goal-based tracking system:
- Each goal has `goal.md`, `facts.md`, and `plan.md` files
- Done Conditions specify completion criteria
- Verification commands are included in plan files

### Quality Gates
1. **ansible-lint**: All playbooks must pass ansible-lint validation
2. **Syntax Checking**: Ansible playbooks use `--syntax-check`
3. **Pre-commit**: Runs prettier, ansible-lint hooks

## Important Gotchas and Non-Obvious Patterns

### Critical Gotchas

1. **Mock Group Membership**: 
   - Users must be in the `mock` group to run mock builds
   - Must run `newgrp mock` or re-login after adding user
   - This is checked during mock-build.sh execution

2. **Privilege Escalation**: 
   - Ansible playbooks require `--ask-become-pass` for sudo
   - Local runs may need elevated privileges for system configuration

3. **Distribution Detection**: 
   - `mock-build.sh` auto-detects distribution for default target
   - Detection relies on `/etc/os-release` parsing
   - Falls back to `fedora-43-x86_64` if detection fails

4. **SRPM Management**: 
   - `mock-build.sh` creates temporary directories for SRPM builds
   - These are cleaned up automatically after binary RPM build
   - Failure during build leaves temporary directories behind

5. **Mock Configuration Dependencies**: 
   - Mock configurations depend on templates in both `templates/etc/mock/` and `files/etc/mock/templates/`
   - Must ensure both are properly deployed during setup

### Non-Obvious Behaviors

1. **Variable Naming**: Uses double underscore patterns (e.g., `packages__build_host`) for variable grouping
2. **Task Ordering**: Uses conditional imports based on playbook variables
3. **Template Inheritance**: Mock templates use `include()` statements for modular configuration
4. **Error Recovery**: `clean-cache.sh` provides multiple cleanup options for different failure scenarios
5. **Cross-platform Targets**: Same playbook targets different architectures (x86_64, aarch64) and distributions

## Project-Specific Context

### RPM Development Environment
- **Target Distributions**: Fedora 43+, Rocky Linux 10, AlmaLinux 8-10
- **Architecture Support**: x86_64 and aarch64
- **Mock Features**: Network isolation, bootstrap support, caching
- **User Environment**: Non-root user with mock group permissions

### Build Workflow
1. **Provision**: Ansible playbook sets up system and user environment
2. **Initialize**: Mock chroot creation and configuration
3. **Build**: SRPM and binary RPM building in isolated chroots
4. **Deploy**: Optional Copr/Forgejo integration (planned in goals)
5. **Maintain**: Cache management and cleanup scripts

### Future Plans
- **Copr Integration**: Plugin modules for Copr project submission
- **Forgejo Publishing**: Direct upload to Forgejo package registry
- **Goal Completion**: Currently working on `refactor-rpm-roles` and `copr-plugin-modules`

## Common Development Workflows

### Setting Up a New Distribution
1. Add distribution-specific variables in `roles/build_host/vars/`
2. Create mock template configuration in `templates/etc/mock/`
3. Add mock chroot template in `files/etc/mock/templates/`
4. Update variable defaults to include new configuration

### Adding a New Package
1. Add spec file in `roles/packages/files/<package>/`
2. Place source tarballs in corresponding `sources/` directory
3. Ensure proper file permissions and ownership
4. Test with `mock-build.sh`

### Debugging Mock Builds
1. Use `--shell` option in `mock-build.sh` for interactive debugging
2. Check `/var/cache/mock/` for detailed logs
3. Use `clean-cache.sh` to reset contaminated environments
4. Verify mock group membership with `id -nG | grep mock`

## Verification Commands

### Environment Verification
```bash
# Check mock availability
command -v mock && echo "mock is available"

# Check mock group membership
id -nG | grep -qw "mock" && echo "User is in mock group"

# Verify Ansible installation
ansible --version
```

### Playbook Verification
```bash
# Dry-run playbook
ansible-playbook rpmbuild.yml --limit localhost --check

# Syntax check
ansible-playbook rpmbuild.yml --syntax-check

# List available tags
ansible-playbook rpmbuild.yml --list-tags
```

## Next Steps for Agents

1. **Provision Environment**: Run the appropriate ansible-playbook command
2. **Join Mock Group**: Ensure user is in the mock group
3. **Explore Specs**: Check `roles/packages/files/` for example packages
4. **Test Scripts**: Run `./scripts/mock-build.sh --help` to understand options
5. **Review Goals**: Study active goals in `goals/` directory for current priorities

## Resources

- **Context7 Documentation**: Available for detailed Copr and Forgejo integration
- **GitHub Issues**: Review for known limitations and issues
- **Contribution Guidelines**: Check for any contribution guidelines or coding standards

## Troubleshooting

### Common Issues

1. **Mock Not Found**: Run `ansible-playbook rpmbuild.yml` to provision environment
2. **Permission Denied**: Ensure user is in mock group and has proper directory permissions
3. **Configuration Errors**: Check mock configuration files in `/etc/mock/`
4. **Build Failures**: Use `--shell` option for debugging
5. **Cache Issues**: Use `clean-cache.sh` to reset corrupted environments

### Diagnostic Commands
```bash
# Check mock configuration
mock --show-config

# List available chroots
mock --list-targets

# Check disk space
df -h /var/cache/mock

# Check system resources
free -h && df -h
```

## Final Notes

This repository provides a production-ready RPM build environment with Ansible automation. The key to success is understanding the separation between system setup (`build_host` role) and user environment (`packages` role), along with proper use of the mock build scripts. Always test builds in isolated environments and clean up properly after failures.