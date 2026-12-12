"""Xray-VPN: парсинг ссылок, подписки и генерация конфига."""
from __future__ import annotations

import base64
import json

from zapret_py import xray
from zapret_py.config import Config


def test_config_has_xray_fields() -> None:
    config = Config()
    assert config.xray_port == 10818
    assert config.servers == []


def test_parse_vless() -> None:
    link = ("vless://uuid-1@example.com:443?security=tls&type=ws&path=%2Fws"
            "&sni=example.com#Мой сервер")
    server = xray.parse_link(link)
    assert server is not None
    assert server["protocol"] == "vless"
    assert server["host"] == "example.com"
    assert server["port"] == 443
    assert server["network"] == "ws"
    assert server["path"] == "/ws"
    assert server["name"] == "Мой сервер"


def test_parse_vmess() -> None:
    payload = {"add": "1.2.3.4", "port": "8443", "id": "uuid", "aid": "0",
               "net": "ws", "tls": "tls", "ps": "VMess"}
    link = "vmess://" + base64.b64encode(json.dumps(payload).encode()).decode()
    server = xray.parse_link(link)
    assert server is not None
    assert server["protocol"] == "vmess"
    assert server["host"] == "1.2.3.4"
    assert server["port"] == 8443


def test_parse_trojan() -> None:
    server = xray.parse_link("trojan://pass@example.com:443?security=tls#T")
    assert server is not None
    assert server["protocol"] == "trojan"
    assert server["password"] == "pass"


def test_parse_shadowsocks() -> None:
    credentials = base64.urlsafe_b64encode(b"aes-256-gcm:secret").decode().rstrip("=")
    server = xray.parse_link(f"ss://{credentials}@example.com:8388#SS")
    assert server is not None
    assert server["protocol"] == "ss"
    assert server["method"] == "aes-256-gcm"
    assert server["password"] == "secret"


def test_parse_subscription_base64() -> None:
    links = "vless://uuid@example.com:443?security=tls#A\nvless://uuid@example.org:443#B"
    encoded = base64.b64encode(links.encode()).decode()
    servers = xray.parse_subscription(encoded)
    assert len(servers) == 2
    assert {item["host"] for item in servers} == {"example.com", "example.org"}


def test_build_config_vless() -> None:
    server = xray.parse_link("vless://uuid@example.com:443?security=tls&type=ws&path=/ws#A")
    assert server is not None
    config = xray.build_config(server, 10818)
    assert config["inbounds"][0]["port"] == 10818
    outbound = config["outbounds"][0]
    assert outbound["protocol"] == "vless"
    assert outbound["settings"]["vnext"][0]["address"] == "example.com"
    assert outbound["streamSettings"]["network"] == "ws"
    assert outbound["streamSettings"]["security"] == "tls"

def test_home_diagram_has_xray() -> None:
    from zapret_py import webui

    state = webui._demo_state("home")
    html = webui._render_screen(state)
    assert "Xray" in html
    assert "VPN" in html

def test_home_parity_schema() -> None:
    from zapret_py import webui

    state = webui._demo_state("home")
    html = webui._render_screen(state)
    assert "Схема подключения" in html
    assert "Проверить всё" in html
    assert "настройки правлены вручную" in html
    assert "TUN" in html