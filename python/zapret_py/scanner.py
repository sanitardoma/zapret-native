"""Автоподбор пресета: прогоны, медиана и стабильность (порт Scanner.cs)."""
from __future__ import annotations

import statistics
import threading
from collections.abc import Callable
from dataclasses import dataclass

from .checks import CheckResult, measure_speed, median_ping, run_checks
from .config import Config
from .engine import ZapretEngine, is_admin
from .journal import Journal

WARMUP_SECONDS = 3.0
SPEED_BUDGET_SECONDS = 6.0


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


class Scanner:
    def __init__(self, engine: ZapretEngine, config: Config, journal: Journal):
        self.engine = engine
        self.config = config
        self.journal = journal
        self.results: list[ScanResult] = []
        self.best = ""
        self.running = False
        self._cancel = threading.Event()
        self._lock = threading.Lock()

    def cancel(self) -> None:
        self._cancel.set()

    def scan(
        self,
        presets: list[str] | None = None,
        progress: Callable[[str, int, int], None] | None = None,
    ) -> list[ScanResult]:
        if not self.engine.installed:
            raise RuntimeError("папка zapret не настроена: укажите путь в настройках")
        if not is_admin():
            raise RuntimeError("подбор пресета требует прав администратора")
        from .netinfo import system_dns

        dns_ok, dns_text = system_dns()
        if not dns_ok:
            raise RuntimeError(f"системный DNS не работает ({dns_text}) — стратегии не проверялись")

        candidates = list(presets or self.config.presets or [])
        if self.config.scan_candidates > 0:
            candidates = candidates[: self.config.scan_candidates]
        if not candidates:
            raise RuntimeError("список пресетов пуст")
        runs = max(1, min(3, self.config.scan_runs))
        original_preset = self.config.preset
        self.running = True
        started_any = False
        self.results = []
        self.best = ""
        self._cancel.clear()
        self.journal.info(
            f"Подбор пресета: {len(candidates)} кандидатов, по {runs} прогонов, "
            f"проверок {len(self.config.targets)}"
        )
        try:
            stats_by = {preset: ScanResult(preset=preset) for preset in candidates}
            scores_by: dict[str, list[float]] = {preset: [] for preset in candidates}
            failed: set[str] = set()
            # A/B/A/B: чередуем кандидатов по раундам, чтобы дрейф сети влиял на всех одинаково.
            for run in range(runs):
                for index, preset in enumerate(candidates, start=1):
                    if self._cancel.is_set():
                        break
                    if preset in failed:
                        continue
                    if run == 0 and progress:
                        progress(preset, index, len(candidates))
                    result = stats_by[preset]
                    started, error = self.engine.start(preset)
                    if started:
                        started_any = True
                    if not started:
                        result.error = error
                        failed.add(preset)
                        continue
                    try:
                        if self._cancel.wait(WARMUP_SECONDS):
                            break
                        checks: list[CheckResult] = run_checks(
                            self.config.targets,
                            self.config.check_timeout,
                            self.config.check_attempts,
                            self.config.tls_mode,
                        )
                        result.ok = sum(1 for item in checks if item.ok)
                        result.total = len(checks)
                        result.ping = median_ping(checks)
                        if result.ok > 0 and run == runs - 1:
                            speed = measure_speed(
                                self.config.speed_test_url,
                                min(self.config.speed_test_bytes, 8_000_000),
                                SPEED_BUDGET_SECONDS,
                            )
                            result.mbps = speed.mbps
                    finally:
                        self.engine.stop()
                    single = ScanResult(
                        preset=preset,
                        ok=result.ok,
                        total=result.total,
                        ping=result.ping,
                        mbps=result.mbps,
                    )
                    scores_by[preset].append(score_of(single))
            if self._cancel.is_set():
                self.journal.info("Подбор пресета отменён")
            for preset in candidates:
                result = stats_by[preset]
                scores = scores_by[preset]
                result.runs = len(scores)
                result.stability = stability_of(scores)
                result.score = median_score(scores) * (0.75 + 0.25 * result.stability)
                if not scores and not result.error:
                    result.error = "не удалось проверить"
                with self._lock:
                    self.results.append(result)
                self.journal.info(
                    f"Пресет {preset}: {result.ok} из {result.total}, пинг {result.ping} мс, "
                    f"{result.mbps:.1f} Мбит/с, прогонов {result.runs}, "
                    f"стабильность {result.stability * 100:.0f}%, счёт {result.score:.0f}"
                )
            best = max(
                (item for item in self.results if item.ok > 0),
                key=lambda item: item.score,
                default=None,
            )
            if best is not None:
                self.best = best.preset
                self.journal.info(f"Лучший пресет: {best.preset} ({best.score:.0f})")
        finally:
            if started_any:
                self.engine.stop()
            self.config.preset = original_preset
            self.running = False
        return self.results

    def sorted_results(self) -> list[ScanResult]:
        return sorted(self.results, key=lambda item: item.score, reverse=True)
