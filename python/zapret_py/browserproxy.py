"""Браузерный VPN через PAC: выбранные сайты — SOCKS5 INCY, остальное напрямую (как C#)."""
from __future__ import annotations

import ctypes
import json
import winreg
from pathlib import Path

KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
LIST_NAME = "browser-vpn.txt"
PAC_NAME = "browser.pac"
MODE_OFF = "off"
MODE_SELECTED = "selected"
MODE_ALL = "all"
MODES = [MODE_OFF, MODE_SELECTED, MODE_ALL]
TITLES = ["Выключен", "Только выбранные сайты", "Весь браузер"]


def list_path(data_dir) -> Path:
    return Path(data_dir) / LIST_NAME


def pac_path(data_dir) -> Path:
    return Path(data_dir) / PAC_NAME


def ensure_list(data_dir) -> Path:
    path = list_path(data_dir)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "# Сайты, которые идут через INCY (по одному в строке).\n"
            "# Пример:\nyoutube.com\ndiscord.com\n", encoding="utf-8")
    return path


def read_domains(data_dir) -> list[str]:
    path = list_path(data_dir)
    if not path.exists():
        return []
    result: list[str] = []
    try:
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip().lstrip(".")
            if not line or line.startswith(("#", "//")):
                continue
            if " " in line or "/" in line:
                continue
            if line not in result:
                result.append(line)
    except OSError:
        return []
    return result


def build_pac(domains: list[str], all_traffic: bool, port: int) -> str:
    lines = ["// Zapret: браузерный VPN через INCY (SOCKS5).",
             "function FindProxyForURL(url, host) {",
             f'  var proxy = "SOCKS5 127.0.0.1:{port}; DIRECT";']
    if all_traffic:
        lines.append("  return proxy;")
    else:
        lines.append("  var list = [")
        for index, domain in enumerate(domains):
            suffix = "," if index < len(domains) - 1 else ""
            lines.append('    "' + domain.replace('"', "") + '"' + suffix)
        lines.append("  ];")
        lines.append("  for (var i = 0; i < list.length; i++) {")
        lines.append('    if (host === list[i] || dnsDomainIs(host, "." + list[i])) return proxy;')
        lines.append("  }")
        lines.append('  return "DIRECT";')
    lines.append("}")
    return "\n".join(lines) + "\n"


def snapshot() -> str:
    values = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY_PATH, 0, winreg.KEY_READ) as key:
            for name in ("ProxyEnable", "ProxyServer", "ProxyOverride", "AutoConfigURL"):
                try:
                    values[name] = winreg.QueryValueEx(key, name)[0]
                except OSError:
                    values[name] = ""
    except OSError:
        return ""
    return json.dumps(values, ensure_ascii=False)


def _write(auto_url: str) -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
        if auto_url:
            winreg.SetValueEx(key, "AutoConfigURL", 0, winreg.REG_SZ, auto_url)
            winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 0)
        else:
            try:
                winreg.DeleteValue(key, "AutoConfigURL")
            except OSError:
                pass
    try:
        wininet = ctypes.windll.wininet
        wininet.InternetSetOptionW(0, 39, 0, 0)
        wininet.InternetSetOptionW(0, 37, 0, 0)
    except Exception:  # noqa: BLE001,S110 - обновление прокси не критично
        pass


def disable(backup: str) -> str:
    """Вернуть настройки прокси из снимка."""
    if not backup:
        return "браузерный VPN выключен"
    try:
        values = json.loads(backup)
    except ValueError:
        return "браузерный VPN: битый снимок настроек"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            enable = int(values.get("ProxyEnable") or 0)
            winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, enable)
            for name in ("ProxyServer", "ProxyOverride", "AutoConfigURL"):
                value = values.get(name) or ""
                if value:
                    winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
                else:
                    try:
                        winreg.DeleteValue(key, name)
                    except OSError:
                        pass
    except OSError as error:
        return "браузерный VPN: " + str(error)
    try:
        ctypes.windll.wininet.InternetSetOptionW(0, 39, 0, 0)
    except Exception:  # noqa: BLE001,S110 - обновление прокси не критично
        pass
    return "браузерный VPN выключен"


def apply(mode: str, data_dir, port: int, backup: str) -> tuple[str, str]:
    """Включить PAC; вернуть (снимок настроек, сообщение)."""
    if mode == MODE_OFF:
        return "", disable(backup)
    path = pac_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    domains = read_domains(data_dir)
    path.write_text(build_pac(domains, mode == MODE_ALL, port), encoding="utf-8")
    if not backup:
        backup = snapshot()
    try:
        _write(path.as_uri())
    except OSError as error:
        return backup, "PAC не применён: " + str(error)
    if mode == MODE_ALL:
        return backup, f"весь браузер идёт через INCY (SOCKS 127.0.0.1:{port})"
    return backup, f"через INCY идут {len(domains)} домен(ов) из {LIST_NAME}"
