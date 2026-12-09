"""QUIC-блок: правила Windows Firewall для браузеров и Discord (порт QuicBlock.cs)."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .winproc import run_hidden

RULE_PREFIX = "ZapretNative Block QUIC"


def _program_files() -> list[Path]:
    values = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")]
    return [Path(value) for value in values if value]


def browser_paths() -> list[Path]:
    roots = _program_files()
    candidates: list[Path] = []
    for root in roots:
        candidates += [
            root / "Google" / "Chrome" / "Application" / "chrome.exe",
            root / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            root / "Mozilla Firefox" / "firefox.exe",
            root / "Yandex" / "YandexBrowser" / "Application" / "browser.exe",
            root / "Opera" / "opera.exe",
            root / "Programs" / "Opera" / "opera.exe",
        ]
    return [path for path in candidates if path.is_file()]


def discord_paths() -> list[Path]:
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return []
    found: list[Path] = []
    for folder in ("Discord", "DiscordPTB", "DiscordCanary"):
        root = Path(local) / folder
        try:
            versions = sorted(root.glob("app-*"), reverse=True)
        except OSError:
            continue
        for version in versions:
            exe = version / "Discord.exe"
            if exe.is_file():
                found.append(exe)
                break
    return found


def rule_name(path: Path) -> str:
    return f"{RULE_PREFIX} - {path.name}"


def add_commands(paths: list[Path]) -> list[list[str]]:
    commands = []
    for path in paths:
        commands.append(
            [
                "netsh",
                "advfirewall",
                "firewall",
                "add",
                "rule",
                f"name={rule_name(path)}",
                "dir=out",
                "action=block",
                "protocol=udp",
                "remoteport=443",
                f"program={path}",
                "enable=yes",
            ]
        )
    return commands


def apply(include_discord: bool = False, dry_run: bool = False) -> tuple[int, list[str]]:
    """Создать правила; возвращает (сколько создано, команды)."""
    paths = browser_paths()
    if include_discord:
        paths += discord_paths()
    commands = add_commands(paths)
    if dry_run:
        return 0, [" ".join(command) for command in commands]
    created = 0
    for command in commands:
        try:
            completed = run_hidden(command, capture_output=True, check=False, timeout=20)
        except (OSError, subprocess.SubprocessError):
            continue
        if completed.returncode == 0:
            created += 1
    return created, [" ".join(command) for command in commands]


def remove(dry_run: bool = False) -> list[str]:
    command = ["netsh", "advfirewall", "firewall", "delete", "rule", f"name={RULE_PREFIX}*"]
    if dry_run:
        return [" ".join(command)]
    try:
        run_hidden(command, capture_output=True, check=False, timeout=20)
    except (OSError, subprocess.SubprocessError):
        pass
    return [" ".join(command)]


def active() -> bool:
    try:
        completed = run_hidden(
            ["netsh", "advfirewall", "firewall", "show", "rule", f"name={RULE_PREFIX} - chrome.exe"],
            capture_output=True,
            check=False,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    output = completed.stdout.decode("cp866", errors="replace")
    return "chrome.exe" in output.lower()
