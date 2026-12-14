"""Универсальный слой VPN: любой локальный SOCKS5/HTTP-прокси.

Раньше VPN был жёстко привязан к INCY: `config.incy_exe`, `incy_port`, кнопки
«Открыть INCY». Теперь провайдер выбирается: встроенный Xray, INCY, любой
сторонний клиент (v2rayN, NekoRay/NekoBox, Clash/Mihomo, sing-box, Hiddify,
Shadowsocks, Outline…) или «авто» — тогда программа сама находит работающий
локальный прокси, проверяет его рукопожатием SOCKS5/HTTP и показывает, кто это.

Модуль не управляет чужими клиентами: он только обнаруживает прокси и отдаёт
его адрес остальным частям программы (системный прокси, PAC, TUN, Telegram).
"""
from __future__ import annotations

import ctypes
import socket
import struct
import time
from ctypes import wintypes

from . import winproc

DEFAULT_HOST = "127.0.0.1"

#: Режимы: что именно использовать как VPN.
MODES = [
    ("auto", "Авто"),
    ("xray", "Xray"),
    ("incy", "INCY"),
    ("custom", "Другой клиент"),
]

#: Тип локального прокси.
KINDS = [("socks5", "SOCKS5"), ("http", "HTTP")]

#: Известные клиенты: имя exe → как показывать.
KNOWN_CLIENTS = {
    "incy.exe": "INCY",
    "xray.exe": "Xray",
    "v2rayn.exe": "v2rayN",
    "v2ray.exe": "v2ray",
    "nekoray.exe": "NekoRay",
    "nekobox.exe": "NekoBox",
    "clash.exe": "Clash",
    "clash-verge.exe": "Clash Verge",
    "clash-verge-service.exe": "Clash Verge",
    "mihomo.exe": "Mihomo",
    "sing-box.exe": "sing-box",
    "hiddify.exe": "Hiddify",
    "hiddify-cli.exe": "Hiddify",
    "shadowsocks.exe": "Shadowsocks",
    "ss-local.exe": "Shadowsocks",
    "outline.exe": "Outline",
    "naive.exe": "NaiveProxy",
    "trojan.exe": "Trojan",
    "warp.exe": "WARP",
    "wireguard.exe": "WireGuard",
    "openvpn.exe": "OpenVPN",
}

#: Порты, на которых обычно слушают локальные прокси.
COMMON_PORTS = (1080, 1081, 1086, 1087, 10808, 10809, 10810, 10818, 2080, 2081,
                7890, 7891, 7897, 8889, 9050, 9150, 20170, 20171)

#: Клиенты, которые поднимают системный VPN, а не локальный прокси.
SYSTEM_CLIENTS = {"wireguard.exe": "WireGuard", "openvpn.exe": "OpenVPN",
                  "warp.exe": "WARP"}

AF_INET = 2
TCP_TABLE_OWNER_PID_LISTENER = 3
TCP_TABLE_OWNER_PID_ALL = 5
MIB_TCP_STATE_LISTEN = 2
MIB_TCP_STATE_ESTAB = 5


class _MIB_TCPROW_OWNER_PID(ctypes.Structure):
    _fields_ = [("dwState", wintypes.DWORD), ("dwLocalAddr", wintypes.DWORD),
                ("dwLocalPort", wintypes.DWORD), ("dwRemoteAddr", wintypes.DWORD),
                ("dwRemotePort", wintypes.DWORD), ("dwOwningPid", wintypes.DWORD)]


def _tcp_rows(table_class: int) -> list:
    """Строки GetExtendedTcpTable (IPv4, владелец PID); [] если WinAPI недоступен."""
    try:
        iphlpapi = ctypes.windll.iphlpapi
        size = wintypes.DWORD(0)
        iphlpapi.GetExtendedTcpTable(None, ctypes.byref(size), False, AF_INET,
                                     table_class, 0)
        if size.value <= 0:
            return []
        buffer = ctypes.create_string_buffer(size.value)
        code = iphlpapi.GetExtendedTcpTable(buffer, ctypes.byref(size), False,
                                            AF_INET, table_class, 0)
        if code != 0:
            return []
        count = ctypes.cast(buffer, ctypes.POINTER(wintypes.DWORD))[0]
        table = ctypes.cast(ctypes.addressof(buffer) + ctypes.sizeof(wintypes.DWORD),
                            ctypes.POINTER(_MIB_TCPROW_OWNER_PID))
        return [table[index] for index in range(int(count))]
    except (OSError, AttributeError, ValueError):
        return []


def _listening_ports() -> dict[int, int]:
    """Порт → PID для TCP-слушателей (IPv4). Пусто, если WinAPI недоступен."""
    ports: dict[int, int] = {}
    for row in _tcp_rows(TCP_TABLE_OWNER_PID_LISTENER):
        try:
            if int(row.dwState) != MIB_TCP_STATE_LISTEN:
                continue
            # dwLocalPort — порт в сетевом порядке в младших 16 битах DWORD.
            # Раньше байты переставлялись дважды, и все порты читались
            # перевёрнутыми (56892 → 15582), поэтому автоопределение VPN
            # не находило ни одного реального прокси.
            port = socket.ntohs(int(row.dwLocalPort) & 0xFFFF)
            if port:
                ports[port] = int(row.dwOwningPid)
        except (ValueError, OSError):
            continue
    return ports


