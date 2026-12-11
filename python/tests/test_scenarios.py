"""Тесты сценария «Браузер»: QUIC выключен, TLS-пресет в приоритете."""
from __future__ import annotations

import types

from zapret_py import webui
from zapret_py.config import Config


def test_browser_scenario_title() -> None:
    assert webui.scenario_title("browser") == "Браузер"


def test_browser_scenario_prefers_tls_preset() -> None:
    config = Config()
    config.presets = ["general.bat", "general (TLS 1.3).bat"]
    fake = types.SimpleNamespace(config=config)
    preset = webui.UiState.scenario_preset(fake, "browser")  # type: ignore[arg-type]
    assert preset == "general (TLS 1.3).bat"


def test_browser_scenario_falls_back_to_general() -> None:
    config = Config()
    config.presets = ["general.bat", "general (ALT).bat"]
    fake = types.SimpleNamespace(config=config)
    preset = webui.UiState.scenario_preset(fake, "browser")  # type: ignore[arg-type]
    assert preset == "general.bat"
