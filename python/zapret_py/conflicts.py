"""Конфликты окружения: чужие winws/VPN/прокси и служба zapret (порт Conflicts)."""
from __future__ import annotations

import subprocess

from .winproc import run_hidden

CONFLICT_PROCESSES = {
    "winws.exe": "старый winws",
    "winws2.exe": "winws2",
    "incy.exe": "INCY VPN",
    "wireguard.exe": "WireGuard",
    "openvpn.exe": "OpenVPN",
    "v2ray.exe": "v2ray",
    "xray.exe": "Xray",
    "clash.exe": "Clash",
    "nekoray.exe": "NekoRay",
    "proxy.exe": "неизвестный прокси",
}


def running_processes() -> set[str]:
    try:
        completed = run_hidden(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    names: set[str] = set()
    for line in completed.stdout.decode("cp866", errors="replace").splitlines():
        parts = [part.strip('"') for part in line.split('","')]
        if parts and parts[0].lower().endswith(".exe"):
            names.add(parts[0].lower())
    return names


def service_state() -> str:
    try:
        completed = run_hidden(["sc", "query", "zapret"], capture_output=True, check=False, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return "неизвестно"
    output = completed.stdout.decode("cp866", errors="replace").upper()
    for state in ("RUNNING", "STOPPED", "PAUSED", "START_PENDING", "STOP_PENDING"):
        if state in output:
            return state
    return "нет службы"


def detect(processes: set[str] | None = None) -> list[str]:
    names = processes if processes is not None else running_processes()
    findings = []
    for name, label in CONFLICT_PROCESSES.items():
        if name in names:
            findings.append(f"{label} ({name})")
    state = service_state()
    if state == "RUNNING":
        findings.append("служба zapret запущена — остановите её перед прямым запуском")
    return findings
