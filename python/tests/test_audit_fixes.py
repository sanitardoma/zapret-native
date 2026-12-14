"""Регрессии аудита 14.12.2026: стабильность, логика и скорость сканирования."""
from __future__ import annotations

import base64
import json
import os
import socket
import subprocess
import sys
import threading
import time
import types
from pathlib import Path
from urllib.parse import quote

import pytest

from zapret_py import (
    checks,
    components,
    killswitch,
    netinfo,
    refilter,
    scanner,
    traffic,
    tun,
    updateguard,
    vpn,
    winproc,
    xray,
)
from zapret_py.checks import CheckResult, SpeedResult
from zapret_py.config import Config, ConfigStore, normalize
from zapret_py.incy import Incy
from zapret_py.journal import Journal

# ---------------------------------------------------------------- сканер


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class _Event:
    """threading.Event с виртуальными часами: wait() двигает время."""

    def __init__(self, clock: _Clock) -> None:
        self.clock = clock
        self.flag = False

    def is_set(self) -> bool:
        return self.flag

    def set(self) -> None:
        self.flag = True

    def clear(self) -> None:
        self.flag = False

    def wait(self, timeout: float | None = None) -> bool:
        if not self.flag and timeout and timeout > 0:
            self.clock.now += timeout
        return self.flag


def test_scanner_warmup_stops_after_first_ready_probe(monkeypatch) -> None:
    clock = _Clock()
    scan = scanner.Scanner(types.SimpleNamespace(installed=True), Config(), Journal())
    scan._cancel = _Event(clock)  # type: ignore[assignment]
    monkeypatch.setattr(scanner, "time", types.SimpleNamespace(monotonic=clock))
    monkeypatch.setattr(scanner, "WARMUP_SECONDS", 3.0)
    monkeypatch.setattr(scanner, "WARMUP_PROBE", True)
    monkeypatch.setattr(scanner, "_probe_ready", lambda *a, **k: True)
    state, error = scan._wait_warmup([{"name": "t", "url": "https://example", "kind": "http"}])
    assert (state, error) == ("ok", "")
    assert clock.now < 1.0  # старые 3 с ожидания не тратятся


def test_scanner_warmup_aborts_when_process_died(monkeypatch) -> None:
    clock = _Clock()
    engine = types.SimpleNamespace(installed=True, our_pid=lambda: 0)
    scan = scanner.Scanner(engine, Config(), Journal())
    scan._cancel = _Event(clock)  # type: ignore[assignment]
    monkeypatch.setattr(scanner, "time", types.SimpleNamespace(monotonic=clock))
    monkeypatch.setattr(scanner, "WARMUP_SECONDS", 3.0)
    state, error = scan._wait_warmup([{"name": "t", "url": "https://example", "kind": "http"}])
    assert state == "dead"
    assert "winws2" in error
    assert clock.now == 0.0


def test_scan_cancel_during_dns_is_not_lost(monkeypatch) -> None:
    monkeypatch.setattr(scanner, "is_admin", lambda: True)
    engine = types.SimpleNamespace(installed=True)
    config = Config()
    config.presets = ["general.bat"]
    scan = scanner.Scanner(engine, config, Journal())

    def dns():
        scan.cancel()
        return True, "ok"

    monkeypatch.setattr(netinfo, "system_dns", dns)
    results = scan.scan()
    assert results == []
    assert scan.best == ""
    assert scan.cancelled is True
    assert "отмен" in scan.error.lower()
    assert scan.running is False


class _FlakyEngine:
    installed = True
    running = False

    def __init__(self) -> None:
        self.starts: list[str] = []
        self.stops = 0

    def start(self, preset: str):
        self.starts.append(preset)
        if preset == "bad.bat":
            raise OSError("boom")
        return True, ""

    def stop(self) -> None:
        self.stops += 1


def _easy_scan(monkeypatch, engine, config):
    monkeypatch.setattr(scanner, "is_admin", lambda: True)
    monkeypatch.setattr(netinfo, "system_dns", lambda: (True, "ok"))
    monkeypatch.setattr(scanner, "WARMUP_SECONDS", 0.0)
    monkeypatch.setattr(scanner, "measure_speed", lambda *a, **k: SpeedResult(mbps=0.0))
    return scanner.Scanner(engine, config, Journal())


