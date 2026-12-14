"""Web-интерфейс «Запрета» на pywebview: порт native/src/MainWindow.cs и App.

Правило паритета: сначала правим C#-версию, потом этот файл. Дерево интерфейса
строится в Python (webui_kit + webui_screens), JS отвечает только за события,
опрос состояния и точечное обновление — как DispatcherTimer в WPF.
"""
from __future__ import annotations

import ctypes
import json
import os
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Any

from . import __version__, browserpreset, browserprobe, browserproxy, killswitch, loc
from . import webui_dialogs as dialogs
from . import webui_kit as k
from . import webui_screens as screens
from . import webui_shell as shell
from .blackbox import EventLog
from .checks import run_checks
from .config import Config, ConfigStore, normalize
from .engine import ZapretEngine, is_admin
from .health import health_breakdown, health_label, health_score
from .journal import Journal
from .lanproxy import LanProxy
from .presets import list_presets
from .webui_profiles import PROFILES as PROFILES_INDEX


def _assets_dir() -> Path:
    """Папка webui: рядом с исходниками или внутри собранного exe (PyInstaller)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", ".")) / "webui"
    return Path(__file__).resolve().parent.parent / "webui"


_ASSETS: dict[tuple[str, float], str] = {}


def _asset(name: str) -> str:
    """Текст ассета с кэшем по mtime: рендер не перечитывает CSS каждый раз."""
    path = _assets_dir() / name
    try:
        stamp = path.stat().st_mtime
    except OSError:
        return path.read_text(encoding="utf-8")
    key = (str(path), stamp)
    cached = _ASSETS.get(key)
    if cached is not None:
        return cached
    text = path.read_text(encoding="utf-8")
    # Держим только актуальные версии: смена файла меняет ключ.
    for stale in [item for item in _ASSETS if item[0] == str(path) and item != key]:
        _ASSETS.pop(stale, None)
    _ASSETS[key] = text
    return text


# ---------------------------------------------------------------- Подбор пресета
@dataclass
class ScanRow:
    preset: str
    ok: int = 0
    total: int = 0
    ping: int = 0
    mbps: float = 0.0
    runs: int = 0
    stability: float = 0.0
    score: float = 0.0
    error: str = ""
    checks: list[dict[str, Any]] = field(default_factory=list)


def _format_eta(seconds: float) -> str:
    total = max(0, round(seconds))
    if total < 60:
        return f"{total} с"
    minutes, rest = divmod(total, 60)
    if minutes < 60:
        return f"{minutes} мин {rest} с" if rest else f"{minutes} мин"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} ч {minutes} мин"


class ScanView:
    """Состояние подбора пресета: как Scanner.cs (Running, Step, Done, Best)."""

    def __init__(self, state: UiState):
        self.state = state
        self.running = False
        self.step = ""
        self.stage = ""
        self.round = 0
        self.rounds = 0
        self.eta_seconds: float | None = None
        self.units_done = 0
        self.units_total = 0
        self.done = 0
        self.total = 0
        self.best = ""
        self.error = ""
        self.finished_at: datetime | None = None
        self.results: list[ScanRow] = []
        self.revision = 0

    def start(self) -> None:
        if self.running:
            return
        self.running = True
        self.done = 0
        self.total = 0
        self.best = ""
        self.error = ""
        self.finished_at = None
        self.stage = ""
        self.round = 0
        self.rounds = 0
        self.eta_seconds = None
        self.units_done = 0
        self.units_total = 0
        self.results = []
        self.step = "Готовлю список пресетов…"
        self.revision += 1
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        scanner = self.state.scanner
        started = time.perf_counter()
        self.state.events.record("scan", "start", "подбор пресетов")
        fingerprint = ""
        try:
            fingerprint = str(self.state._fingerprint_cached() or "")
        except Exception:  # noqa: BLE001 - отпечаток не критичен для подбора
            fingerprint = ""
        try:
            def progress(preset: str, index: int, count: int) -> None:
                self.step = f"Пресет {preset} ({index} из {count})"
                self.done = index - 1
                self.total = count
                self.revision += 1

            def detail(event: dict[str, Any]) -> None:
                self.stage = str(event.get("stage") or "")
                self.round = int(event.get("round") or 0)
                self.rounds = int(event.get("rounds") or 0)
                self.units_done = int(event.get("units_done") or 0)
                self.units_total = int(event.get("units_total") or 0)
                eta = event.get("eta")
                self.eta_seconds = float(eta) if isinstance(eta, (int, float)) else None
                preset = str(event.get("preset") or "")
                if preset:
                    self.step = (
                        f"Пресет {preset} ({event.get('index')} из {event.get('total')}) · "
                        f"раунд {self.round}/{self.rounds} · {self.stage}"
                    )
                    if self.eta_seconds is not None and self.eta_seconds > 0:
                        self.step += f" · осталось ~{_format_eta(self.eta_seconds)}"
                self.revision += 1

            # Старые/тестовые сканеры могут принимать только progress.
            import inspect

            kwargs: dict[str, Any] = {"progress": progress}
            try:
                params = inspect.signature(scanner.scan).parameters
                var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD
                             for p in params.values())
                if var_kw or "detail" in params:
                    kwargs["detail"] = detail
                if var_kw or "fingerprint" in params:
                    kwargs["fingerprint"] = fingerprint
            except (TypeError, ValueError):
                pass
            scanner.scan(**kwargs)
            self.results = [
                ScanRow(
                    preset=item.preset, ok=item.ok, total=item.total, ping=item.ping,
                    mbps=item.mbps, runs=item.runs, stability=item.stability, error=item.error,
                    score=float(getattr(item, "score", 0.0) or 0.0),
                    checks=list(getattr(item, "checks", []) or []),
                )
                for item in scanner.results
            ]
            self.best = scanner.best
            self.done = len(self.results)
            self.total = max(self.total, len(self.results))
            self.units_done = self.units_total
            if not getattr(scanner, "cancelled", False):
                self.state.remember_scan_results(fingerprint)
            if self.best:
                self.state.remember_scan_result(self.best, fingerprint=fingerprint)
                # Раньше «Подобрать и включить» только запоминала пресет, но не
                # включала обход. Как в C# (StartScanAndEnable) — запускаем лучший.
                started, error = self.state.start_preset(self.best)
                if not started:
                    self.error = "пресет не включён: " + (error or "неизвестная ошибка")
                    self.state.journal.warn("Подбор пресета: " + self.error)
            elif getattr(scanner, "cancelled", False):
                self.error = getattr(scanner, "error", "") or "Подбор пресета отменён"
            elif getattr(scanner, "error", ""):
                self.error = str(scanner.error)
            else:
                self.error = "ни один пресет не дал доступа"
        except RuntimeError as error:
            self.error = str(error)
            self.state.journal.warn(f"Подбор пресета: {error}")
        except Exception as error:  # noqa: BLE001 - подбор не должен ронять окно
            self.error = str(error)
            self.state.journal.error(f"Подбор пресета не удался: {error}")
        finally:
            self.state.events.record(
                "scan", "error" if self.error else "ok",
                self.best or self.error, (time.perf_counter() - started) * 1000,
            )
            self.running = False
            self.finished_at = datetime.now()
            self.revision += 1

    def cancel(self) -> None:
        self.state.scanner.cancel()

    def percent(self) -> float:
        if self.units_total:
            return 100.0 * min(self.units_done, self.units_total) / self.units_total
        return 100.0 * self.done / self.total if self.total else 0.0

    def step_text(self) -> str:
        if self.running:
            return self.step or "Подбираю пресет…"
        if self.finished_at is not None:
            return "Последний подбор: {} · пресетов {}".format(
                self.finished_at.strftime("%H:%M"), self.done)
        return "Ещё не запускался"

    def best_text(self) -> str:
        if not self.best:
            return self.error
        row = next((item for item in self.results if item.preset.lower() == self.best.lower()), None)
        if row is None:
            text = "Лучший: " + self.best
        else:
            text = (f"Лучший: {row.preset} · {row.ok} из {row.total} · пинг {row.ping} мс · "
                    f"{row.mbps:.1f} Мбит/с · стабильность {round(row.stability * 100)}%")
        if self.error:
            text += " · " + self.error
        return text


class ChecksView:
    """Результаты проверок и подсказка над списком (DashboardScreen.RenderResults)."""

    def __init__(self):
        self.results: list[dict[str, Any]] = []
        self.running = False
        self.revision = 0

    def __iter__(self):
        return iter(self.results)

    def __len__(self) -> int:
        return len(self.results)

    def hint(self) -> str:
        if self.running:
            return "Проверяю…"
        if not self.results:
            return "Проверка ещё не запускалась"
        ok = sum(1 for item in self.results if item["ok"])
        return f"{ok} из {len(self.results)} доступны"


# ---------------------------------------------------------------- Состояние
class UiState:
    """Аналог App из Engine.cs: конфиг, движок, журнал и вычисленные тексты."""

    # pywebview обходит атрибуты js_api и заходит в .NET-объекты окна: помечаем
    # состояние несериализуемым, чтобы обход прекращался на нём.
    _serializable = False

    def __init__(self, store: ConfigStore, config: Config, journal: Journal,
                 engine: Any, scanner, incy, telegram):
        self.store = store
        self.config = config
        self.journal = journal
        self.engine = engine
        self.scanner = scanner
        self.incy = incy
        self.tg = telegram

        from .xray import XrayClient

        self.xray = XrayClient(config, journal, store.path.parent)
        self.checks = ChecksView()
        self.scan = ScanView(self)
        self.lan = LanProxy(config, journal)
        self.screen = "home"
        self.maximized = False
        self.window: Any = None
        self.tray: Any = None
        self._scan_shown = -1
        self._cache: dict[str, tuple[float, Any]] = {}
        self._cache_lock = threading.Lock()
        self._traffic: Any = None
        self._traffic_at = 0.0
        self._traffic_state: dict[str, Any] = {}
        self._traffic_busy = False
        self._pending: set[str] = set()
        self._probe_slots = threading.Semaphore(3)
        self._cache_dirty = False
        self._vpn_candidates: list[dict[str, Any]] = []
        self._vpn_detected_at = 0.0
        self.jobs: dict[str, dict[str, Any]] = {}
        self._jobs_lock = threading.Lock()
        self._refilter_preparing = False
        self._refilter_prepare_lock = threading.Lock()
        self._shutting_down = False
        self._demo_rates = False
        self._save_failed = False
        self._diagnosis: dict[str, Any] | None = None
        self._journal_filter = "all"
        self._journal_search = ""
        self._domain_input = ""
        self._hotkeys: Any = None
        self.palette_open = False
        self.palette_query = ""
        self.palette_index = 0
        self.wizard_open = False
        self.wizard_step = 0
        self._last_watch = 0.0
        self._restarts = 0
        self._last_restart = 0.0
        self.events = EventLog()
        self._bypass_started = False
        self._verify_at = 0.0
        self._verified_current = False
        self._shutdown_done = False
        self.safe_mode_run = False
        self.native_frame = False
        self._diagram_help = False
        self._low_health_since = 0.0
        self._autopilot_at = 0.0
        from .behaviors import Ticker

        self.ticker = Ticker(
            config,
            engine,
            journal,
            network_probe=lambda: self.network_name,
            fingerprint_probe=lambda: self.fingerprint,
            start_preset=self.start_preset,
        )

    # --- базовые свойства
    @property
    def version(self) -> str:
        return __version__

    @property
    def theme(self) -> str:
        return "light" if str(getattr(self.config, "theme", "dark")) == "light" else "dark"

    @property
    def incy_port(self) -> int:
        try:
            return int(getattr(self.config, "incy_port", 10808))
        except (TypeError, ValueError):
            return 10808

    @property
    def elevated(self) -> bool:
        return is_admin()

    @property
    def vpn_info(self) -> dict[str, Any]:
        """Каким локальным прокси пользоваться (Xray, INCY, сторонний, авто)."""
        default = {
            "mode": str(getattr(self.config, "vpn_provider", "auto") or "auto"),
            "provider": "", "host": str(getattr(self.config, "vpn_host", "127.0.0.1")),
            "port": int(getattr(self.config, "vpn_port", 0) or 0),
            "kind": str(getattr(self.config, "vpn_kind", "socks5") or "socks5"),
            "running": False, "reachable": False, "source": "pending",
            "note": "определяется…", "latency_ms": 0.0, "exe": "", "pid": 0,
        }
        value = self._bg_cache("vpn_info", 4.0, self._vpn_resolve, default)
        return value if isinstance(value, dict) else default

    def _vpn_resolve(self) -> dict[str, Any]:
        from . import vpn as vpn_module

        try:
            fresh = (time.time() - self._vpn_detected_at) < 60
            return vpn_module.resolve(
                self.config, xray=self.xray, incy=self.incy,
                detect_cache=self._vpn_candidates if fresh else None,
                timeout=0.25)
        except Exception as error:  # noqa: BLE001 - определение VPN не критично
            self.journal.warn(f"VPN: {error}")
            return {
                "mode": "auto", "provider": "", "host": "127.0.0.1", "port": 0,
                "kind": "socks5", "running": False, "reachable": False,
                "source": "error", "note": "не удалось определить VPN",
                "latency_ms": 0.0, "exe": "", "pid": 0,
            }

    @property
    def vpn_running(self) -> bool:
        return bool(self.vpn_info.get("running"))

    @property
    def vpn_provider(self) -> str:
        return str(self.vpn_info.get("provider") or "")

    @property
    def vpn_address(self) -> str:
        info = self.vpn_info
        port = int(info.get("port") or 0)
        if not port:
            return ""
        kind = str(info.get("kind") or "socks5").upper()
        return f"{kind} {info.get('host') or '127.0.0.1'}:{port}"

    @property
    def vpn_port(self) -> int:
        port = int(self.vpn_info.get("port") or 0)
        return port or int(self.incy_port)

    @property
    def vpn_kind(self) -> str:
        return str(self.vpn_info.get("kind") or "socks5")

    @property
    def vpn_candidates(self) -> list[dict[str, Any]]:
        return list(self._vpn_candidates)

    def mode_text(self) -> str:
        if self.engine_running and self.vpn_running:
            return "Обход DPI + VPN"
        if self.engine_running:
            return "Обход DPI"
        if self.vpn_running:
            return "VPN"
        return "Прямой путь"

    def pill_sub_text(self) -> str:
        if self.scan.running:
            return "запуск обхода…"
        if self.engine_running:
            return "обход включён"
        if self.vpn_running:
            return "только VPN"
        return "обход выключен"

    # --- здоровье (HealthScore.Compute)
    def health(self) -> dict[str, Any]:
        targets = self.config.targets or []
        total = len(targets)
        ok = max(0, min(total, int(getattr(self.config, "last_ok_count", 0) or 0)))
        samples = self.speed_samples()
        speed = samples[0][0] if samples else 0.0
        ping = 0
        live_checks = [item for item in self.checks if isinstance(item, dict)]
        live_pings = sorted(int(item.get("ms") or 0) for item in live_checks
                            if item.get("ok") and int(item.get("ms") or 0) > 0)
        if live_pings:
            ping = int(median(live_pings))
        history = getattr(self.config, "scan_history", None) or []
        if not ping and history:
            ping = int(history[0].get("ping", 0) or 0)
        stability = float(getattr(self.config, "last_stability", 0.0) or 0.0)
        if stability <= 0 and history:
            stability = float(history[0].get("stability", 0.0) or 0.0)
        # Даже если все цели провалились, это данные (плохое здоровье), а не «нет данных».
        has_data = bool(live_checks) or ok > 0 or speed > 0
        score = health_score(ok, total, speed, ping, stability)
        return {
            "score": score,
            "label": health_label(score),
            "breakdown": health_breakdown(ok, total, speed, ping, stability),
            "has_data": has_data,
            "ok": ok,
            "total": total,
            "mbps": speed,
            "ping": ping,
            "stability": stability,
        }

    def speed_samples(self) -> list[tuple[float, Any]]:
        result = []
        for item in (getattr(self.config, "speed_history", None) or [])[:40]:
            if not isinstance(item, dict):
                continue
            stamp = item.get("at")
            when = datetime.fromtimestamp(stamp) if isinstance(stamp, (int, float)) else datetime.now()
            result.append((float(item.get("mbps", 0) or 0), when))
        if not result and self.config.last_speed_mbps:
            stamp = self.config.last_speed_at or 0
            when = datetime.fromtimestamp(stamp) if stamp else datetime.now()
            result.append((float(self.config.last_speed_mbps), when))
        return result

    def autopilot_check(self) -> None:
        """Если здоровье долго ниже порога — вернуть доверенный пресет этой сети."""
        if not getattr(self.config, "autopilot", True):
            return
        if not self.engine_running or self.scan.running or not self.elevated:
            self._low_health_since = 0.0
            return
        health = self.health()
        if not health.get("has_data"):
            return
        now = time.monotonic()
        threshold = int(getattr(self.config, "autopilot_threshold", 35))
        if health["score"] >= threshold:
            self._low_health_since = 0.0
            return
        if not getattr(self, "_low_health_since", 0.0):
            self._low_health_since = now
            return
        minutes = max(1, int(getattr(self.config, "autopilot_minutes", 10)))
        if now - self._low_health_since < minutes * 60:
            return
        cooldown = max(1, int(getattr(self.config, "autopilot_cooldown_minutes", 30)))
        if now - getattr(self, "_autopilot_at", 0.0) < cooldown * 60:
            return
        from .behaviors import network_name

        network = network_name()
        trusted = getattr(self.config, "best_presets", None) or {}
        target = str(trusted.get(network, "") or "")
        if not target or target.lower() == str(self.config.preset).lower():
            self._low_health_since = 0.0
            return
        self.journal.warn(
            f"Автопилот: здоровье {health['score']} < {threshold} — возвращаю доверенный пресет {target}"
        )
        started, error = self.start_preset(target)
        self._autopilot_at = now
        self._low_health_since = 0.0
        if started:
            self.notify("Автопилот", f"Низкое здоровье — вернул пресет {target}")
        else:
            self.journal.warn("Автопилот: " + error)

    def check_updates_quietly(self) -> None:
        """Раз в сутки проверить манифест Python-сборки; ошибки — только в журнал."""
        if not getattr(self.config, "check_app_updates", True):
            return
        import time as _time

        if _time.time() - float(getattr(self.config, "update_checked_at", 0.0) or 0.0) < 86400:
            return
        url = str(getattr(self.config, "update_manifest_url", "") or "")
        if not url:
            return
        self.config.update_checked_at = _time.time()
        self.save()
        from . import updateguard

        info = updateguard.check(url, self.version)
        if info.error and info.error != "обновлений нет":
            self.journal.warn("Проверка обновлений: " + info.error)
        elif updateguard.is_newer(info.latest, self.version):
            self.journal.info(f"Доступна версия {info.latest} — Настройки → Программа → Проверить обновления")
            self.notify("Обновление", f"Доступна версия {info.latest}")

    def record_health_day(self) -> None:
        days = getattr(self.config, "health_days", None)
        if not isinstance(days, list):
            days = []
            self.config.health_days = days
        today = time.strftime("%Y-%m-%d")
        day = next((item for item in days if item.get("date") == today), None)
        if day is None:
            day = {"date": today}
            days.insert(0, day)
        health = self.health()
        day.update({
            "ok": health["ok"], "total": health["total"], "speed": int(health["mbps"]),
            "restarts": int(getattr(self, "_restarts", 0)), "errors": self.journal.errors,
        })
        del days[30:]

    def health_days_summary(self) -> str:
        days = getattr(self.config, "health_days", None) or []
        if not days:
            return "ещё нет данных"
        parts = []
        for item in days[:5]:
            date = str(item.get("date", ""))
            if len(date) >= 10:
                date = date[8:10] + "." + date[5:7]
            line = f"{date}: {item.get('ok', 0)}/{item.get('total', 4)}"
            if item.get("speed"):
                line += f" · {item['speed']} Мбит/с"
            parts.append(line)
        return " · ".join(parts)

    def remember_scan_results(self, fingerprint: str = "") -> None:
        """Сохранить результаты всех проверенных пресетов для отпечатка сети."""
        if not fingerprint:
            return
        from . import scanhistory

        skipped = {"не удалось проверить", "бюджет времени подбора исчерпан", "подбор отменён"}
        changed = False
        for row in self.scan.results:
            if row.runs <= 0 and (not row.error or row.error in skipped):
                continue
            scanhistory.record(
                self.config, fingerprint, row.preset,
                ok=row.ok, total=row.total, score=row.score,
                stability=row.stability, runs=row.runs, mbps=row.mbps, error=row.error,
            )
            changed = True
        if changed:
            self.save()

    def remember_scan_result(self, preset: str, fingerprint: str = "") -> None:
        row = next((item for item in self.scan.results if item.preset.lower() == preset.lower()), None)
        if row is None:
            return
        previous = str(self.config.preset or "")
        self.config.preset = preset
        if previous and previous.lower() != preset.lower():
            self.config.previous_preset = previous
        self.config.last_scan_at = time.time()
        self.config.last_stability = row.stability
        history = getattr(self.config, "scan_history", None)
        if not isinstance(history, list):
            history = []
            self.config.scan_history = history
        history.insert(0, {
            "at": time.time(), "preset": row.preset, "ok": row.ok, "total": row.total,
            "ping": row.ping, "mbps": row.mbps, "stability": row.stability,
            "fingerprint": fingerprint,
            "failed": [str(item.get("name") or "?") for item in row.checks
                       if not item.get("ok")],
        })
        del history[10:]
        if fingerprint:
            from . import scanhistory

            mapped = getattr(self.config, "fingerprint_presets", None)
            if not isinstance(mapped, dict):
                mapped = {}
                self.config.fingerprint_presets = mapped
            mapped[fingerprint] = preset
            trend_data = scanhistory.trend(self.config, fingerprint, preset)
            if trend_data.get("degraded"):
                self.journal.warn(
                    f"Пресет {preset}: {scanhistory.trend_text(trend_data)}"
                )
        try:
            from .behaviors import network_name

            name = network_name()
            if name and preset:
                best = getattr(self.config, "best_presets", None)
                if not isinstance(best, dict):
                    best = {}
                    self.config.best_presets = best
                best[name] = preset
        except Exception:  # noqa: BLE001,S110 - имя сети не критично
            pass
        self.save()

    def scan_trend_text(self, preset: str = "") -> str:
        """Короткий тренд пресета на текущей сети (для карточки/истории)."""
        from . import scanhistory

        preset = preset or str(self.scan.best or self.config.preset or "")
        fingerprint = str(self._fingerprint_cached() or "")
        if not preset or not fingerprint:
            return ""
        return scanhistory.trend_text(scanhistory.trend(self.config, fingerprint, preset))

    def save(self) -> None:
        try:
            from .health import ConfigHistory

            # Снимок делаем ДО записи: это предыдущее рабочее состояние,
            # к которому можно вернуться, если новые настройки окажутся плохими.
            ConfigHistory(self.data_dir).capture(self.store.path)
        except Exception:  # noqa: BLE001,S110 - история настроек не критична
            pass
        try:
            self.store.save(self.config)
            self._save_failed = False
        except OSError as error:
            self._save_failed = True
            self.journal.warn(f"Настройки не сохранены: {error}")

    # --- глобальные горячие клавиши (MainWindow.InstallHotkeys)
    def apply_hotkeys(self) -> None:
        from .hotkeys import HotkeyManager

        manager = getattr(self, "_hotkeys", None)
        if manager is not None:
            manager.stop()
            self._hotkeys = None
        if not self.config.hotkeys:
            return
        letters = {
            "bypass": str(self.config.hotkey_bypass or "Z").strip().upper()[:1],
            "vpn": str(self.config.hotkey_vpn or "V").strip().upper()[:1],
            "discord": str(self.config.hotkey_discord or "D").strip().upper()[:1],
        }
        callbacks = {
            "bypass": self.hotkey_bypass,
            "vpn": self.hotkey_vpn,
            "discord": self.hotkey_discord,
        }
        bindings = {}
        for name, letter in letters.items():
            if len(letter) == 1 and letter.isalpha():
                bindings[f"Ctrl+Alt+{letter}"] = callbacks[name]
        if not bindings:
            return
        self._hotkeys = HotkeyManager(bindings)
        registered = self._hotkeys.start()
        self.journal.info(
            "Горячие клавиши: " + (" ".join(sorted(bindings)) if registered
                                    else "заняты другой программой"))

    def hotkey_bypass(self) -> None:
        self.toggle_bypass()

    def hotkey_vpn(self) -> None:
        self.toggle_vpn()

    def hotkey_discord(self) -> None:
        from . import portable

        portable.restart_discord()

    # --- проверки
    def checks_hint(self) -> str:
        return self.checks.hint()

    @property
    def checks_list(self) -> list[dict[str, Any]]:
        return self.checks.results

    def start_checks(self, discord_only: bool = False) -> None:
        if self.checks.running:
            return
        self.checks.running = True
        self.checks.revision += 1
        threading.Thread(target=self._run_checks, args=(discord_only,), daemon=True).start()

    def _run_checks(self, discord_only: bool) -> None:
        targets = self.effective_targets()
        if discord_only:
            targets = [item for item in targets if "discord" in str(item.get("name", "")).lower()]
        try:
            results = run_checks(targets, self.config.check_timeout, self.config.check_attempts,
                                 self.config.tls_mode)
        except Exception as error:  # noqa: BLE001 - проверка не должна ронять окно
            self.journal.warn(f"Проверки не выполнены: {error}")
            self.checks.running = False
            self.checks.revision += 1
            return
        rows = []
        for item in results:
            rows.append({
                "name": item.name, "ok": item.ok, "ms": item.ms,
                "cause": getattr(item, "cause", ""), "error": getattr(item, "error", ""),
            })
            detail = "ок" if item.ok else (getattr(item, "cause", "") or "сеть")
            self.journal.info(f"Проверка {item.name}: {detail}")
        ok = sum(1 for item in results if item.ok)
        self.journal.info(f"Проверки: {ok} из {len(results)} доступны")
        self.checks.results = rows
        self.checks.running = False
        self.config.last_ok_count = ok
        self.save()
        self.checks.revision += 1

    def effective_targets(self) -> list[dict[str, Any]]:
        """CheckEngine.WithEssentials: базовые цели плюс Discord, если его нет."""
        targets = [dict(item) for item in (self.config.targets or [])]
        names = {str(item.get("name", "")).lower() for item in targets}
        if not any("discord" in name for name in names):
            targets.append({"name": "Discord", "url": "https://discord.com", "kind": "http"})
        return targets

    # --- сценарии
    def scenario_preset(self, scenario: str) -> str:
        presets = list(self.config.presets) or list_presets(self.config.zapret_dir)
        if not presets:
            return ""
        marker = {"games": "ALT", "stream": "FAKE TLS AUTO", "max": "EXP",
                  "browser": "TLS"}.get(scenario, "")
        if marker:
            for name in presets:
                if marker.lower() in name.lower():
                    return name
        for name in presets:
            if name.lower() == "general.bat":
                return name
        return presets[0]

    def refresh_presets(self) -> None:
        """Пресеты в конфиге не должны расходиться с .bat в папке zapret."""
        if not self.config.zapret_dir:
            return
        scanned = list_presets(self.config.zapret_dir)
        if not scanned:
            return
        if list(self.config.presets) != scanned:
            self.config.presets = scanned
            if self.config.preset not in scanned:
                self.config.preset = scanned[0]
            self.save()

    def apply_scenario(self, scenario: str) -> None:
        self.refresh_presets()
        self.config.scenario = scenario
        self.config.quic = scenario == "max"
        self.config.discord_udp = True
        preset = self.scenario_preset(scenario)
        if scenario == "browser" and preset:
            ok, info = browserpreset.build(self.config.zapret_dir, preset, bool(self.config.browser_voice))
            if ok:
                preset = browserpreset.NAME
                if preset not in self.config.presets:
                    self.config.presets.append(preset)
                self.journal.info("Пресет браузера: browser-only.bat (TCP 80,443 · UDP 443)")
            else:
                self.journal.warn("Не удалось собрать пресет для браузера: " + info)
        if preset:
            self.config.preset = preset
            if self.engine_running and self.elevated:
                self.start_preset(preset)
        self.journal.info("Сценарий: {}{}".format(scenario_title(scenario),
                                              " · пресет " + preset if preset else ""))
        self.save()

    # --- обход и VPN
    def toggle_bypass(self) -> str:
        if not self.elevated:
            return "Запуск обхода требует прав администратора: перезапустите программу от имени администратора"
        if self.scan.running:
            self.journal.info("Идёт подбор пресета — дождитесь результата")
            return ""
        if self.engine.running:
            self.engine.stop()
            self.save()
            return ""
        if self.config.auto_scan and len(self.config.presets) > 1:
            self.scan.start()
            return ""
        preset = self.config.preset or self.scenario_preset(self.config.scenario)
        _, error = self.start_preset(preset)
        return error

    def toggle_vpn(self) -> str:
        """Подключить/отключить выбранный VPN: Xray, INCY или сторонний клиент."""
        from . import vpn as vpn_module

        # Сначала смотрим уже вычисленное состояние (его обновляет тик), чтобы
        # кнопка не показывала «определяется…». Если проверка ещё не готова —
        # считаем синхронно: это действие пользователя, а не отрисовка.
        info = self.vpn_info
        if info.get("source") in ("pending", "error"):
            info = self._vpn_resolve()
        source = str(info.get("source") or "")
        if source == "xray":
            if self.xray.running:
                self.xray.stop()
                self._cache.pop("vpn_info", None)
                return ""
            starter = getattr(self.xray, "start_with_failover", self.xray.start)
            ok, error = starter()
            self._cache.pop("vpn_info", None)
            if ok:
                self.save()
                self.prepare_refilter_async()
            return "" if ok else error
        if source == "incy":
            if self.incy.running:
                self.incy.stop()
                self._cache.pop("incy_running", None)
                return ""
            started, error = self.incy.start()
            self._cache.pop("incy_running", None)
            return "" if started else error
        if source in ("configured", "detected"):
            exe = str(getattr(self.config, "vpn_exe", "") or "")
            if info.get("running"):
                if not exe:
                    return ("Клиент управляется своей программой — "
                            "закройте его в его окне")
                name = Path(exe).name.lower()
                from . import winproc

                pids = winproc.process_ids([name]).get(name, [])
                for pid in pids:
                    winproc.terminate(pid, expected_names=(name,))
                self._cache.pop("vpn_info", None)
                return ""
            if not exe:
                return ("Запустите VPN-клиент и нажмите «Определить автоматически», "
                        "или укажите программу клиента в настройках")
            if not Path(exe).is_file():
                return "Файл клиента не найден: " + exe
            import shlex

            from . import winproc

            command = [exe] + shlex.split(str(getattr(self.config, "vpn_args", "") or ""))
            try:
                winproc.popen_hidden(command, cwd=str(Path(exe).parent))
            except OSError as error:
                return f"Клиент не запустился: {error}"
            port = int(getattr(self.config, "vpn_port", 0) or 0)
            host = str(getattr(self.config, "vpn_host", "127.0.0.1") or "127.0.0.1")
            for _ in range(16):
                time.sleep(0.5)
                if port and vpn_module.probe_socks(host, port, 0.2):
                    self._cache.pop("vpn_info", None)
                    return ""
                if port and vpn_module.probe_http(host, port, 0.2):
                    self._cache.pop("vpn_info", None)
                    return ""
            return "Клиент запущен, но прокси не ответил — проверьте порт"
        if source == "system":
            return "Системный VPN управляется своей программой"
        return str(info.get("note") or "VPN не найден")

    def stop_all(self) -> None:
        self.engine.stop()
        self.incy.stop()
        if self.config.kill_switch and killswitch.active():
            _ok, info = killswitch.disable()
            self.journal.info("Kill switch: " + info)
        self.journal.info("Всё выключено: обход, VPN, прокси")

    # --- фоновый кэш: тяжёлые проверки не блокируют отрисовку
    def _bg_cache(self, name: str, ttl: float, producer, default):
        """Вернуть кэш; если он устарел — обновить в фоне, не ожидая ответа.

        Первый вызов отдаёт ``default`` (обычно «проверяется…»), поток кладёт
        результат в ``_cache`` и поднимает ``_cache_dirty``, чтобы тик
        перерисовал экран. Так PowerShell/netsh больше не держат UI.
        """
        now = time.monotonic()
        entry = self._cache.get(name)
        if entry and now - entry[0] < ttl:
            return entry[1]
        value = entry[1] if entry else default
        with self._cache_lock:
            if name in self._pending:
                return value
            self._pending.add(name)

        def worker() -> None:
            with self._probe_slots:  # не больше трёх PowerShell/netsh разом
                try:
                    result = producer()
                except Exception as error:  # noqa: BLE001 - проверка не должна ронять окно
                    self.journal.warn(f"Проверка {name}: {error}")
                    result = default
                if result is None:
                    result = default
            self._cache[name] = (time.monotonic(), result)
            with self._cache_lock:
                self._pending.discard(name)
            self._cache_dirty = True

        threading.Thread(target=worker, daemon=True, name=f"probe-{name}").start()
        return value

    # --- фоновые задачи с прогрессом (обновление, сетевые проверки)
    def start_job(self, name: str, title: str, worker) -> bool:
        """Запустить задачу в фоне; повторный запуск той же задачи игнорируется.

        ``worker(report)`` получает ``report(percent=None, message=None)`` и
        возвращает dict с ``ok``/``error``/``message``. Результат виден в
        ``job_line`` (строка тика) и в журнале.
        """
        with self._jobs_lock:
            current = self.jobs.get(name)
            if current and not current.get("done"):
                return False
            job = {"name": name, "title": title, "percent": 0, "message": "",
                   "done": False, "ok": None, "error": "", "started": time.time()}
            self.jobs[name] = job

        def report(percent=None, message=None) -> None:
            with self._jobs_lock:
                if percent is not None:
                    job["percent"] = max(0, min(100, int(percent)))
                if message:
                    job["message"] = str(message)

        def run() -> None:
            ok, error = True, ""
            try:
                result = worker(report)
                if isinstance(result, dict):
                    ok = bool(result.get("ok", True))
                    error = str(result.get("error") or "")
                    if ok and result.get("message"):
                        job["message"] = str(result["message"])
            except Exception as exc:  # noqa: BLE001 - задача не должна ронять окно
                ok, error = False, f"{type(exc).__name__}: {exc}"
            # Сначала журнал, потом признак «готово»: иначе тест/UI увидит
            # завершённую задачу раньше, чем появится её запись в журнале.
            if ok:
                self.journal.info(f"{title}: готово" +
                                  (f" · {job['message']}" if job["message"] else ""))
            else:
                self.journal.error(f"{title}: {error or 'ошибка'}")
            with self._jobs_lock:
                job.update(done=True, ok=ok, error=error)
                if ok:
                    job["percent"] = 100
            self._cache_dirty = True

        threading.Thread(target=run, daemon=True, name=f"job-{name}").start()
        return True

    def job(self, name: str) -> dict[str, Any] | None:
        with self._jobs_lock:
            job = self.jobs.get(name)
            return dict(job) if job else None

    def job_line(self, name: str) -> str:
        job = self.job(name)
        if not job:
            return ""
        if job.get("done"):
            prefix = "готово" if job.get("ok") else "ошибка"
            tail = job.get("message") or job.get("error") or ""
            return f"{prefix} · {tail}" if tail else prefix
        parts = [str(job.get("message") or job.get("title") or "")]
        if job.get("percent"):
            parts.append(f"{job['percent']}%")
        return " · ".join(part for part in parts if part)

    def job_percent(self, name: str) -> int:
        job = self.job(name)
        if not job:
            return 0
        return 100 if job.get("done") else int(job.get("percent") or 0)

    def warm_caches(self) -> None:
        """Разогреть тяжёлые проверки сразу после открытия окна."""
        for name in ("ipv6_state", "network_name", "conflicts_text", "doh_state",
                     "tun_info", "refilter_info", "components_rows", "vpn_info",
                     "system_dns_state", "dns_verdict_text", "ipv6_verdict_text",
                     "browser_probe_ok", "fingerprint"):
            try:
                getattr(self, name)
            except Exception as error:  # noqa: BLE001 - прогрев не критичен
                self.journal.warn(f"Прогрев {name}: {error}")

    # --- кэш медленных проверок (tasklist, sc query) на пару секунд
    def _cached(self, name: str, ttl: float, producer):
        now = time.monotonic()
        entry = self._cache.get(name)
        if entry and now - entry[0] < ttl:
            return entry[1]
        try:
            value = producer()
        except Exception:  # noqa: BLE001 - диагностика не должна падать
            value = None
        self._cache[name] = (now, value)
        return value

    # --- общие свойства
    @property
    def data_dir(self) -> Path:
        return self.store.path.parent

    @property
    def save_failed(self) -> bool:
        return self._save_failed

    @property
    def zapret_dir(self) -> str:
        return self.config.zapret_dir

    @property
    def zapret_installed(self) -> bool:
        return self._cached("installed", 2.0, lambda: self.engine.installed) or False

    @property
    def windivert_present(self) -> bool:
        def check() -> bool:
            base = Path(self.config.zapret_dir) / "bin"
            return (base / "WinDivert.dll").is_file() or (base / "WinDivert64.sys").is_file()
        return self._cached("windivert", 5.0, check) or False

    @property
    def presets_count(self) -> int:
        return len(self.config.presets)

    @property
    def preset_options(self) -> list[str]:
        if self.config.presets:
            return list(self.config.presets)
        return list_presets(self.config.zapret_dir)

    @property
    def preset_index(self) -> int:
        options = self.preset_options
        for index, name in enumerate(options):
            if name.lower() == str(self.config.preset).lower():
                return index
        return 0

    @property
    def driver_state(self) -> str:
        return self._cached("driver", 3.0, self.engine.driver_state) or "неизвестно"

    @property
    def foreign_count(self) -> int:
        return len(self._cached("foreign", 3.0, self.engine.foreign_pids) or [])

    @property
    def tun_info(self) -> dict[str, Any]:
        """Состояние TUN: adapter/route проверяются в фоне (netsh + PowerShell)."""
        from . import tun

        default = {"available": False, "enabled": False, "running": False,
                   "adapter": False, "route": False, "reason": "проверяется…"}
        value = self._bg_cache("tun_state", 30.0,
                               lambda: tun.status(self.data_dir), default)
        return value if isinstance(value, dict) else default

    def _tun_server_hosts(self, info: dict[str, Any] | None = None) -> str:
        """Адреса VPN-сервера для anti-loop: Xray — из конфига, сторонний — из TCP-таблицы."""
        from . import winproc

        info = info if isinstance(info, dict) else self.vpn_info
        if str(info.get("kind") or "") != "socks5" or not int(info.get("port") or 0):
            return ""
        if info.get("source") == "xray":
            server = self.xray._server() or {}
            return str(server.get("host") or "")
        pids: set[int] = set()
        try:
            pid = int(info.get("pid") or 0)
        except (TypeError, ValueError):
            pid = 0
        if pid > 0:
            pids.add(pid)
        exe = str(info.get("exe") or getattr(self.config, "vpn_exe", "") or "")
        if not exe and info.get("source") == "incy":
            exe = str(getattr(self.config, "incy_exe", "") or "")
        if exe:
            name = Path(exe).name.lower()
            try:
                pids.update(winproc.process_ids([name]).get(name, []))
            except Exception:  # noqa: BLE001,S110 - перечисление процессов не критично
                pass
        if not pids and info.get("source") == "incy":
            try:
                pids.update(self.incy._processes())
            except Exception:  # noqa: BLE001,S110
                pass
        if not pids:
            return ""
        from . import vpn as vpn_module

        return ",".join(vpn_module.remote_endpoints(sorted(pids))[:8])

    @property
    def tun_server_hosts(self) -> str:
        return str(self._cached("tun_server_hosts", 5.0,
                                lambda: self._tun_server_hosts()) or "")

    @property
    def tun_block_reason(self) -> str:
        """Причина, по которой чип TUN должен быть неактивен (пусто — можно)."""
        info = self.vpn_info
        if not info.get("running") or not int(info.get("port") or 0):
            return "сначала подключите VPN-клиент"
        if str(info.get("kind") or "") != "socks5":
            return "нужен SOCKS5-прокси (HTTP не поддерживается)"
        if not self.tun_server_hosts:
            return "адрес VPN-сервера не определён — TUN недоступен"
        return ""

    @property
    def refilter_info(self) -> dict[str, Any]:
        """Список Re:filter: разбор 1.7 МБ GeoSite идёт в фоне."""
        from . import refilter

        default = {"installed": False, "count": 0, "size": 0, "updated": 0.0,
                   "version": "", "source": "", "category": "",
                   "enabled": bool(getattr(self.config, "blocked_list_enabled", True))}
        value = self._bg_cache("refilter", 120.0,
                               lambda: refilter.info(self.data_dir, self.config), default)
        return value if isinstance(value, dict) else default

    def refilter_status_text(self, info: dict[str, Any] | None = None) -> str:
        """Человекочитаемое состояние списка: домены, возраст, применён ли."""
        info = info if isinstance(info, dict) else self.refilter_info
        installed = bool(info.get("installed"))
        count = int(info.get("count") or 0)
        if not installed:
            base = "файл не скачан"
        else:
            updated = float(info.get("updated") or 0)
            if updated:
                when = datetime.fromtimestamp(updated)
                age_days = max(0, (datetime.now() - when).days)
                age = "сегодня" if age_days == 0 else (
                    "вчера" if age_days == 1 else f"{age_days} дн. назад")
                base = f"{count} доменов · обновлён {when.strftime('%d.%m.%Y %H:%M')} ({age})"
            else:
                base = f"{count} доменов"
        enabled = bool(info.get("enabled", True))
        if not enabled:
            state_text = "выключен"
        elif installed and self.xray.running:
            state_text = "применён — Xray работает по списку"
        elif installed and self.xray_ready:
            state_text = "ждёт запуска Xray"
        else:
            state_text = "не применён"
        return base + " · " + state_text

    def start_refilter_update_job(self) -> bool:
        """Фоновое обновление Re:filter с перезапуском Xray для применения."""
        from . import refilter

        if self.job("refilter"):
            return False
        state = self

        def worker(report) -> dict[str, Any]:
            def progress(percent: int, done: int, total: int) -> None:
                report(percent=max(1, min(99, int(percent))),
                       message=f"скачиваю список · {done} из {max(1, total)} МБ")

            result = refilter.update(state.data_dir, progress=progress)
            state._cache.pop("refilter", None)
            if not result.get("ok"):
                return {"ok": False, "error": str(result.get("error") or "не удалось")}
            if state.xray.running:
                state.xray.stop()
                restarted, error = state.xray.start()
                if restarted:
                    state.journal.info("Xray перезапущен: список Re:filter обновлён")
                else:
                    state.journal.error("Xray: " + error)
            return {"ok": True, "message": "доменов: " + str(result.get("count") or 0)}

        return self.start_job("refilter", "Обновление списка Re:filter", worker)

    def maybe_refilter_update(self) -> bool:
        """Плановое автообновление Re:filter (по умолчанию раз в сутки)."""
        if not bool(getattr(self.config, "blocked_list_enabled", True)):
            return False
        if not bool(getattr(self.config, "refilter_auto_update", True)):
            return False
        if self.job("refilter"):
            return False
        from . import refilter

        try:
            hours = max(1, int(getattr(self.config, "refilter_update_interval_hours", 24) or 24))
        except (TypeError, ValueError):
            hours = 24
        # Планово обновляем только уже установленный список; первичную
        # автозагрузку при запуске Xray делает prepare_refilter_async().
        if not refilter.path(self.data_dir).is_file():
            return False
        if not refilter.due_for_update(self.data_dir, hours):
            return False
        return self.start_refilter_update_job()

    @property
    def components_rows(self) -> list[dict[str, Any]]:
        """Строки менеджера компонентов (версии читаются в фоне)."""
        from . import components

        value = self._bg_cache("components", 120.0,
                               lambda: components.status(self.data_dir, self.config), [])
        return value if isinstance(value, list) else []

    @property
    def traffic_rates(self) -> dict[str, Any]:
        """Скорости по путям; опрос не чаще раза в 2 с."""
        from . import traffic

        if self._demo_rates:
            return self._traffic_state
        now = time.monotonic()
        if self._traffic_at and now - self._traffic_at < 3.0:
            return self._traffic_state
        self._traffic_at = now
        if self._traffic_busy:
            return self._traffic_state
        # `xray api statsquery` — отдельный процесс: считаем в фоне, чтобы тик
        # интерфейса не ждал ответа.
        self._traffic_busy = True

        def worker() -> None:
            try:
                if self._traffic is None:
                    self._traffic = traffic.Rates(xray_exe=self.xray.exe_path)
                self._traffic_state = self._traffic.update()
            except Exception:  # noqa: BLE001 - счётчик не должен ронять тик
                self._traffic_state = {}
            finally:
                self._traffic_busy = False

        threading.Thread(target=worker, daemon=True).start()
        return self._traffic_state

    @property
    def engine_running(self) -> bool:
        """Состояние движка с коротким кэшем: опрос идёт раз в секунду."""
        return bool(self._cached("engine", 1.5, lambda: self.engine.running))

    @property
    def incy_installed(self) -> bool:
        return bool(self.incy.installed)

    @property
    def incy_exe(self) -> str:
        return str(getattr(self.config, "incy_exe", "") or "")

    @property
    def incy_running(self) -> bool:
        """Проверка порта INCY бывает медленной (0.5–1 с) — считаем в фоне."""
        return bool(self._bg_cache("incy_running", 2.0,
                                   lambda: self.incy.running, False))

    @property
    def xray_running(self) -> bool:
        return bool(self.xray.running)

    @property
    def xray_ready(self) -> bool:
        return bool(self.xray.exe_path)

    @property
    def xray_server_names(self) -> list[str]:
        return [str(item.get("name") or "") for item in self.config.servers
                if str(item.get("name") or "")]

    @property
    def xray_server_index(self) -> int:
        names = self.xray_server_names
        current = str(getattr(self.config, "xray_server", "") or "")
        return names.index(current) if current in names else 0

    def xray_health_for(self, name: str) -> str:
        """Короткая строка здоровья сервера для списка Xray."""
        health = getattr(self.config, "xray_health", None)
        entry = health.get(name) if isinstance(health, dict) else None
        if not isinstance(entry, dict) or not entry:
            return ""
        if entry.get("ok"):
            return f"✓ {int(entry.get('latency_ms') or 0)} мс"
        return "✗ " + str(entry.get("error") or "недоступен")[:36]

    def start_xray_health_job(self) -> bool:
        """Фоновая проверка серверов Xray и автопереключение при падении активного."""
        from . import xray

        if self.job("xray_health"):
            return False
        state = self

        def worker(report) -> dict[str, Any]:
            report(message="проверяю серверы Xray…", percent=10)
            servers = [item for item in (state.config.servers or []) if isinstance(item, dict)]
            results = xray.probe_servers(servers, timeout=1.5)
            health = getattr(state.config, "xray_health", None)
            if not isinstance(health, dict):
                health = {}
            if not isinstance(state.config.xray_health, dict):
                state.config.xray_health = health
            health = state.config.xray_health
            health.update(results)
            state.config.xray_health_checked_at = time.time()
            state.save()
            healthy = [name for name, item in results.items() if item.get("ok")]
            if (state.xray.running and bool(getattr(state.config, "xray_auto_failover", True))
                    and results):
                active = str(getattr(state.config, "xray_server", "") or "")
                active_entry = results.get(active, {})
                if not active_entry.get("ok"):
                    candidates = sorted(
                        (int(item.get("latency_ms") or 99999), name)
                        for name, item in results.items()
                        if item.get("ok") and name != active
                    )
                    if candidates:
                        chosen = candidates[0][1]
                        target = next((item for item in servers
                                       if str(item.get("name") or "") == chosen), None)
                        if target is not None:
                            state.journal.warn(
                                f"Xray: сервер «{active or '—'}» недоступен — "
                                f"переключаю на «{chosen}»"
                            )
                            state.xray.stop()
                            ok, error = state.xray.start_with_failover(target)
                            if ok:
                                state.config.xray_server = chosen
                                state.save()
                                state.journal.info(f"Xray переключён на «{chosen}»")
                            else:
                                state.journal.error("Xray: автопереключение не удалось: " + error)
            return {"ok": True,
                    "message": f"доступно {len(healthy)} из {len(results)} серверов"}

        return self.start_job("xray_health", "Проверка серверов Xray", worker)

    def maybe_xray_health_check(self) -> bool:
        """Запустить периодическую проверку, если Xray работает и пришло время."""
        if not self.xray.running:
            return False
        if not bool(getattr(self.config, "xray_health_watch", True)):
            return False
        try:
            interval = max(1, int(getattr(self.config, "xray_health_interval_minutes", 5) or 5)) * 60
        except (TypeError, ValueError):
            interval = 300
        try:
            last = float(getattr(self.config, "xray_health_checked_at", 0) or 0)
        except (TypeError, ValueError):
            last = 0.0
        if time.time() - last < interval:
            return False
        return self.start_xray_health_job()

    def start_xray_subscription_update(self) -> bool:
        """Фоново обновить сохранённую Xray-подписку и слить серверы."""
        from . import xray

        url = str(getattr(self.config, "xray_subscription_url", "") or "").strip()
        if not url:
            return False
        if self.job("xray_sub"):
            return False
        state = self

        def worker(report) -> dict[str, Any]:
            report(message="обновляю подписку Xray…", percent=10)
            state.config.xray_subscription_tried_at = time.time()
            state.save()
            servers, error = xray.fetch_subscription(url)
            if error:
                return {"ok": False, "error": error}
            for server in servers:
                server["subscription"] = url
            # Старые серверы этой подписки заменяем свежими; ручные — сохраняем.
            kept = [item for item in (state.config.servers or [])
                    if str(item.get("link") or "") and item.get("subscription") != url]
            links = {str(item.get("link") or "") for item in kept}
            fresh = []
            for server in servers:
                link = str(server.get("link") or "")
                if not link or link in links:
                    continue
                links.add(link)
                fresh.append(server)
            state.config.servers = kept + fresh
            names = [str(item.get("name") or "") for item in state.config.servers]
            if str(state.config.xray_server or "") not in names:
                state.config.xray_server = next((name for name in names if name), "")
            state.config.xray_subscription_updated_at = time.time()
            state.save()
            state.journal.info(
                f"Подписка Xray обновлена: серверов {len(state.config.servers)} (+{len(fresh)})"
            )
            return {"ok": True,
                    "message": f"серверов: {len(state.config.servers)} (+{len(fresh)})"}

        return self.start_job("xray_sub", "Обновление подписки Xray", worker)

    def maybe_xray_subscription_update(self) -> bool:
        """Автообновление подписки по расписанию (по умолчанию раз в 24 ч)."""
        if not bool(getattr(self.config, "xray_auto_update_subscriptions", True)):
            return False
        url = str(getattr(self.config, "xray_subscription_url", "") or "").strip()
        if not url or self.job("xray_sub"):
            return False
        try:
            interval = max(1, int(getattr(self.config,
                                                   "xray_subscription_interval_hours", 24) or 24)) * 3600
            last = max(float(getattr(self.config, "xray_subscription_tried_at", 0) or 0),
                       float(getattr(self.config, "xray_subscription_updated_at", 0) or 0))
        except (TypeError, ValueError):
            interval, last = 86400, 0.0
        if time.time() - last < interval:
            return False
        return self.start_xray_subscription_update()

    @property
    def vpn_port_open(self) -> bool:
        return bool(self._bg_cache("vpn_port", 20.0, getattr(self.incy, "port_open", self.incy.probe_port), False))

    @property
    def lan_password(self) -> str:
        from .dpapi import unprotect

        encrypted = getattr(self.config, "lan_password_enc", "") or ""
        if encrypted:
            try:
                return unprotect(encrypted)
            except Exception:  # noqa: BLE001
                return ""
        return str(getattr(self.config, "lan_password", "") or "")

    @property
    def lan_address(self) -> str:
        host = "0.0.0.0" if getattr(self.config, "lan_allow_lan", False) else "127.0.0.1"
        return "http://{}:{}".format(host, getattr(self.config, "lan_port", 10809))

    @property
    def lan_running(self) -> bool:
        server = getattr(self, "lan", None)
        return bool(server and server.running)

    @property
    def ipv6_state(self) -> str:
        from . import ipv6

        def produce() -> str:
            try:
                adapter, bound = ipv6.status()
            except Exception:  # noqa: BLE001
                return "неизвестно"
            if bound is None:
                return "неизвестно"
            return ("включён на " + adapter) if bound else ("выключен на " + adapter)

        return str(self._bg_cache("ipv6_state", 120.0, produce, "проверяется…"))

    @property
    def system_dns_state(self) -> tuple[bool, str]:
        """Системный DNS: (работает, текст) — проверка резолва в фоне."""
        from . import netinfo

        return self._bg_cache("system_dns", 120.0, netinfo.system_dns,
                              (True, "проверяется…"))

    @property
    def dns_verdict_text(self) -> str:
        from . import netinfo

        return str(self._bg_cache(
            "dns_verdict", 120.0,
            lambda: netinfo.dns_verdict(str(self.doh_state)), "не проверялось"))

    @property
    def ipv6_verdict_text(self) -> str:
        from . import netinfo

        def produce() -> str:
            try:
                vpn = bool(getattr(getattr(self, "incy", None), "running", False))
            except Exception:  # noqa: BLE001
                vpn = False
            return netinfo.ipv6_verdict(vpn)

        return str(self._bg_cache("ipv6_verdict", 120.0, produce, "не проверялось"))

    @property
    def browser_probe_ok(self) -> bool:
        from . import browserprobe

        return bool(self._bg_cache("browser_probe", 120.0, browserprobe.ok, False))

    @property
    def doh_state(self) -> str:
        from . import zapret_tools

        return str(self._bg_cache("doh", 600.0, zapret_tools.doh_state, "неизвестно"))

    @property
    def fingerprint(self) -> str:
        """Отпечаток сети: считается в фоне и кэшируется на 5 минут, как в C#."""
        import threading

        entry = self._cache.get("fingerprint")
        if entry is None:
            self._cache["fingerprint"] = (time.monotonic(), "")
            threading.Thread(target=self._prime_fingerprint, daemon=True).start()
            return ""
        if time.monotonic() - entry[0] > 300:
            threading.Thread(target=self._prime_fingerprint, daemon=True).start()
        return entry[1]

    def _fingerprint_cached(self) -> str:
        """Уже посчитанный отпечаток без запуска фонового PowerShell."""
        entry = self._cache.get("fingerprint")
        return str(entry[1] or "") if entry else ""

    def _prime_fingerprint(self) -> None:
        from . import netinfo

        try:
            value = netinfo.fingerprint()
        except Exception as error:  # noqa: BLE001 - отпечаток не критичен
            self.journal.warn(f"Отпечаток сети: {error}")
            return
        if value:
            self._cache["fingerprint"] = (time.monotonic(), value)

    def start_preset(self, preset: str) -> tuple[bool, str]:
        """Запуск пресета с запоминанием предыдущего (Engine.StartPreset)."""
        started_at = time.perf_counter()
        if self.safe_mode_run:
            return False, "безопасный режим: обход отключён (смотрите журнал)"
        if not preset:
            return False, "не выбран пресет"
        if (self.config.scenario.lower() == "browser"
                and preset.lower() == browserpreset.NAME
                and not (Path(self.config.zapret_dir) / browserpreset.NAME).is_file()):
            base = self.scenario_preset("browser")
            if base:
                browserpreset.build(self.config.zapret_dir, base, bool(self.config.browser_voice))
        previous = str(self.config.preset or "")
        if previous and previous != preset:
            self.config.previous_preset = previous
        started, error = self.engine.start(preset)
        self.events.record(
            "start_preset", "ok" if started else "error",
            preset + ((" · " + error) if error else ""),
            (time.perf_counter() - started_at) * 1000,
        )
        if not started:
            if self.config.kill_switch and self.elevated:
                _ok, info = killswitch.enable()
                self.journal.warn("Kill switch: " + info)
                if _ok:
                    self.notify("Kill switch",
                                "Обход не запустился — трафик заблокирован, снимите в диагностике")
            return False, error
        if self.config.kill_switch and killswitch.active():
            _ok, info = killswitch.disable()
            self.journal.info("Kill switch: " + info)
        self.config.preset = preset
        self._bypass_started = True
        self._restarts = 0
        if self.config.rollback_on_worse and self.config.previous_preset:
            self._verify_at = time.monotonic() + 9
            self._verified_current = False
        self.save()
        return True, ""

    def verify_after_switch(self) -> None:
        """Проверка после смены пресета и откат, если стало хуже (VerifyAfterSwitch)."""
        if not self.config.rollback_on_worse or self._verified_current or not self._verify_at:
            return
        if time.monotonic() < self._verify_at:
            return
        self._verified_current = True
        if not self.engine_running or self.scan.running:
            return
        previous = self.config.previous_preset
        if not previous or previous.lower() == str(self.config.preset).lower():
            return
        threading.Thread(target=self._verify_worker, args=(previous,), daemon=True).start()

    def _verify_worker(self, previous: str) -> None:
        try:
            results = run_checks(self.effective_targets(), self.config.check_timeout,
                                 self.config.check_attempts, self.config.tls_mode)
        except Exception as error:  # noqa: BLE001 - проверка не критична
            self.journal.warn(f"Проверка после переключения: {error}")
            return
        ok = sum(1 for item in results if item.ok)
        before = int(self.config.last_ok_count or 0)
        self.config.last_ok_count = ok
        self.save()
        self.journal.info(f"Проверка после переключения: {ok} из {len(results)}")
        if before > 0 and ok + 2 < before:
            self.journal.warn(
                f"Пресет {self.config.preset} хуже предыдущего ({ok} против {before}) — "
                f"возвращаю {previous}")
            self.notify("Откат пресета", f"{previous} оказался лучше — возвращаю")
            self.start_preset(previous)

    def notify(self, title: str, text: str) -> None:
        """Уведомление в трее, как App.Notify."""
        self.journal.info(f"{title}: {text}")
        if self.tray is not None:
            self.tray.notify(text, title)

    def on_startup(self) -> None:
        self.refresh_presets()
        self.warm_caches()
        """После открытия окна: свёрнутый старт, обход при старте, версия zapret."""
        if self.config.start_minimized and self.window is not None:
            self.window.hide()
            if self.tray is not None:
                self.tray.hint()
        threading.Thread(target=self._startup_worker, daemon=True).start()

    def _startup_worker(self) -> None:
        if self.config.start_bypass and self.elevated and not self.engine_running:
            self.journal.info("Старт с обходом: включаю пресет")
            error = self.toggle_bypass()
            if error:
                self.journal.warn(error)
        if self.config.check_zapret_updates:
            from . import zapret_tools

            latest = zapret_tools.latest_version()
            if latest:
                self.config.zapret_latest_version = latest
                self.save()
        try:
            self.maybe_xray_subscription_update()
        except Exception as error:  # noqa: BLE001 - автообновление не критично
            self.journal.warn(f"Подписка Xray: автопроверка не удалась: {error}")
        try:
            self.maybe_refilter_update()
        except Exception as error:  # noqa: BLE001 - расписание не должно ронять старт
            self.journal.warn(f"Re:filter: автообновление не удалось: {error}")

    def prepare_refilter_async(self) -> None:
        """Фоновая автозагрузка Re:filter при запуске Xray (не блокирует UI).

        Если файл уже установлен, воркер сразу выходит. Если его нет и час с
        прошлой попытки прошёл, ``refilter.ensure`` скачает список; после
        успешной загрузки работающий Xray перезапускается со сплит-правилом.
        """
        if not bool(getattr(self.config, "blocked_list_enabled", True)):
            return
        if getattr(self, "_shutting_down", False):
            return
        with self._refilter_prepare_lock:
            if self._refilter_preparing:
                return
            self._refilter_preparing = True
        threading.Thread(target=self._prepare_refilter_worker, daemon=True,
                         name="zapret-refilter-auto").start()

    def _prepare_refilter_worker(self) -> None:
        from . import refilter

        try:
            if self._shutting_down:
                return
            if self.job("refilter"):
                return
            if refilter.ensure(self.data_dir, auto_download=False) is not None:
                return
            result = refilter.ensure(self.data_dir, auto_download=True)
            self._cache.pop("refilter", None)
            if result is None:
                self.journal.warn(
                    "Re:filter: список не скачан — Xray пока направляет весь трафик через VPN"
                )
                return
            self.journal.info("Re:filter: список загружен автоматически")
            if self.xray.running and not self._shutting_down:
                self.xray.stop()
                ok, error = self.xray.start()
                if ok:
                    self.journal.info(
                        "Xray перезапущен: включена маршрутизация по списку Re:filter"
                    )
                else:
                    self.journal.error("Xray: " + error)
        except Exception as error:  # noqa: BLE001 - автоподготовка не должна ронять окно
            self.journal.warn(f"Re:filter: автозагрузка не удалась: {error}")
        finally:
            with self._refilter_prepare_lock:
                self._refilter_preparing = False

    def shutdown(self, force: bool = False) -> None:
        """Выход: остановить обход/VPN, снять трей и горячие клавиши, сохранить настройки."""
        if getattr(self, "_shutdown_done", False):
            return
        self._shutdown_done = True
        self._shutting_down = True
        # TUN поднимает маршрут по умолчанию: если не снять его при выходе,
        # пользователь останется без сети. Снимаем до остановки VPN.
        try:
            from . import tun

            if tun.status(self.data_dir).get("enabled"):
                tun.stop(self.data_dir, journal=self.journal)
                self.journal.info("Выход: TUN выключен")
        except Exception as error:  # noqa: BLE001 - при выходе не мешаем
            self.journal.warn(f"Выход: TUN не выключен: {error}")
        if force or self.config.stop_on_exit:
            for stoppable in (self.engine, self.incy, self.tg):
                try:
                    stoppable.stop()
                except Exception:  # noqa: BLE001,S112 - при выходе не мешаем
                    continue
            try:
                if self.xray.running:
                    self.xray.stop()
            except Exception:  # noqa: BLE001,S110 - при выходе не мешаем
                pass
            self.journal.info("Выход: обход и VPN остановлены")
        if getattr(self.config, "browser_vpn_mode", browserproxy.MODE_OFF) != browserproxy.MODE_OFF:
            self.journal.info(browserproxy.disable(self.config.browser_vpn_backup))
            self.config.browser_vpn_backup = ""
            self.config.browser_vpn_mode = browserproxy.MODE_OFF
        # Остановить незавершённый подбор и LAN-прокси: иначе поток сканера
        # продолжит включать пресеты после закрытия окна.
        try:
            self.scanner.cancel()
        except Exception as error:  # noqa: BLE001 - при выходе не мешаем
            self.journal.warn(f"Выход: сканер не остановлен: {error}")
        try:
            self.lan.stop()
        except Exception as error:  # noqa: BLE001 - при выходе не мешаем
            self.journal.warn(f"Выход: LAN-прокси не остановлен: {error}")
        if self.tray is not None:
            self.tray.stop()
        if self.config.kill_switch and killswitch.active():
            _ok, info = killswitch.disable()
            self.journal.info("Kill switch: " + info)
        manager = getattr(self, "_hotkeys", None)
        if manager is not None:
            manager.stop()
            self._hotkeys = None
        try:
            from . import updateguard

            updateguard.mark_clean_exit(log=self.journal.warn)
        except Exception:  # noqa: BLE001,S110 - отметка не критична
            pass
        self.save()
        self.events.record("shutdown", "ok", "настройки сохранены")

    def periodic(self) -> None:
        """Аналог App.Watch(): расписание, сети, отпечаток, античит, сторожа."""
        now = time.monotonic()
        gap = now - getattr(self, "_last_tick_at", now)
        self._last_tick_at = now
        if gap > 120:
            self.journal.info("Похоже, система просыпалась: обновляю сеть и настройки")
            self._cache.clear()
            if self.config.start_bypass and not self.engine.running and self.elevated:
                preset = self.config.preset or self.scenario_preset(self.config.scenario)
                if preset:
                    threading.Thread(target=self.start_preset, args=(preset,), daemon=True).start()
        if now - self._last_watch < 0.9:
            return
        self._last_watch = now
        if now - getattr(self, "_health_at", 0.0) > 600:
            self._health_at = now
            self.record_health_day()
            self.save()
        try:
            self.ticker.tick()
        except Exception as error:  # noqa: BLE001 - тик не должен ронять окно
            self.journal.warn(f"Тик автоматизации: {error}")
        try:
            self.autopilot_check()
        except Exception as error:  # noqa: BLE001 - автопилот не должен ронять окно
            self.journal.warn(f"Автопилот: {error}")
        if getattr(self.config, "tg_watchdog", False):
            try:
                self.tg.watchdog_tick()
            except Exception as error:  # noqa: BLE001
                self.journal.warn(f"Сторож Telegram: {error}")
        try:
            self.watchdog_tick()
        except Exception as error:  # noqa: BLE001
            self.journal.warn(f"Сторож обхода: {error}")
        try:
            self.verify_after_switch()
        except Exception as error:  # noqa: BLE001
            self.journal.warn(f"Проверка после переключения: {error}")
        try:
            self.maybe_xray_health_check()
        except Exception as error:  # noqa: BLE001 - мониторинг не должен ронять тик
            self.journal.warn(f"Здоровье Xray: {error}")
        try:
            self.maybe_xray_subscription_update()
        except Exception as error:  # noqa: BLE001
            self.journal.warn(f"Подписка Xray: {error}")
        try:
            self.maybe_refilter_update()
        except Exception as error:  # noqa: BLE001
            self.journal.warn(f"Re:filter: {error}")

    def watchdog_tick(self) -> None:
        """Перезапуск упавшего winws2, как в App.Watch()."""
        if not self.config.watchdog or not self.elevated:
            return
        if self.scan.running:
            return
        if self.engine_running:
            if self._restarts and time.monotonic() - self._last_restart > 120:
                self._restarts = 0
            self._bypass_started = True
            return
        if not self._bypass_started:
            return
        if self._restarts >= max(0, int(self.config.watchdog_restarts)):
            return
        if time.monotonic() - self._last_restart < 8:
            return
        self._restarts += 1
        self._last_restart = time.monotonic()
        preset = self.config.preset or self.scenario_preset(self.config.scenario)
        self.journal.warn(
            f"Обход DPI упал — перезапускаю пресет (попытка {self._restarts} "
            f"из {self.config.watchdog_restarts})")
        self.start_preset(preset)

    @property
    def network_name(self) -> str:
        from . import behaviors

        def produce() -> str:
            try:
                return behaviors.network_name()
            except Exception:  # noqa: BLE001
                return "неизвестно"

        return str(self._bg_cache("network_name", 60.0, produce, "неизвестно"))

    @property
    def tls_title(self) -> str:
        return {"12": "TLS 1.2", "13": "TLS 1.3", "auto": "авто (1.2 → 1.3)"}.get(
            str(self.config.tls_mode), "TLS 1.2")

    @property
    def zapret_local_version(self) -> str:
        from . import zapret_tools

        return self._cached("zapret_local", 30.0,
                            lambda: zapret_tools.installed_version(self.config.zapret_dir)) or ""

    @property
    def zapret_latest_version(self) -> str:
        return str(getattr(self.config, "zapret_latest_version", "") or "")

    @property
    def zapret_outdated(self) -> bool:
        local, latest = self.zapret_local_version, self.zapret_latest_version
        return bool(local and latest and local.lower() != latest.lower())

    @property
    def winws_output(self) -> str:
        path = self.data_dir / "winws.log"
        try:
            return path.read_text(encoding="utf-8", errors="replace")[-4000:]
        except OSError:
            return ""

    @property
    def tun_text(self) -> str:
        mode = self._cached("tun", 30.0, _incy_tunnel_mode) or "неизвестно"
        if "tun" in mode.lower():
            return "TUN включён"
        if "system_proxy" in mode.lower():
            return "SYSTEM_PROXY (только прокси)"
        return mode

    @property
    def ipset_state(self) -> str:
        from . import zapret_tools

        return self._cached(
            "ipset", 5.0, lambda: zapret_tools.ipset_state(self.config.zapret_dir)) or "unknown"

    @property
    def ipset_text(self) -> str:
        state = self.ipset_state
        if state == "loaded":
            return "полный список загружен"
        if state == "stub":
            return "заглушка 203.0.113.113 — IP-правила не работают"
        return {
            "missing": "файла ipset-all.txt нет",
            "empty": "файл пустой",
            "unknown": "не удалось прочитать",
        }.get(state, state)

    @property
    def ipset_ok(self) -> bool:
        return self.ipset_state == "loaded"

    @property
    def killswitch_active(self) -> bool:
        from . import killswitch

        return bool(self._bg_cache("killswitch", 30.0, killswitch.active, False))

    @property
    def autostart_target_text(self) -> str:
        from . import behaviors

        return str(self._bg_cache("autostart_target", 120.0,
                                  behaviors.autostart_target, ""))

    @property
    def autostart_enabled(self) -> bool:
        from . import behaviors

        return bool(self._cached("autostart", 5.0, behaviors.autostart_enabled))

    @property
    def autostart_mode_text(self) -> str:
        from . import behaviors

        mode = self._cached("autostart_mode", 5.0, behaviors.autostart_mode) or "none"
        if mode == "task":
            return ("задача с наивысшими правами"
                    + (" (при загрузке)" if behaviors.autostart_at_boot() else " (при входе)"))
        if mode == "run":
            return "ключ Run без прав"
        return "выключен"

    @property
    def tg_configured(self) -> bool:
        return bool(self.tg.configured)

    @property
    def tg_running(self) -> bool:
        return bool(self._bg_cache("tg_running", 2.0,
                                   lambda: self.tg.running, False))

    @property
    def tg_link(self) -> str:
        return str(getattr(self.config, "tg_link", "") or "")

    @property
    def tg_port(self) -> int:
        return int(getattr(self.config, "tg_port", 1443) or 1443)

    @property
    def update_available(self) -> str:
        from . import updateguard

        folder = Path(sys.executable).parent / "update"
        return self._cached("update_folder", 5.0,
                            lambda: updateguard.available_in_folder(str(folder))) or ""

    @property
    def diagnosis(self) -> dict[str, Any] | None:
        return self._diagnosis

    def conflicts_text(self) -> str:
        from . import conflicts

        def produce() -> str:
            try:
                found = conflicts.detect()
            except Exception:  # noqa: BLE001
                return "не проверялось"
            return "; ".join(found) if found else "конфликтов не найдено"

        return str(self._bg_cache("conflicts", 20.0, produce, "проверяется…"))

    def profile_on(self, profile_id: str) -> bool:
        profiles = getattr(self.config, "profiles", None) or {}
        if profile_id in profiles:
            return bool(profiles[profile_id])
        default = next((item[5] for item in PROFILES_INDEX if item[0] == profile_id), False)
        return bool(default)

    def scan_history_rows(self) -> list[tuple[str, str]]:
        rows = []
        fingerprint = str(self._fingerprint_cached() or "")
        for item in (getattr(self.config, "scan_history", None) or []):
            preset = str(item.get("preset", "—"))
            stamp = item.get("at")
            when = datetime.fromtimestamp(stamp) if isinstance(stamp, (int, float)) else None
            text = "{} · {}/{} · {} мс".format(when.strftime("%d.%m %H:%M") if when else "—",
                                           item.get("ok", 0), item.get("total", 0),
                                           item.get("ping", 0))
            if float(item.get("mbps", 0) or 0) > 0:
                text += " · {:.1f} Мбит/с".format(float(item["mbps"]))
            from . import scanhistory

            trend_text = scanhistory.trend_text(
                scanhistory.trend(self.config, fingerprint or "—", preset)
            ) if fingerprint else ""
            if trend_text:
                text += " · " + trend_text
            failed = item.get("failed") or []
            if failed:
                text += " · провал: " + ", ".join(str(name) for name in failed[:3])
            rows.append((preset, text))
        return rows

    def snapshots(self) -> list[tuple[str, str]]:
        from .health import ConfigHistory

        result = []
        try:
            history = ConfigHistory(self.data_dir)
            for entry in history.list():
                label = datetime.fromtimestamp(entry.created).strftime("%d.%m %H:%M:%S")
                result.append((label, ConfigHistory.diff(entry.path, self.store.path)))
        except Exception:  # noqa: BLE001
            return []
        return result

    # --- журнал
    @property
    def journal_filter_index(self) -> int:
        return {"all": 0, "error": 1, "warn": 2}.get(self._journal_filter, 0)

    @property
    def journal_search(self) -> str:
        return self._journal_search

    def journal_rows(self) -> list[tuple[str, str, str]]:
        lines = self.journal.snapshot()
        result = []
        for stamp, level, text in reversed(lines):
            if self._journal_filter != "all" and level.lower() != self._journal_filter:
                continue
            if self._journal_search and self._journal_search.lower() not in text.lower():
                continue
            result.append((stamp, level, text))
            if len(result) >= 200:
                break
        return result

    def journal_hint(self) -> str:
        total = len(self.journal.snapshot())
        shown = len(self.journal_rows())
        return "Записей нет" if shown == 0 else f"Показано {shown} из {total}"

    def level_color(self, level: str) -> str:
        value = level.lower()
        if value == "error":
            return k.RED
        if value == "warn":
            return k.AMBER
        return k.GREEN


