"""Unit tests for the built-in GitHub Releases auto-updater."""

from __future__ import annotations

from pathlib import Path

from famsec.updater import _find_macos_app_bundle, is_newer_version, parse_version


def test_parse_version_and_comparison() -> None:
    assert parse_version("v0.1.2") == (0, 1, 2)
    assert parse_version("0.2.0") == (0, 2, 0)
    assert is_newer_version("v0.1.3", "0.1.2")
    assert is_newer_version("v0.2.0", "0.1.9")
    assert is_newer_version("v1.0.0", "0.9.9")
    assert not is_newer_version("v0.1.2", "0.1.2")
    assert not is_newer_version("v0.1.1", "0.1.2")


def test_find_macos_app_bundle() -> None:
    exe = Path("/Applications/FAMSEC.app/Contents/MacOS/FAMSEC")
    assert _find_macos_app_bundle(exe) == Path("/Applications/FAMSEC.app")
    assert _find_macos_app_bundle(Path("/usr/local/bin/famsec")) is None
