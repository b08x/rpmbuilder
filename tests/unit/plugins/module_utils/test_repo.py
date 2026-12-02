from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from plugins.module_utils.repo import (
    discover_package_dirs,
    list_tracked_files,
    parse_git_remote,
)


@pytest.mark.parametrize(
    ("url", "expected_host", "expected_owner", "expected_repo"),
    [
        ("https://github.com/o/r.git", "github.com", "o", "r"),
        ("git@github.com:o/r.git", "github.com", "o", "r"),
        ("https://gitlab.com/group/sub/r.git", "gitlab.com", "sub", "r"),
        ("ssh://git@codeberg.org:2222/o/r.git", "codeberg.org", "o", "r"),
        ("https://github.com/o/r", "github.com", "o", "r"),
    ],
)
def test_parse_git_remote_test_sh_cases(
    url: str,
    expected_host: str,
    expected_owner: str,
    expected_repo: str,
) -> None:
    parsed = parse_git_remote(url)
    assert parsed["git_host"] == expected_host
    assert parsed["git_owner"] == expected_owner
    assert parsed["git_repo"] == expected_repo
    assert parsed["git_repo_clean"] == expected_repo
    assert parsed["git_slug"] == f"{expected_owner}/{expected_repo}"


def test_parse_git_remote_bases_and_forgejo() -> None:
    gh = parse_git_remote("https://github.com/acme/pkgs.git")
    assert gh["git_web_base"] == "https://github.com"
    assert gh["git_raw_base"] == "https://raw.githubusercontent.com"
    assert gh["git_api_base"] == "https://api.github.com"

    gl = parse_git_remote("https://gitlab.com/org/pkgs.git")
    assert gl["git_web_base"] == "https://gitlab.com"
    assert gl["git_raw_base"] == "https://gitlab.com"
    assert gl["git_api_base"] == "https://gitlab.com/api/v4"

    cb = parse_git_remote("https://codeberg.org/org/pkgs.git")
    assert cb["git_api_base"] == "https://codeberg.org/api/v1"

    fj = parse_git_remote("ssh://git@git.example.org:2222/team/pkgs.git")
    assert fj["git_host"] == "git.example.org"
    assert fj["git_web_base"] == "https://git.example.org"
    assert fj["git_raw_base"] == "https://git.example.org"
    assert fj["git_api_base"] == "https://git.example.org/api/v1"


def test_parse_git_remote_fallback_and_repo_origin(tmp_path: Path) -> None:
    fallback = parse_git_remote("not-a-valid-remote")
    assert fallback["git_host"] == "github.com"
    assert fallback["git_owner"] == ""
    assert fallback["git_repo"] == ""

    subprocess.run(["git", "init", str(tmp_path)], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "remote", "add", "origin", "https://codeberg.org/team/rpm.git"],
        check=True,
        capture_output=True,
    )
    from_repo = parse_git_remote(repo_dir=tmp_path)
    assert from_repo["git_host"] == "codeberg.org"
    assert from_repo["git_owner"] == "team"
    assert from_repo["git_repo"] == "rpm"


def test_list_tracked_files_and_discover_package_dirs(tmp_path: Path) -> None:
    subprocess.run(["git", "init", str(tmp_path)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "Test"], check=True)

    alpha = tmp_path / "packages" / "alpha"
    beta = tmp_path / "packages" / "beta"
    phantom = tmp_path / "packages" / "phantom"
    alpha.mkdir(parents=True)
    beta.mkdir(parents=True)
    phantom.mkdir(parents=True)

    (alpha / "alpha.spec").write_text("Name: alpha\n", encoding="utf-8")
    (beta / "beta.spec").write_text("Name: beta\n", encoding="utf-8")
    (phantom / "phantom.spec").write_text("Name: phantom\n", encoding="utf-8")

    subprocess.run(
        ["git", "-C", str(tmp_path), "add", "packages/alpha/alpha.spec", "packages/beta/beta.spec"],
        check=True,
        capture_output=True,
    )

    tracked = list_tracked_files(tmp_path)
    assert tracked == ["packages/alpha/alpha.spec", "packages/beta/beta.spec"]

    all_dirs = discover_package_dirs(tmp_path)
    assert all_dirs == [alpha, beta]

    filtered = discover_package_dirs(tmp_path, packages=["beta"])
    assert filtered == [beta]


def test_list_tracked_files_raises_on_non_repo(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="git ls-files failed"):
        list_tracked_files(tmp_path)
