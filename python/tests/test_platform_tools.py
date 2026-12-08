"""Тесты IPv6, Discord, portable-режима и горячих клавиш."""
from __future__ import annotations

from pathlib import Path

from zapret_py import ipv6, portable
from zapret_py.config import ConfigStore
from zapret_py.portable import restart_discord


def test_portable_config_path(tmp_path: Path) -> None:
    (tmp_path / "portable.txt").write_text("", encoding="utf-8")
    assert portable.is_portable(tmp_path)
    assert portable.config_path(tmp_path) == tmp_path / "config.json"


def test_portable_off_by_default(tmp_path: Path) -> None:
    assert not portable.is_portable(tmp_path)
    path = portable.config_path(tmp_path)
    assert path.name == "config.json"
    assert "ZapretPy" in str(path)


def test_config_store_uses_portable(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "portable.txt").write_text("", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    store = ConfigStore()
    assert store.path == tmp_path / "config.json"


def test_discord_restart_dry_run(tmp_path: Path, monkeypatch) -> None:
    local = tmp_path / "Local"
    (local / "Discord").mkdir(parents=True)
    (local / "Discord" / "Update.exe").write_text("", encoding="utf-8")
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    ok, commands = restart_discord(dry_run=True)
    assert ok
    assert any("Update.exe" in command and "--processStart Discord.exe" in command for command in commands)
    assert any("taskkill" in command for command in commands)


def test_discord_missing(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "empty"))
    ok, commands = restart_discord(dry_run=True)
    assert not ok
    assert any("не найден" in command for command in commands)


def test_ipv6_quote() -> None:
    assert ipv6._quote("O'Brien") == "O''Brien"
    assert ipv6._quote("Ethernet") == "Ethernet"
