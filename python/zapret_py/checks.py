"""Проверки доступности: HTTP с классификацией причины, STUN и скорость."""
from __future__ import annotations

import concurrent.futures
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ZapretPy/0.1"
_SSL_CONTEXTS: dict[str, ssl.SSLContext] = {}
_SSL_LOCK = threading.Lock()


@dataclass
class CheckResult:
    name: str
    url: str = ""
    ok: bool = False
    ms: int = 0
    cause: str = ""
    error: str = ""


def _make_context(tls_mode: str) -> ssl.SSLContext:
    """Общий SSLContext на режим: создание контекста ≈18 мс на каждый запрос."""
    mode = tls_mode if tls_mode in {"12", "13"} else "auto"
    with _SSL_LOCK:
        cached = _SSL_CONTEXTS.get(mode)
    if cached is not None:
        return cached
    context = ssl.create_default_context()
    if mode == "12":
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.maximum_version = ssl.TLSVersion.TLSv1_2
    elif mode == "13":
        context.minimum_version = ssl.TLSVersion.TLSv1_3
    with _SSL_LOCK:
        # Два потока могли создать контекст одновременно — сохраняем один.
        return _SSL_CONTEXTS.setdefault(mode, context)


def _classify(error: BaseException) -> tuple[str, str]:
    if isinstance(error, TimeoutError):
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
        try:
            error.close()
        except Exception:  # noqa: BLE001,S110 - закрытие ответа не критично
            pass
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
    except TimeoutError:
        result.ms = int((time.perf_counter() - started) * 1000)
        result.cause = "таймаут"
    except Exception as error:  # noqa: BLE001
        result.ms = int((time.perf_counter() - started) * 1000)
        result.cause, result.error = _classify(error)
    return result


def run_checks(
    targets: list[dict[str, Any]], timeout: int, attempts: int, tls_mode: str,
    cancel: threading.Event | None = None,
) -> list[CheckResult]:
    def target_name(target: Any) -> str:
        return str(target.get("name") or "?") if isinstance(target, dict) else "?"

    def one(target: dict[str, Any]) -> CheckResult:
        if not isinstance(target, dict):
            return CheckResult(name="?", cause="ошибка", error="некорректная цель проверки")
        name = target_name(target)
        last: CheckResult | None = None
        for _ in range(max(1, attempts)):
            if cancel is not None and cancel.is_set():
                return CheckResult(name=name, cause="отменено", error="проверка отменена")
            try:
                if target.get("kind") == "stun":
                    last = check_stun(name, str(target.get("host") or "stun.l.google.com"))
                else:
                    url = target.get("url")
                    if not isinstance(url, str) or not url.strip():
                        return CheckResult(name=name, cause="ошибка", error="не задан адрес цели")
                    last = check_http(name, url, timeout, tls_mode)
            except Exception as error:  # noqa: BLE001 - одна цель не должна ронять весь подбор
                last = CheckResult(name=name, cause="ошибка", error=str(error))
            if last.ok:
                return last
        return last or CheckResult(name=name)

    if not targets:
        return []
    if cancel is not None and cancel.is_set():
        return [CheckResult(name=target_name(target), cause="отменено",
                            error="проверка отменена") for target in targets]
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(targets)))
    if cancel is None:
        with pool:
            return list(pool.map(one, targets))
    futures = {pool.submit(one, target): index for index, target in enumerate(targets)}
    results: list[CheckResult | None] = [None] * len(targets)
    pending = set(futures)
    while pending:
        if cancel.is_set():
            for future in pending:
                future.cancel()
            # Не ждём заблокированные socket-вызовы: воркеры завершатся сами
            # после таймаута, а UI уже получит отменённые цели.
            pool.shutdown(wait=False, cancel_futures=True)
            for future, index in futures.items():
                if future.done() and not future.cancelled():
                    try:
                        results[index] = future.result()
                    except Exception as error:  # noqa: BLE001
                        results[index] = CheckResult(
                            name=target_name(targets[index]), cause="ошибка", error=str(error))
            for index, target in enumerate(targets):
                if results[index] is None:
                    results[index] = CheckResult(
                        name=target_name(target), cause="отменено", error="проверка отменена")
            return [item for item in results if item is not None]
        done, pending = concurrent.futures.wait(
            pending, timeout=0.1, return_when=concurrent.futures.FIRST_COMPLETED
        )
        for future in done:
            index = futures[future]
            try:
                results[index] = future.result()
            except Exception as error:  # noqa: BLE001
                results[index] = CheckResult(
                    name=target_name(targets[index]), cause="ошибка", error=str(error))
    pool.shutdown(wait=True)
    return [item for item in results if item is not None]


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
