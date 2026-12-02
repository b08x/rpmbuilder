from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator

import pytest

from plugins.module_utils import copr_api


class _FakeCoprNotFound(copr_api.CoprException):
    pass


def _make_fake_client(
    chroots: list[str] | None = None,
    project: dict | None = None,
    package: dict | None = None,
) -> SimpleNamespace:
    def _get_project(_owner: str, _project: str) -> dict:
        if project is None:
            raise _FakeCoprNotFound("Project not found (404)")
        return project

    def _get_package(_owner: str, _project: str, _pkg: str) -> dict:
        if package is None:
            raise _FakeCoprNotFound("Package not found (404)")
        return package

    return SimpleNamespace(
        mock_chroot_proxy=SimpleNamespace(get_list=lambda: {c: {} for c in (chroots or [])}),
        project_proxy=SimpleNamespace(get=_get_project),
        package_proxy=SimpleNamespace(get=_get_package),
    )


def test_create_copr_client_missing_sdk_or_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    missing_cfg = tmp_path / "nonexistent-copr"
    with pytest.raises(copr_api.CoprApiError, match="COPR configuration file not found"):
        copr_api.create_copr_client(missing_cfg)

    cfg = tmp_path / "copr"
    cfg.write_text("[copr-cli]\nlogin = test\n", encoding="utf-8")

    fake_client_cls = SimpleNamespace(create_from_config_file=lambda path: {"config": path})
    monkeypatch.setattr(copr_api, "HAS_COPR", True)
    monkeypatch.setattr(copr_api, "Client", fake_client_cls)
    assert copr_api.create_copr_client(cfg) == {"config": str(cfg)}

    monkeypatch.setattr(copr_api, "HAS_COPR", False)
    with pytest.raises(copr_api.CoprApiError, match="python3-copr"):
        copr_api.create_copr_client(cfg)


@pytest.mark.parametrize(
    ("env_value", "explicit_arg", "expected_rel"),
    [
        ("env_copr", None, "env_copr"),
        ("~/tilde_copr", None, "tilde_copr"),
        ("env_copr", "explicit_copr", "explicit_copr"),
        ("", None, ".config/copr"),
        (None, None, ".config/copr"),
    ],
)
def test_create_copr_client_config_resolution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    env_value: str | None,
    explicit_arg: str | None,
    expected_rel: str,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("COPR_CONFIG", raising=False)

    for rel in ("env_copr", "tilde_copr", "explicit_copr", ".config/copr"):
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("[copr-cli]\nlogin = test\n", encoding="utf-8")

    if env_value is not None:
        resolved_env = env_value if env_value in ("", "~/tilde_copr") else str(tmp_path / env_value)
        monkeypatch.setenv("COPR_CONFIG", resolved_env)

    config_arg = str(tmp_path / explicit_arg) if explicit_arg is not None else None

    fake_client_cls = SimpleNamespace(create_from_config_file=lambda path: {"config": path})
    monkeypatch.setattr(copr_api, "HAS_COPR", True)
    monkeypatch.setattr(copr_api, "Client", fake_client_cls)

    result = copr_api.create_copr_client(config_arg)
    assert result == {"config": str(tmp_path / expected_rel)}


