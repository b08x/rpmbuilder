from __future__ import annotations

import json
from typing import Any

import ansible.module_utils.basic as ansible_basic
import pytest

from plugins.module_utils import copr_api
from plugins.modules import copr_package


class _FakePackageProxy:
    def __init__(self, existing: dict[str, Any] | None = None) -> None:
        self.existing = existing
        self.add_calls: list[dict[str, Any]] = []
        self.edit_calls: list[dict[str, Any]] = []
        self.build_calls: list[dict[str, Any]] = []

    def get(self, _owner: str, _project: str, _package: str) -> dict[str, Any]:
        if self.existing is None:
            raise copr_api.CoprException("404 Package not found")
        return dict(self.existing)

    def add(
        self,
        ownername: str,
        projectname: str,
        packagename: str,
        source_type: str | None = None,
        source_dict: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        call = {
            "ownername": ownername,
            "projectname": projectname,
            "packagename": packagename,
            "source_type": source_type,
            "source_dict": source_dict,
        }
        self.add_calls.append(call)
        return {"id": 42, **call}

    def edit(
        self,
        ownername: str,
        projectname: str,
        packagename: str,
        source_type: str | None = None,
        source_dict: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        call = {
            "ownername": ownername,
            "projectname": projectname,
            "packagename": packagename,
            "source_type": source_type,
            "source_dict": source_dict,
        }
        self.edit_calls.append(call)
        return {"id": 42, **call}

    def build(self, **kwargs: Any) -> dict[str, Any]:
        self.build_calls.append(kwargs)
        return {"id": 101}


class _FakeBuildProxy:
    def __init__(self, states: list[str]) -> None:
        self._states = list(states)

    def get(self, _build_id: int) -> dict[str, Any]:
        state = self._states.pop(0) if len(self._states) > 1 else self._states[0]
        return {"id": 101, "state": state}


class _FakeBuildChrootProxy:
    def __init__(self, snapshots: list[list[dict[str, str]]]) -> None:
        self._snapshots = list(snapshots)

    def get_list(self, build_id: int) -> list[dict[str, str]]:
        _unused = build_id
        return self._snapshots.pop(0) if len(self._snapshots) > 1 else self._snapshots[0]


class _FakeClient:
    def __init__(
        self,
        existing: dict[str, Any] | None = None,
        build_states: list[str] | None = None,
        chroot_snapshots: list[list[dict[str, str]]] | None = None,
    ) -> None:
        self.package_proxy = _FakePackageProxy(existing)
        self.build_proxy = _FakeBuildProxy(build_states or ["succeeded"])
        self.build_chroot_proxy = _FakeBuildChrootProxy(
            chroot_snapshots or [[{"name": "fedora-43-x86_64", "state": "succeeded"}]]
        )


def _exec_module(
    args: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, dict[str, Any]]:
    payload = json.dumps({"ANSIBLE_MODULE_ARGS": args}).encode("utf-8")
    monkeypatch.setattr(ansible_basic, "_ANSIBLE_ARGS", payload)
    with pytest.raises(SystemExit) as exc_info:
        copr_package.main()
    out = capsys.readouterr().out
    return int(exc_info.value.code), json.loads(out)


def test_copr_package_registers_new_scm_package_and_check_mode(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = _FakeClient(existing=None)
    monkeypatch.setattr(copr_api, "create_copr_client", lambda _cfg=None: client)

    args = {
        "owner": "alice",
        "project": "pkgs",
        "package": "ripgrep",
        "clone_url": "https://github.com/alice/fedora-packages.git",
        "_ansible_check_mode": True,
    }
    rc_chk, res_chk = _exec_module(args, monkeypatch, capsys)
    assert rc_chk == 0
    assert res_chk["changed"] is True
    assert client.package_proxy.add_calls == []

    del args["_ansible_check_mode"]
    rc, res = _exec_module(args, monkeypatch, capsys)
    assert rc == 0
    assert res["changed"] is True
    assert res["package_id"] == 42
    assert len(client.package_proxy.add_calls) == 1
    assert client.package_proxy.add_calls[0]["source_dict"]["subdirectory"] == "packages/ripgrep"
    assert client.package_proxy.add_calls[0]["source_dict"]["spec"] == "ripgrep.spec"
    assert client.package_proxy.add_calls[0]["source_dict"]["source_build_method"] == "make_srpm"
    assert client.package_proxy.add_calls[0]["source_dict"]["webhook_rebuild"] is True

    # Idempotent when existing matches
    client.package_proxy.existing = {
        "id": 42,
        "source_type": "scm",
        "webhook_rebuild": True,
        "source_dict": client.package_proxy.add_calls[0]["source_dict"],
    }
    rc2, res2 = _exec_module(args, monkeypatch, capsys)
    assert rc2 == 0
    assert res2["changed"] is False


def test_copr_package_edits_existing_scm_package(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = _FakeClient(
        existing={
            "id": 42,
            "source_type": "scm",
            "webhook_rebuild": False,
            "source_dict": {
                "clone_url": "https://github.com/alice/fedora-packages.git",
                "subdirectory": "packages/ripgrep",
                "srpm_build_method": "make_srpm",
                "scm_type": "git",
            },
        }
    )
    monkeypatch.setattr(copr_api, "create_copr_client", lambda _cfg=None: client)

    rc, res = _exec_module(
        {
            "owner": "alice",
            "project": "pkgs",
            "package": "ripgrep",
            "clone_url": "https://github.com/alice/fedora-packages.git",
            "webhook_rebuild": True,
        },
        monkeypatch,
        capsys,
    )
    assert rc == 0
    assert res["changed"] is True
    assert len(client.package_proxy.edit_calls) == 1
    assert client.package_proxy.edit_calls[0]["source_dict"]["webhook_rebuild"] is True


def test_copr_package_missing_clone_url_fails(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = _FakeClient(existing=None)
    monkeypatch.setattr(copr_api, "create_copr_client", lambda _cfg=None: client)

    rc, res = _exec_module(
        {"owner": "alice", "project": "pkgs", "package": "ripgrep"},
        monkeypatch,
        capsys,
    )
    assert rc == 1
    assert res["failed"] is True
    assert "clone_url" in res["msg"]


def test_copr_package_build_and_watch_succeeds(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = _FakeClient(
        existing={"id": 42, "source_type": "scm", "webhook_rebuild": True, "source_dict": {}},
        build_states=["running", "succeeded"],
        chroot_snapshots=[
            [{"name": "fedora-43-x86_64", "state": "running"}],
            [{"name": "fedora-43-x86_64", "state": "succeeded"}],
        ],
    )
    monkeypatch.setattr(copr_api, "create_copr_client", lambda _cfg=None: client)
    monkeypatch.setattr(copr_package.time, "sleep", lambda _s: None)

    rc, res = _exec_module(
        {
            "owner": "alice",
            "project": "pkgs",
            "package": "ripgrep",
            "state": "watched",
            "interval": 1,
        },
        monkeypatch,
        capsys,
    )
    assert rc == 0
    assert res["changed"] is True
    assert res["build_ids"] == [101]
    assert res["build_status"] == "succeeded"
    assert res["chroot_results"]["101"]["fedora-43-x86_64"] == "succeeded"


def test_copr_package_watch_fails_fast_on_chroot_failure(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = _FakeClient(
        existing={"id": 42, "source_type": "scm", "webhook_rebuild": True, "source_dict": {}},
        build_states=["running"],
        chroot_snapshots=[[{"name": "fedora-rawhide-x86_64", "state": "failed"}]],
    )
    monkeypatch.setattr(copr_api, "create_copr_client", lambda _cfg=None: client)
    monkeypatch.setattr(copr_package.time, "sleep", lambda _s: None)

    rc, res = _exec_module(
        {
            "owner": "alice",
            "project": "pkgs",
            "package": "ripgrep",
            "state": "built",
            "watch": True,
        },
        monkeypatch,
        capsys,
    )
    assert rc == 1
    assert res["failed"] is True
    assert "Fail fast" in res["msg"]


def test_copr_package_custom_spec_and_build_method(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = _FakeClient(existing=None)
    monkeypatch.setattr(copr_api, "create_copr_client", lambda _cfg=None: client)

    rc, res = _exec_module(
        {
            "owner": "alice",
            "project": "pkgs",
            "package": "ripgrep",
            "clone_url": "https://github.com/alice/fedora-packages.git",
            "spec": "custom-ripgrep.spec",
            "srpm_build_method": "rpkg",
        },
        monkeypatch,
        capsys,
    )
    assert rc == 0
    assert res["changed"] is True
    src = client.package_proxy.add_calls[0]["source_dict"]
    assert src["spec"] == "custom-ripgrep.spec"
    assert src["source_build_method"] == "rpkg"


def test_copr_package_idempotent_with_srpm_build_method_fallback(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = _FakeClient(
        existing={
            "id": 42,
            "source_type": "scm",
            "webhook_rebuild": True,
            "source_dict": {
                "clone_url": "https://github.com/alice/fedora-packages.git",
                "subdirectory": "packages/ripgrep",
                "spec": "ripgrep.spec",
                "srpm_build_method": "make_srpm",
                "scm_type": "git",
            },
        }
    )
    monkeypatch.setattr(copr_api, "create_copr_client", lambda _cfg=None: client)

    rc, res = _exec_module(
        {
            "owner": "alice",
            "project": "pkgs",
            "package": "ripgrep",
            "clone_url": "https://github.com/alice/fedora-packages.git",
        },
        monkeypatch,
        capsys,
    )
    assert rc == 0
    assert res["changed"] is False
    assert client.package_proxy.edit_calls == []


def test_copr_package_strips_non_serializable_response_from_results(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sentinel = object()

    class _ResponseMunchClient(_FakeClient):
        def __init__(self) -> None:
            super().__init__(
                existing={
                    "id": 42,
                    "source_type": "scm",
                    "webhook_rebuild": False,
                    "source_dict": {
                        "clone_url": "https://github.com/alice/fedora-packages.git",
                        "subdirectory": "packages/ripgrep",
                        "spec": "ripgrep.spec",
                        "source_build_method": "make_srpm",
                        "scm_type": "git",
                        "__response__": sentinel,
                    },
                    "__response__": sentinel,
                },
                build_states=["succeeded"],
                chroot_snapshots=[
                    [{"name": "fedora-43-x86_64", "state": "succeeded", "__response__": sentinel}]
                ],
            )
            orig_edit = self.package_proxy.edit
            orig_build_get = self.build_proxy.get

            def _edit_with_resp(**kwargs: Any) -> dict[str, Any]:
                res = orig_edit(**kwargs)
                res["__response__"] = sentinel
                return res

            def _build_get_with_resp(bid: int) -> dict[str, Any]:
                res = orig_build_get(bid)
                res["__response__"] = sentinel
                return res

            monkeypatch.setattr(self.package_proxy, "edit", _edit_with_resp)
            monkeypatch.setattr(self.build_proxy, "get", _build_get_with_resp)

    client = _ResponseMunchClient()
    monkeypatch.setattr(copr_api, "create_copr_client", lambda _cfg=None: client)
    monkeypatch.setattr(copr_package.time, "sleep", lambda _s: None)

    rc, res = _exec_module(
        {
            "owner": "alice",
            "project": "pkgs",
            "package": "ripgrep",
            "clone_url": "https://github.com/alice/fedora-packages.git",
            "webhook_rebuild": True,
            "state": "watched",
            "interval": 1,
        },
        monkeypatch,
        capsys,
    )
    assert rc == 0
    assert res["changed"] is True
    assert res["package_id"] == 42
    assert res["build_status"] == "succeeded"
    assert "__response__" not in res["diff"]["before"]
    assert "__response__" not in res["diff"]["before"]["source_dict"]
    assert json.dumps(res)


def test_copr_package_add_strips_non_serializable_response(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sentinel = object()
    client = _FakeClient(existing=None)
    orig_add = client.package_proxy.add

    def _add_with_resp(**kwargs: Any) -> dict[str, Any]:
        res = orig_add(**kwargs)
        res["__response__"] = sentinel
        return res

    monkeypatch.setattr(client.package_proxy, "add", _add_with_resp)
    monkeypatch.setattr(copr_api, "create_copr_client", lambda _cfg=None: client)

    rc, res = _exec_module(
        {
            "owner": "alice",
            "project": "pkgs",
            "package": "ripgrep",
            "clone_url": "https://github.com/alice/fedora-packages.git",
        },
        monkeypatch,
        capsys,
    )
    assert rc == 0
    assert res["changed"] is True
    assert res["package_id"] == 42
    assert json.dumps(res)
