"""Тесты web-интерфейса."""
from __future__ import annotations

from pathlib import Path

from zapret_py.config import Config, ConfigStore
from zapret_py.journal import Journal
from zapret_py.webui import HTML, Api


class StubEngine:
    running = False

    def start(self, preset):
        return True, ""

    def stop(self):
        pass

    def wait_driver(self, timeout=0):
        return True


def test_html_exists() -> None:
    assert HTML.exists()
    text = HTML.read_text(encoding="utf-8")
    assert "Здоровье соединения" in text
    assert "Схема подключения" in text
    assert "Профили" in text


def test_api_state(tmp_path: Path) -> None:
    config = Config(zapret_dir=str(tmp_path))
    store = ConfigStore(tmp_path / "config.json")
    api = Api(store, config, Journal(), StubEngine())  # type: ignore[arg-type]
    state = api.state()
    assert state["version"]
    assert "preset" in state and "health" in state
    assert api.save(str(tmp_path), "general.bat")
    assert config.preset == "general.bat"
