#!/usr/bin/python
# -*- coding: utf-8 -*-
# Copyright: (c) 2026, Syncopated
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import annotations

DOCUMENTATION = r"""
---
module: copr_badges
short_description: Generate COPR shields.io badge JSONs and update README status blocks
description:
  - Queries C(copr.v3) monitor data and chroot repodata (C(primary.xml.gz)).
  - Writes C(badges/<chroot>.json), C(badges/packages.json), and
    C(badges/<pkg>.json), pruning stale JSON files.
  - Updates C(<!-- chroot-badges -->), C(<!-- package-badges -->), and
    C(<!-- build-status -->) blocks in C(README.md), preserving the existing
    timestamp when the build-status summary has not changed.
  - Supports check mode with structured diffs.
options:
  repo_dir:
    description: Path to the RPM packaging repository containing C(README.md) and C(badges/).
    type: path
    required: true
  owner:
    description: COPR owner / FAS username.
    type: str
    required: true
  project:
    description: COPR project name.
    type: str
    required: true
  git_owner:
    description: Git host owner/organization (auto-detected from origin remote if omitted).
    type: str
    required: false
    default: ""
  git_repo:
    description: Git repository name (auto-detected from origin remote if omitted).
    type: str
    required: false
    default: ""
  git_host:
    description: Git host domain (auto-detected from origin remote if omitted).
    type: str
    required: false
    default: ""
  config_file:
    description: Path to COPR client config file (defaults to C(~/.config/copr)).
    type: path
    required: false
    default: ""
author:
  - Syncopated (@syncopated)
"""

EXAMPLES = r"""
- name: Update COPR status badges and README blocks
  syncopated.rpmbuilder.copr_badges:
    repo_dir: /workspace/repo
    owner: myuser
    project: fedora-packages
    git_owner: mygituser
    git_repo: fedora-packages
"""

RETURN = r"""
changed:
  description: Whether any badge JSON files or README.md were updated (or would be in check mode).
  type: bool
  returned: always
badge_files:
  description: List of badge JSON filenames written or updated.
  type: list
  elements: str
  returned: always
pruned_files:
  description: List of stale badge JSON filenames removed.
  type: list
  elements: str
  returned: always
readme_updated:
  description: Whether README.md was modified (or would be in check mode).
  type: bool
  returned: always
diff:
  description: Before/after summary for README.md and badge JSON files.
  type: dict
  returned: always
"""

import gzip
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.urls import open_url

try:
    from ansible_collections.syncopated.rpmbuilder.plugins.module_utils import (
        copr_api,
        repo as repo_utils,
    )
except ImportError:  # pragma: no cover - local pytest / direct execution
    from plugins.module_utils import copr_api, repo as repo_utils

BADGE_REV = 2
_ARCH_RE = re.compile(r"-(x86_64|aarch64|ppc64le|s390x|riscv64)$")
_INFLIGHT_STATES = frozenset({"waiting", "pending", "starting", "importing", "running"})


def _sort_key(chroot: str) -> tuple[int, int]:
    match = re.match(r"fedora-(\d+)", chroot)
    if match:
        return (0, int(match.group(1)))
    return (1, 0) if "rawhide" in chroot else (2, 0)


def _split_chroot(chroot: str) -> tuple[str, str]:
    match = _ARCH_RE.search(chroot)
    return (chroot[: match.start()], match.group(1)) if match else (chroot, "")


def _http_get(url: str, tries: int = 3) -> bytes:
    for attempt in range(tries):
        try:
            with open_url(url, headers={"User-Agent": "copr-badges"}, timeout=60) as resp:
                return resp.read()
        except Exception:  # noqa: BLE001
            if attempt == tries - 1:
                raise
            time.sleep(2 * (attempt + 1))
    return b""


def fetch_published_versions(base_url: str, chroot: str) -> dict[str, str] | None:
    """Fetch published package versions from chroot repodata primary.xml.gz."""
    url = f"{base_url}/{chroot}/repodata/repomd.xml?nc={time.time_ns()}"
    try:
        repomd = _http_get(url).decode("utf-8", errors="replace")
        match = re.search(r'href="(repodata/[^"]*primary\.xml\.gz)"', repomd)
        if not match:
            return None
        xml_bytes = gzip.decompress(
            _http_get(f"{base_url}/{chroot}/{match.group(1)}?nc={time.time_ns()}")
        )
        xml = xml_bytes.decode("utf-8", errors="replace")
        return dict(
            re.findall(
                r'<name>([^<]+)</name>.*?<version[^>]*?ver="([^"]+)"',
                xml,
                re.S,
            )
        )
    except Exception:  # noqa: BLE001
        return None


