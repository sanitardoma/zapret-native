"""TUN: tun2socks + wintun → SOCKS5 локального Xray.

Схема: виртуальный адаптер ``ZapretTun`` → tun2socks → SOCKS5 Xray
(``127.0.0.1:<xray_port>``) → сервер. Маршрут по умолчанию ведёт в туннель,
а адрес VPN-сервера получает /32-маршрут мимо туннеля (анти-петля).

Требует прав администратора и конфликтует с обходом DPI (WinDivert против
wintun), поэтому вызывающий обязан остановить обход до старта.
"""
from __future__ import annotations

import ctypes
import json
import socket
import subprocess
import time
from pathlib import Path
from typing import Any

from . import winproc

ADAPTER = "ZapretTun"
ADDRESS = "192.168.123.1"
MASK = "255.255.255.0"
DNS = "8.8.8.8"
METRIC = 1
DEFAULT_PREFIX = "0.0.0.0/0"
ADAPTER_WAIT = 12.0
STOP_WAIT = 6.0

NETSH = "netsh"
POWERSHELL = "powershell"


# ---------------------------------------------------------------- пути
def engine(root: Path) -> tuple[Path, Path]:
    """Пути к tun2socks.exe и wintun.dll (могут отсутствовать)."""
    folder = Path(root) / "tun"
    return folder / "tun2socks.exe", folder / "wintun.dll"


def state_path(root: Path) -> Path:
    return Path(root) / "tun-state.json"


def log_path(root: Path) -> Path:
    return Path(root) / "tun2socks.log"


def _load_state(root: Path) -> dict:
    try:
        data = json.loads(state_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_state(root: Path, state: dict) -> None:
    path = state_path(root)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2),
                             encoding="utf-8")
        temporary.replace(path)
    except OSError:
        pass


# ---------------------------------------------------------------- запуск команд
def _run(arguments: list[str], timeout: int = 20) -> tuple[int, str]:
    """Скрытый вызов консольной утилиты: код возврата и объединённый вывод."""
    try:
        completed = winproc.run_hidden(arguments, timeout=timeout)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        return 1, str(error)
    output = (completed.stdout or b"") + (completed.stderr or b"")
    return int(completed.returncode or 0), output.decode("utf-8", "replace")


def _netsh(*arguments: str, timeout: int = 20) -> tuple[int, str]:
    return _run([NETSH, *arguments], timeout=timeout)


def _powershell(script: str, timeout: int = 20) -> tuple[int, str]:
    return _run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                 "Bypass", "-Command", script], timeout=timeout)


def _alive(pid: int) -> bool:
    if not pid:
        return False
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x00100000, False, int(pid))  # SYNCHRONIZE
        if not handle:
            return False
        try:
            return kernel32.WaitForSingleObject(handle, 0) == 0x00000102  # WAIT_TIMEOUT
        finally:
            kernel32.CloseHandle(handle)
    except OSError:
        return False


def _adapter_exists() -> bool:
    code, _out = _netsh("interface", "ipv4", "show", "addresses", f"name={ADAPTER}")
    return code == 0


def _route_exists(prefix: str = DEFAULT_PREFIX) -> bool:
    code, _out = _powershell(
        f"(Get-NetRoute -InterfaceAlias '{ADAPTER}' -DestinationPrefix "
        f"'{prefix}' -ErrorAction SilentlyContinue | Measure-Object).Count")
    return code == 0 and _out.strip().isdigit() and int(_out.strip()) > 0


def physical_gateway() -> dict:
    """Алиас физического интерфейса и его шлюз по умолчанию."""
    script = ("Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction "
              "SilentlyContinue | Where-Object { $_.InterfaceAlias -ne "
              "'" + ADAPTER + "' } | Sort-Object RouteMetric | Select-Object -First 1 | "
              "ForEach-Object { $_.InterfaceAlias + '|' + $_.NextHop }")
    code, out = _powershell(script)
    if code == 0:
        line = next((item.strip() for item in out.splitlines() if "|" in item), "")
        if line:
            alias, gateway = line.split("|", 1)
            return {"alias": alias.strip(), "gateway": gateway.strip()}
    return {"alias": "", "gateway": ""}


