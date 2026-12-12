"""Тесты менеджера компонентов: статус, кэш обновлений, установка."""
from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

from zapret_py import components

TAGS = {
    "Flowseal/zapret-discord-youtube": "v1.9.7",
    "XTLS/Xray-core": "v25.3.6",
    "Flowseal/tg-ws-proxy": "v1.2.22",
    "xjasonlyu/tun2socks": "v2.7.0",
}


def _api(url: str, timeout: float = 25.0) -> dict:
    for repo, tag in TAGS.items():
        if repo in url:
            return {"tag_name": tag}
    raise LookupError(url)


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        for name, payload in files.items():
            bundle.writestr(name, payload)
    return buffer.getvalue()


def _fake_download(monkeypatch, payload: bytes) -> None:
    def download(url: str, target, progress=None) -> Path:
        path = Path(target)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        return path

    monkeypatch.setattr(components, "_download", download)


# ---- статус ----------------------------------------------------------------


def test_status_without_files(tmp_path) -> None:
    items = components.status(tmp_path)
    assert [item["id"] for item in items] == list(components.COMPONENT_IDS)
    for item in items:
        assert set(item) == {
            "id", "title", "installed", "version", "latest",
            "update_available", "note",
        }
        assert item["installed"] is False
        assert item["latest"] == ""
        assert item["update_available"] is False
        assert item["title"]


def test_status_reads_cache_and_config(tmp_path) -> None:
    directory = tmp_path / "zapret"
    directory.mkdir()
    (directory / "winws2.exe").write_bytes(b"MZ")
    (directory / "general.bat").write_text("@echo off", encoding="utf-8")
    (directory / "general (ALT).bat").write_text("@echo off", encoding="utf-8")
    (tmp_path / "components.json").write_text(
        json.dumps({"checked": time.time(), "latest": {"zapret": "v2.0.0"}}),
        encoding="utf-8",
    )
    cfg = SimpleNamespace(zapret_dir=str(directory), zapret_version="v1.9.7",
                          xray_exe="", tg_exe="", tg_version="")
    items = {item["id"]: item for item in components.status(tmp_path, cfg)}
    zapret = items["zapret"]
    assert zapret["installed"] is True
    assert zapret["version"] == "v1.9.7"
    assert zapret["latest"] == "v2.0.0"
    assert zapret["update_available"] is True
    assert "2" in zapret["note"]
    # Пустой кэш по остальным компонентам: ничего не выдумываем.
    assert items["xray"]["latest"] == ""
    assert items["refilter"]["installed"] is False


def test_status_xray_and_tgws_paths(tmp_path) -> None:
    (tmp_path / "xray").mkdir()
    (tmp_path / "xray" / "xray.exe").write_bytes(b"MZ")
    (tmp_path / "tgws").mkdir()
    (tmp_path / "tgws" / components.TGWS_ASSET).write_bytes(b"MZ")
    cfg = SimpleNamespace(tg_version="v1.2.22")
    items = {item["id"]: item for item in components.status(tmp_path, cfg)}
    assert items["xray"]["installed"] is True
    assert items["tgws"]["installed"] is True
    assert items["tgws"]["version"] == "v1.2.22"


def test_status_tun2socks_without_wintun(tmp_path) -> None:
    (tmp_path / "tun").mkdir()
    (tmp_path / "tun" / "tun2socks.exe").write_bytes(b"MZ")
    items = {item["id"]: item for item in components.status(tmp_path)}
    assert items["tun2socks"]["installed"] is True
    assert "wintun.dll" in items["tun2socks"]["note"]


# ---- сравнение версий ------------------------------------------------------


def test_same_tag() -> None:
    assert components.same_tag("v2.0.0", "2.0.0") is True
    assert components.same_tag("V25.3.6", "v25.3.6") is True
    assert components.same_tag("v1.9.7", "v2.0.0") is False
    assert components.same_tag("", "v1.0") is False
    assert components.same_tag(None, "") is False


# ---- проверка обновлений ---------------------------------------------------