def test_scan_survives_one_candidate_exception(monkeypatch) -> None:
    config = Config()
    config.presets = ["bad.bat", "good.bat"]
    config.scan_runs = 1
    config.targets = [{"name": "t", "url": "https://example", "kind": "http"}]
    engine = _FlakyEngine()
    monkeypatch.setattr(scanner, "run_checks",
                        lambda *a, **k: [CheckResult(name="t", ok=True, ms=10)])
    scan = _easy_scan(monkeypatch, engine, config)
    results = scan.scan()
    assert scan.best == "good.bat"
    assert len(results) == 2
    assert "boom" in results[0].error
    assert scan.error == ""


def test_scan_last_failed_run_does_not_hide_working_preset(monkeypatch) -> None:
    config = Config()
    config.presets = ["general.bat"]
    config.scan_runs = 2
    config.targets = [{"name": "t", "url": "https://example", "kind": "http"}]
    answers = iter([
        [CheckResult(name="t", ok=True, ms=10)],
        [CheckResult(name="t", ok=False, ms=10, cause="таймаут")],
    ])
    monkeypatch.setattr(scanner, "run_checks", lambda *a, **k: next(answers))
    scan = _easy_scan(monkeypatch, _FlakyEngine(), config)
    results = scan.scan()
    assert results[0].runs == 2
    assert results[0].ok == 1  # типичный (успешный) прогон, а не последний сорванный
    assert results[0].stability == 0.0
    assert results[0].score > 0
    assert scan.best == "general.bat"


def test_scan_speed_bonus_is_same_for_all_runs(monkeypatch) -> None:
    config = Config()
    config.presets = ["general.bat"]
    config.scan_runs = 2
    config.targets = [{"name": "t", "url": "https://example", "kind": "http"}]
    speeds: list[str] = []
    monkeypatch.setattr(scanner, "run_checks",
                        lambda *a, **k: [CheckResult(name="t", ok=True, ms=10)])

    def fake_speed(*a, **k):
        speeds.append("call")
        return SpeedResult(mbps=100.0)

    scan = _easy_scan(monkeypatch, _FlakyEngine(), config)
    monkeypatch.setattr(scanner, "measure_speed", fake_speed)
    results = scan.scan()
    assert speeds == ["call"]  # скорость по-прежнему меряем один раз
    assert results[0].mbps == 100.0
    # Бонус скорости применяется к обоим прогонам → одинаковые результаты
    # не выглядят «нестабильными» только из-за последнего раунда.
    assert results[0].stability == 1.0


def test_scanner_prioritises_current_and_general_candidates() -> None:
    config = Config()
    config.preset = "b.bat"
    config.presets = ["a.bat", "b.bat", "general.bat", "FAKE TLS AUTO.bat",
                      "ALT.bat", "SIMPLE.bat", "EXP.bat", "other.bat"]
    config.scan_candidates = 3
    scan = scanner.Scanner(types.SimpleNamespace(installed=True), config, Journal())
    assert scan._candidates(None) == ["b.bat", "general.bat", "FAKE TLS AUTO.bat"]
    assert scan._candidates(["z.bat", "z.bat", "a.bat"]) == ["z.bat", "a.bat"]


# ---------------------------------------------------------------- проверки


def test_ssl_contexts_are_cached() -> None:
    checks._SSL_CONTEXTS.clear()
    first = checks._make_context("12")
    assert checks._make_context("12") is first
    assert checks._make_context("13") is not first
    assert checks._make_context("неизвестно") is checks._make_context("auto")


def test_run_checks_isolates_bad_targets(monkeypatch) -> None:
    seen: list[str] = []

    def fake_http(name, url, timeout, tls_mode):
        seen.append(name)
        return CheckResult(name=name, ok=True, ms=1)

    monkeypatch.setattr(checks, "check_http", fake_http)
    results = checks.run_checks([
        {"name": "без URL", "kind": "http"},
        "это не цель",
        {"name": "ok", "url": "https://example.invalid", "kind": "http"},
    ], timeout=1, attempts=1, tls_mode="12")
    assert [item.ok for item in results] == [False, False, True]
    assert results[0].cause == "ошибка"
    assert results[1].cause == "ошибка"
    assert seen == ["ok"]


