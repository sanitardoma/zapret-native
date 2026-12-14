"""Kill switch: аварийная блокировка трафика, если обход не запустился (как в C#)."""
from __future__ import annotations

import subprocess

BLOCK_RULE = "ZapretKillSwitchBlock"
ALLOW_LAN = "ZapretKillSwitchAllowLan"
ALLOW_LOOP = "ZapretKillSwitchAllowLoop"


def _text(result) -> str:
    """run_hidden возвращает CompletedProcess с байтами: достаём stdout+stderr строкой."""
    if isinstance(result, str):
        return result
    data = (getattr(result, "stdout", b"") or b"") + (getattr(result, "stderr", b"") or b"")
    if isinstance(data, bytes):
        for encoding in ("utf-8", "cp866"):
            try:
                return data.decode(encoding)
            except UnicodeDecodeError:
                continue
        return data.decode("cp866", "replace")
    return str(data)


def _netsh(*args: str) -> str:
    from .winproc import run_hidden

    try:
        return _text(run_hidden(["netsh", "advfirewall", "firewall", *args], timeout=15))
    except (OSError, ValueError, subprocess.SubprocessError):
        # Нет netsh / таймаут: не выдаём текст ошибки за вывод правила
        # (в нём есть имя правила, и active() ложно бы вернул True).
        return ""


def active() -> bool:
    return BLOCK_RULE in _netsh("show", "rule", "name=" + BLOCK_RULE)


def disable() -> tuple[bool, str]:
    for name in (BLOCK_RULE, ALLOW_LAN, ALLOW_LOOP):
        _netsh("delete", "rule", "name=" + name)
    return True, "правила kill switch сняты"


def enable() -> tuple[bool, str]:
    disable()
    _netsh("add", "rule", "name=" + ALLOW_LOOP, "dir=out", "action=allow",
           "remoteip=127.0.0.1,::1", "profile=any", "enable=yes")
    _netsh("add", "rule", "name=" + ALLOW_LAN, "dir=out", "action=allow",
           "remoteip=localsubnet", "profile=any", "enable=yes")
    _netsh("add", "rule", "name=" + BLOCK_RULE, "dir=out", "action=block",
           "profile=any", "enable=yes")
    if active():
        return True, "трафик заблокирован (LAN и loopback разрешены)"
    return False, "не удалось включить: нужны права администратора"


def cleanup() -> None:
    disable()
