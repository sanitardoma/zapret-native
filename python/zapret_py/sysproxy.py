"""Системный прокси WinINET: снимок, включение SOCKS и откат (порт SystemProxy.cs)."""
from __future__ import annotations

import ctypes

KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
INTERNET_OPTION_SETTINGS_CHANGED = 39
INTERNET_OPTION_REFRESH = 37


def parse_snapshot(snapshot: str) -> dict[str, str]:
    parts = snapshot.split("|")
    while len(parts) < 4:
        parts.append("")
    return {"enable": parts[0], "server": parts[1], "override": parts[2], "auto": parts[3]}


def format_snapshot(enable: int, server: str, override: str, auto: str) -> str:
    return f"{int(enable)}|{server}|{override}|{auto}"


def snapshot() -> str:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY_PATH) as key:
            server = str(winreg.QueryValueEx(key, "ProxyServer")[0] or "")
            override = str(winreg.QueryValueEx(key, "ProxyOverride")[0] or "")
            auto = str(winreg.QueryValueEx(key, "AutoConfigURL")[0] or "")
            try:
                enable = int(winreg.QueryValueEx(key, "ProxyEnable")[0] or 0)
            except (ValueError, OSError):
                enable = 0
            return format_snapshot(enable, server, override, auto)
    except (OSError, ImportError):
        return ""


def _refresh() -> None:
    try:
        ctypes.windll.wininet.InternetSetOptionW(0, INTERNET_OPTION_SETTINGS_CHANGED, 0, 0)
        ctypes.windll.wininet.InternetSetOptionW(0, INTERNET_OPTION_REFRESH, 0, 0)
    except (AttributeError, OSError):
        pass


def apply_socks(host: str, port: int, override: str = "<local>") -> tuple[bool, str]:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, f"socks={host}:{int(port)}")
            winreg.SetValueEx(key, "ProxyOverride", 0, winreg.REG_SZ, override)
            try:
                winreg.DeleteValue(key, "AutoConfigURL")
            except FileNotFoundError:
                pass
        _refresh()
        return True, ""
    except (OSError, ImportError) as error:
        return False, str(error)


def restore(snapshot_text: str) -> tuple[bool, str]:
    if not snapshot_text:
        return False, "нет снимка"
    values = parse_snapshot(snapshot_text)
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, int(values["enable"] or 0))
            winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, values["server"])
            winreg.SetValueEx(key, "ProxyOverride", 0, winreg.REG_SZ, values["override"])
            if values["auto"]:
                winreg.SetValueEx(key, "AutoConfigURL", 0, winreg.REG_SZ, values["auto"])
            else:
                try:
                    winreg.DeleteValue(key, "AutoConfigURL")
                except FileNotFoundError:
                    pass
        _refresh()
        return True, ""
    except (OSError, ImportError) as error:
        return False, str(error)


def status() -> tuple[bool, str]:
    text = snapshot()
    values = parse_snapshot(text)
    enabled = values["enable"] == "1" and "socks=" in values["server"].lower()
    return enabled, values["server"]