def remote_endpoints(pids, include_loopback: bool = False) -> list[str]:
    """Удалённые IPv4-адреса ESTABLISHED-соединений процессов (анти-петля TUN)."""
    wanted = {int(pid) for pid in (pids or []) if int(pid or 0) > 0}
    if not wanted:
        return []
    result: list[str] = []
    for row in _tcp_rows(TCP_TABLE_OWNER_PID_ALL):
        try:
            if int(row.dwState) != MIB_TCP_STATE_ESTAB:
                continue
            if int(row.dwOwningPid) not in wanted:
                continue
            raw = struct.pack("<I", int(row.dwRemoteAddr) & 0xFFFFFFFF)
            ip = socket.inet_ntoa(raw)
            if not include_loopback and (ip.startswith("127.") or ip == "0.0.0.0"):
                continue
            if ip == "0.0.0.0" or ip.startswith(("169.254.", "224.")):
                continue
            if ip not in result:
                result.append(ip)
        except (ValueError, OSError, struct.error):
            continue
    return result


def probe_socks(host: str, port: int, timeout: float = 0.3) -> bool:
    """SOCKS5-рукопожатие: приветствие без пароля и ответ 0x00."""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout) as peer:
            peer.sendall(b"\x05\x01\x00")
            answer = peer.recv(2)
        return len(answer) == 2 and answer[0] == 0x05 and answer[1] == 0x00
    except OSError:
        return False


def probe_http(host: str, port: int, timeout: float = 0.3) -> bool:
    """HTTP-прокси: CONNECT на локальный адрес, любой HTTP-ответ считается."""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout) as peer:
            peer.sendall(b"CONNECT 127.0.0.1:1 HTTP/1.1\r\nHost: 127.0.0.1:1\r\n\r\n")
            answer = peer.recv(16)
        return answer.startswith(b"HTTP/")
    except OSError:
        return False


def probe(host: str, port: int, timeout: float = 0.3) -> tuple[str, float]:
    """Определить тип прокси: ("socks5"|"http"|"", миллисекунды)."""
    start = time.perf_counter()
    if probe_socks(host, port, timeout):
        return "socks5", (time.perf_counter() - start) * 1000
    if probe_http(host, port, timeout):
        return "http", (time.perf_counter() - start) * 1000
    return "", (time.perf_counter() - start) * 1000


def _process_name(pid: int) -> str:
    try:
        path = winproc.process_path(pid)
    except Exception:  # noqa: BLE001 - чужой процесс может быть недоступен
        return ""
    return path.rsplit("\\", 1)[-1].lower() if path else ""


def detect(extra_ports: list[int] | None = None,
           timeout: float = 0.3) -> list[dict]:
    """Найти работающие локальные прокси: известные клиенты и частые порты.

    Возвращает список кандидатов, отсортированный по «узнаваемости»:
    ``{name, exe, pid, port, host, kind, latency_ms, source}``.
    """
    ports = _listening_ports()
    wanted = set(COMMON_PORTS) | set(extra_ports or [])
    seen: set[int] = set()
    candidates: list[dict] = []
    known_pids: dict[int, str] = {}
    for pid in set(ports.values()):
        name = _process_name(pid)
        if name:
            known_pids[pid] = name
    for port, pid in sorted(ports.items()):
        name = known_pids.get(pid, "")
        recognised = name in KNOWN_CLIENTS
        if not recognised and port not in wanted:
            continue
        if port in seen:
            continue
        marker = "known" if recognised else "common"
        kind, latency = probe(DEFAULT_HOST, port, timeout)
        if not kind:
            continue
        seen.add(port)
        candidates.append({
            "name": KNOWN_CLIENTS.get(name) or (name or f"порт {port}"),
            "exe": name,
            "pid": pid,
            "port": port,
            "host": DEFAULT_HOST,
            "kind": kind,
            "latency_ms": round(latency, 1),
            "source": marker,
        })
    # Порты, заданные явно, проверяем даже если их нет в таблице слушателей
    # (клиент мог слушать только IPv6 или таблица недоступна).
    for port in (extra_ports or []):
        if port in seen or not port:
            continue
        kind, latency = probe(DEFAULT_HOST, port, timeout)
        if not kind:
            continue
        seen.add(port)
        candidates.append({
            "name": f"порт {port}", "exe": "", "pid": 0, "port": port,
            "host": DEFAULT_HOST, "kind": kind,
            "latency_ms": round(latency, 1), "source": "common",
        })
    candidates.sort(key=lambda item: (item["source"] != "known",
                                      -int(item["kind"] == "socks5"),
                                      item["port"]))
    return candidates


