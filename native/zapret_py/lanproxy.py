"""LAN-прокси для телефона: Basic-авторизация, только localhost по умолчанию."""
from __future__ import annotations

import base64
import select
import socket
import socketserver
import threading
from pathlib import Path

from . import dpapi
from .config import Config
from .journal import Journal

MAX_HEADER = 16 * 1024
MAX_CONNECTIONS = 32


class _Handler(socketserver.BaseRequestHandler):
    def handle(self) -> None:  # noqa: C901 - протокол простой, но ветвистый
        server: "LanProxyServer" = self.server.proxy  # type: ignore[attr-defined]
        if not server.try_acquire():
            self.request.sendall(b"HTTP/1.1 503 Busy\r\nConnection: close\r\n\r\n")
            return
        try:
            data = b""
            while b"\r\n\r\n" not in data and len(data) < MAX_HEADER:
                chunk = self.request.recv(4096)
                if not chunk:
                    return
                data += chunk
            header_text = data.split(b"\r\n\r\n", 1)[0].decode("latin-1", errors="replace")
            lines = header_text.split("\r\n")
            if not lines:
                return
            request_line = lines[0].split()
            if len(request_line) < 2:
                self._reply(400, "Bad Request")
                return
            method, target = request_line[0].upper(), request_line[1]
            headers = {}
            for line in lines[1:]:
                name, _, value = line.partition(":")
                headers[name.strip().lower()] = value.strip()
            if not server.authorized(headers.get("proxy-authorization", "")):
                self.request.sendall(
                    b"HTTP/1.1 407 Proxy Authentication Required\r\n"
                    b"Proxy-Authenticate: Basic realm=\"ZapretPy\"\r\n"
                    b"Content-Length: 0\r\nConnection: close\r\n\r\n"
                )
                return
            if method == "CONNECT":
                host, _, port_text = target.partition(":")
                port = int(port_text or "443")
                if not (1 <= port <= 65535):
                    self._reply(400, "Bad port")
                    return
                upstream = socket.create_connection((host, port), timeout=15)
                self.request.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                early = data.split(b"\r\n\r\n", 1)[1] if b"\r\n\r\n" in data else b""
                self._relay(self.request, upstream, early)
                return
            if not target.lower().startswith("http://"):
                self._reply(400, "Only http:// supported")
                return
            rest = target[7:]
            host, _, path = rest.partition("/")
            host_name, _, port_text = host.partition(":")
            port = int(port_text or "80")
            upstream = socket.create_connection((host_name, port), timeout=15)
            rebuilt = f"{method} /{path} HTTP/1.1\r\n"
            for name, value in headers.items():
                if name in {"proxy-authorization", "proxy-connection"}:
                    continue
                rebuilt += f"{name}: {value}\r\n"
            rebuilt += "\r\n"
            upstream.sendall(rebuilt.encode("latin-1", errors="replace"))
            self._relay(self.request, upstream, already_received=data.split(b"\r\n\r\n", 1)[1])
        except (OSError, ValueError) as error:
            server.log.warn(f"LAN-прокси: {error}")
            try:
                self._reply(502, "Bad Gateway")
            except OSError:
                pass
        finally:
            try:
                self.request.close()
            except OSError:
                pass
            server.release()

    def _reply(self, code: int, text: str) -> None:
        body = text.encode()
        self.request.sendall(
            f"HTTP/1.1 {code} {text}\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body
        )

    @staticmethod
    def _relay(client: socket.socket, upstream: socket.socket, already_received: bytes = b"") -> None:
        try:
            if already_received:
                upstream.sendall(already_received)
            sockets = [client, upstream]
            while True:
                readable, _, _ = select.select(sockets, [], [], 30)
                if not readable:
                    break
                for source in readable:
                    chunk = source.recv(65536)
                    if not chunk:
                        return
                    (upstream if source is client else client).sendall(chunk)
        finally:
            try:
                upstream.close()
            except OSError:
                pass


class LanProxyServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address, proxy: "LanProxy"):
        self.proxy = proxy  # type: ignore[misc]
        super().__init__(address, _Handler)
        self._semaphore = threading.Semaphore(MAX_CONNECTIONS)
        self.log = proxy.journal

    def try_acquire(self) -> bool:
        return self._semaphore.acquire(blocking=False)

    def release(self) -> None:
        self._semaphore.release()

    def authorized(self, header: str) -> bool:
        return self.proxy.check_auth(header)


class LanProxy:
    def __init__(self, config: Config, journal: Journal):
        self.config = config
        self.journal = journal
        self._fallback_password = ""
        self._server: LanProxyServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._server is not None

    @property
    def bind(self) -> str:
        return "0.0.0.0" if self.config.lan_allow_lan else "127.0.0.1"

    @property
    def address(self) -> str:
        return f"http://{self.bind}:{self.config.lan_port}"

    def ensure_password(self) -> str:
        password = dpapi.unprotect(self.config.lan_password_enc)
        if password:
            return password
        if self._fallback_password:
            return self._fallback_password
        import secrets as random_secrets

        password = random_secrets.token_urlsafe(12)
        encrypted = dpapi.protect(password)
        if encrypted:
            self.config.lan_password_enc = encrypted
        else:
            self._fallback_password = password
        return password

    def check_auth(self, header: str) -> bool:
        if not header.lower().startswith("basic "):
            return False
        try:
            decoded = base64.b64decode(header.split(" ", 1)[1]).decode("utf-8", errors="replace")
        except (ValueError, IndexError):
            return False
        user, _, password = decoded.partition(":")
        expected = self.ensure_password()
        import hmac

        return hmac.compare_digest(user, self.config.lan_user) and hmac.compare_digest(password, expected)

    def start(self) -> tuple[bool, str]:
        if self.running:
            return True, ""
        self.ensure_password()
        try:
            server = LanProxyServer((self.bind, self.config.lan_port), self)
        except OSError as error:
            return False, f"порт {self.config.lan_port}: {error}"
        self._server = server
        self._thread = threading.Thread(target=server.serve_forever, daemon=True)
        self._thread.start()
        self.journal.info(f"LAN-прокси запущен: {self.address} ({'локальная сеть' if self.config.lan_allow_lan else 'только этот компьютер'})")
        return True, ""

    def stop(self) -> None:
        server = self._server
        self._server = None
        if server is not None:
            try:
                server.shutdown()
                server.server_close()
            except OSError:
                pass
        self.journal.info("LAN-прокси остановлен")
