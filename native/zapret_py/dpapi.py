"""DPAPI: шифрование секретов текущим пользователем (порт Secrets.cs)."""
from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wintypes


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _blob(data: bytes) -> _DataBlob:
    buffer = ctypes.create_string_buffer(data, len(data))
    return _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))


def protect(text: str, entropy: str = "ZapretPy") -> str:
    """Зашифровать строку; возвращает base64 или "" при ошибке."""
    if not text:
        return ""
    try:
        input_blob = _blob(text.encode("utf-8"))
        entropy_blob = _blob(entropy.encode("utf-8"))
        output_blob = _DataBlob()
        if not ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(input_blob), None, ctypes.byref(entropy_blob), None, None, 0, ctypes.byref(output_blob)
        ):
            return ""
        try:
            raw = ctypes.string_at(output_blob.pbData, output_blob.cbData)
            return base64.b64encode(raw).decode("ascii")
        finally:
            ctypes.windll.kernel32.LocalFree(output_blob.pbData)
    except (OSError, AttributeError):
        return ""


def unprotect(encoded: str, entropy: str = "ZapretPy") -> str:
    if not encoded:
        return ""
    try:
        raw = base64.b64decode(encoded)
        input_blob = _blob(raw)
        entropy_blob = _blob(entropy.encode("utf-8"))
        output_blob = _DataBlob()
        if not ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(input_blob), None, ctypes.byref(entropy_blob), None, None, 0, ctypes.byref(output_blob)
        ):
            return ""
        try:
            return ctypes.string_at(output_blob.pbData, output_blob.cbData).decode("utf-8", errors="replace")
        finally:
            ctypes.windll.kernel32.LocalFree(output_blob.pbData)
    except (OSError, AttributeError, ValueError):
        return ""
