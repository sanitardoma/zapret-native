"""Чёрный ящик: кольцевой буфер журнала и дамп состояния (порт BlackBox.cs)."""
from __future__ import annotations

import threading
import time
import traceback
from collections import deque
from collections.abc import Callable
from pathlib import Path

from .journal import Journal


class EventLog:
    """Кольцевой журнал событий с таймингами для «чёрного ящика»."""

    def __init__(self, maxlen: int = 500):
        self._items: deque[dict] = deque(maxlen=maxlen)
        self._lock = threading.Lock()

    def record(self, stage: str, status: str = "ok", detail: str = "",
               duration_ms: float | None = None) -> dict:
        item = {
            "at": time.time(),
            "stage": str(stage),
            "status": str(status),
            "detail": str(detail)[:1000],
            "duration_ms": round(float(duration_ms), 1) if duration_ms is not None else None,
        }
        with self._lock:
            self._items.append(item)
        return item

    def snapshot(self) -> list[dict]:
        with self._lock:
            return [dict(item) for item in self._items]

    def lines(self) -> list[str]:
        result = []
        for item in self.snapshot():
            stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(item["at"]))
            millis = int((item["at"] % 1) * 1000)
            duration = item.get("duration_ms")
            tail = f" · {duration:g} мс" if isinstance(duration, (int, float)) else ""
            detail = f" · {item['detail']}" if item.get("detail") else ""
            result.append(
                f"{stamp}.{millis:03d} [{item['status']}] {item['stage']}{tail}{detail}"
            )
        return result


class BlackBox:
    def __init__(self, data_dir: Path, journal: Journal, state_provider: Callable[[], str] | None = None):
        self.data_dir = Path(data_dir)
        self.journal = journal
        self.state_provider = state_provider or (lambda: "")
        self.events = EventLog()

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
            lines.append("=== события с таймингами ===")
            lines.extend(self.events.lines() or ["(событий нет)"])
            path.write_text("\n".join(lines), encoding="utf-8")
            self.journal.info(f"Чёрный ящик сохранён: {path}")
            return str(path)
        except OSError as write_error:
            self.journal.error(f"Не удалось сохранить чёрный ящик: {write_error}")
            return ""
