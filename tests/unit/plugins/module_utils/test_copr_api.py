from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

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
