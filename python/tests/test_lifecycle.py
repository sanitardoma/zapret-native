"""Тесты жизненного цикла: старт с обходом, выход, откат пресета после переключения."""
from __future__ import annotations

import time
from pathlib import Path

from zapret_py import loc, webui
from zapret_py.config import Config, ConfigStore
from zapret_py.journal import Journal


class FakeEngine:
    def __init__(self, running: bool = False):
        self.running = running
        self.installed = True
        self.started: list[str] = []
        self.stopped = 0

    def start(self, preset=None):
        self.started.append(preset or "")
        self.running = True
        return True, ""

    def stop(self, keep_preset=True):
        self.stopped += 1
        self.running = False

    def driver_state(self):
        return "RUNNING"

    def foreign_pids(self):
        return []

    def our_pid(self):
        return 0

    def describe_command(self, preset=None):
        return ""


class FakeIncy:
    running = False
    installed = False
    exe = ""

    def __init__(self):
        self.stopped = 0

    def start(self):
        return True, ""

    def stop(self):
        self.stopped += 1

    def probe_port(self, timeout=0.2):
        return False


class FakeTelegram:
    configured = False
    running = False
    link = ""

    def __init__(self):
        self.stopped = 0

    def stop(self):
        self.stopped += 1

    def watchdog_tick(self):
        return None


class FakeWindow:
    def __init__(self):
        self.hidden = False
        self.destroyed = False
        self.width = 1180
        self.height = 780

    def hide(self):
        self.hidden = True

    def destroy(self):
        self.destroyed = True


def make_state(tmp_path: Path, engine: FakeEngine | None = None, **values) -> webui.UiState:
    config = Config(zapret_dir=str(tmp_path), **values)
    store = ConfigStore(tmp_path / "config.json")
    journal = Journal(tmp_path / "test.log")
    return webui.UiState(store, config, journal, engine or FakeEngine(),  # type: ignore[arg-type]
                         object(), FakeIncy(), FakeTelegram())  # type: ignore[arg-type]


def test_start_preset_remembers_previous(tmp_path: Path) -> None:
    engine = FakeEngine()
    state = make_state(tmp_path, engine, preset="a.bat")
    ok, error = state.start_preset("b.bat")
    assert ok and not error
    assert engine.started == ["b.bat"]
    assert state.config.previous_preset == "a.bat"
    assert state._verify_at > 0
    assert state._verified_current is False


def test_start_preset_rejects_empty(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    ok, error = state.start_preset("")
    assert not ok and "пресет" in error


def test_verify_after_switch_rolls_back(monkeypatch, tmp_path: Path) -> None:
    engine = FakeEngine(running=True)
    state = make_state(tmp_path, engine, preset="new.bat", previous_preset="old.bat")
    state.config.rollback_on_worse = True
    state.config.last_ok_count = 10
    state._verify_at = time.monotonic() - 1
    state._verified_current = False

    class Result:
        def __init__(self, ok: bool) -> None:
            self.ok = ok
            self.name = "цель"
            self.ms = 10

    monkeypatch.setattr(webui, "run_checks", lambda *a, **k: [Result(True)] * 3)
    state.verify_after_switch()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and state.config.preset != "old.bat":
        time.sleep(0.02)
    assert state.config.preset == "old.bat"
    assert "old.bat" in engine.started
    assert state.config.last_ok_count == 3


def test_verify_after_switch_keeps_better_preset(monkeypatch, tmp_path: Path) -> None:
    engine = FakeEngine(running=True)
    state = make_state(tmp_path, engine, preset="new.bat", previous_preset="old.bat")
    state.config.last_ok_count = 3
    state._verify_at = time.monotonic() - 1
    state._verified_current = False

    class Result:
        ok = True
        name = "цель"
        ms = 10

    monkeypatch.setattr(webui, "run_checks", lambda *a, **k: [Result()] * 5)
    state.verify_after_switch()
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline and state.config.last_ok_count != 5:
        time.sleep(0.02)
    assert state.config.preset == "new.bat"
    assert state.config.last_ok_count == 5
    assert "old.bat" not in engine.started


def test_shutdown_stops_everything(tmp_path: Path) -> None:
    engine = FakeEngine(running=True)
    state = make_state(tmp_path, engine)
    state.config.stop_on_exit = True
    state.shutdown()
    assert engine.stopped == 1
    assert state.incy.stopped == 1
    assert state.tg.stopped == 1


def test_shutdown_keeps_running_when_disabled(tmp_path: Path) -> None:
    engine = FakeEngine(running=True)
    state = make_state(tmp_path, engine)
    state.config.stop_on_exit = False
    state.shutdown()
    assert engine.stopped == 0


def test_on_startup_hides_window(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    state.config.start_minimized = True
    state.config.start_bypass = False
    state.config.check_zapret_updates = False
    state.window = FakeWindow()
    state.on_startup()
    assert state.window.hidden is True


def test_header_has_exit_button(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    html = webui._compose(state)
    assert 'data-a="exit"' in html
    assert 'title="Выход"' in html
    loc.set_lang("en")
    try:
        html_en = webui._compose(state)
        assert "Quit" in html_en
    finally:
        loc.set_lang("ru")


def test_exit_always_stops_and_closes(tmp_path: Path) -> None:
    engine = FakeEngine(running=True)
    state = make_state(tmp_path, engine)
    state.config.stop_on_exit = False
    state.window = FakeWindow()
    api = webui.Api(state)
    api._window = state.window
    api.act_exit()
    assert engine.stopped == 1
    assert state.incy.stopped == 1
    assert state.tg.stopped == 1
    assert state.window.destroyed is True


def test_shutdown_is_idempotent(tmp_path: Path) -> None:
    engine = FakeEngine(running=True)
    state = make_state(tmp_path, engine)
    state.shutdown(True)
    state.shutdown(True)
    assert engine.stopped == 1
