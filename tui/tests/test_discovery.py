from __future__ import annotations

import subprocess
from pathlib import Path

from rpmbuilder_tui.context import find_collection_root
from rpmbuilder_tui.services.discovery import (
    PackageInfo,
    _build_package_info,
    discover_packages,
    list_scaffold_templates,
)


def _create_spec_repo(repo_dir: Path, specs: dict[str, str], *, git_init: bool = True) -> None:
    for pkg_name, content in specs.items():
        pkg_dir = repo_dir / "packages" / pkg_name
        pkg_dir.mkdir(parents=True, exist_ok=True)
        (pkg_dir / f"{pkg_name}.spec").write_text(content, encoding="utf-8")

    if git_init:
        subprocess.run(["git", "init", str(repo_dir)], check=True, capture_output=True)
        subprocess.run(
            ["git", "-C", str(repo_dir), "add", "packages"],
            check=True,
            capture_output=True,
        )


def test_discover_packages_with_regex_fallback(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    _create_spec_repo(
        repo,
        {
            "alpha-cli": (
                "Name:           alpha-cli\n"
                "Version:        1.2.3\n"
                "Release:        1%{?dist}\n"
                "Summary:        Alpha command line tool\n"
                "License:        MIT\n"
            ),
            "beta-font": (
                "Name:           beta-font\n"
                "Version:        2.0.0\n"
                "Release:        3%{?dist}\n"
                "Summary:        Beta monospace font\n"
                "%build\n"
            ),
        },
    )

    monkeypatch.setattr("rpmbuilder_tui.services.discovery._HAS_RPMSPEC", False)
    monkeypatch.setattr("rpmbuilder_tui.services.discovery._HAS_SPECFILE", False)

    collection_root = find_collection_root()
    packages = discover_packages(repo, collection_root=collection_root)

    assert len(packages) == 2
    assert isinstance(packages[0], PackageInfo)
    assert packages[0].name == "alpha-cli"
    assert packages[0].version == "1.2.3"
    assert packages[0].release == "1%{?dist}"
    assert packages[0].summary == "Alpha command line tool"
    assert packages[0].spec_path == repo / "packages" / "alpha-cli" / "alpha-cli.spec"
    assert packages[0].package_dir == repo / "packages" / "alpha-cli"

    assert packages[1].name == "beta-font"
    assert packages[1].version == "2.0.0"


def test_discover_packages_non_git_fallback(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "plain-repo"
    _create_spec_repo(
        repo,
        {
            "gamma": (
                "Name: gamma\n"
                "Version: 0.4.0\n"
                "Release: 1\n"
                "Summary: Gamma tool\n"
            ),
        },
        git_init=False,
    )

    monkeypatch.setattr("rpmbuilder_tui.services.discovery._HAS_RPMSPEC", False)
    monkeypatch.setattr("rpmbuilder_tui.services.discovery._HAS_SPECFILE", False)

    packages = discover_packages(repo, collection_root=find_collection_root())

    assert len(packages) == 1
    assert packages[0].name == "gamma"
    assert packages[0].version == "0.4.0"


def test_list_scaffold_templates_returns_all_twelve() -> None:
    collection_root = find_collection_root()
    templates = list_scaffold_templates(collection_root)

    assert len(templates) == 12
    assert "bin" in templates
    assert "python" in templates
    assert "rust" in templates
    assert "go" in templates
    assert "wallpaper" in templates


def test_discover_packages_with_filter_and_rpmspec_backend(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo = tmp_path / "filtered-repo"
    _create_spec_repo(
        repo,
        {
            "alpha": "Name: alpha\nVersion: 1.0\nRelease: 1\nSummary: A\n",
            "beta": "Name: beta\nVersion: 2.0\nRelease: 1\nSummary: B\n",
        },
        git_init=False,
    )

    class _FakeSpecMod:
        @staticmethod
        def query_spec_tags(spec_path: Path, query_fmt: str) -> list[str]:
            return [spec_path.stem, "9.9.9", "2.fc42", "From rpmspec"]

    monkeypatch.setattr("rpmbuilder_tui.services.discovery._HAS_RPMSPEC", True)
    monkeypatch.setattr("rpmbuilder_tui.services.discovery._HAS_SPECFILE", False)
    monkeypatch.setattr(
        "rpmbuilder_tui.services.discovery.load_module_util",
        lambda name, _root: _FakeSpecMod() if name == "spec" else None,
    )

    packages = discover_packages(repo, collection_root=tmp_path, packages=["beta"])
    assert len(packages) == 1
    assert packages[0].name == "beta"
    assert packages[0].version == "9.9.9"
    assert packages[0].summary == "From rpmspec"


def test_discover_packages_missing_packages_dir_returns_empty(tmp_path: Path) -> None:
    assert discover_packages(tmp_path, collection_root=tmp_path) == []

    empty_pkg = tmp_path / "packages" / "empty-dir"
    empty_pkg.mkdir(parents=True)
    assert _build_package_info(empty_pkg, tmp_path) is None
    assert discover_packages(tmp_path, collection_root=tmp_path) == []


def test_list_scaffold_templates_fallbacks(tmp_path: Path) -> None:
    assert list_scaffold_templates(tmp_path) == []

    templates_dir = tmp_path / "roles" / "scaffold" / "templates"
    templates_dir.mkdir(parents=True)
    (templates_dir / "rust.spec.j2").write_text("", encoding="utf-8")
    (templates_dir / "bin.spec.j2").write_text("", encoding="utf-8")
    assert list_scaffold_templates(tmp_path) == ["bin", "rust"]

    defaults_dir = tmp_path / "roles" / "scaffold" / "defaults"
    defaults_dir.mkdir(parents=True)
    (defaults_dir / "main.yml").write_text("other_key: true\n", encoding="utf-8")
    assert list_scaffold_templates(tmp_path) == ["bin", "rust"]