def test_system_dns_honours_timeout(monkeypatch) -> None:
    monkeypatch.setattr(netinfo, "_DNS_OK_CACHE", None)
    release = threading.Event()

    def slow(*args, **kwargs):
        release.wait(2.0)
        return [("ok",)]

    monkeypatch.setattr(socket, "getaddrinfo", slow)
    started = time.monotonic()
    try:
        ok, _text = netinfo.system_dns(timeout=0.1)
    finally:
        release.set()
    assert ok is False
    assert time.monotonic() - started < 0.8  # не ждём медленный резолвер


# ---------------------------------------------------------------- vpn/xray


def test_vpn_listening_ports_are_not_byteswapped() -> None:
    if os.name != "nt":
        pytest.skip("WinAPI GetExtendedTcpTable доступен только в Windows")
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    try:
        port = listener.getsockname()[1]
        assert vpn._listening_ports().get(port) == os.getpid()
    finally:
        listener.close()


def test_xray_parse_link_never_raises_on_garbage() -> None:
    assert xray.parse_link("vless://u@example.com:notaport#x") is None
    assert xray.parse_link("vmess://" + base64.b64encode(b"[]").decode()) is None
    assert xray.parse_link("ss://abc@example.com:bad") is None


def test_xray_subscription_skips_broken_lines() -> None:
    good = "vless://uuid@example.com:443?security=tls#A"
    broken = "vless://uuid@example.com:notaport#bad"
    servers = xray.parse_subscription(good + "\n" + broken + "\nvmess://W10=")
    assert len(servers) == 1 and servers[0]["host"] == "example.com"


def test_xray_shadowsocks_accepts_percent_encoded_userinfo() -> None:
    raw = base64.urlsafe_b64encode(b"aes-256-gcm:secret").decode()
    encoded = quote(raw, safe="")
    server = xray.parse_link(f"ss://{encoded}@example.com:8388#SS")
    assert server is not None
    assert server["method"] == "aes-256-gcm"
    assert server["password"] == "secret"
    assert server["port"] == 8388


def test_xray_start_rejects_foreign_listener(tmp_path, monkeypatch) -> None:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    try:
        port = listener.getsockname()[1]
        data = tmp_path / "xray"
        data.mkdir()
        (data / "xray.exe").write_bytes(b"MZ")
        config = types.SimpleNamespace(
            xray_exe="", xray_port=port, servers=[{"host": "example.com", "port": 443}],
            xray_server="",
        )
        client = xray.XrayClient(config, Journal(), tmp_path)
        ok, error = client.start()
        assert ok is False
        assert "занят" in error
        assert client._process is None
    finally:
        listener.close()


# ---------------------------------------------------------------- хранилище


def test_save_does_not_poison_backup_from_corrupt_main(tmp_path) -> None:
    path = tmp_path / "config.json"
    path.write_text("{ broken", encoding="utf-8")
    good = {"zapret_dir": "C:/good", "check_timeout": 7, "preset": "general.bat"}
    backup = path.with_suffix(".json.bak")
    backup.write_text(json.dumps(good), encoding="utf-8")
    store = ConfigStore(path)
    loaded = store.load()
    assert loaded.check_timeout == 7 and loaded.preset == "general.bat"
    store.save(Config(zapret_dir="C:/new"))
    assert json.loads(backup.read_text(encoding="utf-8")) == good
    assert json.loads(path.read_text(encoding="utf-8"))["zapret_dir"] == "C:/new"


@pytest.mark.parametrize("value", ["auto", "bad", None])
def test_normalize_survives_bad_mtu(value) -> None:
    config = Config()
    config.mtu = value
    assert normalize(config) is True
    assert config.mtu == 0


def test_normalize_repairs_scan_budget() -> None:
    config = Config()
    config.scan_budget_seconds = 5
    assert normalize(config) is True
    assert config.scan_budget_seconds == 600


