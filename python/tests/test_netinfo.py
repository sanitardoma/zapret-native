"""Тесты отпечатка сети, шага Ticker по отпечатку и установки обновления."""
from __future__ import annotations

import subprocess
from pathlib import Path

from zapret_py import netinfo, updateguard, winproc
from zapret_py.behaviors import Ticker
from zapret_py.config import Config
from zapret_py.journal import Journal


def test_oui_and_subnet() -> None:
    assert netinfo.oui_from_mac("AA:BB:CC:DD:EE:FF") == "aa-bb-cc"
    assert netinfo.oui_from_mac("aa-bb-cc-dd-ee-ff") == "aa-bb-cc"
    assert netinfo.oui_from_mac("") == ""
    assert netinfo.subnet_of("192.168.1.42") == "192.168.1"
    assert netinfo.subnet_of("") == ""


def test_format_fingerprint() -> None:
    value = netinfo.format_fingerprint("AA-BB-CC", "192.168.1", "8.8.8.8", 1500)
    assert value == "aa-bb-cc|192.168.1|8.8.8.8|1500"


def test_gateway_mac_parses_arp(monkeypatch) -> None:
    output = (
        "Интерфейс: 192.168.1.42 --- 0x9\n"
        "  адрес в Интернете      физический адрес\n"
        "  192.168.1.1           aa-bb-cc-11-22-33     динамический\n"
    ).encode("cp866")

    def fake_run(arguments, **kwargs):
        return subprocess.CompletedProcess(arguments, 0, output, b"")

    monkeypatch.setattr(netinfo, "run_hidden", fake_run)
    assert netinfo.gateway_mac("192.168.1.1") == "aa-bb-cc-11-22-33"


def test_fingerprint_composes_value(monkeypatch) -> None:
    monkeypatch.setattr(netinfo, "_probe", lambda: {
        "gw": "192.168.1.1", "ip": "192.168.1.42", "dns": "8.8.8.8", "mtu": 1500,
    })
    monkeypatch.setattr(netinfo, "gateway_mac", lambda gateway: "aa-bb-cc-11-22-33")
    assert netinfo.fingerprint() == "aa-bb-cc|192.168.1|8.8.8.8|1500"


def test_fingerprint_without_gateway(monkeypatch) -> None:
    monkeypatch.setattr(netinfo, "_probe", dict)
    assert netinfo.fingerprint() == ""


class FakeEngine:
    def __init__(self):
        self.running = False
        self.started: list[str] = []

    def start(self, preset=None):
        self.started.append(preset or "")
        self.running = True
        return True, ""


def test_ticker_applies_fingerprint_preset() -> None:
    config = Config()
    config.net_profiles_enabled = True
    config.preset = "general.bat"
    config.fingerprint_presets = {"aa-bb-cc|192.168.1|8.8.8.8|1500": "alt.bat"}
    engine = FakeEngine()
    ticker = Ticker(config, engine, Journal(), fingerprint_probe=lambda: "aa-bb-cc|192.168.1|8.8.8.8|1500")
    engine.running = True
    actions = ticker.tick()
    assert config.preset == "alt.bat"
    assert any(action.startswith("fingerprint:") for action in actions)
    assert engine.started == ["alt.bat"]
    # повторный тик с тем же отпечатком ничего не меняет
    assert ticker.tick() == []


def test_ticker_ignores_unknown_fingerprint() -> None:
    config = Config()
    config.net_profiles_enabled = True
    config.fingerprint_presets = {}
    engine = FakeEngine()
    ticker = Ticker(config, engine, Journal(), fingerprint_probe=lambda: "zz|1|2|3")
    assert not any(action.startswith("fingerprint:") for action in ticker.tick())


def test_install_launches_script(monkeypatch, tmp_path: Path) -> None:
    script = tmp_path / "apply-update.cmd"
    script.write_text("@echo off\n", encoding="utf-8")
    monkeypatch.setattr(updateguard, "stage_update",
                        lambda url, target, sha="", progress=None: (True, str(script)))
    calls: list[list[str]] = []

    def fake_popen(arguments, **kwargs):
        calls.append(list(arguments))

    monkeypatch.setattr(winproc, "popen_hidden", fake_popen)
    ok, result = updateguard.install("https://example.com/app.exe", str(tmp_path / "app.exe"))
    assert ok and result == str(script)
    assert calls and calls[0][:2] == ["cmd", "/c"]


def test_install_reports_download_error(monkeypatch) -> None:
    monkeypatch.setattr(updateguard, "stage_update",
                        lambda url, target, sha="", progress=None: (False, "сеть недоступна"))
    ok, error = updateguard.install("https://example.com/app.exe", "app.exe")
    assert not ok and "сеть" in error
