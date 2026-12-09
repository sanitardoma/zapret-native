"""Тесты локализации web-UI (порт native/src/Loc.cs)."""
from __future__ import annotations

import pytest

from zapret_py import loc, webui_kit


@pytest.fixture(autouse=True)
def _reset_lang():
    loc.set_lang("ru")
    yield
    loc.set_lang("ru")


def test_dictionary_is_ported() -> None:
    assert len(loc.MAP) >= 150
    assert loc.MAP["Главная"] == "Home"
    assert loc.MAP["Настройки"] == "Settings"
    assert loc.MAP["Проверки"] == "Checks"


def test_russian_is_default() -> None:
    assert not loc.is_english()
    assert loc.t("Главная") == "Главная"


def test_english_translates_known_keys() -> None:
    loc.set_lang("en")
    assert loc.is_english()
    assert loc.t("Главная") == "Home"
    assert loc.t("Профили") == "Profiles"
    assert loc.t("Схема подключения") == "Connection diagram"


def test_unknown_keys_stay_russian() -> None:
    loc.set_lang("en")
    assert loc.t("Пользовательский текст") == "Пользовательский текст"
    assert loc.t("") == ""


def test_lang_normalization() -> None:
    loc.set_lang("EN")
    assert loc.is_english()
    loc.set_lang("de")
    assert not loc.is_english()


def test_kit_translates_labels() -> None:
    loc.set_lang("en")
    html = webui_kit.t("Главная", 13, "var(--text)")
    assert "Home" in html
    assert "Главная" not in html
    loc.set_lang("ru")
    html = webui_kit.t("Главная", 13, "var(--text)")
    assert "Главная" in html


def test_api_switches_language(tmp_path) -> None:
    from zapret_py import webui
    from zapret_py.config import Config, ConfigStore
    from zapret_py.journal import Journal

    class Engine:
        running = False
        installed = True

        def start(self, preset=None):
            return True, ""

        def stop(self, keep_preset=True):
            return None

    class Incy:
        running = False
        installed = False
        exe = ""

    class Telegram:
        configured = False
        running = False
        link = ""

    state = webui.UiState(
        ConfigStore(tmp_path / "config.json"),
        Config(zapret_dir=str(tmp_path)),
        Journal(tmp_path / "log.txt"),
        Engine(),  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        Incy(),
        Telegram(),
    )
    api = webui.Api(state)
    api.act_cfg_pick("lang", 1)
    assert state.config.lang == "en"
    assert loc.is_english()
    html = api.render()["html"]
    assert "Home" in html and "Checks" in html
    api.act_cfg_pick("lang", 1)
    assert state.config.lang == "ru"
    assert "Главная" in api.render()["html"]
