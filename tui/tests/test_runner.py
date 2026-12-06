from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from rpmbuilder_tui.services.runner import AnsibleRunner, RunnerError, RunnerResult


def test_build_command_ansible_playbook_with_check_and_extra_vars(tmp_path: Path) -> None:
    runner = AnsibleRunner(collection_root=tmp_path)
    cmd = runner.build_command(
        "validate.yml",
        extra_vars={"validate_repo_dir": "/tmp/repo"},
        check_mode=True,
        ee_mode=False,
        tags=["assert"],
    )

    assert cmd[:2] == ["ansible-playbook", "playbooks/validate.yml"]
    assert "--check" in cmd
    assert "--diff" in cmd
    assert "--tags" in cmd
    assert "assert" in cmd
    idx = cmd.index("-e")
    assert json.loads(cmd[idx + 1]) == {"validate_repo_dir": "/tmp/repo"}


def test_build_command_ansible_navigator_ee_mode(tmp_path: Path) -> None:
    runner = AnsibleRunner(collection_root=tmp_path)
    cmd = runner.build_command(
        "copr.yml",
        extra_vars={"copr_owner": "alice"},
        check_mode=False,
        ee_mode=True,
    )

    assert cmd[:4] == ["ansible-navigator", "run", "playbooks/copr.yml", "--mode"]
    assert cmd[4] == "stdout"
    assert "--check" not in cmd
    assert "--diff" not in cmd


class _FakeStdout:
    def __init__(self, lines: list[bytes]) -> None:
        self._lines = list(lines)

    async def readline(self) -> bytes:
        if self._lines:
            return self._lines.pop(0)
        return b""


class _FakeProcess:
    def __init__(self, lines: list[bytes], returncode: int = 0) -> None:
        self.stdout = _FakeStdout(lines)
        self.returncode = returncode

    async def wait(self) -> int:
        return self.returncode


@pytest.mark.asyncio
async def test_run_playbook_streams_lines_and_sets_cwd(tmp_path: Path, monkeypatch) -> None:
    captured_calls: list[dict[str, Any]] = []

    async def _fake_exec(*args: str, **kwargs: Any) -> _FakeProcess:
        captured_calls.append({"args": list(args), "kwargs": kwargs})
        return _FakeProcess([b"PLAY [validate]\n", b"TASK [assert]\n"], returncode=0)

    monkeypatch.setattr("asyncio.create_subprocess_exec", _fake_exec)

    streamed: list[str] = []
    runner = AnsibleRunner(collection_root=tmp_path)
    result = await runner.run_playbook(
        "validate.yml",
        extra_vars={"validate_repo_dir": "/tmp/repo"},
        check_mode=True,
        ee_mode=False,
        on_line=streamed.append,
    )

    assert isinstance(result, RunnerResult)
    assert result.returncode == 0
    assert result.check_mode is True
    assert result.ee_mode is False
    assert result.command[0] == "ansible-playbook"
    assert streamed == ["PLAY [validate]", "TASK [assert]"]
    assert captured_calls[0]["kwargs"]["cwd"] == str(tmp_path)


@pytest.mark.asyncio
async def test_run_playbook_missing_executable_raises_runner_error(
    tmp_path: Path, monkeypatch
) -> None:
    async def _raise_not_found(*_args: str, **_kwargs: Any) -> Any:
        raise FileNotFoundError("ansible-playbook")

    monkeypatch.setattr("asyncio.create_subprocess_exec", _raise_not_found)

    runner = AnsibleRunner(collection_root=tmp_path)
    with pytest.raises(RunnerError, match="ansible-playbook"):
        await runner.run_playbook("validate.yml")


def test_build_command_with_slash_playbook_and_multiple_tags(tmp_path: Path) -> None:
    runner = AnsibleRunner(collection_root=tmp_path)
    cmd = runner.build_command(
        "custom/site.yml",
        tags=["assert", "lint"],
    )
    assert cmd == ["ansible-playbook", "custom/site.yml", "--tags", "assert,lint"]


@pytest.mark.asyncio
async def test_run_playbook_async_callback_and_non_utf8_output(
    tmp_path: Path, monkeypatch
) -> None:
    async def _fake_exec(*_args: str, **_kwargs: Any) -> _FakeProcess:
        return _FakeProcess([b"ok\r\n", b"bad-\xff-bytes\n"], returncode=2)

    monkeypatch.setattr("asyncio.create_subprocess_exec", _fake_exec)

    seen: list[str] = []

    async def _on_line(line: str) -> None:
        seen.append(line)

    runner = AnsibleRunner(collection_root=tmp_path)
    result = await runner.run_playbook("validate.yml", on_line=_on_line)

    assert result.returncode == 2
    assert seen == ["ok", "bad-\ufffd-bytes"]


@pytest.mark.asyncio
async def test_run_playbook_os_error_raises_runner_error(
    tmp_path: Path, monkeypatch
) -> None:
    async def _raise_os_error(*_args: str, **_kwargs: Any) -> Any:
        raise PermissionError("permission denied")

    monkeypatch.setattr("asyncio.create_subprocess_exec", _raise_os_error)

    runner = AnsibleRunner(collection_root=tmp_path)
    with pytest.raises(RunnerError, match="Failed to start"):
        await runner.run_playbook("validate.yml")


@pytest.mark.asyncio
async def test_run_playbook_merges_env_when_provided(
    tmp_path: Path, monkeypatch
) -> None:
    captured_calls: list[dict[str, Any]] = []

    async def _fake_exec(*args: str, **kwargs: Any) -> _FakeProcess:
        captured_calls.append({"args": list(args), "kwargs": kwargs})
        return _FakeProcess([b"PLAY [validate]\n"], returncode=0)

    monkeypatch.setattr("asyncio.create_subprocess_exec", _fake_exec)
    monkeypatch.setenv("RPMBUILDER_TEST_SENTINEL", "present")

    runner = AnsibleRunner(collection_root=tmp_path)
    await runner.run_playbook(
        "validate.yml",
        ee_mode=True,
        env={"RPMBUILDER_REPO_DIR": "/tmp/target-repo"},
    )

    passed_env = captured_calls[0]["kwargs"]["env"]
    assert passed_env is not None
    assert passed_env["RPMBUILDER_REPO_DIR"] == "/tmp/target-repo"
    assert passed_env["RPMBUILDER_TEST_SENTINEL"] == "present"


@pytest.mark.asyncio
async def test_run_playbook_leaves_env_none_by_default(
    tmp_path: Path, monkeypatch
) -> None:
    captured_calls: list[dict[str, Any]] = []

    async def _fake_exec(*args: str, **kwargs: Any) -> _FakeProcess:
        captured_calls.append({"args": list(args), "kwargs": kwargs})
        return _FakeProcess([b"PLAY [validate]\n"], returncode=0)

    monkeypatch.setattr("asyncio.create_subprocess_exec", _fake_exec)

    runner = AnsibleRunner(collection_root=tmp_path)
    await runner.run_playbook("validate.yml")

    assert captured_calls[0]["kwargs"].get("env") is None
