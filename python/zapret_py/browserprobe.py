"""Проверка «как браузер»: TLS 1.2/1.3 и DoH (как C# BrowserProbe)."""
from __future__ import annotations

import socket
import ssl
import time

_cache: tuple[float, list[dict]] | None = None


def _tls(title: str, version) -> dict:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.minimum_version = version
    context.maximum_version = version
    try:
        with (
            socket.create_connection(("www.google.com", 443), timeout=4) as raw,
            context.wrap_socket(raw, server_hostname="www.google.com"),
        ):
            return {"title": title, "ok": True, "detail": "ок"}
    except Exception as error:  # noqa: BLE001 - проверка не должна падать
        return {"title": title, "ok": False, "detail": str(error)[:60]}


def start(doh_text: str) -> list[dict]:
    global _cache
    rows = [_tls("TLS 1.2", ssl.TLSVersion.TLSv1_2), _tls("TLS 1.3", ssl.TLSVersion.TLSv1_3)]
    doh = "включ" in (doh_text or "").lower()
    rows.append({"title": "DoH", "ok": doh, "detail": "включён" if doh else "выключен"})
    _cache = (time.monotonic(), rows)
    return rows


def cached() -> list[dict]:
    return list(_cache[1]) if _cache else []


def ok() -> bool:
    rows = cached()
    if not rows:
        return False
    for row in rows:
        if not row["ok"] and row["title"].startswith("TLS 1.2"):
            return False
    return True


def summary() -> str:
    rows = cached()
    if not rows:
        return "не проверялся — нажмите «Проверить браузер»"
    return " · ".join(row["title"] + ": " + ("ок" if row["ok"] else row["detail"]) for row in rows)
