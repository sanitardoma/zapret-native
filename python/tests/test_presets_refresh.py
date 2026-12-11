"""Пресеты не должны «застревать» одним значением из конфига."""
from __future__ import annotations

import types

from zapret_py import webui
from zapret_py.config import Config


def test_refresh_presets_restores_folder_list(monkeypatch) -> None:
    config = Config()
    config.zapret_dir = "C:/zap"
    config.presets = ["browser-only.bat"]
    config.preset = "browser-only.bat"
    saved: list[bool] = []
    state = types.SimpleNamespace(config=config, save=lambda: saved.append(True))
    monkeypatch.setattr(webui, "list_presets", lambda path: ["general.bat", "browser-only.bat"])
    webui.UiState.refresh_presets(state)
    assert config.presets == ["general.bat", "browser-only.bat"]
    assert config.preset == "browser-only.bat"
    assert saved


def test_refresh_presets_skips_empty_folder(monkeypatch) -> None:
    config = Config()
    config.zapret_dir = "C:/zap"
    config.presets = ["old.bat"]
    saved: list[bool] = []
    state = types.SimpleNamespace(config=config, save=lambda: saved.append(True))
    monkeypatch.setattr(webui, "list_presets", lambda path: [])
    webui.UiState.refresh_presets(state)
    assert config.presets == ["old.bat"]
    assert not saved
