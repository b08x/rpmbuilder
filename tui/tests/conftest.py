from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from rpmbuilder_tui.context import AppContext
from rpmbuilder_tui.services.copr_client import (
    CoprBuildSummary,
    CoprClientError,
    CoprPackageSummary,
    CoprProjectSummary,
    CoprStatus,
)
from rpmbuilder_tui.services.runner import LineCallback, RunnerResult


class FakeRunner:
    """In-memory fake for ``AnsibleRunner`` used in headless Pilot tests."""

    def __init__(self, returncode: int = 0, lines: Sequence[str] | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.returncode = returncode
        self.lines = list(lines or ["PLAY [localhost] ***", "TASK [ok] ***", "PLAY RECAP ***"])

    async def run_playbook(
        self,
        playbook: str,
        *,
        extra_vars: Mapping[str, Any] | None = None,
        check_mode: bool = False,
        ee_mode: bool = False,
        tags: Sequence[str] | None = None,
        on_line: LineCallback | None = None,
        env: Mapping[str, str] | None = None,
    ) -> RunnerResult:
        self.calls.append(
            {
                "playbook": playbook,
                "extra_vars": dict(extra_vars or {}),
                "check_mode": check_mode,
                "ee_mode": ee_mode,
                "tags": list(tags) if tags else None,
                "env": dict(env) if env is not None else None,
            }
        )
        if on_line is not None:
            for line in self.lines:
                res = on_line(line)
                if res is not None:
                    await res
        return RunnerResult(
            returncode=self.returncode,
            command=["ansible-playbook", f"playbooks/{playbook}"],
            check_mode=check_mode,
            ee_mode=ee_mode,
        )


class FakeCoprClient:
    """In-memory fake for ``CoprReadClient`` supporting connected and offline states."""

    def __init__(self, *, available: bool = True, owner: str = "testowner") -> None:
        self.available = available
        self.owner = owner
        self.projects = [
            CoprProjectSummary(
                name="demo-copr",
                owner=owner,
                description="Demo COPR project",
                chroots=["fedora-rawhide-x86_64"],
            )
        ]
        self.packages = [
            CoprPackageSummary(name="demo-pkg", source_type="scm", auto_rebuild=True),
        ]
        self.builds = [
            CoprBuildSummary(
                build_id=101,
                package_name="demo-pkg",
                state="succeeded",
                version="1.2.3-1",
            )
        ]

    def check_status(self, owner: str) -> CoprStatus:
        if not self.available:
            return CoprStatus(
                available=False,
                reason="COPR config not found: /home/user/.config/copr",
                owner=owner,
            )
        return CoprStatus(available=True, reason="connected", owner=owner)

    def list_projects(self, owner: str) -> list[CoprProjectSummary]:
        if not self.available:
            raise CoprClientError("COPR config not found")
        return list(self.projects)

    def list_packages(self, owner: str, project: str) -> list[CoprPackageSummary]:
        if not self.available:
            raise CoprClientError("COPR config not found")
        return list(self.packages)

    def list_builds(self, owner: str, project: str, limit: int = 25) -> list[CoprBuildSummary]:
        if not self.available:
            raise CoprClientError("COPR config not found")
        return list(self.builds)[:limit]


@pytest.fixture()
def collection_root() -> Path:
    return Path(__file__).resolve().parents[2]


@pytest.fixture()
def fixture_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "rpm-repo"
    pkg_a = repo / "packages" / "alpha"
    pkg_b = repo / "packages" / "beta"
    pkg_a.mkdir(parents=True)
    pkg_b.mkdir(parents=True)

    (pkg_a / "alpha.spec").write_text(
        "Name: alpha\nVersion: 1.0.0\nRelease: 1%{?dist}\nSummary: Alpha tool\n",
        encoding="utf-8",
    )
    (pkg_b / "beta.spec").write_text(
        "Name: beta\nVersion: 2.1.0\nRelease: 3%{?dist}\nSummary: Beta rust tool\n"
        "%prep\n%cargo_prep\n",
        encoding="utf-8",
    )
    return repo


@pytest.fixture()
def app_context(fixture_repo: Path, collection_root: Path) -> AppContext:
    return AppContext(
        repo_dir=fixture_repo,
        collection_root=collection_root,
        copr_owner="testowner",
        copr_project="demo-copr",
        git_owner="testowner",
        git_repo="demo-copr",
        packager="Test User <test@example.com>",
        ee_mode=False,
        check_mode=False,
    )


@pytest.fixture()
def fake_runner() -> FakeRunner:
    return FakeRunner()


@pytest.fixture()
def fake_copr_connected() -> FakeCoprClient:
    return FakeCoprClient(available=True)


@pytest.fixture()
def fake_copr_offline() -> FakeCoprClient:
    return FakeCoprClient(available=False)
