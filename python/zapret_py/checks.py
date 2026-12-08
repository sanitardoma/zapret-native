"""Проверки доступности: HTTP с классификацией причины, STUN и скорость."""
from __future__ import annotations

import concurrent.futures
import socket
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ZapretPy/0.1"


@dataclass
class CheckResult:
    name: str
    url: str = ""
    ok: bool = False
    ms: int = 0
    cause: str = ""
    error: str = ""


def _make_context(tls_mode: str) -> ssl.SSLContext:
    context = ssl.create_default_context()
    if tls_mode == "12":
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.maximum_version = ssl.TLSVersion.TLSv1_2
    elif tls_mode == "13":
        context.minimum_version = ssl.TLSVersion.TLSv1_3
    return context


def _classify(error: BaseException) -> tuple[str, str]:
    if isinstance(error, socket.timeout) or isinstance(error, TimeoutError):
        return "таймаут", ""
    if isinstance(error, ConnectionResetError):
        return "RST", ""
    if isinstance(error, ConnectionRefusedError):
        return "отказ", ""
    if isinstance(error, socket.gaierror):
        return "DNS", ""
    if isinstance(error, ssl.SSLError):
        return "TLS", str(error)
    if isinstance(error, urllib.error.HTTPError):
        return "HTTP", f"код {error.code}"
    if isinstance(error, urllib.error.URLError):
        reason = error.reason
        if isinstance(reason, BaseException):
            return _classify(reason)
        return "сеть", str(reason)
    return "сеть", str(error)


def check_http(name: str, url: str, timeout: float, tls_mode: str) -> CheckResult:
    result = CheckResult(name=name, url=url)
    started = time.perf_counter()
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=_make_context(tls_mode)) as response:
            status = response.status
            response.read(64)
        result.ms = int((time.perf_counter() - started) * 1000)
        result.ok = status < 400
        if not result.ok:
            result.cause = "HTTP"
            result.error = f"код {status}"
    except urllib.error.HTTPError as error:
        result.ms = int((time.perf_counter() - started) * 1000)
        if error.code < 400:
            result.ok = True
        else:
            result.cause = "HTTP"
            result.error = f"код {error.code}"
    except Exception as error:  # noqa: BLE001 - причина важнее типа
        result.ms = int((time.perf_counter() - started) * 1000)
        result.cause, result.error = _classify(error)
    return result


def check_stun(name: str, host: str = "stun.l.google.com", port: int = 19302, timeout: float = 3.0) -> CheckResult:
    result = CheckResult(name=name, url=f"{host}:{port}")
    started = time.perf_counter()
    packet = bytes([0x00, 0x01, 0x00, 0x00, 0x21, 0x12, 0xA4, 0x42]) + bytes(range(12))
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
            udp.settimeout(timeout)
            udp.sendto(packet, (socket.gethostbyname(host), port))
            data, _ = udp.recvfrom(2048)
        result.ms = int((time.perf_counter() - started) * 1000)
        result.ok = len(data) >= 20 and data[0] == 0x01
        if not result.ok:
            result.cause = "UDP"
    except socket.timeout:
        result.ms = int((time.perf_counter() - started) * 1000)
        result.cause = "таймаут"
    except Exception as error:  # noqa: BLE001
        result.ms = int((time.perf_counter() - started) * 1000)
        result.cause, result.error = _classify(error)
    return result


def run_checks(
    targets: list[dict[str, Any]], timeout: int, attempts: int, tls_mode: str
) -> list[CheckResult]:
    def one(target: dict[str, Any]) -> CheckResult:
        last: CheckResult | None = None
        for _ in range(max(1, attempts)):
            if target.get("kind") == "stun":
                last = check_stun(target["name"], target.get("host", "stun.l.google.com"))
            else:
                last = check_http(target["name"], target["url"], timeout, tls_mode)
            if last.ok:
                return last
        return last or CheckResult(name=target.get("name", "?"))

    if not targets:
        return []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(targets))) as pool:
        return list(pool.map(one, targets))


@dataclass
class SpeedResult:
    mbps: float = 0.0
    url: str = ""
    bytes: int = 0
    seconds: float = 0.0
    error: str = ""


def measure_speed(url: str, limit_bytes: int, timeout: float = 12.0) -> SpeedResult:
    result = SpeedResult(url=url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    started = time.perf_counter()
    total = 0
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            while total < limit_bytes:
                chunk = response.read(min(256 * 1024, limit_bytes - total))
                if not chunk:
                    break
                total += len(chunk)
                if time.perf_counter() - started > timeout:
                    break
    except Exception as error:  # noqa: BLE001
        result.error = str(error)
    result.seconds = max(0.001, time.perf_counter() - started)
    result.bytes = total
    if total > 0:
        result.mbps = total * 8 / result.seconds / 1_000_000
    return result


def median_ping(results: list[CheckResult]) -> int:
    values = sorted(item.ms for item in results if item.ok)
    if not values:
        return 0
    return values[len(values) // 2]
