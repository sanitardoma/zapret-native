"""Xray-VPN: импорт ссылок/подписок и локальный SOCKS5 (паритет с bypass-tray)."""
from __future__ import annotations

import base64
import concurrent.futures
import json
import os
import re
import socket
import subprocess
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

USER_AGENT = "ZapretPy/4.2"
RELEASE_API = "https://api.github.com/repos/XTLS/Xray-core/releases/latest"
DEFAULT_PORT = 10818
#: Порт локального API Xray (StatsService).
STATS_PORT = 10085


def _b64(text: str) -> str:
    # Убираем мусор до декодирования: иначе будущие версии Python начнут
    # отвергать или предупреждать на не-base64 символах в чужих ссылках.
    clean = re.sub(r"[^A-Za-z0-9+/=_-]", "", str(text or "").strip())
    clean = clean.replace("-", "+").replace("_", "/")
    clean += "=" * (-len(clean) % 4)
    return base64.b64decode(clean, validate=False).decode("utf-8", errors="replace")


def _stream(network: str, security: str, host: str, path: str = "",
            sni: str = "", service: str = "", *, fp: str = "", pbk: str = "",
            sid: str = "", spx: str = "", alpn: str = "",
            mode: str = "", header_type: str = "") -> dict:
    """streamSettings для Xray, включая reality/xhttp (раньше они терялись)."""
    network = (network or "tcp").lower()
    stream: dict = {"network": network}
    if security == "reality":
        reality = {
            "serverName": sni or host,
            "fingerprint": fp or "chrome",
            "publicKey": pbk,
            "shortId": sid or "",
        }
        if spx:
            reality["spiderX"] = spx
        stream["security"] = "reality"
        stream["realitySettings"] = reality
    elif security == "tls":
        tls: dict = {"serverName": sni or host}
        if fp:
            tls["fingerprint"] = fp
        if alpn:
            tls["alpn"] = [item for item in alpn.replace(" ", "").split(",") if item]
        stream["security"] = "tls"
        stream["tlsSettings"] = tls
    if network == "ws":
        headers = {"Host": host} if host else {}
        stream["wsSettings"] = {"path": path or "/", "headers": headers}
    elif network == "xhttp":
        xhttp: dict = {"path": path or "/"}
        if host or sni:
            xhttp["host"] = host or sni
        if mode:
            xhttp["mode"] = mode
        stream["xhttpSettings"] = xhttp
    elif network == "grpc":
        stream["grpcSettings"] = {"serviceName": service or path or ""}
    elif network == "http" and header_type == "http":
        stream["httpSettings"] = {"path": path or "/", "host": [host] if host else []}
    return stream


def _safe_port(value, default: int = 443) -> int | None:
    try:
        port = int(value or default)
    except (TypeError, ValueError):
        return None
    return port if 0 < port < 65536 else None


def _url_port(parsed, default: int = 443) -> int | None:
    try:
        value = parsed.port
    except ValueError:
        return None
    if value is None:
        return default
    return value if 0 < value < 65536 else None


def probe_server(server: dict, timeout: float = 1.5) -> dict:
    """Быстрая проверка доступности VPN-сервера: TCP-соединение и задержка."""
    started = time.perf_counter()
    host = str(server.get("host") or "").strip() if isinstance(server, dict) else ""
    try:
        port = int(server.get("port") or 443) if isinstance(server, dict) else 0
    except (TypeError, ValueError):
        port = 0
    if not host or not (0 < port < 65536):
        return {"ok": False, "latency_ms": 0, "error": "не задан адрес или порт",
                "at": time.time()}
    try:
        with socket.create_connection((host, port), timeout=timeout):
            latency = int((time.perf_counter() - started) * 1000)
        return {"ok": True, "latency_ms": latency, "error": "", "at": time.time()}
    except OSError as error:
        return {"ok": False, "latency_ms": 0, "error": str(error) or "недоступен",
                "at": time.time()}


def probe_servers(servers: list[dict], timeout: float = 1.5) -> dict[str, dict]:
    """Проверить все серверы параллельно: имя → результат probe_server."""
    items = [item for item in servers if isinstance(item, dict)]
    if not items:
        return {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(items))) as pool:
        results = list(pool.map(lambda item: probe_server(item, timeout), items))
    return {str(item.get("name") or f"сервер {index + 1}"): result
            for index, (item, result) in enumerate(zip(items, results, strict=True))}


