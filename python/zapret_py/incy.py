"""INCY VPN: СЃС‚Р°С‚СѓСЃ, Р·Р°РїСѓСЃРє Рё РѕСЃС‚Р°РЅРѕРІРєР° РєР»РёРµРЅС‚Р° (РїРѕСЂС‚ IncyEngine РёР· Engine.cs)."""
from __future__ import annotations

import os
import socket
import subprocess
import time
from pathlib import Path

from .winproc import process_ids, terminate

CREATE_NO_WINDOW = 0x08000000


class Incy:
    #: РљСЌС€ РїСЂРѕРІРµСЂРєРё РїРѕСЂС‚Р°: connect Рє Р·Р°РєСЂС‹С‚РѕРјСѓ РїРѕСЂС‚Сѓ РЅР° С„РёР»СЊС‚СЂСѓСЋС‰РµРј С„Р°Р№СЂРІРѕР»Рµ
    #: Р¶РґС‘С‚ С‚Р°Р№РјР°СѓС‚Р° (~170 РјСЃ), Р° С‚РёРє СЃРїСЂР°С€РёРІР°РµС‚ СЃРѕСЃС‚РѕСЏРЅРёРµ РєР°Р¶РґСѓСЋ СЃРµРєСѓРЅРґСѓ.
    PORT_TTL = 5.0

    def __init__(self, exe: str, port: int = 10808):
        self.exe = exe
        self.port = port
        self._process: subprocess.Popen[bytes] | None = None
        self._port_at = 0.0
        self._port_value = False

    @property
    def installed(self) -> bool:
        return bool(self.exe) and Path(self.exe).is_file()

    def probe_port(self, timeout: float = 0.2) -> bool:
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=timeout):
                return True
        except OSError:
            return False

    def _processes(self) -> list[int]:
        if not self.exe:
            return []
        name = Path(self.exe).name
        return process_ids([name]).get(name.lower(), [])

    def port_open(self, force: bool = False) -> bool:
        """РЎР»СѓС€Р°РµС‚ Р»Рё SOCKS-РїРѕСЂС‚ INCY (РєСЌС€ 5 СЃ: connect Р±С‹РІР°РµС‚ РјРµРґР»РµРЅРЅС‹Рј)."""
        now = time.monotonic()
        if not force and self._port_at and now - self._port_at < self.PORT_TTL:
            return self._port_value
        self._port_value = self.probe_port(0.15)
        self._port_at = now
        return self._port_value

    @property
    def running(self) -> bool:
        """РџСЂРѕС†РµСЃСЃ вЂ” Р±С‹СЃС‚СЂРѕ; РїРѕСЂС‚ вЂ” РёР· РєСЌС€Р°, С‡С‚РѕР±С‹ С‚РёРє РЅРµ Р¶РґР°Р» connect."""
        if self._process is not None and self._process.poll() is None:
            return True
        if self._processes():
            return True
        return self.port_open()

    def start(self) -> tuple[bool, str]:
        if not self.installed:
            return False, "INCY РЅРµ РЅР°Р№РґРµРЅ: СѓРєР°Р¶РёС‚Рµ РїСѓС‚СЊ РІ РЅР°СЃС‚СЂРѕР№РєР°С…"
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
        exe_name = Path(self.exe).name
        for pid in self._processes():
            terminate(pid, expected_names=(exe_name,))
        # Кэш «порт слушает» больше не действителен: иначе start() в пределах
        # PORT_TTL видит старое значение, считает VPN запущенным и ничего не делает.
        self._port_at = 0.0
        self._port_value = False
        deadline = time.monotonic() + 3.0
        while self._processes() and time.monotonic() < deadline:
            time.sleep(0.05)

    def status(self) -> dict[str, object]:
        running = self.running
        return {
            "installed": self.installed,
            "running": running,
            "port": self.port,
            "port_open": self.port_open(),
            "exe": self.exe,
        }
