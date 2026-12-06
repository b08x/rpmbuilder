#!/usr/bin/python
# -*- coding: utf-8 -*-
# Copyright: (c) 2026, Syncopated
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import annotations

DOCUMENTATION = r"""
---
module: rpm_invariants
short_description: Check RPM packaging repository invariants in pure Python
version_added: "1.0.0"
description:
  - Pure-Python reimplementation of C(fedora-packages/tools/test.sh) and C(check_package).
  - Verifies no committed archives/fonts or extensionless binary payloads, shell script syntax,
    C(%cargo_prep) vendor layout, Zig C(--system) usage, per-package spec policies, and templates.
options:
  repo_dir:
    description:
      - Path to the target RPM packaging git repository.
    type: path
    required: true
  packages:
    description:
      - Optional list of package names to check. When empty, all git-tracked packages are checked.
    type: list
    elements: str
    default: []
  check_templates:
    description:
      - Whether to render and validate C(templates/*.spec.tpl) files if present.
    type: bool
    default: true
author:
  - Syncopated (@syncopated)
"""

EXAMPLES = r"""
- name: Run all package invariant checks
  syncopated.rpmbuilder.rpm_invariants:
    repo_dir: /workspace/repo

- name: Check specific packages without template checks
  syncopated.rpmbuilder.rpm_invariants:
    repo_dir: /workspace/repo
    packages:
      - my-tool
    check_templates: false
"""

RETURN = r"""
changed:
  description: Always false since invariant checking is read-only.
  returned: always
  type: bool
  sample: false
checks:
  description: Boolean pass/fail summary per invariant category.
  returned: always
  type: dict
  sample:
    archives: true
    binaries: true
    shell_syntax: true
    cargo_prep: true
    zig_build: true
    packages: true
    templates: true
violations:
  description: List of invariant violations discovered.
  returned: always
  type: list
  elements: dict
  sample: []
"""

import datetime as _dt
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from ansible.module_utils.basic import AnsibleModule

try:
    from ansible_collections.syncopated.rpmbuilder.plugins.module_utils.repo import (
        discover_package_dirs,
        list_tracked_files,
    )
    from ansible_collections.syncopated.rpmbuilder.plugins.module_utils.spec import (
        SpecError,
        expand_spec,
        find_unreplaced_placeholders,
        render_spec_file,
    )
except ImportError:  # pragma: no cover - local dev / direct PYTHONPATH fallback
    from plugins.module_utils.repo import (
        discover_package_dirs,
        list_tracked_files,
    )
    from plugins.module_utils.spec import (
        SpecError,
        expand_spec,
        find_unreplaced_placeholders,
        render_spec_file,
    )

ARCHIVE_RE = re.compile(r"\.(tgz|tar\.gz|tar\.xz|tar\.bz2|tar\.zst|zip|src\.rpm|ttf|otf|ttc|woff2)$")
SKIP_SHEBANG_EXT_RE = re.compile(
    r"\.(spec|patch|txt|md|toml|json|desktop|service|svg|png|metainfo\.xml|appdata\.xml)$"
)
CARGO_VENDOR_RE = re.compile(r"^%cargo_prep -v vendor(\s|$)", re.MULTILINE)
ZIG_PKG_RE = re.compile(r"^Source[0-9]*:.*zig-pkg\.tar", re.MULTILINE)
BARE_MACRO_COMMENT_RE = re.compile(r"^\s*#.*[\s(>](%[a-zA-Z_][a-zA-Z0-9_]*)([^a-zA-Z0-9_{]|$)")
INSTALL_D_SLASH_RE = re.compile(r"install +-([a-zA-Z]*D[a-zA-Z]*|D) +.*[^ ]/ *$")
NESTED_WALLPAPER_RE = re.compile(r"%\{_datadir\}/wallpapers/%\{name\}/(contents|metadata)")
FISH_VENDOR_RE = re.compile(r"vendor_(conf|functions|completions)($|[^d.])")
ARCH_SOURCE_RE = re.compile(r"^Source[0-9]*:.*%(\{_?target_cpu\}|\{_?arch\}|npm_arch)", re.MULTILINE)
OUTSIDE_BUILDROOT_RE = re.compile(
    r"(>>>?|(^|[\s;&])(install|cp|mv) +|mkdir +-[dp] +)[^|]*\s/(usr|etc|opt|var)([\s/]|$)"
)
SCRIPTLET_TOOL_RE = re.compile(r"(^|[;&|\s])(python3|node|npm|cargo|go) ")
UPSTREAM_BARE_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
SECTION_RE = re.compile(r"^%([a-zA-Z_][a-zA-Z0-9_]*)", re.MULTILINE)
OWN_LINE_MACRO_RE = re.compile(r"^\s+%([a-zA-Z_][a-zA-Z0-9_]*)\s*$")

