"""Регрессии дорожной карты: прогресс/история сканера, Xray, TUN, Re:filter, секреты."""
from __future__ import annotations

import json
import os
import socket
import threading
import time
import types

import pytest

from tests.test_audit_fixes import _easy_scan, _FlakyEngine
from tests.test_stability_jobs import wait_job
from tests.test_webui import make_state
from zapret_py import (
    blackbox,
    checks,
    health,
    scanhistory,
    scanner,
    support,
    traffic,
    vpn,
    webui,
    webui_screens,
    winproc,
    xray,
)
from zapret_py.checks import CheckResult
from zapret_py.config import (
    CURRENT_CONFIG_VERSION,
    Config,
    ConfigStore,
)
from zapret_py.journal import Journal


def test_run_checks_cancel_returns_quickly(monkeypatch) -> None:
    started = threading.Event()
    release = threading.Event()

    def slow_http(name, url, timeout, tls_mode):
        started.set()
        release.wait(2.0)
        return CheckResult(name=name, ok=False, cause="таймаут")

    monkeypatch.setattr(checks, "check_http", slow_http)
    cancel = threading.Event()
    box: dict = {}

    def worker() -> None:
        box["results"] = checks.run_checks(
            [{"name": "t", "url": "https://example.invalid"}],
            timeout=2, attempts=3, tls_mode="12", cancel=cancel,
        )

    thread = threading.Thread(target=worker)
    thread.start()
    assert started.wait(1.0)
    begin = time.monotonic()
    cancel.set()
    thread.join(timeout=1.0)
    try:
        assert not thread.is_alive()
        assert time.monotonic() - begin < 0.6
        assert box["results"][0].cause == "отменено"
    finally:
        release.set()
        time.sleep(0.05)


def test_run_checks_pre_cancelled(monkeypatch) -> None:
    called: list[str] = []
    monkeypatch.setattr(checks, "check_http",
                        lambda *a: called.append("x") or CheckResult(name="t", ok=True))
    cancel = threading.Event()
    cancel.set()
    results = checks.run_checks([{"name": "t", "url": "https://example.invalid"}],
                                1, 2, "12", cancel=cancel)
    assert called == []
    assert results[0].cause == "отменено"


def test_scanner_detail_events_and_failed_targets(monkeypatch) -> None:
    config = Config()
    config.presets = ["general.bat"]
    config.scan_runs = 1
    config.targets = [{"name": "ok", "url": "https://example", "kind": "http"}]
    scan = _easy_scan(monkeypatch, _FlakyEngine(), config)
    monkeypatch.setattr(scanner, "run_checks", lambda *a, **k: [
        CheckResult(name="ok", ok=True, ms=10),
        CheckResult(name="bad", ok=False, ms=20, cause="таймаут"),
    ])
    events: list[dict] = []
    results = scan.scan(detail=events.append)
    assert [item["stage"] for item in events] == [
        "запуск", "прогрев", "проверки", "скорость", "готово",
    ]
    assert all({"round", "rounds", "units_done", "units_total", "eta"} <= set(item)
               for item in events)
    assert events[-1]["units_done"] == 1 and events[-1]["units_total"] == 1
    assert events[-1]["eta"] == 0.0
    assert results[0].checks[1]["name"] == "bad"
    assert results[0].checks[1]["cause"] == "таймаут"
    assert "провалы: bad (таймаут)" in scan.journal.as_text()


def test_scan_history_ranking_and_trend() -> None:
    config = Config()
    fingerprint = "aa-bb-cc|192.168.1|8.8.8.8|1500"
    scanhistory.record(config, fingerprint, "good.bat", ok=4, total=4,
                       score=100_000, runs=2)
    scanhistory.record(config, fingerprint, "dead.bat", ok=0, total=4,
                       score=0, runs=2)
    assert scanhistory.order_candidates(
        ["cur.bat", "dead.bat", "unknown.bat", "good.bat"], config, fingerprint
    ) == ["cur.bat", "good.bat", "unknown.bat", "dead.bat"]
    scanhistory.record(config, fingerprint, "good.bat", ok=1, total=4,
                       score=25_000, runs=2)
    trend = scanhistory.trend(config, fingerprint, "good.bat")
    assert trend["degraded"] is True
    text = scanhistory.trend_text(trend)
    assert "деградация" in text and "100%" in text and "25%" in text
    config.preset = "cur.bat"
    config.presets = ["cur.bat", "dead.bat", "unknown.bat", "good.bat"]
    scan = scanner.Scanner(types.SimpleNamespace(installed=True), config, Journal())
    assert scan._candidates(None, fingerprint) == [
        "cur.bat", "good.bat", "unknown.bat", "dead.bat",
    ]


