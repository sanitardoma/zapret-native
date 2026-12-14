"""Тесты TUN-режима: проверки без реального вмешательства в сеть."""
from __future__ import annotations

import json
from pathlib import Path

from zapret_py import tun


def test_available_reports_missing_engine(tmp_path: Path) -> None:
    result = tun.available(tmp_path)
    assert result["ok"] is False
    assert "tun2socks.exe" in result["reason"]


def test_available_with_engine(tmp_path: Path) -> None:
    folder = tmp_path / "tun"
    folder.mkdir()
    (folder / "tun2socks.exe").write_bytes(b"MZ")
    assert tun.available(tmp_path)["ok"] is False  # нет wintun.dll
    (folder / "wintun.dll").write_bytes(b"MZ")
    assert tun.available(tmp_path)["ok"] is True


def test_status_off_by_default(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tun, "_adapter_exists", lambda: False)
    monkeypatch.setattr(tun, "_route_exists", lambda prefix=tun.DEFAULT_PREFIX: False)
    info = tun.status(tmp_path)
    assert info["enabled"] is False
    assert info["running"] is False
    assert info["adapter"] is False
    assert info["available"] is False


def test_start_requires_admin(tmp_path: Path, monkeypatch) -> None:
    folder = tmp_path / "tun"
    folder.mkdir()
    (folder / "tun2socks.exe").write_bytes(b"MZ")
    (folder / "wintun.dll").write_bytes(b"MZ")
    result = tun.start(tmp_path, socks_port=10818, elevated=False)
    assert result["ok"] is False
    assert "администратора" in result["message"]


def test_start_fails_without_engine(tmp_path: Path) -> None:
    result = tun.start(tmp_path, socks_port=10818, elevated=True)
    assert result["ok"] is False
    assert "TUN недоступен" in result["message"]


def test_start_success_writes_state(tmp_path: Path, monkeypatch) -> None:
    folder = tmp_path / "tun"
    folder.mkdir()
    (folder / "tun2socks.exe").write_bytes(b"MZ")
    (folder / "wintun.dll").write_bytes(b"MZ")
    calls: list[list[str]] = []

    def fake_netsh(*arguments, timeout=20):
        calls.append(list(arguments))
        return 0, ""

    class FakeProcess:
        pid = 4242

    monkeypatch.setattr(tun, "_netsh", fake_netsh)
    monkeypatch.setattr(tun, "_wait_adapter", lambda timeout=tun.ADAPTER_WAIT: True)
    monkeypatch.setattr(tun, "physical_gateway",
                        lambda: {"alias": "Wi-Fi", "gateway": "192.168.1.1"})
    monkeypatch.setattr(tun, "resolve_host", lambda host: ["203.0.113.7"])
    monkeypatch.setattr(tun.winproc, "popen_hidden", lambda *a, **kw: FakeProcess())
    monkeypatch.setattr(tun, "_alive", lambda pid: True)
    monkeypatch.setattr(tun, "_adapter_exists", lambda: True)
    monkeypatch.setattr(tun, "_route_exists", lambda prefix=tun.DEFAULT_PREFIX: True)

    result = tun.start(tmp_path, socks_port=10818, server_host="vpn.example",
                       elevated=True)
    assert result["ok"] is True
    state = json.loads((tmp_path / "tun-state.json").read_text(encoding="utf-8"))
    assert state["enabled"] is True
    assert state["pid"] == 4242
    assert state["anti_loop"][0]["prefix"] == "203.0.113.7/32"
    joined = " ".join(" ".join(item) for item in calls)
    assert "0.0.0.0/0" in joined and "203.0.113.7/32" in joined


def test_start_rolls_back_when_adapter_missing(tmp_path: Path, monkeypatch) -> None:
    folder = tmp_path / "tun"
    folder.mkdir()
    (folder / "tun2socks.exe").write_bytes(b"MZ")
    (folder / "wintun.dll").write_bytes(b"MZ")
    cleaned: list[dict] = []

    class FakeProcess:
        pid = 777

    monkeypatch.setattr(tun, "_wait_adapter", lambda timeout=tun.ADAPTER_WAIT: False)
    monkeypatch.setattr(tun, "physical_gateway",
                        lambda: {"alias": "Wi-Fi", "gateway": "192.168.1.1"})
    monkeypatch.setattr(tun, "resolve_host", lambda host: ["203.0.113.7"])
    monkeypatch.setattr(tun.winproc, "popen_hidden", lambda *a, **kw: FakeProcess())
    monkeypatch.setattr(tun, "_cleanup", lambda root, state: cleaned.append(dict(state)))
    monkeypatch.setattr(tun, "_adapter_exists", lambda: False)

    result = tun.start(tmp_path, socks_port=10818, server_host="vpn.example", elevated=True)
    assert result["ok"] is False
    assert "адаптер" in result["message"]
    assert cleaned and cleaned[0]["pid"] == 777


def test_stop_without_state_is_noop(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tun, "_adapter_exists", lambda: False)
    result = tun.stop(tmp_path)
    assert result["ok"] is True
    assert result["message"] == "выключен"
