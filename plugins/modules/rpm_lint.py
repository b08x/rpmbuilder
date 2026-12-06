#!/usr/bin/python
# -*- coding: utf-8 -*-
# Copyright: (c) 2026, Syncopated
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import annotations

DOCUMENTATION = r"""
---
module: rpm_lint
short_description: Run rpmlint per spec file without macro cross-leak
version_added: "1.0.0"
description:
  - Runs C(rpmlint) individually on each RPM spec file in a package repository.
  - Filters expected C(invalid-url) warnings for local vendor tarballs when enabled.
  - Re-derives pass/fail status from C(E:) error lines so filtered warnings do not mask errors.
options:
  repo_dir:
    description:
      - Path to the target RPM packaging repository.
    type: path
    required: true
  packages:
    description:
      - Optional list of package names to lint. When empty, all specs under C(packages/*/*.spec) are linted.
    type: list
    elements: str
    default: []
  ignore_vendor_url:
    description:
      - Filter C(invalid-url) warnings for local C(*vendor.tar*) sources from output.
    type: bool
    default: true
author:
  - Syncopated (@syncopated)
"""

EXAMPLES = r"""
- name: Lint all package specs in repository
  syncopated.rpmbuilder.rpm_lint:
    repo_dir: /workspace/repo

- name: Lint specific packages
  syncopated.rpmbuilder.rpm_lint:
    repo_dir: /workspace/repo
    packages:
      - my-tool
      - other-tool
"""

RETURN = r"""
changed:
  description: Always false since linting is read-only.
  returned: always
  type: bool
  sample: false
results:
  description: Per-spec rpmlint results.
  returned: always
  type: list
  elements: dict
  sample:
    - package: my-tool
      spec: /workspace/repo/packages/my-tool/my-tool.spec
      passed: true
      errors: []
      warnings: []
      output: "1 packages and 0 specfiles checked; 0 errors, 0 warnings."
failed_packages:
  description: List of package names that failed rpmlint or lacked a spec file.
  returned: always
  type: list
  elements: str
  sample: []
"""

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from ansible.module_utils.basic import AnsibleModule

VENDOR_URL_RE = re.compile(r"invalid-url Source[0-9]*: .*vendor\.tar")


def _discover_specs(repo_path: Path, packages: list[str]) -> tuple[list[tuple[str, Path]], list[str]]:
    """Return ([(package, spec_path)], missing_packages)."""
    packages_root = repo_path / "packages"
    specs: list[tuple[str, Path]] = []
    missing: list[str] = []

    if packages:
        for name in packages:
            pkg_dir = packages_root / name
            found = sorted(pkg_dir.glob("*.spec")) if pkg_dir.is_dir() else []
            if not found:
                missing.append(name)
                continue
            for spec in found:
                specs.append((name, spec))
        return specs, missing

    if packages_root.is_dir():
        for spec in sorted(packages_root.glob("*/*.spec")):
            specs.append((spec.parent.name, spec))
    return specs, missing


def _lint_single_spec(
    rpmlint_bin: str,
    package: str,
    spec_path: Path,
    ignore_vendor_url: bool,
) -> dict[str, Any]:
    """Invoke rpmlint on a single spec file and classify output."""
    proc = subprocess.run(
        [rpmlint_bin, str(spec_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    raw_lines = proc.stdout.splitlines()
    errors = [line for line in raw_lines if "E: " in line]

    filtered_lines = (
        [line for line in raw_lines if not VENDOR_URL_RE.search(line)]
        if ignore_vendor_url
        else raw_lines
    )
    warnings = [line for line in filtered_lines if "W: " in line]

    return {
        "package": package,
        "spec": str(spec_path),
        "passed": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "output": "\n".join(filtered_lines),
    }


def run_module() -> None:
    module_args = {
        "repo_dir": {"type": "path", "required": True},
        "packages": {"type": "list", "elements": "str", "default": []},
        "ignore_vendor_url": {"type": "bool", "default": True},
    }
    module = AnsibleModule(argument_spec=module_args, supports_check_mode=True)

    repo_path = Path(module.params["repo_dir"])
    if not repo_path.is_dir():
        module.fail_json(msg=f"repo_dir does not exist or is not a directory: {repo_path}")

    rpmlint_bin = shutil.which("rpmlint")
    if not rpmlint_bin:
        module.fail_json(msg="'rpmlint' binary was not found in PATH.")

    packages = [p for p in module.params["packages"] if p]
    ignore_vendor_url = bool(module.params["ignore_vendor_url"])

    specs, missing = _discover_specs(repo_path, packages)
    results: list[dict[str, Any]] = []
    failed_packages: list[str] = []

    for name in missing:
        results.append(
            {
                "package": name,
                "spec": "",
                "passed": False,
                "errors": [f"FAIL: no spec for {name}"],
                "warnings": [],
                "output": f"FAIL: no spec for {name}",
            }
        )
        failed_packages.append(name)

    for package, spec_path in specs:
        res = _lint_single_spec(rpmlint_bin, package, spec_path, ignore_vendor_url)
        results.append(res)
        if not res["passed"] and package not in failed_packages:
            failed_packages.append(package)

    if failed_packages:
        module.fail_json(
            msg=f"rpmlint failed for packages: {', '.join(failed_packages)}",
            changed=False,
            results=results,
            failed_packages=failed_packages,
        )

    module.exit_json(
        changed=False,
        results=results,
        failed_packages=failed_packages,
    )


def main() -> None:
    run_module()


if __name__ == "__main__":
    main()
