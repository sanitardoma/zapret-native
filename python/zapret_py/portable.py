"""Перезапуск Discord и portable-режим (порты DiscordClient и ConfigStore)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000


def discord_update_paths() -> list[Path]:
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return []
    found = []
    for folder in ("Discord", "DiscordPTB", "DiscordCanary"):
        update = Path(local) / folder / "Update.exe"
        if update.is_file():
            found.append(update)
    return found


def restart_discord(dry_run: bool = False) -> tuple[bool, list[str]]:
    """Закрыть клиенты и запустить заново через Update.exe (сбрасывает RTC/QUIC)."""
    commands: list[str] = []
    for name in ("Discord.exe", "DiscordPTB.exe", "DiscordCanary.exe"):
        commands.append(f"taskkill /IM {name} /F")
    updates = discord_update_paths()
    if not updates:
        return False, commands + ["Update.exe не найден"]
    commands.append(f'"{updates[0]}" --processStart Discord.exe')
    if dry_run:
        return True, commands
    for name in ("Discord.exe", "DiscordPTB.exe", "DiscordCanary.exe"):
        try:
            subprocess.run(["taskkill", "/IM", name, "/F"], capture_output=True, check=False, timeout=10)
        except (OSError, subprocess.SubprocessError):
            continue
    try:
        subprocess.Popen(
            [str(updates[0]), "--processStart", "Discord.exe"],
            cwd=str(updates[0].parent),
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except OSError as error:
        return False, commands + [str(error)]
    return True, commands


def portable_base() -> Path:
    """Папка portable-режима: рядом с exe (frozen) или текущая папка."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


def is_portable(base: Path | None = None) -> bool:
    return ((base or portable_base()) / "portable.txt").is_file()


def config_path(base: Path | None = None) -> Path:
    directory = base or portable_base()
    if is_portable(directory):
        return directory / "config.json"
    from .config import default_config_path

    return default_config_path()
