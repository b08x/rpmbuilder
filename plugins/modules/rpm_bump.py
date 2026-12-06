#!/usr/bin/python
# -*- coding: utf-8 -*-
# Copyright: (c) 2026, Syncopated
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import annotations

DOCUMENTATION = r"""
---
module: rpm_bump
short_description: Bump Version, Release, and %changelog in an RPM spec file
description:
  - Updates C(Version:), resets C(Release:) to C(1%{?dist}), and prepends a
    C(%changelog) entry in C(packages/<package>/*.spec).
  - Replaces hyphens and spaces with dots in C(Version:) while preserving the
    raw upstream tag in C(%global tag) if present.
  - Uses C(python3-specfile) when available with a pure-Python regex fallback.
options:
  repo_dir:
    description: Path to the RPM packaging repository.
    type: path
    required: true
  package:
    description: Package directory name under C(packages/).
    type: str
    required: true
  version:
    description: New upstream version or tag string.
    type: str
    required: true
  packager:
    description:
      - Packager identity (C(Name <email>)) for C(%changelog).
      - Falls back to C(git config user.name) and C(git config user.email).
    type: str
    required: false
    default: ""
  force:
    description: Force update even when Version already matches.
    type: bool
    required: false
    default: false
author:
  - Syncopated (@syncopated)
"""

EXAMPLES = r"""
- name: Bump package version in spec file
  syncopated.rpmbuilder.rpm_bump:
    repo_dir: /workspace/repo
    package: ripgrep
    version: 14.1.1
    packager: "Builder <builder@example.com>"
"""

RETURN = r"""
changed:
  description: Whether the spec file was modified (or would be in check mode).
  type: bool
  returned: always
previous_version:
  description: Version string before bumping.
  type: str
  returned: always
new_version:
  description: Sanitized RPM Version string after bumping.
  type: str
  returned: always
spec_path:
  description: Absolute path to the updated spec file.
  type: str
  returned: always
diff:
  description: Before/after text mapping for diff output.
  type: dict
  returned: always
"""

import datetime as _dt
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from ansible.module_utils.basic import AnsibleModule

try:
    from ansible_collections.syncopated.rpmbuilder.plugins.module_utils import (
        spec as spec_utils,
    )
except ImportError:  # pragma: no cover - local pytest / direct execution
    from plugins.module_utils import spec as spec_utils


_VERSION_RE = re.compile(r"^Version:\s+(\S+)", re.M)
_RELEASE_RE = re.compile(r"^Release:\s+\S+", re.M)
_GLOBAL_TAG_RE = re.compile(r"^%global tag .*", re.M)


def sanitize_version(raw_version: str) -> str:
    """Replace hyphens and spaces with dots for RPM Version compatibility."""
    return re.sub(r"[- ]", ".", raw_version.strip())


def resolve_packager(repo_dir: Path, packager: str) -> str:
    """Return explicit packager or read git user.name and user.email."""
    if packager.strip():
        return packager.strip()
    name_proc = subprocess.run(
        ["git", "-C", str(repo_dir), "config", "user.name"],
        capture_output=True,
        text=True,
        check=False,
    )
    email_proc = subprocess.run(
        ["git", "-C", str(repo_dir), "config", "user.email"],
        capture_output=True,
        text=True,
        check=False,
    )
    name = name_proc.stdout.strip()
    email = email_proc.stdout.strip()
    if name and email:
        return f"{name} <{email}>"
    if name:
        return name
    raise ValueError(
        "packager is empty and git config user.name/user.email are not set"
    )


def _find_spec(repo_dir: Path, package: str) -> Path:
    pkg_dir = repo_dir / "packages" / package
    if not pkg_dir.is_dir():
        raise FileNotFoundError(f"Package directory not found: {pkg_dir}")
    specs = sorted(pkg_dir.glob("*.spec"))
    if not specs:
        raise FileNotFoundError(f"No .spec file found in {pkg_dir}")
    return specs[0]


def _extract_version(spec_path: Path, text: str) -> str:
    if spec_utils.HAS_SPECFILE:
        try:
            loaded = spec_utils.load_spec(spec_path)
            return str(getattr(loaded, "version", "") or loaded.expanded_version)
        except Exception:  # noqa: BLE001
            pass
    match = _VERSION_RE.search(text)
    return match.group(1) if match else ""


