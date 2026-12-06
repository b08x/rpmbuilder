from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

__all__ = ["AnsibleRunner", "RunnerError", "RunnerResult"]

_logger = logging.getLogger(__name__)

LineCallback = Callable[[str], Awaitable[None] | None]


class RunnerError(RuntimeError):
    """Raised when an Ansible playbook subprocess cannot be started."""


class RunnerResult(BaseModel):
    """Outcome of an Ansible playbook or EE runner execution."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    returncode: int
    command: list[str]
    check_mode: bool
    ee_mode: bool


async def _emit_line(callback: LineCallback | None, line: str) -> None:
    if callback is None:
        return
    maybe_awaitable = callback(line)
    if inspect.isawaitable(maybe_awaitable):
        await maybe_awaitable


class AnsibleRunner:
    """Async subprocess runner for ``syncopated.rpmbuilder`` playbooks."""

    def __init__(self, *, collection_root: Path) -> None:
        """Initialize the runner with the collection root directory."""
        self._collection_root = collection_root.resolve()

    @property
    def collection_root(self) -> Path:
        """Return the collection root used as ``cwd`` for playbook runs."""
        return self._collection_root

    def build_command(
        self,
        playbook: str,
        *,
        extra_vars: Mapping[str, Any] | None = None,
        check_mode: bool = False,
        ee_mode: bool = False,
        tags: Sequence[str] | None = None,
    ) -> list[str]:
        """Build the ``ansible-playbook`` or ``ansible-navigator`` command list.

        Args:
            playbook: Playbook filename relative to ``playbooks/`` (e.g. ``validate.yml``).
            extra_vars: Optional extra variables serialized as JSON via ``-e``.
            check_mode: Whether to append ``--check --diff``.
            ee_mode: Whether to invoke ``ansible-navigator run ... --mode stdout``.
            tags: Optional Ansible tags to pass via ``--tags``.

        Returns:
            Command argument list.
        """
        playbook_rel = f"playbooks/{playbook}" if "/" not in playbook else playbook
        if ee_mode:
            cmd = ["ansible-navigator", "run", playbook_rel, "--mode", "stdout"]
        else:
            cmd = ["ansible-playbook", playbook_rel]

        if check_mode:
            cmd.extend(["--check", "--diff"])
        if tags:
            cmd.extend(["--tags", ",".join(tags)])
        if extra_vars:
            cmd.extend(["-e", json.dumps(dict(extra_vars))])
        return cmd

    async def _spawn_playbook(
        self,
        cmd: list[str],
        *,
        env: Mapping[str, str] | None = None,
    ) -> asyncio.subprocess.Process:
        merged_env = {**os.environ, **env} if env is not None else None
        try:
            return await asyncio.create_subprocess_exec(
                *cmd,
                cwd=str(self._collection_root),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                env=merged_env,
            )
        except FileNotFoundError as exc:
            raise RunnerError(f"Executable '{cmd[0]}' not found in PATH") from exc
        except OSError as exc:
            raise RunnerError(f"Failed to start '{cmd[0]}': {exc}") from exc

    async def _stream_output(
        self,
        proc: asyncio.subprocess.Process,
        on_line: LineCallback | None,
    ) -> int:
        if proc.stdout is not None:
            while True:
                raw_line = await proc.stdout.readline()
                if not raw_line:
                    break
                text = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
                await _emit_line(on_line, text)
        return await proc.wait()

    async def run_playbook(
        self,
        playbook: str,
        *,
        extra_vars: Mapping[str, Any] | None = None,
        check_mode: bool = False,
        ee_mode: bool = False,
        tags: Sequence[str] | None = None,
        on_line: LineCallback | None = None,
        env: Mapping[str, str] | None = None,
    ) -> RunnerResult:
        """Run a playbook asynchronously and stream combined stdout/stderr lines.

        Args:
            playbook: Playbook filename relative to ``playbooks/``.
            extra_vars: Optional extra variables passed as JSON ``-e``.
            check_mode: Whether to pass ``--check --diff``.
            ee_mode: Whether to run inside EE via ``ansible-navigator``.
            tags: Optional Ansible tags.
            on_line: Optional sync or async callback invoked per output line.
            env: Optional environment variable overrides merged with ``os.environ``.

        Returns:
            ``RunnerResult`` with exit code and executed command.

        Raises:
            RunnerError: If the runner executable is not found or fails to spawn.
        """
        cmd = self.build_command(
            playbook,
            extra_vars=extra_vars,
            check_mode=check_mode,
            ee_mode=ee_mode,
            tags=tags,
        )
        _logger.info("Executing playbook in %s: %s", self._collection_root, cmd)
        proc = await self._spawn_playbook(cmd, env=env)
        returncode = await self._stream_output(proc, on_line)
        return RunnerResult(
            returncode=returncode,
            command=cmd,
            check_mode=check_mode,
            ee_mode=ee_mode,
        )
