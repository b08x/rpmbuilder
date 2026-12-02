from __future__ import annotations

import json
from typing import Any

import ansible.module_utils.basic as ansible_basic
import pytest

from plugins.module_utils import copr_api
from plugins.modules import copr_prune_builds


class _FakeBuildProxy:
    def __init__(self, builds: list[dict[str, Any]]) -> None:
        self._builds = builds
        self.deleted: list[int] = []

    def get_list(self, ownername: str, projectname: str) -> list[dict[str, Any]]:
        _unused = (ownername, projectname)
        return list(self._builds)

    def delete(self, build_id: int) -> None:
        self.deleted.append(build_id)


class _FakeClient:
    def __init__(self, builds: list[dict[str, Any]]) -> None:
        self.build_proxy = _FakeBuildProxy(builds)


def _exec_module(
    args: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, dict[str, Any]]:
    payload = json.dumps({"ANSIBLE_MODULE_ARGS": args}).encode("utf-8")
    monkeypatch.setattr(ansible_basic, "_ANSIBLE_ARGS", payload)
    with pytest.raises(SystemExit) as exc_info:
        copr_prune_builds.main()
    out = capsys.readouterr().out
    return int(exc_info.value.code), json.loads(out)


def _sample_builds() -> list[dict[str, Any]]:
    return [
        {"id": 10, "package_name": "alpha", "state": "running"},
        {"id": 9, "package_name": "alpha", "state": "succeeded"},
        {"id": 8, "package_name": "alpha", "state": "failed"},
        {"id": 7, "package_name": "alpha", "state": "succeeded"},
        {"id": 6, "package_name": "beta", "state": "succeeded"},
        {"id": 5, "package_name": "beta", "state": "succeeded"},
    ]


def test_copr_prune_builds_keeps_newest_and_inflight(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = _FakeClient(_sample_builds())
    monkeypatch.setattr(copr_api, "create_copr_client", lambda _cfg=None: client)

    rc, res = _exec_module(
        {"owner": "alice", "project": "pkgs", "keep_per_package": 1},
        monkeypatch,
        capsys,
    )
    assert rc == 0
    assert res["changed"] is True
    assert res["inflight_build_ids"] == [10]
    assert res["kept_build_ids"] == [9, 6]
    assert res["deleted_build_ids"] == [8, 7, 5]
    assert client.build_proxy.deleted == [8, 7, 5]


def test_copr_prune_builds_check_mode_does_not_delete(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = _FakeClient(_sample_builds())
    monkeypatch.setattr(copr_api, "create_copr_client", lambda _cfg=None: client)

    rc, res = _exec_module(
        {
            "owner": "alice",
            "project": "pkgs",
            "keep_per_package": 1,
            "_ansible_check_mode": True,
        },
        monkeypatch,
        capsys,
    )
    assert rc == 0
    assert res["changed"] is True
    assert res["deleted_build_ids"] == []
    assert res["would_delete"] == [8, 7, 5]
    assert client.build_proxy.deleted == []


def test_copr_prune_builds_negative_keep_fails(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc, res = _exec_module(
        {"owner": "alice", "project": "pkgs", "keep_per_package": -1},
        monkeypatch,
        capsys,
    )
    assert rc == 1
    assert res["failed"] is True
    assert "keep_per_package" in res["msg"]
