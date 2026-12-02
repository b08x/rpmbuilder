from __future__ import annotations

import datetime as _dt
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Mapping

try:
    from specfile import Specfile

    HAS_SPECFILE = True
except ImportError:  # pragma: no cover - exercised via monkeypatch in unit tests
    Specfile = None  # type: ignore[assignment,misc]
    HAS_SPECFILE = False

__all__ = [
    "DEFAULT_TEMPLATE_VALUES",
    "HAS_SPECFILE",
    "PLACEHOLDER_PATTERN",
    "SpecError",
    "expand_spec",
    "find_unreplaced_placeholders",
    "load_spec",
    "query_spec_tags",
    "render_spec",
    "render_spec_file",
]

PLACEHOLDER_PATTERN = re.compile(r"__[A-Z0-9_]+__")

DEFAULT_TEMPLATE_VALUES: dict[str, str] = {
    "__VERSION__": "0.0.1",
    "__SUMMARY__": "Template check",
    "__LICENSE__": "MIT",
    "__URL__": "https://example.com",
    "__TAG__": "1970-01-01",
    "__COMMIT__": "0123456789abcdef0123456789abcdef0123456789ab",
    "__SNAPSHOT__": "19700101",
    "__LICENSEFILE__": "LICENSE",
    "__AUTHOR__": "Upstream authors",
    "__THEMEPREFIX__": "Payload",
    "__PAYLOAD_DIR__": "payload",
    "__PAYLOADDIR__": "payload-dir",
    "__EXTRAREQ__": "",
    "__EXTRAINSTALL__": "",
    "__EXTRAFILES__": "",
    "__SKIP__": "",
    "__BUILD_CMD__": "true",
    "__BUILD_OUTPUT__": "dist/app",
    "__PACKAGER__": "Template Check <check@localhost>",
}


class SpecError(RuntimeError):
    """Raised when specfile parsing, rendering, or rpmspec invocation fails."""


def load_spec(
    spec_path: str | Path,
    sourcedir: str | Path | None = None,
) -> Any:
    """Load an RPM spec file using ``python3-specfile``.

    Args:
        spec_path: Path to the ``.spec`` file.
        sourcedir: Optional source directory passed to ``Specfile``.

    Returns:
        Instantiated ``specfile.Specfile`` object.

    Raises:
        SpecError: If ``python3-specfile`` is unavailable or the file is missing.
    """
    if not HAS_SPECFILE or Specfile is None:
        raise SpecError(
            "python3-specfile ('specfile' package) is required to parse spec files."
        )
    path = Path(spec_path)
    if not path.is_file():
        raise SpecError(f"Spec file not found: {path}")
    return Specfile(path, sourcedir=sourcedir)


def _require_rpmspec() -> str:
    binary = shutil.which("rpmspec")
    if not binary:
        raise SpecError("'rpmspec' binary was not found in PATH.")
    return binary


def expand_spec(spec_path: str | Path) -> str:
    """Expand an RPM spec file via ``rpmspec -P``.

    Args:
        spec_path: Path to the ``.spec`` file.

    Returns:
        Expanded spec text.

    Raises:
        SpecError: If ``rpmspec`` is missing or returns a non-zero exit code.
    """
    binary = _require_rpmspec()
    path = Path(spec_path)
    if not path.is_file():
        raise SpecError(f"Spec file not found: {path}")

    proc = subprocess.run(
        [binary, "-P", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise SpecError(f"rpmspec -P failed for {path}: {proc.stderr.strip()}")
    return proc.stdout


def query_spec_tags(
    spec_path: str | Path,
    query_fmt: str = "%{NAME}\n%{VERSION}\n%{RELEASE}\n",
) -> list[str]:
    """Query tags from a spec file via ``rpmspec -q --qf``.

    Args:
        spec_path: Path to the ``.spec`` file.
        query_fmt: RPM query format string.

    Returns:
        Non-empty output lines returned by ``rpmspec``.

    Raises:
        SpecError: If ``rpmspec`` is missing or fails.
    """
    binary = _require_rpmspec()
    path = Path(spec_path)
    if not path.is_file():
        raise SpecError(f"Spec file not found: {path}")

    proc = subprocess.run(
        [binary, "-q", "--qf", query_fmt, str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise SpecError(f"rpmspec -q failed for {path}: {proc.stderr.strip()}")
    return [line for line in proc.stdout.splitlines() if line != ""]


def render_spec(
    template_text: str,
    name: str,
    values: Mapping[str, str] | None = None,
    full: bool = False,
) -> str:
    """Render a spec template by substituting ``__PLACEHOLDER__`` tokens.

    ``___NAME__`` is substituted before ``__NAME__`` because the latter is a
    substring of the former.

    Args:
        template_text: Raw template content.
        name: Package name used for ``__NAME__``, ``___NAME__``, and derived
            defaults when ``full=True``.
        values: Optional mapping of placeholder tokens (or bare keys) to values.
        full: When True, populate all known template placeholders with dummy
            defaults (mirrored from ``fedora-packages/tools/lib.sh``) before
            applying ``values``.

    Returns:
        Rendered spec text.
    """
    replacements: dict[str, str] = {}
    if full:
        today = _dt.date.today().strftime("%a %b %d %Y")
        replacements.update(DEFAULT_TEMPLATE_VALUES)
        replacements.update(
            {
                "__SOURCE0__": f"https://example.com/{name}-%{{version}}.tar.gz",
                "__SOURCE1__": f"https://example.com/{name}-%{{version}}-extra.tar.gz",
                "__APPID__": f"org.example.{name}",
                "__GOIPATH__": f"github.com/example/{name}",
                "__BIN__": name,
                "__DATE__": today,
            }
        )

    if values:
        for raw_key, raw_val in values.items():
            key = raw_key if raw_key.startswith("__") else f"__{raw_key.upper()}__"
            replacements[key] = raw_val

    rendered = template_text.replace("___NAME__", f"_{name}").replace("__NAME__", name)
    for token, replacement in replacements.items():
        if token in ("___NAME__", "__NAME__"):
            continue
        rendered = rendered.replace(token, replacement)
    return rendered


def render_spec_file(
    template_path: str | Path,
    out_path: str | Path,
    name: str,
    values: Mapping[str, str] | None = None,
    full: bool = False,
) -> str:
    """Read ``template_path``, render it, and write the result to ``out_path``.

    Args:
        template_path: Path to the source spec template.
        out_path: Destination path for the rendered spec.
        name: Package name.
        values: Optional placeholder overrides.
        full: Whether to populate all known template placeholders.

    Returns:
        Rendered spec text.
    """
    src = Path(template_path)
    dst = Path(out_path)
    rendered = render_spec(src.read_text(encoding="utf-8"), name=name, values=values, full=full)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(rendered, encoding="utf-8")
    return rendered


def find_unreplaced_placeholders(text: str) -> list[str]:
    """Find any remaining ``__[A-Z0-9_]+__`` placeholders in rendered spec text.

    Catches multi-word and digit-containing tokens such as ``__BUILD_CMD__``,
    ``__BUILD_OUTPUT__``, and ``__PAYLOAD_DIR__``.

    Args:
        text: Spec content to inspect.

    Returns:
        Ordered list of unique unreplaced placeholder tokens.
    """
    seen: dict[str, None] = {}
    for match in PLACEHOLDER_PATTERN.findall(text):
        seen.setdefault(match, None)
    return list(seen.keys())
