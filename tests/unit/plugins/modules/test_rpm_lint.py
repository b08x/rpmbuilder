from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import ansible.module_utils.basic as ansible_basic
import pytest

from plugins.modules import rpm_lint


def _exec_module(
    args: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, dict[str, Any]]:
    payload = json.dumps({"ANSIBLE_MODULE_ARGS": args}).encode("utf-8")
    monkeypatch.setattr(ansible_basic, "_ANSIBLE_ARGS", payload)
    with pytest.raises(SystemExit) as exc_info:
        rpm_lint.main()
    out = capsys.readouterr().out
    return int(exc_info.value.code), json.loads(out)


def test_rpm_lint_per_spec_and_filters_vendor_url(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    alpha = tmp_path / "packages" / "alpha"
    beta = tmp_path / "packages" / "beta"
    alpha.mkdir(parents=True)
    beta.mkdir(parents=True)
    (alpha / "alpha.spec").write_text("Name: alpha\n", encoding="utf-8")
    (beta / "beta.spec").write_text("Name: beta\n", encoding="utf-8")

    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout=(
                "alpha.spec: W: invalid-url Source1: https://example.com/vendor.tar.zst\n"
                "0 packages and 1 specfiles checked; 0 errors, 1 warnings.\n"
            ),
            stderr="",
        )

    monkeypatch.setattr(rpm_lint.shutil, "which", lambda _name: "/usr/bin/rpmlint")
    monkeypatch.setattr(rpm_lint.subprocess, "run", fake_run)

    rc, res = _exec_module(
        {"repo_dir": str(tmp_path), "_ansible_check_mode": True},
        monkeypatch,
        capsys,
    )
    assert rc == 0
    assert res["changed"] is False
    assert res["failed_packages"] == []
    assert len(calls) == 2
    assert all(len(cmd) == 2 for cmd in calls)
    assert "vendor.tar" not in res["results"][0]["output"]
    assert res["results"][0]["warnings"] == []


def test_rpm_lint_fails_on_error_line_and_missing_spec(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    alpha = tmp_path / "packages" / "alpha"
    alpha.mkdir(parents=True)
    (alpha / "alpha.spec").write_text("Name: alpha\n", encoding="utf-8")

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout="alpha.spec: E: summary-too-long\n",
            stderr="",
        )

    monkeypatch.setattr(rpm_lint.shutil, "which", lambda _name: "/usr/bin/rpmlint")
    monkeypatch.setattr(rpm_lint.subprocess, "run", fake_run)

    rc, res = _exec_module(
        {"repo_dir": str(tmp_path), "packages": ["alpha", "missing_pkg"]},
        monkeypatch,
        capsys,
    )
    assert rc == 1
    assert res["failed"] is True
    assert res["failed_packages"] == ["missing_pkg", "alpha"]


def test_rpm_lint_missing_binary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(rpm_lint.shutil, "which", lambda _name: None)
    rc, res = _exec_module({"repo_dir": str(tmp_path)}, monkeypatch, capsys)
    assert rc == 1
    assert "rpmlint" in res["msg"]
