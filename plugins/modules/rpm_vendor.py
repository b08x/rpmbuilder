#!/usr/bin/python
# -*- coding: utf-8 -*-
# Copyright: (c) 2026, Syncopated
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import annotations

DOCUMENTATION = r"""
---
module: rpm_vendor
short_description: Vendor Go, Rust, or Zig dependencies for an RPM package
description:
  - Pure-Python reimplementation of C(fedora-packages/tools/vendor-sources.py).
  - Detects Go (C(%goprep)/C(go-vendor-tools)), Rust (C(%cargo_prep)), or Zig
    (C(Source*:.*zig-pkg.tar)) specs in C(packages/<package>/).
  - Uses a SHA-256 C(.vendor-ok) fingerprint to skip unchanged vendoring unless
    C(force=true), and verifies C(Source0) topdir matches C(%setup -n)/C(%autosetup -n).
options:
  repo_dir:
    description: Path to the RPM packaging repository.
    type: path
    required: true
  package:
    description: Package directory name under C(packages/).
    type: str
    required: true
  force:
    description: Ignore C(.vendor-ok) fingerprint cache and force re-vendoring.
    type: bool
    required: false
    default: false
  stats:
    description: Include vendoring execution metadata in return values.
    type: bool
    required: false
    default: false
author:
  - Syncopated (@syncopated)
"""

EXAMPLES = r"""
- name: Vendor dependencies for a Rust package
  syncopated.rpmbuilder.rpm_vendor:
    repo_dir: /workspace/repo
    package: ripgrep
    force: false
"""

