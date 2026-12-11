"""Тесты истории скорости, единого старта пресета и обновления из папки update."""
from __future__ import annotations

import datetime as dt
import time
from pathlib import Path

from zapret_py import updateguard, winproc
from zapret_py.behaviors import Ticker
from zapret_py.config import Config
from zapret_py.journal import Journal


class FakeEngine:
    def __init__(self) -> None:
        self.running = False
        self.started: list[str] = []

    def start(self, preset=None):
        self.started.append(preset or "")
        return True, ""

    def stop(self):
        self.running = False


def test_speed_watch_records_history() -> None:
    config = Config()
    config.speed_watch = True
    config.speed_watch_minutes = 1
    config.net_profiles_enabled = False
    engine = FakeEngine()
    ticker = Ticker(config, engine, Journal(), speed_probe=lambda: 12.5,
                    network_probe=lambda: "test")
    ticker._last_speed_at = 0.0
    ticker.tick()
    assert config.speed_history
    assert config.speed_history[0]["mbps"] == 12
    assert config.last_speed_mbps == 12


def test_speed_watch_restart_uses_injected_starter() -> None:
    config = Config()
    config.speed_watch = True
    config.speed_watch_minutes = 1
    config.speed_watch_min_mbps = 50
    config.net_profiles_enabled = False
    engine = FakeEngine()
    engine.running = True
    started: list[str] = []

    def starter(preset: str):
        started.append(preset)
        return True, ""

    ticker = Ticker(config, engine, Journal(), speed_probe=lambda: 1.0,
                    network_probe=lambda: "test", start_preset=starter)
    ticker._last_speed_at = 0.0
    actions = ticker.tick()
    assert "speed:start" in actions
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and not started:
        time.sleep(0.02)
    assert started


def test_schedule_uses_injected_starter() -> None:
    config = Config()
    config.schedule_enabled = True
    config.schedule_on = "00:00"
    config.schedule_off = "23:59"
    config.preset = "general.bat"
    config.net_profiles_enabled = False
    engine = FakeEngine()
    started: list[str] = []

    def starter(preset: str):
        started.append(preset)
        return True, ""

    ticker = Ticker(config, engine, Journal(), network_probe=lambda: "test",
                    start_preset=starter)
    ticker._schedule_state = False
    actions = ticker.tick(dt.datetime(2026, 12, 9, 12, 0))
    assert "schedule:on" in actions
    assert started == ["general.bat"]


def test_available_in_folder(tmp_path: Path) -> None:
    assert updateguard.available_in_folder(str(tmp_path)) == ""
    (tmp_path / "ZapretPython-0.6.0.exe").write_bytes(b"MZ")
    assert updateguard.available_in_folder(str(tmp_path)) == "ZapretPython-0.6.0.exe"


def test_install_from_folder(monkeypatch, tmp_path: Path) -> None:
    update = tmp_path / "update"
    update.mkdir()
    (update / "New.exe").write_bytes(b"MZnew")
    target = tmp_path / "ZapretPython.exe"
    target.write_bytes(b"MZold")
    launched: list[list[str]] = []

    def fake_popen(arguments, **kwargs):
        launched.append(list(arguments))

    monkeypatch.setattr(winproc, "popen_hidden", fake_popen)
    ok, script = updateguard.install_from_folder(str(update), str(target))
    assert ok
    assert Path(script).is_file()
    assert target.with_suffix(".exe.new").read_bytes() == b"MZnew"
    assert launched and launched[0][:2] == ["cmd", "/c"]


def test_install_from_empty_folder(tmp_path: Path) -> None:
    ok, error = updateguard.install_from_folder(str(tmp_path), str(tmp_path / "app.exe"))
    assert not ok and "нет exe" in error
