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


def test_manifests_have_real_sha() -> None:
    """Манифесты обновлений должны содержать SHA-256 артефактов, а не старый хеш.

    Раньше version/url обновлялись, а sha256 оставался от прежнего релиза —
    автообновление скачивало файл и падало на проверке «SHA-256 не совпал».
    """
    import json
    import re
    from pathlib import Path as _Path

    root = _Path(__file__).resolve().parents[2]
    for name in ("update-manifest.json", "update-manifest-python.json"):
        data = json.loads((root / name).read_text(encoding="utf-8-sig"))
        assert re.fullmatch(r"[0-9a-f]{64}", str(data.get("sha256") or "")), name
        assert str(data.get("version")) in str(data.get("url")), name