RETURN = r"""
changed:
  description: Whether vendored archives were created or updated.
  type: bool
  returned: always
ecosystem:
  description: Detected package ecosystem (C(rust), C(go), C(zig), or C(none)).
  type: str
  returned: always
skipped:
  description: Whether vendoring was skipped due to matching C(.vendor-ok) or C(none).
  type: bool
  returned: always
artifacts:
  description: List of vendored archive filenames in the package directory.
  type: list
  elements: str
  returned: always
fingerprint:
  description: Computed SHA-256 fingerprint prefix (16 hex chars).
  type: str
  returned: always
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import urllib.parse
import zipfile
from pathlib import Path
from typing import Any

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.urls import open_url


GO_RE = re.compile(r"^%goprep|^go-vendor-tools", re.M)
CARGO_RE = re.compile(r"^%cargo_prep", re.M)
ZIGSRC_RE = re.compile(r"^Source[0-9]*:.*zig-pkg\.tar", re.M)
ZON_RE = re.compile(
    r'\.url\s*=\s*"((?:git\+)?https://[^"]+)",\s*\n\s*\.hash\s*=\s*"([^"]+)"'
)


class VendorError(RuntimeError):
    """Raised when source vendoring or archive verification fails."""


def detect_ecosystem(spec_text: str) -> str:
    """Detect vendoring ecosystem from spec contents."""
    if GO_RE.search(spec_text):
        return "go"
    if CARGO_RE.search(spec_text):
        return "rust"
    if ZIGSRC_RE.search(spec_text):
        return "zig"
    return "none"


def expected_archives(spec_text: str) -> list[str]:
    """Return glob patterns of expected vendor archives for the spec."""
    eco = detect_ecosystem(spec_text)
    if eco == "go":
        return ["*-vendor.tar.*"]
    if eco == "rust":
        exp = ["vendor.tar.zst"]
        if ZIGSRC_RE.search(spec_text):
            exp.append("zig-pkg.tar.zst")
        return exp
    if eco == "zig":
        return ["zig-pkg.tar.*"]
    return []


def _is_source_archive(path: Path) -> bool:
    name = path.name
    return name.endswith((".tar.gz", ".tgz", ".zip")) or ".tar." in name


def _is_vendor_archive(path: Path) -> bool:
    name = path.name
    return (
        name == "vendor.tar.zst"
        or name.startswith("zig-pkg.tar.")
        or re.search(r"-vendor\.tar\.", name) is not None
    )


def compute_fingerprint(spec_path: Path, pkg_dir: Path) -> str:
    """Compute SHA-256 fingerprint of spec, source archives, and toolchain RPMs."""
    digest = hashlib.sha256()
    if spec_path.is_file():
        digest.update(spec_path.read_bytes())

    candidates = list(pkg_dir.glob("*")) + list(pkg_dir.glob("*/*"))
    archives = sorted(
        p
        for p in candidates
        if p.is_file() and _is_source_archive(p) and not _is_vendor_archive(p)
    )
    for arc in archives:
        rel = arc.relative_to(pkg_dir)
        digest.update(f"{rel} {arc.stat().st_size}\n".encode("utf-8"))

    if shutil.which("rpm"):
        proc = subprocess.run(
            ["rpm", "-q", "golang", "go-vendor-tools", "cargo", "rust-packaging"],
            capture_output=True,
            text=True,
            check=False,
        )
        digest.update(proc.stdout.encode("utf-8"))
    return digest.hexdigest()[:16]


def ensure_archive(src_file: Path) -> None:
    """Verify archive magic bytes so HTML error pages fail fast."""
    magic = src_file.read_bytes()[:5]
    valid = (
        magic[:2] == b"\x1f\x8b"
        or magic[:3] == b"BZh"
        or magic[:5] == b"\xfd7zXZ"
        or magic[:4] in (b"PK\x03\x04", b"ustar")
        or magic[:4] == b"\x28\xb5\x2f\xfd"
    )
    if valid:
        return
    head = src_file.read_bytes()[:120].decode("utf-8", "replace").strip()
    raise VendorError(
        f"{src_file} is not an archive (spectool saved an error page?): {head!r}"
    )


def check_prep_topdir(spec_path: Path, top: str | None) -> None:
    """Verify Source0 top-level directory matches %setup/%autosetup -n."""
    spec_text = spec_path.read_text(encoding="utf-8")
    match = re.search(r"^%(?:auto)?setup\b(.*)$", spec_text, re.M)
    if not match or not top or top == "." or "-c" in match.group(1).split():
        return

    macros: dict[str, str] = {"name": spec_path.stem}
    for tag_name, tag_val in re.findall(r"^%global\s+(\w+)\s+(\S+)", spec_text, re.M):
        macros.setdefault(tag_name, tag_val)
    for tag_name in ("Version", "Name"):
        hit = re.search(rf"^{tag_name}:\s+(\S+)", spec_text, re.M)
        if hit:
            macros.setdefault(tag_name.lower(), hit.group(1))

    n_arg = re.search(r"(?:^|\s)-n\s+(\S+)", match.group(1))
    want = n_arg.group(1) if n_arg else "%{name}-%{version}"
    want = re.sub(r"%\{(\w+)\}", lambda mm: macros.get(mm.group(1), mm.group(0)), want)
    if "%{" in want:
        return
    if want != str(top):
        raise VendorError(
            f"Source0 topdir is '{top}' but %setup cds into '{want}' "
            f"— fix the -n argument (e.g. -n {top})"
        )


def git_source_blocks(config_text: str) -> str:
    """Extract [source.\"git+...\"] replacement blocks from cargo vendor output."""
    if not config_text.strip():
        return ""
    paras = [
        p
        for p in re.split(r"\n\s*\n", config_text.strip())
        if '[source."git+' in p
    ]
    return "\n\n".join(paras) + "\n\n" if paras else ""


def drop_unvendored_git_patches(ws: Path) -> bool:
    """Drop [patch.crates-io] git entries for unvendored crates."""
    dropped = False
    vendor_root = ws / "vendor-deps"
    for cargo_toml in ws.rglob("Cargo.toml"):
        if any(part.startswith("vendor") for part in cargo_toml.relative_to(ws).parts[:-1]):
            continue
        text = cargo_toml.read_text(encoding="utf-8")
        if "\n[patch.crates-io]" not in text and not text.startswith("[patch.crates-io]"):
            continue
        out: list[str] = []
        in_patch = False
        for line in text.splitlines(keepends=True):
            if line.startswith("[patch.crates-io]"):
                in_patch = True
            elif line.startswith("["):
                in_patch = False
            if in_patch:
                match = re.match(r"([A-Za-z0-9_-]+)\s*=\s*\{\s*git", line)
                if match:
                    crate = match.group(1)
                    vendored = (vendor_root / crate).is_dir() or bool(
                        list(vendor_root.glob(f"{crate}-[0-9]*"))
                    )
                    if not vendored:
                        dropped = True
                        continue
            out.append(line)
        new_text = "".join(out)
        if new_text != text:
            cargo_toml.write_text(new_text, encoding="utf-8")
    return dropped


def _http_get(url: str, tries: int = 4, timeout: int = 600) -> bytes:
    last_exc: Exception | None = None
    for attempt in range(1, tries + 1):
        try:
            with open_url(url, headers={"User-Agent": "rpm-vendor"}, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt < tries:
                time.sleep(10 * attempt)
    raise VendorError(f"GET {url} failed: {last_exc}")


def _extract_members(tf: tarfile.TarFile, dest: Path, strip: int) -> None:
    members = tf.getmembers()
    if strip:
        kept = []
        for member in members:
            parts = member.name.split("/")
            if len(parts) > strip:
                member.name = "/".join(parts[strip:])
                kept.append(member)
        members = kept
    try:
        tf.extractall(dest, members=members, filter="tar")
    except TypeError:
        tf.extractall(dest, members=members)


def _untar(path: Path, dest: Path, strip: int = 0) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    try:
        with tarfile.open(path, "r:*") as tf:
            _extract_members(tf, dest, strip)
        return
    except tarfile.ReadError:
        pass
    cmd = ["tar", "-xf", str(path), "-C", str(dest)]
    if strip:
        cmd.append(f"--strip-components={strip}")
    subprocess.run(cmd, check=True)


def _tar_first_top(archive: Path) -> str:
    try:
        with tarfile.open(archive, "r:*") as tf:
            members = tf.getmembers()
        if not members:
            return ""
        return members[0].name.lstrip("./").split("/")[0]
    except tarfile.ReadError:
        out = subprocess.run(
            ["tar", "-tf", str(archive)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        lines = [line for line in out.splitlines() if line.strip()]
        return lines[0].lstrip("./").split("/")[0] if lines else ""


def _strip_single_top(dest: Path) -> None:
    entries = [p for p in dest.iterdir() if p.name not in ("", ".")]
    if len(entries) == 1 and entries[0].is_dir():
        sole = entries[0]
        for child in list(sole.iterdir()):
            shutil.move(str(child), str(dest / child.name))
        sole.rmdir()


def _repack_dir(dir_path: Path, archive: Path) -> None:
    name = archive.name
    if name.endswith((".tar.gz", ".tgz", ".crate")):
        mode = "w:gz"
    elif name.endswith(".tar.xz"):
        mode = "w:xz"
    elif name.endswith(".tar.bz2"):
        mode = "w:bz2"
    else:
        mode = "w"
    with tarfile.open(archive, mode) as tf:
        tf.add(str(dir_path), arcname=dir_path.name)


def _spectool_get(spec_path: Path, pkg_dir: Path) -> tuple[str, Path]:
    subprocess.run(["spectool", "-g", spec_path.name], cwd=pkg_dir, check=True)
    lf = subprocess.run(
        ["spectool", "--lf", spec_path.name],
        cwd=pkg_dir,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    url = lf.splitlines()[0].split()[1]
    src_file = pkg_dir / Path(url.split("#")[0]).name
    ensure_archive(src_file)
    return url, src_file


def _fetch_submodules(tree: Path, source0_url: str) -> bool:
    gm = tree / ".gitmodules"
    if not gm.is_file():
        return False
    match = re.match(r"https://github\.com/([^/]+/[^/]+)", source0_url)
    if not match:
        return False
    super_repo = match.group(1)
    tag = Path(source0_url.split("#")[0]).name
    for ext in (".tar.gz", ".tgz", ".tar.xz", ".zip"):
        if tag.endswith(ext):
            tag = tag[: -len(ext)]
            break
    entries = subprocess.run(
        ["git", "config", "-f", str(gm), "--list"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    changed = False
    for line in entries.splitlines():
        key, _sep, sm_url = line.partition("=")
        if not (key.startswith("submodule.") and key.endswith(".url") and sm_url):
            continue
        name = key[len("submodule.") : -len(".url")]
        path = subprocess.run(
            ["git", "config", "-f", str(gm), "--get", f"submodule.{name}.path"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if not sm_url.startswith("https://github.com/"):
            continue
        repo = sm_url[len("https://github.com/") :]
        if repo.endswith(".git"):
            repo = repo[:-4]
        api = (
            f"https://api.github.com/repos/{super_repo}/contents/"
            f"{urllib.parse.quote(path)}?ref={urllib.parse.quote(tag)}"
        )
        sha = json.loads(_http_get(api).decode("utf-8")).get("sha", "")
        if not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
            raise VendorError(f"no pinned sha for submodule {path} at {tag}")
        dest = tree / path
        shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True)
        fd, tmp_name = tempfile.mkstemp(prefix="vendor-sm-")
        os.close(fd)
        tmp_arc = Path(tmp_name)
        try:
            tmp_arc.write_bytes(_http_get(f"https://github.com/{repo}/archive/{sha}.tar.gz"))
            _untar(tmp_arc, dest, strip=1)
        finally:
            tmp_arc.unlink(missing_ok=True)
        changed = True
    return changed


def _zon_urls(scope_dir: Path, mode: str) -> list[tuple[str, str, str]]:
    if mode == "root":
        zons = [scope_dir / "build.zig.zon"]
    else:
        zons = [p for p in scope_dir.rglob("build.zig.zon") if "zig-pkg" not in p.parts]
    out: list[tuple[str, str, str]] = []
    for zon in zons:
        if not zon.is_file():
            continue
        text = zon.read_text(errors="replace")
        for match in ZON_RE.finditer(text):
            url = match.group(1)
            if url.startswith("git+"):
                repo, _sep, commit = url[4:].partition("#")
                out.append((repo, commit or "-", match.group(2)))
            else:
                out.append((url, "-", match.group(2)))
    return out


def _fetch_zig_closure(src_tree: Path, pkg_dir: Path) -> str:
    store = pkg_dir / "zig-pkg"
    shutil.rmtree(store, ignore_errors=True)
    store.mkdir()
    queue = _zon_urls(src_tree, "tree")
    done: set[str] = set()
    while True:
        new = False
        for url, commit, zhash in sorted(set(queue)):
            if url in done:
                continue
            done.add(url)
            new = True
            dep_dir = store / zhash
            if dep_dir.is_dir():
                continue
            dep_dir.mkdir()
            if commit != "-":
                tmpg = dep_dir / "tmpg"
                tmpg.mkdir()
                subprocess.run(["git", "init", "-q", str(tmpg)], check=True)
                subprocess.run(
                    ["git", "-c", "http.version=HTTP/1.1", "fetch", "-q", "--depth", "1", url, commit],
                    cwd=tmpg,
                    check=True,
                )
                subprocess.run(["git", "checkout", "-q", "FETCH_HEAD"], cwd=tmpg, check=True)
                shutil.rmtree(tmpg / ".git")
                for child in list(tmpg.iterdir()):
                    shutil.move(str(child), str(dep_dir / child.name))
                tmpg.rmdir()
            else:
                fd, tmp_name = tempfile.mkstemp(prefix="zon-cache-")
                os.close(fd)
                tmp = Path(tmp_name)
                try:
                    tmp.write_bytes(_http_get(url))
                    if zipfile.is_zipfile(tmp):
                        with zipfile.ZipFile(tmp) as zf:
                            zf.extractall(dep_dir)
                        _strip_single_top(dep_dir)
                    else:
                        _untar(tmp, dep_dir, strip=1)
                finally:
                    tmp.unlink(missing_ok=True)
            queue += _zon_urls(dep_dir, "root")
        if not new:
            break
    if not any(store.iterdir()):
        raise VendorError("zig-pkg store is empty")
    subprocess.run(["tar", "--zstd", "-cf", "zig-pkg.tar.zst", "zig-pkg"], cwd=pkg_dir, check=True)
    shutil.rmtree(store)
    return "zig-pkg.tar.zst"


def _vendor_go(spec_path: Path, pkg_dir: Path) -> list[str]:
    _ignored, src_file = _spectool_get(spec_path, pkg_dir)
    check_prep_topdir(spec_path, _tar_first_top(src_file))
    cmd = ["go_vendor_archive", "create"]
    if (pkg_dir / "go-vendor-tools.toml").is_file():
        cmd += ["--config", "go-vendor-tools.toml"]
    env = {**os.environ, "GOTOOLCHAIN": "local+auto"}
    subprocess.run(cmd + [spec_path.name], cwd=pkg_dir, check=True, env=env)
    return [p.name for p in sorted(pkg_dir.glob("*-vendor.tar.*"))]


def _vendor_cargo(spec_path: Path, spec_text: str, pkg_dir: Path) -> list[str]:
    url, src_file = _spectool_get(spec_path, pkg_dir)
    _untar(src_file, pkg_dir)
    top = _tar_first_top(src_file)
    src_tree = pkg_dir / top if top and (pkg_dir / top).is_dir() else pkg_dir
    check_prep_topdir(spec_path, top if src_tree != pkg_dir else None)

    changed = _fetch_submodules(src_tree, url)
    artifacts: list[str] = []
    if ZIGSRC_RE.search(spec_text):
        artifacts.append(_fetch_zig_closure(src_tree, pkg_dir))

    ws = src_tree
    if not (ws / "Cargo.toml").is_file():
        for sub in sorted(ws.iterdir()):
            if (sub / "Cargo.toml").is_file() and (sub / "Cargo.lock").is_file():
                ws = sub
                break
    proc = subprocess.run(
        ["cargo", "vendor", "--locked", "vendor-deps"],
        cwd=ws,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        proc = subprocess.run(
            ["cargo", "vendor", "vendor-deps"],
            cwd=ws,
            capture_output=True,
            text=True,
            check=False,
        )
    if proc.returncode != 0:
        raise VendorError(f"cargo vendor failed: {proc.stderr.strip()}")

    if drop_unvendored_git_patches(ws):
        changed = True
    if changed and src_tree != pkg_dir:
        _repack_dir(src_tree, src_file)

    vendor_deps = pkg_dir / "vendor-deps"
    shutil.rmtree(vendor_deps, ignore_errors=True)
    shutil.move(str(ws / "vendor-deps"), str(vendor_deps))
    (vendor_deps / "git-sources.conf").write_text(
        git_source_blocks(proc.stdout),
        encoding="utf-8",
    )
    subprocess.run(
        ["tar", "--zstd", "-cf", "vendor.tar.zst", "vendor-deps"],
        cwd=pkg_dir,
        check=True,
    )
    shutil.rmtree(vendor_deps)
    if src_tree != pkg_dir:
        shutil.rmtree(src_tree, ignore_errors=True)
    artifacts.insert(0, "vendor.tar.zst")
    return artifacts


def _vendor_zig(spec_path: Path, pkg_dir: Path) -> list[str]:
    url, src_file = _spectool_get(spec_path, pkg_dir)
    _untar(src_file, pkg_dir)
    top = _tar_first_top(src_file)
    src_tree = pkg_dir / top if top and (pkg_dir / top).is_dir() else pkg_dir
    check_prep_topdir(spec_path, top if src_tree != pkg_dir else None)
    _fetch_submodules(src_tree, url)
    artifact = _fetch_zig_closure(src_tree, pkg_dir)
    if src_tree != pkg_dir:
        shutil.rmtree(src_tree, ignore_errors=True)
    return [artifact]


def run_module(module: AnsibleModule) -> dict[str, Any]:
    repo_dir = Path(module.params["repo_dir"]).resolve()
    package = module.params["package"]
    force = module.params["force"]

    pkg_dir = repo_dir / "packages" / package
    if not pkg_dir.is_dir():
        raise VendorError(f"Package directory not found: {pkg_dir}")
    specs = sorted(pkg_dir.glob("*.spec"))
    if not specs:
        raise VendorError(f"No .spec file found in {pkg_dir}")
    spec_path = specs[0]
    spec_text = spec_path.read_text(encoding="utf-8")

    ecosystem = detect_ecosystem(spec_text)
    expected = expected_archives(spec_text)
    if ecosystem == "none" or not expected:
        return {
            "changed": False,
            "ecosystem": "none",
            "skipped": True,
            "artifacts": [],
            "fingerprint": "",
        }

    fingerprint = compute_fingerprint(spec_path, pkg_dir)
    ok_file = pkg_dir / ".vendor-ok"
    present = all(any(pkg_dir.glob(glob_pat)) for glob_pat in expected)
    existing_artifacts = [
        p.name for glob_pat in expected for p in sorted(pkg_dir.glob(glob_pat))
    ]
    if (
        not force
        and ok_file.is_file()
        and ok_file.read_text(encoding="utf-8").strip() == fingerprint
        and present
    ):
        return {
            "changed": False,
            "ecosystem": ecosystem,
            "skipped": True,
            "artifacts": existing_artifacts,
            "fingerprint": fingerprint,
        }

    if module.check_mode:
        return {
            "changed": True,
            "ecosystem": ecosystem,
            "skipped": False,
            "artifacts": existing_artifacts,
            "fingerprint": fingerprint,
        }

    if ecosystem == "go":
        artifacts = _vendor_go(spec_path, pkg_dir)
    elif ecosystem == "rust":
        artifacts = _vendor_cargo(spec_path, spec_text, pkg_dir)
    else:
        artifacts = _vendor_zig(spec_path, pkg_dir)

    for artifact in artifacts:
        if not (pkg_dir / artifact).is_file():
            raise VendorError(f"expected {artifact} in {pkg_dir} but it is missing")

    new_fp = compute_fingerprint(spec_path, pkg_dir)
    ok_file.write_text(f"{new_fp}\n", encoding="utf-8")
    return {
        "changed": True,
        "ecosystem": ecosystem,
        "skipped": False,
        "artifacts": artifacts,
        "fingerprint": new_fp,
    }


def main() -> None:
    module = AnsibleModule(
        argument_spec={
            "repo_dir": {"type": "path", "required": True},
            "package": {"type": "str", "required": True},
            "force": {"type": "bool", "required": False, "default": False},
            "stats": {"type": "bool", "required": False, "default": False},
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
