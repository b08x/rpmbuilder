from __future__ import annotations

import tarfile
from pathlib import Path
from typing import Any

import pytest

from plugins.modules import rpm_vendor


CARGO_SPEC = """\
Name:           ripgrep
Version:        14.1.0
Release:        1%{?dist}
Source0:        https://example.com/%{name}-%{version}.tar.gz
Source1:        vendor.tar.zst

%prep
%autosetup -n %{name}-%{version}
%cargo_prep -v vendor-deps
"""

GO_SPEC = """\
Name:           fzf
Version:        0.55.0
Release:        1%{?dist}
BuildRequires:  go-vendor-tools
Source0:        https://example.com/%{name}-%{version}.tar.gz

%prep
%goprep -A
"""

ZIG_SPEC = """\
Name:           zls
Version:        0.13.0
Release:        1%{?dist}
Source0:        https://example.com/%{name}-%{version}.tar.gz
Source1:        zig-pkg.tar.zst

%prep
%autosetup -n %{name}-%{version}
"""

PLAIN_SPEC = """\
Name:           hello
Version:        1.0.0
Release:        1%{?dist}
Source0:        https://example.com/%{name}-%{version}.tar.gz
"""


class FakeModule:
    def __init__(self, params: dict[str, Any], check_mode: bool = False) -> None:
        self.params = params
        self.check_mode = check_mode


def _setup_pkg(tmp_path: Path, name: str, spec_text: str) -> Path:
    pkg_dir = tmp_path / "packages" / name
    pkg_dir.mkdir(parents=True)
    (pkg_dir / f"{name}.spec").write_text(spec_text, encoding="utf-8")
    return pkg_dir


def test_detect_ecosystem_and_expected_archives() -> None:
    assert rpm_vendor.detect_ecosystem(GO_SPEC) == "go"
    assert rpm_vendor.expected_archives(GO_SPEC) == ["*-vendor.tar.*"]

    assert rpm_vendor.detect_ecosystem(CARGO_SPEC) == "rust"
    assert rpm_vendor.expected_archives(CARGO_SPEC) == ["vendor.tar.zst"]

    rust_zig = CARGO_SPEC + "Source2: zig-pkg.tar.zst\n"
    assert rpm_vendor.expected_archives(rust_zig) == ["vendor.tar.zst", "zig-pkg.tar.zst"]

    assert rpm_vendor.detect_ecosystem(ZIG_SPEC) == "zig"
    assert rpm_vendor.expected_archives(ZIG_SPEC) == ["zig-pkg.tar.*"]

    assert rpm_vendor.detect_ecosystem(PLAIN_SPEC) == "none"
    assert rpm_vendor.expected_archives(PLAIN_SPEC) == []


def test_ensure_archive_accepts_gzip_and_rejects_html(tmp_path: Path) -> None:
    gz = tmp_path / "ok.tar.gz"
    with tarfile.open(gz, "w:gz") as tf:
        info = tarfile.TarInfo("demo/README")
        info.size = 2
        tf.addfile(info, fileobj=__import__("io").BytesIO(b"hi"))
    rpm_vendor.ensure_archive(gz)

    html = tmp_path / "bad.tar.gz"
    html.write_text("<html>404 Not Found</html>", encoding="utf-8")
    with pytest.raises(rpm_vendor.VendorError, match="is not an archive"):
        rpm_vendor.ensure_archive(html)


def test_check_prep_topdir_detects_mismatch(tmp_path: Path) -> None:
    spec = tmp_path / "ripgrep.spec"
    spec.write_text(CARGO_SPEC, encoding="utf-8")
    rpm_vendor.check_prep_topdir(spec, "ripgrep-14.1.0")
    with pytest.raises(rpm_vendor.VendorError, match="Source0 topdir is 'ripgrep-v14.1.0'"):
        rpm_vendor.check_prep_topdir(spec, "ripgrep-v14.1.0")


def test_git_source_blocks_and_drop_unvendored_patches(tmp_path: Path) -> None:
    cfg = (
        '[source.crates-io]\nreplace-with = "vendored-sources"\n\n'
        '[source."git+https://github.com/example/foo"]\ngit = "https://github.com/example/foo"\n'
    )
    blocks = rpm_vendor.git_source_blocks(cfg)
    assert '[source."git+https://github.com/example/foo"]' in blocks
    assert blocks.endswith("\n\n")

    ws = tmp_path / "ws"
    (ws / "vendor-deps" / "kept-crate").mkdir(parents=True)
    cargo_toml = ws / "Cargo.toml"
    cargo_toml.write_text(
        '[package]\nname = "app"\n\n[patch.crates-io]\n'
        'kept-crate = { git = "https://github.com/example/kept" }\n'
        'unused-crate = { git = "https://github.com/example/unused" }\n'
        'local-crate = { path = "../local" }\n',
        encoding="utf-8",
    )
    assert rpm_vendor.drop_unvendored_git_patches(ws) is True
    updated = cargo_toml.read_text(encoding="utf-8")
    assert "kept-crate" in updated
    assert "local-crate" in updated
    assert "unused-crate" not in updated


