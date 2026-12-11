"""Тесты авто-обновления Python-сборки: манифест, сравнение версий."""
from __future__ import annotations

import io
import json

from zapret_py import updateguard
from zapret_py.config import Config


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _manifest(version: str, url: str = "https://example/ZapretPython.exe") -> bytes:
    return json.dumps({"version": version, "url": url, "sha256": "abc", "notes": "n"}).encode()


def test_default_manifest_url() -> None:
    assert "update-manifest-python.json" in Config().update_manifest_url


def test_check_returns_newer(monkeypatch) -> None:
    monkeypatch.setattr(updateguard.urllib.request, "urlopen",
                        lambda request, timeout=0: _Response(_manifest("99.0.0")))
    info = updateguard.check("https://manifest", "4.0.0")
    assert info.latest == "99.0.0"
    assert info.url.endswith("ZapretPython.exe")
    assert info.available is True


def test_check_same_version(monkeypatch) -> None:
    monkeypatch.setattr(updateguard.urllib.request, "urlopen",
                        lambda request, timeout=0: _Response(_manifest("4.0.0")))
    info = updateguard.check("https://manifest", "4.0.0")
    assert info.available is False
    assert info.error == "обновлений нет"


def test_check_bad_manifest(monkeypatch) -> None:
    monkeypatch.setattr(updateguard.urllib.request, "urlopen",
                        lambda request, timeout=0: _Response(b"not json"))
    info = updateguard.check("https://manifest", "4.0.0")
    assert info.available is False
    assert info.error

def test_update_command_no_updates_is_success(monkeypatch) -> None:
    import types

    from zapret_py import cli

    class _Info:
        error = "обновлений нет"

    monkeypatch.setattr(cli, "_build", lambda args: (None, Config(), None, None))
    monkeypatch.setattr("zapret_py.updateguard.check", lambda url, version: _Info())
    assert cli.command_update(types.SimpleNamespace(url="")) == 0