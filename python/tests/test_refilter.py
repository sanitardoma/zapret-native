"""Тесты списка Re:filter: разбор GeoSiteList, состояние и правило Xray."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Self

from zapret_py import refilter


def _varint(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _field(field: int, payload: bytes) -> bytes:
    """Length-delimited поле protobuf: ключ, длина, содержимое."""
    return _varint((field << 3) | 2) + _varint(len(payload)) + payload


def _site(country: str, domains: list[str]) -> bytes:
    """GeoSite: поле 1 — код категории, поле 2 — повторяемые домены."""
    body = _field(1, country.encode("utf-8"))
    for domain in domains:
        body += _field(2, _field(1, domain.encode("utf-8")))
    return body


def _geosite(*sites: tuple[str, list[str]]) -> bytes:
    """GeoSiteList: повторяемое поле 1 с записями GeoSite."""
    return b"".join(_field(1, _site(country, domains)) for country, domains in sites)


def _payload() -> bytes:
    return _geosite(
        ("REFILTER", ["a.example", "b.example", "c.example"]),
        ("OTHER", ["d.example"]),
    )


class _FakeResponse:
    """Минимальный ответ urllib: заголовок длины и чтение кусками."""

    def __init__(self, payload: bytes):
        self._rest = payload
        self.headers = {"Content-Length": str(len(payload))}

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            chunk, self._rest = self._rest, b""
            return chunk
        chunk, self._rest = self._rest[:size], self._rest[size:]
        return chunk

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc) -> bool:
        return False


# ---- разбор protobuf -------------------------------------------------------


def test_parse_synthetic_geosite() -> None:
    parsed = refilter.parse_bytes(_payload())
    assert parsed == {"ok": True, "count": 3, "category": "REFILTER"}


def test_parse_ignores_other_categories() -> None:
    parsed = refilter.parse_bytes(_geosite(("OTHER", ["a.example", "b.example"])))
    assert parsed["ok"] is True
    assert parsed["count"] == 0
    assert parsed["category"] == ""


def test_parse_rejects_truncated_file() -> None:
    parsed = refilter.parse_bytes(_payload()[:-2])
    assert parsed["ok"] is False
    assert parsed["count"] == 0


def test_parse_skips_unknown_fields() -> None:
    # Поле 2 (country_code) и varint-поле 3 не должны ломать разбор.
    payload = (
        _field(2, b"RU")
        + b"\x18\x05"
        + _field(1, _site("REFILTER", ["x.example"]))
    )
    parsed = refilter.parse_bytes(payload)
    assert parsed == {"ok": True, "count": 1, "category": "REFILTER"}


def test_parse_empty_bytes() -> None:
    parsed = refilter.parse_bytes(b"")
    assert parsed == {"ok": True, "count": 0, "category": ""}


# ---- пути и правило --------------------------------------------------------


def test_route_rule() -> None:
    assert refilter.route_rule() == "ext:geosite-refilter.dat:REFILTER"
    assert refilter.route_rule(Path("C:/data")) == "ext:geosite-refilter.dat:REFILTER"


def test_paths_are_under_root(tmp_path) -> None:
    assert refilter.bin_dir(tmp_path) == tmp_path / "xray"
    assert refilter.path(tmp_path) == tmp_path / "xray" / "geosite-refilter.dat"
    assert refilter.state_path(tmp_path) == tmp_path / "blocked-list.json"


# ---- состояние -------------------------------------------------------------


def test_info_without_file(tmp_path) -> None:
    data = refilter.info(tmp_path)
    assert data["installed"] is False
    assert data["count"] == refilter.DOMAIN_COUNT == 81061
    assert data["size"] == 0
    assert data["updated"] == 0.0
    assert data["version"] == ""
    assert data["enabled"] is True
    assert data["category"] == "REFILTER"
    assert data["source"] == "1andrevich/Re-filter-lists"


def test_info_respects_enabled_flag(tmp_path) -> None:
    off = SimpleNamespace(blocked_list_enabled=False)
    on = SimpleNamespace(blocked_list_enabled=True)
    assert refilter.info(tmp_path, off)["enabled"] is False
    assert refilter.info(tmp_path, on)["enabled"] is True
    assert refilter.info(tmp_path, {"blocked_list_enabled": False})["enabled"] is False


def test_info_reads_installed_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(refilter, "MIN_SIZE", 0)
    monkeypatch.setattr(refilter, "MIN_COUNT", 0)
    refilter._VALID_CACHE.clear()
    target = refilter.path(tmp_path)
    target.parent.mkdir(parents=True)
    target.write_bytes(_payload())
    data = refilter.info(tmp_path)
    assert data["installed"] is True
    assert data["count"] == 3
    assert data["size"] == target.stat().st_size
    assert data["updated"] > 0


def test_ensure_returns_none_without_file(tmp_path) -> None:
    assert refilter.ensure(tmp_path, auto_download=False) is None


# ---- обновление ------------------------------------------------------------


def test_update_records_error(tmp_path, monkeypatch) -> None:
    def offline(url, timeout=60.0):
        raise OSError("сети нет")

    monkeypatch.setattr(refilter, "_urlopen", offline)
    result = refilter.update(tmp_path)
    assert result["ok"] is False
    assert "сети нет" in result["error"]
    assert not refilter.path(tmp_path).exists()
    state = json.loads(refilter.state_path(tmp_path).read_text(encoding="utf-8"))
    assert state["last_attempt"] > 0
    assert "сети нет" in state["error"]


def test_update_installs_valid_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(refilter, "MIN_SIZE", 0)
    monkeypatch.setattr(refilter, "MIN_COUNT", 0)
    refilter._VALID_CACHE.clear()
    payload = _payload()
    monkeypatch.setattr(
        refilter, "_urlopen", lambda url, timeout=60.0: _FakeResponse(payload)
    )
    seen: list[tuple] = []
    result = refilter.update(tmp_path, progress=lambda *args: seen.append(args))
    assert result["ok"] is True
    target = refilter.path(tmp_path)
    assert target.read_bytes() == payload
    assert not target.with_name(target.name + ".part").exists()
    state = json.loads(refilter.state_path(tmp_path).read_text(encoding="utf-8"))
    assert state["count"] == 3
    assert state["size"] == len(payload)
    assert state["source"] == "1andrevich/Re-filter-lists"
    assert state["category"] == "REFILTER"
    assert state["error"] == ""
    assert state["last_attempt"] == state["at"]
    assert len(state["version"]) == 8
    assert result["warning"] == "xray.exe не найден — проверен только разбор файла"
    assert seen


def test_ensure_waits_an_hour_after_attempt(tmp_path, monkeypatch) -> None:
    def offline(url, timeout=60.0):
        raise OSError("сети нет")

    monkeypatch.setattr(refilter, "_urlopen", offline)
    refilter.update(tmp_path)
    calls: list[Path] = []

    def fake_update(root, progress=None):
        calls.append(root)
        return {"ok": True}

    monkeypatch.setattr(refilter, "update", fake_update)
    assert refilter.ensure(tmp_path) is None
    assert calls == []
