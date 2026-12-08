"""Тесты новых инструментов: QUIC, системный прокси, горячие клавиши, INCY."""
from __future__ import annotations

import socket
from pathlib import Path

import pytest

from zapret_py import quic, sysproxy
from zapret_py.config import Config
from zapret_py.hotkeys import MOD_ALT, MOD_CONTROL, MOD_SHIFT, parse_hotkey
from zapret_py.incy import Incy


def test_quic_rule_commands() -> None:
    paths = [Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")]
    commands = quic.add_commands(paths)
    assert len(commands) == 1
    joined = " ".join(commands[0])
    assert "ZapretNative Block QUIC - chrome.exe" in joined
    assert "dir=out" in joined and "protocol=udp" in joined and "remoteport=443" in joined


def test_quic_dry_run() -> None:
    created, commands = quic.apply(include_discord=False, dry_run=True)
    assert created == 0
    assert isinstance(commands, list)


def test_proxy_snapshot_roundtrip() -> None:
    text = sysproxy.format_snapshot(1, "socks=127.0.0.1:10808", "<local>", "")
    values = sysproxy.parse_snapshot(text)
    assert values == {"enable": "1", "server": "socks=127.0.0.1:10808", "override": "<local>", "auto": ""}
    assert sysproxy.format_snapshot(0, "", "", "") == "0|||"


def test_hotkey_parse() -> None:
    assert parse_hotkey("Ctrl+Alt+B") == (MOD_CONTROL | MOD_ALT, ord("B"))
    assert parse_hotkey("Shift+F5") == (MOD_SHIFT, 0x74)
    assert parse_hotkey("Control+Shift+7") == (MOD_CONTROL | MOD_SHIFT, ord("7"))
    with pytest.raises(ValueError):
        parse_hotkey("Ctrl")
    with pytest.raises(ValueError):
        parse_hotkey("Hyper+B")


def test_incy_port_probe() -> None:
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(8)
    port = server.getsockname()[1]
    incy = Incy("", port)
    try:
        assert incy.probe_port() is True
        assert incy.running is True
        assert incy.installed is False
    finally:
        server.close()
        incy.stop()


def test_config_incy_defaults() -> None:
    config = Config()
    assert config.incy_port == 10808
    assert config.quic_discord is False
    assert config.wizard_done is False
