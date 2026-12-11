"""Поведение C# 3.13.1: расписание, профили сетей/часов, античит, сторож скорости, автозапуск."""
from __future__ import annotations

import datetime as dt
import re
import subprocess
import threading
import time
from collections.abc import Callable

from .config import Config
from .engine import ZapretEngine
from .journal import Journal
from .winproc import all_process_names, run_hidden


def parse_time(text: str, fallback: dt.time) -> dt.time:
    try:
        hour, minute = (int(part) for part in text.split(":")[:2])
        return dt.time(max(0, min(23, hour)), max(0, min(59, minute)))
    except (TypeError, ValueError):
        return fallback


def in_schedule_window(now: dt.time, on: str, off: str) -> bool:
    start = parse_time(on, dt.time(8, 0))
    end = parse_time(off, dt.time(23, 30))
    if start <= end:
        return start <= now < end
    return now >= start or now < end


def network_name() -> str:
    try:
        completed = run_hidden(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True,
            check=False,
            timeout=6,
        )
        output = completed.stdout.decode("cp866", errors="replace")
        for line in output.splitlines():
            stripped = line.strip()
            if stripped.startswith("SSID") and not stripped.startswith("BSSID"):
                _, _, value = stripped.partition(":")
                if value.strip():
                    return value.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return "сеть"


def process_names() -> set[str]:
    """Имена процессов из снимка Toolhelp32: без tasklist и окон консоли."""
    return {name for name in all_process_names() if name.endswith(".exe")}


def anti_cheat_hits(list_text: str, running: set[str]) -> list[str]:
    wanted = [item.strip().lower() for item in list_text.replace(";", ",").split(",") if item.strip()]
    return [name for name in wanted if any(name == item or name in item for item in running)]


# Имена задач и ключа Run отличаются от C#-версии: обе программы могут стоять рядом
# и не должны перезаписывать автозапуск друг друга.
TASK_NAME = "ZapretPy"
WATCHDOG_TASK = TASK_NAME + ".Ensure"
RUN_KEY = "ZapretPy"


def autostart_command() -> str:
    return '"{exe}" --minimized'


def _run_key_exists() -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            value, _ = winreg.QueryValueEx(key, RUN_KEY)
            return bool(value)
    except (OSError, ImportError):
        return False


def _write_run_key(exe_path: str) -> bool:
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.SetValueEx(key, RUN_KEY, 0, winreg.REG_SZ,
                              autostart_command().format(exe=exe_path))
        return True
    except (OSError, ImportError):
        return False


def _remove_run_key() -> None:
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.DeleteValue(key, RUN_KEY)
    except (OSError, ImportError, FileNotFoundError):
        pass


def _schtasks(arguments: list[str]) -> bool:
    from .winproc import run_hidden

    try:
        completed = run_hidden(["schtasks", *arguments], timeout=20)
    except OSError:
        return False
    return completed.returncode == 0


def autostart_task_args(exe_path: str, boot: bool) -> list[str]:
    """Аргументы задачи автозапуска: ONLOGON или ONSTART с правами, как в C#."""
    arguments = ["/Create", "/F", "/SC", "ONSTART" if boot else "ONLOGON", "/RL", "HIGHEST"]
    if boot:
        arguments += ["/DELAY", "0000:30"]
    arguments += ["/TN", TASK_NAME, "/TR", f'"{exe_path}" --minimized']
    return arguments


def watchdog_task_args(exe_path: str) -> list[str]:
    """Сторожевая задача: раз в 5 минут запускает программу с --ensure."""
    return ["/Create", "/F", "/SC", "MINUTE", "/MO", "5", "/RL", "HIGHEST",
            "/TN", WATCHDOG_TASK, "/TR", f'"{exe_path}" --ensure']


def task_exists(name: str = TASK_NAME) -> bool:
    return _schtasks(["/Query", "/TN", name])


def apply_autostart(enabled: bool, exe_path: str, boot: bool = False) -> bool:
    """Задача планировщика с правами; если не удалась — ключ Run без прав."""
    if enabled:
        if _schtasks(autostart_task_args(exe_path, boot)):
            _remove_run_key()
            return True
        return _write_run_key(exe_path)
    _schtasks(["/Delete", "/F", "/TN", TASK_NAME])
    _remove_run_key()
    return True


def apply_watchdog_task(enabled: bool, exe_path: str) -> bool:
    if enabled:
        return _schtasks(watchdog_task_args(exe_path))
    return _schtasks(["/Delete", "/F", "/TN", WATCHDOG_TASK])