def test_scan_view_emits_detail_and_records_history(tmp_path, monkeypatch) -> None:
    from zapret_py import behaviors
    from zapret_py.scanner import ScanResult

    state = make_state(tmp_path)
    state.config.preset = "old.bat"
    state._cache["fingerprint"] = (time.monotonic(), "fp-roadmap")
    monkeypatch.setattr(behaviors, "network_name", lambda: "test-net")

    class _Scanner:
        best = "general.bat"
        error = ""
        cancelled = False
        got_fingerprint = ""

        def __init__(self):
            self.results = [ScanResult(
                preset="general.bat", ok=4, total=4, ping=20, mbps=50.0,
                runs=2, stability=1.0, score=100_000,
                checks=[{"name": "x", "ok": False, "cause": "таймаут"}],
            )]

        def scan(self, progress=None, detail=None, fingerprint=""):
            self.got_fingerprint = fingerprint
            if progress is not None:
                progress("general.bat", 1, 1)
            if detail is not None:
                detail({"stage": "проверки", "preset": "general.bat", "index": 1,
                        "total": 1, "round": 1, "rounds": 2, "units_done": 1,
                        "units_total": 2, "eta": 45.0})
            return self.results

        def cancel(self):
            return None

    fake = _Scanner()
    state.scanner = fake
    state.scan.running = True
    state.scan._run()
    assert fake.got_fingerprint == "fp-roadmap"
    assert state.config.scan_stats["fp-roadmap"]["general.bat"]["ratio"] == 1.0
    assert state.config.fingerprint_presets["fp-roadmap"] == "general.bat"
    assert state.config.scan_history[0]["failed"] == ["x"]
    assert state.scan.units_total == 2
    assert state.scan.eta_seconds == 45.0
    assert webui._format_eta(45.0) == "45 с"
    assert "провал" in webui.screens._scan_card(state)


def test_event_log_and_blackbox_report(tmp_path) -> None:
    events = blackbox.EventLog(maxlen=2)
    events.record("a", "ok", "one", 1.5)
    events.record("b", "error", "two", 2.5)
    events.record("c", "ok", "three", 3.5)
    snapshot = events.snapshot()
    assert [item["stage"] for item in snapshot] == ["b", "c"]
    assert any("3.5 мс" in line and "three" in line for line in events.lines())

    state = make_state(tmp_path)
    api = webui.Api(state)
    api.call("nav", ["settings"])
    assert any(item["stage"] == "action:nav" and item["status"] == "ok"
               for item in state.events.snapshot())

    def boom():
        raise RuntimeError("boom")

    api.act_boom = boom
    result = api.call("boom")
    assert "boom" in result.get("error", "")
    assert any(item["stage"] == "action:boom" and item["status"] == "error"
               for item in state.events.snapshot())
    path = webui._write_report(state, "blackbox")
    text = path.read_text(encoding="utf-8")
    assert "События с таймингами" in text and "action:boom" in text