def scenario_title(scenario: str) -> str:
    return {"games": "Игры", "stream": "Стримы", "max": "Максимум",
            "browser": "Браузер"}.get(scenario, "Просто работает")


# ---------------------------------------------------------------- Мост к JS
class Api:
    def __init__(self, state: UiState, window=None):
        self.state = state
        self._window = window
        self._scan_rev = -1
        self._checks_rev = -1

    # --- отрисовка
    def render(self) -> dict[str, Any]:
        state = self.state
        try:
            html = _compose(state)
        except Exception as error:  # noqa: BLE001 - окно не должно оставаться пустым
            state.journal.error(f"Отрисовка экрана {state.screen}: {error}")
            state.events.record("render", "error", f"{state.screen}: {error}")
            html = _error_page(state.screen, error)
        return {"html": html, "theme": state.theme, "screen": state.screen,
                "palette": state.palette_open}

    def tick(self) -> dict[str, Any]:
        state = self.state
        try:
            return self._tick()
        except Exception as error:  # noqa: BLE001 - тик не должен вешать окно
            state.journal.error(f"Тик интерфейса: {error}")
            state.events.record("tick", "error", str(error))
            return {"text": {"pillTitle": state.mode_text()}}

    def _tick(self) -> dict[str, Any]:
        state = self.state
        state.periodic()
        if state.tray is not None:
            state.tray.update()
        snap: dict[str, Any] = {
            "text": {
                "pillTitle": state.mode_text(),
                "pillSub": state.pill_sub_text(),
            },
            "bg": {"pillDot": k.c(k.AMBER) if state.scan.running else (
                k.c(k.GREEN) if state.engine.running else (
                    k.c(k.BLUE) if state.vpn_running else k.c(k.TEXT_MUTE)))},
        }
        widths: dict[str, str] = {}
        for name in ("update", "check", "components", "xray", "xray_health",
                     "xray_sub", "refilter"):
            job = state.job(name)
            if not job:
                continue
            snap["text"][f"job_{name}"] = state.job_line(name)
            widths[f"job_{name}Bar"] = f"{state.job_percent(name)}%"
        if widths:
            snap["width"] = widths
        if getattr(state, "_cache_dirty", False):
            state._cache_dirty = False
            snap["render"] = True
        if state.screen == "home":
            snap.update(_home_snapshot(state))
            if state.scan.revision != self._scan_rev or state.checks.revision != self._checks_rev:
                self._scan_rev = state.scan.revision
                self._checks_rev = state.checks.revision
                snap["render"] = True
        return snap

    # --- действия интерфейса
    def call(self, name: str, args: list[Any] | None = None) -> dict[str, Any]:
        args = args or []
        method = getattr(self, "act_" + name, None)
        if method is None:
            return {"error": "неизвестное действие: " + name}
        started = time.perf_counter()
        try:
            result = method(*args)
        except TypeError as error:
            self.state.events.record("action:" + name, "error", str(error),
                                     (time.perf_counter() - started) * 1000)
            return {"error": str(error)}
        except Exception as error:  # noqa: BLE001 - ошибка действия не должна ронять окно
            self.state.journal.error(f"Действие {name}: {error}")
            self.state.events.record("action:" + name, "error", str(error),
                                     (time.perf_counter() - started) * 1000)
            return {"error": str(error)}
        detail = ""
        status = "ok"
        if isinstance(result, dict):
            detail = str(result.get("error") or result.get("message") or "")
            if result.get("error"):
                status = "error"
        self.state.events.record("action:" + name, status, detail,
                                 (time.perf_counter() - started) * 1000)
        if isinstance(result, dict):
            # Переход на другой экран и оверлеи начинают с верха, остальные действия
            # (тумблеры, поля) сохраняют прокрутку, иначе страница прыгает наверх.
            if name in {"nav", "show_palette", "palette_run"} or name.startswith("wizard_"):
                result.setdefault("reset_scroll", True)
            return result
        return {}

    # --- навигация и окно
    def act_nav(self, key: str) -> dict[str, Any]:
        self.state.screen = key if key in shell.TITLES else "home"
        return {"render": True}

    def act_toggle_theme(self) -> dict[str, Any]:
        self.state.config.theme = "light" if self.state.theme == "dark" else "dark"
        self.state.save()
        return {"render": True}

    def act_show_diagram_help(self) -> dict[str, Any]:
        self.state._diagram_help = not bool(getattr(self.state, "_diagram_help", False))
        return self._render()

    # --- универсальный VPN-клиент
    def act_vpn_set_provider(self, mode: str) -> dict[str, Any]:
        value = str(mode or "auto").lower()
        if value not in {"auto", "xray", "incy", "custom"}:
            return {}
        self.state.config.vpn_provider = value
        self.state.save()
        self.state._cache.pop("vpn_info", None)
        self.state.journal.info("VPN: режим " + value)
        return self._render()

    def act_vpn_detect(self) -> dict[str, Any]:
        from . import vpn as vpn_module

        state = self.state

        def worker(report) -> dict[str, Any]:
            report(message="ищу локальные SOCKS5/HTTP-прокси…", percent=10)
            extra = [int(getattr(state.config, "vpn_port", 0) or 0)]
            found = vpn_module.detect(extra_ports=[port for port in extra if port],
                                      timeout=0.25)
            state._vpn_candidates = found
            state._vpn_detected_at = time.time()
            state._cache.pop("vpn_info", None)
            if not found:
                return {"ok": True, "message": "локальных прокси не найдено"}
            names = ", ".join(item["name"] for item in found[:3])
            return {"ok": True, "message": f"{len(found)}: {names}"}

        state.start_job("vpn", "Поиск VPN-клиента", worker)
        return self._render()

    def act_vpn_use(self, index: int) -> dict[str, Any]:
        candidates = self.state._vpn_candidates
        try:
            item = candidates[int(index)]
        except (IndexError, TypeError, ValueError):
            return {}
        config = self.state.config
        config.vpn_provider = "custom"
        config.vpn_host = str(item.get("host") or "127.0.0.1")
        config.vpn_port = int(item.get("port") or 0)
        config.vpn_kind = str(item.get("kind") or "socks5")
        self.state.save()
        self.state._cache.pop("vpn_info", None)
        self.state.journal.info(
            "VPN: выбран {} · {}:{}".format(item.get("name"), config.vpn_host,
                                           config.vpn_port))
        return self._render()

    def act_vpn_open_client(self) -> dict[str, Any]:
        info = self.state.vpn_info
        target = str(getattr(self.state.config, "vpn_exe", "") or "")
        if not target and info.get("exe"):
            from . import winproc

            try:
                target = winproc.process_path(int(info.get("pid") or 0))
            except Exception:  # noqa: BLE001 - путь недоступен
                target = ""
        if target and Path(target).is_file():
            _open_path(Path(target).parent if Path(target).suffix else Path(target))
        else:
            self.state.journal.warn("VPN: путь к клиенту неизвестен")
        return {}

    def act_choose_vpn_exe(self) -> dict[str, Any]:
        import webview

        result = self._dialog(webview.OPEN_DIALOG, file_types=("Программы (*.exe)",))
        if result:
            self.state.config.vpn_exe = str(result[0] if isinstance(result, (list, tuple))
                                            else result)
            self.state.save()
        return self._render()

    def act_vpn_set_kind(self, kind: str) -> dict[str, Any]:
        value = "http" if str(kind).lower() == "http" else "socks5"
        self.state.config.vpn_kind = value
        self.state.save()
        self.state._cache.pop("vpn_info", None)
        return self._render()

    def act_xray_add(self) -> dict[str, Any]:
        from . import xray

        state = self.state
        raw = str(getattr(state.config, "xray_link_input", "") or "").strip()
        if not raw:
            return self._render()

        def apply(servers: list[dict], error: str = "") -> dict[str, Any]:
            if error:
                return {"ok": False, "error": error}
            added = 0
            for server in servers:
                link = str(server.get("link") or "")
                if not link:
                    continue
                if not any(str(item.get("link") or "") == link
                           for item in state.config.servers):
                    state.config.servers.append(server)
                    added += 1
            if added:
                state.config.xray_server = str(servers[0].get("name") or "")
            state.config.xray_link_input = ""
            state.save()
            if not added:
                return {"ok": False, "error": "ссылка не распознана"}
            return {"ok": True, "message": f"серверов: +{added}"}

        if raw.startswith("http"):
            # Подписка — это сеть: в фоне, чтобы окно не ждало ответа.
            def worker(report) -> dict[str, Any]:
                report(message="загружаю подписку…", percent=10)
                servers, error = xray.fetch_subscription(raw)
                result = apply(servers, error)
                if result.get("ok"):
                    state.config.xray_subscription_url = raw
                    state.config.xray_subscription_updated_at = time.time()
                    state.config.xray_subscription_tried_at = time.time()
                    state.save()
                return result

            if state.start_job("xray", "Импорт подписки Xray", worker):
                return self._render()
            state.journal.info("Импорт подписки уже идёт")
            return self._render()

        server = xray.parse_link(raw)
        result = apply([server] if server else [],
                       "" if server else "ссылка не распознана")
        if result.get("ok"):
            state.journal.info("Xray: " + str(result.get("message")))
        else:
            state.journal.warn("Xray: " + str(result.get("error")))
        return self._render()

    def act_xray_use(self, name: str) -> dict[str, Any]:
        """Выбрать сервер кликом по строке; работающий Xray перезапустить."""
        state = self.state
        target = next((item for item in state.config.servers
                       if str(item.get("name") or "") == str(name)), None)
        if target is None:
            return {}
        state.config.xray_server = str(name)
        state.save()
        state._cache.pop("vpn_info", None)
        if state.xray.running:
            state.xray.stop()
            ok, error = state.xray.start()
            if ok:
                state.journal.info("Xray переключён на «" + str(name) + "»")
            else:
                state.journal.error("Xray: " + error)
        else:
            state.journal.info("Xray: выбран сервер «" + str(name) + "»")
        return self._render()

    def act_xray_clear(self) -> dict[str, Any]:
        self.state.xray.stop()
        self.state.config.servers = []
        self.state.config.xray_server = ""
        self.state.config.xray_health = {}
        self.state.config.xray_subscription_url = ""
        self.state.save()
        return self._render()

    def act_xray_download(self) -> dict[str, Any]:
        state = self.state
        state.journal.info("Xray: скачиваю ядро с GitHub…")

        def worker(report) -> dict[str, Any]:
            report(message="скачиваю Xray-core…", percent=10)
            ok, result = state.xray.download()
            if not ok:
                return {"ok": False, "error": result}
            state.save()
            return {"ok": True, "message": result}

        state.start_job("xray", "Установка Xray-core", worker)
        return self._render()

    def act_xray_toggle(self) -> dict[str, Any]:
        if self.state.xray.running:
            self.state.xray.stop()
            self.state.journal.info("Xray остановлен")
        else:
            starter = getattr(self.state.xray, "start_with_failover", self.state.xray.start)
            ok, error = starter()
            if not ok:
                self.state.journal.error("Xray: " + error)
            else:
                self.state.save()
                self.state.prepare_refilter_async()
        return self._render()

    def act_xray_health(self) -> dict[str, Any]:
        """Проверить серверы Xray в фоне (с автопереключением при падении)."""
        if not self.state.config.servers:
            self.state.journal.warn("Xray: нет серверов для проверки")
            return self._render()
        if self.state.start_xray_health_job():
            self.state.journal.info("Xray: проверяю серверы…")
        else:
            self.state.journal.info("Проверка серверов Xray уже идёт")
        return self._render()

    def act_xray_subscription_update(self) -> dict[str, Any]:
        """Обновить сохранённую подписку Xray вручную."""
        if not str(getattr(self.state.config, "xray_subscription_url", "") or "").strip():
            self.state.journal.warn("Xray: сохранённой подписки нет — вставьте ссылку https://…")
            return self._render()
        if self.state.start_xray_subscription_update():
            self.state.journal.info("Xray: обновляю подписку…")
        else:
            self.state.journal.info("Обновление подписки Xray уже идёт")
        return self._render()

    # --- компоненты, Re:filter и TUN
    def act_components_check(self) -> dict[str, Any]:
        from . import components
        state = self.state

        def worker(report) -> dict[str, Any]:
            report(message="проверяю версии компонентов…", percent=5)
            result = components.check_updates(state.data_dir, state.config, force=True)
            state._cache.pop("components", None)
            if not result.get("ok"):
                return {"ok": False,
                        "error": str(result.get("error") or "нет связи")}
            rows = components.status(state.data_dir, state.config)
            pending = [row for row in rows if row.get("update_available")]
            if pending:
                names = ", ".join(str(row.get("title")) for row in pending[:3])
                return {"ok": True, "message": f"обновления: {names}"}
            return {"ok": True, "message": "всё актуально"}

        if state.start_job("components", "Проверка компонентов", worker):
            return self._render()
        state.journal.info("Проверка компонентов уже идёт")
        return self._render()

    def act_component_install(self, component_id: str) -> dict[str, Any]:
        from . import components

        cid = str(component_id)
        state = self.state

        def worker(report) -> dict[str, Any]:
            def progress(percent: int, done: int, total: int) -> None:
                report(percent=max(1, min(99, int(percent))),
                       message=f"скачиваю {cid} · {done} из {max(1, total)} МБ")

            result = components.install(state.data_dir, state.config, cid,
                                        progress=progress)
            state._cache.pop("components", None)
            if not result.get("ok"):
                return {"ok": False,
                        "error": str(result.get("message") or "не удалось")}
            return {"ok": True, "message": str(result.get("message") or "готово")}

        if state.start_job("components", f"Установка {cid}", worker):
            return self._render()
        state.journal.info("Установка компонента уже идёт")
        return self._render()

    def act_refilter_update(self) -> dict[str, Any]:
        if self.state.start_refilter_update_job():
            return self._render()
        self.state.journal.info("Список Re:filter уже обновляется")
        return self._render()

    def act_refilter_check(self) -> dict[str, Any]:
        """Проверить установленный список Re:filter и записать итог в журнал."""
        from . import refilter

        info = refilter.info(self.state.data_dir, self.state.config)
        self.state._cache["refilter"] = (time.monotonic(), info)
        text = self.state.refilter_status_text(info)
        if info.get("installed"):
            self.state.journal.info(
                f"Re:filter: {text} · категория {info.get('category') or '—'}"
            )
        else:
            self.state.journal.warn("Re:filter: " + text)
        return self._render()

    def act_refilter_toggle(self) -> dict[str, Any]:
        self.state.config.blocked_list_enabled = not bool(
            getattr(self.state.config, "blocked_list_enabled", True))
        self.state.save()
        self.state._cache.pop("refilter", None)
        if self.state.xray.running:
            self.state.xray.stop()
            ok, error = self.state.xray.start()
            if ok:
                self.state.journal.info("Xray перезапущен: правило Re:filter применено")
                if self.state.config.blocked_list_enabled:
                    self.state.prepare_refilter_async()
            else:
                self.state.journal.error("Xray: " + error)
        state = "включён" if self.state.config.blocked_list_enabled else "выключен"
        self.state.journal.info("Список Re:filter " + state)
        return self._render()

    def act_tun_toggle(self) -> dict[str, Any]:
        from . import tun

        state = self.state
        info = state.tun_info
        if info.get("enabled"):
            result = tun.stop(state.data_dir, journal=state.journal)
            state._cache.pop("tun_state", None)
            return self._render()
        if not state.elevated:
            self.state.journal.warn("TUN: нужны права администратора")
            return self._render()
        socks_port = 0
        server_host = ""
        info = state.vpn_info
        if str(info.get("kind")) != "socks5":
            state.journal.warn("TUN: нужен SOCKS5-прокси (HTTP не поддерживается)")
            return self._render()
        socks_port = int(info.get("port") or 0)
        server_host = state._tun_server_hosts(info)
        if not socks_port:
            self.state.journal.warn("TUN: сначала подключите VPN-клиент")
            return self._render()
        if not server_host:
            self.state.journal.warn(
                "TUN: не удалось определить адрес VPN-сервера (нет активных "
                "соединений клиента) — TUN выключен, трафик не зациклен"
            )
            return self._render()
        if state.engine.running:
            state.engine.stop()
            self.state.journal.info("TUN: обход DPI остановлен (конфликт WinDivert и wintun)")
        result = tun.start(state.data_dir, socks_port=socks_port,
                           server_host=server_host, elevated=state.elevated,
                           journal=state.journal)
        state._cache.pop("tun_state", None)
        if not result.get("ok"):
            self.state.journal.error("TUN: " + str(result.get("message") or "не удалось"))
        return self._render()

    def act_tun_install(self) -> dict[str, Any]:
        self.state.journal.info("TUN: скачиваю tun2socks и wintun…")
        return self.act_component_install("tun2socks")


    def act_killswitch_off(self) -> dict[str, Any]:
        _ok, info = killswitch.disable()
        self.state.journal.info("Kill switch: " + info)
        return {"render": True}

    def act_stop_all(self) -> dict[str, Any]:
        self.state.stop_all()
        return {"render": True}

    def act_toggle_bypass(self) -> dict[str, Any]:
        error = self.state.toggle_bypass()
        return {"error": error, "render": not error}

    def act_toggle_vpn(self) -> dict[str, Any]:
        error = self.state.toggle_vpn()
        return {"error": error, "render": not error}

    def act_apply_scenario(self, scenario: str) -> dict[str, Any]:
        self.state.apply_scenario(scenario)
        return {"render": True}

    def act_run_checks(self, discord_only: bool = False) -> dict[str, Any]:
        self.state.start_checks(bool(discord_only))
        return {"render": True}

    def act_start_scan(self) -> dict[str, Any]:
        if not self.state.elevated:
            return {"error": "Подбор пресета требует прав администратора"}
        self.state.scan.start()
        return {"render": True}

    def act_cancel_scan(self) -> dict[str, Any]:
        self.state.scan.cancel()
        return {"render": True}

    def act_minimize(self) -> dict[str, Any]:
        if self._window is not None:
            self._window.minimize()
        return {}

    def act_maximize(self) -> dict[str, Any]:
        if self._window is None:
            return {}
        if self.state.maximized:
            self._window.restore()
        else:
            self._window.maximize()
        self.state.maximized = not self.state.maximized
        return {"render": True}

    def act_close(self) -> dict[str, Any]:
        # Как в C#: крестик сворачивает в трей; без трея программа закрывается.
        if self.state.tray is not None and self.state.tray.started:
            return self.act_hide_to_tray()
        self.act_exit()
        return {}

    def act_exit(self) -> dict[str, Any]:
        # Размер приходит из JS (DIP) в resized(); физические пиксели сюда не пишем.
        self.state.shutdown(True)
        if self.state.tray is not None:
            self.state.tray.stop()
        if self._window is not None:
            self._window.destroy()
        return {}

    def act_hide_to_tray(self) -> dict[str, Any]:
        if self._window is not None:
            self._window.hide()
        if self.state.tray is not None:
            self.state.tray.hint()
        return {}

    def act_begin_drag(self) -> dict[str, Any]:
        """Перетаскивание окна за шапку: WM_NCLBUTTONDOWN, как у обычного окна."""
        try:
            handle = _hwnd(self._window)
            if handle:
                user32 = ctypes.windll.user32
                user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
                user32.ReleaseCapture.argtypes = []
                user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                                                ctypes.c_size_t, ctypes.c_ssize_t]
                user32.SendMessageW.restype = ctypes.c_ssize_t
                user32.SetForegroundWindow(handle)
                user32.ReleaseCapture()
                user32.SendMessageW(handle, 0xA1, 2, 0)
        except Exception:  # noqa: BLE001 - перетаскивание не критично
            return {}
        return {}

    def act_drag_begin(self) -> dict[str, Any]:
        return self.act_begin_drag()

    # --- трей (MainWindow.BuildTray)
    def show_window(self) -> dict[str, Any]:
        if self._window is not None:
            self._window.show()
            self._window.restore()
        return {}

    def palette_from_tray(self) -> dict[str, Any]:
        self.show_window()
        self.state.palette_open = True
        self.state.palette_query = ""
        self.state.palette_index = 0
        return {"render": True}

    def tray_toggle_bypass(self) -> None:
        self.state.toggle_bypass()

    def tray_toggle_vpn(self) -> None:
        self.state.toggle_vpn()

    def tray_restart_discord(self) -> None:
        from . import portable

        portable.restart_discord()

    def tray_exit(self) -> None:
        self.act_exit()

    def start_tray(self) -> bool:
        from .webui_tray import WebTray

        self.state.tray = WebTray(self.state)
        started = self.state.tray.start(self)
        if not started:
            self.state.journal.warn("Трей недоступен: нужны pystray и Pillow")
        return started

    # --- настройки
    def act_support_report(self) -> dict[str, Any]:
        from . import support

        path, error = support.create(self.state)
        if path:
            self.state.journal.info("Отчёт для поддержки: " + path)
            try:
                os.startfile(str(Path(path).parent))
            except OSError:
                pass
        else:
            self.state.journal.warn("Отчёт: " + error)
        return {}

    def act_apply_best_preset(self) -> dict[str, Any]:
        from .behaviors import network_name

        best = getattr(self.state.config, "best_presets", None) or {}
        preset = best.get(network_name(), "")
        if not preset:
            return {"error": "для этой сети пресет ещё не сохранён"}
        ok, error = self.state.start_preset(preset)
        if ok:
            self.state.journal.info("Лучший пресет для сети: " + preset)
        return {"error": error, "render": ok}

    def act_autostart_repair(self) -> dict[str, Any]:
        from . import behaviors

        _ok, info = behaviors.repair_autostart(sys.executable)
        self.state.journal.info("Автозапуск: " + info)
        return {"render": True}

    def act_browser_vpn(self, current: str, direction: int) -> dict[str, Any]:
        modes = browserproxy.MODES
        index = modes.index(current) if current in modes else 0
        mode = modes[(index + direction) % len(modes)]
        config = self.state.config
        info = self.state.vpn_info
        if str(info.get("kind")) == "http":
            self.state.journal.warn("Браузерный VPN: PAC умеет только SOCKS5")
            return self._render()
        port = int(info.get("port") or self.state.incy_port)
        backup = config.browser_vpn_backup
        if mode == browserproxy.MODE_OFF:
            config.browser_vpn_backup = ""
            new_backup = ""
            message = browserproxy.disable(backup)
        else:
            new_backup, message = browserproxy.apply(mode, self.state.data_dir, port, backup)
            config.browser_vpn_backup = new_backup
        config.browser_vpn_mode = mode
        config.browser_vpn_port = port if mode != browserproxy.MODE_OFF else 0
        self.state.save()
        self.state.journal.info("Браузерный VPN: " + message)
        return {"render": True}

    def act_browser_list(self) -> dict[str, Any]:
        path = browserproxy.ensure_list(self.state.data_dir)
        try:
            import os
            os.startfile(str(path))
        except OSError as error:
            self.state.journal.warn("Список сайтов: " + str(error))
        return {}

    def act_browser_probe(self) -> dict[str, Any]:
        browserprobe.start(self.state.doh_state)
        self.state.journal.info("Браузер: " + browserprobe.summary())
        return {"render": True}

    def act_cfg_bool(self, key: str) -> dict[str, Any]:
        if not hasattr(self.state.config, key):
            return {"error": "нет настройки " + key}
        setattr(self.state.config, key, not bool(getattr(self.state.config, key)))
        self.state.save()
        if key == "browser_voice" and self.state.config.scenario.lower() == "browser":
            base = self.state.scenario_preset("browser")
            if base:
                ok, info = browserpreset.build(self.state.config.zapret_dir, base,
                                               bool(self.state.config.browser_voice))
                self.state.journal.info("Пресет браузера: " + ("пересобран" if ok else info))
        if key == "kill_switch" and not getattr(self.state.config, key):
            _ok, info = killswitch.disable()
            self.state.journal.info("Kill switch: " + info)
        if key == "auto_restart":
            import sys

            from . import behaviors

            behaviors.apply_watchdog_task(bool(self.state.config.auto_restart), sys.executable)
        return {"render": True}

    def set_text(self, key: str, value: str) -> dict[str, Any]:
        config = self.state.config
        if key == "journal_search":
            self.state._journal_search = value
            return {"render": True}
        if key == "domain":
            self.state._domain_input = value
            return {}
        if not hasattr(config, key):
            return {}
        current = getattr(config, key)
        try:
            if isinstance(current, bool):
                setattr(config, key, value.strip().lower() in {"1", "true", "on", "да"})
            elif isinstance(current, int):
                setattr(config, key, int(value.strip() or 0))
            elif isinstance(current, float):
                setattr(config, key, float(value.strip() or 0))
            else:
                setattr(config, key, value)
        except ValueError:
            return {}
        self.state.save()
        return {}

    # --- общие действия экранов
    def _render(self) -> dict[str, Any]:
        return {"render": True}

    def act_reload(self) -> dict[str, Any]:
        return self._render()

    def act_go_settings(self) -> dict[str, Any]:
        self.state.screen = "settings"
        return self._render()

    def act_cfg_pick(self, key: str, direction: int) -> dict[str, Any]:
        option_sets: dict[str, list[str]] = {
            "scan_runs": ["1", "2", "3"],
            "scan_candidates": ["4", "6", "10", "Все"],
            "check_timeout": ["4", "6", "8", "12"],
            "check_attempts": ["1", "2", "3"],
            "speed_watch_minutes": ["5", "10", "20", "30"],
            "tls_mode": ["12", "13", "auto"],
            "lang": ["ru", "en"],
            "mode": ["dpi", "vpn", "hybrid", "direct"],
            "autostart_boot": ["0", "1"],
        }
        config = self.state.config
        if key == "xray_server":
            options = self.state.xray_server_names
            index = self.state.xray_server_index
        elif key == "preset":
            options = self.state.preset_options
            index = self.state.preset_index
        else:
            options = option_sets.get(key, [])
            if not options:
                return {}
            index = {
                "scan_runs": max(0, min(2, int(config.scan_runs) - 1)),
                "scan_candidates": {4: 0, 6: 1, 10: 2}.get(int(config.scan_candidates), 3),
                "check_timeout": options.index(str(config.check_timeout)) if str(config.check_timeout) in options else 1,
                "check_attempts": max(0, min(2, int(config.check_attempts) - 1)),
                "speed_watch_minutes": options.index(str(config.speed_watch_minutes)) if str(config.speed_watch_minutes) in options else 1,
                "tls_mode": options.index(str(config.tls_mode)) if str(config.tls_mode) in options else 0,
                "lang": 1 if str(config.lang) == "en" else 0,
                "mode": options.index(str(config.mode)) if str(config.mode) in options else 0,
                "autostart_boot": 1 if config.autostart_boot else 0,
            }[key]
        if not options:
            return {}
        index = (index + (1 if direction > 0 else -1)) % len(options)
        choice = options[index]
        if key == "xray_server":
            config.xray_server = choice
        elif key == "preset":
            config.preset = choice
        elif key == "scan_runs":
            config.scan_runs = int(choice)
        elif key == "scan_candidates":
            config.scan_candidates = {"4": 4, "6": 6, "10": 10, "Все": 0}[choice]
        elif key == "check_timeout":
            config.check_timeout = int(choice)
        elif key == "check_attempts":
            config.check_attempts = int(choice)
        elif key == "speed_watch_minutes":
            config.speed_watch_minutes = int(choice)
        elif key == "tls_mode":
            config.tls_mode = choice
        elif key == "lang":
            config.lang = choice
            loc.set_lang(choice)
        elif key == "mode":
            config.mode = choice
        elif key == "autostart_boot":
            config.autostart_boot = choice == "1"
            if config.autostart:
                import sys

                from . import behaviors

                behaviors.apply_autostart(True, sys.executable, config.autostart_boot)
        self.state.save()
        return self._render()

    def act_cfg_segment(self, key: str, index: int) -> dict[str, Any]:
        if key == "mode":
            self.state.config.mode = ["dpi", "vpn", "hybrid", "direct"][index]
            self.state.journal.info("Режим: " + self.state.config.mode)
        self.state.save()
        return self._render()

    def act_set_theme_segment(self, index: int) -> dict[str, Any]:
        self.state.config.theme = "dark" if index == 0 else "light"
        self.state.save()
        return self._render()

    def act_cfg_profile(self, profile_id: str) -> dict[str, Any]:
        profiles = getattr(self.state.config, "profiles", None)
        if not isinstance(profiles, dict):
            profiles = {}
            self.state.config.profiles = profiles
        profiles[profile_id] = not self.state.profile_on(profile_id)
        self.state.save()
        return self._render()

    def act_save_profiles(self) -> dict[str, Any]:
        enabled = sum(1 for item in PROFILES_INDEX if self.state.profile_on(item[0]))
        self.state.save()
        self.state.journal.info(f"Профили сохранены: включено {enabled}")
        return self._render()

    def act_recommend_profiles(self) -> dict[str, Any]:
        profiles = getattr(self.state.config, "profiles", None)
        if not isinstance(profiles, dict):
            profiles = {}
            self.state.config.profiles = profiles
        for item in PROFILES_INDEX:
            profiles[item[0]] = item[5]
        self.state.save()
        return self._render()

    def act_set_quic(self, key: str) -> dict[str, Any]:
        from . import quic

        enabled = not bool(self.state.config.quic)
        self.state.config.quic = enabled
        try:
            if enabled:
                quic.apply(self.state.config.quic_discord)
            else:
                quic.remove()
        except Exception as error:  # noqa: BLE001
            self.state.journal.warn(f"QUIC: {error}")
        self.state.save()
        return self._render()

    def act_set_system_proxy(self, key: str) -> dict[str, Any]:
        from . import sysproxy

        config = self.state.config
        enabled = not bool(config.system_proxy)
        try:
            if enabled:
                info = self.state.vpn_info
                if not info.get("port"):
                    self.state.journal.warn("Системный прокси: сначала подключите VPN")
                    return self._render()
                if str(info.get("kind")) != "socks5":
                    self.state.journal.warn(
                        "Системный прокси Windows умеет только SOCKS5 — выберите "
                        "SOCKS5-клиент или Xray/INCY")
                    return self._render()
                config.proxy_backup = sysproxy.snapshot()
                ok, error = sysproxy.apply_socks(str(info.get("host") or "127.0.0.1"),
                                                 int(info["port"]))
                if not ok:
                    self.state.journal.warn(f"Системный прокси: {error}")
                    return self._render()
            elif config.proxy_backup:
                sysproxy.restore(config.proxy_backup)
            config.system_proxy = enabled
        except Exception as error:  # noqa: BLE001
            self.state.journal.warn(f"Системный прокси: {error}")
        self.state.save()
        return self._render()

    def act_set_hotkeys(self, key: str) -> dict[str, Any]:
        config = self.state.config
        config.hotkeys = not bool(config.hotkeys)
        self.state.save()
        self.state.apply_hotkeys()
        self.state.journal.info("Горячие клавиши: %s" % (
            "включены" if config.hotkeys else "выключены"))
        return self._render()

    def act_set_lan_allow(self, key: str) -> dict[str, Any]:
        config = self.state.config
        config.lan_allow_lan = not bool(config.lan_allow_lan)
        if self.state.lan.running:
            self.state.lan.stop()
            self.state.lan.start()
        self.state.save()
        return self._render()

    def act_toggle_lan(self, key: str) -> dict[str, Any]:
        config = self.state.config
        if self.state.lan.running:
            self.state.lan.stop()
            config.lan_enabled = False
        else:
            if config.lan_allow_lan:
                self.state.lan.ensure_password()
            started, error = self.state.lan.start()
            if not started:
                self.state.journal.warn(f"LAN-прокси: {error}")
                return self._render()
            config.lan_enabled = True
        self.state.save()
        return self._render()

    def act_new_lan_password(self) -> dict[str, Any]:
        self.state.lan.ensure_password()
        self.state.save()
        self.state.journal.info("LAN-прокси: сгенерирован новый пароль")
        return self._render()

    def act_set_doh(self, key: str) -> dict[str, Any]:
        from . import zapret_tools

        current = self.state.doh_state
        if "поддерж" in current:
            self.state.journal.warn("DNS over HTTPS не поддерживается этой версией Windows")
            return {}
        enabled = current != "включён"
        ok, error = zapret_tools.set_doh(enabled)
        if ok:
            self.state.journal.info("DNS over HTTPS: " + ("включён" if enabled else "выключен"))
            self.state._cache.pop("doh", None)
        else:
            self.state.journal.warn("DNS over HTTPS: " + error)
        return self._render()

    def act_toggle_ipv6(self) -> dict[str, Any]:
        from . import ipv6

        try:
            adapter, bound = ipv6.status()
            if bound is None:
                self.state.journal.warn("IPv6: состояние адаптера неизвестно")
            else:
                ok, error = ipv6.set_enabled(adapter, not bound)
                self.state.journal.info(
                    ("IPv6: включён" if not bound else "IPv6: выключен") if ok else "IPv6: " + error)
        except Exception as error:  # noqa: BLE001
            self.state.journal.warn(f"IPv6: {error}")
        return self._render()

    def act_remember_network(self) -> dict[str, Any]:
        name = self.state.network_name
        preset = self.state.config.preset
        self.state.config.network_presets[name] = preset
        fingerprint = self.state.fingerprint
        if fingerprint:
            self.state.config.fingerprint_presets[fingerprint] = preset
        self.state.config.net_profiles_enabled = True
        self.state.save()
        self.state.journal.info(f"Сеть {name}: пресет {preset}" + (
            f" · отпечаток {fingerprint}" if fingerprint else ""))
        return self._render()

    def act_remove_network(self, name: str) -> dict[str, Any]:
        self.state.config.network_presets.pop(name, None)
        self.state.save()
        return self._render()

    def act_remember_hour(self) -> dict[str, Any]:
        hour = datetime.now().strftime("%H")
        self.state.config.hour_presets[hour] = self.state.config.preset
        self.state.save()
        self.state.journal.info(f"Час {hour}: пресет {self.state.config.preset}")
        return self._render()

    def act_remove_hour(self, hour: str) -> dict[str, Any]:
        self.state.config.hour_presets.pop(str(hour), None)
        self.state.save()
        return self._render()

    def act_add_domain(self) -> dict[str, Any]:
        from . import lists

        value = (self.state._domain_input or "").strip()
        if not value:
            return {}
        ok, error = lists.add_domain(self.state.config.zapret_dir, value)
        self.state.journal.info(f"Домен {value} добавлен" if ok else "Домен: " + error)
        return self._render() if ok else {}

    def act_remove_domain(self) -> dict[str, Any]:
        from . import lists

        value = (self.state._domain_input or "").strip()
        if not value:
            return {}
        ok, error = lists.add_domain(self.state.config.zapret_dir, value, exclude=True)
        self.state.journal.info(f"Домен {value} убран" if ok else "Домен: " + error)
        return self._render() if ok else {}

    def act_measure_mtu(self) -> dict[str, Any]:
        from . import zapret_tools

        value = zapret_tools.measure_mtu()
        if value:
            self.state.config.mtu = int(value)
            self.state.save()
            self.state.journal.info(f"MTU: {value} байт")
        else:
            self.state.journal.warn("MTU определить не удалось")
        return self._render()

    def _dialog(self, mode: str, **kwargs):
        try:

            if self._window is None:
                return None
            return self._window.create_file_dialog(mode, **kwargs)
        except Exception:  # noqa: BLE001
            return None

    def act_choose_zapret_dir(self) -> dict[str, Any]:
        import webview

        result = self._dialog(webview.FOLDER_DIALOG)
        if result:
            path = result[0] if isinstance(result, (list, tuple)) else result
            self.state.config.zapret_dir = str(path)
            self.state.config.presets = list_presets(self.state.config.zapret_dir)
            self.state.save()
        return self._render()

    def act_choose_incy_exe(self) -> dict[str, Any]:
        import webview

        result = self._dialog(webview.OPEN_DIALOG, file_types=("incy.exe",))
        if result:
            self.state.config.incy_exe = str(result[0] if isinstance(result, (list, tuple)) else result)
            self.state.save()
        return self._render()

    def act_choose_tg_exe(self) -> dict[str, Any]:
        import webview

        result = self._dialog(webview.OPEN_DIALOG, file_types=("TgWsProxy*.exe",))
        if result:
            self.state.config.tg_exe = str(result[0] if isinstance(result, (list, tuple)) else result)
            self.state.save()
        return self._render()

    def act_check_zapret(self) -> dict[str, Any]:
        self.state.journal.info("zapret найден: " + self.state.config.zapret_dir
                                if self.state.zapret_installed else
                                "zapret не найден: " + self.state.config.zapret_dir)
        return self._render()

    def act_rescan_presets(self) -> dict[str, Any]:
        scanned = list_presets(self.state.config.zapret_dir)
        self.state.config.presets = scanned
        if scanned and not self.state.config.preset:
            self.state.config.preset = scanned[0]
        self.state.save()
        self.state.journal.info(f"Пресеты пересканированы: {len(scanned)}")
        return self._render()

    def act_restart_elevated(self) -> dict[str, Any]:
        self.state.journal.warn("Перезапуск от администратора: запустите программу вручную от имени администратора")
        return {}

    def act_stop_bypass(self) -> dict[str, Any]:
        self.state.engine.stop()
        self.state.save()
        return self._render()

    def act_diagnose(self) -> dict[str, Any]:
        from .cli import _recommend

        results = run_checks(self.state.effective_targets(), self.state.config.check_timeout,
                             self.state.config.check_attempts, self.state.config.tls_mode)
        ok = sum(1 for item in results if item.ok)
        self.state._diagnosis = {
            "summary": f"{ok} из {len(results)} доступны",
            "recommendation": _recommend(results, self.state.config.presets),
            "rows": [{"name": item.name, "ok": item.ok,
                      "verdict": "доступно" if item.ok else (getattr(item, "cause", "") or "сеть"),
                      "ms": item.ms} for item in results],
        }
        self.state.journal.info("Диагноз DPI: " + self.state._diagnosis["summary"])
        return self._render()

    def act_problem_report(self) -> dict[str, Any]:
        path = _write_report(self.state, "problem")
        self.state.journal.info(f"Отчёт собран: {path}")
        _open_path(str(self.state.data_dir))
        return self._render()

    def act_blackbox(self) -> dict[str, Any]:
        path = _write_report(self.state, "blackbox")
        self.state.journal.info(f"Чёрный ящик: {path}")
        return self._render()

    def act_export_diagnostics(self) -> dict[str, Any]:
        path = _write_report(self.state, "diagnostics")
        self.state.journal.info(f"Отчёт диагностики: {path}")
        return self._render()

    def act_restore_ipset(self) -> dict[str, Any]:
        from . import zapret_tools

        ok, error = zapret_tools.restore_ipset(self.state.config.zapret_dir)
        if ok:
            self.state._cache.pop("ipset", None)
            self.state.journal.info("ipset восстановлен из ipset-all.txt.backup")
        else:
            self.state.journal.warn("ipset: " + error)
        return self._render()

    def act_check_zapret_version(self) -> dict[str, Any]:
        from . import zapret_tools

        try:
            latest = zapret_tools.latest_version()
            self.state.config.zapret_latest_version = latest
            self.state.journal.info(f"Версия zapret на GitHub: {latest}")
        except Exception as error:  # noqa: BLE001
            self.state.journal.warn(f"Версия zapret: {error}")
        return self._render()

    def act_show_command(self) -> dict[str, Any]:
        self.state.journal.info(f"Пресет {self.state.config.preset}: {self.state.engine.describe_command()}")
        return {}

    def act_show_winws_output(self) -> dict[str, Any]:
        output = self.state.winws_output.replace("\r", "").replace("\n", " | ")
        self.state.journal.info("Вывод winws2: " + (output or "пусто"))
        return {}

    def act_open_incy(self) -> dict[str, Any]:
        if self.state.incy_installed:
            _open_path(self.state.incy_exe)
        else:
            self.state.journal.warn("INCY не найден")
        return {}

    def act_update_zapret(self) -> dict[str, Any]:
        # Как в C#: сначала подтверждение (MessageBox → window.confirm), потом загрузка.
        return {"confirm": {
            "text": "Скачать последнюю версию zapret с GitHub, распаковать рядом и переключить "
                    "программу? Пользовательские списки переносятся.",
            "action": "update_zapret_confirm",
        }}

    def act_update_zapret_confirm(self) -> dict[str, Any]:
        from . import zapret_tools

        current = self.state.config.zapret_dir
        self.state.journal.info("Обновление zapret: скачиваю последний релиз…")

        def worker() -> None:
            new_dir, error = zapret_tools.prepare_update(
                current, log=self.state.journal.info)
            if error:
                self.state.journal.error("Обновление zapret: " + error)
                return
            self.state.config.zapret_dir = new_dir
            self.state.config.presets = list_presets(new_dir)
            if self.state.config.presets and (
                    self.state.config.preset not in self.state.config.presets):
                self.state.config.preset = "general.bat" if "general.bat" in self.state.config.presets \
                    else self.state.config.presets[0]
            self.state.save()
            self.state.journal.info(f"Обновление zapret завершено: {new_dir}")

        threading.Thread(target=worker, daemon=True).start()
        return self._render()

    def act_open_config(self) -> dict[str, Any]:
        _open_path(str(self.state.store.path))
        return {}

    def act_open_data_dir(self) -> dict[str, Any]:
        _open_path(str(self.state.data_dir))
        return {}

    def act_open_base_dir(self) -> dict[str, Any]:
        _open_path(str(self.state.data_dir.parent))
        return {}

    def act_open_releases(self) -> dict[str, Any]:
        _open_path("https://github.com/sanitardoma/zapret-native/releases")
        return {}

    def act_set_autostart(self) -> dict[str, Any]:
        from . import behaviors

        config = self.state.config
        enabled = not behaviors.autostart_enabled()
        import sys

        ok = behaviors.apply_autostart(enabled, sys.executable, config.autostart_boot)
        if ok:
            config.autostart = enabled
            self.state.save()
            if enabled:
                mode = behaviors.autostart_mode()
                self.state.journal.info(
                    "Автозапуск включён: " + ("задача планировщика с правами" if mode == "task"
                                              else "ключ Run без прав"))
            else:
                self.state.journal.info("Автозапуск выключен")
        else:
            self.state.journal.warn("Автозапуск: не удалось изменить задачу")
        return self._render()

    def act_restart_discord(self) -> dict[str, Any]:
        from . import portable

        ok, log = portable.restart_discord()
        for line in log:
            self.state.journal.info(line)
        if not ok:
            self.state.journal.warn("Discord перезапустить не удалось")
        return {}

    def act_check_discord_route(self) -> dict[str, Any]:
        targets = [item for item in self.state.effective_targets()
                   if "discord" in str(item.get("name", "")).lower()]
        results = run_checks(targets, self.state.config.check_timeout, self.state.config.check_attempts,
                             self.state.config.tls_mode)
        ok = sum(1 for item in results if item.ok)
        self.state.journal.info("Discord: {} из {} доступны{}".format(
            ok, len(results), "" if ok else " — похоже, трафик идёт мимо туннеля"))
        return {}

    def act_journal_filter(self, index: int) -> dict[str, Any]:
        self.state._journal_filter = {1: "error", 2: "warn"}.get(index, "all")
        return self._render()

    def act_journal_clear(self) -> dict[str, Any]:
        self.state.journal.clear()
        return self._render()

    def act_journal_open(self) -> dict[str, Any]:
        _open_path(str(getattr(self.state.journal, "path", "") or ""))
        return {}

    def act_copy_proxy(self) -> dict[str, Any]:
        info = self.state.vpn_info
        if not info.get("port"):
            self.state.journal.warn("VPN: адрес прокси неизвестен — выберите клиента")
            return {}
        scheme = "socks5" if info.get("kind") != "http" else "http"
        _copy(f"{scheme}://{info.get('host') or '127.0.0.1'}:{int(info['port'])}")
        return {}

    def act_tg_download(self) -> dict[str, Any]:
        self.state.journal.info("Скачиваю tg-ws-proxy с GitHub…")

        def worker() -> None:
            ok, error = self.state.tg.download()
            if ok:
                self.state.save()
                self.state.journal.info("tg-ws-proxy готов к запуску")
            else:
                self.state.journal.error("Скачивание tg-ws-proxy: " + error)

        threading.Thread(target=worker, daemon=True).start()
        return self._render()

    def act_tg_online(self) -> dict[str, Any]:
        """Проверить локальный порт моста Telegram и обновить экран."""
        try:
            from .netinfo import tcp_open

            open_ = tcp_open("127.0.0.1", int(self.state.tg_port), 0.4)
        except Exception:  # noqa: BLE001 - проверка не должна ронять окно
            open_ = False
        self.state.journal.info("Telegram: порт " + ("открыт" if open_ else "закрыт"))
        return self._render()

    def act_tg_toggle(self) -> dict[str, Any]:
        if self.state.tg_running:
            self.state.tg.stop()
            self.state.save()
            return self._render()
        ok, error = self.state.tg.start()
        if not ok:
            self.state.journal.warn("tg-ws-proxy: " + error)
        self.state.save()
        return self._render()

    def act_tg_open(self) -> dict[str, Any]:
        self.state.tg.open_link()
        return {}

    def act_tg_copy(self) -> dict[str, Any]:
        _copy(self.state.tg_link)
        return {}

    def act_export_config(self) -> dict[str, Any]:
        import webview

        result = self._dialog(webview.SAVE_DIALOG, save_filename="zapret-settings.json")
        if not result:
            return {}
        path = result if isinstance(result, str) else result[0]
        try:
            path = _safe_user_path(path)
            Path(path).write_text(
                json.dumps(self.state.config.to_dict(), ensure_ascii=False, indent=2),
                encoding="utf-8")
            self.state.journal.info(f"Настройки экспортированы: {path}")
        except OSError as error:
            self.state.journal.error(f"Экспорт: {error}")
        return {}

    def act_import_config(self) -> dict[str, Any]:
        import webview

        result = self._dialog(webview.OPEN_DIALOG, file_types=("JSON (*.json)",))
        if not result:
            return {}
        path = result if isinstance(result, str) else result[0]
        try:
            path = _safe_user_path(path)
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            from .config import Config

            known = set(Config.__dataclass_fields__)
            values = {key: value for key, value in data.items() if key in known}
            self.state.config = Config(**values)
            self.state.save()
            self.state.journal.info(f"Настройки импортированы: {path}")
        except (OSError, ValueError, TypeError) as error:
            self.state.journal.error(f"Импорт: {error}")
        return self._render()

    def act_restore_snapshot(self, index: int) -> dict[str, Any]:
        from .health import ConfigHistory

        snapshots = ConfigHistory(self.state.data_dir).list()
        if not 0 <= int(index) < len(snapshots):
            return {}
        try:
            ConfigHistory(self.state.data_dir).restore(snapshots[int(index)], self.state.store.path)
            self.state.config = self.state.store.load()
            self.state.journal.info("Настройки возвращены из снимка")
        except OSError as error:
            self.state.journal.error(f"Возврат настроек: {error}")
        return self._render()

    def _install_from_folder(self) -> dict[str, Any] | None:
        """Обновление из папки update рядом с программой, если там есть exe."""
        from . import updateguard

        folder = Path(sys.executable).parent / "update"
        if not updateguard.available_in_folder(str(folder)):
            return None
        ok, result = updateguard.install_from_folder(str(folder), str(Path(sys.executable)))
        if not ok:
            self.state.journal.error("Установка из папки update: " + result)
            return self._render()
        self.state.journal.info("Обновление из папки update: программа закроется и перезапустится")
        if self._window is not None:
            self._window.destroy()
        return {}

    def act_check_updates(self) -> dict[str, Any]:
        from . import updateguard

        url = str(getattr(self.state.config, "update_manifest_url", "") or "")
        if not url:
            self.state.journal.warn("Автообновление: не задан адрес манифеста")
            return {}

        def worker(report) -> dict[str, Any]:
            report(message="проверяю манифест…", percent=5)
            info = updateguard.check(url, self.state.version)
            if info.error and info.error != "обновлений нет":
                return {"ok": False, "error": info.error}
            if updateguard.is_newer(info.latest, self.state.version):
                return {"ok": True, "message": f"доступна версия {info.latest}"}
            return {"ok": True, "message": f"установлена последняя версия {self.state.version}"}

        if self.state.start_job("check", "Проверка обновлений", worker):
            return self._render()
        self.state.journal.info("Проверка обновлений уже идёт")
        return self._render()

    def act_install_update(self) -> dict[str, Any]:
        """Скачать обновление в фоне и подготовить замену exe (Updater.Install).

        Скачивание десятков мегабайт синхронно держало мост pywebview и
        выглядело как «программа зависла» — поэтому фоновая задача с прогрессом
        (как в bypass-tray 2.0.6.2).
        """
        from . import updateguard

        url = str(getattr(self.state.config, "update_manifest_url", "") or "")
        if not url:
            self.state.journal.warn("Автообновление: не задан адрес манифеста")
            return {}
        window = self._window
        state = self.state

        def worker(report) -> dict[str, Any]:
            if state._shutting_down:
                return {"ok": False, "error": "приложение закрывается"}
            report(message="проверяю обновление…", percent=1)
            info = updateguard.check(url, state.version)
            if info.error and info.error != "обновлений нет":
                return {"ok": False, "error": info.error}
            if not updateguard.is_newer(info.latest, state.version):
                return {"ok": True, "message": f"установлена последняя версия {state.version}"}
            target = str(Path(sys.executable).parent / "ZapretPython.exe")

            def progress(percent: int, done: int, total: int) -> None:
                message = "скачиваю обновление…"
                if total:
                    message = (f"скачиваю обновление · {done // 1048576} "
                               f"из {max(1, total // 1048576)} МБ")
                report(message=message, percent=max(1, min(99, int(percent))))

            ok, result = updateguard.install(info.url, target, info.sha256,
                                             progress=progress)
            if not ok:
                return {"ok": False, "error": result}
            report(message=f"обновление {info.latest} скачано, перезапускаю…", percent=100)
            # Скрипт замены ждёт выхода процесса: закрываем окно после ответа.
            if window is not None:
                try:
                    window.destroy()
                except Exception:  # noqa: BLE001, S110 - окно могло уже закрыться
                    pass
            return {"ok": True, "message": f"обновление {info.latest} скачано"}

        if self.state.start_job("update", "Обновление программы", worker):
            return self._render()
        self.state.journal.info("Обновление уже идёт")
        return self._render()

    # --- командная палитра (Ctrl+K)
    def act_show_palette(self) -> dict[str, Any]:
        self.state.palette_open = True
        self.state.palette_query = ""
        self.state.palette_index = 0
        return self._render()

    def act_palette_filter(self, text: str) -> dict[str, Any]:
        self.state.palette_query = text or ""
        self.state.palette_index = 0
        return self._render()

    def act_palette_move(self, direction: int) -> dict[str, Any]:
        items = dialogs.palette_actions(self.state.palette_query)
        if not items:
            return {}
        step = 1 if direction > 0 else -1
        self.state.palette_index = max(0, min(len(items) - 1, self.state.palette_index + step))
        return self._render()

    def act_palette_enter(self) -> dict[str, Any]:
        return self.act_palette_run(self.state.palette_index)

    def act_palette_run(self, index: int) -> dict[str, Any]:
        items = dialogs.palette_actions(self.state.palette_query)
        if not 0 <= int(index) < len(items):
            return {}
        method = items[int(index)][2]
        self.state.palette_open = False
        result = self.call(method, [])
        result = result or {}
        result["render"] = True
        return result

    def act_palette_outside(self) -> dict[str, Any]:
        self.state.palette_open = False
        return self._render()

    def act_escape(self) -> dict[str, Any]:
        if self.state.palette_open:
            self.state.palette_open = False
            return self._render()
        if self.state.wizard_open:
            return self.act_wizard_skip()
        return {}

    def act_open_zapret_dir(self) -> dict[str, Any]:
        _open_path(self.state.config.zapret_dir)
        return {}

    def act_nav_home(self) -> dict[str, Any]:
        self.state.screen = "home"
        return self._render()

    def act_nav_profiles(self) -> dict[str, Any]:
        self.state.screen = "profiles"
        return self._render()

    def act_nav_vpn(self) -> dict[str, Any]:
        self.state.screen = "vpn"
        return self._render()

    def act_nav_diagnostics(self) -> dict[str, Any]:
        self.state.screen = "diagnostics"
        return self._render()

    def act_nav_journal(self) -> dict[str, Any]:
        self.state.screen = "journal"
        return self._render()

    def act_nav_settings(self) -> dict[str, Any]:
        self.state.screen = "settings"
        return self._render()

    # --- мастер первого запуска (WizardWindow)
    def act_wizard_next(self) -> dict[str, Any]:
        if self.state.wizard_step >= 3:
            return self._wizard_finish()
        self.state.wizard_step += 1
        return self._render()

    def act_wizard_back(self) -> dict[str, Any]:
        self.state.wizard_step = max(0, self.state.wizard_step - 1)
        return self._render()

    def act_wizard_reset(self) -> dict[str, Any]:
        """Показать мастер первого запуска заново (идея wizard_reset из bypass-tray)."""
        self.state.config.wizard_done = False
        self.state.wizard_open = True
        self.state.save()
        self.state.journal.info("Мастер первого запуска открыт заново")
        return {"render": True}

    def act_wizard_skip(self) -> dict[str, Any]:
        return self._wizard_finish()

    def act_wizard_choose_folder(self) -> dict[str, Any]:
        import webview

        result = self._dialog(webview.FOLDER_DIALOG)
        if result:
            path = result[0] if isinstance(result, (list, tuple)) else result
            self.state.config.zapret_dir = str(path)
            self.state.config.presets = list_presets(self.state.config.zapret_dir)
            if self.state.config.presets and self.state.config.preset not in self.state.config.presets:
                self.state.config.preset = ("general.bat" if "general.bat" in self.state.config.presets
                                            else self.state.config.presets[0])
            self.state.save()
        return self._render()

    def act_wizard_open_data(self) -> dict[str, Any]:
        _open_path(str(self.state.data_dir))
        return {}

    def _wizard_finish(self) -> dict[str, Any]:
        self.state.wizard_open = False
        self.state.config.wizard_done = True
        self.state.save()
        self.state.journal.info("Мастер первого запуска завершён")
        return self._render()

    # --- служебное
    def ready(self) -> dict[str, Any]:
        _place_window(_hwnd(self._window))
        _enable_window_resize(_hwnd(self._window))
        return {}

    def window_rect(self) -> dict[str, int]:
        """Текущее окно в физических пикселях — для перетаскивания и краёв."""
        from ctypes import wintypes

        handle = _hwnd(self._window)
        if not handle:
            return {}
        rect = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.RECT)]
        ctypes.windll.user32.GetWindowRect(handle, ctypes.byref(rect))
        return {"left": rect.left, "top": rect.top,
                "width": rect.right - rect.left, "height": rect.bottom - rect.top}

    def move_window(self, left: int = 0, top: int = 0) -> dict[str, Any]:
        handle = _hwnd(self._window)
        if handle:
            ctypes.windll.user32.SetWindowPos.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                ctypes.c_int, ctypes.c_int, ctypes.c_uint]
            ctypes.windll.user32.SetWindowPos(handle, 0, int(left), int(top), 0, 0, 0x0015)
        return {}

    def resize_window(self, width: int = 0, height: int = 0) -> dict[str, Any]:
        handle = _hwnd(self._window)
        if handle:
            ctypes.windll.user32.SetWindowPos.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                ctypes.c_int, ctypes.c_int, ctypes.c_uint]
            ctypes.windll.user32.SetWindowPos(handle, 0, 0, 0,
                                              max(900, int(width)), max(600, int(height)), 0x0016)
        return {}

    def resized(self, width: int = 0, height: int = 0) -> dict[str, Any]:
        try:
            value_w, value_h = int(width), int(height)
        except (TypeError, ValueError):
            return {}
        if value_w >= 800 and value_h >= 500:
            self.state.config.window_width = max(1000, min(value_w, 2400))
            self.state.config.window_height = max(660, min(value_h, 1600))
        return {}

    def to(self, message: str) -> dict[str, Any]:  # pragma: no cover - заглушка
        return {}

    def toast(self, message: str) -> None:
        self.state.journal.info(str(message))
        if self.state.tray is not None:
            self.state.tray.notify(str(message))


