"""Тесты трея web-UI: подписи меню и безопасность без иконки."""
from __future__ import annotations

from zapret_py.webui_tray import WebTray, available


class FakeState:
    def __init__(self) -> None:
        self.engine_running = False
        self.incy_running = False


def test_static_labels() -> None:
    tray = WebTray(FakeState())
    assert tray.label("open") == "Открыть окно"
    assert tray.label("commands") == "Команды… (Ctrl+K)"
    assert tray.label("discord") == "Перезапустить Discord"
    assert tray.label("exit") == "Выход"


def test_bypass_label_follows_state() -> None:
    state = FakeState()
    tray = WebTray(state)
    assert tray.label("bypass") == "Включить обход DPI"
    state.engine_running = True
    assert tray.label("bypass") == "Выключить обход DPI"


def test_vpn_label_and_active_flag() -> None:
    state = FakeState()
    tray = WebTray(state)
    assert tray.label("vpn") == "Подключить VPN"
    assert tray.active is False
    state.incy_running = True
    assert tray.label("vpn") == "Отключить VPN"
    assert tray.active is True


def test_methods_are_safe_without_icon() -> None:
    tray = WebTray(FakeState())
    tray.update()
    tray.notify("текст")
    tray.hint()
    tray.hint()
    tray.stop()
    assert tray._icon is None


def test_available_returns_bool() -> None:
    assert isinstance(available(), bool)
