"""Тесты новых подсказок и сводки «Маршруты и препятствия» на Главной."""
from __future__ import annotations

import time
import types

from tests.test_webui import make_state
from zapret_py import routeinfo, webui, webui_screens
from zapret_py.config import Config


def _state(**overrides) -> types.SimpleNamespace:
    config = Config()
    config.preset = "general.bat"
    config.targets = [{"name": "YouTube", "url": ""},
                      {"name": "Discord", "url": ""}]
    config.xray_health = {}
    state = types.SimpleNamespace(
        config=config,
        checks=[{"name": "YouTube", "ok": True, "ms": 30},
                {"name": "Discord", "ok": True, "ms": 50}],
        traffic_rates={
            "direct": {"in": 400_000, "out": 80_000, "estimate": True},
            "zapret": {"in": 1_000_000, "out": 200_000, "measured": True},
            "vpn": {"in": 300_000, "out": 60_000, "available": True},
            "outbounds": {},
        },
        engine_running=False,
        engine=types.SimpleNamespace(installed=True),
        vpn_info={"running": False, "provider": "VPN", "note": "не выбран"},
        tun_info={"running": False, "available": False, "enabled": False,
                  "reason": "tun2socks не установлен"},
        tun_block_reason="",
        tg_running=False,
        tg_configured=False,
        tg_port=4443,
        refilter_info={"enabled": True, "installed": True, "count": 100},
        xray=types.SimpleNamespace(_server=lambda: {"name": "S1"}),
    )
    for key, value in overrides.items():
        if key == "config":
            state.config = value
        elif key == "checks":
            state.checks = value
        elif key == "traffic_rates":
            state.traffic_rates = value
        else:
            setattr(state, key, value)
    return state


def _by_key(routes, key):
    return next(item for item in routes if item.key == key)


def test_routes_cover_all_paths_and_show_rates_and_ping() -> None:
    routes = routeinfo.build_routes(_state())
    assert [item.key for item in routes] == ["direct", "zapret", "vpn", "tgws", "tun"]
    direct = _by_key(routes, "direct")
    assert direct.active and direct.tone == "ok"
    assert "↓" in direct.speed and "↑" in direct.speed
    assert direct.ping == "40 мс"
    zapret = _by_key(routes, "zapret")
    assert not zapret.active and zapret.tone == "off"
    assert zapret.action and zapret.action["a"] == "toggle_bypass"
    assert "скорость" in webui_screens._routes_card(_state()).lower()


def test_failed_checks_warn_on_direct_and_health_has_data(tmp_path) -> None:
    state = _state(checks=[{"name": "Discord", "ok": False, "cause": "таймаут"}])
    direct = _by_key(routeinfo.build_routes(state), "direct")
    assert direct.tone == "warn"
    assert "Discord: таймаут" in direct.advice
    assert routeinfo.verdict(routeinfo.build_routes(state))[0] == "warn"

    real = make_state(tmp_path)  # настоящий UiState: проверяем исправленный health()
    real.config.targets = [{"name": "a", "url": ""}, {"name": "b", "url": ""}]
    real.config.last_ok_count = 0
    real.config.scan_history = [{"ping": 999}]
    real.checks.results = [{"name": "a", "ok": False, "cause": "таймаут"},
                           {"name": "b", "ok": False, "cause": "сброс"}]
    health = real.health()
    assert health["has_data"] is True
    assert health["ping"] == 999  # нет успешных проверок — берём историю скана
    real.checks.results = [{"name": "a", "ok": True, "ms": 30},
                           {"name": "b", "ok": True, "ms": 50}]
    health = real.health()
    assert health["ping"] == 40  # медиана свежих проверок важнее старого скана


def test_running_bypass_with_failed_targets_is_explained() -> None:
    state = _state(engine_running=True,
                   checks=[{"name": "YouTube", "ok": False, "cause": "таймаут"},
                           {"name": "Discord", "ok": True, "ms": 40}])
    routes = routeinfo.build_routes(state)
    zapret = _by_key(routes, "zapret")
    assert zapret.active and zapret.tone == "warn"
    assert zapret.status == "включён, но есть ошибки"
    assert "YouTube: таймаут" in zapret.detail
    assert zapret.action_label == "Проверить всё"
    assert "↓" in zapret.speed
    direct = _by_key(routes, "direct")
    assert not direct.active
    assert routeinfo.verdict(routes)[0] == "warn"
    assert any(item.key == "zapret" for item in routeinfo.problems(routes))
    all_failed = _state(engine_running=True, checks=[
        {"name": "YouTube", "ok": False, "cause": "таймаут"},
        {"name": "Discord", "ok": False, "cause": "сброс"}])
    assert _by_key(routeinfo.build_routes(all_failed), "zapret").tone == "bad"


