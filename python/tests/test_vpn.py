"""Универсальный VPN: обнаружение прокси, режимы и действия интерфейса."""
from __future__ import annotations

import socket
import threading
import time
from pathlib import Path

from tests.test_webui import make_state
from zapret_py import vpn, webui
from zapret_py.config import Config


def socks_server() -> tuple[socket.socket, int, threading.Event]:
    server = socket.socket()
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(8)
    port = server.getsockname()[1]
    stop = threading.Event()

    def serve() -> None:
        while not stop.is_set():
            try:
                peer, _ = server.accept()
            except OSError:
                return
            with peer:
                try:
                    greeting = peer.recv(3)
                    if greeting[:2] == b"\x05\x01":
                        peer.sendall(b"\x05\x00")
                except OSError:
                    continue

    threading.Thread(target=serve, daemon=True).start()
    return server, port, stop


def http_server() -> tuple[socket.socket, int, threading.Event]:
    server = socket.socket()
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(8)
    port = server.getsockname()[1]
    stop = threading.Event()

    def serve() -> None:
        while not stop.is_set():
            try:
                peer, _ = server.accept()
            except OSError:
                return
            with peer:
                try:
                    peer.recv(64)
                    peer.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")
                except OSError:
                    continue

    threading.Thread(target=serve, daemon=True).start()
    return server, port, stop


def test_probe_detects_socks_and_http() -> None:
    server, port, stop = socks_server()
    try:
        assert vpn.probe_socks("127.0.0.1", port)
        assert vpn.probe("127.0.0.1", port)[0] == "socks5"
    finally:
        stop.set()
        server.close()
    server, port, stop = http_server()
    try:
        assert vpn.probe_http("127.0.0.1", port)
        assert vpn.probe("127.0.0.1", port)[0] == "http"
    finally:
        stop.set()
        server.close()


def test_detect_finds_extra_port() -> None:
    server, port, stop = socks_server()
    try:
        found = vpn.detect(extra_ports=[port], timeout=0.3)
        item = next((row for row in found if row["port"] == port), None)
        assert item is not None and item["kind"] == "socks5"
    finally:
        stop.set()
        server.close()


def test_config_normalises_vpn_fields() -> None:
    from zapret_py.config import normalize

    config = Config(vpn_provider="bogus", vpn_host="8.8.8.8", vpn_port=700000,
                    vpn_kind="quic")
    normalize(config)
    assert config.vpn_provider == "auto"
    assert config.vpn_host == "127.0.0.1"
    assert config.vpn_port == 65535
    assert config.vpn_kind == "socks5"


class _Xray:
    def __init__(self, running: bool):
        self.running = running


class _Incy:
    def __init__(self, running: bool):
        self.running = running


def test_resolve_modes() -> None:
    config = Config()
    assert vpn.resolve(config, xray=_Xray(True), detect_cache=[])["provider"] == "Xray"
    config.vpn_provider = "incy"
    assert vpn.resolve(config, incy=_Incy(True), detect_cache=[])["provider"] == "INCY"
    config.vpn_provider = "custom"
    config.vpn_port = 0
    info = vpn.resolve(config, detect_cache=[])
    assert not info["running"] and "порт" in info["note"]
    config.vpn_provider = "auto"
    config.vpn_port = 0
    info = vpn.resolve(config, detect_cache=[], timeout=0.1)
    assert info["source"] in ("none", "system")


def test_resolve_custom_proxy_running() -> None:
    server, port, stop = socks_server()
    try:
        config = Config(vpn_provider="custom", vpn_port=port)
        info = vpn.resolve(config, detect_cache=[], timeout=0.4)
        assert info["running"] and info["kind"] == "socks5"
        assert info["port"] == port
    finally:
        stop.set()
        server.close()


