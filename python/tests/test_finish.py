"""Тесты локализации, мастера, трея и проверки обновлений."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from zapret_py import locale, tray, updateguard
from zapret_py.config import Config
from zapret_py.wizard import needs_wizard


def test_locale_strings() -> None:
    assert locale.t("enable", "en") == "Enable bypass"
    assert locale.t("enable", "ru") == "Включить обход"
    assert locale.t("enable", "xx") == "Включить обход"
    assert locale.t("unknown", "en") == "unknown"


def test_needs_wizard() -> None:
    assert needs_wizard(Config())
    config = Config(zapret_dir=r"C:\zapret")
    config.wizard_done = True
    assert not needs_wizard(config)


def test_version_compare() -> None:
    assert updateguard.is_newer("3.13.2", "3.13.1")
    assert not updateguard.is_newer("3.13.1", "3.13.1")
    assert updateguard.parse_version("v3.13.1") == (3, 13, 1)


def test_manifest_check_and_download(tmp_path: Path) -> None:
    payload = b"zapret-python"
    asset = tmp_path / "app.bin"
    asset.write_bytes(payload)
    sha = hashlib.sha256(payload).hexdigest()
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"version": "9.9.9", "url": asset.as_uri(), "sha256": sha, "notes": "test"}),
        encoding="utf-8",
    )
    info = updateguard.check(manifest.as_uri(), "0.2.2")
    assert info.available
    assert info.latest == "9.9.9"
    target = tmp_path / "out.bin"
    ok, error = updateguard.download(asset.as_uri(), str(target), sha)
    assert ok, error
    assert target.read_bytes() == payload
    bad, _ = updateguard.download(asset.as_uri(), str(target), "0" * 64)
    assert not bad


def test_tray_available_bool() -> None:
    import pytest

    assert isinstance(tray.available(), bool)
    if not tray.available():
        pytest.skip('pystray/Pillow не установлены')
    assert tray.Tray({})._image().size == (64, 64)


def test_stage_update(tmp_path: Path) -> None:
    payload = b"new-exe"
    asset = tmp_path / "a.exe"
    asset.write_bytes(payload)
    sha = hashlib.sha256(payload).hexdigest()
    target = tmp_path / "zapret.exe"
    target.write_bytes(b"old")
    ok, script = updateguard.stage_update(asset.as_uri(), str(target), sha)
    assert ok
    assert (tmp_path / "zapret.exe.new").read_bytes() == payload
    assert Path(script).exists()