def test_xray_unhealthy_server_shows_obstacle_and_action() -> None:
    state = _state(vpn_info={"running": True, "source": "xray", "provider": "Xray",
                            "kind": "socks5", "host": "127.0.0.1", "port": 10818},
                   traffic_rates={
                       "direct": {"in": 1, "out": 1, "estimate": True},
                       "vpn": {"in": 1, "out": 1, "available": True},
                       "outbounds": {"proxy": {"in": 2048, "out": 512}},
                   })
    state.config.xray_health = {"S1": {"ok": False, "latency_ms": 0,
                                       "error": "timeout"}}
    vpn = _by_key(routeinfo.build_routes(state), "vpn")
    assert vpn.active and vpn.tone == "bad"
    assert "S1 недоступен" in vpn.status
    assert "KB/s" in vpn.speed
    assert vpn.action and vpn.action["a"] == "xray_health"
    assert "резервный" in vpn.advice
    state.config.xray_health = {"S1": {"ok": True, "latency_ms": 22}}
    vpn = _by_key(routeinfo.build_routes(state), "vpn")
    assert vpn.tone == "ok" and vpn.ping == "22 мс (TCP)"


def test_tun_running_makes_direct_inactive_and_explains_conflict() -> None:
    state = _state(tun_info={"running": True, "available": True, "enabled": True,
                             "adapter": "ZapretTun"}, tg_running=True)
    routes = routeinfo.build_routes(state)
    assert not _by_key(routes, "direct").active
    tun = _by_key(routes, "tun")
    assert tun.active and tun.tone == "ok"
    assert "конфликт" in tun.advice.lower()
    assert routeinfo.active_names(routes) == ["Telegram-мост", "TUN"]


def test_blocked_tun_and_missing_bypass_show_reasons() -> None:
    state = _state(engine=types.SimpleNamespace(installed=False),
                   vpn_info={"running": True, "provider": "VPN", "kind": "socks5",
                             "host": "127.0.0.1", "port": 1080, "source": "custom",
                             "latency_ms": 0},
                   tun_block_reason="адрес VPN-сервера не определён")
    state.tun_info = {"running": False, "available": True, "enabled": False}
    routes = routeinfo.build_routes(state)
    zapret = _by_key(routes, "zapret")
    assert zapret.tone == "bad" and "не найден" in zapret.detail
    assert zapret.action and zapret.action["a"] == "go_settings"
    tun = _by_key(routes, "tun")
    assert tun.tone == "warn" and "не определён" in tun.detail
    # Без подключённого VPN такой блокировщик — не ошибка, а обычное «выключено».
    without_vpn = _state(tun_block_reason="сначала подключите VPN-клиент")
    without_vpn.tun_info = {"running": False, "available": True, "enabled": False}
    tun = _by_key(routeinfo.build_routes(without_vpn), "tun")
    assert tun.tone == "off"
    assert routeinfo.verdict(routeinfo.build_routes(without_vpn))[0] == "ok"


def test_home_snapshot_updates_route_fields(tmp_path) -> None:
    state = make_state(tmp_path)
    snap = webui._home_snapshot(state)
    text = snap["text"]
    for key in ("direct", "zapret", "vpn", "tgws", "tun"):
        assert f"route_{key}_status" in text
        assert f"route_{key}_speed" in text
        assert f"route_{key}_ping" in text
        assert f"route_{key}_advice" in text
    assert "routeVerdict" in text


def test_help_accordions_and_tooltips_on_screens() -> None:
    expected = {
        "home": ["Как читать схему и что делать", "Маршруты и препятствия",
                 "Что означает оценка", "Как работает автоподбор",
                 'title="Напрямую: трафик', 'data-k="route_direct_status"'],
        "profiles": ["Что такое профиль и как им пользоваться"],
        "settings": ["Как пользоваться настройками и что где менять"],
        "diagnostics": ["Как читать диагностику и что делать"],
        "journal": ["Что такое журнал и как его использовать"],
    }
    for screen, needles in expected.items():
        state = webui._demo_state(screen)
        state.screen = screen
        html = webui.document(webui._compose(state), state.theme)
        assert 'class="topbar__subtitle"' in html
        for needle in needles:
            assert needle in html, (screen, needle)


def test_diagram_shows_failure_cause_vpn_kind_and_tun_route(tmp_path) -> None:
    state = make_state(tmp_path)
    state.checks.results = [
        {"name": "YouTube", "ok": False, "cause": "таймаут"},
        {"name": "Discord", "ok": True, "ms": 35},
    ]
    state._cache["vpn_info"] = (time.monotonic(), {
        "running": True, "provider": "HTTP-прокси", "kind": "http",
        "host": "127.0.0.1", "port": 8080, "source": "custom",
        "latency_ms": 12, "note": "", "exe": "", "pid": 0,
    })
    html = webui_screens._diagram(state)
    assert "провал: таймаут" in html
    assert "HTTP 127.0.0.1:8080" in html

    state._cache["tun_state"] = (time.monotonic(), {
        "available": True, "enabled": True, "running": True, "adapter": True,
        "route": True, "reason": "", "address": "198.18.0.1",
    })
    html = webui_screens._diagram(state)
    assert "через TUN" in html
    assert "весь трафик в туннель" in html