def parse_link(link: str) -> dict | None:
    """Безопасная обёртка: одна битая ссылка возвращает None, не исключение."""
    try:
        return _parse_link(link)
    except Exception:  # noqa: BLE001 - разбор чужой строки не должен ронять импорт
        return None


def _parse_link(link: str) -> dict | None:
    """Разобрать vless://, vmess://, trojan:// или ss:// в нормализованный сервер."""
    raw = str(link or "").strip()
    if not raw:
        return None
    if raw.startswith("vmess://"):
        try:
            data = json.loads(_b64(raw[8:]))
        except (ValueError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict):
            return None
        host = str(data.get("add") or "")
        port = _safe_port(data.get("port"))
        if port is None:
            return None
        try:
            alter_id = int(data.get("aid") or 0)
        except (TypeError, ValueError):
            alter_id = 0
        name = str(data.get("ps") or host)
        return {"name": name, "link": raw, "protocol": "vmess", "host": host, "port": port,
                "uuid": str(data.get("id") or ""), "alter_id": alter_id,
                "network": str(data.get("net") or "tcp"), "security": str(data.get("tls") or ""),
                "sni": str(data.get("sni") or ""), "path": str(data.get("path") or ""),
                "host_header": str(data.get("host") or "")}
    parsed = urlparse(raw)
    if parsed.scheme not in ("vless", "trojan", "ss"):
        return None
    name = unquote(parsed.fragment or parsed.hostname or "")
    query = parse_qs(parsed.query)
    security = (query.get("security", [""])[0] or "").lower()
    network = (query.get("type", ["tcp"])[0] or "tcp").lower()
    sni = query.get("sni", [""])[0] or query.get("peer", [""])[0]
    path = query.get("path", [""])[0]
    host_header = query.get("host", [""])[0]
    if parsed.scheme == "vless":
        port = _url_port(parsed)
        if port is None:
            return None
        return {"name": name, "link": raw, "protocol": "vless", "host": parsed.hostname or "",
                "port": port, "uuid": unquote(parsed.username or ""),
                "network": network, "security": security, "sni": sni, "path": path,
                "host_header": host_header, "flow": query.get("flow", [""])[0],
                "fp": query.get("fp", [""])[0], "pbk": query.get("pbk", [""])[0],
                "sid": query.get("sid", [""])[0], "spx": query.get("spx", [""])[0],
                "alpn": query.get("alpn", [""])[0], "mode": query.get("mode", [""])[0],
                "header_type": query.get("headerType", [""])[0]}
    if parsed.scheme == "trojan":
        port = _url_port(parsed)
        if port is None:
            return None
        return {"name": name, "link": raw, "protocol": "trojan", "host": parsed.hostname or "",
                "port": port, "password": unquote(parsed.username or ""),
                "network": network, "security": security or "tls", "sni": sni, "path": path,
                "host_header": host_header,
                "fp": query.get("fp", [""])[0], "pbk": query.get("pbk", [""])[0],
                "sid": query.get("sid", [""])[0], "spx": query.get("spx", [""])[0],
                "alpn": query.get("alpn", [""])[0], "mode": query.get("mode", [""])[0],
                "header_type": query.get("headerType", [""])[0]}
    # Shadowsocks: SIP002 или base64(method:password@host:port)
    if parsed.username and parsed.hostname:
        credentials = _b64(unquote(parsed.username))
        method, _, password = credentials.partition(":")
        host, port = parsed.hostname, _url_port(parsed, 8388)
    else:
        decoded = _b64(unquote(parsed.netloc))
        method, _, rest = decoded.partition(":")
        password, _, address = rest.partition("@")
        host, _, port_text = address.rpartition(":")
        port = _safe_port(port_text, 8388)
    if not host or port is None:
        return None
    return {"name": name, "link": raw, "protocol": "ss", "host": host, "port": port,
            "method": method, "password": password, "network": "tcp", "security": ""}


def parse_subscription(text: str) -> list[dict]:
    """Ссылки из подписки: строки или base64-блок."""
    content = str(text or "").strip()
    if not content:
        return []
    if "://" not in content:
        try:
            content = _b64(content)
        except Exception:  # noqa: BLE001 - не base64 и не ссылки
            return []
    result = []
    for line in content.replace("\r", "\n").split("\n"):
        server = parse_link(line.strip())
        if server and server["host"]:
            result.append(server)
    return result


