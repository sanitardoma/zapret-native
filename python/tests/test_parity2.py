"""Тесты Python-паритета, часть 2: нормализация конфига, поиск, автозапуск."""
from __future__ import annotations

from zapret_py import behaviors, webui, webui_settings
from zapret_py.config import Config, normalize


def test_normalize_clamps_values() -> None:
    config = Config()
    config.check_timeout = -5
    config.incy_port = 70000
    config.theme = "neon"
    config.scenario = "hack"
    config.preset = "../evil.bat"
    config.window_width = 10
    assert normalize(config) is True
    assert config.check_timeout == 1
    assert config.incy_port == 10808
    assert config.theme == "dark"
    assert config.scenario == "auto"
    assert config.preset == ""
    assert config.window_width >= 1000


def test_normalize_keeps_good_values() -> None:
    config = Config()
    assert normalize(config) is False


def test_settings_has_search_and_sections() -> None:
    state = webui._demo_state("settings")
    html = webui_settings.build_settings(state)
    assert 'id="settings-search"' in html
    assert "data-settings-section" in html


def test_autostart_target_type() -> None:
    assert isinstance(behaviors.autostart_target(), str)
