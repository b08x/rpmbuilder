#!/usr/bin/python
# -*- coding: utf-8 -*-
# Copyright: (c) 2026, Syncopated
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import annotations

DOCUMENTATION = r"""
---
module: rpm_prune_sources
short_description: Prune unreferenced source archives and phantom package directories
version_added: "1.0.0"
description:
  - Pure-Python reimplementation of C(fedora-packages/tools/prune-sources.sh).
  - Removes unreferenced archives not matched by C(rpmspec -P) C(Source)/C(Patch) tags,
    deletes phantom package directories lacking a C(.spec) file, and removes volatile
    C(latest/download) payloads so they re-fetch on next build.
options:
  repo_dir:
    description:
      - Path to the target RPM packaging repository.
    type: path
    required: true
  packages:
    description:
      - Optional list of package names to prune. When empty, all directories under C(packages/) are scanned.
    type: list
    elements: str
    default: []
  delete_volatile:
    description:
      - Delete cached payloads whose C(Source)/C(Patch) URL contains C(latest/download).
    type: bool
    default: true
author:
  - Syncopated (@syncopated)
"""

EXAMPLES = r"""
- name: Preview unreferenced source pruning in check mode
  syncopated.rpmbuilder.rpm_prune_sources:
    repo_dir: /workspace/repo
  check_mode: true

- name: Prune unreferenced sources for specific package
  syncopated.rpmbuilder.rpm_prune_sources:
    repo_dir: /workspace/repo
    packages:
      - my-tool
"""

RETURN = r"""
changed:
  description: Whether any files or directories were (or would be) removed.
  returned: always
  type: bool
  sample: true
removed_files:
  description: List of archive file paths removed (empty in check mode).
  returned: always
  type: list
  elements: str
  sample: []
removed_dirs:
  description: List of phantom directories removed (empty in check mode).
  returned: always
  type: list
  elements: str
  sample: []
would_remove:
  description: List of file paths targeted for removal (populated in check mode).
  returned: always
  type: list
  elements: str
  sample: []
would_remove_dirs:
  description: List of directory paths targeted for removal (populated in check mode).
  returned: always
  type: list
  elements: str
  sample: []
diff:
  description: Before/after summary of pruned paths.
  returned: always
  type: dict
  sample:
    before: ""
    after: ""
"""

import re
from pathlib import Path
from typing import Any

from ansible.module_utils.basic import AnsibleModule

try:
    from ansible_collections.syncopated.rpmbuilder.plugins.module_utils.spec import (
        SpecError,
        expand_spec,
    )
except ImportError:  # pragma: no cover - local dev / direct PYTHONPATH fallback
    from plugins.module_utils.spec import SpecError, expand_spec

SOURCE_PATCH_RE = re.compile(r"^(?:Source|Patch)[0-9]*:\s*(\S+)", re.MULTILINE)


def _is_archive(path: Path) -> bool:
    name = path.name
    return name.endswith((".tgz", ".zip")) or ".tar." in name


def _iter_archives_maxdepth2(pkg_dir: Path) -> list[Path]:
    found: list[Path] = []
    if not pkg_dir.is_dir():
        return found
    for child in sorted(pkg_dir.iterdir()):
        if child.is_file() and _is_archive(child):
            found.append(child)
        elif child.is_dir():
            for grandchild in sorted(child.iterdir()):
                if grandchild.is_file() and _is_archive(grandchild):
                    found.append(grandchild)
    return found


def _extract_spec_refs(spec_path: Path) -> tuple[set[str], set[str]]:
    """Return (referenced_basenames, volatile_basenames) for a spec file."""
    raw_text = spec_path.read_text(encoding="utf-8", errors="replace")
    try:
        expanded = expand_spec(spec_path)
    except SpecError:
        expanded = ""

    urls = SOURCE_PATCH_RE.findall(expanded) if expanded else []
    if not urls:
        name = ""
        version = ""
        for line in raw_text.splitlines():
            if not name and line.startswith("Name:"):
                parts = line.split()
                name = parts[1] if len(parts) > 1 else ""
            elif not version and line.startswith("Version:"):
                parts = line.split()
                version = parts[1] if len(parts) > 1 else ""
        urls = [
            u.replace("%{name}", name).replace("%{version}", version)
            for u in SOURCE_PATCH_RE.findall(raw_text)
        ]

    refs: set[str] = set()
    volatile: set[str] = set()
    for raw_url in urls:
        base = raw_url.rstrip("/").rsplit("/", 1)[-1]
        if base:
            refs.add(base)
            if "latest/download" in raw_url:
                volatile.add(base)
    return refs, volatile