def _incy_tunnel_mode() -> str:
    """Режим туннеля INCY из %LOCALAPPDATA%\\INCY\\preferences.json (IncyInfo.TunnelMode)."""
    import re

    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    file = Path(base) / "INCY" / "preferences.json"
    try:
        text = file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "неизвестно"
    match = re.search(r'"tunnelMode"\s*:\s*"([^"]+)"', text)
    return match.group(1) if match else "неизвестно"


def _hwnd(window) -> int:
    """HWND окна pywebview: нужен для перетаскивания шапки."""
    if window is None:
        return 0
    for attribute in ("native", "gui"):
        target = getattr(window, attribute, None)
        handle = getattr(target, "Handle", None) or getattr(target, "hwnd", None)
        if handle:
            root = ctypes.windll.user32.GetAncestor(int(handle), 2)  # GA_ROOT
            return int(root or handle)
    return _window_by_pid()


def _window_by_pid() -> int:
    """Видимое верхнеуровневое окно процесса с наибольшей площадью."""
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    process_id = ctypes.windll.kernel32.GetCurrentProcessId()
    found: list[tuple[int, int]] = []
    prototype = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _lparam):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == process_id and user32.IsWindowVisible(hwnd):
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            area = (rect.right - rect.left) * (rect.bottom - rect.top)
            if area > 0:
                found.append((area, int(hwnd)))
        return True

    user32.EnumWindows(prototype(callback), 0)
    found.sort(reverse=True)
    return found[0][1] if found else 0



