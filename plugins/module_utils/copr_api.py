from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

try:
    from copr.v3 import Client, CoprException

    HAS_COPR = True
except ImportError:  # pragma: no cover - exercised via monkeypatch in unit tests
    Client = None  # type: ignore[assignment,misc]

    class CoprException(Exception):  # type: ignore[no-redef]
        """Fallback exception when python3-copr is unavailable."""

    HAS_COPR = False

__all__ = [
    "CoprApiError",
    "HAS_COPR",
    "INFLIGHT_STATES",
    "create_copr_client",
    "discover_chroots",
    "get_package_safe",
    "get_project_safe",
    "plan_project_changes",
    "plan_prune_builds",
    "sanitize_copr_record",
]

INFLIGHT_STATES = frozenset({"running", "starting", "pending", "importing"})


class CoprApiError(RuntimeError):
    """Raised when COPR configuration, SDK availability, or API calls fail."""


def _version_sort_key(chroot: str) -> tuple[int, str]:
    match = re.search(r"-(\d+)-", chroot)
    return (int(match.group(1)) if match else 0, chroot)


def _is_json_safe(value: Any) -> bool:
    return value is None or isinstance(value, (bool, int, float, str, Mapping, list, tuple))


def _sanitize_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return sanitize_copr_record(value)
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item) for item in value if _is_json_safe(item)]
    return value


def sanitize_copr_record(record: Any) -> dict[str, Any]:
    """Convert a COPR Mapping/Munch into a plain JSON-serializable dict.

    Recursively converts nested ``Mapping``, ``list``, and ``tuple`` values
    to JSON-serializable primitives/containers while omitting dunder keys
    (``__*``) and non-JSON-serializable SDK objects.

    Args:
        record: Raw COPR response record (typically a ``Munch`` or ``Mapping``).

    Returns:
        Sanitized plain ``dict`` safe for ``json.dumps``.
    """
    if not isinstance(record, Mapping):
        return {}
    return {
        str(k): _sanitize_value(v)
        for k, v in record.items()
        if not str(k).startswith("__") and _is_json_safe(v)
    }


def create_copr_client(config_file: str | Path | None = None) -> Any:
    """Instantiate a ``copr.v3.Client`` from a COPR configuration file.

    Args:
        config_file: Path to the COPR config file (defaults to ``~/.config/copr``).

    Returns:
        Configured ``copr.v3.Client`` instance.

    Raises:
        CoprApiError: If ``copr`` is not installed, the config file is missing,
            or ``Client.create_from_config_file`` fails.
    """
    if not HAS_COPR or Client is None:
        raise CoprApiError(
            "python3-copr ('copr.v3') is required for COPR API operations."
        )

    if config_file:
        path = Path(config_file).expanduser()
    elif env_cfg := os.environ.get("COPR_CONFIG"):
        path = Path(env_cfg).expanduser()
    else:
        path = Path.home() / ".config" / "copr"
    if not path.is_file():
        raise CoprApiError(
            f"COPR configuration file not found at '{path}'. "
            "Provide 'config_file' or create ~/.config/copr."
        )

    try:
        return Client.create_from_config_file(str(path))
    except Exception as exc:
        raise CoprApiError(f"Failed to load COPR client from '{path}': {exc}") from exc


def discover_chroots(
    client: Any,
    arches: Sequence[str] = ("x86_64",),
) -> list[str]:
    """Discover the 3 latest stable Fedora, Rawhide, and latest EPEL chroots.

    Args:
        client: ``copr.v3.Client`` instance.
        arches: Target architectures (e.g. ``["x86_64", "aarch64"]``).

    Returns:
        Ordered list of chroot names.

    Raises:
        CoprApiError: If querying ``mock_chroot_proxy.get_list`` fails.
    """
    try:
        raw_chroots = client.mock_chroot_proxy.get_list()
    except Exception as exc:
        raise CoprApiError(f"Failed to list COPR mock chroots: {exc}") from exc

    all_chroots = list(raw_chroots.keys() if isinstance(raw_chroots, dict) else raw_chroots)
    selected: list[str] = []

    for arch in arches:
        fedora_re = re.compile(rf"^fedora-(\d+)-{re.escape(arch)}$")
        epel_re = re.compile(rf"^epel-(\d+)-{re.escape(arch)}$")

        fedoras = sorted(
            [c for c in all_chroots if fedora_re.match(c)],
            key=_version_sort_key,
        )
        epels = sorted(
            [c for c in all_chroots if epel_re.match(c)],
            key=_version_sort_key,
        )

        selected.extend(fedoras[-3:])
        selected.append(f"fedora-rawhide-{arch}")
        if epels:
            selected.append(epels[-1])

    return selected