def _plan_prune(
    repo_path: Path,
    packages: list[str],
    delete_volatile: bool,
) -> tuple[list[Path], list[Path]]:
    packages_root = repo_path / "packages"
    if not packages_root.is_dir():
        return [], []

    pkg_filter = set(packages)
    files_to_remove: list[Path] = []
    dirs_to_remove: list[Path] = []

    for pkg_dir in sorted(p for p in packages_root.iterdir() if p.is_dir()):
        if pkg_filter and pkg_dir.name not in pkg_filter:
            continue
        specs = sorted(pkg_dir.glob("*.spec"))
        archives = _iter_archives_maxdepth2(pkg_dir)

        if not specs:
            files_to_remove.extend(archives)
            for child in sorted(pkg_dir.iterdir()):
                if child.is_dir():
                    dirs_to_remove.append(child)
            dirs_to_remove.append(pkg_dir)
            continue

        refs: set[str] = set()
        volatile: set[str] = set()
        for spec in specs:
            spec_refs, spec_vol = _extract_spec_refs(spec)
            refs.update(spec_refs)
            volatile.update(spec_vol)

        for archive in archives:
            if archive.name not in refs:
                files_to_remove.append(archive)

        if delete_volatile and volatile:
            for vol_name in sorted(volatile):
                direct = pkg_dir / vol_name
                if direct.is_file() and direct not in files_to_remove:
                    files_to_remove.append(direct)
                for child in sorted(pkg_dir.iterdir()):
                    if child.is_dir():
                        nested = child / vol_name
                        if nested.is_file() and nested not in files_to_remove:
                            files_to_remove.append(nested)

    return files_to_remove, dirs_to_remove


def run_module() -> None:
    module_args = {
        "repo_dir": {"type": "path", "required": True},
        "packages": {"type": "list", "elements": "str", "default": []},
        "delete_volatile": {"type": "bool", "default": True},
    }
    module = AnsibleModule(argument_spec=module_args, supports_check_mode=True)

    repo_path = Path(module.params["repo_dir"])
    if not repo_path.is_dir():
        module.fail_json(msg=f"repo_dir does not exist or is not a directory: {repo_path}")

    packages = [p for p in module.params["packages"] if p]
    delete_volatile = bool(module.params["delete_volatile"])

    files_to_remove, dirs_to_remove = _plan_prune(repo_path, packages, delete_volatile)

    before_lines = [str(p) for p in files_to_remove] + [f"{d}/" for d in dirs_to_remove]
    diff: dict[str, Any] = {
        "before": "\n".join(before_lines) + ("\n" if before_lines else ""),
        "after": "",
    }

    if module.check_mode:
        module.exit_json(
            changed=bool(files_to_remove or dirs_to_remove),
            removed_files=[],
            removed_dirs=[],
            would_remove=[str(p) for p in files_to_remove],
            would_remove_dirs=[str(d) for d in dirs_to_remove],
            diff=diff,
        )
        return

    removed_files: list[str] = []
    removed_dirs: list[str] = []

    for fpath in files_to_remove:
        if fpath.is_file():
            fpath.unlink()
            removed_files.append(str(fpath))

    for dpath in dirs_to_remove:
        if dpath.is_dir():
            try:
                dpath.rmdir()
                removed_dirs.append(str(dpath))
            except OSError:
                pass

    module.exit_json(
        changed=bool(removed_files or removed_dirs),
        removed_files=removed_files,
        removed_dirs=removed_dirs,
        would_remove=[],
        would_remove_dirs=[],
        diff=diff,
    )


def main() -> None:
    run_module()


if __name__ == "__main__":
    main()