def _enable_window_resize(handle: int) -> None:
    """Frameless-окно: WS_THICKFRAME даёт края и изменение размера."""
    if not handle:
        return
    user32 = ctypes.windll.user32
    try:
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
        user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        style = user32.GetWindowLongPtrW(handle, -16)
        user32.SetWindowLongPtrW(handle, -16, style | 0x00040000 | 0x00010000)
        user32.SetWindowPos(handle, 0, 0, 0, 0, 0, 0x0027)
    except Exception:  # noqa: BLE001 - оформление окна не критично
        return


def _place_window(handle: int) -> None:
    """Вернуть окно на экран: у pywebview бывает сохранённая позиция вне монитора."""
    if not handle:
        return
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.IsIconic.argtypes = [ctypes.c_void_p]
    user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    if user32.IsIconic(handle):
        user32.ShowWindow(handle, 9)  # SW_RESTORE: окно могло стартовать свёрнутым
    rect = wintypes.RECT()
    work = wintypes.RECT()
    user32.GetWindowRect(handle, ctypes.byref(rect))
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work), 0)  # SPI_GETWORKAREA
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    outside = (rect.left < work.left - 40 or rect.top < work.top - 40
               or rect.right > work.right + 40 or rect.bottom > work.bottom + 40)
    if width < 500 or height < 300 or outside:
        width = min(1280, work.right - work.left - 40)
        height = min(800, work.bottom - work.top - 40)
        left = work.left + (work.right - work.left - width) // 2
        top = work.top + (work.bottom - work.top - height) // 2
        user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        user32.SetWindowPos(handle, 0, left, top, width, height, 0x0014)


