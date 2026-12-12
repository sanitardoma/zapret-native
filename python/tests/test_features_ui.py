"""Тесты новых блоков интерфейса: компоненты, Re:filter, TUN и скорости."""
from __future__ import annotations

from pathlib import Path

from tests.test_webui import make_state
from zapret_py import components, webui


def test_settings_has_components_section(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    state.screen = "settings"
    html = webui._compose(state)
    assert "Компоненты" in html
    assert "Проверить обновления" in html
    assert "Заблокированные сайты (Re:filter)" in html
    assert "TUN (полный туннель)" in html


def test_component_rows_rendered(tmp_path: Path, monkeypatch) -> None:
    state = make_state(tmp_path)
    rows = [
        {"id": "xray", "title": "Xray-core", "installed": True, "version": "25.3.6",
         "latest": "25.3.6", "update_available": False, "note": ""},
        {"id": "tun2socks", "title": "tun2socks", "installed": False, "version": "",
         "latest": "v2.7.0", "update_available": True, "note": "не установлен"},
    ]
    monkeypatch.setattr(webui.UiState, "components_rows", property(lambda self: rows))
    state.screen = "settings"
    html = webui._compose(state)
    assert "Xray-core" in html and "tun2socks" in html
    assert "Установить" in html


def test_home_has_tun_and_blocked_count(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    state.screen = "home"
    html = webui._compose(state)
    assert 'id="dash-chip-tun"' in html
    assert "Включить TUN" in html or "TUN недоступен" in html
    assert "доменов через VPN" in html or "список Re:filter выключен" in html


def test_refilter_toggle_flips_config(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    api = webui.Api(state)
    before = bool(state.config.blocked_list_enabled)
    api.call("refilter_toggle")
    assert bool(state.config.blocked_list_enabled) is not before


def test_tun_toggle_without_vpn_is_safe(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    api = webui.Api(state)
    api.call("tun_toggle")  # VPN не подключён и/или нет прав: только журнал
    assert any("TUN" in text for _stamp, _level, text in state.journal_rows())


def test_components_check_offline(tmp_path: Path, monkeypatch) -> None:
    """Проверка компонентов идёт задачей: окно не ждёт сеть."""
    import time

    state = make_state(tmp_path)
    api = webui.Api(state)
    monkeypatch.setattr(components, "check_updates",
                        lambda *args, **kwargs: {"ok": False, "error": "нет сети"})
    result = api.call("components_check")
    assert result.get("render") is True
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        job = state.job("components")
        if job and job.get("done"):
            break
        time.sleep(0.02)
    assert state.job("components")["done"] is True
    # «готово» выставляется после записи в журнал — проверяем сразу.
    assert any("Проверка компонентов" in text
               for _stamp, _level, text in state.journal_rows())
