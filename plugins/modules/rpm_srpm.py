#!/usr/bin/python
# -*- coding: utf-8 -*-
# Copyright: (c) 2026, Syncopated
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import annotations

DOCUMENTATION = r"""
---
module: rpm_srpm
short_description: Build SRPMs via .copr/Makefile srpm contract
version_added: "1.0.0"
description:
  - Invokes C(make -f .copr/Makefile srpm) for specified or git-discovered packages into C(outdir).
  - Supports check mode by reporting planned SRPM builds without executing C(make).
options:
  repo_dir:
    description:
      - Path to the target RPM packaging repository.
    type: path
    required: true
  packages:
    description:
      - Optional list of package names to build. When empty, all git-tracked packages are discovered.
    type: list
    elements: str
    default: []
  outdir:
    description:
      - Output directory where built C(.src.rpm) artifacts are written.
    type: path
    default: /tmp/srpm
  makefile:
    description:
      - Path to the COPR Makefile relative to C(repo_dir) (or absolute).
    type: str
    default: .copr/Makefile
author:
  - Syncopated (@syncopated)
"""

EXAMPLES = r"""
- name: Build SRPMs for all packages
  syncopated.rpmbuilder.rpm_srpm:
    repo_dir: /workspace/repo
    outdir: /tmp/srpm

- name: Build SRPM for a single package
  syncopated.rpmbuilder.rpm_srpm:
    repo_dir: /workspace/repo
    packages:
      - my-tool
    outdir: /tmp/srpm
"""

RETURN = r"""
changed:
  description: Whether any SRPMs were built (or would be built in check mode).
  returned: always
  type: bool
  sample: true
srpms:
  description: List of built or planned SRPM records.
  returned: always
  type: list
  elements: dict
  sample:
    - package: my-tool
      spec: /workspace/repo/packages/my-tool/my-tool.spec
      srpm_path: /tmp/srpm/my-tool-1.0.0-1.fc43.src.rpm
"""

import shutil
import subprocess
from pathlib import Path
from typing import Any

from ansible.module_utils.basic import AnsibleModule

try:
    from ansible_collections.syncopated.rpmbuilder.plugins.module_utils.repo import (
        discover_package_dirs,
    )
except ImportError:  # pragma: no cover - local dev / direct PYTHONPATH fallback
    from plugins.module_utils.repo import discover_package_dirs


def _resolve_targets(repo_path: Path, packages: list[str]) -> list[tuple[str, Path]]:
    """Return [(package_name, spec_path)] for requested or discovered packages."""
    targets: list[tuple[str, Path]] = []
    if packages:
        for pkg in packages:
            pkg_dir = repo_path / "packages" / pkg
            specs = sorted(pkg_dir.glob("*.spec")) if pkg_dir.is_dir() else []
            if len(specs) != 1:
                raise RuntimeError(f"Expected exactly one .spec file in {pkg_dir}, found {len(specs)}")
            targets.append((pkg, specs[0]))
        return targets

    for pkg_dir in discover_package_dirs(repo_path):
        specs = sorted(pkg_dir.glob("*.spec"))
        if specs:
            targets.append((pkg_dir.name, specs[0]))
    return targets


def _find_built_srpm(outdir_path: Path, package: str, before: set[Path]) -> str:
    after = set(outdir_path.glob("*.src.rpm"))
    new_files = sorted(after - before)
    for candidate in new_files:
        if candidate.name.startswith(f"{package}-"):
            return str(candidate)
    if new_files:
        return str(new_files[0])
    matching = sorted(outdir_path.glob(f"{package}-*.src.rpm"))
    return str(matching[-1]) if matching else ""


def run_module() -> None:
    module_args = {
        "repo_dir": {"type": "path", "required": True},
        "packages": {"type": "list", "elements": "str", "default": []},
        "outdir": {"type": "path", "default": "/tmp/srpm"},
        "makefile": {"type": "str", "default": ".copr/Makefile"},
    }
    module = AnsibleModule(argument_spec=module_args, supports_check_mode=True)

    repo_path = Path(module.params["repo_dir"])
    if not repo_path.is_dir():
        module.fail_json(msg=f"repo_dir does not exist or is not a directory: {repo_path}")

    makefile_param = Path(module.params["makefile"])
    makefile_path = makefile_param if makefile_param.is_absolute() else repo_path / makefile_param
    if not makefile_path.is_file():
        module.fail_json(msg=f"Makefile not found: {makefile_path}")

    packages = [p for p in module.params["packages"] if p]
    outdir_path = Path(module.params["outdir"])

    try:
        targets = _resolve_targets(repo_path, packages)
    except RuntimeError as exc:
        module.fail_json(msg=str(exc))
        return

    if module.check_mode:
        planned = [
            {
                "package": pkg,
                "spec": str(spec),
                "srpm_path": str(outdir_path / f"{pkg}-*.src.rpm"),
                "planned": True,
            }
            for pkg, spec in targets
        ]
        module.exit_json(changed=bool(planned), srpms=planned)
        return

    make_bin = shutil.which("make")
    if not make_bin:
        module.fail_json(msg="'make' binary was not found in PATH.")

    outdir_path.mkdir(parents=True, exist_ok=True)
    srpms: list[dict[str, Any]] = []

    for pkg, spec in targets:
        before = set(outdir_path.glob("*.src.rpm"))
        cmd = [
            make_bin,
            "-f",
            str(makefile_path),
            "srpm",
            f"specfile={spec}",
            f"outdir={outdir_path}",
        ]
        proc = subprocess.run(
            cmd,
            cwd=str(repo_path),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            module.fail_json(
                msg=f"SRPM build failed for {pkg}: {proc.stderr.strip() or proc.stdout.strip()}",
                stdout=proc.stdout,
                stderr=proc.stderr,
                srpms=srpms,
            )
        srpms.append(
            {
                "package": pkg,
                "spec": str(spec),
                "srpm_path": _find_built_srpm(outdir_path, pkg, before),
            }
        )

    module.exit_json(changed=bool(srpms), srpms=srpms)


def main() -> None:
    run_module()


if __name__ == "__main__":
    main()