def autostart_mode() -> str:
    if task_exists():
        return "task"
    return "run" if _run_key_exists() else "none"


def autostart_at_boot() -> bool:
    from .winproc import run_hidden

    try:
        completed = run_hidden(["schtasks", "/Query", "/TN", TASK_NAME, "/XML"], timeout=20)
    except OSError:
        return False
    if completed.returncode != 0:
        return False
    text = completed.stdout.decode("utf-8", errors="replace")
    return "<BootTrigger>" in text


def autostart_enabled() -> bool:
    return autostart_mode() != "none"


def set_autostart(enabled: bool, exe_path: str) -> bool:
    """Совместимость с CLI/GUI: без загрузочного триггера."""
    return apply_autostart(enabled, exe_path, boot=False)


class Ticker:
    """Один тик фонового поведения; вызывается из GUI/CLI раз в 15–30 секунд."""

    def __init__(
        self,
        config: Config,
        engine: ZapretEngine,
        journal: Journal,
        speed_probe: Callable[[], float] | None = None,
        process_probe: Callable[[], set[str]] | None = None,
        network_probe: Callable[[], str] | None = None,
        fingerprint_probe: Callable[[], str] | None = None,
        start_preset: Callable[[str], tuple[bool, str]] | None = None,
    ):
        self.config = config
        self.engine = engine
        self.journal = journal
        self.speed_probe = speed_probe or self._measure_speed
        self.process_probe = process_probe or process_names
        self.network_probe = network_probe or network_name
        self.fingerprint_probe = fingerprint_probe or (lambda: "")
        self.start_preset = start_preset or self._engine_start
        self._schedule_state: bool | None = None
        self._last_network = ""
        self._last_network_at = 0.0
        self._last_fingerprint = ""
        self._speed_testing = False
        self._anti_paused = False
        self._last_speed_at = 0.0

    def _measure_speed(self) -> float:
        from .checks import measure_speed

        result = measure_speed(self.config.speed_test_url, min(self.config.speed_test_bytes, 4_000_000), 10.0)
        return result.mbps

    def tick(self, now: dt.datetime | None = None) -> list[str]:
        moment = now or dt.datetime.now()
        actions: list[str] = []
        for step in (self._schedule, self._network, self._fingerprint, self._hour,
                     self._anti_cheat, self._speed_watch):
            try:
                actions.extend(step(moment))
            except Exception as error:  # noqa: BLE001 - тик не должен падать
                self.journal.warn(f"Тик {step.__name__}: {error}")
        return actions

    def _schedule(self, now: dt.datetime) -> list[str]:
        if not self.config.schedule_enabled:
            return []
        want = in_schedule_window(now.time(), self.config.schedule_on, self.config.schedule_off)
        if self.config.schedule_on2:
            want = want or in_schedule_window(now.time(), self.config.schedule_on2, self.config.schedule_off2)
        if self._schedule_state is not None and self._schedule_state == want:
            return []
        self._schedule_state = want
        if want:
            if self.engine.running:
                return []
            started, error = self.start_preset(self.config.preset)
            if started:
                self.journal.info(f"Расписание: включил обход ({self.config.schedule_on})")
                return ["schedule:on"]
            self.journal.warn(f"Расписание: не удалось включить ({error})")
            return []
        if self.engine.running:
            self.engine.stop()
            self.journal.info(f"Расписание: выключил обход ({self.config.schedule_off})")
            return ["schedule:off"]
        return []

    def _network(self, now: dt.datetime) -> list[str]:
        if not self.config.net_profiles_enabled:
            return []
        # Имя сети не меняется чаще раза в 30 с; без кэша каждый тик запускал netsh
        # (~100 мс) — лишняя нагрузка и задержка обновления окна.
        stamp = now.timestamp()
        if self._last_network_at and stamp - self._last_network_at < 30:
            return []
        self._last_network_at = stamp
        name = self.network_probe()
        if name == self._last_network:
            return []
        self._last_network = name
        preset = self.config.network_presets.get(name, "")
        if not preset or preset == self.config.preset:
            return []
        self.config.preset = preset
        self.journal.info(f"Профиль сети «{name}»: пресет {preset}")
        if self.engine.running:
            self.start_preset(preset)
        return [f"network:{name}"]

    def _fingerprint(self, now: dt.datetime) -> list[str]:
        """Пресет по отпечатку сети: OUI шлюза + подсеть + DNS + MTU (NetworkTick)."""
        if not self.config.net_profiles_enabled:
            return []
        value = self.fingerprint_probe()
        if not value or value == self._last_fingerprint:
            return []
        self._last_fingerprint = value
        preset = self.config.fingerprint_presets.get(value, "")
        if not preset or preset == self.config.preset:
            return []
        self.config.preset = preset
        self.journal.info(f"Сеть по отпечатку {value}: пресет {preset}")
        if self.engine.running:
            self.start_preset(preset)
        return [f"fingerprint:{value}"]

    def _hour(self, now: dt.datetime) -> list[str]:
        if not self.config.time_of_day_presets:
            return []
        preset = self.config.hour_presets.get(str(now.hour)) or self.config.hour_presets.get(f"{now.hour:02d}")
        if not preset or preset == self.config.preset:
            return []
        self.config.preset = preset
        self.journal.info(f"Пресет по времени ({now.hour}:00): {preset}")
        if self.engine.running:
            self.start_preset(preset)
        return ["hour"]

    def _anti_cheat(self, now: dt.datetime) -> list[str]:
        if not self.config.anti_cheat_pause:
            return []
        hits = anti_cheat_hits(self.config.anti_cheat_list, self.process_probe())
        if hits and self.engine.running and not self._anti_paused:
            self._anti_paused = True
            self.engine.stop()
            self.journal.warn("Античит (" + ", ".join(hits) + ") — обход приостановлен")
            return ["anticheat:pause"]
        if not hits and self._anti_paused:
            self._anti_paused = False
            self.engine.start(self.config.preset)
            self.journal.info("Античит закрыт — возвращаю обход")
            return ["anticheat:resume"]
        return []

    def _engine_start(self, preset: str) -> tuple[bool, str]:
        """Старт по умолчанию, если вызывающий не передал свой (UiState.start_preset)."""
        return self.engine.start(preset)

    def _speed_watch(self, now: dt.datetime) -> list[str]:
        if not self.config.speed_watch:
            return []
        interval = max(1, self.config.speed_watch_minutes) * 60
        stamp = now.timestamp()
        if self._last_speed_at and stamp - self._last_speed_at < interval:
            return []
        if self._speed_testing:
            return []
        self._last_speed_at = stamp
        self._speed_testing = True
        threading.Thread(target=self._speed_measure, daemon=True).start()
        return ["speed:start"]

    def _speed_measure(self) -> None:
        """Замер скорости в фоне: тик не должен ждать до 10 секунд (как Task в C#)."""
        try:
            mbps = float(self.speed_probe())
            self.config.last_speed_mbps = int(mbps)
            self.config.last_speed_at = time.time()
            history = getattr(self.config, "speed_history", None)
            if not isinstance(history, list):
                history = []
                self.config.speed_history = history
            history.insert(0, {"mbps": int(mbps), "ping": 0, "at": time.time()})
            del history[40:]
            if mbps <= 0:
                self.journal.warn("Сторож скорости: замер не удался")
                return
            if mbps < self.config.speed_watch_min_mbps and self.engine.running:
                self.journal.warn(
                    f"Сторож скорости: {mbps:.1f} Мбит/с < {self.config.speed_watch_min_mbps} — "
                    f"перезапускаю пресет")
                self.engine.stop()
                self.start_preset(self.config.preset)
                return
            self.journal.info(f"Сторож скорости: {mbps:.1f} Мбит/с — норма")
        except Exception as error:  # noqa: BLE001 - замер не должен ронять поток
            self.journal.warn(f"Сторож скорости: {error}")
        finally:
            self._speed_testing = False

def autostart_target() -> str:
    """Где сейчас автозапуск: ключ Run или задача планировщика."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run", 0,
                            winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, RUN_KEY)
            if value:
                return str(value)
    except OSError:
        pass
    completed = run_hidden(["schtasks", "/Query", "/TN", TASK_NAME, "/XML"], timeout=20)
    text = (getattr(completed, "stdout", b"") or b"")
    if isinstance(text, bytes):
        text = text.decode("cp866", "replace")
    match = re.search(r"<Command>(.*?)</Command>", text, re.IGNORECASE | re.DOTALL)
    return match.group(1).strip() if match else ""


def repair_autostart(exe_path: str) -> tuple[bool, str]:
    """Переписать автозапуск на текущий путь (после переноса папки)."""
    mode = autostart_mode()
    if mode == "none":
        return True, "автозапуск выключен"
    ok = apply_autostart(True, exe_path, autostart_at_boot() if mode == "task" else False)
    return ok, "автозапуск обновлён" if ok else "не удалось обновить автозапуск"