def _home_snapshot(state: UiState) -> dict[str, Any]:
    """Точечное обновление Главной без пересборки дерева."""
    bypass = state.engine_running
    vpn_on = state.incy_running
    scan = state.scan
    text = {
        "bypassState": "включён" if bypass else "выключен",
        "bypassPreset": f"пресет: {state.config.preset}" if state.config.preset else "пресет не выбран",
        "bypassChipText": "Выключить обход" if bypass else "Включить обход",
        "vpnState": "подключён" if vpn_on else "отключён",
        "vpnPort": state.vpn_address or "VPN не выбран",
        "vpnChipText": "Отключить VPN" if vpn_on else "Подключить VPN",
        "scanStep": scan.step_text(),
        "scanButtonText": "Подбирать…" if scan.running else "Подобрать и включить",
        "resultsHint": state.checks_hint(),
        "pillTitle": state.mode_text(),
        "pillSub": state.pill_sub_text(),
    }
    if scan.best_text():
        text["scanBest"] = scan.best_text()
    try:
        from . import routeinfo

        routes = routeinfo.build_routes(state)
        for item in routes:
            text[f"route_{item.key}_status"] = item.status
            text[f"route_{item.key}_detail"] = item.detail
            text[f"route_{item.key}_speed"] = item.speed
            text[f"route_{item.key}_ping"] = item.ping
            text[f"route_{item.key}_advice"] = item.advice
        text["routeVerdict"] = routeinfo.verdict(routes)[1]
    except Exception:  # noqa: BLE001,S110 - сводка не должна ломать тик
        pass
    try:
        from . import traffic as traffic_module

        rates = state.traffic_rates
        vpn_rates = rates.get("vpn") or {}
        direct = rates.get("direct") or {}
        zapret = rates.get("zapret") or {}

        def rate_text(item: dict, available: bool = True) -> str:
            if not available or item.get("in") is None:
                return "не измеряется"
            return (f"↓ {traffic_module.format_rate(item.get('in'))} "
                    f"↑ {traffic_module.format_rate(item.get('out'))}")

        text["rateVpn"] = rate_text(vpn_rates, bool(vpn_rates.get("available")))
        text["rateZapret"] = rate_text(zapret, bool(zapret.get("measured")))
        text["rateDirect"] = rate_text(direct)
        text["rateOutbounds"] = screens.outbound_text(rates)
        text["blockedCount"] = f"доменов: {int(state.refilter_info.get('count') or 0)}"
    except Exception as error:  # noqa: BLE001 - счётчики не должны ломать тик
        text["rateVpn"] = "не измеряется"
        del error
    tun_info = state.tun_info
    text["tunState"] = ("включён" if tun_info.get("running") else
                        "выключен" if tun_info.get("available") else "недоступен")
    text["tunChipText"] = "Выключить TUN" if tun_info.get("enabled") else "Включить TUN"
    snap: dict[str, Any] = {
        "text": text,
        "bg": {"pillDot": k.c(k.AMBER) if scan.running else (
            k.c(k.GREEN) if state.engine.running else (
                k.c(k.BLUE) if state.vpn_running else k.c(k.TEXT_MUTE)))},
        "width": {"scanBar": f"{scan.percent()}%"},
    }
    if scan.running:
        snap["shown"] = ["scanCancel"]
    else:
        snap["hidden"] = ["scanCancel"]
    return snap


