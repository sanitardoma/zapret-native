"""Тесты новых модулей: DPAPI, здоровье, ссылка Telegram, LAN-прокси, история."""
from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path

import pytest

from zapret_py import dpapi
from zapret_py.config import Config
from zapret_py.health import ConfigHistory, health_label, health_score
from zapret_py.journal import Journal
from zapret_py.lanproxy import LanProxy
from zapret_py.telegram import TelegramBridge

WINDOWS = os.name == "nt"
requires_windows = pytest.mark.skipif(not WINDOWS, reason="только Windows")


@requires_windows
def test_dpapi_roundtrip() -> None:
    secret = dpapi.protect("пароль-123")
    assert secret
    assert "пароль" not in secret
    assert dpapi.unprotect(secret) == "пароль-123"


def test_health_score() -> None:
    assert health_score(12, 12, 100, 300, 0.96) >= 80
    assert health_score(0, 0, 0, 0, 0) == 0
    assert health_score(3, 12, 10, 900, 0.4) < 40
    assert health_label(90) == "отлично"
    assert health_label(10) == "плохо"


def test_telegram_link_from_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    appdata = tmp_path / "AppData"
    (appdata / "TgWsProxy").mkdir(parents=True)
    (appdata / "TgWsProxy" / "config.json").write_text(
        json.dumps({"port": 1443, "secret": "14868606a43ba80464d94389a3203b33"}), encoding="utf-8"
    )
    monkeypatch.setenv("APPDATA", str(appdata))
    bridge = TelegramBridge(Config(), Journal(), tmp_path)
    assert bridge.link_from_config() == (
        "tg://proxy?server=127.0.0.1&port=1443&secret=dd14868606a43ba80464d94389a3203b33"
    )


def test_telegram_link_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path / "пусто"))
    bridge = TelegramBridge(Config(), Journal(), tmp_path)
    assert bridge.link_from_config() == ""


def test_lan_proxy_auth(tmp_path: Path) -> None:
    config = Config()
    config.lan_port = 18099
    proxy = LanProxy(config, Journal())
    password = proxy.ensure_password()
    assert len(password) >= 8
    good = base64.b64encode(f"{config.lan_user}:{password}".encode()).decode()
    bad = base64.b64encode(f"{config.lan_user}:wrong".encode()).decode()
    assert proxy.check_auth(f"Basic {good}")
    assert not proxy.check_auth(f"Basic {bad}")
    assert not proxy.check_auth("")


def test_history_capture_and_restore(tmp_path: Path) -> None:
    config_path = tmp_path / "config.json"
    config_path.write_text('{"lang": "ru"}', encoding="utf-8")
    history = ConfigHistory(tmp_path)
    ConfigHistory._last_capture = 0
    history.capture(config_path)
    config_path.write_text('{"lang": "en"}', encoding="utf-8")
    ConfigHistory._last_capture = 0
    history.capture(config_path)
    entries = history.list()
    assert len(entries) >= 2
    older = next(entry for entry in entries if '"ru"' in entry.path.read_text(encoding="utf-8"))
    history.restore(older, config_path)
    assert '"ru"' in config_path.read_text(encoding="utf-8")
