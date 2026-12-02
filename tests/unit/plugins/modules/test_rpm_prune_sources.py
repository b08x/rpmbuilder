from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import ansible.module_utils.basic as ansible_basic
import pytest

from plugins.modules import rpm_prune_sources

SPEC_CONTENT = """\
Name:           demo
Version:        2.0.0
Release:        1%{?dist}
Summary:        Demo
License:        MIT
Source0:        https://example.com/%{name}-%{version}.tar.gz
Source1:        https://github.com/org/app/releases/latest/download/app-linux.tar.zst

%description
Demo.
"""


def _exec_module(
    args: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, dict[str, Any]]:
    payload = json.dumps({"ANSIBLE_MODULE_ARGS": args}).encode("utf-8")
    monkeypatch.setattr(ansible_basic, "_ANSIBLE_ARGS", payload)
    with pytest.raises(SystemExit) as exc_info:
        rpm_prune_sources.main()
    out = capsys.readouterr().out
    return int(exc_info.value.code), json.loads(out)


def _setup_fixture(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    demo = tmp_path / "packages" / "demo"
    demo.mkdir(parents=True)
    (demo / "demo.spec").write_text(SPEC_CONTENT, encoding="utf-8")
    keep = demo / "demo-2.0.0.tar.gz"
    stale = demo / "demo-1.0.0.tar.gz"
    volatile = demo / "app-linux.tar.zst"
    keep.write_bytes(b"keep")
    stale.write_bytes(b"stale")
    volatile.write_bytes(b"volatile")

    phantom = tmp_path / "packages" / "phantom"
    phantom.mkdir(parents=True)
    (phantom / "old.tar.xz").write_bytes(b"phantom")
    return keep, stale, volatile, phantom


def test_rpm_prune_sources_check_mode_does_not_delete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    keep, stale, volatile, phantom = _setup_fixture(tmp_path)

    rc, res = _exec_module(
        {"repo_dir": str(tmp_path), "_ansible_check_mode": True},
        monkeypatch,
        capsys,
    )
    assert rc == 0
    assert res["changed"] is True
    assert res["removed_files"] == []
    assert res["removed_dirs"] == []
    assert str(stale) in res["would_remove"]
    assert str(volatile) in res["would_remove"]
    assert str(keep) not in res["would_remove"]
    assert str(phantom) in res["would_remove_dirs"]
    assert stale.exists()
    assert volatile.exists()
    assert phantom.exists()


def test_rpm_prune_sources_removes_stale_volatile_and_phantom(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    keep, stale, volatile, phantom = _setup_fixture(tmp_path)

    rc, res = _exec_module({"repo_dir": str(tmp_path)}, monkeypatch, capsys)
    assert rc == 0
    assert res["changed"] is True
    assert str(stale) in res["removed_files"]
    assert str(volatile) in res["removed_files"]
    assert str(phantom) in res["removed_dirs"]
    assert keep.exists()
    assert not stale.exists()
    assert not volatile.exists()
    assert not phantom.exists()

    rc2, res2 = _exec_module({"repo_dir": str(tmp_path)}, monkeypatch, capsys)
    assert rc2 == 0
    assert res2["changed"] is False
    assert res2["removed_files"] == []
    assert res2["removed_dirs"] == []
