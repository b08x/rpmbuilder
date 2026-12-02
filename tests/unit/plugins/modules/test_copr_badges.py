from __future__ import annotations

import gzip
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import ansible.module_utils.basic as ansible_basic
import pytest

from plugins.module_utils import copr_api, repo as repo_utils
from plugins.modules import copr_badges


class _FakeMonitorProxy:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def monitor(self, ownername: str, projectname: str) -> dict[str, Any]:
        _unused = (ownername, projectname)
        return dict(self._payload)


class _FakeClient:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.monitor_proxy = _FakeMonitorProxy(payload)


def _exec_module(
    args: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, dict[str, Any]]:
    payload = json.dumps({"ANSIBLE_MODULE_ARGS": args}).encode("utf-8")
    monkeypatch.setattr(ansible_basic, "_ANSIBLE_ARGS", payload)
    with pytest.raises(SystemExit) as exc_info:
        copr_badges.main()
    out = capsys.readouterr().out
    return int(exc_info.value.code), json.loads(out)


def _seed_repo(tmp_path: Path) -> None:
    pkg_dir = tmp_path / "packages" / "ripgrep"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / "ripgrep.spec").write_text(
        "Name: ripgrep\nURL: https://github.com/BurntSushi/ripgrep\n",
        encoding="utf-8",
    )
    badges_dir = tmp_path / "badges"
    badges_dir.mkdir()
    (badges_dir / "stale.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / "README.md").write_text(
        "# Packages\n\n"
        "<!-- chroot-badges begin -->\n<!-- chroot-badges end -->\n\n"
        "<!-- package-badges begin -->\n<!-- package-badges end -->\n\n"
        "<!-- build-status begin -->\n<!-- build-status end -->\n",
        encoding="utf-8",
    )


def _monitor_payload() -> dict[str, Any]:
    return {
        "packages": [
            {
                "name": "ripgrep",
                "chroots": {
                    "fedora-43-x86_64": {
                        "state": "succeeded",
                        "pkg_version": "14.1.1-1.fc43",
                        "build_id": 200,
                    }
                },
            },
            {
                "name": "bat",
                "chroots": {
                    "fedora-43-x86_64": {
                        "state": "failed",
                        "pkg_version": "0.25.0-1.fc43",
                        "build_id": 201,
                    }
                },
            },
        ]
    }


def _mock_env(monkeypatch: pytest.MonkeyPatch, client: _FakeClient) -> None:
    monkeypatch.setattr(copr_api, "create_copr_client", lambda _cfg=None: client)
    monkeypatch.setattr(
        repo_utils,
        "parse_git_remote",
        lambda **_kwargs: {
            "git_host": "github.com",
            "git_owner": "alice",
            "git_repo": "fedora-packages",
            "git_repo_clean": "fedora-packages",
            "git_raw_base": "https://raw.githubusercontent.com",
            "git_web_base": "https://github.com",
        },
    )

    def fake_http_get(url: str, _tries: int = 3) -> bytes:
        if "repomd.xml" in url:
            return b'<data type="primary"><location href="repodata/primary.xml.gz"/></data>'
        if "primary.xml.gz" in url:
            xml = (
                b'<metadata><package><name>bat</name>'
                b'<version epoch="0" ver="0.24.0" rel="1.fc43"/></package></metadata>'
            )
            return gzip.compress(xml)
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(copr_badges, "_http_get", fake_http_get)


def test_copr_badges_writes_jsons_prunes_stale_and_updates_readme(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _seed_repo(tmp_path)
    _mock_env(monkeypatch, _FakeClient(_monitor_payload()))

    rc, res = _exec_module(
        {"repo_dir": str(tmp_path), "owner": "alice", "project": "pkgs"},
        monkeypatch,
        capsys,
    )
    assert rc == 0
    assert res["changed"] is True
    assert res["readme_updated"] is True
    assert res["pruned_files"] == ["stale.json"]
    assert not (tmp_path / "badges" / "stale.json").exists()
    assert (tmp_path / "badges" / "packages.json").is_file()
    assert (tmp_path / "badges" / "ripgrep.json").is_file()
    assert (tmp_path / "badges" / "bat.json").is_file()

    bat_json = json.loads((tmp_path / "badges" / "bat.json").read_text(encoding="utf-8"))
    assert bat_json["color"] == "red"
    assert bat_json["message"] == "v0.24.0 → v0.25.0"

    readme = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "### :x: build failures" in readme
    assert "0.24.0 → 0.25.0" in readme


def test_copr_badges_check_mode_and_timestamp_preservation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _seed_repo(tmp_path)
    _mock_env(monkeypatch, _FakeClient(_monitor_payload()))

    rc_chk, res_chk = _exec_module(
        {
            "repo_dir": str(tmp_path),
            "owner": "alice",
            "project": "pkgs",
            "_ansible_check_mode": True,
        },
        monkeypatch,
        capsys,
    )
    assert rc_chk == 0
    assert res_chk["changed"] is True
    assert (tmp_path / "badges" / "stale.json").exists()
    assert not (tmp_path / "badges" / "packages.json").exists()

    # Apply once, then run again with a later timestamp -> unchanged
    _exec_module(
        {"repo_dir": str(tmp_path), "owner": "alice", "project": "pkgs"},
        monkeypatch,
        capsys,
    )

    class _FakeDatetime(datetime):
        @classmethod
        def now(cls, tz: timezone | None = None) -> datetime:
            return datetime(2030, 1, 2, 3, 4, tzinfo=tz)

    monkeypatch.setattr(copr_badges, "datetime", _FakeDatetime)
    rc2, res2 = _exec_module(
        {"repo_dir": str(tmp_path), "owner": "alice", "project": "pkgs"},
        monkeypatch,
        capsys,
    )
    assert rc2 == 0
    assert res2["changed"] is False
    assert res2["readme_updated"] is False
