"""Улучшения из bypass-tray: системный DNS и валидация путей."""
from __future__ import annotations

import socket
import types

import pytest

from zapret_py import netinfo, scanner, webui
from zapret_py.config import Config
from zapret_py.journal import Journal


def test_system_dns_fails(monkeypatch) -> None:
    netinfo._DNS_OK_CACHE = None

    def fail(*args, **kwargs):
        raise OSError("dns down")

    monkeypatch.setattr(socket, "getaddrinfo", fail)
    ok, text = netinfo.system_dns()
    assert ok is False
    assert "DNS" in text


def test_system_dns_works(monkeypatch) -> None:
    netinfo._DNS_OK_CACHE = None
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [("ok",)])
    ok, text = netinfo.system_dns()
    assert ok is True
    assert "3" in text


def test_scan_blocks_without_dns(monkeypatch) -> None:
    monkeypatch.setattr(scanner, "is_admin", lambda: True)
    monkeypatch.setattr("zapret_py.netinfo.system_dns", lambda: (False, "нет DNS"))
    engine = types.SimpleNamespace(installed=True, running=False)

    class _Journal(Journal):
        pass

    scan = scanner.Scanner(engine, Config(), _Journal())
    with pytest.raises(RuntimeError, match="DNS"):
        scan.scan()


def test_safe_user_path_rejects_relative() -> None:
    with pytest.raises(ValueError):
        webui._safe_user_path("config.json")


def test_safe_user_path_rejects_parent() -> None:
    with pytest.raises(ValueError):
        webui._safe_user_path(r"C:\temp\..\secret.json")


def test_safe_user_path_rejects_unc() -> None:
    with pytest.raises(ValueError):
        webui._safe_user_path(r"\\server\share\config.json")


def test_safe_user_path_rejects_control() -> None:
    with pytest.raises(ValueError):
        webui._safe_user_path("C:\\temp\\bad\x00.json")


def test_safe_user_path_accepts_absolute() -> None:
    value = webui._safe_user_path(r"C:\temp\zapret-settings.json")
    assert value.lower().endswith("zapret-settings.json")
