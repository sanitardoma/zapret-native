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


def _http2() -> dict:
    """HTTP/2 через WinHTTP — тем же путём, что у браузера (системный прокси/PAC)."""
    try:
        import ctypes
        from ctypes import wintypes

        dll = ctypes.WinDLL("winhttp")
        dll.WinHttpOpen.restype = ctypes.c_void_p
        dll.WinHttpOpen.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.LPCWSTR,
                                    wintypes.LPCWSTR, ctypes.c_int]
        dll.WinHttpConnect.restype = ctypes.c_void_p
        dll.WinHttpConnect.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.WORD, ctypes.c_int]
        dll.WinHttpOpenRequest.restype = ctypes.c_void_p
        dll.WinHttpOpenRequest.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                           wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p,
                                           ctypes.c_int]
        dll.WinHttpSetTimeouts.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                           ctypes.c_int, ctypes.c_int]
        dll.WinHttpSendRequest.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.DWORD,
                                           ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                           ctypes.c_void_p]
        dll.WinHttpReceiveResponse.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        dll.WinHttpQueryHeaders.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.LPCWSTR,
                                            ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD),
                                            ctypes.POINTER(wintypes.DWORD)]
        dll.WinHttpCloseHandle.argtypes = [ctypes.c_void_p]

        session = dll.WinHttpOpen("ZapretPy", 0, None, None, 0)
        if not session:
            return {"title": "HTTP/2", "ok": False, "detail": "WinHTTP недоступен"}
        connect = request = None
        try:
            dll.WinHttpSetTimeouts(session, 4000, 4000, 4000, 4000)
            connect = dll.WinHttpConnect(session, "www.google.com", 443, 0)
            if not connect:
                return {"title": "HTTP/2", "ok": False, "detail": "нет соединения"}
            request = dll.WinHttpOpenRequest(connect, "GET", "/", None, None, None, 0x00800000)
            if not request:
                return {"title": "HTTP/2", "ok": False, "detail": "запрос не создан"}
            if not dll.WinHttpSendRequest(request, None, 0, None, 0, 0, None):
                return {"title": "HTTP/2", "ok": False, "detail": "нет ответа"}
            if not dll.WinHttpReceiveResponse(request, None):
                return {"title": "HTTP/2", "ok": False, "detail": "ответ не получен"}
            size = wintypes.DWORD(64)
            index = wintypes.DWORD(0)
            buffer = ctypes.create_unicode_buffer(64)
            if not dll.WinHttpQueryHeaders(request, 18, None,
                                           ctypes.cast(buffer, ctypes.c_void_p),
                                           ctypes.byref(size), ctypes.byref(index)):
                return {"title": "HTTP/2", "ok": False, "detail": "версия неизвестна"}
            version = buffer.value.strip()
            ok = "2.0" in version
            return {"title": "HTTP/2", "ok": ok, "detail": "ок" if ok else version.replace("HTTP/", "")}
        finally:
            if request:
                dll.WinHttpCloseHandle(request)
            if connect:
                dll.WinHttpCloseHandle(connect)
            dll.WinHttpCloseHandle(session)
    except Exception as error:  # noqa: BLE001 - проверка не должна падать
        return {"title": "HTTP/2", "ok": False, "detail": str(error)[:60]}


def start(doh_text: str) -> list[dict]:
    global _cache
    rows = [_tls("TLS 1.2", ssl.TLSVersion.TLSv1_2), _tls("TLS 1.3", ssl.TLSVersion.TLSv1_3),
                _http2()]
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
