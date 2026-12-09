"""Тесты автозапуска через планировщик задач (порт ConfigStore.ApplyAutostart)."""
from __future__ import annotations

from zapret_py import behaviors


def test_autostart_task_args_logon() -> None:
    args = behaviors.autostart_task_args(r"C:\Zapret\app.exe", boot=False)
    assert args[:2] == ["/Create", "/F"]
    assert "/SC" in args and args[args.index("/SC") + 1] == "ONLOGON"
    assert args[args.index("/RL") + 1] == "HIGHEST"
    assert args[args.index("/TN") + 1] == behaviors.TASK_NAME
    target = args[args.index("/TR") + 1]
    assert target == '"C:\\Zapret\\app.exe" --minimized'
    assert "/DELAY" not in args


def test_autostart_task_args_boot() -> None:
    args = behaviors.autostart_task_args(r"C:\Zapret\app.exe", boot=True)
    assert args[args.index("/SC") + 1] == "ONSTART"
    assert args[args.index("/DELAY") + 1] == "0000:30"


def test_watchdog_task_args() -> None:
    args = behaviors.watchdog_task_args(r"C:\Zapret\app.exe")
    assert args[args.index("/SC") + 1] == "MINUTE"
    assert args[args.index("/MO") + 1] == "5"
    assert args[args.index("/TN") + 1] == behaviors.WATCHDOG_TASK
    assert args[args.index("/TR") + 1].endswith("--ensure")


def test_autostart_mode(monkeypatch) -> None:
    monkeypatch.setattr(behaviors, "task_exists", lambda name=behaviors.TASK_NAME: True)
    assert behaviors.autostart_mode() == "task"
    monkeypatch.setattr(behaviors, "task_exists", lambda name=behaviors.TASK_NAME: False)
    monkeypatch.setattr(behaviors, "_run_key_exists", lambda: True)
    assert behaviors.autostart_mode() == "run"
    monkeypatch.setattr(behaviors, "_run_key_exists", lambda: False)
    assert behaviors.autostart_mode() == "none"
    assert behaviors.autostart_enabled() is False


def test_apply_autostart_falls_back_to_run_key(monkeypatch) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(behaviors, "_schtasks", lambda args: calls.append(args) or False)
    monkeypatch.setattr(behaviors, "_write_run_key", lambda exe: True)
    removed: list[bool] = []
    monkeypatch.setattr(behaviors, "_remove_run_key", lambda: removed.append(True))
    assert behaviors.apply_autostart(True, r"C:\Zapret\app.exe") is True
    assert calls and calls[0][0] == "/Create"


def test_apply_autostart_uses_task_when_possible(monkeypatch) -> None:
    monkeypatch.setattr(behaviors, "_schtasks", lambda args: True)
    wrote: list[str] = []
    monkeypatch.setattr(behaviors, "_write_run_key", lambda exe: wrote.append(exe) or True)
    removed: list[bool] = []
    monkeypatch.setattr(behaviors, "_remove_run_key", lambda: removed.append(True))
    assert behaviors.apply_autostart(True, r"C:\Zapret\app.exe", boot=True) is True
    assert not wrote
    assert removed == [True]


def test_apply_autostart_disable(monkeypatch) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(behaviors, "_schtasks", lambda args: calls.append(args) or True)
    removed: list[bool] = []
    monkeypatch.setattr(behaviors, "_remove_run_key", lambda: removed.append(True))
    assert behaviors.apply_autostart(False, r"C:\Zapret\app.exe") is True
    assert calls and calls[0][0] == "/Delete"
    assert removed == [True]


def test_apply_watchdog_task(monkeypatch) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(behaviors, "_schtasks", lambda args: calls.append(args) or True)
    assert behaviors.apply_watchdog_task(True, r"C:\Zapret\app.exe") is True
    assert calls[0][0] == "/Create"
    assert calls[0][-1].endswith("--ensure")
    assert behaviors.apply_watchdog_task(False, r"C:\Zapret\app.exe") is True
    assert calls[1][0] == "/Delete"
    assert calls[1][-1] == behaviors.WATCHDOG_TASK
