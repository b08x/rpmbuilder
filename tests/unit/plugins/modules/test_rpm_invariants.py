from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import ansible.module_utils.basic as ansible_basic
import pytest

from plugins.modules import rpm_invariants

VALID_SPEC = """\
Name:           demo
Version:        1.2.3
Release:        1%{?dist}
Summary:        Demo package
License:        MIT
URL:            https://example.com
Source0:        https://example.com/%{name}-%{version}.tar.gz

%description
Demo package.

%changelog
* Mon Jan 01 2024 Packager <packager@example.com> - 1.2.3-1
- Initial package
"""


def _init_git_repo(repo: Path) -> None:
    subprocess.run(["git", "init", str(repo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)


def _exec_module(
    args: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, dict[str, Any]]:
    payload = json.dumps({"ANSIBLE_MODULE_ARGS": args}).encode("utf-8")
    monkeypatch.setattr(ansible_basic, "_ANSIBLE_ARGS", payload)
    with pytest.raises(SystemExit) as exc_info:
        rpm_invariants.main()
    out = capsys.readouterr().out
    return int(exc_info.value.code), json.loads(out)


def test_rpm_invariants_passes_valid_repo(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _init_git_repo(tmp_path)
    pkg = tmp_path / "packages" / "demo"
    pkg.mkdir(parents=True)
    (pkg / "demo.spec").write_text(VALID_SPEC, encoding="utf-8")
    (pkg / "upstream").write_text("owner/demo\n", encoding="utf-8")
    (pkg / "helper.sh").write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "packages/demo"], check=True, capture_output=True)

    rc, res = _exec_module(
        {"repo_dir": str(tmp_path), "check_templates": False, "_ansible_check_mode": True},
        monkeypatch,
        capsys,
    )
    assert rc == 0
    assert res["changed"] is False
    assert all(res["checks"].values())
    assert res["violations"] == []


def test_rpm_invariants_detects_archive_cargo_zig_and_spec_violations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _init_git_repo(tmp_path)
    pkg = tmp_path / "packages" / "badpkg"
    pkg.mkdir(parents=True)
    bad_spec = """\
Name:           wrongname
Version:        1.0.0
Release:        1%{?dist}
Summary:        Bad package
License:        MIT
URL:            https://example.com
Source0:        https://example.com/app.tar.gz
Source1:        zig-pkg.tar.zst

%prep
%cargo_prep -v vendor

%build
zig build

%changelog
* Tue Jan 01 2024 Packager <packager@example.com> - 0.9.0-1
- Wrong date and version
"""
    (pkg / "badpkg.spec").write_text(bad_spec, encoding="utf-8")
    (pkg / "upstream").write_text("invalid-upstream-format\n", encoding="utf-8")
    (pkg / "committed.tar.gz").write_bytes(b"archive")
    (pkg / "badscript.sh").write_text("#!/bin/sh\nif then fi\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "packages/badpkg"], check=True, capture_output=True)

    rc, res = _exec_module(
        {"repo_dir": str(tmp_path), "check_templates": False},
        monkeypatch,
        capsys,
    )
    assert rc == 1
    assert res["failed"] is True
    assert res["checks"]["archives"] is False
    assert res["checks"]["shell_syntax"] is False
    assert res["checks"]["cargo_prep"] is False
    assert res["checks"]["zig_build"] is False
    assert res["checks"]["packages"] is False
    messages = "\n".join(v["message"] for v in res["violations"])
    assert "committed archive" in messages
    assert "vendor-deps" in messages
    assert "--system" in messages
    assert "!= directory name" in messages
    assert "changelog weekday" in messages
    assert "invalid upstream" in messages


def test_rpm_invariants_detects_extensionless_binary_and_template_placeholder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _init_git_repo(tmp_path)
    pkg = tmp_path / "packages" / "demo"
    pkg.mkdir(parents=True)
    (pkg / "demo.spec").write_text(VALID_SPEC, encoding="utf-8")
    (pkg / "payloadbin").write_bytes(b"\x1f\x8b\x08\x00\x00\x00\x00\x00")
    tpl_dir = tmp_path / "templates"
    tpl_dir.mkdir(parents=True)
    (tpl_dir / "broken.spec.tpl").write_text(
        VALID_SPEC.replace("Demo package", "__UNKNOWN_TOKEN__"),
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(tmp_path), "add", "packages/demo"], check=True, capture_output=True)

    rc, res = _exec_module(
        {"repo_dir": str(tmp_path), "check_templates": True},
        monkeypatch,
        capsys,
    )
    assert rc == 1
    assert res["checks"]["binaries"] is False
    assert res["checks"]["templates"] is False
