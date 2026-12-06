from __future__ import annotations

import configparser
import logging
import os
from collections.abc import Mapping
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from rpmbuilder_tui._module_utils import load_module_util

__all__ = [
    "AppContext",
    "ContextError",
    "find_collection_root",
    "read_copr_config_owner",
]

_logger = logging.getLogger(__name__)


class ContextError(RuntimeError):
    """Raised when application context resolution encounters an invalid state."""


def find_collection_root(start: Path | None = None) -> Path:
    """Locate the ``syncopated.rpmbuilder`` collection root directory.

    Walks upward from ``start`` (or this module's location) looking for a
    directory containing both ``galaxy.yml`` and ``playbooks/``. Falls back to
    the current working directory if none is found.

    Args:
        start: Optional starting path for the upward search.

    Returns:
        Resolved collection root ``Path``.
    """
    origin = (start or Path(__file__)).resolve()
    candidates = [origin, *origin.parents]
    for candidate in candidates:
        if (candidate / "galaxy.yml").is_file() and (candidate / "playbooks").is_dir():
            return candidate
    return Path.cwd().resolve()


def read_copr_config_owner(config_path: Path | None = None) -> str:
    """Read the default ``username`` from a COPR INI configuration file.

    Args:
        config_path: Optional path to the COPR config file (defaults to
            ``~/.config/copr``).

    Returns:
        Configured username string, or ``""`` if missing or unreadable.
    """
    path = (config_path or (Path.home() / ".config" / "copr")).expanduser()
    if not path.is_file():
        return ""

    parser = configparser.ConfigParser()
    try:
        parser.read(path, encoding="utf-8")
    except (configparser.Error, OSError) as exc:
        _logger.warning("Failed to parse COPR config %s: %s", path, exc)
        return ""

    return parser.get("copr-cli", "username", fallback="").strip()


def _read_git_remote_info(repo_dir: Path, collection_root: Path) -> tuple[str, str]:
    repo_mod = load_module_util("repo", collection_root)
    if repo_mod is None:
        return ("", "")

    info = repo_mod.parse_git_remote(repo_dir=repo_dir)
    return (info.get("git_owner", ""), info.get("git_repo", ""))


def _first_non_empty(*values: str | None) -> str:
    for value in values:
        if value and value.strip():
            return value.strip()
    return ""


class AppContext(BaseModel):
    """Resolved runtime context for the ``rpmbuilder-tui`` application."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    repo_dir: Path
    collection_root: Path
    copr_owner: str
    copr_project: str
    git_owner: str
    git_repo: str
    packager: str
    ee_mode: bool
    check_mode: bool

    @classmethod
    def resolve(
        cls,
        *,
        repo_dir: Path | str | None = None,
        copr_owner: str | None = None,
        copr_project: str | None = None,
        git_owner: str | None = None,
        git_repo: str | None = None,
        packager: str | None = None,
        ee_mode: bool = False,
        check_mode: bool = False,
        collection_root: Path | str | None = None,
        copr_config_path: Path | str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> AppContext:
        """Resolve context from CLI flags, env vars, git remote, and COPR config.

        Args:
            repo_dir: Target RPM packages repository directory.
            copr_owner: COPR owner override.
            copr_project: COPR project override.
            git_owner: Git host owner override.
            git_repo: Git repository name override.
            packager: RPM packager identity override.
            ee_mode: Whether Execution Environment mode is enabled.
            check_mode: Whether Ansible check mode (``--check --diff``) is enabled.
            collection_root: Optional collection root override.
            copr_config_path: Optional path to ``~/.config/copr``.
            env: Optional environment mapping (defaults to ``os.environ``).

        Returns:
            Immutable ``AppContext`` instance.
        """
        environ = env if env is not None else os.environ
        resolved_collection = (
            Path(collection_root).expanduser().resolve()
            if collection_root
            else find_collection_root()
        )
        raw_repo = repo_dir or environ.get("RPMBUILDER_REPO_DIR") or Path.cwd()
        resolved_repo = Path(raw_repo).expanduser().resolve()

        remote_owner, remote_repo = _read_git_remote_info(resolved_repo, resolved_collection)
        resolved_git_owner = _first_non_empty(
            git_owner, environ.get("GITHUB_OWNER"), remote_owner
        )
        resolved_git_repo = _first_non_empty(
            git_repo, environ.get("GITHUB_REPO"), remote_repo
        )

        ini_path = Path(copr_config_path) if copr_config_path else None
        ini_owner = read_copr_config_owner(ini_path)
        resolved_copr_owner = _first_non_empty(
            copr_owner, environ.get("COPR_OWNER"), ini_owner, resolved_git_owner
        )
        resolved_copr_project = _first_non_empty(
            copr_project, environ.get("COPR_PROJECT"), resolved_git_repo
        )
        resolved_packager = _first_non_empty(packager, environ.get("RPMBUILDER_PACKAGER"))

        return cls(
            repo_dir=resolved_repo,
            collection_root=resolved_collection,
            copr_owner=resolved_copr_owner,
            copr_project=resolved_copr_project,
            git_owner=resolved_git_owner,
            git_repo=resolved_git_repo,
            packager=resolved_packager,
            ee_mode=bool(ee_mode),
            check_mode=bool(check_mode),
        )