def _resolve_package_links(repo_dir: Path) -> dict[str, str]:
    links: dict[str, str] = {}
    pkgs_root = repo_dir / "packages"
    if not pkgs_root.is_dir():
        return links
    for pkg_dir in sorted(pkgs_root.iterdir()):
        if not pkg_dir.is_dir():
            continue
        link = ""
        upstream_file = pkg_dir / "upstream"
        if upstream_file.is_file():
            raw_up = upstream_file.read_text(encoding="utf-8").strip()
            if raw_up.startswith(("http://", "https://")):
                link = raw_up
        if not link:
            specs = sorted(pkg_dir.glob("*.spec"))
            if specs:
                spec_text = specs[0].read_text(encoding="utf-8", errors="replace")
                m = re.search(r"^URL:\s*(\S+)", spec_text, re.M)
                if m:
                    link = m.group(1).strip()
        if link:
            links[pkg_dir.name] = link
    return links


def _replace_marker_block(text: str, begin: str, end: str, new_body: str) -> str:
    if begin not in text or end not in text:
        raise ValueError(f"README.md is missing markers: {begin} / {end}")
    head, rest = text.split(begin, 1)
    _ignored, tail = rest.split(end, 1)
    body = new_body.strip("\n")
    return f"{head}{begin}\n{body}\n{end}{tail}" if body else f"{head}{begin}\n{end}{tail}"


def _status_essence(block: str) -> str:
    cleaned = re.sub(
        r"\*?Updated [0-9-]+ [0-9:]+ UTC( automatically by GitHub Actions)?\*?",
        "",
        block,
    )
    return "\n".join(line for line in cleaned.splitlines() if line.strip()).strip()


def _badge_payload(label_txt: str, message: str, color: str) -> str:
    return json.dumps(
        {
            "schemaVersion": 1,
            "label": label_txt,
            "message": message,
            "color": color,
        }
    ) + "\n"


