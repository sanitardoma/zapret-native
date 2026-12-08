"""Тесты конфликтов и пользовательских списков."""
from __future__ import annotations

from pathlib import Path

from zapret_py import conflicts, lists


def test_conflicts_detect() -> None:
    findings = conflicts.detect({"winws2.exe", "incy.exe"})
    assert any("winws2" in item for item in findings)
    assert any("INCY" in item for item in findings)
    assert isinstance(conflicts.service_state(), str)


def test_domain_validation() -> None:
    assert lists.normalize("https://Example.COM/path") == "example.com"
    assert lists.is_valid("example.com")
    assert lists.is_valid("*.example.com")
    assert not lists.is_valid("не домен")
    assert not lists.is_valid("example")


def test_add_domain(tmp_path: Path) -> None:
    (tmp_path / "lists").mkdir()
    ok, message = lists.add_domain(str(tmp_path), "example.com")
    assert ok
    target = tmp_path / "lists" / "list-user.txt"
    assert "example.com" in target.read_text(encoding="utf-8")
    ok, message = lists.add_domain(str(tmp_path), "example.com")
    assert ok and "уже" in message
    ok, message = lists.add_domain(str(tmp_path), "blocked.example", exclude=True)
    assert ok
    assert "blocked.example" in (tmp_path / "lists" / "list-exclude-user.txt").read_text(encoding="utf-8")


def test_add_domain_invalid(tmp_path: Path) -> None:
    (tmp_path / "lists").mkdir()
    ok, message = lists.add_domain(str(tmp_path), "нет")
    assert not ok
    assert "некорректный" in message
