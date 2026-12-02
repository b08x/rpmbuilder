from __future__ import annotations

import json
from typing import Any

import ansible.module_utils.basic as ansible_basic
import pytest

from plugins.module_utils import copr_api
from plugins.modules import copr_project


class _FakeMockChrootProxy:
    def __init__(self, chroots: list[str]) -> None:
        self._chroots = chroots

    def get_list(self) -> dict[str, str]:
        return {c: "" for c in self._chroots}


class _FakeProjectProxy:
    def __init__(self, existing: dict[str, Any] | None = None) -> None:
        self.existing = existing
        self.add_calls: list[dict[str, Any]] = []
        self.edit_calls: list[dict[str, Any]] = []

    def get(self, _owner: str, _project: str) -> dict[str, Any]:
        if self.existing is None:
            raise copr_api.CoprException("404 Project not found")
        return dict(self.existing)

    def add(self, **kwargs: Any) -> dict[str, Any]:
        self.add_calls.append(kwargs)
        return kwargs

    def edit(self, **kwargs: Any) -> dict[str, Any]:
        self.edit_calls.append(kwargs)
        return kwargs


class _FakeClient:
    def __init__(self, chroots: list[str], existing: dict[str, Any] | None = None) -> None:
        self.mock_chroot_proxy = _FakeMockChrootProxy(chroots)
        self.project_proxy = _FakeProjectProxy(existing)


def _exec_module(
    args: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, dict[str, Any]]:
    payload = json.dumps({"ANSIBLE_MODULE_ARGS": args}).encode("utf-8")
    monkeypatch.setattr(ansible_basic, "_ANSIBLE_ARGS", payload)
    with pytest.raises(SystemExit) as exc_info:
        copr_project.main()
    out = capsys.readouterr().out
    return int(exc_info.value.code), json.loads(out)


def test_copr_project_creates_when_absent_and_discovers_chroots(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = _FakeClient(
        chroots=[
            "fedora-40-x86_64",
            "fedora-41-x86_64",
            "fedora-42-x86_64",
            "fedora-43-x86_64",
            "fedora-rawhide-x86_64",
            "epel-9-x86_64",
            "epel-10-x86_64",
            "fedora-43-aarch64",
        ]
    )
    monkeypatch.setattr(copr_api, "create_copr_client", lambda _cfg=None: client)

    rc, res = _exec_module(
        {"owner": "alice", "project": "pkgs", "arches": ["x86_64"]},
        monkeypatch,
        capsys,
    )
    assert rc == 0
    assert res["changed"] is True
    assert res["created"] is True
    assert res["modified"] is False
    assert res["chroots"] == [
        "epel-10-x86_64",
        "fedora-41-x86_64",
        "fedora-42-x86_64",
        "fedora-43-x86_64",
        "fedora-rawhide-x86_64",
    ]
    assert len(client.project_proxy.add_calls) == 1
    assert client.project_proxy.add_calls[0]["unlisted_on_hp"] is False


def test_copr_project_check_mode_does_not_mutate(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = _FakeClient(chroots=["fedora-43-x86_64", "fedora-rawhide-x86_64"])
    monkeypatch.setattr(copr_api, "create_copr_client", lambda _cfg=None: client)

    rc, res = _exec_module(
        {
            "owner": "alice",
            "project": "pkgs",
            "arches": ["x86_64"],
            "_ansible_check_mode": True,
        },
        monkeypatch,
        capsys,
    )
    assert rc == 0
    assert res["changed"] is True
    assert res["created"] is True
    assert res["diff"]["before"] == {}
    assert client.project_proxy.add_calls == []


def test_copr_project_updates_existing_and_is_idempotent(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    existing = {
        "chroot_repos": {"fedora-42-x86_64": "https://example.com"},
        "follow_fedora_branching": True,
        "fedora_review": True,
        "appstream": False,
        "auto_prune": True,
        "enable_net": False,
    }
    client = _FakeClient(chroots=["fedora-42-x86_64", "fedora-43-x86_64"], existing=existing)
    monkeypatch.setattr(copr_api, "create_copr_client", lambda _cfg=None: client)

    rc, res = _exec_module(
        {"owner": "alice", "project": "pkgs", "arches": ["x86_64"]},
        monkeypatch,
        capsys,
    )
    assert rc == 0
    assert res["changed"] is True
    assert res["created"] is False
    assert res["modified"] is True
    assert len(client.project_proxy.edit_calls) == 1

    # Second run with matching state -> unchanged
    client.project_proxy.existing = {
        "chroot_repos": {
            "fedora-42-x86_64": "u",
            "fedora-43-x86_64": "u",
            "fedora-rawhide-x86_64": "u",
        },
        **copr_project.DEFAULT_PROJECT_OPTIONS,
    }
    client.project_proxy.edit_calls.clear()
    rc2, res2 = _exec_module(
        {"owner": "alice", "project": "pkgs", "arches": ["x86_64"]},
        monkeypatch,
        capsys,
    )
    assert rc2 == 0
    assert res2["changed"] is False
    assert res2["modified"] is False
    assert client.project_proxy.edit_calls == []
