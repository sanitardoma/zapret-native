"""Журнал: кольцевой буфер в памяти и запись в файл с блокировкой."""
from __future__ import annotations

import threading
import time
from collections import deque
from pathlib import Path


class Journal:
    LIMIT = 800
    FILE_LIMIT_BYTES = 2 * 1024 * 1024

    def __init__(self, path: Path | str | None = None, limit: int = LIMIT):
        self.path = Path(path) if path else None
        self.limit = limit
        self._lines: deque[tuple[str, str, str]] = deque(maxlen=limit)
        self._lock = threading.Lock()
        self._file_lock = threading.Lock()
        # Счётчики за сеанс: их читают отчёт «плохо работает», диагностика
        # и запись здоровья. Раньше их не было — тик падал раз в 10 минут.
        self.warnings = 0
        self.errors = 0

    def add(self, level: str, text: str) -> None:
        clean = str(text).replace("\r\n", " | ").replace("\n", " | ").replace("\r", " | ").strip()
        if len(clean) > 4000:
            clean = clean[:4000] + "…"
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            self._lines.append((stamp, level, clean))
            if level == "warn":
                self.warnings += 1
            elif level == "error":
                self.errors += 1
        self._write(stamp, level, clean)

    def info(self, text: str) -> None:
        self.add("info", text)

    def warn(self, text: str) -> None:
        self.add("warn", text)

    def warning(self, text: str) -> None:
        """Совместимость со стандартным logging-именем."""
        self.warn(text)

    def error(self, text: str) -> None:
        self.add("error", text)

    def counters(self) -> tuple[int, int]:
        """(предупреждений, ошибок) за сеанс — без гонок с писателем."""
        with self._lock:
            return self.warnings, self.errors

    def snapshot(self, count: int | None = None) -> list[tuple[str, str, str]]:
        with self._lock:
            lines = list(self._lines)
        return lines[-count:] if count else lines

    def as_text(self) -> str:
        return "\n".join(f"{stamp} [{level}] {text}" for stamp, level, text in self.snapshot())

    def clear(self) -> None:
        """Очистить журнал: буфер и файл (кнопка «Очистить» на экране «Журнал»)."""
        with self._lock:
            self._lines.clear()
            self.warnings = 0
            self.errors = 0
        if self.path is not None:
            with self._file_lock:
                try:
                    self.path.write_text("", encoding="utf-8")
                except OSError:
                    pass

    def _write(self, stamp: str, level: str, text: str) -> None:
        if self.path is None:
            return
        with self._file_lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self.path.exists() and self.path.stat().st_size > self.FILE_LIMIT_BYTES:
                    backup = self.path.with_suffix(".log.bak")
                    backup.write_bytes(self.path.read_bytes())
                    self.path.unlink()
                with self.path.open("a", encoding="utf-8", newline="") as stream:
                    stream.write(f"{stamp} [{level}] {text}\n")
            except OSError:
                pass
