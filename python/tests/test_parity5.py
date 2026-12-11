"""Тесты Python-паритета, часть 5: «чужие winws» не путают службу zapret с чужими."""
from __future__ import annotations

from zapret_py.engine import ZapretEngine


def _engine(monkeypatch, pids: list[int], ours: int, service_state: str, service: int) -> ZapretEngine:
    engine = object.__new__(ZapretEngine)
    monkeypatch.setattr(engine, "_find_processes", lambda: pids)
    monkeypatch.setattr(engine, "our_pid", lambda: ours)
    monkeypatch.setattr(engine, "service_state", lambda: service_state)
    monkeypatch.setattr(engine, "service_pid", lambda: service)
    return engine


def test_foreign_excludes_service_process(monkeypatch) -> None:
    engine = _engine(monkeypatch, [10, 20, 30], ours=10, service_state="RUNNING", service=20)
    assert engine.foreign_pids() == [30]


def test_foreign_when_service_stopped(monkeypatch) -> None:
    engine = _engine(monkeypatch, [10, 20, 30], ours=10, service_state="STOPPED", service=20)
    assert engine.foreign_pids() == [20, 30]