class _FakeResponse:
    def __init__(self, chunks: list[bytes], length: int) -> None:
        self._chunks = list(chunks)
        self.headers = {"Content-Length": str(length)}

    def read(self, amount: int = -1) -> bytes:
        return self._chunks.pop(0) if self._chunks else b""

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_update_download_rejects_truncated_body(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(updateguard.urllib.request, "urlopen",
                        lambda *a, **k: _FakeResponse([b"abc"], 100))
    target = tmp_path / "app.exe"
    target.write_bytes(b"old")
    ok, error = updateguard.download("https://example.invalid/app.exe", str(target))
    assert ok is False
    assert "оборвана" in error
    assert target.read_bytes() == b"old"
    assert not (tmp_path / "app.exe.part").exists()


def test_stage_update_requires_sha256(tmp_path) -> None:
    target = tmp_path / "ZapretPython.exe"
    target.write_bytes(b"old")
    ok, error = updateguard.stage_update(
        "https://example.invalid/app.exe", str(target), expected_sha="")
    assert ok is False
    assert "SHA-256" in error
    assert target.read_bytes() == b"old"
    assert not (tmp_path / "ZapretPython.exe.new").exists()
    assert not (tmp_path / "apply-update.cmd").exists()


def test_corrupt_update_state_with_old_triggers_rollback(tmp_path) -> None:
    exe = tmp_path / "ZapretPython.exe"
    exe.write_bytes(b"new")
    (tmp_path / "ZapretPython.exe.old").write_bytes(b"old")
    (tmp_path / "update-state.json").write_text("{ broken", encoding="utf-8")
    assert updateguard.recover_on_start(str(exe), launch=False) == "rolled_back"
    script = (tmp_path / "rollback-update.cmd").read_text(encoding="cp866")
    assert script.index("if errorlevel 1 exit /b 1") < script.index("del ")


def test_record_boot_survives_corrupt_history(tmp_path) -> None:
    exe = tmp_path / "ZapretPython.exe"
    exe.write_bytes(b"x")
    (tmp_path / "boot-history.json").write_text(
        json.dumps({"times": ["bad", None, time.time()]}), encoding="utf-8")
    assert updateguard.record_boot(str(exe)) is False


def test_components_download_rejects_truncated_body(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(components.urllib.request, "urlopen",
                        lambda *a, **k: _FakeResponse([b"MZ"], 1_000_000))
    target = tmp_path / "tool.exe"
    target.write_bytes(b"old")
    with pytest.raises(OSError, match="оборвана"):
        components._download("https://example.invalid/tool.exe", target)
    assert target.read_bytes() == b"old"


def test_components_status_uses_real_installed_version(tmp_path) -> None:
    zapret = tmp_path / "zapret"
    zapret.mkdir()
    (zapret / "winws2.exe").write_bytes(b"MZ")
    (zapret / "service.bat").write_text("@echo off\nset LOCAL_VERSION=2.0.0\n",
                                         encoding="utf-8")
    components._remember_latest(tmp_path, "zapret", "2.0.0")
    tgws = tmp_path / "tgws"
    tgws.mkdir()
    (tgws / components.TGWS_ASSET).write_bytes(b"MZ")
    components._remember_latest(tmp_path, "tgws", "v1.2.22")
    items = {item["id"]: item for item in components.status(tmp_path)}
    assert items["zapret"]["version"] == "2.0.0"
    assert items["zapret"]["update_available"] is False
    assert items["tgws"]["version"] == "v1.2.22"
    assert items["tgws"]["update_available"] is False


def test_components_tun2socks_replacement_rolls_back(tmp_path, monkeypatch) -> None:
    directory = tmp_path / "tun"
    directory.mkdir()
    old_exe, old_dll = b"old-exe", b"old-dll"
    (directory / "tun2socks.exe").write_bytes(old_exe)
    (directory / "wintun.dll").write_bytes(old_dll)
    real = components._write_bytes
    failed: list[bool] = []

    def flaky(target, data):
        if target.name == "wintun.dll" and data == b"new-dll" and not failed:
            failed.append(True)
            raise OSError("dll занят")
        return real(target, data)

    monkeypatch.setattr(components, "_write_bytes", flaky)
    with pytest.raises(OSError, match="занят"):
        components._write_bundle(
            directory, {"tun2socks.exe": b"new-exe", "wintun.dll": b"new-dll"},
            components.TUN2SOCKS_FILES,
        )
    assert (directory / "tun2socks.exe").read_bytes() == old_exe
    assert (directory / "wintun.dll").read_bytes() == old_dll


# ---------------------------------------------------------------- сеть/UI


def test_tun_run_returns_error_on_subprocess_timeout(monkeypatch) -> None:
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="netsh", timeout=1)

    monkeypatch.setattr(tun.winproc, "run_hidden", timeout)
    code, text = tun._run(["netsh"])
    assert code != 0 and text


def test_tun_resolves_server_before_touching_routes(tmp_path, monkeypatch) -> None:
    folder = tmp_path / "tun"
    folder.mkdir()
    (folder / "tun2socks.exe").write_bytes(b"MZ")
    (folder / "wintun.dll").write_bytes(b"MZ")
    calls: list[tuple] = []
    monkeypatch.setattr(tun, "_adapter_exists", lambda: False)
    monkeypatch.setattr(tun, "physical_gateway",
                        lambda: {"alias": "Wi-Fi", "gateway": "192.168.1.1"})
    monkeypatch.setattr(tun, "resolve_host", lambda host: [])
    monkeypatch.setattr(tun, "_netsh", lambda *a, **k: calls.append(a) or (0, ""))
    monkeypatch.setattr(tun.winproc, "popen_hidden",
                        lambda *a, **k: pytest.fail("процесс не должен запускаться"))
    result = tun.start(tmp_path, socks_port=10818, server_host="vpn.invalid", elevated=True)
    assert result["ok"] is False
    assert "разрешить" in result["message"]
    assert calls == []


def test_tun_adds_anti_loop_before_default_route(tmp_path, monkeypatch) -> None:
    folder = tmp_path / "tun"
    folder.mkdir()
    (folder / "tun2socks.exe").write_bytes(b"MZ")
    (folder / "wintun.dll").write_bytes(b"MZ")
    calls: list[tuple] = []

    def fake_netsh(*arguments, timeout=20):
        calls.append(arguments)
        return 0, ""

    class FakeProcess:
        pid = 4242

    monkeypatch.setattr(tun, "_netsh", fake_netsh)
    monkeypatch.setattr(tun, "_wait_adapter", lambda timeout=tun.ADAPTER_WAIT: True)
    monkeypatch.setattr(tun, "physical_gateway",
                        lambda: {"alias": "Wi-Fi", "gateway": "192.168.1.1"})
    monkeypatch.setattr(tun, "resolve_host", lambda host: ["203.0.113.7"])
    monkeypatch.setattr(tun.winproc, "popen_hidden", lambda *a, **k: FakeProcess())
    monkeypatch.setattr(tun, "_alive", lambda pid: True)
    monkeypatch.setattr(tun, "_adapter_exists", lambda: False)
    monkeypatch.setattr(tun, "_route_exists", lambda prefix=tun.DEFAULT_PREFIX: True)
    result = tun.start(tmp_path, socks_port=10818, server_host="vpn.example", elevated=True)
    assert result["ok"] is True
    routes = [item for item in calls if "route" in item and "add" in item]
    anti = next(index for index, item in enumerate(routes) if "203.0.113.7/32" in item)
    default = next(index for index, item in enumerate(routes) if "0.0.0.0/0" in item)
    assert anti < default


def test_killswitch_survives_netsh_timeout(monkeypatch) -> None:
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="netsh", timeout=1)

    from zapret_py import winproc

    monkeypatch.setattr(winproc, "run_hidden", timeout)
    assert killswitch.active() is False
    assert killswitch.enable()[0] is False


