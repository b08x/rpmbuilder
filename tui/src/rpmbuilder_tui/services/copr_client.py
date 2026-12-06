from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from rpmbuilder_tui._module_utils import load_module_util
from rpmbuilder_tui.context import find_collection_root

__all__ = [
    "CoprBuildSummary",
    "CoprClientError",
    "CoprPackageSummary",
    "CoprProjectSummary",
    "CoprReadClient",
    "CoprStatus",
]

_logger = logging.getLogger(__name__)


class CoprClientError(RuntimeError):
    """Raised when a COPR read operation fails or COPR is unavailable."""


class CoprStatus(BaseModel):
    """Availability status for the COPR client."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    available: bool
    reason: str
    owner: str


class CoprProjectSummary(BaseModel):
    """Summary of a COPR project."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    owner: str
    description: str
    chroots: list[str]


class CoprPackageSummary(BaseModel):
    """Summary of a COPR package."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    source_type: str
    auto_rebuild: bool


class CoprBuildSummary(BaseModel):
    """Summary of a COPR build."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    build_id: int
    package_name: str
    state: str
    version: str


def _has_copr_sdk(collection_root: Path | None = None) -> bool:
    copr_mod = load_module_util("copr_api", collection_root or find_collection_root())
    if copr_mod is None:
        return False
    return bool(getattr(copr_mod, "HAS_COPR", False))


def _build_sdk_client(config_path: Path, collection_root: Path | None = None) -> Any:
    copr_mod = load_module_util("copr_api", collection_root or find_collection_root())
    if copr_mod is None:
        raise CoprClientError("plugins/module_utils/copr_api.py could not be loaded")

    try:
        return copr_mod.create_copr_client(config_path)
    except Exception as exc:
        raise CoprClientError(str(exc)) from exc


def _to_project_summary(item: Any, default_owner: str) -> CoprProjectSummary:
    data = dict(item)
    raw_chroots = data.get("chroot_repos") or {}
    chroots = sorted(raw_chroots.keys()) if isinstance(raw_chroots, dict) else sorted(raw_chroots)
    return CoprProjectSummary(
        name=str(data.get("name", "")),
        owner=str(data.get("ownername") or default_owner),
        description=str(data.get("description") or ""),
        chroots=chroots,
    )


def _to_build_summary(item: Any) -> CoprBuildSummary:
    data = dict(item)
    src_pkg = dict(data.get("source_package") or {})
    return CoprBuildSummary(
        build_id=int(data["id"]),
        package_name=str(data.get("package_name") or src_pkg.get("name") or ""),
        state=str(data.get("state") or ""),
        version=str(src_pkg.get("version") or ""),
    )


class CoprReadClient:
    """Read-only COPR client wrapping ``plugins/module_utils/copr_api.py``."""

    def __init__(
        self,
        *,
        config_path: Path | None = None,
        collection_root: Path | None = None,
    ) -> None:
        """Initialize the read-only COPR client."""
        self._config_path = (config_path or (Path.home() / ".config" / "copr")).expanduser()
        self._collection_root = collection_root or find_collection_root()

    def check_status(self, owner: str) -> CoprStatus:
        """Check whether COPR SDK and configuration are available.

        Args:
            owner: Active COPR owner username.

        Returns:
            ``CoprStatus`` describing availability and reason.
        """
        if not self._config_path.is_file():
            return CoprStatus(
                available=False,
                reason=f"COPR config not found: {self._config_path}",
                owner=owner,
            )
        if not _has_copr_sdk(self._collection_root):
            return CoprStatus(
                available=False,
                reason="python3-copr (copr.v3) is not installed",
                owner=owner,
            )
        try:
            _build_sdk_client(self._config_path, self._collection_root)
        except CoprClientError as exc:
            return CoprStatus(available=False, reason=str(exc), owner=owner)
        return CoprStatus(available=True, reason="connected", owner=owner)

    def _require_client(self) -> Any:
        if not self._config_path.is_file():
            raise CoprClientError(f"COPR config not found: {self._config_path}")
        if not _has_copr_sdk(self._collection_root):
            raise CoprClientError("python3-copr (copr.v3) is not installed")
        return _build_sdk_client(self._config_path, self._collection_root)

    def list_projects(self, owner: str) -> list[CoprProjectSummary]:
        """List COPR projects for ``owner``.

        Args:
            owner: COPR owner username.

        Returns:
            List of ``CoprProjectSummary`` items.

        Raises:
            CoprClientError: If COPR is unavailable or the API call fails.
        """
        client = self._require_client()
        try:
            raw_projects = client.project_proxy.get_list(owner)
        except Exception as exc:
            raise CoprClientError(f"Failed to list COPR projects for {owner}: {exc}") from exc

        return [_to_project_summary(item, owner) for item in raw_projects]

    def get_project(self, owner: str, project: str) -> dict[str, Any] | None:
        """Fetch a single COPR project's raw metadata.

        Args:
            owner: COPR owner username.
            project: COPR project name.

        Returns:
            Project dict or ``None`` if absent.
        """
        copr_mod = load_module_util("copr_api", self._collection_root)
        if copr_mod is None:
            raise CoprClientError("plugins/module_utils/copr_api.py could not be loaded")

        client = self._require_client()
        try:
            raw = copr_mod.get_project_safe(client, owner, project)
            return dict(raw) if raw is not None else None
        except Exception as exc:
            raise CoprClientError(str(exc)) from exc

    def list_packages(self, owner: str, project: str) -> list[CoprPackageSummary]:
        """List packages configured in a COPR project.

        Args:
            owner: COPR owner username.
            project: COPR project name.

        Returns:
            List of ``CoprPackageSummary`` items.
        """
        client = self._require_client()
        try:
            raw_packages = client.package_proxy.get_list(owner, project)
        except Exception as exc:
            raise CoprClientError(
                f"Failed to list COPR packages for {owner}/{project}: {exc}"
            ) from exc

        return [
            CoprPackageSummary(
                name=str(dict(item).get("name", "")),
                source_type=str(dict(item).get("source_type") or ""),
                auto_rebuild=bool(dict(item).get("auto_rebuild", False)),
            )
            for item in raw_packages
        ]

    def list_builds(
        self,
        owner: str,
        project: str,
        limit: int = 25,
    ) -> list[CoprBuildSummary]:
        """List recent builds for a COPR project.

        Args:
            owner: COPR owner username.
            project: COPR project name.
            limit: Maximum number of builds to return.

        Returns:
            List of ``CoprBuildSummary`` items.
        """
        client = self._require_client()
        try:
            raw_builds = client.build_proxy.get_list(owner, project)
        except Exception as exc:
            raise CoprClientError(
                f"Failed to list COPR builds for {owner}/{project}: {exc}"
            ) from exc

        return [_to_build_summary(item) for item in list(raw_builds)[:limit]]
