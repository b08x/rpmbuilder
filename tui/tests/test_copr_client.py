from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from rpmbuilder_tui.services.copr_client import (
    CoprClientError,
    CoprReadClient,
    CoprStatus,
    _build_sdk_client,
    _has_copr_sdk,
)


class _FakeProjectProxy:
    def get_list(self, owner: str) -> list[dict[str, Any]]:
        return [
            {
                "name": "fedora-pkgs",
                "ownername": owner,
                "description": "Fedora packages",
                "chroot_repos": {"fedora-41-x86_64": "https://example.com"},
            }
        ]

    def get(self, owner: str, project: str) -> dict[str, Any]:
        return {
            "name": project,
            "ownername": owner,
            "description": "Fedora packages",
            "chroot_repos": {"fedora-41-x86_64": "https://example.com"},
        }


class _FakePackageProxy:
    def get_list(self, owner: str, project: str) -> list[dict[str, Any]]:
        return [
            {
                "name": "alpha-cli",
                "source_type": "scm",
                "auto_rebuild": True,
            }
        ]

    def get(self, owner: str, project: str, package: str) -> dict[str, Any]:
        return {"name": package, "source_type": "scm"}


class _FakeBuildProxy:
    def get_list(self, owner: str, project: str) -> list[dict[str, Any]]:
        return [
            {
                "id": 101,
                "state": "succeeded",
                "source_package": {"name": "alpha-cli", "version": "1.2.3-1"},
            }
        ]


class _FakeCoprClient:
    project_proxy = _FakeProjectProxy()
    package_proxy = _FakePackageProxy()
    build_proxy = _FakeBuildProxy()


def test_check_status_missing_config_returns_unavailable(tmp_path: Path) -> None:
    client = CoprReadClient(config_path=tmp_path / "missing-copr")
    status = client.check_status("alice")

    assert isinstance(status, CoprStatus)
    assert status.available is False
    assert status.owner == "alice"
    assert "not found" in status.reason.lower()


def test_check_status_missing_sdk_returns_unavailable(tmp_path: Path, monkeypatch) -> None:
    cfg = tmp_path / "copr"
    cfg.write_text("[copr-cli]\nusername = alice\n", encoding="utf-8")

    monkeypatch.setattr("rpmbuilder_tui.services.copr_client._has_copr_sdk", lambda *_a, **_kw: False)

    client = CoprReadClient(config_path=cfg)
    status = client.check_status("alice")

    assert status.available is False
    assert status.owner == "alice"
    assert "python3-copr" in status.reason


def test_connected_client_lists_projects_packages_and_builds(
    tmp_path: Path, monkeypatch
) -> None:
    cfg = tmp_path / "copr"
    cfg.write_text("[copr-cli]\nusername = alice\n", encoding="utf-8")

    monkeypatch.setattr("rpmbuilder_tui.services.copr_client._has_copr_sdk", lambda *_a, **_kw: True)
    monkeypatch.setattr(
        "rpmbuilder_tui.services.copr_client._build_sdk_client",
        lambda *_a, **_kw: _FakeCoprClient(),
    )

    client = CoprReadClient(config_path=cfg)
    status = client.check_status("alice")

    assert status.available is True
    assert status.owner == "alice"

    projects = client.list_projects("alice")
    assert len(projects) == 1
    assert projects[0].name == "fedora-pkgs"
    assert projects[0].chroots == ["fedora-41-x86_64"]

    packages = client.list_packages("alice", "fedora-pkgs")
    assert len(packages) == 1
    assert packages[0].name == "alpha-cli"
    assert packages[0].auto_rebuild is True

    builds = client.list_builds("alice", "fedora-pkgs")
    assert len(builds) == 1
    assert builds[0].build_id == 101
    assert builds[0].package_name == "alpha-cli"
    assert builds[0].state == "succeeded"


def test_list_projects_raises_copr_client_error_when_unavailable(tmp_path: Path) -> None:
    client = CoprReadClient(config_path=tmp_path / "missing")
    with pytest.raises(CoprClientError):
        client.list_projects("alice")