def _bump_with_specfile(
    spec_path: Path,
    raw_version: str,
    sanitized_version: str,
    packager_id: str,
) -> str | None:
    """Attempt bump using python3-specfile on a temporary copy; return text or None."""
    if not spec_utils.HAS_SPECFILE:
        return None
    with tempfile.TemporaryDirectory(prefix="rpm-bump-") as tmpdir:
        tmp_spec = Path(tmpdir) / spec_path.name
        shutil.copy2(spec_path, tmp_spec)
        text = tmp_spec.read_text(encoding="utf-8")
        if _GLOBAL_TAG_RE.search(text):
            text = _GLOBAL_TAG_RE.sub(f"%global tag    {raw_version}", text, count=1)
            tmp_spec.write_text(text, encoding="utf-8")
        try:
            loaded = spec_utils.load_spec(tmp_spec)
            loaded.version = sanitized_version
            loaded.release = "1%{?dist}"
            loaded.add_changelog_entry(
                f"- Update to {sanitized_version}",
                author=packager_id,
            )
            loaded.save()
            return tmp_spec.read_text(encoding="utf-8")
        except Exception:  # noqa: BLE001
            return None


def bump_spec_text(
    text: str,
    raw_version: str,
    sanitized_version: str,
    packager_id: str,
    today: str | None = None,
) -> str:
    """Pure-Python fallback for bumping Version, Release, %global tag, and %changelog."""
    updated = text
    if _GLOBAL_TAG_RE.search(updated):
        updated = _GLOBAL_TAG_RE.sub(f"%global tag    {raw_version}", updated, count=1)
    updated = _VERSION_RE.sub(f"Version:        {sanitized_version}", updated, count=1)
    updated = _RELEASE_RE.sub("Release:        1%{?dist}", updated, count=1)
    date_str = today or _dt.datetime.now(_dt.timezone.utc).strftime("%a %b %d %Y")
    entry = f"* {date_str} {packager_id} - {sanitized_version}-1\n- Update to {sanitized_version}\n"
    if "%changelog\n" in updated:
        updated = updated.replace("%changelog\n", f"%changelog\n{entry}\n", 1)
    else:
        updated = f"{updated.rstrip()}\n\n%changelog\n{entry}"
    return updated


def run_module(module: AnsibleModule) -> dict[str, Any]:
    repo_dir = Path(module.params["repo_dir"]).resolve()
    package = module.params["package"]
    raw_version = module.params["version"]
    packager = module.params["packager"]
    force = module.params["force"]

    spec_path = _find_spec(repo_dir, package)
    before = spec_path.read_text(encoding="utf-8")
    previous_version = _extract_version(spec_path, before)
    sanitized_version = sanitize_version(raw_version)

    if previous_version == sanitized_version and not force:
        return {
            "changed": False,
            "previous_version": previous_version,
            "new_version": sanitized_version,
            "spec_path": str(spec_path),
            "diff": {"before": before, "after": before},
        }

    packager_id = resolve_packager(repo_dir, packager)
    after = _bump_with_specfile(spec_path, raw_version, sanitized_version, packager_id)
    if after is None:
        after = bump_spec_text(before, raw_version, sanitized_version, packager_id)

    changed = before != after
    if changed and not module.check_mode:
        spec_path.write_text(after, encoding="utf-8")

    return {
        "changed": changed,
        "previous_version": previous_version,
        "new_version": sanitized_version,
        "spec_path": str(spec_path),
        "diff": {"before": before, "after": after},
    }


def main() -> None:
    module = AnsibleModule(
        argument_spec={
            "repo_dir": {"type": "path", "required": True},
            "package": {"type": "str", "required": True},
            "version": {"type": "str", "required": True},
            "packager": {"type": "str", "required": False, "default": ""},
            "force": {"type": "bool", "required": False, "default": False},
        },
        supports_check_mode=True,
    )
    try:
        result = run_module(module)
    except Exception as exc:  # noqa: BLE001
        module.fail_json(msg=str(exc))
        return
    module.exit_json(**result)


if __name__ == "__main__":
    main()