def test_incy_stop_resets_port_cache(monkeypatch) -> None:
    client = Incy("C:/none/incy.exe", 10808)
    client._port_at = time.monotonic()
    client._port_value = True
    monkeypatch.setattr(client, "_processes", list)
    monkeypatch.setattr(client, "probe_port", lambda timeout=0.2: False)
    client.stop()
    assert client._port_value is False
    assert client._port_at == 0.0
    assert client.port_open() is False


def test_traffic_forgets_phantom_zapret_after_process_exit() -> None:
    clock = _Clock()
    frames = iter([
        {"vpn": None, "vpn_reason": "", "zapret": {"in": 100, "out": 0},
         "net": {"in": 0, "out": 0}},
        {"vpn": None, "vpn_reason": "", "zapret": {"in": 1000, "out": 0},
         "net": {"in": 0, "out": 0}},
        {"vpn": None, "vpn_reason": "", "zapret": None,
         "net": {"in": 0, "out": 0}},
    ])
    rates = traffic.Rates(clock=clock, sampler=lambda: next(frames))
    rates.update()
    clock.now += 0.5
    moved = rates.update()
    assert moved["zapret"]["measured"] is True
    clock.now += 0.5
    gone = rates.update()
    assert gone["zapret"] == {"in": None, "out": None, "measured": False}


