from __future__ import annotations

import argparse
import logging
from collections.abc import Sequence

from rpmbuilder_tui.app import RpmbuildApp
from rpmbuilder_tui.context import AppContext

__all__ = ["build_parser", "main"]

_logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for ``rpmbuilder-tui``.

    Returns:
        Configured ``argparse.ArgumentParser``.
    """
    parser = argparse.ArgumentParser(
        prog="rpmbuilder-tui",
        description="Textual TUI for the syncopated.rpmbuilder Ansible collection.",
    )
    parser.add_argument(
        "--repo-dir",
        default=None,
        help="Path to the target RPM packages git repository (or RPMBUILDER_REPO_DIR).",
    )
    parser.add_argument(
        "--copr-owner",
        default=None,
        help="COPR owner username (or COPR_OWNER / ~/.config/copr).",
    )
    parser.add_argument(
        "--copr-project",
        default=None,
        help="COPR project name (or COPR_PROJECT / git repo name).",
    )
    parser.add_argument(
        "--ee",
        action="store_true",
        default=False,
        help="Run playbooks inside the Execution Environment via ansible-navigator.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        default=False,
        help="Start with global Ansible Check Mode (--check --diff) enabled.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``rpmbuilder-tui``.

    Args:
        argv: Optional argument list (defaults to ``sys.argv[1:]``).

    Returns:
        Process exit code.
    """
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    ctx = AppContext.resolve(
        repo_dir=args.repo_dir,
        copr_owner=args.copr_owner,
        copr_project=args.copr_project,
        ee_mode=args.ee,
        check_mode=args.check,
    )
    _logger.debug("Resolved AppContext: %s", ctx)
    app = RpmbuildApp(context=ctx)
    app.run()
    return 0
