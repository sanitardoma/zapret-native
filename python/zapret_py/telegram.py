"""Telegram-мост tg-ws-proxy: скачивание, запуск, ссылка tg:// (порт Telegram.cs)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

from .config import Config
from .journal import Journal

DOWNLOAD_URL = "https://github.com/Flowseal/tg-ws-proxy/releases/latest/download/TgWsProxy_windows.exe"
API_URL = "https://api.github.com/repos/Flowseal/tg-ws-proxy/releases/latest"
USER_AGENT = "ZapretPy/0.1"


class TelegramBridge:
    def __init__(self, config: Config, journal: Journal, data_dir: Path):
        self.config = config
        self.journal = journal
        self.data_dir = Path(data_dir)
        self.tools_dir = self.data_dir / "tools" / "tg-ws-proxy"
        self._process: subprocess.Popen[bytes] | None = None
        self._lock = threading.Lock()

    @property
    def exe(self) -> Path:
        return Path(self.config.tg_exe) if self.config.tg_exe else self.tools_dir / "TgWsProxy_windows.exe"

    @property
    def configured(self) -> bool:
        try:
            return self.exe.is_file() and self.exe.stat().st_size > 5 * 1024 * 1024
        except OSError:
            return False

    @property
    def running(self) -> bool:
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                return True
        return bool(self._find_processes())

    def _find_processes(self) -> list[int]:
        try:
            completed = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq TgWsProxy_windows.exe", "/FO", "CSV", "/NH"],
                capture_output=True,
                check=False,
                timeout=10,
            )
        except (OSError, subprocess.SubprocessError):
            return []
        found: list[int] = []
        for line in completed.stdout.decode("cp866", errors="replace").splitlines():
            parts = [part.strip('"') for part in line.split('","')]
            if len(parts) >= 2 and parts[0].lower() == "tgwsproxy_windows.exe":
                try:
                    found.append(int(parts[1]))
                except ValueError:
                    continue
        return found

    def link_from_config(self) -> str:
        """Ссылка из %APPDATA%\\TgWsProxy\\config.json (port + secret)."""
        appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        root = Path(appdata) / "TgWsProxy"
        try:
            text = (root / "config.json").read_text(encoding="utf-8", errors="replace")
            port_match = re.search(r'"port"\s*:\s*(\d{2,5})', text)
            secret_match = re.search(r'"secret"\s*:\s*"([0-9a-fA-F]{16,64})"', text)
            if secret_match:
                port = port_match.group(1) if port_match else "1443"
                secret = secret_match.group(1).lower()
                if not secret.startswith("dd"):
                    secret = "dd" + secret
                return f"tg://proxy?server=127.0.0.1&port={port}&secret={secret}"
        except OSError:
            pass
        try:
            lines = (root / "proxy.log").read_text(encoding="utf-8", errors="replace").splitlines()
            for line in reversed(lines[-400:]):
                match = re.search(r"tg://proxy\?[^\s\"']+", line)
                if match:
                    return match.group(0)
        except OSError:
            pass
        return ""

    def refresh_link(self) -> bool:
        link = self.link_from_config()
        if link and link != self.config.tg_link:
            self.config.tg_link = link
            self.journal.info(f"Ссылка Telegram: {link}")
            return True
        return False

    def download(self) -> tuple[bool, str]:
        self.tools_dir.mkdir(parents=True, exist_ok=True)
        target = self.tools_dir / "TgWsProxy_windows.exe"
        temporary = target.with_suffix(".download")
        try:
            request = urllib.request.Request(DOWNLOAD_URL, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=300) as response:
                expected = response.headers.get("Content-Length")
                data = response.read()
            if expected and int(expected) != len(data):
                return False, f"скачано {len(data)} из {expected} байт"
            if len(data) < 5 * 1024 * 1024:
                return False, "файл слишком маленький"
            temporary.write_bytes(data)
            try:
                digest = self._expected_sha()
            except Exception:  # noqa: BLE001
                digest = ""
            if digest and hashlib.sha256(data).hexdigest() != digest.replace("sha256:", "").lower():
                temporary.unlink(missing_ok=True)
                return False, "SHA-256 не совпал"
            if not digest:
                self.journal.warn("tg-ws-proxy: GitHub не отдал SHA-256 — проверен только размер")
            os.replace(temporary, target)
            self.config.tg_exe = str(target)
            self.journal.info(f"tg-ws-proxy скачан: {target} ({len(data) // (1024 * 1024)} МБ)")
            return True, ""
        except Exception as error:  # noqa: BLE001
            temporary.unlink(missing_ok=True)
            return False, str(error)

    @staticmethod
    def _expected_sha() -> str:
        request = urllib.request.Request(API_URL, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
        for asset in payload.get("assets", []):
            if asset.get("name", "").lower() == "tgwsproxy_windows.exe":
                digest = asset.get("digest") or ""
                if digest:
                    return digest
        return ""

    def start(self) -> tuple[bool, str]:
        if not self.configured:
            return False, "tg-ws-proxy не скачан: нажмите «Скачать»"
        if self.running:
            self.refresh_link()
            return True, ""
        previous_link = self.config.tg_link
        self.config.tg_link = ""
        creation = 0x08000000 if os.name == "nt" else 0
        try:
            process = subprocess.Popen(
                [str(self.exe)],
                cwd=str(self.exe.parent),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creation,
            )
        except OSError as error:
            self.config.tg_link = previous_link
            return False, str(error)
        with self._lock:
            self._process = process
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            time.sleep(0.25)
            if process.poll() is not None:
                self.config.tg_link = previous_link
                return False, f"процесс завершился (код {process.returncode})"
            if self._port_open() and self.refresh_link():
                break
        if not self.refresh_link():
            self.journal.warn("tg-ws-proxy запущен, но ссылка не найдена")
        self.journal.info("tg-ws-proxy запущен")
        return True, ""

    def _port_open(self) -> bool:
        try:
            with socket.create_connection(("127.0.0.1", self.config.tg_port or 1443), timeout=0.3):
                return True
        except OSError:
            return False

    def stop(self) -> None:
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
            try:
                subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, check=False, timeout=10)
            except (OSError, subprocess.SubprocessError):
                continue
        self.journal.info("tg-ws-proxy остановлен")

    def open_link(self) -> bool:
        link = self.config.tg_link or self.link_from_config()
        if not link:
            return False
        try:
            os.startfile(link)  # type: ignore[attr-defined]
            return True
        except OSError:
            return False

    def watchdog_tick(self) -> None:
        if not self.config.tg_watchdog or not self.configured:
            return
        if self.running:
            self.refresh_link()
            return
        self.journal.warn("Мост Telegram не работает — перезапускаю")
        threading.Thread(target=self.start, daemon=True).start()
