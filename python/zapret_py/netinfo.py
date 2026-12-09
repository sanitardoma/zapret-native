"""Отпечаток сети: OUI шлюза, подсеть, DNS и MTU.

Порт NetworkInfo.ComputeFingerprint из native/src/Platform.cs. Отпечаток не зависит
от имени Wi-Fi, поэтому переименование сети или переустановка точки доступа не
сбрасывает запомненный пресет. Формат — как в C#: ``oui|subnet|dns|mtu`` строчными.
"""
from __future__ import annotations

import json
import re

from .winproc import run_hidden

MAC_PATTERN = re.compile(
    r"[0-9a-fA-F]{2}(?:[-:][0-9a-fA-F]{2}){5}",
)

# Get-NetIPConfiguration отдаёт те же данные, что .NET-свойства в C#,
# и не зависит от языка системы (в отличие от разбора ipconfig).
POWERSHELL_PROBE = (
    "$ErrorActionPreference='SilentlyContinue';"
    "$c = Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway } | Select-Object -First 1;"
    "if (-not $c) { return };"
    "$ip = ($c.IPv4Address | Where-Object { $_.AddressFamily -eq 2 } | Select-Object -First 1).IPAddress;"
    "$dns = ($c.DNSServer | Where-Object { $_.AddressFamily -eq 2 } | Select-Object -First 1).ServerAddresses[0];"
    "$mtu = (Get-NetIPInterface -InterfaceIndex $c.InterfaceIndex -AddressFamily IPv4"
    " | Select-Object -First 1).NlMtu;"
    "[pscustomobject]@{gw=$c.IPv4DefaultGateway.NextHop; ip=$ip; dns=$dns; mtu=$mtu}"
    " | ConvertTo-Json -Compress"
)


def oui_from_mac(mac: str) -> str:
    """Первые три байта MAC (OUI) в виде aa-bb-cc."""
    text = (mac or "").strip().lower().replace(":", "-")
    return text[:8] if len(text) >= 8 else text


def subnet_of(ip: str) -> str:
    """Подсеть /24: первые три октета IPv4."""
    parts = (ip or "").strip().split(".")
    return ".".join(parts[:3]) if len(parts) == 4 else (ip or "")


def format_fingerprint(oui: str, subnet: str, dns: str, mtu: int) -> str:
    return f"{oui}|{subnet}|{dns}|{mtu}".lower()


def gateway_mac(gateway: str) -> str:
    """MAC шлюза из arp -a (как NetworkInfo.GatewayMac)."""
    if not gateway:
        return ""
    try:
        completed = run_hidden(["arp", "-a", gateway], timeout=10)
    except OSError:
        return ""
    output = completed.stdout.decode("cp866", errors="replace")
    for line in output.splitlines():
        if gateway not in line:
            continue
        match = MAC_PATTERN.search(line)
        if match:
            return match.group(0).lower().replace(":", "-")
    return ""


def _probe() -> dict:
    try:
        completed = run_hidden(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", POWERSHELL_PROBE],
            timeout=20,
        )
    except OSError:
        return {}
    if completed.returncode != 0:
        return {}
    text = completed.stdout.decode("utf-8", errors="replace").strip()
    if not text:
        return {}
    line = text.splitlines()[-1]
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def fingerprint() -> str:
    """Отпечаток активного подключения или пустая строка, если данных нет."""
    data = _probe()
    gateway = str(data.get("gw") or "").strip()
    local = str(data.get("ip") or "").strip()
    if not gateway or not local:
        return ""
    dns = str(data.get("dns") or "").strip()
    try:
        mtu = int(data.get("mtu") or 1500)
    except (TypeError, ValueError):
        mtu = 1500
    mac = gateway_mac(gateway)
    return format_fingerprint(oui_from_mac(mac), subnet_of(local), dns, mtu)
