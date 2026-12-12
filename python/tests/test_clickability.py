"""Кликабельность интерфейса: у каждой кнопки есть обработчик и причина disabled.

Эти проверки статические (HTML + app.js), но ловят именно те «мёртвые» элементы,
из-за которых кнопка выглядит рабочей, а клик ничего не делает.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser

import pytest

from zapret_py import webui

SCREENS = ("home", "profiles", "vpn", "diagnostics", "journal", "settings")


class _Buttons(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.buttons: list[dict] = []
        self._stack: list[dict] = []

    def handle_starttag(self, tag, attrs):
        record = {"tag": tag, "attrs": dict(attrs), "text": ""}
        if tag == "button":
            self.buttons.append(record)
        self._stack.append(record)

    def handle_data(self, data):
        if self._stack and self._stack[-1]["tag"] == "button":
            self._stack[-1]["text"] += data

    def handle_endtag(self, tag):
        while self._stack:
            record = self._stack.pop()
            if record["tag"] == tag:
                break


def _render(screen: str) -> str:
    state = webui._demo_state(screen)
    state.screen = screen
    return webui.document(webui._compose(state), state.theme)


@pytest.mark.parametrize("screen", SCREENS)
def test_every_button_has_handler(screen: str) -> None:
    parser = _Buttons()
    parser.feed(_render(screen))
    for button in parser.buttons:
        attrs = button["attrs"]
        text = " ".join(button["text"].split())[:60]
        assert attrs.get("data-a") or "data-filter" in attrs, \
            f"{screen}: кнопка без действия: «{text}» {attrs}"


@pytest.mark.parametrize("screen", SCREENS)
def test_disabled_buttons_explain_themselves(screen: str) -> None:
    parser = _Buttons()
    parser.feed(_render(screen))
    for button in parser.buttons:
        if "disabled" in button["attrs"]:
            title = (button["attrs"].get("title") or "").strip()
            text = " ".join(button["text"].split())[:60]
            assert title, f"{screen}: выключенная кнопка без причины: «{text}»"


def test_profile_filters_have_cards_and_keys() -> None:
    page = _render("profiles")
    chips = set(re.findall(r'data-filter="([^"]+)"', page))
    for key in ("all", "video", "voice", "games", "vpn"):
        assert key in chips, f"нет чипа фильтра {key}"
    kinds = re.findall(r'data-card="[^"]+" data-kind="([^"]+)"', page)
    assert kinds, "у карточек профилей нет data-kind"
    assert "видео" in kinds and "голос" in kinds and "игра" in kinds
    assert "data-vpn=" in page
    assert 'id="profiles-count" data-total=' in page


def test_app_js_handles_filters_and_keeps_state() -> None:
    js = (webui._assets_dir() / "app.js").read_text(encoding="utf-8")
    assert '"[data-filter]"' in js, "app.js не обрабатывает чипы фильтров"
    assert "video: \"видео\"" in js and "voice: \"голос\"" in js \
        and "games: \"игра\"" in js, "нет карты ключей фильтров"
    assert "profileFilter" in js, "фильтр не сохраняется между перерисовками"
