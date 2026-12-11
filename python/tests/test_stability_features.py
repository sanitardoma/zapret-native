"""Тесты стабильности 4.1: A/B-подбор, автопилот здоровья, откат обновления/crash-loop."""
from __future__ import annotations

import types

from zapret_py import behaviors, scanner, updateguard, webui
from zapret_py.checks import CheckResult
from zapret_py.config import Config
from zapret_py.journal import Journal
from zapret_py.scanner import Scanner


class _Engine:
    def __init__(self) -> None:
        self.installed = True
        self.starts: list[str] = []
        self.running = False

    def start(self, preset: str) -> tuple[bool, str]:
        self.starts.append(preset)
        self.running = True
        return True, ""

    def stop(self) -> None:
        self.running = False


def _scan_config() -> Config:
    config = Config()
    config.presets = ["a.bat", "b.bat"]
    config.scan_runs = 2
    config.scan_candidates = 0
    config.targets = [{"name": "t", "url": "https://example", "kind": "http"}]
    return config


def test_ab_interleaves_candidates(monkeypatch) -> None:
    monkeypatch.setattr(scanner, "is_admin", lambda: True)
    monkeypatch.setattr(scanner, "WARMUP_SECONDS", 0.0)
    monkeypatch.setattr(scanner, "run_checks", lambda *args, **kwargs: [CheckResult(name="t", ok=True, ms=10)])
    monkeypatch.setattr(scanner, "measure_speed",
                        lambda *args, **kwargs: types.SimpleNamespace(mbps=10.0))
    engine = _Engine()
    scan = Scanner(engine, _scan_config(), Journal())
    results = scan.scan()
    assert engine.starts == ["a.bat", "b.bat", "a.bat", "b.bat"]
    assert [item.preset for item in results] == ["a.bat", "b.bat"]
    assert all(item.runs == 2 for item in results)


def _fake_state(config: Config, calls: list[str]) -> types.SimpleNamespace:
    return types.SimpleNamespace(
        config=config,
        journal=Journal(),
        engine_running=True,
        elevated=True,
        scan=types.SimpleNamespace(running=False),
        health=lambda: {"has_data": True, "score": 10},
        start_preset=lambda preset: (calls.append(preset) or (True, "")),
        notify=lambda *args: None,
        _low_health_since=0.0,
        _autopilot_at=0.0,
    )


def test_autopilot_returns_trusted_preset(monkeypatch) -> None:
    config = Config()
    config.autopilot = True
    config.autopilot_threshold = 50
    config.autopilot_minutes = 1
    config.autopilot_cooldown_minutes = 1
    config.best_presets = {"Home": "good.bat"}
    config.preset = "bad.bat"
    calls: list[str] = []
    state = _fake_state(config, calls)
    monkeypatch.setattr(behaviors, "network_name", lambda: "Home")
    clock = iter([100.0, 100.5, 200.0])
    monkeypatch.setattr(webui.time, "monotonic", lambda: next(clock))
    webui.UiState.autopilot_check(state)
    assert calls == []
    webui.UiState.autopilot_check(state)
    assert calls == []
    webui.UiState.autopilot_check(state)
    assert calls == ["good.bat"]


def test_autopilot_skips_without_trusted_preset(monkeypatch) -> None:
    config = Config()
    config.autopilot = True
    config.best_presets = {}
    calls: list[str] = []
    state = _fake_state(config, calls)
    state._low_health_since = 0.0
    monkeypatch.setattr(behaviors, "network_name", lambda: "Home")
    monkeypatch.setattr(webui.time, "monotonic", lambda: 1000.0)
    webui.UiState.autopilot_check(state)
    assert calls == []


def test_crash_loop_after_three_boots(tmp_path) -> None:
    exe = tmp_path / "ZapretPython.exe"
    exe.write_bytes(b"x")
    assert updateguard.record_boot(str(exe)) is False
    assert updateguard.record_boot(str(exe)) is False
    assert updateguard.record_boot(str(exe)) is True


def test_update_rollback_after_three_bad_starts(tmp_path) -> None:
    exe = tmp_path / "ZapretPython.exe"
    exe.write_bytes(b"old")
    updateguard.prepare_install(str(exe), "4.1.0")
    assert (tmp_path / "ZapretPython.exe.old").read_bytes() == b"old"
    assert updateguard.recover_on_start(str(exe), launch=False) == "pending"
    assert updateguard.recover_on_start(str(exe), launch=False) == "pending"
    assert updateguard.recover_on_start(str(exe), launch=False) == "rolled_back"
    assert (tmp_path / "rollback-update.cmd").exists()
    updateguard.confirm_update(str(exe))
    assert not (tmp_path / "update-state.json").exists()
    assert not (tmp_path / "ZapretPython.exe.old").exists()
