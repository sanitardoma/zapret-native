"""Трей web-UI: порт MainWindow.BuildTray на pystray.

Меню и поведение как в C#-версии: открыть окно, команды, переключение обхода и VPN,
перезапуск Discord, выход. Иконка — тот же щит: зелёный при включённом обходе или VPN,
серый в остальное время.
"""
from __future__ import annotations

from typing import Any


def available() -> bool:
    try:
        import pystray  # noqa: F401
        from PIL import Image  # noqa: F401
    except ImportError:
        return False
    return True


def tray_image(active: bool):
    """Значок трея: тёмный круг и щит (61,220,151) или серый (130,140,155)."""
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((1, 1, 30, 30), fill=(23, 27, 35, 255))
    points = [(16, 7), (24, 10), (24, 16), (16, 25), (8, 16), (8, 10)]
    fill = (61, 220, 151, 255) if active else (130, 140, 155, 255)
    draw.polygon(points, fill=fill)
    return image


class WebTray:
    """Иконка в трее; действия делегируются мосту Api."""

    def __init__(self, state):
        self.state = state
        self._icon = None
        self._active: bool | None = None
        self._hint_shown = False

    # Тексты пунктов меню — как в C# (MainWindow.BuildTray/RefreshTray).
    def label(self, key: str) -> str:
        state = self.state
        if key == "open":
            return "Открыть окно"
        if key == "commands":
            return "Команды… (Ctrl+K)"
        if key == "bypass":
            return "Выключить обход DPI" if state.engine_running else "Включить обход DPI"
        if key == "vpn":
            return "Отключить VPN" if state.incy_running else "Подключить VPN"
        if key == "discord":
            return "Перезапустить Discord"
        return "Выход"

    @property
    def started(self) -> bool:
        return self._icon is not None

    @property
    def active(self) -> bool:
        return bool(self.state.engine_running or self.state.incy_running)

    def start(self, api: Any) -> bool:
        if not available():
            return False
        import pystray

        def item(key: str, action) -> Any:
            return pystray.MenuItem(lambda _item: self.label(key), action)

        menu = pystray.Menu(
            item("open", lambda _icon, _item: api.show_window()),
            item("commands", lambda _icon, _item: api.palette_from_tray()),
            pystray.Menu.SEPARATOR,
            item("bypass", lambda _icon, _item: api.tray_toggle_bypass()),
            item("vpn", lambda _icon, _item: api.tray_toggle_vpn()),
            pystray.Menu.SEPARATOR,
            item("discord", lambda _icon, _item: api.tray_restart_discord()),
            pystray.Menu.SEPARATOR,
            item("exit", lambda _icon, _item: api.tray_exit()),
        )
        try:
            self._active = self.active
            self._icon = pystray.Icon(
                "ZapretNative", tray_image(self._active), "Запрет — обход блокировок", menu)
            self._icon.run_detached()
        except Exception:  # noqa: BLE001 - без трея программа работает дальше
            self._icon = None
            return False
        return True

    def update(self) -> None:
        """Обновить значок при смене состояния; меню пересобирается при открытии."""
        if self._icon is None:
            return
        active = self.active
        if active != self._active:
            self._active = active
            try:
                self._icon.icon = tray_image(active)
            except Exception:  # noqa: BLE001, S110 - значок обновится при следующем тике
                pass

    def notify(self, text: str, title: str = "Запрет") -> None:
        if self._icon is None:
            return
        try:
            self._icon.notify(text, title)
        except Exception:  # noqa: BLE001, S110 - уведомление не критично
            pass

    def hint(self) -> None:
        """Подсказка при первом сворачивании в трей (как BalloonTip в C#)."""
        if self._hint_shown:
            return
        self._hint_shown = True
        self.notify("Окно можно открыть двойным щелчком по значку.", "Запрет работает в трее")

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:  # noqa: BLE001, S110 - значок обновится при следующем тике
                pass
            self._icon = None
