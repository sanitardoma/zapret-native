"""INCY VPN: статус, запуск и остановка клиента (порт IncyEngine из Engine.cs)."""
from __future__ import annotations

import os
import socket
import subprocess
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000


class Incy:
    def __init__(self, exe: str, port: int = 10808):
        self.exe = exe
        self.port = port
        self._process: subprocess.Popen[bytes] | None = None

    @property
    def installed(self) -> bool:
        return bool(self.exe) and Path(self.exe).is_file()

    def probe_port(self, timeout: float = 0.4) -> bool:
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=timeout):
                return True
        except OSError:
            return False

    def _processes(self) -> list[int]:
        if not self.exe:
            return []
        name = Path(self.exe).name
        try:
            completed = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {name}", "/FO", "CSV", "/NH"],
                capture_output=True,
                check=False,
                timeout=10,
            )
        except (OSError, subprocess.SubprocessError):
            return []
        found = []
        for line in completed.stdout.decode("cp866", errors="replace").splitlines():
            parts = [part.strip('"') for part in line.split('","')]
            if len(parts) >= 2 and parts[0].lower() == name.lower():
                try:
                    found.append(int(parts[1]))
                except ValueError:
                    continue
        return found

    @property
    def running(self) -> bool:
        if self._process is not None and self._process.poll() is None:
            return True
        return self.probe_port() or bool(self._processes())

    def start(self) -> tuple[bool, str]:
        if not self.installed:
            return False, "INCY не найден: укажите путь в настройках"
        if self.running:
            return True, ""
        creation = CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            self._process = subprocess.Popen(
                [self.exe],
                cwd=str(Path(self.exe).parent),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creation,
            )
        except OSError as error:
            return False, str(error)
        return True, ""

    def stop(self) -> None:
        if self._process is not None and self._process.poll() is None:
            try:
                self._process.terminate()
                self._process.wait(timeout=5)
            except (OSError, subprocess.SubprocessError):
                try:
                    self._process.kill()
                except OSError:
                    pass
        self._process = None
        for pid in self._processes():
            try:
                subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, check=False, timeout=10)
            except (OSError, subprocess.SubprocessError):
                continue

    def status(self) -> dict[str, object]:
        return {
            "installed": self.installed,
            "running": self.running,
            "port": self.port,
            "port_open": self.probe_port(),
            "exe": self.exe,
        }