def test_has_copr_sdk_and_build_sdk_client(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("rpmbuilder_tui.services.copr_client.load_module_util", lambda *_a: None)
    assert _has_copr_sdk(tmp_path) is False
    with pytest.raises(CoprClientError):
        _build_sdk_client(tmp_path / "copr", tmp_path)

    class _FakeCoprMod:
        HAS_COPR = True

        @staticmethod
        def create_copr_client(config_path: Path) -> object:
            if config_path.name == "boom":
                raise RuntimeError("bad config")
            return _FakeCoprClient()

        @staticmethod
        def get_project_safe(client: Any, owner: str, project: str) -> dict[str, Any] | None:
            if project == "missing":
                return None
            if project == "boom":
                raise RuntimeError("api fail")
            return client.project_proxy.get(owner, project)

    monkeypatch.setattr(
        "rpmbuilder_tui.services.copr_client.load_module_util",
        lambda *_a: _FakeCoprMod(),
    )
    assert _has_copr_sdk(tmp_path) is True
    assert isinstance(_build_sdk_client(tmp_path / "copr", tmp_path), _FakeCoprClient)
    with pytest.raises(CoprClientError, match="bad config"):
        _build_sdk_client(tmp_path / "boom", tmp_path)

    cfg = tmp_path / "copr"
    cfg.write_text("[copr-cli]\nusername = alice\n", encoding="utf-8")
    client = CoprReadClient(config_path=cfg, collection_root=tmp_path)
    proj = client.get_project("alice", "fedora-pkgs")
    assert proj is not None
    assert proj["name"] == "fedora-pkgs"
    assert client.get_project("alice", "missing") is None
    with pytest.raises(CoprClientError, match="api fail"):
        client.get_project("alice", "boom")


def test_copr_client_api_errors_and_limit_slicing(tmp_path: Path, monkeypatch) -> None:
    cfg = tmp_path / "copr"
    cfg.write_text("[copr-cli]\nusername = alice\n", encoding="utf-8")

    class _FailingProxies:
        class project_proxy:
            @staticmethod
            def get_list(_owner: str) -> list[Any]:
                raise RuntimeError("projects down")

        class package_proxy:
            @staticmethod
            def get_list(_owner: str, _project: str) -> list[Any]:
                raise RuntimeError("packages down")

        class build_proxy:
            @staticmethod
            def get_list(_owner: str, _project: str) -> list[Any]:
                raise RuntimeError("builds down")

    monkeypatch.setattr("rpmbuilder_tui.services.copr_client._has_copr_sdk", lambda *_a, **_kw: True)
    monkeypatch.setattr(
        "rpmbuilder_tui.services.copr_client._build_sdk_client",
        lambda *_a, **_kw: _FailingProxies(),
    )

    client = CoprReadClient(config_path=cfg, collection_root=tmp_path)
    with pytest.raises(CoprClientError, match="projects down"):
        client.list_projects("alice")
    with pytest.raises(CoprClientError, match="packages down"):
        client.list_packages("alice", "proj")
    with pytest.raises(CoprClientError, match="builds down"):
        client.list_builds("alice", "proj")


def test_copr_client_check_status_sdk_error_returns_unavailable(
    tmp_path: Path, monkeypatch
) -> None:
    cfg = tmp_path / "copr"
    cfg.write_text("[copr-cli]\nusername = alice\n", encoding="utf-8")

    monkeypatch.setattr("rpmbuilder_tui.services.copr_client._has_copr_sdk", lambda *_a, **_kw: True)

    def _boom(*_a: Any, **_kw: Any) -> Any:
        raise CoprClientError("invalid token")

    monkeypatch.setattr("rpmbuilder_tui.services.copr_client._build_sdk_client", _boom)

    status = CoprReadClient(config_path=cfg).check_status("alice")
    assert status.available is False
    assert "invalid token" in status.reason


def test_copr_client_list_builds_respects_limit_and_missing_fields(
    tmp_path: Path, monkeypatch
) -> None:
    cfg = tmp_path / "copr"
    cfg.write_text("[copr-cli]\nusername = alice\n", encoding="utf-8")

    class _ManyBuildsClient:
        class build_proxy:
            @staticmethod
            def get_list(_owner: str, _project: str) -> list[dict[str, Any]]:
                return [
                    {"id": 1, "package_name": "pkg-a", "state": "succeeded"},
                    {"id": 2, "source_package": {"name": "pkg-b", "version": "2.0"}, "state": None},
                    {"id": 3, "package_name": "pkg-c", "state": "failed"},
                ]

    monkeypatch.setattr("rpmbuilder_tui.services.copr_client._has_copr_sdk", lambda *_a, **_kw: True)
    monkeypatch.setattr(
        "rpmbuilder_tui.services.copr_client._build_sdk_client",
        lambda *_a, **_kw: _ManyBuildsClient(),
    )

    builds = CoprReadClient(config_path=cfg).list_builds("alice", "proj", limit=2)
    assert len(builds) == 2
    assert builds[0].package_name == "pkg-a"
    assert builds[0].version == ""
    assert builds[1].package_name == "pkg-b"
    assert builds[1].state == ""
