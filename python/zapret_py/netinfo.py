"""Отпечаток сети: OUI шлюза, подсеть, DNS и MTU.

Порт NetworkInfo.ComputeFingerprint из native/src/Platform.cs. Отпечаток не зависит
от имени Wi-Fi, поэтому переименование сети или переустановка точки доступа не
сбрасывает запомненный пресет. Формат — как в C#: ``oui|subnet|dns|mtu`` строчными.
"""
from __future__ import annotations

import json
import re
import subprocess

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
    except (OSError, subprocess.SubprocessError):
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
    except (OSError, subprocess.SubprocessError):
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


_DNS_CACHE: tuple[float, list[str]] | None = None
_IPV6_CACHE: tuple[float, list[str]] | None = None


def _powershell_lines(script: str, ttl: float, cache_name: str) -> list[str]:
    import time

    from .winproc import run_hidden

    global _DNS_CACHE, _IPV6_CACHE
    cache = _DNS_CACHE if cache_name == "dns" else _IPV6_CACHE
    now = time.monotonic()
    if cache is not None and now - cache[0] < ttl:
        return cache[1]
    values: list[str] = []
    try:
        result = run_hidden(["powershell", "-NoProfile", "-Command", script], timeout=10)
        data = (getattr(result, "stdout", b"") or b"") + (getattr(result, "stderr", b"") or b"")
        if isinstance(data, bytes):
            for encoding in ("utf-8", "cp866"):
                try:
                    output = data.decode(encoding)
                    break
                except UnicodeDecodeError:
                    continue
            else:
                output = data.decode("cp866", "replace")
        else:
            output = str(data)
        for line in output.splitlines():
            text = line.strip()
            if text and text not in values:
                values.append(text)
    except Exception:  # noqa: BLE001 - диагностика не должна падать из-за PowerShell
        values = []
    if cache_name == "dns":
        _DNS_CACHE = (now, values)
    else:
        _IPV6_CACHE = (now, values)
    return values


def dns_servers(ttl: float = 120.0) -> list[str]:
    """DNS-серверы активных адаптеров (link-local fe80:: не считается утечкой)."""
    values = _powershell_lines(
        "Get-DnsClientServerAddress -AddressFamily IPv4,IPv6 | "
        "Select-Object -ExpandProperty ServerAddresses",
        ttl, "dns")
    return [value for value in values if not value.lower().startswith("fe80")]


def global_ipv6(ttl: float = 120.0) -> list[str]:
    """Глобальные IPv6-адреса: они идут мимо SOCKS-прокси и могут утекать."""
    values = _powershell_lines(
        "Get-NetIPAddress -AddressFamily IPv6 | Select-Object -ExpandProperty IPAddress",
        ttl, "ipv6")
    result = []
    for value in values:
        lower = value.lower()
        if lower.startswith(("fe80", "fc", "fd", "::1")):
            continue
        result.append(value)
    return result


def _private_dns(address: str) -> bool:
    if address.startswith(("10.", "127.", "192.168.")):
        return True
    if address.startswith("172."):
        parts = address.split(".")
        if len(parts) > 1 and parts[1].isdigit() and 16 <= int(parts[1]) <= 31:
            return True
    lower = address.lower()
    return lower.startswith(("fe80", "fc", "fd"))


def dns_verdict(doh_text: str = "") -> str:
    servers = dns_servers()
    if not servers:
        return "DNS-серверы не определены"
    listing = ", ".join(servers)
    if len(listing) > 64:
        listing = listing[:64] + "…"
    if "включ" in doh_text.lower():
        return "DoH включён · " + listing
    if any(_private_dns(server) for server in servers):
        return listing + " — локальный DNS, возможна подмена"
    return listing + " — без DoH провайдер видит запросы"


def ipv6_verdict(vpn_running: bool) -> str:
    addresses = global_ipv6()
    if not addresses:
        return "глобальных IPv6 нет"
    listing = addresses[0]
    if len(addresses) > 1:
        listing += f" (+{len(addresses) - 1})"
    return listing + (" — IPv6 идёт мимо туннеля" if vpn_running else " — IPv6 включён")

_DNS_OK_CACHE: tuple[float, bool, str] | None = None


def system_dns(timeout: float = 3.0) -> tuple[bool, str]:
    """Работает ли системный DNS: без него подбор пресетов бессмыслен (2.0.6.1).

    Резолвер хоста может висеть десятки секунд, а три имени раньше опрашивались
    последовательно. Спрашиваем их параллельно и не ждём дольше ``timeout`` —
    иначе подбор пресетов начинался с многолетней (по ощущениям) паузы.
    """
    global _DNS_OK_CACHE
    import queue
    import socket
    import threading
    import time

    now = time.monotonic()
    if _DNS_OK_CACHE and now - _DNS_OK_CACHE[0] < 30:
        return _DNS_OK_CACHE[1], _DNS_OK_CACHE[2]
    hosts = ("www.google.com", "discord.com", "web.telegram.org")
    answers: queue.Queue[bool] = queue.Queue()

    def resolve(host: str) -> None:
        try:
            socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            answers.put(True)
        except OSError:
            answers.put(False)

    for host in hosts:
        threading.Thread(target=resolve, args=(host,), daemon=True,
                         name="zapret-dns-probe").start()
    resolved = 0
    answered = 0
    deadline = now + max(0.05, float(timeout or 0))
    while answered < len(hosts):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            ok = answers.get(timeout=remaining)
        except queue.Empty:
            break
        answered += 1
        if ok:
            resolved += 1
    if resolved:
        result = (True, f"работает ({resolved} из {len(hosts)})")
    else:
        result = (False, "имена не разрешаются — проверьте DNS/сеть")
    _DNS_OK_CACHE = (now, result[0], result[1])
    return result


def tcp_open(host: str, port: int, timeout: float = 0.4) -> bool:
    """Открыт ли TCP-порт (локальная проверка моста/прокси)."""
    import socket

    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except (OSError, ValueError):
        return False
