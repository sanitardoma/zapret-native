"""Тесты поведения C# 3.13.1: расписание, античит, сторож, импорт конфига."""
from __future__ import annotations

import datetime as dt
import time

from zapret_py.behaviors import Ticker, anti_cheat_hits, in_schedule_window, parse_time
from zapret_py.config import Config, config_from_csharp
from zapret_py.journal import Journal


class StubEngine:
    installed = True

    def __init__(self) -> None:
        self.running = False
        self.starts: list[str] = []
        self.stops = 0

    def start(self, preset: str):
        self.running = True
        self.starts.append(preset)
        return True, ""

    def stop(self) -> None:
        self.running = False
        self.stops += 1


def test_schedule_window() -> None:
    assert in_schedule_window(dt.time(10, 0), "08:00", "23:30")
    assert not in_schedule_window(dt.time(23, 45), "08:00", "23:30")
    assert in_schedule_window(dt.time(23, 0), "22:00", "06:00")
    assert in_schedule_window(dt.time(5, 0), "22:00", "06:00")
    assert not in_schedule_window(dt.time(12, 0), "22:00", "06:00")
    assert parse_time("мусор", dt.time(1, 2)) == dt.time(1, 2)


def test_anti_cheat_matching() -> None:
    running = {"game.exe", "steam.exe", "faceit.exe"}
    assert anti_cheat_hits("game.exe, faceit", running) == ["game.exe", "faceit"]
    assert anti_cheat_hits("", running) == []
    assert anti_cheat_hits("other.exe", running) == []


def test_ticker_schedule_and_anticheat() -> None:
    config = Config()
    config.schedule_enabled = True
    config.schedule_on = "08:00"
    config.schedule_off = "23:30"
    config.anti_cheat_pause = True
    config.anti_cheat_list = "game.exe"
    engine = StubEngine()
    ticker = Ticker(config, engine, Journal(), process_probe=lambda: set())

    actions = ticker.tick(dt.datetime(2026, 12, 8, 10, 0))
    assert "schedule:on" in actions
    assert engine.starts == [config.preset]
    assert engine.running

    ticker.process_probe = lambda: {"game.exe"}
    actions = ticker.tick(dt.datetime(2026, 12, 8, 10, 1))
    assert "anticheat:pause" in actions
    assert engine.stops == 1

    ticker.process_probe = lambda: set()
    actions = ticker.tick(dt.datetime(2026, 12, 8, 10, 2))
    assert "anticheat:resume" in actions
    assert engine.running


def test_ticker_schedule_off() -> None:
    config = Config()
    config.schedule_enabled = True
    config.schedule_on = "08:00"
    config.schedule_off = "23:30"
    engine = StubEngine()
    engine.running = True
    ticker = Ticker(config, engine, Journal())
    ticker.tick(dt.datetime(2026, 12, 8, 10, 0))
    actions = ticker.tick(dt.datetime(2026, 12, 8, 23, 45))
    assert "schedule:off" in actions
    assert not engine.running


def test_ticker_speed_watch() -> None:
    config = Config()
    config.speed_watch = True
    config.speed_watch_min_mbps = 20
    engine = StubEngine()
    engine.running = True
    ticker = Ticker(config, engine, Journal(), speed_probe=lambda: 5.0)
    actions = ticker.tick(dt.datetime(2026, 12, 8, 12, 0))
    assert "speed:start" in actions
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and engine.stops == 0:
        time.sleep(0.02)
    assert engine.stops == 1
    assert engine.starts == [config.preset]
    assert config.last_speed_mbps == 5


def test_ticker_network_profile() -> None:
    config = Config()
    config.net_profiles_enabled = True
    config.network_presets = {"Дом": "home.bat"}
    engine = StubEngine()
    engine.running = True
    ticker = Ticker(config, engine, Journal(), network_probe=lambda: "Дом")
    actions = ticker.tick(dt.datetime(2026, 12, 8, 12, 0))
    assert "network:Дом" in actions
    assert config.preset == "home.bat"


def test_import_csharp_config() -> None:
    imported = config_from_csharp(
        {
            "ZapretDir": "C:/zapret",
            "Preset": "general.bat",
            "ScanRuns": "3",
            "CheckTimeoutSeconds": "10",
            "ScheduleEnabled": True,
            "ScheduleOn": "09:00",
            "Targets": [{"Name": "YouTube", "Url": "https://youtube.com", "Kind": "HTTP"}],
        }
    )
    assert imported.preset == "general.bat"
    assert imported.scan_runs == 3
    assert imported.check_timeout == 10
    assert imported.schedule_enabled is True
    assert imported.targets[0]["kind"] == "http"