def system_client() -> str:
    """Работает ли системный VPN-клиент (WireGuard/OpenVPN/WARP)."""
    try:
        names = winproc.all_process_names()
    except Exception:  # noqa: BLE001
        return ""
    for exe, title in SYSTEM_CLIENTS.items():
        if exe in names:
            return title
    return ""


def _from_config(config) -> dict:
    host = str(getattr(config, "vpn_host", DEFAULT_HOST) or DEFAULT_HOST)
    port = int(getattr(config, "vpn_port", 0) or 0)
    kind = str(getattr(config, "vpn_kind", "socks5") or "socks5")
    return {"host": host, "port": port, "kind": kind}


def _info(provider: str, host: str, port: int, kind: str, *, running: bool,
          source: str, note: str = "", latency: float = 0.0,
          exe: str = "", pid: int = 0) -> dict:
    return {
        "mode": provider,
        "provider": provider,
        "host": host,
        "port": int(port or 0),
        "kind": kind,
        "running": bool(running),
        "reachable": bool(running),
        "source": source,
        "note": note,
        "latency_ms": latency,
        "exe": exe,
        "pid": int(pid or 0),
    }


def resolve(config, *, xray=None, incy=None, detect_cache: list[dict] | None = None,
            timeout: float = 0.3) -> dict:
    """Каким прокси пользоваться прямо сейчас.

    Режим ``auto``: сначала наш Xray, потом INCY, потом найденный сторонний
    клиент, затем заданный вручную адрес, затем системный VPN (без прокси).
    """
    mode = str(getattr(config, "vpn_provider", "auto") or "auto").lower()
    if mode not in {item[0] for item in MODES}:
        mode = "auto"
    if mode == "xray":
        if xray is not None and getattr(xray, "running", False):
            return _info("Xray", "127.0.0.1",
                         int(getattr(config, "xray_port", 10818) or 10818),
                         "socks5", running=True, source="xray")
        return _info("Xray", "127.0.0.1",
                     int(getattr(config, "xray_port", 10818) or 10818), "socks5",
                     running=False, source="xray", note="Xray не запущен")
    if mode == "incy":
        port = int(getattr(config, "incy_port", 10808) or 10808)
        if incy is not None and getattr(incy, "running", False):
            return _info("INCY", "127.0.0.1", port, "socks5", running=True,
                         source="incy", exe=str(getattr(config, "incy_exe", "")))
        return _info("INCY", "127.0.0.1", port, "socks5", running=False,
                     source="incy", note="INCY не запущен")
    if mode == "custom":
        target = _from_config(config)
        if not target["port"]:
            return _info("Другой клиент", target["host"], 0, target["kind"],
                         running=False, source="configured",
                         note="укажите порт клиента или нажмите «Определить»")
        kind, latency = probe(target["host"], target["port"], timeout)
        exe = str(getattr(config, "vpn_exe", "") or "")
        return _info("Другой клиент", target["host"], target["port"],
                     kind or target["kind"], running=bool(kind), source="configured",
                     note="" if kind else "порт не отвечает как прокси",
                     latency=latency, exe=exe)
    # auto
    if xray is not None and getattr(xray, "running", False):
        return _info("Xray", "127.0.0.1",
                     int(getattr(config, "xray_port", 10818) or 10818),
                     "socks5", running=True, source="xray")
    if incy is not None and getattr(incy, "running", False):
        return _info("INCY", "127.0.0.1",
                     int(getattr(config, "incy_port", 10808) or 10808),
                     "socks5", running=True, source="incy",
                     exe=str(getattr(config, "incy_exe", "")))
    target = _from_config(config)
    candidates = detect_cache
    if candidates is None:
        candidates = detect(extra_ports=[target["port"]] if target["port"] else [])
    if target["port"]:
        for item in candidates:
            if item["port"] == target["port"]:
                return _info(item["name"], item["host"], item["port"], item["kind"],
                             running=True, source="detected",
                             note="найден локальный прокси", latency=item["latency_ms"],
                             exe=item["exe"], pid=item["pid"])
        kind, latency = probe(target["host"], target["port"], timeout)
        if kind:
            return _info("Другой клиент", target["host"], target["port"], kind,
                         running=True, source="configured",
                         latency=latency, exe=str(getattr(config, "vpn_exe", "") or ""))
    if candidates:
        best = candidates[0]
        return _info(best["name"], best["host"], best["port"], best["kind"],
                     running=True, source="detected",
                     note="найден локальный прокси", latency=best["latency_ms"],
                     exe=best["exe"], pid=best["pid"])
    system = system_client()
    if system:
        return _info(system, "", 0, "", running=True, source="system",
                     note="системный VPN: локального прокси нет — "
                          "обход и Telegram продолжат работать напрямую")
    return _info("", "", 0, "", running=False, source="none",
                 note="VPN не найден: запустите клиент или укажите порт")


def client_exe_for(config) -> str:
    """Exe стороннего клиента: явный путь или найденный по имени процесса."""
    value = str(getattr(config, "vpn_exe", "") or "")
    if value:
        return value
    return ""
