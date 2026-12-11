"""Тесты Python-паритета, часть 5: «чужие winws» определяются по пути exe (как в C#)."""
from __future__ import annotations

from pathlib import Path

from zapret_py.engine import ZapretEngine


def _engine(monkeypatch, pids: list[int], ours: int, zapret_dir: str, paths: dict[int, str]):
    engine = object.__new__(ZapretEngine)
    engine.config = type("Cfg", (), {"zapret_dir": zapret_dir})()
    monkeypatch.setattr(engine, "_find_processes", lambda: pids)
    monkeypatch.setattr(engine, "our_pid", lambda: ours)
    monkeypatch.setattr("zapret_py.engine.process_path", lambda pid: paths.get(pid, ""))
    return engine


def test_foreign_excludes_processes_from_zapret_dir(monkeypatch) -> None:
    root = str(Path("C:/zap").resolve())
    paths = {20: root + "\\bin\\winws2.exe", 30: "D:\\other\\winws2.exe"}
    engine = _engine(monkeypatch, [10, 20, 30], 10, "C:/zap", paths)
    assert engine.foreign_pids() == [30]


def test_foreign_ignores_unknown_paths(monkeypatch) -> None:
    engine = _engine(monkeypatch, [10, 20], 10, "C:/zap", {20: ""})
    assert engine.foreign_pids() == []
