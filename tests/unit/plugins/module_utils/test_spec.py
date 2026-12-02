from __future__ import annotations

from pathlib import Path

import pytest

from plugins.module_utils import spec as spec_mod


SAMPLE_SPEC = """\
Name:           demo
Version:        1.2.3
Release:        1%{?dist}
Summary:        Demo package
License:        MIT
URL:            https://example.com
Source0:        https://example.com/%{name}-%{version}.tar.gz

%description
Demo package.

%changelog
* Mon Jan 01 2024 Packager <packager@example.com> - 1.2.3-1
- Initial package
"""


def test_render_spec_replaces_triple_name_before_double_name() -> None:
    template = "Name: __NAME__\nZsh: ___NAME__\nCmd: __BUILD_CMD__\nOut: __BUILD_OUTPUT__\n"
    rendered = spec_mod.render_spec(template, name="mytool", full=True)
    assert "Name: mytool\n" in rendered
    assert "Zsh: _mytool\n" in rendered
    assert "__BUILD_CMD__" not in rendered
    assert "__BUILD_OUTPUT__" not in rendered
    assert spec_mod.find_unreplaced_placeholders(rendered) == []


def test_find_unreplaced_placeholders_catches_underscores_and_digits() -> None:
    text = (
        "Name: app\n"
        "__BUILD_CMD__\n"
        "BIN=__BUILD_OUTPUT__\n"
        "DIR=__PAYLOAD_DIR__\n"
        "SRC=__SOURCE0__\n"
        "__BUILD_CMD__\n"
    )
    found = spec_mod.find_unreplaced_placeholders(text)
    assert found == ["__BUILD_CMD__", "__BUILD_OUTPUT__", "__PAYLOAD_DIR__", "__SOURCE0__"]


def test_render_spec_file_writes_output(tmp_path: Path) -> None:
    tpl = tmp_path / "pkg.spec.tpl"
    out = tmp_path / "out" / "pkg.spec"
    tpl.write_text("Name: __NAME__\nVersion: __VERSION__\n", encoding="utf-8")

    result = spec_mod.render_spec_file(
        tpl,
        out,
        name="pkg",
        values={"version": "2.0.0"},
        full=True,
    )
    assert out.is_file()
    assert "Name: pkg" in result
    assert "Version: 2.0.0" in result


def test_load_spec_and_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spec_file = tmp_path / "demo.spec"
    spec_file.write_text(SAMPLE_SPEC, encoding="utf-8")

    if spec_mod.HAS_SPECFILE:
        loaded = spec_mod.load_spec(spec_file)
        assert loaded.expanded_name == "demo"
        assert loaded.expanded_version == "1.2.3"

    with pytest.raises(spec_mod.SpecError, match="Spec file not found"):
        spec_mod.load_spec(tmp_path / "missing.spec")

    monkeypatch.setattr(spec_mod, "HAS_SPECFILE", False)
    with pytest.raises(spec_mod.SpecError, match="python3-specfile"):
        spec_mod.load_spec(spec_file)


def test_expand_and_query_spec_tags(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spec_file = tmp_path / "demo.spec"
    spec_file.write_text(SAMPLE_SPEC, encoding="utf-8")

    expanded = spec_mod.expand_spec(spec_file)
    assert "Name:           demo" in expanded

    tags = spec_mod.query_spec_tags(spec_file, "%{NAME}|%{VERSION}\n")
    assert tags == ["demo|1.2.3"]

    monkeypatch.setattr(spec_mod.shutil, "which", lambda _cmd: None)
    with pytest.raises(spec_mod.SpecError, match="rpmspec"):
        spec_mod.expand_spec(spec_file)
