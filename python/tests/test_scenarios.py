"""Тесты сценария «Браузер»: QUIC выключен, TLS-пресет в приоритете."""
from __future__ import annotations

import types

from zapret_py import browserpreset, webui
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


def test_browser_preset_builds_port_filters(tmp_path) -> None:
    (tmp_path / "general.bat").write_text(
        '@echo off\nstart "zapret" /min "%BIN%winws2.exe" '
        "--wf-tcp-out=1,2,2053 --wf-udp-out=3,4 ^\n--lua-init=@\"x\"\n",
        encoding="utf-8")
    ok, message = browserpreset.build(str(tmp_path), "general.bat")
    assert ok is True and message == browserpreset.NAME
    content = (tmp_path / browserpreset.NAME).read_text(encoding="utf-8")
    assert "--wf-tcp-out=80,443" in content
    assert "--wf-udp-out=443" in content
    assert "=1,2" not in content


def test_browser_preset_requires_source(tmp_path) -> None:
    ok, message = browserpreset.build(str(tmp_path), "general.bat")
    assert ok is False and "не найден" in message
