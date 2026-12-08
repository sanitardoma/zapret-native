"""Стресс-тесты: конкурентная запись, журнал, LAN-прокси, повторяемость скана."""
from __future__ import annotations

import base64
import json
import socket
import socketserver
import threading

import pytest

from zapret_py.checks import CheckResult, SpeedResult
from zapret_py.config import Config, ConfigStore
from zapret_py.health import ConfigHistory
from zapret_py.journal import Journal
from zapret_py.lanproxy import LanProxy
from zapret_py.scanner import Scanner


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class _EchoHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        while True:
            data = self.request.recv(4096)
            if not data:
                return
            self.request.sendall(data)


def test_config_concurrent_saves(tmp_path) -> None:
    store = ConfigStore(tmp_path / "config.json")
    errors: list[BaseException] = []

    def worker(index: int) -> None:
        try:
            for step in range(30):
                config = Config(zapret_dir=str(tmp_path))
                config.preset = f"p{index}-{step}"
                config.scan_runs = 1 + step % 3
                store.save(config)
                loaded = store.load()
                assert loaded.preset.startswith("p")
        except BaseException as error:  # noqa: BLE001
            errors.append(error)

    threads = [threading.Thread(target=worker, args=(index,)) for index in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors, f"ошибки конкурентной записи: {errors[:3]}"
    json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))


def test_journal_concurrent_writes(tmp_path) -> None:
    journal = Journal(tmp_path / "run.log")
    errors: list[BaseException] = []

    def worker(index: int) -> None:
        try:
            for step in range(150):
                journal.info(f"поток {index} шаг {step}")
        except BaseException as error:  # noqa: BLE001
            errors.append(error)

    threads = [threading.Thread(target=worker, args=(index,)) for index in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    assert len(journal.snapshot()) == Journal.LIMIT
    lines = (tmp_path / "run.log").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 12 * 150
    assert all(line.startswith(tuple("0123456789")) and " [info] " in line for line in lines)


def test_lan_proxy_concurrent_connections() -> None:
    echo = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _EchoHandler)
    echo.daemon_threads = True
    echo_thread = threading.Thread(target=echo.serve_forever, daemon=True)
    echo_thread.start()
    echo_port = echo.server_address[1]

    config = Config()
    config.lan_port = _free_port()
    proxy = LanProxy(config, Journal())
    started, error = proxy.start()
    assert started, error
    password = proxy.ensure_password()
    auth = base64.b64encode(f"{config.lan_user}:{password}".encode()).decode()
    failures: list[str] = []

    def worker(index: int) -> None:
        try:
            for step in range(6):
                use_auth = (index + step) % 2 == 0
                client = socket.create_connection(("127.0.0.1", config.lan_port), timeout=5)
                header = f"Proxy-Authorization: Basic {auth}\r\n" if use_auth else ""
                request = (
                    f"CONNECT 127.0.0.1:{echo_port} HTTP/1.1\r\n"
                    f"Host: 127.0.0.1:{echo_port}\r\n{header}\r\n"
                )
                client.sendall(request.encode())
                answer = client.recv(200)
                if use_auth:
                    if b"200 Connection Established" not in answer:
                        failures.append(f"auth: {answer[:40]!r}")
                    else:
                        client.sendall(b"ping")
                        if client.recv(16) != b"ping":
                            failures.append("эхо не вернулось")
                elif b"407" not in answer:
                    failures.append(f"без пароля ждали 407: {answer[:40]!r}")
                client.close()
        except BaseException as error:  # noqa: BLE001
            failures.append(f"{type(error).__name__}: {error}")

    threads = [threading.Thread(target=worker, args=(index,)) for index in range(16)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    proxy.stop()
    echo.shutdown()
    echo.server_close()
    assert not failures, f"сбои LAN-прокси: {failures[:5]}"


class _StubEngine:
    installed = True
    running = False

    def __init__(self) -> None:
        self.starts = 0
        self.stops = 0

    def start(self, preset: str):
        self.starts += 1
        return True, ""

    def stop(self) -> None:
        self.stops += 1


def test_scanner_repeated_cycles(monkeypatch) -> None:
    import zapret_py.scanner as scanner_module

    monkeypatch.setattr(scanner_module, "is_admin", lambda: True)
    monkeypatch.setattr(scanner_module, "WARMUP_SECONDS", 0)
    monkeypatch.setattr(
        scanner_module,
        "run_checks",
        lambda *args, **kwargs: [CheckResult(name="цель", ok=True, ms=20)],
    )
    monkeypatch.setattr(
        scanner_module,
        "measure_speed",
        lambda *args, **kwargs: SpeedResult(mbps=25.0, bytes=1000, seconds=1.0),
    )
    engine = _StubEngine()
    config = Config()
    config.presets = ["a.bat", "b.bat"]
    config.scan_runs = 1
    config.targets = [{"name": "цель", "url": "http://example", "kind": "http"}]
    original = config.preset
    scanner = Scanner(engine, config, Journal())
    for _ in range(40):
        results = scanner.scan()
        assert len(results) == 2
        assert scanner.best in {"a.bat", "b.bat"}
        assert config.preset == original
    assert engine.starts == 80
    assert engine.stops == 120, f"stop вызван {engine.stops} раз вместо 120"


def test_history_capture_limit(tmp_path) -> None:
    config_path = tmp_path / "config.json"
    config_path.write_text('{"lang": "ru"}', encoding="utf-8")
    history = ConfigHistory(tmp_path)
    for index in range(30):
        config_path.write_text(f'{{"lang": "ru", "step": {index}}}', encoding="utf-8")
        ConfigHistory._last_capture = 0
        history.capture(config_path)
    assert len(history.list()) <= ConfigHistory.LIMIT


def test_cli_repeated_status(tmp_path, capsys) -> None:
    from zapret_py.cli import main

    config = tmp_path / "config.json"
    for _ in range(10):
        code = main(["--config", str(config), "status"])
        assert code == 0
    capsys.readouterr()