def resolve_host(host: str) -> list[str]:
    """IPv4-адреса хоста (для анти-петли), пусто при ошибке."""
    if not host:
        return []
    ips: list[str] = []
    try:
        for item in socket.getaddrinfo(host, None, socket.AF_INET):
            ip = str(item[4][0])
            if ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return ips


# ---------------------------------------------------------------- состояние
def available(root: Path) -> dict:
    exe, dll = engine(root)
    if not exe.is_file():
        return {"ok": False, "reason": "не найден tun2socks.exe"}
    if not dll.is_file():
        return {"ok": False, "reason": "не найден wintun.dll"}
    return {"ok": True, "reason": ""}


def status(root: Path) -> dict:
    state = _load_state(root)
    pid = int(state.get("pid") or 0)
    running = _alive(pid)
    adapter = _adapter_exists()
    enabled = bool(state.get("enabled")) and (running or adapter)
    reason = ""
    if not available(root)["ok"]:
        reason = available(root)["reason"]
    elif state.get("error"):
        reason = str(state.get("error"))
    return {
        "available": available(root)["ok"],
        "enabled": enabled,
        "running": running,
        "adapter": adapter,
        "route": _route_exists() if adapter else False,
        "address": str(state.get("address") or ADDRESS),
        "server": str(state.get("server") or ""),
        "started_at": float(state.get("started_at") or 0),
        "reason": reason,
    }


# ---------------------------------------------------------------- старт
def _add_route(prefix: str, alias: str, gateway: str) -> tuple[bool, str]:
    code, out = _netsh("interface", "ipv4", "add", "route", prefix, alias, gateway,
                       f"metric={METRIC}")
    return code == 0, out.strip()


def _delete_route(prefix: str, alias: str, gateway: str) -> None:
    _netsh("interface", "ipv4", "delete", "route", prefix, alias, gateway)


def _wait_adapter(timeout: float = ADAPTER_WAIT) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _adapter_exists():
            return True
        time.sleep(0.4)
    return False


def _cleanup(root: Path, state: dict) -> None:
    """Снимает всё, что поднял start(): маршруты, DNS, процесс, адаптер."""
    pid = int(state.get("pid") or 0)
    if pid:
        winproc.terminate(pid, expected_names=("tun2socks.exe",))
        deadline = time.monotonic() + STOP_WAIT
        while time.monotonic() < deadline and _alive(pid):
            time.sleep(0.3)
    alias = str(state.get("adapter") or ADAPTER)
    _delete_route(DEFAULT_PREFIX, alias, ADDRESS)
    for item in state.get("anti_loop") or []:
        prefix = str(item.get("prefix") or "")
        gateway = str(item.get("gateway") or "")
        physical = str(item.get("alias") or "")
        if prefix and gateway and physical:
            _delete_route(prefix, physical, gateway)
    if state.get("dns_changed"):
        _netsh("interface", "ipv4", "set", "dnsservers", f"name={alias}",
               "source=dhcp")
    if _adapter_exists():
        _powershell(f"Get-NetAdapter -Name '{alias}' -ErrorAction SilentlyContinue | "
                    "Remove-NetAdapter -Confirm:$false")