def test_dpapi_config_secrets_and_report_redaction(tmp_path) -> None:
    from zapret_py import dpapi

    if not dpapi.protect("probe"):
        pytest.skip("DPAPI недоступен")
    path = tmp_path / "config.json"
    secret_link = "vless://secret-uuid@example.org:443?security=tls#SecretServer"
    secret_tg = "tg://proxy?server=secret&port=443&secret=abcdef"
    secret_sub = "https://sub.example/very-secret-token"
    config = Config()
    config.servers = [{"name": "S", "link": secret_link, "host": "example.org",
                       "port": 443, "uuid": "secret-uuid"}]
    config.tg_link = secret_tg
    config.xray_subscription_url = secret_sub
    config.vpn_args = "--token secret"
    store = ConfigStore(path)
    store.save(config)
    raw = path.read_text(encoding="utf-8")
    assert "secret_box" in raw
    for secret in ("secret-uuid", "very-secret-token", "--token secret", "tg://proxy"):
        assert secret not in raw
    loaded = store.load()
    assert loaded.servers == config.servers
    assert loaded.tg_link == secret_tg
    assert loaded.xray_subscription_url == secret_sub
    redacted = support.redact_config(raw)
    assert "secret-uuid" not in redacted and "very-secret-token" not in redacted
    state = make_state(tmp_path / "state")
    state.config.servers = config.servers
    state.config.tg_link = secret_tg
    report = webui._write_report(state, "blackbox")
    text = report.read_text(encoding="utf-8")
    assert "secret-uuid" not in text and "tg://proxy" not in text


def test_config_migration_v1_to_current(tmp_path) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({
        "config_version": 1, "zapret_dir": "C:/z", "preset": "general.bat",
        "scan_history": "broken", "best_presets": [],
    }), encoding="utf-8")
    store = ConfigStore(path)
    config = store.load()
    assert config.config_version == CURRENT_CONFIG_VERSION == 5
    assert config.scan_history == []
    assert config.best_presets == {}
    assert config.preset == "general.bat"
    assert any("1→2" in step for step in store.migrations)
    store.save(config)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["config_version"] == 5


def test_config_history_snapshot_before_save_and_restore(tmp_path, monkeypatch) -> None:
    state = make_state(tmp_path)
    state.config.preset = "old.bat"
    state.store.save(state.config)
    monkeypatch.setattr(health.ConfigHistory, "_last_capture", 0.0)
    state.config.preset = "new.bat"
    state.save()
    snapshots = health.ConfigHistory(state.data_dir).list()
    assert snapshots
    api = webui.Api(state)
    api.call("restore_snapshot", [0])
    assert state.config.preset == "old.bat"


def test_probe_server_and_failover(tmp_path, monkeypatch) -> None:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    try:
        port = listener.getsockname()[1]
        result = xray.probe_server({"host": "127.0.0.1", "port": port}, timeout=0.5)
        assert result["ok"] is True and result["latency_ms"] >= 0
    finally:
        listener.close()
    assert xray.probe_server({"host": "", "port": 0})["ok"] is False

    config = types.SimpleNamespace(
        servers=[{"name": "A", "host": "a"}, {"name": "B", "host": "b"}],
        xray_server="A", xray_auto_failover=True, xray_health={},
    )
    client = xray.XrayClient(config, Journal(), tmp_path)
    calls: list[str] = []
    monkeypatch.setattr(xray, "probe_server", lambda server, timeout=1.5: {
        "ok": server["name"] == "B", "latency_ms": 5,
        "error": "" if server["name"] == "B" else "недоступен",
    })

    def fake_start(server):
        calls.append(str(server.get("name")))
        return server.get("name") == "B", "fail"

    monkeypatch.setattr(client, "start", fake_start)
    ok, error = client.start_with_failover()
    assert ok, error
    assert calls == ["B"]
    assert config.xray_server == "B"
    assert config.xray_health["A"]["ok"] is False


def test_xray_health_job_switches_to_healthy_server(tmp_path, monkeypatch) -> None:
    state = make_state(tmp_path)
    state.config.servers = [{"name": "A", "host": "a"}, {"name": "B", "host": "b"}]
    state.config.xray_server = "A"
    monkeypatch.setattr(type(state.xray), "running", property(lambda self: True))
    monkeypatch.setattr(xray, "probe_servers", lambda servers, timeout=1.5: {
        "A": {"ok": False, "latency_ms": 0, "error": "timeout"},
        "B": {"ok": True, "latency_ms": 20, "error": ""},
    })
    calls: list[str] = []
    monkeypatch.setattr(state.xray, "stop", lambda: calls.append("stop"))
    monkeypatch.setattr(state.xray, "start_with_failover",
                        lambda server=None: calls.append("start:" + str(server.get("name")))
                        or (True, ""))
    assert state.start_xray_health_job() is True
    job = wait_job(state, "xray_health")
    assert job["ok"] is True
    assert state.config.xray_server == "B"
    assert "stop" in calls and "start:B" in calls
    assert state.config.xray_health_checked_at > 0


