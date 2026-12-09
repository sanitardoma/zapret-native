"""Тесты системных инструментов: MTU, версии, DoH, ipset и обновление zapret."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

from zapret_py import zapret_tools


def test_ping_ok() -> None:
    assert zapret_tools._ping_ok("Ответ от 1.1.1.1: число байт=1472 время=10мс TTL=55")
    assert zapret_tools._ping_ok("Reply from 1.1.1.1: bytes=1472 time=10ms TTL=55")
    assert not zapret_tools._ping_ok("Превышен интервал ожидания для запроса.")


def test_local_version_from_service_bat(tmp_path: Path) -> None:
    (tmp_path / "service.bat").write_text(
        "@echo off\nset LOCAL_VERSION=1.10.4\n", encoding="utf-8")
    assert zapret_tools.local_version(str(tmp_path)) == "1.10.4"
    assert zapret_tools.installed_version(str(tmp_path)) == "1.10.4"


def test_installed_version_fallbacks(tmp_path: Path) -> None:
    (tmp_path / "version.txt").write_text("zapret 2.0.0\n", encoding="utf-8")
    assert zapret_tools.installed_version(str(tmp_path)) == "2.0.0"
    (tmp_path / "version.txt").unlink()
    (tmp_path / "service.bat").write_text("rem version 1.10.4", encoding="utf-8")
    # Как в C#: берём только LOCAL_VERSION, а не любую версию из файла.
    assert zapret_tools.installed_version(str(tmp_path)) == ""
    assert zapret_tools.installed_version(str(tmp_path / "empty")) == ""


def test_safe_tag() -> None:
    assert zapret_tools.safe_tag("v2.0.0") == "2.0.0"
    assert zapret_tools.safe_tag("v1.9.5b") == "1.9.5b"
    assert zapret_tools.safe_tag("") == "new"
    # Слэши и разделители путей вырезаются, как в ZapretUpdater.SafeTag.
    assert zapret_tools.safe_tag("../evil") == "evil"
    assert zapret_tools.safe_tag("v" + "1" * 41) == ""


def test_zip_asset() -> None:
    release = {
        "assets": [
            {"browser_download_url": "https://example.com/readme.txt"},
            {"browser_download_url": "https://example.com/zapret.zip"},
        ],
        "zipball_url": "https://example.com/zipball",
    }
    assert zapret_tools.zip_asset(release) == "https://example.com/zapret.zip"
    assert zapret_tools.zip_asset(
        {"assets": [], "zipball_url": "https://example.com/zipball"}) == "https://example.com/zipball"


def test_parse_doh_output() -> None:
    assert zapret_tools.parse_doh_output("DNS-over-HTTPS (DoH): yes") == "включён"
    assert zapret_tools.parse_doh_output("DoH: no") == "выключен"
    assert zapret_tools.parse_doh_output("Шифрование DNS: да") == "включён"
    assert "поддерж" in zapret_tools.parse_doh_output("Параметр не найден")


def test_ipset_state(tmp_path: Path) -> None:
    lists = tmp_path / "lists"
    lists.mkdir()
    file = lists / "ipset-all.txt"
    assert zapret_tools.ipset_state(str(tmp_path)) == "missing"
    file.write_text("", encoding="utf-8")
    assert zapret_tools.ipset_state(str(tmp_path)) == "empty"
    file.write_text("203.0.113.113/32\n", encoding="utf-8")
    assert zapret_tools.ipset_state(str(tmp_path)) == "stub"
    file.write_text("\n".join(f"10.0.{i}.0/24" for i in range(10)), encoding="utf-8")
    assert zapret_tools.ipset_state(str(tmp_path)) == "loaded"


def test_restore_ipset(tmp_path: Path) -> None:
    lists = tmp_path / "lists"
    lists.mkdir()
    (lists / "ipset-all.txt").write_text("203.0.113.113/32\n", encoding="utf-8")
    ok, error = zapret_tools.restore_ipset(str(tmp_path))
    assert not ok and "backup" in error
    (lists / "ipset-all.txt.backup").write_text("\n".join(
        f"10.1.{i}.0/24" for i in range(10)), encoding="utf-8")
    ok, error = zapret_tools.restore_ipset(str(tmp_path))
    assert ok and not error
    assert zapret_tools.ipset_state(str(tmp_path)) == "loaded"
    assert list(lists.glob("ipset-all.txt.stub-*"))


def test_flatten_nested_archive(tmp_path: Path) -> None:
    target = tmp_path / "zapret-new"
    inner = target / "zapret-discord-youtube-2.0.0"
    inner.mkdir(parents=True)
    (inner / "service.bat").write_text("set LOCAL_VERSION=2.0.0", encoding="utf-8")
    (inner / "bin").mkdir()
    zapret_tools._flatten(target)
    assert (target / "service.bat").is_file()
    assert (target / "bin").is_dir()
    assert not inner.exists()


def test_migrate_user_lists(tmp_path: Path) -> None:
    old = tmp_path / "old"
    new = tmp_path / "new"
    for root in (old, new):
        (root / "lists").mkdir(parents=True)
        (root / "utils").mkdir()
    (old / "lists" / "list-general-user.txt").write_text("example.org\n", encoding="utf-8")
    (old / "lists" / "list-exclude-user.txt").write_text("", encoding="utf-8")
    (old / "utils" / "custom.enabled").write_text("on", encoding="utf-8")
    zapret_tools._migrate_user_lists(old, new, log=None)
    assert (new / "lists" / "list-general-user.txt").read_text(encoding="utf-8") == "example.org\n"
    assert not (new / "lists" / "list-exclude-user.txt").exists()
    assert (new / "utils" / "custom.enabled").is_file()


def test_prepare_update_rejects_same_version(tmp_path: Path, monkeypatch) -> None:
    current = tmp_path / "zapret-discord-youtube-2.0.0"
    current.mkdir()
    monkeypatch.setattr(zapret_tools, "fetch_release", lambda timeout=30.0: {
        "tag_name": "v2.0.0",
        "assets": [{"browser_download_url": "https://example.com/zapret.zip"}],
    })
    new_dir, error = zapret_tools.prepare_update(str(current))
    assert new_dir == ""
    assert "уже установлена" in error


def test_prepare_update_unpacks_archive(tmp_path: Path, monkeypatch) -> None:
    current = tmp_path / "zapret-discord-youtube-1.9.0"
    (current / "lists").mkdir(parents=True)
    (current / "lists" / "list-general-user.txt").write_text("example.org\n", encoding="utf-8")
    archive = tmp_path / "release.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("zapret-discord-youtube-2.0.0/service.bat", "set LOCAL_VERSION=2.0.0")
        bundle.writestr("zapret-discord-youtube-2.0.0/lists/list-general.txt", "x")
    data = archive.read_bytes()

    monkeypatch.setattr(zapret_tools, "fetch_release", lambda timeout=30.0: {
        "tag_name": "v2.0.0",
        "assets": [{"browser_download_url": "https://example.com/zapret.zip"}],
    })

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return data

    monkeypatch.setattr(zapret_tools, "MIN_ARCHIVE_BYTES", 1)
    monkeypatch.setattr(zapret_tools.urllib.request, "urlopen", lambda *a, **k: FakeResponse())
    new_dir, error = zapret_tools.prepare_update(str(current))
    assert not error, error
    target = Path(new_dir)
    assert (target / "service.bat").is_file()
    assert (target / "lists" / "list-general-user.txt").read_text(encoding="utf-8") == "example.org\n"


def test_release_payload_shape() -> None:
    # Манифест релиза: ключи, которые читает zip_asset, не должны меняться незаметно.
    payload = json.dumps({"tag_name": "v2.0.0", "assets": [], "zipball_url": "u"})
    release = json.loads(payload)
    assert zapret_tools.zip_asset(release) == "u"
