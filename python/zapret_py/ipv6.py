"""IPv6: состояние и включение/выключение на активном адаптере (порт NetworkInfo)."""
from __future__ import annotations

import subprocess

from .winproc import run_hidden


def _powershell(command: str, timeout: int = 20) -> str:
    try:
        completed = run_hidden(
            ["powershell", "-NoProfile", "-Command", command],
            capture_output=True,
            check=False,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return completed.stdout.decode("cp866", errors="replace").strip()


def _quote(name: str) -> str:
    return name.replace("'", "''")


def active_adapter() -> str:
    command = (
        "(Get-NetRoute -DestinationPrefix '0.0.0.0/0' | "
        "Sort-Object RouteMetric | Select-Object -First 1).InterfaceAlias"
    )
    return _powershell(command).splitlines()[0].strip() if _powershell(command) else ""


def bound(adapter: str) -> bool | None:
    if not adapter:
        return None
    value = _powershell(
        f"(Get-NetAdapterBinding -Name '{_quote(adapter)}' -ComponentID ms_tcpip6).Enabled"
    ).strip()
    if value.lower() == "true":
        return True
    if value.lower() == "false":
        return False
    return None


def set_enabled(adapter: str, enabled: bool) -> tuple[bool, str]:
    if not adapter:
        return False, "не определён активный адаптер"
    verb = "Enable" if enabled else "Disable"
    command = f"{verb}-NetAdapterBinding -Name '{_quote(adapter)}' -ComponentID ms_tcpip6"
    value = _powershell(command)
    if value.lower().startswith(("true", "false")):
        return True, ""
    return False, value[:160] or "нет ответа PowerShell"


def status() -> tuple[str, bool | None]:
    adapter = active_adapter()
    return adapter, bound(adapter)