_MONTH_MAP = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
    "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
}
_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _upstream_home(src: str) -> str:
    if src.startswith("tags:"):
        return _upstream_home(src[len("tags:"):])
    if src.startswith("npm:"):
        return f"https://www.npmjs.com/package/{src[len('npm:'):]}"
    if src.startswith("gitlab:"):
        return f"https://gitlab.com/{src[len('gitlab:'):]}"
    if src.startswith("codeberg:"):
        return f"https://codeberg.org/{src[len('codeberg:'):]}"
    if src.startswith("forgejo:"):
        return f"https://codeberg.org/{src[len('forgejo:'):]}"
    if src.startswith(("http://", "https://")):
        return src
    if "/" in src:
        return f"https://github.com/{src}"
    return ""


def _add_violation(
    violations: list[dict[str, str]],
    checks: dict[str, bool],
    check: str,
    package: str,
    path: str,
    message: str,
) -> None:
    checks[check] = False
    violations.append(
        {
            "check": check,
            "package": package,
            "path": path,
            "message": message,
        }
    )


def _check_tracked_files(
    repo_path: Path,
    tracked: list[str],
    checks: dict[str, bool],
    violations: list[dict[str, str]],
) -> None:
    file_bin = shutil.which("file")
    sh_bin = shutil.which("sh")

    for rel in tracked:
        full_path = repo_path / rel
        if ARCHIVE_RE.search(rel):
            _add_violation(violations, checks, "archives", "", rel, f"committed archive: {rel}")

        if "." not in Path(rel).name and full_path.is_file() and file_bin:
            proc = subprocess.run(
                [file_bin, "-b", "--mime-type", str(full_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            mime = proc.stdout.strip()
            if mime.startswith(("application/", "font/", "image/")):
                _add_violation(
                    violations,
                    checks,
                    "binaries",
                    "",
                    rel,
                    f"committed binary payload (extensionless): {rel}",
                )

        if not SKIP_SHEBANG_EXT_RE.search(rel) and full_path.is_file():
            try:
                head = full_path.read_bytes()[:2]
            except OSError:
                head = b""
            if head == b"#!" and sh_bin:
                proc = subprocess.run(
                    [sh_bin, "-n", str(full_path)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if proc.returncode != 0:
                    _add_violation(
                        violations,
                        checks,
                        "shell_syntax",
                        "",
                        rel,
                        f"sh -n failed for {rel}: {proc.stderr.strip()}",
                    )


def _check_spec_level_repo_rules(
    spec_paths: list[Path],
    checks: dict[str, bool],
    violations: list[dict[str, str]],
) -> None:
    for spec in spec_paths:
        text = spec.read_text(encoding="utf-8", errors="replace")
        pkg = spec.parent.name
        if CARGO_VENDOR_RE.search(text):
            _add_violation(
                violations,
                checks,
                "cargo_prep",
                pkg,
                str(spec),
                f"{spec.name} uses '%cargo_prep -v vendor' but vendor.tar.zst ships vendor-deps/",
            )
        if ZIG_PKG_RE.search(text) and "--system" not in text:
            _add_violation(
                violations,
                checks,
                "zig_build",
                pkg,
                str(spec),
                f"{spec.name} ships a zig-pkg store but 'zig build' lacks --system",
            )


def _extract_scriptlets(lines: list[str]) -> list[str]:
    in_scriptlet = False
    collected: list[str] = []
    for line in lines:
        if re.match(r"^%(build|check|install)\s*$", line):
            in_scriptlet = True
            continue
        if re.match(r"^%[a-zA-Z]", line):
            in_scriptlet = False
            continue
        if in_scriptlet:
            collected.append(line)
    return collected


def _check_changelog(
    name: str,
    spec_path: Path,
    lines: list[str],
    version: str,
    release: str,
    checks: dict[str, bool],
    violations: list[dict[str, str]],
    check_key: str,
) -> None:
    centry = ""
    for idx, line in enumerate(lines):
        if line.startswith("%changelog"):
            for nxt in lines[idx + 1 :]:
                if nxt.strip():
                    centry = nxt.strip()
                    break
            break

    parts = centry.split()
    changelog_ver_rel = parts[-1] if parts else ""
    expected_ver_rel = f"{version}-{release}"
    if changelog_ver_rel != expected_ver_rel:
        _add_violation(
            violations,
            checks,
            check_key,
            name,
            str(spec_path),
            f"{name}: changelog entry '{changelog_ver_rel}' != Version-Release '{expected_ver_rel}'",
        )

    if len(parts) >= 5:
        wk, mon, day_str, year_str = parts[1], parts[2], parts[3], parts[4]
        month_num = _MONTH_MAP.get(mon)
        if month_num and day_str.isdigit() and year_str.isdigit():
            try:
                actual_wk = _WEEKDAYS[_dt.date(int(year_str), month_num, int(day_str)).weekday()]
            except ValueError:
                actual_wk = ""
            if actual_wk and wk != actual_wk:
                _add_violation(
                    violations,
                    checks,
                    check_key,
                    name,
                    str(spec_path),
                    f"{name}: changelog weekday '{wk}' != actual '{actual_wk}' for '{mon} {day_str} {year_str}'",
                )


def _check_wallpaper_policy(
    name: str,
    spec_path: Path,
    text: str,
    checks: dict[str, bool],
    violations: list[dict[str, str]],
    check_key: str,
) -> None:
    if not (
        "backgrounds/" in text
        or "gnome-background-properties" in text
        or "%{_datadir}/wallpapers/" in text
    ):
        return
    if "%{_datadir}/backgrounds/" not in text:
        _add_violation(
            violations, checks, check_key, name, str(spec_path),
            f"{name}: wallpaper without a backgrounds/ raw footprint",
        )
    for consumer in (
        "gnome-background-properties",
        "cinnamon-background-properties",
        "mate-background-properties",
        "xfce4/backdrops",
    ):
        if f"%{{_datadir}}/{consumer}" not in text:
            _add_violation(
                violations, checks, check_key, name, str(spec_path),
                f"{name}: wallpaper without %{{_datadir}}/{consumer} entries (invisible in that DE)",
            )
    if NESTED_WALLPAPER_RE.search(text):
        _add_violation(
            violations, checks, check_key, name, str(spec_path),
            f"{name}: nested Plasma kpackage (use prefix-named wallpapers/%{{name}}-<image>/)",
        )
    if "%{_datadir}/wallpapers/%{name}-" not in text:
        _add_violation(
            violations, checks, check_key, name, str(spec_path),
            f"{name}: Plasma kpackages not as prefix-named wallpapers/%{{name}}-<image>/",
        )
    if not re.search(r"[0-9]+x[0-9]+", text):
        _add_violation(
            violations, checks, check_key, name, str(spec_path),
            f"{name}: KDE kpackage links without WxH resolution names (broken previews)",
        )


def _check_package_dir(
    pkg_dir: Path,
    checks: dict[str, bool],
    violations: list[dict[str, str]],
    check_key: str = "packages",
) -> None:
    name = pkg_dir.name
    specs = sorted(pkg_dir.glob("*.spec"))
    if len(specs) != 1:
        _add_violation(
            violations, checks, check_key, name, str(pkg_dir),
            f"{name}: exactly one .spec file is required",
        )
        return

    spec = specs[0]
    text = spec.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()

    spec_name = ""
    version = ""
    release = ""
    for line in lines:
        if not spec_name and line.startswith("Name:"):
            parts = line.split()
            spec_name = parts[1] if len(parts) > 1 else ""
        elif not version and line.startswith("Version:"):
            parts = line.split()
            version = parts[1] if len(parts) > 1 else ""
        elif not release and line.startswith("Release:"):
            parts = line.split()
            raw_rel = parts[1] if len(parts) > 1 else ""
            release = re.sub(r"%\{.*", "", raw_rel)

    if not spec_name:
        _add_violation(violations, checks, check_key, name, str(spec), f"{name}: missing Name: tag")
    elif spec_name != name:
        _add_violation(
            violations, checks, check_key, name, str(spec),
            f"{name}: spec Name '{spec_name}' != directory name",
        )

    _check_changelog(name, spec, lines, version, release, checks, violations, check_key)

    macro_br_rules = [
        ("%go_vendor_license", r"^BuildRequires:.*go-vendor-tools", "uses %go_vendor_license_* without BuildRequires: go-vendor-tools"),
        (r"^%cargo_", r"^BuildRequires:.*cargo-rpm-macros", "uses %cargo_* without BuildRequires: cargo-rpm-macros"),
        ("%pyproject_", r"^BuildRequires:.*pyproject-rpm-macros", "uses %pyproject_* without BuildRequires: pyproject-rpm-macros"),
        ("uv pip install", r"^BuildRequires:.*\buv\b", "uses 'uv pip install' without BuildRequires: uv"),
    ]
    for needle, br_pat, err_msg in macro_br_rules:
        has_needle = (
            bool(re.search(needle, text, re.MULTILINE))
            if needle.startswith("^")
            else needle in text
        )
        if has_needle and not re.search(br_pat, text, re.MULTILINE):
            _add_violation(violations, checks, check_key, name, str(spec), f"{name}: {err_msg}")

    if re.search(r"(-m venv|pip +install)", text) and "__requires_exclude" not in text:
        _add_violation(
            violations, checks, check_key, name, str(spec),
            f"{name}: pip/venv install without __requires_exclude for hashed manylinux sonames",
        )

    try:
        expanded = expand_spec(spec)
    except SpecError:
        expanded = ""
    if expanded:
        sections = set(SECTION_RE.findall(text))
        for exp_line in expanded.splitlines():
            m = OWN_LINE_MACRO_RE.match(exp_line)
            if m and m.group(1) not in sections:
                _add_violation(
                    violations, checks, check_key, name, str(spec),
                    f"{name}: undefined macro in scriptlet: {m.group(1)}",
                )
                break

    if any(BARE_MACRO_COMMENT_RE.search(ln) for ln in lines):
        _add_violation(
            violations, checks, check_key, name, str(spec),
            f"{name}: comment mentions a bare macro token (expanded silently on rpm < 4.20/EPEL)",
        )
    if any(INSTALL_D_SLASH_RE.search(ln) for ln in lines):
        _add_violation(
            violations, checks, check_key, name, str(spec),
            f"{name}: install -D with directory destination (needs explicit file path)",
        )
    if any(re.match(r"^\s*\./install\.sh", ln) for ln in lines) and "gtk-update-icon-cache/d" not in text:
        _add_violation(
            violations, checks, check_key, name, str(spec),
            f"{name}: runs ./install.sh but does not strip gtk-update-icon-cache",
        )

    _check_wallpaper_policy(name, spec, text, checks, violations, check_key)

    if FISH_VENDOR_RE.search(text):
        _add_violation(
            violations, checks, check_key, name, str(spec),
            f"{name}: fish vendor dir without .d suffix",
        )
    if ARCH_SOURCE_RE.search(text):
        _add_violation(
            violations, checks, check_key, name, str(spec),
            f"{name}: Source URLs must not depend on build arch (SRPM builder arch is arbitrary)",
        )

    scriptlets = _extract_scriptlets(lines)
    for sl_line in scriptlets:
        if OUTSIDE_BUILDROOT_RE.search(sl_line) and "buildroot" not in sl_line:
            _add_violation(
                violations, checks, check_key, name, str(spec),
                f"{name}: scriptlet writes outside the buildroot",
            )
            break

    tools_used = sorted({m.group(2) for ln in scriptlets for m in SCRIPTLET_TOOL_RE.finditer(ln)})
    for tool in tools_used:
        if not re.search(rf"^BuildRequires:.*\b{re.escape(tool)}\b", text, re.MULTILINE):
            _add_violation(
                violations, checks, check_key, name, str(spec),
                f"{name}: '{tool}' used in scriptlet but not BuildRequired",
            )

    upstream_file = pkg_dir / "upstream"
    if upstream_file.is_file():
        src = upstream_file.read_text(encoding="utf-8", errors="replace").strip()
        valid_prefix = src.startswith(("npm:", "gitlab:", "codeberg:", "forgejo:", "tags:", "http://", "https://"))
        if not (valid_prefix or UPSTREAM_BARE_RE.match(src)):
            _add_violation(
                violations, checks, check_key, name, str(upstream_file),
                f"{name}: invalid upstream '{src}'",
            )
        elif not _upstream_home(src):
            _add_violation(
                violations, checks, check_key, name, str(upstream_file),
                f"{name}: upstream '{src}' has no mappable homepage",
            )


def _check_templates(
    repo_path: Path,
    checks: dict[str, bool],
    violations: list[dict[str, str]],
) -> None:
    tpl_dir = repo_path / "templates"
    if not tpl_dir.is_dir():
        return
    templates = sorted(tpl_dir.glob("*.spec.tpl"))
    if not templates:
        return

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        for tpl in templates:
            kind = tpl.name[: -len(".spec.tpl")]
            pkg_dir = tmp_path / kind
            pkg_dir.mkdir(parents=True, exist_ok=True)
            out_spec = pkg_dir / f"{kind}.spec"
            rendered = render_spec_file(tpl, out_spec, name=kind, full=True)
            unreplaced = find_unreplaced_placeholders(rendered)
            if unreplaced:
                _add_violation(
                    violations, checks, "templates", kind, str(tpl),
                    f"template {tpl.name} has unreplaced placeholders: {', '.join(unreplaced)}",
                )
            _check_package_dir(pkg_dir, checks, violations, check_key="templates")


def run_module() -> None:
    module_args = {
        "repo_dir": {"type": "path", "required": True},
        "packages": {"type": "list", "elements": "str", "default": []},
        "check_templates": {"type": "bool", "default": True},
    }
    module = AnsibleModule(argument_spec=module_args, supports_check_mode=True)

    repo_path = Path(module.params["repo_dir"])
    if not repo_path.is_dir():
        module.fail_json(msg=f"repo_dir does not exist or is not a directory: {repo_path}")

    packages = [p for p in module.params["packages"] if p]
    check_templates = bool(module.params["check_templates"])

    checks: dict[str, bool] = {
        "archives": True,
        "binaries": True,
        "shell_syntax": True,
        "cargo_prep": True,
        "zig_build": True,
        "packages": True,
        "templates": True,
    }
    violations: list[dict[str, str]] = []

    try:
        tracked = list_tracked_files(repo_path, "packages/*")
        pkg_dirs = discover_package_dirs(repo_path, packages or None)
    except RuntimeError as exc:
        module.fail_json(msg=str(exc), changed=False, checks=checks, violations=violations)
        return

    _check_tracked_files(repo_path, tracked, checks, violations)

    spec_paths = sorted((repo_path / "packages").glob("*/*.spec")) if (repo_path / "packages").is_dir() else []
    if packages:
        pkg_set = set(packages)
        spec_paths = [p for p in spec_paths if p.parent.name in pkg_set]
    _check_spec_level_repo_rules(spec_paths, checks, violations)

    for pkg_dir in pkg_dirs:
        _check_package_dir(pkg_dir, checks, violations, check_key="packages")

    if check_templates:
        _check_templates(repo_path, checks, violations)

    if violations:
        module.fail_json(
            msg=f"Found {len(violations)} invariant violation(s): {violations[0]['message']}",
            changed=False,
            checks=checks,
            violations=violations,
        )

    module.exit_json(changed=False, checks=checks, violations=violations)


def main() -> None:
    run_module()


if __name__ == "__main__":
    main()
