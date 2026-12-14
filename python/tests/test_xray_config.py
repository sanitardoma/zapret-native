"""Xray: конфиг для reality, xhttp, ws+tls и flow (без реальных серверов)."""
from __future__ import annotations

from tests.test_webui import make_state
from zapret_py import webui, xray

REALITY = (
    "vless://11111111-2222-3333-4444-555555555555@203.0.113.10:443"
    "?encryption=none&security=reality&type=tcp&sni=example.com&fp=firefox"
    "&pbk=PUBLIC_KEY_TEST&sid=abcd1234&spx=%2F&headerType=none"
    "&flow=xtls-rprx-vision#%F0%9F%87%A9%F0%9F%87%AA%20Test"
)
XHTTP = (
    "vless://11111111-2222-3333-4444-555555555555@example.org:443"
    "?encryption=none&security=tls&type=xhttp&sni=example.org&fp=firefox"
    "&alpn=h2%2Chttp%2F1.1&path=%2Fassets%2F&host=example.org&mode=packet-up#XHTTP"
)
WS = (
    "vless://11111111-2222-3333-4444-555555555555@example.net:443"
    "?encryption=none&security=tls&type=ws&sni=example.net&fp=edge"
    "&alpn=http%2F1.1&path=%2Fws%2Fpath&host=example.net#WS"
)


def test_parse_reality_keeps_security_fields() -> None:
    server = xray.parse_link(REALITY)
    assert server is not None
    assert server["security"] == "reality"
    assert server["pbk"] == "PUBLIC_KEY_TEST"
    assert server["sid"] == "abcd1234"
    assert server["fp"] == "firefox"
    assert server["spx"] == "/"
    assert server["flow"] == "xtls-rprx-vision"
    assert server["network"] == "tcp"


def test_reality_config_has_reality_settings_and_flow() -> None:
    config = xray.build_config(xray.parse_link(REALITY), port=1080)
    outbound = config["outbounds"][0]
    stream = outbound["streamSettings"]
    assert stream["security"] == "reality"
    reality = stream["realitySettings"]
    assert reality["serverName"] == "example.com"
    assert reality["publicKey"] == "PUBLIC_KEY_TEST"
    assert reality["shortId"] == "abcd1234"
    assert reality["fingerprint"] == "firefox"
    assert reality["spiderX"] == "/"
    user = outbound["settings"]["vnext"][0]["users"][0]
    assert user["flow"] == "xtls-rprx-vision"
    assert user["id"].startswith("11111111")


def test_xhttp_config() -> None:
    config = xray.build_config(xray.parse_link(XHTTP), port=1080)
    stream = config["outbounds"][0]["streamSettings"]
    assert stream["network"] == "xhttp"
    assert stream["xhttpSettings"]["path"] == "/assets/"
    assert stream["xhttpSettings"]["host"] == "example.org"
    assert stream["xhttpSettings"]["mode"] == "packet-up"
    assert stream["tlsSettings"]["serverName"] == "example.org"
    assert stream["tlsSettings"]["fingerprint"] == "firefox"
    assert "h2" in stream["tlsSettings"]["alpn"]


def test_ws_tls_config() -> None:
    config = xray.build_config(xray.parse_link(WS), port=1080)
    stream = config["outbounds"][0]["streamSettings"]
    assert stream["network"] == "ws"
    assert stream["wsSettings"]["path"] == "/ws/path"
    assert stream["wsSettings"]["headers"]["Host"] == "example.net"
    assert stream["tlsSettings"]["fingerprint"] == "edge"
    assert stream["tlsSettings"]["alpn"] == ["http/1.1"]


def test_plain_tls_tcp_still_works() -> None:
    link = ("vless://11111111-2222-3333-4444-555555555555@example.com:443"
            "?encryption=none&security=tls&type=tcp&sni=example.com#Plain")
    config = xray.build_config(xray.parse_link(link), port=1080)
    stream = config["outbounds"][0]["streamSettings"]
    assert stream["network"] == "tcp"
    assert stream["security"] == "tls"
    assert stream["tlsSettings"]["serverName"] == "example.com"
    user = config["outbounds"][0]["settings"]["vnext"][0]["users"][0]
    assert "flow" not in user


def test_xray_use_switches_active_server(tmp_path, monkeypatch) -> None:
    state = make_state(tmp_path)
    state.config.servers = [{"name": "A", "host": "a", "uuid": "u"},
                            {"name": "B", "host": "b", "uuid": "u"}]
    state.config.xray_server = "A"
    calls: list[str] = []
    monkeypatch.setattr(type(state.xray), "running", property(lambda self: True))
    monkeypatch.setattr(state.xray, "stop", lambda: calls.append("stop"))
    monkeypatch.setattr(state.xray, "start",
                        lambda server=None: calls.append("start") or (True, ""))
    result = webui.Api(state).call("xray_use", ["B"])
    assert state.config.xray_server == "B"
    assert calls == ["stop", "start"]
    assert result.get("render") is True