def fetch_subscription(url: str, timeout: float = 15.0) -> tuple[list[dict], str]:
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
    except Exception as error:  # noqa: BLE001
        return [], str(error)
    try:
        servers = parse_subscription(body)
    except Exception as error:  # noqa: BLE001 - битая подписка не роняет задачу
        return [], str(error)
    return servers, "" if servers else "в подписке нет ссылок"


def build_config(server: dict, port: int = DEFAULT_PORT, *,
                 split_by_refilter: bool = False) -> dict:
    """Конфиг Xray: SOCKS5 на localhost + выбранный outbound.

    ``split_by_refilter=True`` включает сплит: домены из списка Re:filter идут
    через VPN-outbound ``proxy``, остальной трафик — напрямую (``direct``).
    Без файла списка/при выключенном тумблере поведение прежнее — весь трафик
    через VPN.
    """
    host = str(server.get("host") or "")
    server_port = int(server.get("port") or 443)
    protocol = str(server.get("protocol") or "vless")
    stream = _stream(
        str(server.get("network") or "tcp"), str(server.get("security") or ""),
        str(server.get("host_header") or server.get("sni") or host),
        str(server.get("path") or ""), str(server.get("sni") or ""),
        str(server.get("path") or ""),
        fp=str(server.get("fp") or ""), pbk=str(server.get("pbk") or ""),
        sid=str(server.get("sid") or ""), spx=str(server.get("spx") or ""),
        alpn=str(server.get("alpn") or ""), mode=str(server.get("mode") or ""),
        header_type=str(server.get("header_type") or ""))
    if protocol == "vless":
        user: dict = {"id": server.get("uuid", ""), "encryption": "none"}
        flow = str(server.get("flow") or "")
        if flow:
            user["flow"] = flow
        outbound = {"protocol": "vless", "settings": {"vnext": [{
            "address": host, "port": server_port, "users": [user]}]},
            "streamSettings": stream}
    elif protocol == "vmess":
        outbound = {"protocol": "vmess", "settings": {"vnext": [{
            "address": host, "port": server_port,
            "users": [{"id": server.get("uuid", ""), "alterId": int(server.get("alter_id") or 0),
                       "security": "auto"}]}]}, "streamSettings": stream}
    elif protocol == "trojan":
        outbound = {"protocol": "trojan", "settings": {"servers": [{
            "address": host, "port": server_port, "password": server.get("password", "")}]},
            "streamSettings": stream}
    else:
        outbound = {"protocol": "shadowsocks", "settings": {"servers": [{
            "address": host, "port": server_port, "method": server.get("method", "aes-256-gcm"),
            "password": server.get("password", "")}]}, "streamSettings": stream}
    outbound = {"tag": "proxy", **outbound}
    socks_inbound: dict = {
        "port": port, "listen": "127.0.0.1", "protocol": "socks",
        "settings": {"auth": "noauth", "udp": True},
    }
    rules = [{"type": "field", "inboundTag": ["api"], "outboundTag": "api"}]
    if split_by_refilter:
        # Клиенты часто присылают в SOCKS уже IP, а не имя: сниффинг домена
        # нужен, чтобы правило списка всё равно сработало. routeOnly не меняет
        # адрес назначения, только помогает маршрутизации.
        socks_inbound["sniffing"] = {
            "enabled": True, "destOverride": ["http", "tls", "quic"],
            "routeOnly": True,
        }
        from . import refilter

        rules.extend([
            {"type": "field", "domain": [refilter.route_rule()],
             "outboundTag": "proxy"},
            {"type": "field", "network": "tcp,udp", "outboundTag": "direct"},
        ])
    return {
        "log": {"loglevel": "warning"},
        "api": {"tag": "api", "services": ["StatsService"]},
        "stats": {},
        "policy": {"system": {"statsInboundUplink": True,
                              "statsInboundDownlink": True,
                              "statsOutboundUplink": True,
                              "statsOutboundDownlink": True}},
        "inbounds": [
            socks_inbound,
            {"listen": "127.0.0.1", "port": STATS_PORT, "protocol": "dokodemo-door",
             "settings": {"address": "127.0.0.1"}, "tag": "api"},
        ],
        "outbounds": [outbound, {"protocol": "freedom", "tag": "direct"}],
        "routing": {"rules": rules},
    }


