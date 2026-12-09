"""Тесты web-интерфейса: дерево экранов, действия и оверлеи."""
from __future__ import annotations

from pathlib import Path
from typing import ClassVar

from zapret_py import webui
from zapret_py.config import Config, ConfigStore
from zapret_py.journal import Journal


class StubEngine:
    running = False
    installed = True

    def start(self, preset=None):
        return True, ""

    def stop(self, keep_preset: bool = True) -> None:
        return None

    def driver_state(self) -> str:
        return "STOPPED"

    def foreign_pids(self) -> list[int]:
        return []

    def our_pid(self) -> int:
        return 0

    def describe_command(self, preset=None) -> str:
        return ""


class StubIncy:
    running = False
    installed = True
    exe = ""

    def start(self):
        return True, ""

    def stop(self) -> None:
        return None

    def probe_port(self, timeout: float = 0.2) -> bool:
        return False


class StubScanner:
    results: ClassVar[list] = []
    best = ""

    def cancel(self) -> None:
        return None


class StubTelegram:
    configured = False
    running = False
    link = ""


def make_state(tmp_path: Path, **values) -> webui.UiState:
    config = Config(zapret_dir=str(tmp_path), **values)
    store = ConfigStore(tmp_path / "config.json")
    journal = Journal(tmp_path / "test.log")
    state = webui.UiState(store, config, journal, StubEngine(), StubScanner(),  # type: ignore[arg-type]
                          StubIncy(), StubTelegram())  # type: ignore[arg-type]
    return state


def test_document_contains_shell(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    text = webui.document(webui._compose(state), state.theme)
    assert "Запрет" in text
    assert "Здоровье соединения" in text
    assert "Схема подключения" in text
    assert "content" in text
    assert "<style>" in text and "<script>" in text


def test_all_screens_render(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    titles = {
        "home": "Здоровье соединения",
        "profiles": "Профили сервисов",
        "vpn": "Локальный клиент INCY",
        "diagnostics": "Состояние",
        "journal": "Очистить",
        "settings": "Соединение",
    }
    for screen, marker in titles.items():
        state.screen = screen
        html = webui._compose(state)
        assert marker in html, screen


def test_navigation_and_theme(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    api = webui.Api(state)
    api.act_nav("settings")
    assert state.screen == "settings"
    assert "Соединение" in api.render()["html"]
    assert state.theme == "dark"
    api.act_toggle_theme()
    assert state.theme == "light"
    assert state.config.theme == "light"


def test_config_actions(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    api = webui.Api(state)
    before = state.config.discord_udp
    api.act_cfg_bool("discord_udp")
    assert state.config.discord_udp is not before
    api.act_cfg_segment("mode", 1)
    assert state.config.mode == "vpn"
    api.set_text("hotkey_bypass", "Q")
    assert state.config.hotkey_bypass == "Q"
    api.act_cfg_profile("twitch")
    assert state.profile_on("twitch") is True
    api.act_recommend_profiles()
    assert state.profile_on("youtube") is True


def test_palette(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    api = webui.Api(state)
    api.act_show_palette()
    assert state.palette_open
    assert "paletteInput" in api.render()["html"]
    api.act_palette_filter("журнал")
    html = api.render()["html"]
    assert "Журнал" in html
    api.act_escape()
    assert not state.palette_open
    api.act_show_palette()
    api.act_palette_run(0)
    assert not state.palette_open


def test_wizard(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    api = webui.Api(state)
    state.wizard_open = True
    assert "Добро пожаловать" in api.render()["html"]
    api.act_wizard_next()
    assert state.wizard_step == 1
    assert "Папка zapret" in api.render()["html"]
    api.act_wizard_skip()
    assert not state.wizard_open
    assert state.config.wizard_done is True


def test_journal_filter_and_clear(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    api = webui.Api(state)
    state.journal.info("обычная строка")
    state.journal.warn("предупреждение")
    state.journal.error("ошибка")
    assert state.journal_hint().startswith("Показано")
    api.act_journal_filter(1)
    rows = state.journal_rows()
    assert rows and all(level == "error" for _stamp, level, _text in rows)
    api.act_journal_clear()
    assert state.journal_rows() == []


def test_demo_mode_writes_file(tmp_path: Path) -> None:
    out = tmp_path / "demo.html"
    assert webui.main(demo=True, out=str(out)) == 0
    assert out.exists()
    text = out.read_text(encoding="utf-8")
    assert "Здоровье соединения" in text