def test_xray_subscription_update_merges_servers(tmp_path, monkeypatch) -> None:
    state = make_state(tmp_path)
    url = "https://sub.example/list"
    state.config.xray_subscription_url = url
    state.config.servers = [
        {"name": "Manual", "link": "vless://manual", "host": "m"},
        {"name": "OldSub", "link": "vless://old", "host": "o", "subscription": url},
    ]
    fresh = [
        {"name": "New1", "link": "vless://new1", "host": "n1"},
        {"name": "DuplicateManual", "link": "vless://manual", "host": "m"},
    ]
    monkeypatch.setattr(xray, "fetch_subscription", lambda url, timeout=15.0: (fresh, ""))
    assert state.start_xray_subscription_update() is True
    job = wait_job(state, "xray_sub")
    assert job["ok"] is True
    names = [item["name"] for item in state.config.servers]
    assert names == ["Manual", "New1"]
    assert state.config.xray_subscription_updated_at > 0
    assert state.config.xray_subscription_url == url


def test_outbound_stats_are_parsed_and_rated() -> None:
    text = (
        'name: "inbound>>>socks>>>traffic>>>downlink" value: 1000\n'
        'name: "inbound>>>socks>>>traffic>>>uplink" value: 100\n'
        'name: "outbound>>>proxy>>>traffic>>>downlink" value: 700\n'
        'name: "outbound>>>proxy>>>traffic>>>uplink" value: 70\n'
        'name: "outbound>>>direct>>>traffic>>>downlink" value: 300\n'
        'name: "outbound>>>direct>>>traffic>>>uplink" value: 30\n'
    )
    assert traffic.parse_stats(text) == {"in": 1000, "out": 100}
    assert traffic.parse_outbound_stats(text) == {
        "proxy": {"in": 700, "out": 70}, "direct": {"in": 300, "out": 30},
    }
    clock = {"now": 0.0}
    frames = iter([
        {"vpn": None, "vpn_reason": "", "zapret": None, "net": {"in": 0, "out": 0},
         "outbounds": {"proxy": {"in": 100, "out": 10}}},
        {"vpn": None, "vpn_reason": "", "zapret": None, "net": {"in": 0, "out": 0},
         "outbounds": {"proxy": {"in": 600, "out": 60}, "direct": {"in": 300, "out": 30}}},
    ])
    rates = traffic.Rates(clock=lambda: clock["now"], sampler=lambda: next(frames))
    rates.update()
    clock["now"] += 1.0
    snap = rates.update()
    assert snap["outbounds"]["proxy"]["in"] == 500.0
    assert snap["outbounds"]["direct"]["in"] == 300.0
    assert "VPN" in webui_screens.outbound_text(snap)
    config = xray.build_config({"host": "example.com", "port": 443,
                                "protocol": "vless", "uuid": "u"})
    assert config["policy"]["system"]["statsOutboundDownlink"] is True


def test_tun_discovers_endpoints_for_third_party_client(tmp_path, monkeypatch) -> None:
    state = make_state(tmp_path)
    info = {"kind": "socks5", "port": 1080, "source": "configured",
            "pid": 0, "exe": "C:/fake/v2rayN.exe", "host": "127.0.0.1",
            "running": True, "provider": "v2rayN"}
    monkeypatch.setattr(winproc, "process_ids",
                        lambda names: {"v2rayn.exe": [4242]})
    monkeypatch.setattr(vpn, "remote_endpoints",
                        lambda pids, include_loopback=False: ["203.0.113.9"]
                        if 4242 in pids else [])
    assert state._tun_server_hosts(info) == "203.0.113.9"
    state._cache["vpn_info"] = (time.monotonic(), info)
    assert state.tun_block_reason == ""
    monkeypatch.setattr(vpn, "remote_endpoints", lambda *a, **k: [])
    state._cache.pop("tun_server_hosts", None)
    assert "не определён" in state.tun_block_reason