class XrayClient:
    def __init__(self, config, journal, data_dir) -> None:
        self.config = config
        self.journal = journal
        self.data_dir = Path(data_dir) / "xray"
        self._process: subprocess.Popen[bytes] | None = None

    @property
    def exe_path(self) -> str:
        configured = str(getattr(self.config, "xray_exe", "") or "")
        if configured and Path(configured).is_file():
            return configured
        candidate = self.data_dir / "xray.exe"
        return str(candidate) if candidate.is_file() else ""

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def probe(self, timeout: float = 1.0) -> bool:
        port = int(getattr(self.config, "xray_port", DEFAULT_PORT) or DEFAULT_PORT)
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=timeout):
                return True
        except OSError:
            return False

    def download(self) -> tuple[bool, str]:
        try:
            request = urllib.request.Request(RELEASE_API, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=30) as response:
                release = json.loads(response.read().decode("utf-8"))
            asset = next((item for item in release.get("assets", [])
                          if "windows-64" in str(item.get("name", "")).lower()
                          and str(item.get("name", "")).lower().endswith(".zip")), None)
            if not asset:
                return False, "в релизе Xray нет windows-64 zip"
            with urllib.request.urlopen(urllib.request.Request(
                    asset["browser_download_url"], headers={"User-Agent": USER_AGENT}),
                    timeout=180) as response:
                payload = response.read()
            self.data_dir.mkdir(parents=True, exist_ok=True)
            temporary = Path(tempfile.gettempdir()) / "xray-windows.zip"
            temporary.write_bytes(payload)
            with zipfile.ZipFile(temporary) as archive:
                member = next((name for name in archive.namelist()
                               if name.lower().endswith("xray.exe")), "")
                if not member:
                    return False, "в архиве нет xray.exe"
                target = self.data_dir / "xray.exe"
                target.write_bytes(archive.read(member))
            self.config.xray_exe = str(self.data_dir / "xray.exe")
            self.journal.info(f"Xray скачан: {self.config.xray_exe}")
            return True, str(self.config.xray_exe)
        except Exception as error:  # noqa: BLE001
            return False, str(error)

    def start(self, server: dict | None = None) -> tuple[bool, str]:
        if self.running:
            return True, ""
        server = server or self._server()
        if not server:
            return False, "не выбран сервер Xray"
        exe = self.exe_path
        if not exe:
            return False, "Xray не скачан — нажмите «Скачать Xray»"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        config_path = self.data_dir / "config.json"
        port = int(getattr(self.config, "xray_port", DEFAULT_PORT) or DEFAULT_PORT)
        if self.probe(0.2):
            return False, (
                f"порт 127.0.0.1:{port} уже занят (возможно, остался старый Xray) — "
                "остановите его или укажите другой порт"
            )
        split = False
        if bool(getattr(self.config, "blocked_list_enabled", True)):
            try:
                from . import refilter

                # Только проверка уже скачанного файла: скачивание — отдельной
                # кнопкой, чтобы запуск VPN не блокировался сетью.
                split = refilter.ensure(self.data_dir.parent, auto_download=False) is not None
            except Exception as error:  # noqa: BLE001 - список не критичен для запуска
                self.journal.warn("Re:filter: список не проверен: " + str(error))
                split = False
        env = dict(os.environ)
        if split:
            env["XRAY_LOCATION_ASSET"] = str(self.data_dir)
        else:
            env = None  # type: ignore[assignment]
        config_path.write_text(
            json.dumps(build_config(server, port, split_by_refilter=split),
                       ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        ok, message = self.test_config(str(config_path), env=env)
        if not ok:
            return False, "конфиг Xray отклонён: " + message
        flags = 0x08000000 if os.name == "nt" else 0
        try:
            self._process = subprocess.Popen(
                [exe, "run", "-c", str(config_path)], creationflags=flags,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env=env,
            )
        except OSError as error:
            return False, str(error)
        for _ in range(16):
            # Сначала живой ли наш процесс: чужой/осиротевший слушатель на
            # порту не должен выдаваться за успешный запуск нового Xray.
            if self._process is None or self._process.poll() is not None:
                self._process = None
                return False, "Xray завершился при запуске"
            if self.probe(0.4):
                self.journal.info(f"Xray запущен: SOCKS5 127.0.0.1:{port}")
                if split:
                    self.journal.info(
                        "Xray: маршрутизация по списку Re:filter — домены списка через VPN, "
                        "остальное напрямую"
                    )
                return True, ""
            time.sleep(0.5)
        self.stop()
        return False, "Xray не открыл SOCKS-порт"

    def start_with_failover(self, server: dict | None = None) -> tuple[bool, str]:
        """Запустить Xray, при недоступном сервере перебрать резервные."""
        servers = [item for item in (getattr(self.config, "servers", None) or [])
                   if isinstance(item, dict)]
        preferred = server or self._server()
        if not bool(getattr(self.config, "xray_auto_failover", True)):
            return self.start(preferred)
        ordered: list[dict] = []
        if preferred is not None:
            ordered.append(preferred)
        health = getattr(self.config, "xray_health", None)
        health = health if isinstance(health, dict) else {}

        def priority(item: dict) -> tuple[int, int]:
            entry = health.get(str(item.get("name") or ""))
            if isinstance(entry, dict) and "ok" in entry:
                return (0 if entry.get("ok") else 2,
                        int(entry.get("latency_ms") or 9999))
            return 1, 9999

        preferred_name = str(preferred.get("name") or "") if preferred else ""
        rest = [item for item in servers
                if str(item.get("name") or "") != preferred_name]
        rest.sort(key=priority)
        ordered.extend(rest)
        if not ordered:
            return False, "не выбран сервер Xray"
        errors: list[str] = []
        for index, candidate in enumerate(ordered):
            name = str(candidate.get("name") or f"сервер {index + 1}")
            # При нескольких серверах сначала быстро проверяем TCP, чтобы не
            # ждать 8 секунд запуска заведомо мёртвого кандидата. Единственный
            # сервер запускаем как обычно — probe мог быть заблокирован DPI.
            if len(ordered) > 1:
                probe = probe_server(candidate, timeout=1.2)
                health[name] = probe
                self.config.xray_health = health
                if not probe.get("ok"):
                    errors.append(f"{name}: {probe.get('error') or 'недоступен'}")
                    continue
            ok, error = self.start(candidate)
            if ok:
                self.config.xray_server = name
                return True, ""
            errors.append(f"{name}: {error}")
        return False, "; ".join(errors) or "не удалось запустить Xray"

    def test_config(self, path: str, env: dict | None = None) -> tuple[bool, str]:
        """`xray -test`: проверка конфига до запуска (без окна консоли)."""
        exe = self.exe_path
        if not exe:
            return True, ""
        from . import winproc

        try:
            completed = winproc.run_hidden([exe, "run", "-test", "-c", path],
                                           timeout=30, env=env)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            return True, str(error)
        output = ((completed.stdout or b"") + (completed.stderr or b"")).decode(
            "utf-8", "replace")
        if int(completed.returncode or 0) == 0:
            return True, ""
        return False, output[-400:].strip() or f"код {completed.returncode}"

    def stats_values(self) -> dict[str, int]:
        """Статистика Xray (`api statsquery`): байты по направлениям."""
        exe = self.exe_path
        if not exe or not self.running:
            return {}
        from . import winproc

        try:
            completed = winproc.run_hidden(
                [exe, "api", "statsquery", "--server=127.0.0.1:10085",
                 "-pattern", ""], timeout=10)
        except (OSError, ValueError, subprocess.SubprocessError):
            return {}
        text = ((completed.stdout or b"") + (completed.stderr or b"")).decode(
            "utf-8", "replace")
        values: dict[str, int] = {}
        name = ""
        for line in text.splitlines():
            striped = line.strip()
            if striped.startswith("name:"):
                name = striped.split(":", 1)[1].strip().strip('"')
            elif striped.startswith("value:") and name:
                raw = striped.split(":", 1)[1].strip()
                try:
                    values[name] = int(raw)
                except ValueError:
                    pass
                name = ""
        return values

    def stop(self) -> None:
        if self._process is not None and self._process.poll() is None:
            try:
                self._process.terminate()
                self._process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    self._process.kill()
                except OSError:
                    pass
        self._process = None

    def _server(self) -> dict | None:
        servers = list(getattr(self.config, "servers", None) or [])
        chosen = str(getattr(self.config, "xray_server", "") or "")
        for server in servers:
            if str(server.get("name") or "") == chosen:
                return server
        return servers[0] if servers else None