def test_traffic_resets_measured_on_counter_restart() -> None:
    clock = _Clock()
    frames = iter([
        {"vpn": None, "vpn_reason": "", "zapret": {"in": 100, "out": 0},
         "net": {"in": 0, "out": 0}},
        {"vpn": None, "vpn_reason": "", "zapret": {"in": 1000, "out": 0},
         "net": {"in": 0, "out": 0}},
        {"vpn": None, "vpn_reason": "", "zapret": {"in": 20, "out": 0},
         "net": {"in": 0, "out": 0}},
    ])
    rates = traffic.Rates(clock=clock, sampler=lambda: next(frames))
    rates.update()
    clock.now += 0.5
    assert rates.update()["zapret"]["measured"] is True
    clock.now += 0.5
    restarted = rates.update()
    assert restarted["zapret"] == {"in": None, "out": None, "measured": False}


# ---------------------------------------------------------------- Re:filter / TUN / PID


def test_build_config_refilter_split_rules() -> None:
    server = {"host": "example.com", "port": 443, "protocol": "vless", "uuid": "u"}
    plain = xray.build_config(server, 10818)
    assert [rule["outboundTag"] for rule in plain["routing"]["rules"]] == ["api"]
    assert "sniffing" not in plain["inbounds"][0]
    split = xray.build_config(server, 10818, split_by_refilter=True)
    rules = split["routing"]["rules"]
    assert [rule["outboundTag"] for rule in rules] == ["api", "proxy", "direct"]
    assert rules[1]["domain"] == [refilter.route_rule()]
    assert rules[2]["network"] == "tcp,udp"
    assert split["outbounds"][0]["tag"] == "proxy"
    assert split["outbounds"][1]["tag"] == "direct"
    assert split["inbounds"][0]["sniffing"]["routeOnly"] is True


def test_xray_start_enables_refilter_split_when_file_installed(tmp_path, monkeypatch) -> None:
    data_dir = tmp_path / "xray"
    data_dir.mkdir()
    (data_dir / "xray.exe").write_bytes(b"MZ")
    server = {"host": "example.com", "port": 443, "protocol": "vless", "uuid": "u"}
    config = types.SimpleNamespace(
        xray_exe="", xray_port=10818, servers=[server], xray_server="",
        blocked_list_enabled=True,
    )
    client = xray.XrayClient(config, Journal(), tmp_path)
    calls: dict = {}

    def fake_ensure(root, auto_download=True):
        calls["ensure"] = (root, auto_download)
        return data_dir / refilter.FILE_NAME

    monkeypatch.setattr(refilter, "ensure", fake_ensure)
    state = {"allow_probe": False}
    monkeypatch.setattr(client, "probe", lambda timeout=1.0: state["allow_probe"])

    def fake_test_config(path, env=None):
        calls["test_env"] = env
        return True, ""

    monkeypatch.setattr(client, "test_config", fake_test_config)

    class FakeProcess:
        def poll(self):
            return None

    def fake_popen(arguments, **kwargs):
        calls["popen_env"] = kwargs.get("env")
        state["allow_probe"] = True
        return FakeProcess()

    monkeypatch.setattr(xray.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(xray.time, "sleep", lambda _seconds: None)
    ok, error = client.start()
    assert ok, error
    assert calls["ensure"] == (tmp_path, False)
    assert calls["test_env"]["XRAY_LOCATION_ASSET"] == str(data_dir)
    assert calls["popen_env"]["XRAY_LOCATION_ASSET"] == str(data_dir)
    written = json.loads((data_dir / "config.json").read_text(encoding="utf-8"))
    rules = written["routing"]["rules"]
    assert any(
        rule.get("domain") == [refilter.route_rule()] and rule.get("outboundTag") == "proxy"
        for rule in rules
    )
    assert rules[-1]["outboundTag"] == "direct"
    assert written["inbounds"][0]["sniffing"]["routeOnly"] is True


def test_tun_refuses_without_known_server_address(tmp_path, monkeypatch) -> None:
    folder = tmp_path / "tun"
    folder.mkdir()
    (folder / "tun2socks.exe").write_bytes(b"MZ")
    (folder / "wintun.dll").write_bytes(b"MZ")
    calls: list[tuple] = []
    monkeypatch.setattr(tun, "_netsh", lambda *a, **k: calls.append(a) or (0, ""))
    monkeypatch.setattr(tun, "_adapter_exists", lambda: False)
    monkeypatch.setattr(tun.winproc, "popen_hidden",
                        lambda *a, **k: pytest.fail("без anti-loop процесс не запускается"))
    result = tun.start(tmp_path, socks_port=10818, server_host="", elevated=True)
    assert result["ok"] is False
    assert "VPN-сервер" in result["message"]
    assert calls == []


def test_winproc_terminate_checks_name_on_held_handle() -> None:
    if os.name != "nt":
        pytest.skip("WinAPI OpenProcess доступен только в Windows")
    flags = 0x08000000
    process = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags,
    )
    try:
        name = Path(sys.executable).name
        assert winproc.terminate(process.pid, expected_names=("definitely-not-it.exe",)) is False
        assert process.poll() is None
        assert winproc.terminate(process.pid, expected_names=(name,)) is True
        process.wait(timeout=5)
        assert process.poll() is not None
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


