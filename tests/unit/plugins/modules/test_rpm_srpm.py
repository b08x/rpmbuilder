from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import ansible.module_utils.basic as ansible_basic
import pytest

from plugins.modules import rpm_srpm


def _exec_module(
    args: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, dict[str, Any]]:
    payload = json.dumps({"ANSIBLE_MODULE_ARGS": args}).encode("utf-8")
    monkeypatch.setattr(ansible_basic, "_ANSIBLE_ARGS", payload)
    with pytest.raises(SystemExit) as exc_info:
        rpm_srpm.main()
    out = capsys.readouterr().out
    return int(exc_info.value.code), json.loads(out)


def test_rpm_srpm_check_mode_reports_planned(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / ".copr").mkdir()
    (tmp_path / ".copr" / "Makefile").write_text("srpm:\n\t@true\n", encoding="utf-8")
    pkg = tmp_path / "packages" / "demo"
    pkg.mkdir(parents=True)
    (pkg / "demo.spec").write_text("Name: demo\n", encoding="utf-8")

    rc, res = _exec_module(
        {
            "repo_dir": str(tmp_path),
            "packages": ["demo"],
            "outdir": str(tmp_path / "out"),
            "_ansible_check_mode": True,
        },
        monkeypatch,
        capsys,
    )
    assert rc == 0
    assert res["changed"] is True
    assert len(res["srpms"]) == 1
    assert res["srpms"][0]["package"] == "demo"
    assert res["srpms"][0]["planned"] is True


def test_rpm_srpm_builds_via_makefile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / ".copr").mkdir()
    (tmp_path / ".copr" / "Makefile").write_text("srpm:\n\t@true\n", encoding="utf-8")
    pkg = tmp_path / "packages" / "demo"
    pkg.mkdir(parents=True)
    (pkg / "demo.spec").write_text("Name: demo\n", encoding="utf-8")
    outdir = tmp_path / "out"

    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        (outdir / "demo-1.0.0-1.fc43.src.rpm").write_bytes(b"srpm")
        return subprocess.CompletedProcess(cmd, 0, stdout="Wrote srpm\n", stderr="")

    monkeypatch.setattr(rpm_srpm.shutil, "which", lambda _name: "/usr/bin/make")
    monkeypatch.setattr(rpm_srpm.subprocess, "run", fake_run)

    rc, res = _exec_module(
        {
            "repo_dir": str(tmp_path),
            "packages": ["demo"],
            "outdir": str(outdir),
        },
        monkeypatch,
        capsys,
    )
    assert rc == 0
    assert res["changed"] is True
    assert len(calls) == 1
    assert "srpm" in calls[0]
    assert res["srpms"][0]["srpm_path"].endswith("demo-1.0.0-1.fc43.src.rpm")


def test_rpm_srpm_missing_makefile_and_failed_build(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc, res = _exec_module({"repo_dir": str(tmp_path)}, monkeypatch, capsys)
    assert rc == 1
    assert "Makefile not found" in res["msg"]

    (tmp_path / ".copr").mkdir()
    (tmp_path / ".copr" / "Makefile").write_text("srpm:\n\t@false\n", encoding="utf-8")
    pkg = tmp_path / "packages" / "demo"
    pkg.mkdir(parents=True)
    (pkg / "demo.spec").write_text("Name: demo\n", encoding="utf-8")

    monkeypatch.setattr(rpm_srpm.shutil, "which", lambda _name: "/usr/bin/make")
    monkeypatch.setattr(
        rpm_srpm.subprocess,
        "run",
        lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 2, stdout="", stderr="make failed"),
    )
    rc2, res2 = _exec_module(
        {"repo_dir": str(tmp_path), "packages": ["demo"], "outdir": str(tmp_path / "out")},
        monkeypatch,
        capsys,
    )
    assert rc2 == 1
    assert "SRPM build failed" in res2["msg"]
