from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from rpmbuilder_tui.cli import build_parser, main
from rpmbuilder_tui.context import AppContext


def _init_git_repo(repo_dir: Path, remote_url: str) -> None:
    subprocess.run(["git", "init", str(repo_dir)], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(repo_dir), "remote", "add", "origin", remote_url],
        check=True,
        capture_output=True,
    )


def test_resolve_cli_flags_override_env_and_git(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo, "https://github.com/git-owner/git-repo.git")

    copr_cfg = tmp_path / "copr"
    copr_cfg.write_text("[copr-cli]\nusername = ini-owner\n", encoding="utf-8")

    env = {
        "RPMBUILDER_REPO_DIR": str(tmp_path / "other"),
        "COPR_OWNER": "env-owner",
        "COPR_PROJECT": "env-project",
        "GITHUB_OWNER": "env-gh-owner",
        "GITHUB_REPO": "env-gh-repo",
        "RPMBUILDER_PACKAGER": "Env Packager <env@example.com>",
    }

    ctx = AppContext.resolve(
        repo_dir=repo,
        copr_owner="cli-owner",
        copr_project="cli-project",
        ee_mode=True,
        check_mode=True,
        copr_config_path=copr_cfg,
        env=env,
    )

    assert ctx.repo_dir == repo.resolve()
    assert ctx.copr_owner == "cli-owner"
    assert ctx.copr_project == "cli-project"
    assert ctx.git_owner == "env-gh-owner"
    assert ctx.git_repo == "env-gh-repo"
    assert ctx.packager == "Env Packager <env@example.com>"
    assert ctx.ee_mode is True
    assert ctx.check_mode is True
    assert (ctx.collection_root / "galaxy.yml").is_file()


def test_resolve_falls_back_to_git_remote_and_copr_ini(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo, "git@github.com:acme-org/fedora-pkgs.git")

    copr_cfg = tmp_path / "copr"
    copr_cfg.write_text("[copr-cli]\nusername = copr-user\n", encoding="utf-8")

    ctx = AppContext.resolve(
        repo_dir=repo,
        copr_config_path=copr_cfg,
        env={},
    )

    assert ctx.repo_dir == repo.resolve()
    assert ctx.git_owner == "acme-org"
    assert ctx.git_repo == "fedora-pkgs"
    assert ctx.copr_owner == "copr-user"
    assert ctx.copr_project == "fedora-pkgs"
    assert ctx.packager == ""
    assert ctx.ee_mode is False
    assert ctx.check_mode is False


def test_resolve_missing_copr_config_is_non_fatal(tmp_path: Path) -> None:
    repo = tmp_path / "plain"
    repo.mkdir()

    ctx = AppContext.resolve(
        repo_dir=repo,
        copr_config_path=tmp_path / "nonexistent-copr",
        env={},
    )

    assert ctx.repo_dir == repo.resolve()
    assert ctx.copr_owner == ""
    assert ctx.copr_project == ""
    assert ctx.git_owner == ""
    assert ctx.git_repo == ""


def test_cli_parser_accepts_all_five_flags(tmp_path: Path) -> None:
    parser = build_parser()
    args = parser.parse_args(
        [
            "--repo-dir",
            str(tmp_path),
            "--copr-owner",
            "alice",
            "--copr-project",
            "pkgs",
            "--ee",
            "--check",
        ]
    )

    assert args.repo_dir == str(tmp_path)
    assert args.copr_owner == "alice"
    assert args.copr_project == "pkgs"
    assert args.ee is True
    assert args.check is True


def test_cli_help_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])

    assert exc_info.value.code == 0
    captured = capsys.readouterr().out
    for flag in ("--repo-dir", "--copr-owner", "--copr-project", "--ee", "--check"):
        assert flag in captured


def test_resolve_malformed_copr_config_is_non_fatal(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    bad_cfg = tmp_path / "copr"
    bad_cfg.write_text("not valid ini [unclosed", encoding="utf-8")

    ctx = AppContext.resolve(repo_dir=repo, copr_config_path=bad_cfg, env={})
    assert ctx.copr_owner == ""
    assert ctx.repo_dir == repo.resolve()


def test_resolve_missing_repo_dir_is_non_fatal(tmp_path: Path) -> None:
    missing_repo = tmp_path / "does-not-exist"
    ctx = AppContext.resolve(
        repo_dir=missing_repo,
        copr_config_path=tmp_path / "missing-copr",
        env={},
    )
    assert ctx.repo_dir == missing_repo.resolve()
    assert ctx.git_owner == ""
    assert ctx.git_repo == ""
