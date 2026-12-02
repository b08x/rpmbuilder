from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from plugins.modules import rpm_bump


SAMPLE_SPEC = """\
%global tag    2024-01-01
Name:           demo-theme
Version:        2024.01.01
Release:        3%{?dist}
Summary:        Demo package
License:        MIT
URL:            https://example.com
Source0:        https://example.com/%{name}-%{tag}.tar.gz

%description
Demo package.

%changelog
* Mon Jan 01 2024 Old Packager <old@example.com> - 2024.01.01-3
- Initial package
"""


class FakeModule:
    def __init__(self, params: dict[str, Any], check_mode: bool = False) -> None:
        self.params = params
        self.check_mode = check_mode


def _make_repo(tmp_path: Path, spec_text: str = SAMPLE_SPEC) -> Path:
    pkg_dir = tmp_path / "packages" / "demo-theme"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / "demo-theme.spec").write_text(spec_text, encoding="utf-8")
    return tmp_path


def test_sanitize_version_replaces_hyphens_and_spaces() -> None:
    assert rpm_bump.sanitize_version("2025-03-14") == "2025.03.14"
    assert rpm_bump.sanitize_version("1.2 3-rc1") == "1.2.3.rc1"


def test_bump_spec_text_updates_tag_version_release_and_changelog() -> None:
    updated = rpm_bump.bump_spec_text(
        SAMPLE_SPEC,
        raw_version="2025-05-01",
        sanitized_version="2025.05.01",
        packager_id="Builder <builder@example.com>",
        today="Thu May 01 2025",
    )
    assert "%global tag    2025-05-01" in updated
    assert "Version:        2025.05.01" in updated
    assert "Release:        1%{?dist}" in updated
    assert "* Thu May 01 2025 Builder <builder@example.com> - 2025.05.01-1" in updated
    assert "- Update to 2025.05.01" in updated


def test_run_module_check_mode_does_not_modify_disk(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    spec_path = repo / "packages" / "demo-theme" / "demo-theme.spec"
    mod = FakeModule(
        {
            "repo_dir": str(repo),
            "package": "demo-theme",
            "version": "2025-06-15",
            "packager": "CI <ci@example.com>",
            "force": False,
        },
        check_mode=True,
    )
    result = rpm_bump.run_module(mod)  # type: ignore[arg-type]
    assert result["changed"] is True
    assert result["previous_version"] == "2024.01.01"
    assert result["new_version"] == "2025.06.15"
    assert result["spec_path"] == str(spec_path)
    assert "2025.06.15" in result["diff"]["after"]
    assert "2024.01.01" in spec_path.read_text(encoding="utf-8")


def test_run_module_writes_spec_and_is_idempotent(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    spec_path = repo / "packages" / "demo-theme" / "demo-theme.spec"
    params = {
        "repo_dir": str(repo),
        "package": "demo-theme",
        "version": "2025-06-15",
        "packager": "CI <ci@example.com>",
        "force": False,
    }
    first = rpm_bump.run_module(FakeModule(params))  # type: ignore[arg-type]
    assert first["changed"] is True
    content = spec_path.read_text(encoding="utf-8")
    assert "Version:        2025.06.15" in content
    assert "%global tag    2025-06-15" in content

    second = rpm_bump.run_module(FakeModule(params))  # type: ignore[arg-type]
    assert second["changed"] is False


def test_run_module_uses_git_config_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _make_repo(tmp_path)

    def fake_run(cmd: list[str], **_kwargs: Any) -> SimpleNamespace:
        if cmd[-1] == "user.name":
            return SimpleNamespace(returncode=0, stdout="Git User\n")
        if cmd[-1] == "user.email":
            return SimpleNamespace(returncode=0, stdout="git@example.com\n")
        return SimpleNamespace(returncode=1, stdout="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    mod = FakeModule(
        {
            "repo_dir": str(repo),
            "package": "demo-theme",
            "version": "2025.07.01",
            "packager": "",
            "force": False,
        }
    )
    result = rpm_bump.run_module(mod)  # type: ignore[arg-type]
    assert result["changed"] is True
    assert "Git User <git@example.com>" in result["diff"]["after"]


def test_run_module_missing_package_raises(tmp_path: Path) -> None:
    mod = FakeModule(
        {
            "repo_dir": str(tmp_path),
            "package": "missing",
            "version": "1.0.0",
            "packager": "CI <ci@example.com>",
            "force": False,
        }
    )
    with pytest.raises(FileNotFoundError, match="Package directory not found"):
        rpm_bump.run_module(mod)  # type: ignore[arg-type]
