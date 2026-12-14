"""Запуск и остановка winws2, состояние драйвера WinDivert."""
from __future__ import annotations

import ctypes
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from .config import Config
from .journal import Journal
from .presets import parse
from .winproc import process_ids, process_path, run_hidden, terminate

CREATE_NO_WINDOW = 0x08000000
WINWS_NAMES = ("winws2.exe", "winws.exe")


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


class ZapretEngine:
    def __init__(self, config: Config, journal: Journal, data_dir: Path | None = None):
        self.config = config
        self.journal = journal
        self.data_dir = Path(data_dir) if data_dir else Path(config.zapret_dir or ".") / "var"
        self._process: subprocess.Popen[bytes] | None = None
        self._lock = threading.Lock()
        self.last_command = ""

    @property
    def zapret_dir(self) -> Path:
        return Path(self.config.zapret_dir)

    @property
    def installed(self) -> bool:
        return (self.zapret_dir / "bin" / "winws2.exe").is_file() or (
            self.zapret_dir / "bin" / "winws.exe"
        ).is_file()

    @property
    def running(self) -> bool:
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                return True
        return bool(self._find_processes())

    def _find_processes(self) -> list[int]:
        """Идентификаторы winws из снимка процессов: без tasklist и окон консоли."""
        found: list[int] = []
        for pids in process_ids(WINWS_NAMES).values():
            found.extend(pids)
        return found

    def our_pid(self) -> int:
        with self._lock:
            return self._process.pid if self._process is not None and self._process.poll() is None else 0

    def service_pid(self) -> int:
        """PID службы zapret (sc queryex): её winws — не «чужие», а штатная служба."""
        try:
            completed = run_hidden(["sc", "queryex", "zapret"], capture_output=True, check=False, timeout=10)
        except (OSError, subprocess.SubprocessError):
            return 0
        text = completed.stdout.decode("cp866", errors="replace")
        match = re.search(r"PID\s*:\s*(\d+)", text)
        return int(match.group(1)) if match else 0

    def foreign_pids(self) -> list[int]:
        """Winws вне папки zapret: процессы службы из той же папки — не «чужие» (как в C#)."""
        ours = self.our_pid()
        root = ""
        try:
            if self.config.zapret_dir:
                root = str(Path(self.config.zapret_dir).resolve()).rstrip("\\").lower() + "\\"
        except OSError:
            root = ""
        result: list[int] = []
        for pid in self._find_processes():
            if pid == ours:
                continue
            path = process_path(pid).lower()
            if not path:
                continue
            if root and path.startswith(root):
                continue
            result.append(pid)
        return result

    def service_state(self) -> str:
        """Служба zapret (старый способ запуска) — отдельно от нашего процесса."""
        try:
            completed = run_hidden(["sc", "query", "zapret"], capture_output=True, check=False, timeout=10)
        except (OSError, subprocess.SubprocessError):
            return "неизвестно"
        output = completed.stdout.decode("cp866", errors="replace").upper()
        for state in ("RUNNING", "STOPPED", "PAUSED", "START_PENDING", "STOP_PENDING"):
            if state in output:
                return state
        return "нет службы"

    def stop_service(self) -> bool:
        try:
            completed = run_hidden(["sc", "stop", "zapret"], capture_output=True, check=False, timeout=20)
        except (OSError, subprocess.SubprocessError):
            return False
        return completed.returncode == 0
    def driver_state(self) -> str:
        for service in ("windivert", "WinDivert"):
            try:
                completed = run_hidden(
                    ["sc", "query", service], capture_output=True, check=False, timeout=10
                )
            except (OSError, subprocess.SubprocessError):
                continue
            output = completed.stdout.decode("cp866", errors="replace").upper()
            if "RUNNING" in output:
                return "RUNNING"
            if "STOPPED" in output:
                return "STOPPED"
            if "PAUSED" in output:
                return "PAUSED"
            if completed.returncode == 0:
                return "найден"
        return "не установлен"

    def describe_command(self, preset: str | None = None) -> str:
        command = parse(self.zapret_dir, preset or self.config.preset)
        if not command.ok:
            return command.error
        return f'"{command.exe}" {command.args}'

    def start(self, preset: str | None = None) -> tuple[bool, str]:
        """Запустить пресет. Возвращает (успех, ошибка)."""
        target = preset or self.config.preset
        if not target:
            return False, "не выбран пресет"
        command = parse(self.zapret_dir, target)
        if not command.ok:
            return False, command.error
        foreign = self.foreign_pids()
        if foreign:
            return False, (
                "чужой обход уже запущен (служба zapret): " + str(foreign) + ". " 
                "Остановите службу: sc stop zapret, затем повторите"
            )
        if self.running:
            self.stop()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        log_path = self.data_dir / "winws.log"
        try:
            log_stream = log_path.open("ab")
        except OSError:
            log_stream = subprocess.DEVNULL  # type: ignore[assignment]
        creation = CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            # На Windows передаём готовую строку: в .bat пути уже в кавычках,
            # а список аргументов потерял бы кавычки в путях с пробелами.
            launch: str | list[str]
            if os.name == "nt":
                launch = f'"{command.exe}" {command.args}'
            else:
                launch = [command.exe, *self._split_args(command.args)]
            process = subprocess.Popen(
                launch,
                cwd=str(Path(command.exe).parent),
                stdout=log_stream,
                stderr=subprocess.STDOUT,
                creationflags=creation,
            )
        except OSError as error:
            return False, f"не удалось запустить winws2: {error}"
        with self._lock:
            self._process = process
        self.last_command = f'"{command.exe}" {command.args}'
        self.config.preset = target
        try:
            (self.data_dir / "winws-command.txt").write_text(
                self.last_command, encoding="utf-8"
            )
        except OSError:
            pass
        self.journal.info(f"Запущен пресет {target} (pid {process.pid})")
        return True, ""

    @staticmethod
    def _split_args(args: str) -> list[str]:
        """Аккуратно разбить аргументы, сохраняя кавычки путей."""
        result: list[str] = []
        current: list[str] = []
        in_quotes = False
        for symbol in args:
            if symbol == '"':
                in_quotes = not in_quotes
                continue
            if symbol == " " and not in_quotes:
                if current:
                    result.append("".join(current))
                    current = []
                continue
            current.append(symbol)
        if current:
            result.append("".join(current))
        return result

    def stop(self, keep_preset: bool = True) -> None:
        with self._lock:
            process = self._process
            self._process = None
        if process is not None and process.poll() is None:
            try:
                process.terminate()
                process.wait(timeout=5)
            except (OSError, subprocess.SubprocessError):
                try:
                    process.kill()
                except OSError:
                    pass
        for pid in self._find_processes():
            terminate(pid, expected_names=WINWS_NAMES)
        if self.service_state() == "RUNNING":
            self.stop_service()
        if keep_preset:
            self.journal.info("Обход остановлен")

    def wait_driver(self, timeout: float = 12.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.driver_state() == "RUNNING":
                return True
            if self._process is not None and self._process.poll() is not None:
                return False
            time.sleep(0.5)
        return self.driver_state() == "RUNNING"