def test_remote_endpoints_reads_connected_peer() -> None:
    if os.name != "nt":
        pytest.skip("WinAPI GetExtendedTcpTable доступен только в Windows")
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    accepted = None
    try:
        client.connect(listener.getsockname())
        accepted, _addr = listener.accept()
        assert "127.0.0.1" in vpn.remote_endpoints([os.getpid()], include_loopback=True)
        assert "127.0.0.1" not in vpn.remote_endpoints([os.getpid()])
    finally:
        if accepted is not None:
            accepted.close()
        client.close()
        listener.close()


def test_refilter_schedule_status_and_job_guard(tmp_path, monkeypatch) -> None:
    from zapret_py import refilter as rf

    assert rf.due_for_update(tmp_path, 24) is True
    (tmp_path / "blocked-list.json").write_text(
        json.dumps({"last_attempt": time.time()}), encoding="utf-8")
    assert rf.due_for_update(tmp_path, 24) is False
    (tmp_path / "blocked-list.json").write_text(
        json.dumps({"last_attempt": time.time() - 2 * 3600}), encoding="utf-8")
    assert rf.due_for_update(tmp_path, 1) is True

    state = make_state(tmp_path / "state")
    state._cache["refilter"] = (time.monotonic(), {
        "installed": True, "count": 1234, "updated": time.time() - 3600,
        "enabled": True, "category": "REFILTER",
    })
    monkeypatch.setattr(type(state.xray), "running", property(lambda self: True))
    text = state.refilter_status_text()
    assert "1234 доменов" in text and "применён" in text

    calls: list[str] = []
    (tmp_path / "state" / "xray").mkdir(parents=True, exist_ok=True)
    (tmp_path / "state" / "xray" / "geosite-refilter.dat").write_bytes(b"x")
    monkeypatch.setattr(rf, "due_for_update", lambda root, hours=24: True)
    monkeypatch.setattr(state, "start_refilter_update_job",
                        lambda: calls.append("started") or True)
    assert state.maybe_refilter_update() is True
    state.config.refilter_auto_update = False
    assert state.maybe_refilter_update() is False
    assert calls == ["started"]


def test_scanner_survives_network_drop_and_recovers(monkeypatch) -> None:
    config = Config()
    config.presets = ["a.bat", "b.bat"]
    config.scan_runs = 2
    config.targets = [{"name": "t", "url": "https://example", "kind": "http"}]
    answers = iter([
        [CheckResult(name="t", ok=True, ms=10)],
        [CheckResult(name="t", ok=False, ms=10, cause="таймаут")],  # сеть пропала
        [CheckResult(name="t", ok=True, ms=10)],
        [CheckResult(name="t", ok=True, ms=10)],
    ])
    monkeypatch.setattr(scanner, "run_checks", lambda *a, **k: next(answers))
    scan = _easy_scan(monkeypatch, _FlakyEngine(), config)
    results = scan.scan()
    assert len(results) == 2
    assert any(item.runs == 2 for item in results)
    assert scan.best in {"a.bat", "b.bat"}


def test_scanner_reports_all_failed(monkeypatch) -> None:
    config = Config()
    config.presets = ["a.bat", "b.bat"]
    config.scan_runs = 1
    config.targets = [{"name": "t", "url": "https://example", "kind": "http"}]
    monkeypatch.setattr(scanner, "run_checks",
                        lambda *a, **k: [CheckResult(name="t", ok=False, cause="таймаут")])
    scan = _easy_scan(monkeypatch, _FlakyEngine(), config)
    results = scan.scan()
    assert scan.best == ""
    assert "не дал доступа" in scan.error
    assert all(not item.ok for item in results)
