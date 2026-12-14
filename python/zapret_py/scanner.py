"""Автоподбор пресета: прогоны, медиана и стабильность (порт Scanner.cs)."""
from __future__ import annotations

import statistics
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .checks import (
    CheckResult,
    check_http,
    check_stun,
    measure_speed,
    median_ping,
    run_checks,
)
from .config import Config
from .engine import ZapretEngine, is_admin
from .journal import Journal

WARMUP_SECONDS = 3.0
SPEED_BUDGET_SECONDS = 6.0
# Прогрев не ждём слепо: если первый короткий запрос уже прошёл, полные проверки
# можно начинать сразу. Для нерабочих пресетов остаётся полный WARMUP_SECONDS.
WARMUP_PROBE = True
WARMUP_PROBE_FIRST = 0.35
WARMUP_PROBE_INTERVAL = 0.2
WARMUP_PROBE_TIMEOUT = 0.6
_LIVENESS_INTERVAL = 0.25
_PRIORITY_HINTS = ("FAKE TLS AUTO", "ALT", "SIMPLE", "EXP", "general")


@dataclass
class ScanResult:
    preset: str
    ok: int = 0
    total: int = 0
    ping: int = 0
    mbps: float = 0.0
    runs: int = 0
    stability: float = 1.0
    score: float = 0.0
    error: str = ""
    checks: list[dict[str, Any]] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        return self.ok / self.total if self.total else 0.0


def score_of(result: ScanResult) -> float:
    if result.ok <= 0 or result.total <= 0:
        return 0.0
    ratio = result.ok / result.total
    ping_bonus = max(0, 1500 - result.ping) if result.ping > 0 else 0
    return ratio * 100_000 + min(result.mbps, 300) * 100 + ping_bonus


def median_score(scores: list[float]) -> float:
    if not scores:
        return 0.0
    return statistics.median(scores)


def stability_of(scores: list[float]) -> float:
    if len(scores) < 2:
        return 1.0
    median = median_score(scores)
    if median <= 0:
        return 0.0
    deviation = sum(abs(value - median) for value in scores) / len(scores)
    return max(0.0, min(1.0, 1.0 - deviation / median))


def _pick_probe_target(targets: object) -> dict | None:
    """Первая HTTP-цель для раннего сигнала готовности (STUN — запасной вариант)."""
    if not isinstance(targets, list):
        return None
    fallback: dict | None = None
    for target in targets:
        if not isinstance(target, dict):
            continue
        if str(target.get("kind") or "").lower() == "stun":
            if fallback is None:
                fallback = target
            continue
        if str(target.get("url") or "").strip():
            return target
    return fallback


def _probe_ready(target: dict, timeout: float, tls_mode: str) -> bool:
    """Готова ли цель: один короткий запрос, результат которого не идёт в зачёт."""
    try:
        name = str(target.get("name") or "?")
        if str(target.get("kind") or "").lower() == "stun":
            host = str(target.get("host") or "stun.l.google.com")
            return check_stun(name, host, timeout=timeout).ok
        return check_http(name, str(target.get("url") or ""), timeout, tls_mode).ok
    except Exception:  # noqa: BLE001 - пробный запрос не должен ломать скан
        return False