def test_refilter_auto_prepare_downloads_and_restarts_xray(tmp_path, monkeypatch) -> None:
    from tests.test_webui import make_state

    state = make_state(tmp_path)
    calls: list[bool] = []
    target = tmp_path / "xray" / refilter.FILE_NAME

    def fake_ensure(root, auto_download=True):
        calls.append(auto_download)
        return None if not auto_download else target

    monkeypatch.setattr(refilter, "ensure", fake_ensure)
    monkeypatch.setattr(type(state.xray), "running", property(lambda self: True))
    restarted = threading.Event()
    monkeypatch.setattr(state.xray, "stop", lambda: None)

    def fake_start(server=None):
        restarted.set()
        return True, ""

    monkeypatch.setattr(state.xray, "start", fake_start)
    state.prepare_refilter_async()
    assert restarted.wait(2.0)
    assert calls == [False, True]
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and state._refilter_preparing:
        time.sleep(0.01)
    assert state._refilter_preparing is False


def test_config_store_blocks_save_when_main_unreadable(tmp_path, monkeypatch) -> None:
    path = tmp_path / "config.json"
    main_data = json.dumps({"zapret_dir": "C:/good", "check_timeout": 7}).encode("utf-8")
    path.write_bytes(main_data)
    path.with_suffix(".json.bak").write_bytes(main_data)
    store = ConfigStore(path)
    original = ConfigStore._read_json_result

    def fake(path_arg, attempts=6):
        if Path(path_arg) == path:
            return None, "unreadable"
        return original(path_arg, attempts)

    monkeypatch.setattr(ConfigStore, "_read_json_result", staticmethod(fake))
    loaded = store.load()
    assert loaded.check_timeout == 7  # из резервной копии
    before = path.read_bytes()
    with pytest.raises(OSError, match="не читается"):
        store.save(Config(zapret_dir="C:/new"))
    assert path.read_bytes() == before


def test_updateguard_logs_state_write_failures(tmp_path, monkeypatch) -> None:
    exe = tmp_path / "ZapretPython.exe"
    exe.write_bytes(b"x")
    monkeypatch.setattr(updateguard, "_write_json", lambda *a, **k: False)
    logs: list[str] = []
    assert updateguard.record_boot(str(exe), log=logs.append) is False
    assert any("Журнал запусков" in item for item in logs)
    (tmp_path / "update-state.json").write_text(
        json.dumps({"boots": 0, "previous": str(tmp_path / "old.exe")}), encoding="utf-8")
    logs.clear()
    assert updateguard.recover_on_start(str(exe), launch=False, log=logs.append) == "pending"
    assert any("update-state.json" in item for item in logs)