def get_project_safe(
    client: Any,
    owner: str,
    project: str,
) -> dict[str, Any] | None:
    """Fetch COPR project metadata as a plain dict, or ``None`` if absent.

    Args:
        client: ``copr.v3.Client`` instance.
        owner: COPR owner username.
        project: COPR project name.

    Returns:
        JSON-serializable project dict, or ``None`` if not found.

    Raises:
        CoprApiError: On non-404 API errors.
    """
    try:
        proj = client.project_proxy.get(owner, project)
        return sanitize_copr_record(proj)
    except CoprException as exc:
        if "not found" in str(exc).lower() or "404" in str(exc):
            return None
        raise CoprApiError(f"Failed to fetch COPR project {owner}/{project}: {exc}") from exc
    except Exception as exc:
        raise CoprApiError(f"Failed to fetch COPR project {owner}/{project}: {exc}") from exc


def get_package_safe(
    client: Any,
    owner: str,
    project: str,
    package: str,
) -> dict[str, Any] | None:
    """Fetch COPR package metadata as a plain dict, or ``None`` if absent.

    Args:
        client: ``copr.v3.Client`` instance.
        owner: COPR owner username.
        project: COPR project name.
        package: Package name.

    Returns:
        JSON-serializable package dict, or ``None`` if not found.

    Raises:
        CoprApiError: On non-404 API errors.
    """
    try:
        pkg = client.package_proxy.get(owner, project, package)
        return sanitize_copr_record(pkg)
    except CoprException as exc:
        if "not found" in str(exc).lower() or "404" in str(exc):
            return None
        raise CoprApiError(
            f"Failed to fetch COPR package {owner}/{project}/{package}: {exc}"
        ) from exc
    except Exception as exc:
        raise CoprApiError(
            f"Failed to fetch COPR package {owner}/{project}/{package}: {exc}"
        ) from exc


def plan_project_changes(
    client: Any,
    owner: str,
    project: str,
    chroots: Sequence[str],
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute check-mode-safe project creation/modification plan.

    Args:
        client: ``copr.v3.Client`` instance.
        owner: COPR owner username.
        project: COPR project name.
        chroots: Desired chroot list.
        options: Desired boolean/scalar project options.

    Returns:
        Structured JSON-serializable dict with ``changed``, ``created``,
        ``modified``, ``chroots``, and ``diff`` (``before``/``after``).
    """
    desired_chroots = sorted(set(chroots))
    desired_options = dict(options or {})
    existing = get_project_safe(client, owner, project)

    if existing is None:
        return {
            "changed": True,
            "created": True,
            "modified": False,
            "chroots": desired_chroots,
            "diff": {
                "before": {},
                "after": {"chroots": desired_chroots, **desired_options},
            },
        }

    raw_chroots = existing.get("chroot_repos") or {}
    current_chroots = sorted(raw_chroots.keys()) if isinstance(raw_chroots, dict) else sorted(raw_chroots)
    before: dict[str, Any] = {"chroots": current_chroots}
    after: dict[str, Any] = {"chroots": sorted(set(current_chroots) | set(desired_chroots))}

    for key, val in desired_options.items():
        before[key] = existing.get(key)
        after[key] = val

    modified = before != after
    return {
        "changed": modified,
        "created": False,
        "modified": modified,
        "chroots": after["chroots"],
        "diff": {"before": before, "after": after},
    }


def plan_prune_builds(
    builds: Sequence[dict[str, Any]],
    keep_per_package: int = 1,
) -> dict[str, Any]:
    """Compute check-mode-safe COPR build pruning plan.

    Assumes ``builds`` is ordered newest-first (as returned by COPR API). Keeps
    all in-flight builds plus the newest ``keep_per_package`` finished builds
    per package.

    Args:
        builds: Sequence of build dicts containing ``id``, ``package_name`` (or
            ``source_package.name``), and ``state``.
        keep_per_package: Number of finished builds to retain per package.

    Returns:
        Structured JSON-serializable dict with ``changed``, ``kept_build_ids``,
        ``inflight_build_ids``, ``deleted_build_ids``, and ``diff``.
    """
    kept_counts: dict[str, int] = {}
    kept_ids: list[int] = []
    inflight_ids: list[int] = []
    delete_ids: list[int] = []

    for build in builds:
        build_id = int(build["id"])
        state = str(build.get("state", "")).lower()
        pkg_name = str(
            build.get("package_name")
            or (build.get("source_package") or {}).get("name")
            or ""
        )

        if state in INFLIGHT_STATES:
            inflight_ids.append(build_id)
            continue

        seen = kept_counts.get(pkg_name, 0)
        if seen < keep_per_package:
            kept_counts[pkg_name] = seen + 1
            kept_ids.append(build_id)
        else:
            delete_ids.append(build_id)

    return {
        "changed": bool(delete_ids),
        "kept_build_ids": kept_ids,
        "inflight_build_ids": inflight_ids,
        "deleted_build_ids": delete_ids,
        "diff": {
            "before": {"build_count": len(builds)},
            "after": {"build_count": len(builds) - len(delete_ids), "pruned": delete_ids},
        },
    }