def test_create_copr_client_missing_copr_config_env_raises(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    missing = tmp_path / "missing-env-copr"
    monkeypatch.setenv("COPR_CONFIG", str(missing))
    monkeypatch.setattr(copr_api, "HAS_COPR", True)
    monkeypatch.setattr(
        copr_api,
        "Client",
        SimpleNamespace(create_from_config_file=lambda path: {"config": path}),
    )

    with pytest.raises(copr_api.CoprApiError, match=str(missing)):
        copr_api.create_copr_client(None)


def test_discover_chroots_selects_three_fedora_rawhide_and_latest_epel() -> None:
    client = _make_fake_client(
        chroots=[
            "fedora-40-x86_64",
            "fedora-41-x86_64",
            "fedora-42-x86_64",
            "fedora-43-x86_64",
            "fedora-rawhide-x86_64",
            "epel-9-x86_64",
            "epel-10-x86_64",
            "fedora-43-aarch64",
            "epel-10-aarch64",
        ]
    )
    selected = copr_api.discover_chroots(client, arches=["x86_64", "aarch64"])
    assert selected == [
        "fedora-41-x86_64",
        "fedora-42-x86_64",
        "fedora-43-x86_64",
        "fedora-rawhide-x86_64",
        "epel-10-x86_64",
        "fedora-43-aarch64",
        "fedora-rawhide-aarch64",
        "epel-10-aarch64",
    ]


def test_get_project_and_package_safe() -> None:
    absent = _make_fake_client()
    assert copr_api.get_project_safe(absent, "owner", "proj") is None
    assert copr_api.get_package_safe(absent, "owner", "proj", "pkg") is None

    present = _make_fake_client(
        project={"name": "proj", "chroot_repos": {"fedora-43-x86_64": "url"}},
        package={"name": "pkg", "source_type": "scm"},
    )
    assert copr_api.get_project_safe(present, "owner", "proj")["name"] == "proj"
    assert copr_api.get_package_safe(present, "owner", "proj", "pkg")["name"] == "pkg"


def test_plan_project_changes_create_and_modify() -> None:
    absent = _make_fake_client()
    create_plan = copr_api.plan_project_changes(
        absent,
        "owner",
        "proj",
        chroots=["fedora-43-x86_64", "fedora-rawhide-x86_64"],
        options={"follow_fedora_branching": True},
    )
    assert create_plan["changed"] is True
    assert create_plan["created"] is True
    assert create_plan["modified"] is False

    unchanged_client = _make_fake_client(
        project={
            "chroot_repos": {"fedora-43-x86_64": "u1", "fedora-rawhide-x86_64": "u2"},
            "follow_fedora_branching": True,
        }
    )
    no_change = copr_api.plan_project_changes(
        unchanged_client,
        "owner",
        "proj",
        chroots=["fedora-43-x86_64", "fedora-rawhide-x86_64"],
        options={"follow_fedora_branching": True},
    )
    assert no_change["changed"] is False
    assert no_change["created"] is False
    assert no_change["modified"] is False


def test_plan_prune_builds_keeps_inflight_and_newest_finished() -> None:
    builds = [
        {"id": 105, "package_name": "alpha", "state": "running"},
        {"id": 104, "package_name": "alpha", "state": "succeeded"},
        {"id": 103, "package_name": "alpha", "state": "succeeded"},
        {"id": 102, "package_name": "beta", "state": "failed"},
        {"id": 101, "package_name": "beta", "state": "succeeded"},
    ]
    plan = copr_api.plan_prune_builds(builds, keep_per_package=1)
    assert plan["changed"] is True
    assert plan["inflight_build_ids"] == [105]
    assert plan["kept_build_ids"] == [104, 102]
    assert plan["deleted_build_ids"] == [103, 101]


class _FakeMunch(Mapping[str, Any]):
    def __init__(self, data: dict[str, Any]) -> None:
        self._data = data

    def __getitem__(self, key: str) -> Any:
        return self._data[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)


def test_sanitize_copr_record_strips_response_and_converts_nested() -> None:
    response_like = SimpleNamespace(status_code=200, headers={"content-type": "application/json"})
    raw = _FakeMunch(
        {
            "id": 12,
            "name": "ripgrep",
            "__response__": object(),
            "raw_resp": response_like,
            "source_dict": _FakeMunch(
                {
                    "clone_url": "https://example.com/repo.git",
                    "__response__": object(),
                }
            ),
            "items": (
                _FakeMunch({"k": "v", "__response__": object()}),
                [1, response_like, "ok"],
            ),
        }
    )

    sanitized = copr_api.sanitize_copr_record(raw)
    assert type(sanitized) is dict
    assert "__response__" not in sanitized
    assert "raw_resp" not in sanitized
    assert sanitized["source_dict"] == {"clone_url": "https://example.com/repo.git"}
    assert sanitized["items"] == [{"k": "v"}, [1, "ok"]]
    assert json.loads(json.dumps(sanitized)) == sanitized


def test_get_project_and_package_safe_strip_non_serializable_response() -> None:
    client = _make_fake_client(
        project={
            "name": "proj",
            "chroot_repos": {"fedora-43-x86_64": "url"},
            "__response__": object(),
        },
        package={
            "name": "pkg",
            "source_type": "scm",
            "source_dict": {"clone_url": "https://example.com/r.git", "__response__": object()},
            "__response__": object(),
        },
    )

    proj = copr_api.get_project_safe(client, "owner", "proj")
    pkg = copr_api.get_package_safe(client, "owner", "proj", "pkg")

    assert proj is not None
    assert "__response__" not in proj
    assert json.dumps(proj)

    assert pkg is not None
    assert "__response__" not in pkg
    assert "__response__" not in pkg["source_dict"]
    assert json.dumps(pkg)


class _FakePackageProxy:
    pass


def test_sanitize_copr_record_allowlist_drops_proxy_dunder_and_non_json_objects() -> None:
    response_like = SimpleNamespace(status_code=200, headers={"content-type": "application/json"})
    raw = _FakeMunch(
        {
            "id": 42,
            "name": "bat",
            "enabled": True,
            "ratio": 1.5,
            "notes": None,
            "__response__": object(),
            "__proxy__": _FakePackageProxy(),
            "__custom_dunder": "should-be-dropped",
            "proxy_field": _FakePackageProxy(),
            "raw_resp": response_like,
            "opaque": object(),
            "nested": _FakeMunch(
                {
                    "ok": "yes",
                    "__proxy__": _FakePackageProxy(),
                    "bad_obj": object(),
                }
            ),
            "mixed_list": [
                "keep",
                123,
                True,
                None,
                _FakePackageProxy(),
                object(),
                response_like,
                _FakeMunch({"inner": "val", "__proxy__": _FakePackageProxy()}),
            ],
        }
    )

    sanitized = copr_api.sanitize_copr_record(raw)
    serialized = json.dumps(sanitized)
    assert json.loads(serialized) == {
        "id": 42,
        "name": "bat",
        "enabled": True,
        "ratio": 1.5,
        "notes": None,
        "nested": {"ok": "yes"},
        "mixed_list": ["keep", 123, True, None, {"inner": "val"}],
    }