def test_ui_uses_universal_vpn(tmp_path: Path) -> None:
    server, port, stop = socks_server()
    try:
        state = make_state(tmp_path)
        state.config.vpn_provider = "custom"
        state.config.vpn_port = port
        state._vpn_candidates = []
        state._vpn_detected_at = time.time()
        state._cache.pop("vpn_info", None)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            info = state.vpn_info
            if info.get("running"):
                break
            time.sleep(0.05)
        assert state.vpn_running
        assert state.vpn_address == f"SOCKS5 127.0.0.1:{port}"
        state.screen = "vpn"
        page = webui.Api(state).render()["html"]
        assert "VPN-клиент" in page
        assert "Определить автоматически" in page
        assert f"127.0.0.1:{port}" in page
        # отключение чужого клиента не роняет программу, а объясняет ситуацию
        state.config.vpn_exe = ""
        assert "управляется" in state.toggle_vpn()
    finally:
        stop.set()
        server.close()


def test_set_provider_and_use_candidate(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    api = webui.Api(state)
    api.call("vpn_set_provider", ["custom"])
    assert state.config.vpn_provider == "custom"
    api.call("vpn_set_provider", ["bogus"])
    assert state.config.vpn_provider == "custom"
    state._vpn_candidates = [{"name": "v2rayN", "host": "127.0.0.1", "port": 10809,
                              "kind": "socks5", "latency_ms": 1.0, "exe": "v2rayn.exe",
                              "pid": 1, "source": "known"}]
    api.call("vpn_use", [0])
    assert state.config.vpn_port == 10809
    assert state.config.vpn_kind == "socks5"
    assert state.config.vpn_provider == "custom"


def test_diagnostics_shows_vpn_client(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    state.screen = "diagnostics"
    page = webui.Api(state).render()["html"]
    assert "VPN-клиент" in page
    assert "Порт VPN" in page


def test_tun_refuses_custom_vpn_without_known_server(tmp_path: Path, monkeypatch) -> None:
    """Без адреса VPN-сервера anti-loop /32 не построить — TUN не запускаем."""
    from zapret_py import tun

    state = make_state(tmp_path)
    monkeypatch.setattr(type(state), "elevated", property(lambda self: True))
    called: dict = {}

    def fake_start(root, socks_port=0, server_host="", elevated=False, journal=None):
        called.update(socks_port=socks_port, server_host=server_host)
        return {"ok": True, "message": "ok"}

    monkeypatch.setattr(tun, "start", fake_start)
    state._cache["vpn_info"] = (time.monotonic(), {
        "mode": "custom", "provider": "v2rayN", "host": "127.0.0.1", "port": 10809,
        "kind": "socks5", "running": True, "reachable": True, "source": "configured",
        "note": "", "latency_ms": 1.0, "exe": "", "pid": 0,
    })
    api = webui.Api(state)
    result = api.call("tun_toggle")
    assert "error" not in result
    assert called == {}
    assert any("TUN" in text for _stamp, _level, text in state.journal_rows())


def test_tun_uses_universal_vpn_for_xray(tmp_path: Path, monkeypatch) -> None:
    """Для Xray TUN берёт SOCKS-порт и адрес выбранного сервера."""
    from zapret_py import tun

    state = make_state(tmp_path)
    monkeypatch.setattr(type(state), "elevated", property(lambda self: True))
    state.config.servers = [{"name": "A", "host": "vpn.example", "port": 443}]
    state.config.xray_server = "A"
    called: dict = {}

    def fake_start(root, socks_port=0, server_host="", elevated=False, journal=None):
        called.update(socks_port=socks_port, server_host=server_host)
        return {"ok": True, "message": "ok"}

    monkeypatch.setattr(tun, "start", fake_start)
    state._cache["vpn_info"] = (time.monotonic(), {
        "mode": "auto", "provider": "Xray", "host": "127.0.0.1", "port": 10818,
        "kind": "socks5", "running": True, "reachable": True, "source": "xray",
        "note": "", "latency_ms": 1.0, "exe": "", "pid": 0,
    })
    api = webui.Api(state)
    result = api.call("tun_toggle")
    assert "error" not in result
    assert called == {"socks_port": 10818, "server_host": "vpn.example"}
