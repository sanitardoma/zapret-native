"""Тесты скрытого запуска процессов: без окон консоли и без tasklist."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from zapret_py import winproc


def test_all_process_names_contains_current() -> None:
    names = winproc.all_process_names()
    assert names, "снимок процессов пуст"
    assert any(name.endswith(".exe") for name in names)
    assert Path(sys.executable).name.lower() in names


def test_process_ids_finds_current_process() -> None:
    name = Path(sys.executable).name
    found = winproc.process_ids([name])
    assert os.getpid() in found[name.lower()]
    assert winproc.process_ids(["certainly-not-running.exe"]) == {
        "certainly-not-running.exe": []}


def test_run_hidden_uses_create_no_window(monkeypatch) -> None:
    captured: dict = {}

    def fake_run(*args, **kwargs):
        captured.update(kwargs)
        return subprocess.CompletedProcess(args[0], 0, b"", b"")

    monkeypatch.setattr(winproc.subprocess, "run", fake_run)
    winproc.run_hidden(["cmd", "/c", "echo", "hi"])
    assert captured["creationflags"] == winproc.CREATE_NO_WINDOW
    assert "startupinfo" in captured
    assert captured["startupinfo"].dwFlags & subprocess.STARTF_USESHOWWINDOW


def test_run_hidden_captures_output() -> None:
    completed = winproc.run_hidden(["cmd", "/c", "echo", "hidden-ok"], timeout=10)
    assert b"hidden-ok" in completed.stdout


def test_terminate_stops_process() -> None:
    process = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if winproc.process_ids([Path(sys.executable).name])[Path(sys.executable).name.lower()]:
                break
            time.sleep(0.05)
        assert winproc.terminate(process.pid)
        process.wait(timeout=10)
        assert process.poll() is not None
    finally:
        if process.poll() is None:
            process.kill()


def test_terminate_rejects_zero() -> None:
    assert winproc.terminate(0) is False