# ---------------------------------------------------------------- Запуск окна
def document(html: str, theme: str) -> str:
    # CSS образца (bypass-tray, MIT) и наши дополнения.
    styles = [
        _asset("css/tokens.css"),
        _asset("css/app.css"),
        _asset("css/map.css"),
        _asset("app.css"),
    ]
    template = _asset("index.html")
    return (template
            .replace("/*CSS*/", "\n".join(styles))
            .replace("<!--APP-->", html)
            .replace("/*JS*/", _asset("app.js"))
            .replace('data-theme="dark"', f'data-theme="{theme}"'))


def _scale() -> float:
    """DPI-масштаб системы: окно создаётся в физических пикселях, как у WPF."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:  # noqa: BLE001 - старые Windows без shcore
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            return 1.0
    try:
        dpi = ctypes.windll.user32.GetDpiForSystem()
        return max(1.0, dpi / 96.0)
    except Exception:  # noqa: BLE001
        return 1.0


class _DemoEngine:
    """Заглушка движка для скриншотов: без tasklist и sc query."""

    running = False
    installed = True

    def start(self, preset=None):
        return True, ""

    def stop(self, keep_preset: bool = True) -> None:
        return None

    def driver_state(self) -> str:
        return "RUNNING"

    def foreign_pids(self) -> list[int]:
        return []

    def our_pid(self) -> int:
        return 0

    def describe_command(self, preset=None) -> str:
        return ""


class _DemoIncy:
    running = False
    installed = True
    exe = "C:\\Program Files\\INCY\\incy.exe"

    def start(self):
        return True, ""

    def stop(self) -> None:
        return None

    def probe_port(self, timeout: float = 0.2) -> bool:
        return False


class _DemoScanner:
    def __init__(self):
        self.results = []
        self.best = ""

    def cancel(self) -> None:
        return None

    def scan(self, presets=None, progress=None):
        return []


class _DemoTelegram:
    configured = True
    running = False
    link = "tg://proxy?server=example&port=443&secret=0123"


def _demo_state(screen: str = "home") -> UiState:
    config = Config()
    config.zapret_dir = "C:\\zapret-discord-youtube-2.0.0"
    config.preset = "general.bat"
    config.presets = ["general.bat"]
    config.targets = [{"name": f"Цель {index}", "url": "", "kind": "http"} for index in range(1, 13)]
    config.last_ok_count = 12
    config.last_stability = 0.0
    config.scan_history = [{"at": time.time(), "preset": "general.bat", "ok": 12, "total": 12,
                            "ping": 379, "mbps": 0.0, "stability": 0.0}]
    config.speed_history = []
    # Демо-конфиг одноразовый: тик и health-день пишут в store, а фикстуру
    # demo-config.json в репозитории нельзя переписывать при каждом рендере.
    import tempfile

    demo_dir = Path(tempfile.mkdtemp(prefix="zapret-demo-"))
    store = ConfigStore(demo_dir / "config.json")
    state = UiState(store, config, Journal(), _DemoEngine(), _DemoScanner(), _DemoIncy(), _DemoTelegram())
    state.screen = screen
    # Демо-данные для скриншотов: счётчики путей без живой сети.
    state._demo_rates = True
    state._traffic_state = {
        "vpn": {"in": 214_000.0, "out": 61_000.0, "available": True, "reason": ""},
        "zapret": {"in": 1_640_000.0, "out": 240_000.0, "measured": True},
        "direct": {"in": 385_000.0, "out": 92_000.0, "estimate": True},
        "at": 0,
    }
    return state


def _install_crash_log(folder: Path):
    """Файл аварий: windowed-exe без консоли иначе теряет traceback потоков."""
    import faulthandler
    import threading
    import traceback

    try:
        folder.mkdir(parents=True, exist_ok=True)
        stream = (folder / "crash.log").open("a", encoding="utf-8")
    except OSError:
        return None
    try:
        faulthandler.enable(stream, all_threads=True)
    except (OSError, ValueError):
        pass

    def hook(exc_type, exc, tb):
        traceback.print_exception(exc_type, exc, tb, file=stream)
        stream.flush()

    def thread_hook(args):
        traceback.print_exception(args.exc_type, args.exc_value, args.exc_traceback, file=stream)
        stream.flush()

    sys.excepthook = hook
    threading.excepthook = thread_hook
    return stream


def _error_page(screen: str, error: Exception) -> str:
    """Аварийная заглушка вместо пустого окна: что случилось и где смотреть."""
    from . import webui_kit as kit

    try:
        detail = f"{type(error).__name__}: {error}"
    except Exception:  # noqa: BLE001
        detail = "неизвестная ошибка"
    card = kit.card(
        kit.card_head("Экран не отрисовался", screen, ""),
        kit.muted("Проверка и настройки не потеряны — переключите экран или "
                  "перезапустите программу. Подробности — в журнале."),
        f'<div class="inline-note" style="margin-top:8px">{kit.esc(detail)}</div>',
        kit.spaced(kit.actions(kit.button("Перезагрузить", primary=True,
                                         a=kit.act("reload")),
                              kit.button("Журнал", a=kit.act("nav", "journal"))), top=12),
    )
    return card


def _compose(state: UiState) -> str:
    """Собрать дерево окна: экран плюс оверлей (мастер или палитра)."""
    builder = screens.BUILDERS.get(state.screen, screens.build_dashboard)
    overlay = ""
    if state.palette_open:
        overlay = dialogs.build_palette(state)
    elif state.wizard_open:
        overlay = dialogs.build_wizard(state)
    return shell.shell(state, state.screen, builder(state), overlay)


def _render_screen(state: UiState) -> str:
    return document(_compose(state), state.theme)


def main(config_path: str | None = None, zapret_dir: str | None = None,
         demo: bool = False, out: str | None = None) -> int:
    if demo:
        state = _demo_state()
        text = _render_screen(state)
        if out:
            Path(out).write_text(text, encoding="utf-8")
            print(f"Записано: {out}")
            return 0
        print(text)
        return 0

    from .incy import Incy
    from .scanner import Scanner
    from .telegram import TelegramBridge

    store = ConfigStore(config_path)
    _install_crash_log(store.path.parent)
    from .winproc import acquire_single_instance, focus_existing_window

    single_instance = acquire_single_instance()
    if single_instance is None:
        focus_existing_window()
        print("Запрет уже запущен — окно показано")
        return 0
    config = store.load()
    normalized = normalize(config)
    save_error = ""
    if normalized or store.migrations:
        try:
            store.save(config)
        except OSError as error:
            save_error = str(error)
    if zapret_dir:
        config.zapret_dir = zapret_dir
    loc.set_lang(config.lang)
    journal = Journal(store.path.parent / "zapret-py.log")
    if save_error:
        journal.warn("Конфиг не сохранён: " + save_error)
    if store.migrations:
        journal.info("Конфиг мигрирован: " + "; ".join(store.migrations))
    if getattr(store, "last_secret_error", ""):
        journal.warn("Секреты конфига: " + str(store.last_secret_error))
    from . import updateguard

    update_state = updateguard.recover_on_start(log=journal.warn)
    crash_loop = updateguard.record_boot(log=journal.warn)
    if update_state == "rolled_back":
        journal.warn("Обновление откатано: новая версия не запустилась — возвращаю прежнюю")
        return 0
    if crash_loop:
        journal.warn("3 запуска за 5 минут — безопасный режим: обход не запускается")
    if normalized:
        journal.info("Конфиг проверен: значения приведены к допустимым")
    engine = ZapretEngine(config, journal, store.path.parent)
    scanner = Scanner(engine, config, journal)
    incy = Incy(config.incy_exe, config.incy_port)
    telegram = TelegramBridge(config, journal, store.path.parent)
    state = UiState(store, config, journal, engine, scanner, incy, telegram)
    state.safe_mode_run = crash_loop
    threading.Thread(target=updateguard.mark_healthy_later,
                     args=(sys.executable, 60), kwargs={"log": journal.warn},
                     daemon=True).start()
    killswitch.cleanup()
    threading.Thread(target=state.check_updates_quietly, daemon=True).start()
    if getattr(config, "browser_vpn_mode", browserproxy.MODE_OFF) != browserproxy.MODE_OFF:
        _backup, _info = browserproxy.apply(
            config.browser_vpn_mode, store.path.parent,
            int(getattr(config, "browser_vpn_port", 0) or config.incy_port),
            config.browser_vpn_backup)
        config.browser_vpn_backup = _backup
    elif config.browser_vpn_backup:
        browserproxy.disable(config.browser_vpn_backup)
        config.browser_vpn_backup = ""
    api = Api(state)
    state.wizard_open = not bool(getattr(config, "wizard_done", False))
    state.apply_hotkeys()

    try:
        import webview
    except ImportError:
        print("pywebview не установлен: pip install pywebview")
        return 2

    # Размеры окна — в логических пикселях (DIP), как WindowWidth/WindowHeight в C#:
    # масштаб DPI применяет сам pywebview, повторно умножать нельзя.
    width = max(1000, int(getattr(config, "window_width", 1180) or 1180))
    height = max(660, int(getattr(config, "window_height", 780) or 780))
    try:
        user32 = ctypes.windll.user32
        dpi = user32.GetDpiForSystem() or 96
        scale = dpi / 96.0
        screen_w = int(user32.GetSystemMetrics(0) / scale)
        screen_h = int(user32.GetSystemMetrics(1) / scale)
        width = min(width, max(1000, int(screen_w * 0.80)))
        height = min(height, max(660, int(screen_h * 0.80)))
        width = min(width, 1280)
        height = min(height, 800)
        # pywebview с нативной рамкой принимает физические пиксели: переводим DIP → px,
        # иначе при 225 % масштабе CSS-вьюпорт сжимается и интерфейс обрезается.
        width = int(width * scale)
        height = int(height * scale)
        min_width, min_height = int(1000 * scale), int(660 * scale)
    except Exception:  # noqa: BLE001 - размер экрана не критичен
        min_width, min_height = 1000, 660
    state.native_frame = True
    window = webview.create_window(
        "Запрет — обход блокировок",
        html=_render_screen(state),
        js_api=api,
        width=width,
        height=height,
        min_size=(min_width, min_height),
        frameless=False,
        background_color="#0D0F13",
        text_select=False,
    )
    api._window = window
    state.window = window
    api.start_tray()

    def on_loaded() -> None:
        _place_window(_hwnd(window))
        _enable_window_resize(_hwnd(window))

        def _reposition_later() -> None:
            _place_window(_hwnd(window))
            _enable_window_resize(_hwnd(window))

        threading.Timer(2.0, _reposition_later).start()
        state.on_startup()

    window.events.loaded += on_loaded

    def on_closing() -> bool:
        # Закрытие любым способом (Alt+F4): остановить обход, если включён StopOnExit.
        state.shutdown()
        return True

    window.events.closing += on_closing
    webview.start()
    return 0


def _safe_user_path(value: str) -> str:
    """Путь из диалога: только абсолютный, без .., UNC и управляющих символов."""
    raw = str(value or "").strip()
    if not raw or any(ord(char) < 32 for char in raw):
        raise ValueError("пустой путь или управляющие символы")
    if raw.startswith("\\\\"):
        raise ValueError("UNC-путь не разрешён")
    path = Path(raw)
    if not path.is_absolute():
        raise ValueError("нужен абсолютный путь")
    if ".." in path.parts:
        raise ValueError("путь с .. не разрешён")
    return str(path)


def _open_path(target: str | Path) -> None:
    """Открыть папку, файл или ссылку средствами Windows (Kit.OpenPath)."""
    if not target:
        return
    target = str(target)
    try:
        if target.startswith("http") or Path(target).exists():
            os.startfile(target)
    except OSError:
        pass


def _copy(text: str) -> None:
    """Положить текст в буфер обмена (Kit.Copy)."""
    if not text:
        return
    try:
        CF_UNICODETEXT = 13
        GMEM_MOVEABLE = 0x0002
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        if not user32.OpenClipboard(0):
            return
        try:
            user32.EmptyClipboard()
            data = text.encode("utf-16-le") + b"\x00\x00"
            handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
            pointer = kernel32.GlobalLock(handle)
            ctypes.memmove(pointer, data, len(data))
            kernel32.GlobalUnlock(handle)
            user32.SetClipboardData(CF_UNICODETEXT, handle)
        finally:
            user32.CloseClipboard()
    except Exception:  # noqa: BLE001 - буфер обмена не критичен
        return


def _write_report(state: UiState, kind: str) -> Path:
    """Отчёт «плохо работает»: здоровье, диагноз, журнал и конфиг без секретов."""
    config = state.config.to_dict()
    from .config import SECRET_FIELDS

    for secret in SECRET_FIELDS:
        config.pop(secret, None)
    health = state.health()
    text = [
        f"Запрет — отчёт ({kind})",
        "Время: {}".format(datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        f"Версия: {state.version}",
        "Здоровье: {} ({})".format(health["score"], health["label"]),
        "Разбивка: {}".format(health["breakdown"]),
        "Обход: {} · VPN: {}".format("включён" if state.engine.running else "выключен",
                                "включён" if state.incy_running else "выключен"),
        "",
        "Диагноз: %s" % (state.diagnosis["summary"] if state.diagnosis else "не запускался"),
        "Рекомендация: %s" % (state.diagnosis["recommendation"] if state.diagnosis else "—"),
        "",
        "Конфиг:",
        json.dumps(config, ensure_ascii=False, indent=2),
        "",
        "Журнал:",
        state.journal.as_text(),
    ]
    try:
        events = state.events.lines()
        if events:
            text.extend(["", "События с таймингами:", *events])
    except Exception:  # noqa: BLE001,S110 - старые/тестовые state без EventLog
        pass
    path = state.data_dir / ("zapret-{}-{}.txt".format(kind, datetime.now().strftime("%Y%m%d-%H%M%S")))
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(text), encoding="utf-8")
    except OSError:
        pass
    return path


def _cli() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Web-интерфейс «Запрета»")
    parser.add_argument("--demo", action="store_true", help="демо-данные для скриншотов")
    parser.add_argument("--out", help="записать HTML в файл вместо запуска окна")
    parser.add_argument("--screen", default="home", help="экран для демо-отрисовки")
    parser.add_argument("--overlay", choices=["palette", "wizard"], help="показать оверлей")
    parser.add_argument("--lang", default="ru", help="язык подписей: ru или en")
    arguments = parser.parse_args()
    if arguments.demo:
        loc.set_lang(arguments.lang)
        state = _demo_state(arguments.screen)
        state.config.lang = "en" if arguments.lang.lower().startswith("en") else "ru"
        if arguments.overlay == "palette":
            state.palette_open = True
        elif arguments.overlay == "wizard":
            state.wizard_open = True
            state.wizard_step = 0
        text = _render_screen(state)
        if arguments.out:
            Path(arguments.out).write_text(text, encoding="utf-8")
            print(f"Записано: {arguments.out}")
            return 0
        print(text)
        return 0
    return main()


if __name__ == "__main__":
    raise SystemExit(_cli())
