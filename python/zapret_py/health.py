"""Здоровье соединения и машина времени настроек (порты HealthScore.cs и ConfigHistory.cs)."""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path


def health_score(ok: int, total: int, mbps: float, ping: int, stability: float) -> int:
    if total <= 0:
        return 0
    success = max(0.0, min(1.0, ok / total))
    speed = max(0.0, min(1.0, mbps / 200.0))
    ping_part = 0.0 if ping <= 0 else max(0.0, min(1.0, 1.0 - ping / 1200.0))
    stability_part = max(0.0, min(1.0, stability))
    return round(max(0.0, min(100.0, success * 60 + speed * 20 + ping_part * 10 + stability_part * 10)))


def health_label(score: int) -> str:
    if score >= 80:
        return "отлично"
    if score >= 60:
        return "хорошо"
    if score >= 40:
        return "средне"
    return "плохо"


def health_breakdown(ok: int, total: int, mbps: float, ping: int, stability: float) -> str:
    return (
        f"цели {ok}/{total} · скорость {mbps:.1f} Мбит/с · пинг {ping} мс · "
        f"стабильность {round(stability * 100)}%"
    )


@dataclass
class Snapshot:
    path: Path
    created: float
    size: int


class ConfigHistory:
    LIMIT = 20
    THROTTLE = 45.0
    _last_capture = 0.0

    def __init__(self, data_dir: Path):
        self.folder = Path(data_dir) / "history"

    def capture(self, config_path: Path) -> None:
        try:
            if not config_path.exists():
                return
            if time.time() - ConfigHistory._last_capture < self.THROTTLE:
                return
            self.folder.mkdir(parents=True, exist_ok=True)
            data = config_path.read_bytes()
            entries = self.list()
            if entries and entries[0].size == len(data) and entries[0].path.read_bytes() == data:
                return
            name = time.strftime("config-%Y%m%d-%H%M%S") + f"-{int((time.time() % 1) * 1000):03d}.json"
            path = self.folder / name
            suffix = 1
            while path.exists():
                path = self.folder / f"{name[:-5]}-{suffix}.json"
                suffix += 1
            path.write_bytes(data)
            ConfigHistory._last_capture = time.time()
            self._trim()
        except OSError:
            pass

    def list(self) -> list[Snapshot]:
        result: list[Snapshot] = []
        try:
            for file in self.folder.glob("config-*.json"):
                stat = file.stat()
                result.append(Snapshot(file, stat.st_mtime, stat.st_size))
        except OSError:
            return result
        result.sort(key=lambda item: (item.created, item.path.name), reverse=True)
        return result

    def _trim(self) -> None:
        for entry in self.list()[self.LIMIT:]:
            try:
                entry.path.unlink()
            except OSError:
                pass

    def restore(self, snapshot: Snapshot, config_path: Path) -> None:
        import os
        import shutil

        temporary = config_path.with_name(config_path.name + ".restore.tmp")
        shutil.copyfile(snapshot.path, temporary)
        os.replace(temporary, config_path)

    @staticmethod
    def diff(snapshot: Path, current: Path) -> str:
        try:
            old = snapshot.read_text(encoding="utf-8", errors="replace").splitlines()
            new = current.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return ""
        changed = 0
        keys: list[str] = []
        for left, right in zip(old, new):
            if left == right:
                continue
            changed += 1
            for line in (left, right):
                text = line.strip()
                if '"' in text:
                    key = text.split('"')[1]
                    if key and key not in keys:
                        keys.append(key)
        changed += abs(len(old) - len(new))
        if not changed:
            return "без изменений"
        text = f"отличий: {changed}"
        if keys:
            text += " (" + ", ".join(keys[:4]) + ")"
        return text
