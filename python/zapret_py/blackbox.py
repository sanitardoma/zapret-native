"""Чёрный ящик: кольцевой буфер журнала и дамп состояния (порт BlackBox.cs)."""
from __future__ import annotations

import time
import traceback
from collections.abc import Callable
from pathlib import Path

from .journal import Journal


class BlackBox:
    def __init__(self, data_dir: Path, journal: Journal, state_provider: Callable[[], str] | None = None):
        self.data_dir = Path(data_dir)
        self.journal = journal
        self.state_provider = state_provider or (lambda: "")

    def dump(self, reason: str, error: BaseException | None = None) -> str:
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            path = self.data_dir / time.strftime("blackbox-%Y%m%d-%H%M%S.txt")
            lines = [f"Чёрный ящик · {time.strftime('%Y-%m-%d %H:%M:%S')}", f"Причина: {reason}"]
            if error is not None:
                lines.append(f"Исключение: {type(error).__name__}: {error}")
                lines.extend(traceback.format_exception(type(error), error, error.__traceback__))
            lines.append("")
            lines.append("=== состояние ===")
            try:
                lines.append(self.state_provider())
            except Exception as provider_error:  # noqa: BLE001
                lines.append(f"(состояние недоступно: {provider_error})")
            lines.append("=== последние записи ===")
            for stamp, level, text in self.journal.snapshot():
                lines.append(f"{stamp} [{level}] {text}")
            path.write_text("\n".join(lines), encoding="utf-8")
            self.journal.info(f"Чёрный ящик сохранён: {path}")
            return str(path)
        except OSError as write_error:
            self.journal.error(f"Не удалось сохранить чёрный ящик: {write_error}")
            return ""