def run_module(
    module: AnsibleModule,
    client: Any | None = None,
    repodata_fetcher: Callable[[str, str], dict[str, str] | None] = fetch_published_versions,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    params = module.params
    repo_dir = Path(params["repo_dir"]).resolve()
    owner = params["owner"]
    project = params["project"]
    config_file = params.get("config_file") or None

    remote_info = repo_utils.parse_git_remote(repo_dir=repo_dir)
    git_owner = params.get("git_owner") or remote_info["git_owner"]
    git_repo = params.get("git_repo") or remote_info["git_repo_clean"]
    git_host = params.get("git_host") or remote_info["git_host"]
    if git_host != remote_info["git_host"]:
        remote_info = repo_utils.parse_git_remote(
            remote_url=f"https://{git_host}/{git_owner}/{git_repo}.git"
        )
    git_raw_base = remote_info["git_raw_base"]
    git_web_base = remote_info["git_web_base"]

    copr_client = client if client is not None else copr_api.create_copr_client(config_file)
    mon_raw = copr_client.monitor_proxy.monitor(ownername=owner, projectname=project)
    mon_dict = dict(mon_raw) if not isinstance(mon_raw, dict) else mon_raw
    mon_packages = list(mon_dict.get("packages") or [])

    cells = [
        {"name": pkg["name"], "chroot": chroot, **cell}
        for pkg in mon_packages
        for chroot, cell in (pkg.get("chroots") or {}).items()
    ]

    chroots: dict[str, list[dict[str, Any]]] = {}
    for cell in cells:
        chroots.setdefault(cell["chroot"], []).append(cell)

    arches_by_base: dict[str, set[str]] = {}
    for ch in chroots:
        cbase, carch = _split_chroot(ch)
        arches_by_base.setdefault(cbase, set()).add(carch)

    def bname(ch: str) -> str:
        cbase, carch = _split_chroot(ch)
        return f"{cbase}-{carch}" if len(arches_by_base[cbase]) > 1 else cbase

    def ch_label(ch: str) -> str:
        cbase, carch = _split_chroot(ch)
        txt = (
            cbase.replace("fedora-rawhide", "rawhide")
            .replace("fedora-", "fedora ")
            .replace("epel-", "epel ")
        )
        return f"{txt} {carch}" if len(arches_by_base[cbase]) > 1 else txt

    planned_badges: dict[str, str] = {}
    for chroot, cell_list in sorted(chroots.items(), key=lambda kv: _sort_key(kv[0])):
        ok = sum(c["state"] == "succeeded" for c in cell_list)
        bad = sum(c["state"] == "failed" for c in cell_list)
        inflight = sum(c["state"] in _INFLIGHT_STATES for c in cell_list)
        color = "red" if bad else ("yellow" if inflight else "brightgreen")
        planned_badges[f"{bname(chroot)}.json"] = _badge_payload(
            ch_label(chroot), str(ok), color
        )

    packages = sorted({pkg["name"] for pkg in mon_packages})
    planned_badges["packages.json"] = _badge_payload("packages", str(len(packages)), "blue")

    base_results = f"https://download.copr.fedorainfracloud.org/results/{owner}/{project}"
    copr_url = f"https://copr.fedorainfracloud.org/coprs/{owner}/{project}"
    raw_badges = f"{git_raw_base}/{git_owner}/{git_repo}/main/badges"
    endpoint_url = "https://img.shields.io/endpoint?url=" + raw_badges.replace(
        ":", "%3A"
    ).replace("/", "%2F")

    pub_cache: dict[str, dict[str, str] | None] = {}
    published: dict[str, str] = {}
    for ch in chroots:
        pub_cache[ch] = repodata_fetcher(base_results, ch)
        for pname, ver in (pub_cache[ch] or {}).items():
            published.setdefault(pname, ver)

    latest, attempted, known = {}, {}, {}
    has_fail, inflight_pkgs = set(), set()
    ok_count, cell_count = {}, {}

    for cell in cells:
        pkg = cell["name"]
        ver = (cell.get("pkg_version") or "").rsplit("-", 1)[0]
        cell_count[pkg] = cell_count.get(pkg, 0) + 1
        if cell["state"] == "succeeded":
            ok_count[pkg] = ok_count.get(pkg, 0) + 1
            latest.setdefault(pkg, ver)
        if cell["state"] == "failed":
            has_fail.add(pkg)
        if cell["state"] in _INFLIGHT_STATES:
            inflight_pkgs.add(pkg)
        if cell["state"] != "succeeded" and ver:
            attempted.setdefault(pkg, ver)
        if ver and pkg not in known:
            known[pkg] = ver

    links = _resolve_package_links(repo_dir)
    pkg_badge_lines: list[str] = []
    for pkg in packages:
        pub = latest.get(pkg) or published.get(pkg, known.get(pkg))
        att = attempted.get(pkg)
        msg = f"v{pub} → v{att}" if pub and att and pub != att else f"v{pub or att or '?'}"
        color = (
            "red"
            if pkg in has_fail
            else "yellow"
            if pkg in inflight_pkgs
            else "blue"
            if ok_count.get(pkg) == cell_count.get(pkg)
            else "lightgrey"
        )
        planned_badges[f"{pkg}.json"] = _badge_payload(pkg, msg, color)
        ver = latest.get(pkg) or attempted.get(pkg) or published.get(pkg) or known.get(pkg) or "?"
        gh_pkg_url = f"{git_web_base}/{git_owner}/{git_repo}/tree/main/packages/{pkg}"
        pkg_badge_lines.append(
            f"[![{pkg}]({endpoint_url}%2F{pkg}.json%3Fv%3D{ver}%2Er{BADGE_REV})]"
            f"({links.get(pkg) or gh_pkg_url}/)"
        )

    failed_by_pkg: dict[str, list[dict[str, Any]]] = {}
    for cell in cells:
        if cell["state"] == "failed":
            failed_by_pkg.setdefault(cell["name"], []).append(cell)

    failure_lines: list[str] = []
    for pkg in sorted(failed_by_pkg):
        f_cells = sorted(failed_by_pkg[pkg], key=lambda c: _sort_key(c["chroot"]))
        if all(pub_cache.get(c["chroot"]) is None for c in f_cells):
            raise copr_api.CoprApiError(
                f"repodata unfetchable for every failing chroot of {pkg}"
            )
        parts: list[str] = []
        for c in f_cells:
            ch = c["chroot"]
            att = (c.get("pkg_version") or "?").rsplit("-", 1)[0]
            pub = (pub_cache.get(ch) or {}).get(pkg)
            parts.append(f"{ch_label(ch)}: {f'{pub} → {att}' if pub else att}")
        build_id = max(int(c["build_id"]) for c in f_cells)
        failure_lines.append(
            f"| {pkg} | {'<br>'.join(parts)} | [#{build_id}]({copr_url}/build/{build_id}/) |"
        )

    ts = (now_utc or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M")
    if failure_lines:
        status_body = (
            "### :x: build failures\n\n"
            "| package | chroots | build |\n"
            "|---|---|---|\n" + "\n".join(failure_lines) + "\n"
        )
        status_block = f"{status_body}\n*Updated {ts} UTC*"
    else:
        status_body = ""
        status_block = f"*Updated {ts} UTC*"

    def bust(filename: str) -> str:
        return hashlib.sha1(planned_badges[filename].encode("utf-8")).hexdigest()[:8]

    chroot_lines = [
        f"[![packages]({endpoint_url}%2Fpackages.json%3Fv%3D{bust('packages.json')}%2Er{BADGE_REV})]"
        f"({copr_url}/packages/)"
    ]
    for chroot in sorted(chroots, key=_sort_key):
        fname = f"{bname(chroot)}.json"
        chroot_lines.append(
            f"[![{ch_label(chroot)}]({endpoint_url}%2F{fname}%3Fv%3D{bust(fname)}%2Er{BADGE_REV})]"
            f"({copr_url}/monitor/)"
        )

    badges_dir = repo_dir / "badges"
    existing_json = (
        {p.name: p.read_text(encoding="utf-8") for p in badges_dir.glob("*.json")}
        if badges_dir.is_dir()
        else {}
    )
    changed_badges = sorted(
        name for name, content in planned_badges.items() if existing_json.get(name) != content
    )
    pruned_files = sorted(name for name in existing_json if name not in planned_badges)

    readme_path = repo_dir / "README.md"
    readme_before = readme_path.read_text(encoding="utf-8") if readme_path.is_file() else ""
    readme_after = readme_before
    if readme_before:
        readme_after = _replace_marker_block(
            readme_after,
            "<!-- chroot-badges begin -->",
            "<!-- chroot-badges end -->",
            "\n".join(chroot_lines),
        )
        readme_after = _replace_marker_block(
            readme_after,
            "<!-- package-badges begin -->",
            "<!-- package-badges end -->",
            "\n".join(pkg_badge_lines),
        )
        b_begin, b_end = "<!-- build-status begin -->", "<!-- build-status end -->"
        if b_begin not in readme_after or b_end not in readme_after:
            raise ValueError(f"README.md is missing markers: {b_begin} / {b_end}")
        current_status = readme_after.split(b_begin, 1)[1].split(b_end, 1)[0]
        if _status_essence(current_status) == _status_essence(status_body):
            readme_after = _replace_marker_block(
                readme_after, b_begin, b_end, current_status.strip("\n")
            )
        else:
            readme_after = _replace_marker_block(readme_after, b_begin, b_end, status_block)

    readme_updated = readme_after != readme_before
    changed = bool(changed_badges or pruned_files or readme_updated)

    if not module.check_mode:
        badges_dir.mkdir(parents=True, exist_ok=True)
        for name in changed_badges:
            (badges_dir / name).write_text(planned_badges[name], encoding="utf-8")
        for name in pruned_files:
            (badges_dir / name).unlink()
        if readme_updated:
            readme_path.write_text(readme_after, encoding="utf-8")

    return {
        "changed": changed,
        "badge_files": changed_badges,
        "pruned_files": pruned_files,
        "readme_updated": readme_updated,
        "diff": {
            "before": readme_before,
            "after": readme_after,
        },
    }


def main() -> None:
    module = AnsibleModule(
        argument_spec={
            "repo_dir": {"type": "path", "required": True},
            "owner": {"type": "str", "required": True},
            "project": {"type": "str", "required": True},
            "git_owner": {"type": "str", "required": False, "default": ""},
            "git_repo": {"type": "str", "required": False, "default": ""},
            "git_host": {"type": "str", "required": False, "default": ""},
            "config_file": {"type": "path", "required": False, "default": ""},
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