def test_check_updates_caches_tags(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(components, "_api", _api)
    result = components.check_updates(tmp_path, force=True)
    assert result["ok"] is True
    assert result["errors"] == {}
    assert result["cached"] is False
    assert result["latest"] == {
        "zapret": "v1.9.7",
        "xray": "v25.3.6",
        "tgws": "v1.2.22",
        "tun2socks": "v2.7.0",
    }
    cache = json.loads((tmp_path / "components.json").read_text(encoding="utf-8"))
    assert cache["latest"]["xray"] == "v25.3.6"
    assert cache["checked"] > 0

    def offline(url, timeout=25.0):
        raise AssertionError("из свежего кэша сеть не нужна")

    monkeypatch.setattr(components, "_api", offline)
    again = components.check_updates(tmp_path)
    assert again["cached"] is True
    assert again["latest"]["xray"] == "v25.3.6"


def test_check_updates_never_raises(tmp_path, monkeypatch) -> None:
    def offline(url, timeout=25.0):
        raise OSError("нет сети")

    monkeypatch.setattr(components, "_api", offline)
    result = components.check_updates(tmp_path, force=True)
    assert result["ok"] is False
    assert set(result["errors"]) == set(components.REPOS)
    assert result["latest"] == {}


# ---- установка -------------------------------------------------------------


def test_install_zapret_returns_action(tmp_path) -> None:
    result = components.install(tmp_path, None, "zapret")
    assert result["ok"] is False
    assert result["action"] == "zapret_update"
    assert result["message"] == components.ZAPRET_UPDATE_MESSAGE


def test_install_refilter_returns_action(tmp_path) -> None:
    result = components.install(tmp_path, None, "refilter")
    assert result["ok"] is True
    assert result["action"] == "refilter_update"
    assert result["path"].endswith("geosite-refilter.dat")


def test_install_unknown_component(tmp_path) -> None:
    result = components.install(tmp_path, None, "nope")
    assert result["ok"] is False
    assert "неизвестный компонент" in result["message"]


def test_install_xray_from_zip(tmp_path, monkeypatch) -> None:
    payload = _zip_bytes({"xray.exe": b"MZ" + b"\0" * 4096})
    monkeypatch.setattr(components, "_latest_asset", lambda repo, **kwargs: {
        "name": "Xray-windows-64.zip", "url": "http://example/x.zip",
        "tag": "v25.3.6", "size": len(payload),
    })
    _fake_download(monkeypatch, payload)
    result = components.install(tmp_path, None, "xray")
    assert result["ok"] is True
    assert result["version"] == "v25.3.6"
    assert (tmp_path / "xray" / "xray.exe").read_bytes().startswith(b"MZ")
    assert not (tmp_path / "xray" / "xray-windows.zip").exists()


def test_install_tun2socks_requires_wintun(tmp_path, monkeypatch) -> None:
    # Официальный архив: tun2socks-windows-amd64.exe без wintun.dll.
    payload = _zip_bytes({"tun2socks-windows-amd64.exe": b"MZ"})
    monkeypatch.setattr(components, "_latest_asset", lambda repo, **kwargs: {
        "name": "tun2socks-windows-amd64.zip", "url": "http://example/t.zip",
        "tag": "v2.7.0",
    })
    _fake_download(monkeypatch, payload)
    # WinTun тянется с wintun.net: в тесте сеть не трогаем.
    monkeypatch.setattr(components, "_download_wintun", lambda directory: b"")
    result = components.install(tmp_path, None, "tun2socks")
    assert result["ok"] is False
    assert "wintun.dll" in result["message"]
    assert not (tmp_path / "tun" / "tun2socks.exe").exists()


def test_install_tun2socks_with_wintun(tmp_path, monkeypatch) -> None:
    payload = _zip_bytes({"tun2socks-windows-amd64.exe": b"MZ",
                          "wintun.dll": b"MZ"})
    monkeypatch.setattr(components, "_latest_asset", lambda repo, **kwargs: {
        "name": "tun2socks-windows-amd64.zip", "url": "http://example/t.zip",
        "tag": "v2.7.0",
    })
    _fake_download(monkeypatch, payload)
    result = components.install(tmp_path, None, "tun2socks")
    assert result["ok"] is True
    assert (tmp_path / "tun" / "tun2socks.exe").read_bytes() == b"MZ"
    assert (tmp_path / "tun" / "wintun.dll").read_bytes() == b"MZ"


def test_install_tun2socks_downloads_wintun(tmp_path, monkeypatch) -> None:
    """Архив tun2socks без wintun.dll: драйвер качается с wintun.net."""
    payload = _zip_bytes({"tun2socks-windows-amd64.exe": b"MZ"})
    monkeypatch.setattr(components, "_latest_asset", lambda repo, **kwargs: {
        "name": "tun2socks-windows-amd64.zip", "url": "http://example/t.zip",
        "tag": "v2.7.0",
    })
    _fake_download(monkeypatch, payload)
    monkeypatch.setattr(components, "_download_wintun", lambda directory: b"MZ-win")
    result = components.install(tmp_path, None, "tun2socks")
    assert result["ok"] is True
    assert (tmp_path / "tun" / "wintun.dll").read_bytes() == b"MZ-win"
