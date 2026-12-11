"""Тесты стабильности Python-версии: один экземпляр, кэш сети, фоновый замер, прокрутка."""
from __future__ import annotations

import ctypes
import time
from pathlib import Path

from zapret_py import behaviors, webui, winproc
from zapret_py.behaviors import Ticker
from zapret_py.config import Config
from zapret_py.journal import Journal


def test_single_instance_mutex() -> None:
    name = "Local\\ZapretPy.Test.Single"
    first = winproc.acquire_single_instance(name)
    try:
        assert first
        assert winproc.acquire_single_instance(name) is None
    finally:
        if first:
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(first))
    third = winproc.acquire_single_instance(name)
    try:
        assert third
    finally:
        if third:
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(third))


def test_autostart_names_do_not_clash_with_csharp() -> None:
    assert behaviors.TASK_NAME == "ZapretPy"
    assert behaviors.WATCHDOG_TASK == "ZapretPy.Ensure"
    assert behaviors.RUN_KEY == "ZapretPy"
    assert behaviors.TASK_NAME != "ZapretNative"


class _Engine:
    running = False

    def start(self, preset=None):
        return True, ""

    def stop(self):
        self.running = False


def test_network_probe_cached(tmp_path: Path) -> None:
    calls: list[int] = []

    def probe() -> str:
        calls.append(1)
        return "HomeNet"

    config = Config(zapret_dir=str(tmp_path))
    config.net_profiles_enabled = True
    config.network_presets = {"HomeNet": "general.bat"}
    config.preset = "other.bat"
    ticker = Ticker(config, _Engine(), Journal(), network_probe=probe,
                    fingerprint_probe=lambda: "")
    ticker.tick()
    first = len(calls)
    ticker.tick()
    ticker.tick()
    assert first >= 1
    assert len(calls) == first, "имя сети не должно опрашиваться каждый тик"


def test_speed_watch_runs_in_background() -> None:
    config = Config()
    config.speed_watch = True
    config.speed_watch_minutes = 1
    config.speed_watch_min_mbps = 1
    config.net_profiles_enabled = False

    def slow_probe() -> float:
        time.sleep(0.25)
        return 42.0

    ticker = Ticker(config, _Engine(), Journal(), speed_probe=slow_probe,
                    network_probe=lambda: "HomeNet")
    ticker._last_speed_at = 0.0
    started = time.perf_counter()
    actions = ticker.tick()
    elapsed = time.perf_counter() - started
    assert "speed:start" in actions
    assert elapsed < 0.2, f"тик не должен ждать замер ({elapsed:.2f} с)"
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and not config.speed_history:
        time.sleep(0.02)
    assert config.speed_history and config.speed_history[0]["mbps"] == 42


def test_nav_resets_scroll_and_toggle_keeps(tmp_path: Path) -> None:
    config = Config(zapret_dir=str(tmp_path))
    state = webui.UiState(
        webui.ConfigStore(tmp_path / "config.json"), config, Journal(tmp_path / "log.txt"),
        _Engine(), object(), object(), object())  # type: ignore[arg-type]
    api = webui.Api(state)
    assert api.call("nav", ["settings"]).get("reset_scroll") is True
    result = api.call("cfg_bool", ["discord_udp"])
    assert result.get("render") is True
    assert not result.get("reset_scroll")
