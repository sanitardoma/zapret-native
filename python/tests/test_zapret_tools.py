"""Тесты MTU и версии zapret."""
from __future__ import annotations

from pathlib import Path

from zapret_py import zapret_tools


def test_ping_ok() -> None:
    assert zapret_tools._ping_ok("Ответ от 1.1.1.1: число байт=1472 время=10мс TTL=55")
    assert zapret_tools._ping_ok("Reply from 1.1.1.1: bytes=1472 time=10ms TTL=55")
    assert not zapret_tools._ping_ok("Превышен интервал ожидания для запроса.")


def test_installed_version(tmp_path: Path) -> None:
    (tmp_path / "version.txt").write_text("zapret 2.0.0\n", encoding="utf-8")
    assert zapret_tools.installed_version(str(tmp_path)) == "2.0.0"
    (tmp_path / "version.txt").unlink()
    (tmp_path / "service.bat").write_text("rem version 1.10.4", encoding="utf-8")
    assert zapret_tools.installed_version(str(tmp_path)) == "1.10.4"
    assert zapret_tools.installed_version(str(tmp_path / "empty")) == ""
