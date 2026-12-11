"""Тесты kill switch и вердиктов утечек (паритет с C# 3.13.4)."""
from __future__ import annotations

import types

from zapret_py import killswitch, netinfo, webui
from zapret_py.config import Config, config_from_csharp
from zapret_py.journal import Journal


def test_config_kill_switch_off_by_default() -> None:
    assert Config().kill_switch is False


def test_csharp_config_maps_kill_switch() -> None:
    config = config_from_csharp({"KillSwitch": True})
    assert config.kill_switch is True


def test_kill_switch_enable_and_disable(monkeypatch) -> None:
    calls: list[tuple[str, ...]] = []
    state = {"block": False}

    def fake_netsh(*args: str) -> str:
        calls.append(args)
        if args[:1] == ("show",):
            return killswitch.BLOCK_RULE if state["block"] else "No rules match"
        if args[:1] == ("add",) and args[2] == "name=" + killswitch.BLOCK_RULE:
            state["block"] = True
        if args[:1] == ("delete",) and args[2] == "name=" + killswitch.BLOCK_RULE:
            state["block"] = False
        return "Ok."

    monkeypatch.setattr(killswitch, "_netsh", fake_netsh)
    ok, info = killswitch.enable()
    assert ok is True and "заблокирован" in info
    assert state["block"] is True
    assert killswitch.active() is True

    ok, info = killswitch.disable()
    assert ok is True and "сняты" in info
    assert state["block"] is False
    assert any(call[:2] == ("add", "rule") for call in calls)


def test_kill_switch_enable_reports_failure(monkeypatch) -> None:
    monkeypatch.setattr(killswitch, "_netsh", lambda *args: "No rules match")
    ok, info = killswitch.enable()
    assert ok is False and "права администратора" in info


def test_dns_verdict_variants(monkeypatch) -> None:
    monkeypatch.setattr(netinfo, "dns_servers", lambda ttl=120.0: ["8.8.8.8"])
    assert "без DoH" in netinfo.dns_verdict("")
    assert "DoH включён" in netinfo.dns_verdict("DoH включён")
    monkeypatch.setattr(netinfo, "dns_servers", lambda ttl=120.0: ["192.168.1.1"])
    assert "локальный DNS" in netinfo.dns_verdict("")
    monkeypatch.setattr(netinfo, "dns_servers", lambda ttl=120.0: [])
    assert "не определены" in netinfo.dns_verdict("")


def test_ipv6_verdict(monkeypatch) -> None:
    monkeypatch.setattr(netinfo, "global_ipv6", lambda ttl=120.0: [])
    assert netinfo.ipv6_verdict(True) == "глобальных IPv6 нет"
    monkeypatch.setattr(netinfo, "global_ipv6", lambda ttl=120.0: ["2a00::1", "2a00::2"])
    assert "мимо туннеля" in netinfo.ipv6_verdict(True)
    assert "IPv6 включён" in netinfo.ipv6_verdict(False)


def test_act_killswitch_off(monkeypatch) -> None:
    monkeypatch.setattr(killswitch, "disable", lambda: (True, "снято"))
    state = types.SimpleNamespace(journal=Journal())
    api = webui.Api(state)  # type: ignore[arg-type]
    assert api.act_killswitch_off() == {"render": True}
    assert "Kill switch: снято" in state.journal.as_text()
