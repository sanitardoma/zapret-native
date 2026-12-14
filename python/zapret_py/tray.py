"""Трей-иконка (pystray) с меню управления обходом."""
from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any


def available() -> bool:
    try:
        import pystray  # noqa: F401
        from PIL import Image  # noqa: F401
    except ImportError:
        return False
    return True


class Tray:
    def __init__(self, actions: dict[str, Callable[[], None]], lang: str = "ru"):
        self.actions = actions
        self.lang = lang
        self._icon: Any = None

    @staticmethod
    def _image():
        from PIL import Image, ImageDraw

        image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.ellipse((6, 6, 58, 58), fill=(53, 208, 127, 255))
        draw.ellipse((22, 22, 42, 42), fill=(18, 24, 32, 255))
        return image

    def start(self) -> bool:
        if not available():
            return False
        import pystray

        labels = {
            "toggle": "Остановить обход" if self.lang == "ru" else "Stop bypass",
            "scan": "Подобрать пресет" if self.lang == "ru" else "Scan preset",
            "check": "Проверить" if self.lang == "ru" else "Check",
            "exit": "Выход" if self.lang == "ru" else "Exit",
        }
        menu = pystray.Menu(
            *[
                pystray.MenuItem(labels[key], functools.partial(self._invoke, key))
                for key in ("toggle", "scan", "check")
            ],
            pystray.MenuItem(labels["exit"], lambda: self.actions["exit"]()),
        )
        self._icon = pystray.Icon("ZapretNative", self._image(), "Zapret", menu)
        self._icon.run_detached()
        return True

    def _invoke(self, key: str) -> None:
        self.actions[key]()

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:  # noqa: BLE001, S110
                pass
            self._icon = None

    def notify(self, text: str) -> None:
        if self._icon is not None:
            try:
                self._icon.notify(text, "Zapret")
            except Exception:  # noqa: BLE001, S110
                pass
