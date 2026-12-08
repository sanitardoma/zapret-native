"""MTU до 1.1.1.1 и версия установленного/актуального zapret (порт ZapretUpdater)."""
from __future__ import annotations

import json
import re
import subprocess
import urllib.request
from pathlib import Path

USER_AGENT = "ZapretPy/0.3"


def _ping_ok(output: str) -> bool:
    lowered = output.lower()
    return "ttl=" in lowered or "ttl " in lowered


def measure_mtu(host: str = "1.1.1.1", timeout: float = 1.0) -> int | None:
    """Подобрать MTU пингом с DF: 1472…1200, вернуть размер пакета + 28."""
    for size in range(1472, 1199, -20):
        try:
            completed = subprocess.run(
                ["ping", "-n", "1", "-f", "-l", str(size), "-w", str(int(timeout * 1000)), host],
                capture_output=True,
                check=False,
                timeout=timeout + 2,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        output = completed.stdout.decode("cp866", errors="replace")
        if _ping_ok(output):
            return size + 28
    return None


def installed_version(zapret_dir: str) -> str:
    root = Path(zapret_dir)
    for name in ("version.txt", "VERSION", "version"):
        file = root / name
        if file.is_file():
            text = file.read_text(encoding="utf-8", errors="replace").strip()
            match = re.search(r"\d+(?:\.\d+)+", text)
            if match:
                return match.group(0)
    service = root / "service.bat"
    if service.is_file():
        match = re.search(r"(\d+\.\d+\.\d+)", service.read_text(encoding="utf-8", errors="replace"))
        if match:
            return match.group(1)
    return ""


def latest_version(repo: str = "Flowseal/zapret-discord-youtube", timeout: float = 8.0) -> str:
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/releases/latest",
        headers={"User-Agent": USER_AGENT},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return ""
    tag = str(data.get("tag_name") or data.get("name") or "")
    match = re.search(r"\d+(?:\.\d+)+", tag)
    return match.group(0) if match else ""
