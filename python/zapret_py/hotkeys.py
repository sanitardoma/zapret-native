"""Глобальные горячие клавиши через RegisterHotKey (порт Hotkeys из Platform.cs)."""
from __future__ import annotations

import ctypes
import threading
from collections.abc import Callable
from ctypes import wintypes

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

_MODIFIERS = {
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
    "windows": MOD_WIN,
}

_NAMED_KEYS = {
    "space": 0x20,
    "tab": 0x09,
    "enter": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "insert": 0x2D,
    "delete": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
}


def parse_hotkey(text: str) -> tuple[int, int]:
    """'Ctrl+Alt+B' → (модификаторы, виртуальный код клавиши)."""
    parts = [part.strip().lower() for part in text.replace("+", " ").split() if part.strip()]
    if len(parts) < 2:
        raise ValueError(f"некорректная комбинация: {text}")
    modifiers = 0
    for part in parts[:-1]:
        if part not in _MODIFIERS:
            raise ValueError(f"неизвестный модификатор: {part}")
        modifiers |= _MODIFIERS[part]
    key = parts[-1]
    if len(key) == 1 and key.isalnum():
        return modifiers, ord(key.upper())
    if key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        return modifiers, 0x70 + int(key[1:]) - 1
    if key in _NAMED_KEYS:
        return modifiers, _NAMED_KEYS[key]
    raise ValueError(f"неизвестная клавиша: {key}")


class HotkeyManager:
    """Регистрирует клавиши в отдельном потоке с циклом сообщений."""

    def __init__(self, bindings: dict[str, Callable[[], None]]):
        self.bindings = bindings
        self.registered: list[str] = []
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._ready = threading.Event()

    def start(self) -> bool:
        if self._thread is not None and self._thread.is_alive():
            return True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        self._ready.wait(timeout=2)
        return bool(self.registered)

    def _loop(self) -> None:
        user32 = ctypes.windll.user32
        self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        mapping: dict[int, Callable[[], None]] = {}
        for index, (text, callback) in enumerate(self.bindings.items()):
            try:
                modifiers, key = parse_hotkey(text)
            except ValueError:
                continue
            identifier = 9100 + index
            if user32.RegisterHotKey(None, identifier, modifiers, key):
                mapping[identifier] = callback
                self.registered.append(text)
        self._ready.set()
        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_HOTKEY and message.wParam in mapping:
                try:
                    mapping[message.wParam]()
                except Exception:  # noqa: BLE001, S112 - клавиша не должна ронять поток
                    continue
        for identifier in mapping:
            user32.UnregisterHotKey(None, identifier)

    def stop(self) -> None:
        if self._thread_id:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._thread = None
        self._thread_id = 0
        self.registered = []