def start(root: Path, *, socks_port: int, server_host: str = "",
          elevated: bool = False, journal=None) -> dict:
    """Поднимает TUN. Возвращает ``{ok, message, status}``; при ошибке — откат."""
    log = journal.info if journal is not None else (lambda _text: None)
    warn = journal.warn if journal is not None else (lambda _text: None)
    check = available(root)
    if not check["ok"]:
        return {"ok": False, "message": "TUN недоступен: " + check["reason"]}
    if not elevated:
        return {"ok": False, "message": "TUN требует прав администратора"}
    if bool(_load_state(root).get("enabled")) and status(root)["running"]:
        return {"ok": True, "message": "уже включён", "status": status(root)}
    raw_hosts = [part.strip() for part in str(server_host or "").replace(";", ",").split(",")
                 if part.strip()]
    if not raw_hosts:
        return {
            "ok": False,
            "message": (
                "TUN не включён: неизвестен адрес VPN-сервера. Без anti-loop /32 "
                "трафик VPN-клиента ушёл бы в собственный туннель. Используйте Xray "
                "(адрес берётся из выбранного сервера) или подключите VPN через Xray."
            ),
        }
    exe, _dll = engine(root)
    gateway = physical_gateway()
    if not gateway["alias"] or not gateway["gateway"]:
        return {"ok": False, "message": "не удалось определить шлюз по умолчанию"}

    # Старые хвосты (адаптер после падения) убираем до старта.
    if _adapter_exists():
        _cleanup(root, _load_state(root))

    # Адрес VPN-сервера резолвим ДО смены DNS и default-route: после неё
    # запрос уже ушёл бы в туннель, которому нужен тот же адрес.
    resolved_hosts: list[str] = []
    for host in raw_hosts[:4]:
        for ip in resolve_host(host):
            if ip not in resolved_hosts:
                resolved_hosts.append(ip)
    resolved_hosts = resolved_hosts[:8]
    if not resolved_hosts:
        return {
            "ok": False,
            "message": f"не удалось разрешить VPN-сервер {server_host} — TUN не включён",
        }

    Path(root).mkdir(parents=True, exist_ok=True)
    try:
        with open(log_path(root), "a", encoding="utf-8", newline="") as handle:
            process = winproc.popen_hidden(
                [str(exe), "-device", f"tun://{ADAPTER}", "-proxy",
                 f"socks5://127.0.0.1:{int(socks_port)}", "-loglevel", "warning"],
                cwd=str(exe.parent),
                stdout=handle,
                stderr=winproc.subprocess.STDOUT,
            )
    except OSError as error:
        return {"ok": False, "message": f"tun2socks не запустился: {error}"}

    state: dict[str, Any] = {
        "enabled": True, "pid": int(getattr(process, "pid", 0)),
        "adapter": ADAPTER, "address": ADDRESS, "server": server_host,
        "gateway": gateway, "anti_loop": [], "started_at": time.time(),
        "error": "",
    }
    _save_state(root, state)

    failure = ""
    if not _wait_adapter():
        failure = "адаптер TUN не появился"
    if not failure:
        code, out = _netsh("interface", "ipv4", "set", "address", f"name={ADAPTER}",
                           "source=static", f"addr={ADDRESS}", f"mask={MASK}")
        if code != 0:
            failure = "не задать адрес адаптера: " + out.strip()
    if not failure:
        _netsh("interface", "ipv4", "set", "dnsservers", f"name={ADAPTER}", "static",
               f"address={DNS}", "register=none", "validate=no")
        state["dns_changed"] = True
    if not failure:
        # Anti-loop /32 добавляем ДО default-route: иначе трафик до сервера
        # VPN на мгновение ушёл бы в собственный туннель.
        for ip in resolved_hosts:
            prefix = f"{ip}/32"
            ok, _out = _add_route(prefix, gateway["alias"], gateway["gateway"])
            if ok:
                state["anti_loop"].append({"prefix": prefix,
                                           "alias": gateway["alias"],
                                           "gateway": gateway["gateway"]})
        if resolved_hosts and not state["anti_loop"]:
            failure = "не удалось добавить anti-loop маршрут для VPN-сервера"
    if not failure:
        ok, out = _add_route(DEFAULT_PREFIX, ADAPTER, ADDRESS)
        if not ok:
            failure = "не добавить маршрут по умолчанию: " + out
    if not failure:
        _save_state(root, state)
    if handle is not None:
        handle.close()
    if failure:
        state["error"] = failure
        _cleanup(root, state)
        _save_state(root, {"enabled": False, "error": failure})
        warn("TUN: " + failure)
        return {"ok": False, "message": failure}
    log(f"TUN включён: {ADAPTER} → SOCKS5 127.0.0.1:{socks_port}")
    return {"ok": True, "message": "", "status": status(root)}


def stop(root: Path, journal=None) -> dict:
    """Выключает TUN и подчищает маршруты, DNS и адаптер."""
    log = journal.info if journal is not None else (lambda _text: None)
    state = _load_state(root)
    if not state.get("enabled") and not _adapter_exists():
        return {"ok": True, "message": "выключен", "status": status(root)}
    _cleanup(root, state)
    _save_state(root, {"enabled": False})
    log("TUN выключен")
    return {"ok": True, "message": "", "status": status(root)}


def toggle(root: Path, *, socks_port: int, server_host: str = "",
           elevated: bool = False, journal=None) -> dict:
    if status(root)["enabled"]:
        return stop(root, journal=journal)
    return start(root, socks_port=socks_port, server_host=server_host,
                 elevated=elevated, journal=journal)
