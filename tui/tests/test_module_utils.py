from __future__ import annotations

import sys
from pathlib import Path

from rpmbuilder_tui._module_utils import ensure_module_utils_path, load_module_util


def test_ensure_module_utils_path_adds_existing_dir_once(
    tmp_path: Path,
    monkeypatch,
) -> None:
    utils_dir = tmp_path / "plugins" / "module_utils"
    utils_dir.mkdir(parents=True)
    monkeypatch.setattr(sys, "path", list(sys.path))

    first = ensure_module_utils_path(tmp_path)
    second = ensure_module_utils_path(tmp_path)

    assert first == utils_dir.resolve()
    assert second == utils_dir.resolve()
    assert sys.path.count(str(utils_dir.resolve())) == 1


def test_ensure_module_utils_path_ignores_missing_dir(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(sys, "path", list(sys.path))
    result = ensure_module_utils_path(tmp_path)
    assert str(result) not in sys.path


def test_load_module_util_handles_missing_valid_and_broken_modules(
    tmp_path: Path,
    monkeypatch,
) -> None:
    utils_dir = tmp_path / "plugins" / "module_utils"
    utils_dir.mkdir(parents=True)

    assert load_module_util("missing_util_xyz", tmp_path) is None

    ok_file = utils_dir / "sample_ok_util.py"
    ok_file.write_text("VALUE = 42\n", encoding="utf-8")
    monkeypatch.delitem(sys.modules, "sample_ok_util", raising=False)
    loaded = load_module_util("sample_ok_util", tmp_path)
    assert loaded is not None
    assert loaded.VALUE == 42
    assert load_module_util("sample_ok_util", tmp_path) is loaded
    sys.modules.pop("sample_ok_util", None)

    bad_file = utils_dir / "sample_bad_util.py"
    bad_file.write_text("raise RuntimeError('boom')\n", encoding="utf-8")
    monkeypatch.delitem(sys.modules, "sample_bad_util", raising=False)
    assert load_module_util("sample_bad_util", tmp_path) is None
    assert "sample_bad_util" not in sys.modules