def test_run_module_skips_none_and_cached_vendor_ok(tmp_path: Path) -> None:
    _setup_pkg(tmp_path, "hello", PLAIN_SPEC)
    res_none = rpm_vendor.run_module(
        FakeModule({"repo_dir": str(tmp_path), "package": "hello", "force": False})  # type: ignore[arg-type]
    )
    assert res_none == {
        "changed": False,
        "ecosystem": "none",
        "skipped": True,
        "artifacts": [],
        "fingerprint": "",
    }

    pkg_dir = _setup_pkg(tmp_path, "ripgrep", CARGO_SPEC)
    spec_path = pkg_dir / "ripgrep.spec"
    (pkg_dir / "vendor.tar.zst").write_bytes(b"zstd-data")
    fp = rpm_vendor.compute_fingerprint(spec_path, pkg_dir)
    (pkg_dir / ".vendor-ok").write_text(f"{fp}\n", encoding="utf-8")

    res_cached = rpm_vendor.run_module(
        FakeModule({"repo_dir": str(tmp_path), "package": "ripgrep", "force": False})  # type: ignore[arg-type]
    )
    assert res_cached["changed"] is False
    assert res_cached["skipped"] is True
    assert res_cached["ecosystem"] == "rust"
    assert res_cached["artifacts"] == ["vendor.tar.zst"]


def test_run_module_check_mode_and_force_override(tmp_path: Path) -> None:
    pkg_dir = _setup_pkg(tmp_path, "ripgrep", CARGO_SPEC)
    spec_path = pkg_dir / "ripgrep.spec"
    (pkg_dir / "vendor.tar.zst").write_bytes(b"zstd-data")
    fp = rpm_vendor.compute_fingerprint(spec_path, pkg_dir)
    (pkg_dir / ".vendor-ok").write_text(f"{fp}\n", encoding="utf-8")

    res_check = rpm_vendor.run_module(
        FakeModule(
            {"repo_dir": str(tmp_path), "package": "ripgrep", "force": True},
            check_mode=True,
        )  # type: ignore[arg-type]
    )
    assert res_check["changed"] is True
    assert res_check["skipped"] is False
    assert res_check["ecosystem"] == "rust"


def test_run_module_executes_ecosystem_handlers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rust_dir = _setup_pkg(tmp_path, "ripgrep", CARGO_SPEC)
    monkeypatch.setattr(
        rpm_vendor,
        "_vendor_cargo",
        lambda _s, _t, d: ((d / "vendor.tar.zst").write_bytes(b"ok"), ["vendor.tar.zst"])[1],
    )
    res_rust = rpm_vendor.run_module(
        FakeModule({"repo_dir": str(tmp_path), "package": "ripgrep", "force": False})  # type: ignore[arg-type]
    )
    assert res_rust["changed"] is True
    assert res_rust["artifacts"] == ["vendor.tar.zst"]
    assert (rust_dir / ".vendor-ok").is_file()

    go_dir = _setup_pkg(tmp_path, "fzf", GO_SPEC)
    monkeypatch.setattr(
        rpm_vendor,
        "_vendor_go",
        lambda _s, d: ((d / "fzf-vendor.tar.zst").write_bytes(b"ok"), ["fzf-vendor.tar.zst"])[1],
    )
    res_go = rpm_vendor.run_module(
        FakeModule({"repo_dir": str(tmp_path), "package": "fzf", "force": False})  # type: ignore[arg-type]
    )
    assert res_go["changed"] is True
    assert res_go["ecosystem"] == "go"
    assert (go_dir / ".vendor-ok").is_file()

    zig_dir = _setup_pkg(tmp_path, "zls", ZIG_SPEC)
    monkeypatch.setattr(
        rpm_vendor,
        "_vendor_zig",
        lambda _s, d: ((d / "zig-pkg.tar.zst").write_bytes(b"ok"), ["zig-pkg.tar.zst"])[1],
    )
    res_zig = rpm_vendor.run_module(
        FakeModule({"repo_dir": str(tmp_path), "package": "zls", "force": False})  # type: ignore[arg-type]
    )
    assert res_zig["changed"] is True
    assert res_zig["ecosystem"] == "zig"
    assert (zig_dir / ".vendor-ok").is_file()
