"""Тесты web-интерфейса: дерево экранов, действия и оверлеи."""
from __future__ import annotations

import re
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
    assert 'class="content"' in text
    assert 'class="sidebar"' in text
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


def test_all_actions_wired(tmp_path: Path) -> None:
    """Каждое действие из HTML должно быть у Api: иначе кнопка молча ничего не делает."""
    state = make_state(tmp_path)
    api = webui.Api(state)
    missing: dict[str, list[str]] = {}

    def check(view: str) -> None:
        names = sorted(set(re.findall(r'data-a="([a-z0-9_]+)"', webui._compose(state))))
        missing[view] = [name for name in names if not hasattr(api, "act_" + name)]

    for screen in ("home", "profiles", "vpn", "diagnostics", "journal", "settings"):
        state.screen = screen
        check(screen)
    state.screen = "home"
    state.palette_open = True
    check("palette")
    state.palette_open = False
    state.wizard_open = True
    for step in range(4):
        state.wizard_step = step
        check(f"wizard-{step}")
    assert not any(missing.values()), missing


def test_diagram_help_toggles(tmp_path: Path) -> None:
    """Кнопка «Чем отличаются?» раскрывает и сворачивает таблицу сценариев."""
    state = make_state(tmp_path)
    api = webui.Api(state)
    state.screen = "home"
    assert "Чем отличаются?" in api.render()["html"]
    assert "Что включает" not in api.render()["html"]
    api.call("show_diagram_help")
    assert "Что включает" in api.render()["html"]
    api.call("show_diagram_help")
    assert "Что включает" not in api.render()["html"]


def test_diagram_shows_speed(tmp_path: Path) -> None:
    """Последний замер скорости виден в узлах схемы."""
    state = make_state(tmp_path)
    state.config.speed_history = [{"at": 1797080000, "mbps": 42.5}]
    state.screen = "home"
    html = webui._compose(state)
    assert html.count("↓ 42.5 Мбит/с") >= 1


def test_api_xray_add_and_clear(tmp_path: Path) -> None:
    """Кнопки Xray доходят до Api: добавить сервер из ссылки и очистить список."""
    state = make_state(tmp_path)
    api = webui.Api(state)
    state.config.xray_link_input = "vless://uuid-1@example.com:443?security=tls&type=ws&path=%2Fws#Test"
    api.call("xray_add")
    assert [s.get("host") for s in state.config.servers] == ["example.com"]
    assert state.config.xray_server
    api.call("xray_clear")
    assert state.config.servers == []
    assert state.config.xray_server == ""


def test_css_assets_present() -> None:
    """CSS образца лежит в webui/css и встраивается в документ."""
    assets = Path(__file__).resolve().parent.parent / "webui" / "css"
    for name in ("tokens.css", "app.css", "map.css"):
        assert (assets / name).is_file(), name
    text = (assets / "tokens.css").read_text(encoding="utf-8")
    assert "--surface" in text and "--sidebar-w" in text


def test_document_inlines_sample_css(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    page = webui.document(webui._compose(state), state.theme)
    assert "--surface-2" in page  # tokens.css
    assert ".map-branches" in page  # map.css
    assert ".card__title" in page  # app.css образца
    assert ".overlay" in page  # наши дополнения


def test_home_diagram_markup(tmp_path: Path) -> None:
    """Схема собрана из узлов и ветвей образца, линии рисует JS."""
    state = make_state(tmp_path)
    state.screen = "home"
    html = webui._compose(state)
    assert 'id="dash-lines"' in html
    assert 'class="map-branches"' in html
    for key in ("wan", "direct", "zapret", "vpn", "tgws", "tun"):
        assert f'id="dash-node-{key}"' in html, key
    for owner in ("direct", "zapret", "vpn", "tgws"):
        assert f'data-owner="{owner}"' in html, owner


def test_scan_view_enables_best_and_keeps_previous_preset(tmp_path, monkeypatch) -> None:
    from zapret_py import behaviors
    from zapret_py import scanner as scanner_module

    state = make_state(tmp_path)
    state.config.preset = "old.bat"
    state.config.presets = ["old.bat", "general.bat"]
    results = [scanner_module.ScanResult(
        preset="general.bat", ok=4, total=4, ping=50, mbps=10.0,
        runs=2, stability=1.0, score=110_000.0,
    )]

    class _Scanner:
        def __init__(self):
            self.results = results
            self.best = "general.bat"
            self.error = ""
            self.cancelled = False

        def scan(self, progress=None):
            return self.results

        def cancel(self):
            return None

    state.scanner = _Scanner()
    monkeypatch.setattr(behaviors, "network_name", lambda: "test-net")
    calls: list[str] = []
    real_start = state.start_preset

    def spy(preset: str):
        calls.append(preset)
        return real_start(preset)

    monkeypatch.setattr(state, "start_preset", spy)
    view = state.scan
    view.running = True
    view._run()
    # «Подобрать и включить» действительно запускает лучший пресет (как C#).
    assert calls == ["general.bat"]
    assert state.config.preset == "general.bat"
    assert state.config.previous_preset == "old.bat"
    assert state.config.last_scan_at > 0
    assert view.best == "general.bat"
    assert view.running is False
    assert view.error == ""


def test_scan_view_reports_cancel_and_empty_result(tmp_path) -> None:
    class _Scanner:
        def __init__(self, error: str, cancelled: bool):
            self.results = []
            self.best = ""
            self.error = error
            self.cancelled = cancelled

        def scan(self, progress=None):
            return []

        def cancel(self):
            return None

    state = make_state(tmp_path)
    state.scanner = _Scanner("Подбор пресета отменён", True)
    state.scan._run()
    assert state.scan.best == ""
    assert "отмен" in state.scan.best_text().lower()
    state = make_state(tmp_path)
    state.scanner = _Scanner("ни один пресет не дал доступа", False)
    state.scan._run()
    assert "не дал доступа" in state.scan.best_text()
