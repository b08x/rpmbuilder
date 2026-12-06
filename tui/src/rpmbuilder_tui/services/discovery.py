from __future__ import annotations

import logging
import re
import shutil
from collections.abc import Sequence
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from rpmbuilder_tui._module_utils import load_module_util
from rpmbuilder_tui.context import find_collection_root

__all__ = [
    "DiscoveryError",
    "PackageInfo",
    "discover_packages",
    "list_scaffold_templates",
]

_logger = logging.getLogger(__name__)

_TAG_RE = re.compile(r"^(Name|Version|Release|Summary)\s*:\s*(.+)$", re.MULTILINE | re.IGNORECASE)
_HAS_RPMSPEC = bool(shutil.which("rpmspec"))
_HAS_SPECFILE = False


class DiscoveryError(RuntimeError):
    """Raised when package or template discovery fails."""


class PackageInfo(BaseModel):
    """Discovered RPM package metadata."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    version: str
    release: str
    summary: str
    spec_path: Path
    package_dir: Path
    template_kind: str


def _parse_spec_regex(spec_path: Path) -> dict[str, str]:
    text = spec_path.read_text(encoding="utf-8")
    tags: dict[str, str] = {}
    for match in _TAG_RE.finditer(text):
        key = match.group(1).lower()
        if key not in tags:
            tags[key] = match.group(2).strip()
    return tags


def _query_via_rpmspec(spec_path: Path, spec_mod: object) -> dict[str, str] | None:
    try:
        query_fn = getattr(spec_mod, "query_spec_tags")
        lines = query_fn(
            spec_path,
            query_fmt="%{NAME}\n%{VERSION}\n%{RELEASE}\n%{SUMMARY}\n",
        )
        if len(lines) >= 4:
            return {
                "name": lines[0],
                "version": lines[1],
                "release": lines[2],
                "summary": lines[3],
            }
    except Exception as exc:
        _logger.debug("rpmspec query fallback for %s: %s", spec_path, exc)
    return None


def _query_via_specfile(spec_path: Path, spec_mod: object) -> dict[str, str] | None:
    try:
        load_fn = getattr(spec_mod, "load_spec")
        spec_obj = load_fn(spec_path)
        return {
            "name": str(getattr(spec_obj, "name", "") or ""),
            "version": str(getattr(spec_obj, "version", "") or ""),
            "release": str(getattr(spec_obj, "release", "") or ""),
            "summary": str(getattr(spec_obj, "summary", "") or ""),
        }
    except Exception as exc:
        _logger.debug("specfile load fallback for %s: %s", spec_path, exc)
    return None


def _query_spec_metadata(spec_path: Path, collection_root: Path) -> dict[str, str]:
    spec_mod = load_module_util("spec", collection_root)
    if spec_mod is None:
        return _parse_spec_regex(spec_path)

    for enabled, backend in (
        (_HAS_RPMSPEC, _query_via_rpmspec),
        (_HAS_SPECFILE, _query_via_specfile),
    ):
        if not enabled:
            continue
        result = backend(spec_path, spec_mod)
        if result is not None:
            return result
    return _parse_spec_regex(spec_path)


def _infer_template_kind(spec_path: Path) -> str:
    text = spec_path.read_text(encoding="utf-8").lower()
    markers: tuple[tuple[str, str], ...] = (
        ("cargo_prep", "rust"),
        ("%pyproject_", "python"),
        ("golang", "go"),
        ("electron", "electron"),
        ("nerd", "nerd-fonts"),
        ("fontpkg", "font"),
        ("icon", "icon-theme"),
        ("wallpaper", "wallpaper"),
        ("fish", "fish-plugin"),
        ("bun", "bun"),
    )
    for needle, kind in markers:
        if needle in text:
            return kind
    return "unknown"


def _scan_package_dirs_fs(
    repo_dir: Path,
    packages: Sequence[str] | None = None,
) -> list[Path]:
    pkg_root = repo_dir / "packages"
    if not pkg_root.is_dir():
        return []
    dirs = {spec_file.parent for spec_file in pkg_root.glob("*/*.spec")}
    if not packages:
        return sorted(dirs)
    pkg_filter = set(packages)
    return sorted(d for d in dirs if d.name in pkg_filter)


def _find_package_dirs(
    repo_dir: Path,
    collection_root: Path,
    packages: Sequence[str] | None = None,
) -> list[Path]:
    repo_mod = load_module_util("repo", collection_root)
    if repo_mod is not None:
        try:
            return [Path(p) for p in repo_mod.discover_package_dirs(repo_dir, packages=packages)]
        except RuntimeError as exc:
            _logger.debug("Falling back to filesystem spec scan in %s: %s", repo_dir, exc)

    return _scan_package_dirs_fs(repo_dir, packages=packages)


def _build_package_info(pkg_dir: Path, collection_root: Path) -> PackageInfo | None:
    specs = sorted(pkg_dir.glob("*.spec"))
    if not specs:
        return None
    spec_path = specs[0]
    tags = _query_spec_metadata(spec_path, collection_root)
    return PackageInfo(
        name=tags.get("name", "") or pkg_dir.name,
        version=tags.get("version", "") or "0.0.0",
        release=tags.get("release", "") or "1",
        summary=tags.get("summary", ""),
        spec_path=spec_path,
        package_dir=pkg_dir,
        template_kind=_infer_template_kind(spec_path),
    )


def discover_packages(
    repo_dir: Path,
    collection_root: Path | None = None,
    packages: Sequence[str] | None = None,
) -> list[PackageInfo]:
    """Discover RPM packages and parse their spec metadata.

    Args:
        repo_dir: Target RPM packages repository directory.
        collection_root: Optional collection root path.
        packages: Optional package name filter.

    Returns:
        List of ``PackageInfo`` records sorted by package directory.
    """
    resolved_collection = collection_root or find_collection_root()
    pkg_dirs = _find_package_dirs(repo_dir, resolved_collection, packages=packages)
    infos = [_build_package_info(pkg_dir, resolved_collection) for pkg_dir in pkg_dirs]
    return [info for info in infos if info is not None]


def _find_kinds_start(lines: list[str]) -> int | None:
    for index, line in enumerate(lines):
        if line.strip().startswith("scaffold_template_kinds:"):
            return index
    return None


def _collect_yaml_list_items(lines: list[str]) -> list[str]:
    kinds: list[str] = []
    for raw_line in lines:
        stripped = raw_line.strip()
        if stripped.startswith("- "):
            kinds.append(stripped[2:].strip().strip("\"'"))
        elif stripped and not stripped.startswith("#"):
            break
    return kinds


def _parse_yaml_kinds(defaults_path: Path) -> list[str]:
    if not defaults_path.is_file():
        return []
    lines = defaults_path.read_text(encoding="utf-8").splitlines()
    start = _find_kinds_start(lines)
    if start is None:
        return []
    return _collect_yaml_list_items(lines[start + 1 :])


def list_scaffold_templates(collection_root: Path) -> list[str]:
    """List available scaffold spec template kinds from the collection.

    Args:
        collection_root: Root directory of the ``syncopated.rpmbuilder`` collection.

    Returns:
        List of template kind names (e.g. ``["bin", "bun", ...]``).
    """
    defaults_path = collection_root / "roles" / "scaffold" / "defaults" / "main.yml"
    kinds = _parse_yaml_kinds(defaults_path)
    if kinds:
        return kinds

    templates_dir = collection_root / "roles" / "scaffold" / "templates"
    if not templates_dir.is_dir():
        return []
    return sorted(p.name.removesuffix(".spec.j2") for p in templates_dir.glob("*.spec.j2"))
