"""Конфигурация ZapretPy: чтение, запись, автоопределение папки zapret."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_TARGETS = [
    {"name": "YouTube", "url": "https://www.youtube.com/generate_204", "kind": "http"},
    {"name": "Discord", "url": "https://discord.com/api/v9/gateway", "kind": "http"},
    {"name": "Google", "url": "https://www.google.com/generate_204", "kind": "http"},
    {"name": "Telegram", "url": "https://web.telegram.org/", "kind": "http"},
]


def default_config_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "ZapretPy" / "config.json"


def _candidate_zapret_dirs() -> list[Path]:
    roots = [Path("C:/"), Path("D:/"), Path.home(), Path.home() / "Downloads"]
    found: list[Path] = []
    for root in roots:
        try:
            if not root.exists():
                continue
            for entry in root.iterdir():
                name = entry.name.lower()
                if entry.is_dir() and name.startswith("zapret") and (entry / "service.bat").exists():
                    found.append(entry)
        except OSError:
            continue
    return found


def _version_key(path: Path) -> tuple:
    """Ключ сортировки: сначала версия из имени (2.0.0 > 1.10.4), потом имя."""
    import re

    match = re.search(r"(\d+(?:\.\d+)+)", path.name)
    version = tuple(int(part) for part in match.group(1).split(".")) if match else (0,)
    return version, path.name.lower()


def autodetect_zapret_dir() -> str:
    candidates = [
        item
        for item in _candidate_zapret_dirs()
        if (item / "bin" / "winws2.exe").is_file() or (item / "bin" / "winws.exe").is_file()
    ]
    if not candidates:
        return ""
    candidates.sort(key=_version_key, reverse=True)
    return str(candidates[0])


@dataclass
class Config:
    zapret_dir: str = ""
    preset: str = "general.bat"
    presets: list[str] = field(default_factory=list)
    auto_scan: bool = True
    scan_runs: int = 2
    scan_candidates: int = 0
    check_timeout: int = 8
    check_attempts: int = 2
    tls_mode: str = "12"
    speed_test_url: str = "https://speed.cloudflare.com/__down?bytes=8000000"
    speed_test_bytes: int = 8_000_000
    targets: list[dict[str, Any]] = field(default_factory=lambda: [dict(item) for item in DEFAULT_TARGETS])
    tg_exe: str = ""
    tg_port: int = 1443
    tg_link: str = ""
    tg_auto_start: bool = False
    tg_watchdog: bool = False
    lan_enabled: bool = False
    lan_port: int = 10809
    lan_user: str = "zapret"
    lan_password_enc: str = ""
    lan_allow_lan: bool = False
    last_ok_count: int = 0
    last_stability: float = 0.0
    lang: str = "ru"

    def __post_init__(self) -> None:
        if not self.zapret_dir:
            self.zapret_dir = autodetect_zapret_dir()
        if self.scan_runs < 1:
            self.scan_runs = 1
        if self.scan_runs > 3:
            self.scan_runs = 3
        if self.tls_mode not in {"12", "13", "auto"}:
            self.tls_mode = "12"
        if not self.targets:
            self.targets = [dict(item) for item in DEFAULT_TARGETS]

    def targets_count(self) -> int:
        return len(self.targets)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ConfigStore:
    """Хранилище конфига с атомарной записью и резервной копией."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else default_config_path()

    def load(self) -> Config:
        if not self.path.exists():
            return Config()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return Config()
        known = {field_name for field_name in Config.__dataclass_fields__}
        filtered = {key: value for key, value in data.items() if key in known}
        return Config(**filtered)

    def save(self, config: Config) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            try:
                backup = self.path.with_suffix(".json.bak")
                backup.write_bytes(self.path.read_bytes())
            except OSError:
                pass
        temporary = self.path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(config.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, self.path)
