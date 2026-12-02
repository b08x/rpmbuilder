from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Sequence

__all__ = [
    "discover_package_dirs",
    "list_tracked_files",
    "parse_git_remote",
]

_SCHEME_RE = re.compile(
    r"^[a-zA-Z][a-zA-Z0-9+.-]*://([^/]+)/(.+)/([^/]+?)(?:\.git)?/?$"
)
_SCP_RE = re.compile(r"^(?:[^@]+@)?([^:/]+):(.+)/([^/]+?)(?:\.git)?/?$")


def _read_origin_url(repo_dir: str | Path | None) -> str:
    cwd = str(repo_dir) if repo_dir is not None else None
    proc = subprocess.run(
        ["git", *(["-C", cwd] if cwd else []), "remote", "get-url", "origin"],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout.strip() if proc.returncode == 0 else ""


def _host_bases(git_host: str) -> tuple[str, str, str]:
    if git_host == "github.com":
        return (
            "https://github.com",
            "https://raw.githubusercontent.com",
            "https://api.github.com",
        )
    if git_host == "gitlab.com":
        return (
            "https://gitlab.com",
            "https://gitlab.com",
            "https://gitlab.com/api/v4",
        )
    if git_host == "codeberg.org":
        return (
            "https://codeberg.org",
            "https://codeberg.org",
            "https://codeberg.org/api/v1",
        )
    base = f"https://{git_host}"
    return (base, base, f"{base}/api/v1")


def parse_git_remote(
    remote_url: str = "",
    repo_dir: str | Path | None = None,
) -> dict[str, str]:
    """Parse a git remote URL into host, owner, repo, and API/web/raw base URLs.

    Mirrors ``fedora-packages/tools/host.sh``: supports ``https://``, ``git@``,
    and ``ssh://`` remotes, keeps only the last path segment for nested GitLab
    groups, strips ``.git``, and falls back to ``github.com`` when unparseable.

    Args:
        remote_url: Git remote URL to parse. When empty, reads ``origin`` from
            ``repo_dir`` (or current working directory).
        repo_dir: Optional repository path used when ``remote_url`` is empty.

    Returns:
        Dictionary containing ``git_url``, ``git_host``, ``git_owner``,
        ``git_repo``, ``git_repo_clean``, ``git_slug``, ``git_web_base``,
        ``git_raw_base``, and ``git_api_base``.
    """
    url = remote_url.strip() if remote_url else _read_origin_url(repo_dir)
    raw_host = ""
    git_owner = ""
    git_repo = ""

    scheme_match = _SCHEME_RE.match(url)
    if scheme_match:
        raw_host = scheme_match.group(1)
        git_owner = scheme_match.group(2).rsplit("/", 1)[-1]
        git_repo = scheme_match.group(3)
    else:
        scp_match = _SCP_RE.match(url)
        if scp_match:
            raw_host = scp_match.group(1)
            git_owner = scp_match.group(2).rsplit("/", 1)[-1]
            git_repo = scp_match.group(3)

    git_host = raw_host.split("@")[-1].split(":")[0] or "github.com"
    if git_repo.endswith(".git"):
        git_repo = git_repo[:-4]
    git_repo_clean = git_repo
    git_slug = f"{git_owner}/{git_repo_clean}"
    git_web_base, git_raw_base, git_api_base = _host_bases(git_host)

    return {
        "git_url": url,
        "git_host": git_host,
        "git_owner": git_owner,
        "git_repo": git_repo,
        "git_repo_clean": git_repo_clean,
        "git_slug": git_slug,
        "git_web_base": git_web_base,
        "git_raw_base": git_raw_base,
        "git_api_base": git_api_base,
    }


def list_tracked_files(
    repo_dir: str | Path,
    pattern: str | None = None,
) -> list[str]:
    """List git-tracked files in ``repo_dir`` using ``git ls-files -z``.

    Args:
        repo_dir: Path to the target git repository.
        pattern: Optional pathspec filter passed to ``git ls-files``.

    Returns:
        Sorted list of repository-relative file paths.

    Raises:
        RuntimeError: If ``git ls-files`` exits with a non-zero status.
    """
    cmd = ["git", "-C", str(repo_dir), "ls-files", "-z"]
    if pattern:
        cmd.append(pattern)

    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git ls-files failed in {repo_dir}: {err}")

    entries = [
        item.decode("utf-8", errors="surrogateescape")
        for item in proc.stdout.split(b"\x00")
        if item
    ]
    return sorted(entries)


def discover_package_dirs(
    repo_dir: str | Path,
    packages: Sequence[str] | None = None,
) -> list[Path]:
    """Discover ``packages/<name>`` directories containing tracked ``.spec`` files.

    Args:
        repo_dir: Path to the target git repository.
        packages: Optional sequence of package names to filter results.

    Returns:
        Sorted list of resolved package directory ``Path`` objects.
    """
    root = Path(repo_dir)
    tracked_specs = list_tracked_files(root, "packages/*/*.spec")
    package_filter = {pkg for pkg in (packages or []) if pkg}

    dirs: set[Path] = set()
    for rel_spec in tracked_specs:
        pkg_dir = root / Path(rel_spec).parent
        if package_filter and pkg_dir.name not in package_filter:
            continue
        dirs.add(pkg_dir)

    return sorted(dirs)