class Scanner:
    def __init__(self, engine: ZapretEngine, config: Config, journal: Journal):
        self.engine = engine
        self.config = config
        self.journal = journal
        self.results: list[ScanResult] = []
        self.best = ""
        self.error = ""
        self.cancelled = False
        self.running = False
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self._run_lock = threading.Lock()

    def cancel(self) -> None:
        self._cancel.set()

    # ---------------------------------------------------------------- кандидаты
    def _candidates(self, presets: list[str] | None, fingerprint: str = "") -> list[str]:
        if presets:
            explicit = True
            raw = list(presets)
        else:
            explicit = False
            raw = list(self.config.presets or [])
        unique: list[str] = []
        seen: set[str] = set()
        for name in raw:
            text = str(name or "")
            key = text.lower()
            if not text or key in seen:
                continue
            seen.add(key)
            unique.append(text)
        if not explicit:
            # Как в C#: сначала текущий и general.bat, затем типовые варианты.
            # Ограничение scan_candidates тогда отбирает осмысленные кандидаты,
            # а не первые по алфавиту.
            ordered: list[str] = []
            chosen: set[str] = set()

            def add(name: str) -> None:
                if not name:
                    return
                match = next((item for item in unique if item.lower() == name.lower()), None)
                if match is not None and match.lower() not in chosen:
                    chosen.add(match.lower())
                    ordered.append(match)

            add(str(self.config.preset or ""))
            add("general.bat")
            for hint in _PRIORITY_HINTS:
                for name in unique:
                    if hint.lower() in name.lower():
                        add(name)
            for name in unique:
                add(name)
            unique = ordered
            if fingerprint:
                from . import scanhistory

                unique = scanhistory.order_candidates(unique, self.config, fingerprint)
        try:
            limit = int(getattr(self.config, "scan_candidates", 0) or 0)
        except (TypeError, ValueError):
            limit = 0
        if limit > 0:
            unique = unique[:limit]
        return unique

    def _budget_seconds(self, candidate_count: int, runs: int) -> int:
        try:
            configured = int(getattr(self.config, "scan_budget_seconds", 600) or 600)
        except (TypeError, ValueError):
            configured = 600
        budget = max(60, configured)
        # Бюджет растёт вместе с числом кандидатов: длинный список не должен
        # обрываться на середине (как в Scanner.cs).
        return max(budget, min(5400, candidate_count * 20 * runs))

    # ---------------------------------------------------------------- прогрев
    def _wait_warmup(self, targets: list[dict]) -> tuple[str, str]:
        """Вернуть (состояние, ошибка): ok | cancelled | dead.

        Для рабочего пресета ждём готовности не дольше WARMUP_SECONDS, но обычно
        первый же пробный запрос отвечает за ~0.4 с — остальные 2.5 с не тратим.
        Для нерабочего пресета таймаут остаётся прежним.
        """
        try:
            warmup = float(WARMUP_SECONDS)
        except (TypeError, ValueError):
            warmup = 0.0
        if warmup <= 0:
            return ("cancelled", "") if self._cancel.is_set() else ("ok", "")
        started = time.monotonic()
        deadline = started + warmup
        raw_pid_getter = getattr(self.engine, "our_pid", None)
        pid_getter = raw_pid_getter if callable(raw_pid_getter) else None
        probe = _pick_probe_target(targets) if WARMUP_PROBE else None
        next_probe = started + min(WARMUP_PROBE_FIRST, max(0.0, warmup)) if probe else None
        interval = WARMUP_PROBE_INTERVAL
        while True:
            if self._cancel.is_set():
                return "cancelled", ""
            now = time.monotonic()
            if now >= deadline:
                return "ok", ""
            if pid_getter is not None:
                try:
                    if not bool(pid_getter()):
                        return "dead", "winws2 завершился во время прогрева"
                except Exception:  # noqa: BLE001 - нет доступа к процессу — не считаем упавшим
                    pid_getter = None
            wake = deadline
            if next_probe is not None:
                wake = min(wake, next_probe)
            if pid_getter is not None:
                wake = min(wake, now + _LIVENESS_INTERVAL)
            delay = max(0.0, wake - now)
            if delay > 0 and self._cancel.wait(delay):
                return "cancelled", ""
            if (probe is not None and next_probe is not None
                    and time.monotonic() >= next_probe):
                if self._cancel.is_set():
                    return "cancelled", ""
                remaining = deadline - time.monotonic()
                if remaining > 0 and _probe_ready(
                    probe, min(WARMUP_PROBE_TIMEOUT, remaining), self.config.tls_mode
                ):
                    return "ok", ""
                next_probe = time.monotonic() + interval
                interval = min(1.0, interval * 1.5)

    def _stop_engine(self) -> None:
        try:
            self.engine.stop()
        except Exception as error:  # noqa: BLE001 - сбой остановки не должен терять результаты
            self.journal.warn(f"Подбор пресета: не удалось остановить обход: {error}")

    # ---------------------------------------------------------------- проход
    def scan(
        self,
        presets: list[str] | None = None,
        progress: Callable[[str, int, int], None] | None = None,
        detail: Callable[[dict[str, Any]], None] | None = None,
        fingerprint: str = "",
    ) -> list[ScanResult]:
        if not self._run_lock.acquire(blocking=False):
            raise RuntimeError("подбор пресета уже идёт")
        # Сброс состояния — до проверок DNS/прав: отмена, нажатая во время них,
        # больше не теряется, а старый «лучший» не выдаётся за новый результат.
        self.running = True
        self._cancel.clear()
        self.results = []
        self.best = ""
        self.error = ""
        self.cancelled = False
        try:
            return self._scan_locked(presets, progress, detail, fingerprint)
        finally:
            self.running = False
            self._run_lock.release()

    def _scan_locked(
        self,
        presets: list[str] | None,
        progress: Callable[[str, int, int], None] | None,
        detail: Callable[[dict[str, Any]], None] | None = None,
        fingerprint: str = "",
    ) -> list[ScanResult]:
        if not self.engine.installed:
            raise RuntimeError("папка zapret не настроена: укажите путь в настройках")
        if not is_admin():
            raise RuntimeError("подбор пресета требует прав администратора")
        from .netinfo import system_dns

        dns_ok, dns_text = system_dns()
        if not dns_ok:
            raise RuntimeError(f"системный DNS не работает ({dns_text}) — стратегии не проверялись")
        if self._cancel.is_set():
            self.cancelled = True
            self.error = "Подбор пресета отменён"
            self.journal.info(self.error)
            return self.results

        candidates = self._candidates(presets, fingerprint)
        if not candidates:
            raise RuntimeError("список пресетов пуст")
        try:
            runs = max(1, min(3, int(self.config.scan_runs or 0)))
        except (TypeError, ValueError):
            runs = 1
        original_preset = self.config.preset
        self.journal.info(
            f"Подбор пресета: {len(candidates)} кандидатов, по {runs} прогонов, "
            f"проверок {len(self.config.targets)}"
        )
        started_at = time.monotonic()
        units_total = len(candidates) * runs

        def emit(stage: str, *, preset: str = "", index: int = 0,
                 run_index: int = 0, slot: int | None = None) -> None:
            """Подробный прогресс для UI: этап, раунд, ETA. Старый progress не меняется."""
            if detail is None:
                return
            now = time.monotonic()
            elapsed = max(0.0, now - started_at)
            done = slot if slot is not None else run_index * len(candidates) + max(0, index - 1)
            done = max(0, min(units_total, done))
            eta: float | None
            if done >= units_total:
                eta = 0.0
            elif done > 0:
                eta = elapsed * (units_total - done) / done
            else:
                eta = None
            try:
                detail({
                    "stage": stage, "preset": preset, "index": index,
                    "total": len(candidates), "round": run_index + 1,
                    "rounds": runs, "units_done": done, "units_total": units_total,
                    "elapsed": elapsed, "eta": eta,
                })
            except Exception as error:  # noqa: BLE001 - колбэк прогресса не критичен
                self.journal.warn(f"Подбор пресета: детальный прогресс не показан: {error}")

        try:
            stats_by = {preset: ScanResult(preset=preset) for preset in candidates}
            # Сырые прогоны: итоговые ok/total/ping выбираются по «типичному»
            # прогону, а не вслепую по последнему (он мог быть сорванным).
            runs_by: dict[str, list[ScanResult]] = {preset: [] for preset in candidates}
            failed: set[str] = set()
            budget = self._budget_seconds(len(candidates), runs)
            deadline = time.monotonic() + budget
            budget_hit = False
            # A/B/A/B: чередуем кандидатов по раундам, чтобы дрейф сети влиял на всех одинаково.
            for run in range(runs):
                for index, preset in enumerate(candidates, start=1):
                    if self._cancel.is_set():
                        break
                    if preset in failed:
                        continue
                    if time.monotonic() >= deadline:
                        budget_hit = True
                        self.error = "бюджет времени подбора исчерпан"
                        self.journal.warn("Подбор пресета: " + self.error)
                        break
                    if run == 0 and progress is not None:
                        try:
                            progress(preset, index, len(candidates))
                        except Exception as error:  # noqa: BLE001 - колбэк прогресса не критичен
                            self.journal.warn(f"Подбор пресета: прогресс не показан: {error}")
                    emit("запуск", preset=preset, index=index, run_index=run)
                    result = stats_by[preset]
                    started = False
                    start_error = ""
                    try:
                        started, start_error = self.engine.start(preset)
                    except Exception as exc:  # noqa: BLE001 - один пресет не должен ронять весь скан
                        start_error = f"ошибка запуска: {exc}"
                    if not started:
                        result.error = start_error or "не удалось запустить пресет"
                        failed.add(preset)
                        self.journal.warn(f"Пресет {preset}: {result.error}")
                        continue
                    try:
                        emit("прогрев", preset=preset, index=index, run_index=run)
                        state, wait_error = self._wait_warmup(self.config.targets)
                        if state == "cancelled":
                            break
                        if state != "ok":
                            result.error = wait_error or "пресет не запустился"
                            failed.add(preset)
                            self.journal.warn(f"Пресет {preset}: {result.error}")
                            continue
                        emit("проверки", preset=preset, index=index, run_index=run)
                        try:
                            checks: list[CheckResult] = run_checks(
                                self.config.targets,
                                self.config.check_timeout,
                                self.config.check_attempts,
                                self.config.tls_mode,
                                cancel=self._cancel,
                            )
                        except Exception as exc:  # noqa: BLE001
                            result.error = f"проверки не выполнены: {exc}"
                            failed.add(preset)
                            self.journal.warn(f"Пресет {preset}: {result.error}")
                            continue
                        if self._cancel.is_set():
                            break
                        ok = sum(1 for item in checks if item.ok)
                        total = len(checks)
                        ping = median_ping(checks)
                        mbps = 0.0
                        if ok > 0 and run == runs - 1 and time.monotonic() < deadline:
                            emit("скорость", preset=preset, index=index, run_index=run)
                            try:
                                speed = measure_speed(
                                    self.config.speed_test_url,
                                    min(int(self.config.speed_test_bytes or 0), 8_000_000),
                                    SPEED_BUDGET_SECONDS,
                                )
                                mbps = float(getattr(speed, "mbps", 0.0) or 0.0)
                            except Exception as exc:  # noqa: BLE001 - скорость не должна ронять скан
                                self.journal.warn(f"Пресет {preset}: замер скорости не удался: {exc}")
                        check_rows = [
                            {
                                "name": str(item.name), "ok": bool(item.ok),
                                "ms": int(item.ms), "cause": str(item.cause or ""),
                                "error": str(item.error or ""),
                            }
                            for item in checks
                        ]
                        runs_by[preset].append(
                            ScanResult(
                                preset=preset, ok=ok, total=total, ping=ping,
                                mbps=mbps, checks=check_rows,
                            )
                        )
                        emit("готово", preset=preset, index=index, run_index=run,
                             slot=run * len(candidates) + index)
                    finally:
                        # Как и раньше: останавливаем после каждого запущенного пресета.
                        self._stop_engine()
                if budget_hit or self._cancel.is_set():
                    break
            if self._cancel.is_set():
                self.cancelled = True
                self.journal.info("Подбор пресета отменён")
            for preset in candidates:
                result = stats_by[preset]
                records = runs_by[preset]
                measured_mbps = max((item.mbps for item in records), default=0.0)
                scores = [
                    score_of(ScanResult(
                        preset=preset, ok=item.ok, total=item.total,
                        ping=item.ping, mbps=measured_mbps,
                    ))
                    for item in records
                ]
                result.runs = len(records)
                result.stability = stability_of(scores)
                result.score = median_score(scores) * (0.75 + 0.25 * result.stability)
                if records:
                    # Один и тот же замер скорости для всех прогонов: иначе бонус
                    # только последнего раунда искусственно занижал стабильность.
                    median = median_score(scores)
                    chosen = min(
                        range(len(records)),
                        key=lambda idx: (
                            abs(scores[idx] - median), -scores[idx], -records[idx].ok
                        ),
                    )
                    representative = records[chosen]
                    result.ok = representative.ok
                    result.total = representative.total
                    result.ping = representative.ping
                    result.mbps = measured_mbps
                    result.checks = list(representative.checks)
                elif not result.error:
                    if self.cancelled:
                        result.error = "подбор отменён"
                    elif budget_hit:
                        result.error = "бюджет времени подбора исчерпан"
                    else:
                        result.error = "не удалось проверить"
                with self._lock:
                    self.results.append(result)
                self.journal.info(
                    f"Пресет {preset}: {result.ok} из {result.total}, пинг {result.ping} мс, "
                    f"{result.mbps:.1f} Мбит/с, прогонов {result.runs}, "
                    f"стабильность {result.stability * 100:.0f}%, счёт {result.score:.0f}"
                )
                failed_targets = [
                    f"{item.get('name') or '?'} ({item.get('cause') or 'сеть'})"
                    for item in result.checks
                    if not item.get("ok")
                ]
                if failed_targets:
                    self.journal.info("  провалы: " + ", ".join(failed_targets))
            if self.cancelled:
                self.error = "Подбор пресета отменён"
                self.best = ""
            else:
                best = max(
                    (item for item in self.results if item.score > 0),
                    key=lambda item: item.score,
                    default=None,
                )
                if best is not None:
                    self.best = best.preset
                    self.journal.info(f"Лучший пресет: {best.preset} ({best.score:.0f})")
                else:
                    if not self.error:
                        self.error = "ни один пресет не дал доступа"
                    self.journal.warn("Подбор пресета: " + self.error)
        finally:
            # Раньше финальный stop был только если что-то стартовало; теперь
            # подчищаем всегда (после валидаций), чтобы исключить подвисший winws2.
            self._stop_engine()
            self.config.preset = original_preset
        return self.results

    def sorted_results(self) -> list[ScanResult]:
        return sorted(self.results, key=lambda item: item.score, reverse=True)
