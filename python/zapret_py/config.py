"""Конфигурация ZapretPy: чтение, запись, автоопределение папки zapret."""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

UPDATE_MANIFEST_URL = "https://raw.githubusercontent.com/sanitardoma/zapret-native/main/update-manifest-python.json"
CURRENT_CONFIG_VERSION = 5
#: Поля config.json, которые не должны лежать на диске открытым текстом.
SECRET_FIELDS = (
    "servers", "xray_link_input", "xray_subscription_url", "tg_link",
    "vpn_args", "lan_password", "lan_password_enc", "proxy_backup",
)
SECRET_ENTROPY = "ZapretPy.config"


def seal_config_secrets(data: dict) -> dict:
    """Упаковать секретные поля в DPAPI-блок ``secret_box`` (если DPAPI доступен)."""
    from . import dpapi

    result = dict(data)
    values: dict[str, Any] = {}
    for key in SECRET_FIELDS:
        if key in result:
            value = result.pop(key)
            if value not in (None, "", [], {}):
                values[key] = value
    if not values:
        return result
    try:
        raw = json.dumps(values, ensure_ascii=False)
    except (TypeError, ValueError):
        return dict(data)
    encrypted = dpapi.protect(raw, entropy=SECRET_ENTROPY)
    if not encrypted:
        # DPAPI недоступен: лучше открытый конфиг, чем потерянные ссылки.
        result.update(values)
        return result
    result["secret_box"] = {"v": 1, "alg": "dpapi", "data": encrypted}
    return result


def open_config_secrets(data: dict) -> tuple[dict, str]:
    """Распаковать ``secret_box``; вернуть (данные, ошибка расшифровки)."""
    result = dict(data)
    box = result.pop("secret_box", None)
    if box is None:
        return result, ""
    if not isinstance(box, dict) or not box.get("data"):
        return result, "повреждён блок секретов secret_box"
    from . import dpapi

    raw = dpapi.unprotect(str(box.get("data") or ""), entropy=SECRET_ENTROPY)
    if not raw:
        return result, "не удалось расшифровать секреты (DPAPI)"
    try:
        values = json.loads(raw)
    except ValueError:
        return result, "повреждены расшифрованные секреты"
    if not isinstance(values, dict):
        return result, "повреждены расшифрованные секреты"
    for key, value in values.items():
        if key in SECRET_FIELDS:
            result[key] = value
    return result, ""

DEFAULT_TARGETS = [
    {"name": "YouTube", "url": "https://www.youtube.com/generate_204", "kind": "http"},
    {"name": "Discord", "url": "https://discord.com/api/v9/gateway", "kind": "http"},
    {"name": "Google", "url": "https://www.google.com/generate_204", "kind": "http"},
    {"name": "Telegram", "url": "https://web.telegram.org/", "kind": "http"},
]


def _as_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def default_config_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "ZapretPy" / "config.json"


def _candidate_zapret_dirs() -> list[Path]:
    roots = [Path("C:/"), Path("D:/"), Path.home(), Path.home() / "Downloads"]
    found: list[Path] = []
    for root in roots:
        try:
            if not root.exists():
                continue
            for entry in root.iterdir():
                name = entry.name.lower()
                if entry.is_dir() and name.startswith("zapret") and (entry / "service.bat").exists():
                    found.append(entry)
        except OSError:
            continue
    return found


def _version_key(path: Path) -> tuple:
    """Ключ сортировки: сначала версия из имени (2.0.0 > 1.10.4), потом имя."""
    import re

    match = re.search(r"(\d+(?:\.\d+)+)", path.name)
    version = tuple(int(part) for part in match.group(1).split(".")) if match else (0,)
    return version, path.name.lower()


def autodetect_zapret_dir() -> str:
    candidates = [
        item
        for item in _candidate_zapret_dirs()
        if (item / "bin" / "winws2.exe").is_file() or (item / "bin" / "winws.exe").is_file()
    ]
    if not candidates:
        return ""
    candidates.sort(key=_version_key, reverse=True)
    return str(candidates[0])


@dataclass
class Config:
    zapret_dir: str = ""
    preset: str = ""
    presets: list[str] = field(default_factory=list)
    auto_scan: bool = True
    scan_runs: int = 2
    scan_candidates: int = 0
    check_timeout: int = 6
    check_attempts: int = 2
    tls_mode: str = "12"
    speed_test_url: str = "https://speed.cloudflare.com/__down?bytes=8000000"
    speed_test_bytes: int = 8_000_000
    targets: list[dict[str, Any]] = field(default_factory=lambda: [dict(item) for item in DEFAULT_TARGETS])
    tg_exe: str = ""
    tg_port: int = 1443
    tg_link: str = ""
    tg_auto_start: bool = False
    tg_watchdog: bool = False
    lan_enabled: bool = False
    lan_port: int = 10809
    lan_user: str = "zapret"
    lan_password_enc: str = ""
    lan_allow_lan: bool = False
    last_ok_count: int = 0
    last_stability: float = 0.0
    lang: str = "ru"
    config_version: int = CURRENT_CONFIG_VERSION
    mode: str = "dpi"
    scenario: str = "auto"
    theme: str = "dark"
    mtu: int = 0
    window_width: int = 1180
    window_height: int = 780
    speed_history: list[dict[str, Any]] = field(default_factory=list)
    scan_history: list[dict[str, Any]] = field(default_factory=list)
    # Результаты подборов по отпечатку сети: fingerprint → preset → статистика/тренд.
    scan_stats: dict[str, Any] = field(default_factory=dict)
    health_days: list[dict[str, Any]] = field(default_factory=list)
    best_presets: dict[str, str] = field(default_factory=dict)
    restart_discord_on_switch: bool = True
    rollback_on_worse: bool = True
    previous_preset: str = ""
    autostart: bool = False
    auto_restart: bool = False
    zapret_latest_version: str = ""
    last_scan_at: float = 0.0
    scan_budget_seconds: int = 600
    check_zapret_updates: bool = True
    profiles: dict[str, bool] = field(default_factory=dict)
    servers: list[dict[str, Any]] = field(default_factory=list)
    tg_enabled: bool = False
    tg_args: str = ""
    lan_password: str = ""
    quic: bool = False
    discord_udp: bool = True
    ru_direct: bool = True
    start_minimized: bool = False
    start_bypass: bool = False
    stop_on_exit: bool = True
    kill_switch: bool = False
    autopilot: bool = True
    autopilot_threshold: int = 35
    autopilot_minutes: int = 10
    autopilot_cooldown_minutes: int = 30
    browser_vpn_mode: str = "off"
    browser_vpn_backup: str = ""
    browser_vpn_port: int = 0
    browser_voice: bool = False
    watchdog: bool = True
    watchdog_restarts: int = 3
    system_proxy: bool = False
    proxy_backup: str = ""
    direct_winws: bool = False
    extra_args: str = ""
    schedule_enabled: bool = False
    schedule_on: str = "08:00"
    schedule_off: str = "23:30"
    schedule_on2: str = ""
    schedule_off2: str = ""
    hotkeys: bool = True
    hotkey_bypass: str = "Z"
    hotkey_vpn: str = "V"
    hotkey_discord: str = "D"
    net_profiles_enabled: bool = True
    network_presets: dict[str, str] = field(default_factory=dict)
    fingerprint_presets: dict[str, str] = field(default_factory=dict)
    hour_presets: dict[str, str] = field(default_factory=dict)
    time_of_day_presets: bool = False
    speed_watch: bool = True
    speed_watch_minutes: int = 10
    speed_watch_min_mbps: int = 5
    last_speed_mbps: int = 0
    last_speed_at: float = 0.0
    anti_cheat_pause: bool = False
    anti_cheat_list: str = ""
    autostart_boot: bool = False
    update_manifest_url: str = "https://raw.githubusercontent.com/sanitardoma/zapret-native/main/update-manifest-python.json"
    update_checked_at: float = 0.0
    check_app_updates: bool = True
    vpn_provider: str = "auto"
    vpn_host: str = "127.0.0.1"
    vpn_port: int = 0
    vpn_kind: str = "socks5"
    vpn_exe: str = ""
    vpn_args: str = ""
    incy_exe: str = ""
    incy_port: int = 10808
    xray_exe: str = ""
    xray_port: int = 10818
    xray_link_input: str = ""
    xray_server: str = ""
    xray_auto_start: bool = False
    # Здоровье серверов и автопереключение.
    xray_health: dict[str, Any] = field(default_factory=dict)
    xray_health_checked_at: float = 0.0
    xray_health_watch: bool = True
    xray_health_interval_minutes: int = 5
    xray_auto_failover: bool = True
    # Автообновление Xray-подписки.
    xray_subscription_url: str = ""
    xray_subscription_updated_at: float = 0.0
    xray_subscription_tried_at: float = 0.0
    xray_auto_update_subscriptions: bool = True
    xray_subscription_interval_hours: int = 24
    blocked_list_enabled: bool = True
    refilter_auto_update: bool = True
    refilter_update_interval_hours: int = 24
    tun_engine: str = ""
    tun_dns: str = "8.8.8.8"
    tun_bypass_subnets: list[str] = field(default_factory=list)
    quic_discord: bool = False
    wizard_done: bool = False
    tray: bool = True
    ipv6_disabled_adapter: str = ""

    def __post_init__(self) -> None:
        self.scan_runs = _as_int(self.scan_runs, 2)
        self.scan_candidates = _as_int(self.scan_candidates, 0)
        self.check_timeout = _as_int(self.check_timeout, 8)
        self.check_attempts = _as_int(self.check_attempts, 2)
        self.tg_port = _as_int(self.tg_port, 1443)
        self.lan_port = _as_int(self.lan_port, 10809)
        self.speed_test_bytes = _as_int(self.speed_test_bytes, 8_000_000)
        self.watchdog_restarts = _as_int(self.watchdog_restarts, 0)
        self.schedule_enabled = bool(self.schedule_enabled)
        self.speed_watch_minutes = _as_int(self.speed_watch_minutes, 30)
        self.speed_watch_min_mbps = _as_int(self.speed_watch_min_mbps, 20)
        self.last_speed_mbps = _as_int(self.last_speed_mbps, 0)
        self.config_version = _as_int(self.config_version, CURRENT_CONFIG_VERSION)
        self.incy_port = _as_int(self.incy_port, 10808)
        if str(self.vpn_provider).lower() not in {"auto", "xray", "incy", "custom"}:
            self.vpn_provider = "auto"
        if str(self.vpn_kind).lower() not in {"socks5", "http"}:
            self.vpn_kind = "socks5"
        self.vpn_host = str(self.vpn_host or "127.0.0.1").strip() or "127.0.0.1"
        if self.vpn_host not in {"127.0.0.1", "::1", "localhost"}:
            # Наружу не ходим: локальный прокси должен быть только на этом ПК.
            self.vpn_host = "127.0.0.1"
        self.vpn_port = max(0, min(65535, _as_int(self.vpn_port, 0)))
        if not self.zapret_dir:
            self.zapret_dir = autodetect_zapret_dir()
        self.scan_runs = max(self.scan_runs, 1)
        self.scan_runs = min(self.scan_runs, 3)
        if self.tls_mode not in {"12", "13", "auto"}:
            self.tls_mode = "12"
        if not self.targets:
            self.targets = [dict(item) for item in DEFAULT_TARGETS]

    def targets_count(self) -> int:
        return len(self.targets)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ConfigStore:
    """Хранилище конфига с атомарной записью и резервной копией."""

    def __init__(self, path: Path | str | None = None):
        if path is None:
            from .portable import config_path

            path = config_path()
        self.path = Path(path)
        self._lock = threading.Lock()
        self._main_unreadable = False
        self.last_secret_error = ""
        self.migrations: list[str] = []

    @staticmethod
    def _read_json_result(path: Path, attempts: int = 6) -> tuple[dict | None, str]:
        """(данные, статус): ok | missing | invalid | unreadable.

        Важно различать «файла нет/он повреждён» и «файл занят или нет прав»:
        во втором случае молча возвращать Config() нельзя — следующее
        автосохранение затрёт актуальные настройки.
        """
        for attempt in range(attempts):
            try:
                text = path.read_text(encoding="utf-8")
            except FileNotFoundError:
                return None, "missing"
            except OSError:
                if attempt + 1 < attempts:
                    time.sleep(0.02 * (attempt + 1))
                continue
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                if attempt + 1 < attempts:
                    time.sleep(0.02 * (attempt + 1))
                    continue
                return None, "invalid"
            if isinstance(data, dict):
                return data, "ok"
            if attempt + 1 < attempts:
                time.sleep(0.02 * (attempt + 1))
                continue
            return None, "invalid"
        return None, "unreadable"

    @staticmethod
    def _read_json(path: Path, attempts: int = 6) -> dict | None:
        """Совместимая обёртка: только данные, без статуса."""
        data, _status = ConfigStore._read_json_result(path, attempts)
        return data

    def _config_from(self, data: dict) -> Config:
        data, secret_error = open_config_secrets(data)
        self.last_secret_error = secret_error
        known = {field_name for field_name in Config.__dataclass_fields__}
        filtered = {key: value for key, value in data.items() if key in known}
        try:
            config = Config(**filtered)
        except (TypeError, ValueError):
            return Config()
        # Старые конфиги хранят пустой URL: подставляем манифест Python-сборки.
        if not config.update_manifest_url:
            config.update_manifest_url = UPDATE_MANIFEST_URL
        return config

    def load(self) -> Config:
        self.migrations = []
        data, status = self._read_json_result(self.path)
        if data is not None:
            self._main_unreadable = False
            raw_version = data.get("config_version", 1)
            config = self._config_from(data)
            self.migrations.extend(migrate_config(config, raw_version))
            return config
        # Резервная копия: пишется перед каждой заменой конфига.
        backup, _backup_status = self._read_json_result(
            self.path.with_suffix(".json.bak"), attempts=2)
        self._main_unreadable = status == "unreadable"
        if backup is not None:
            raw_version = backup.get("config_version", 1)
            config = self._config_from(backup)
            self.migrations.extend(migrate_config(config, raw_version))
            return config
        return Config()

    def save(self, config: Config) -> None:
        with self._lock:
            self._save_locked(config)

    def _save_locked(self, config: Config) -> None:
        if self._main_unreadable:
            raise OSError(
                "config.json не читается (занят/недоступен) — сохранение отложено, "
                "чтобы не потерять настройки"
            )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            try:
                raw = self.path.read_bytes()
                # В .bak ротируем только валидный основной конфиг. Иначе после
                # восстановления из резервной копии первый же save() затирал
                # единственную хорошую копию битым main.
                valid = isinstance(json.loads(raw.decode("utf-8")), dict)
            except (OSError, UnicodeDecodeError, ValueError):
                valid = False
            if valid:
                try:
                    self.path.with_suffix(".json.bak").write_bytes(raw)
                except OSError:
                    pass
        temporary = self.path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
        # Сбрасываем на диск до замены: иначе читатель может увидеть пустой файл.
        payload = seal_config_secrets(config.to_dict())
        with open(temporary, "w", encoding="utf-8", newline="") as stream:
            stream.write(json.dumps(payload, ensure_ascii=False, indent=2))
            stream.flush()
            try:
                os.fsync(stream.fileno())
            except OSError:
                pass
        for attempt in range(6):
            try:
                os.replace(temporary, self.path)
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.05 * (attempt + 1))


CSHARP_FIELDS = {
    "ZapretDir": "zapret_dir",
    "Preset": "preset",
    "Presets": "presets",
    "Targets": "targets",
    "AutoScan": "auto_scan",
    "ScanCandidates": "scan_candidates",
    "ScanRuns": "scan_runs",
    "CheckTimeoutSeconds": "check_timeout",
    "CheckAttempts": "check_attempts",
    "TlsMode": "tls_mode",
    "SpeedTestUrl": "speed_test_url",
    "SpeedTestBytes": "speed_test_bytes",
    "Quic": "quic",
    "DiscordUdp": "discord_udp",
    "RuDirect": "ru_direct",
    "Autostart": "autostart",
    "StartMinimized": "start_minimized",
    "StartBypass": "start_bypass",
    "StopOnExit": "stop_on_exit",
    "KillSwitch": "kill_switch",
    "BrowserVpnMode": "browser_vpn_mode",
    "BrowserVpnBackup": "browser_vpn_backup",
    "BrowserVoice": "browser_voice",
    "Watchdog": "watchdog",
    "WatchdogRestarts": "watchdog_restarts",
    "SystemProxy": "system_proxy",
    "ProxyBackup": "proxy_backup",
    "DirectWinws": "direct_winws",
    "ExtraArgs": "extra_args",
    "ScheduleEnabled": "schedule_enabled",
    "ScheduleOn": "schedule_on",
    "ScheduleOff": "schedule_off",
    "ScheduleOn2": "schedule_on2",
    "ScheduleOff2": "schedule_off2",
    "Hotkeys": "hotkeys",
    "HotkeyBypass": "hotkey_bypass",
    "HotkeyVpn": "hotkey_vpn",
    "HotkeyDiscord": "hotkey_discord",
    "NetProfilesEnabled": "net_profiles_enabled",
    "NetworkPresets": "network_presets",
    "FingerprintPresets": "fingerprint_presets",
    "HourPresets": "hour_presets",
    "TimeOfDayPresets": "time_of_day_presets",
    "SpeedWatch": "speed_watch",
    "SpeedWatchMinutes": "speed_watch_minutes",
    "SpeedWatchMinMbps": "speed_watch_min_mbps",
    "LastSpeedMbps": "last_speed_mbps",
    "AntiCheatPause": "anti_cheat_pause",
    "AntiCheatList": "anti_cheat_list",
    "AutostartBoot": "autostart_boot",
    "UpdateManifestUrl": "update_manifest_url",
    "LanProxyEnabled": "lan_enabled",
    "LanProxyPort": "lan_port",
    "LanProxyUser": "lan_user",
    "LanProxyPasswordEnc": "lan_password_enc",
    "LanProxyAllowLan": "lan_allow_lan",
    "ConfigVersion": "config_version",
    "LastOkCount": "last_ok_count",
    "LastStability": "last_stability",
    "Mode": "mode",
    "Scenario": "scenario",
    "Theme": "theme",
    "Mtu": "mtu",
    "WindowWidth": "window_width",
    "WindowHeight": "window_height",
    "SpeedHistory": "speed_history",
    "ScanHistory": "scan_history",
    "HealthDays": "health_days",
    "BestPresets": "best_presets",
    "RestartDiscordOnSwitch": "restart_discord_on_switch",
    "RollbackOnWorse": "rollback_on_worse",
    "PreviousPreset": "previous_preset",
    "AutoRestart": "auto_restart",
    "CheckZapretUpdates": "check_zapret_updates",
    "Profiles": "profiles",
    "Servers": "servers",
    "TgArgs": "tg_args",
    "TgEnabled": "tg_enabled",
    "LanProxyPassword": "lan_password",
    "LastScanAt": "last_scan_at",
    "ScanBudgetSeconds": "scan_budget_seconds",
    "WizardDone": "wizard_done",
    "Lang": "lang",
    "QuicDiscord": "quic_discord",
}


def config_from_csharp(data: dict) -> Config:
    """Импорт config.json от C#-версии 3.13.x с мягким приведением типов."""
    if not isinstance(data, dict):
        return Config()
    values: dict = {}
    for source, target in CSHARP_FIELDS.items():
        if not target or source not in data or data[source] in (None, ""):
            continue
        value = data[source]
        if source == "Targets" and isinstance(value, list):
            converted = []
            for item in value:
                if isinstance(item, dict):
                    converted.append({
                        "name": item.get("Name", "цель"),
                        "url": item.get("Url", ""),
                        "kind": item.get("Kind", "http").lower(),
                    })
            if converted:
                values["targets"] = converted
            continue
        values[target] = value
    try:
        return Config(**values)
    except (TypeError, ValueError):
        return Config()


def migrate_config(config: Config, from_version: int | str | None = None) -> list[str]:
    """Последовательно мигрировать старый конфиг до CURRENT_CONFIG_VERSION.

    Возвращает список выполненных шагов (пусто — конфиг уже актуальный).
    Миграции идемпотентны: безопасны при повторном вызове и после backup-load.
    """
    steps: list[str] = []
    try:
        version = int(from_version if from_version is not None else config.config_version)
    except (TypeError, ValueError):
        version = 1
    version = max(version, 1)
    version = min(version, CURRENT_CONFIG_VERSION)

    if version < 2:
        for name in ("best_presets", "fingerprint_presets", "hour_presets",
                     "network_presets"):
            if not isinstance(getattr(config, name, None), dict):
                setattr(config, name, {})
        if not isinstance(getattr(config, "scan_history", None), list):
            config.scan_history = []
        steps.append("1→2: словари сетевых профилей и история подборов")
        version = 2
    if version < 3:
        targets = getattr(config, "targets", None)
        if not isinstance(targets, list):
            targets = [dict(item) for item in DEFAULT_TARGETS]
            config.targets = targets
        cleaned = []
        for item in targets:
            if isinstance(item, dict) and str(item.get("url") or "").strip():
                cleaned.append({
                    "name": str(item.get("name") or "цель"),
                    "url": str(item.get("url") or ""),
                    "kind": str(item.get("kind") or "http").lower(),
                })
        if cleaned:
            config.targets = cleaned
        if not isinstance(getattr(config, "presets", None), list):
            config.presets = []
        steps.append("2→3: проверка целей и списка пресетов")
        version = 3
    if version < 4:
        if not isinstance(getattr(config, "servers", None), list):
            config.servers = []
        config.servers = [item for item in config.servers if isinstance(item, dict)]
        if str(getattr(config, "vpn_provider", "auto")).lower() not in {
            "auto", "xray", "incy", "custom"
        }:
            config.vpn_provider = "auto"
        steps.append("3→4: универсальный VPN и список Xray-серверов")
        version = 4
    if version < 5:
        for name in ("scan_stats", "xray_health"):
            if not isinstance(getattr(config, name, None), dict):
                setattr(config, name, {})
        for name, default, low, high in (
            ("xray_health_interval_minutes", 5, 1, 1440),
            ("xray_subscription_interval_hours", 24, 1, 168),
            ("refilter_update_interval_hours", 24, 1, 168),
        ):
            try:
                value = int(getattr(config, name, default) or default)
            except (TypeError, ValueError):
                value = default
            setattr(config, name, max(low, min(high, value)))
        steps.append("4→5: здоровье Xray, история сканов по сети, расписание Re:filter/подписки")
        version = 5
    config.config_version = CURRENT_CONFIG_VERSION
    return steps


def normalize(config: Config) -> bool:
    """Привести конфиг к допустимым значениям (как C# ConfigStore.Normalize)."""
    changed = False

    def clamp(name: str, low: int, high: int, default: int | None = None) -> None:
        nonlocal changed
        try:
            value = int(getattr(config, name))
        except (TypeError, ValueError):
            value = default if default is not None else low
        if value < low:
            value = low
        elif value > high:
            value = high
        if value != getattr(config, name):
            setattr(config, name, value)
            changed = True

    clamp("check_timeout", 1, 60, 6)
    clamp("scan_runs", 1, 5, 2)
    clamp("watchdog_restarts", 0, 10, 3)
    clamp("autopilot_threshold", 0, 100, 35)
    clamp("autopilot_minutes", 1, 1440, 10)
    clamp("autopilot_cooldown_minutes", 1, 1440, 30)
    clamp("speed_watch_minutes", 1, 1440, 10)
    clamp("window_width", 1000, 4000, 1180)
    clamp("window_height", 660, 3000, 780)
    clamp("xray_health_interval_minutes", 1, 1440, 5)
    clamp("xray_subscription_interval_hours", 1, 168, 24)
    clamp("refilter_update_interval_hours", 1, 168, 24)

    # scan_candidates = 0 значит «все кандидаты» — допустимо; иначе 1..64.
    try:
        candidates = int(config.scan_candidates or 0)
    except (TypeError, ValueError):
        candidates = 0
        config.scan_candidates = 0
        changed = True
    if candidates != 0 and not 1 <= candidates <= 64:
        config.scan_candidates = 64 if candidates > 64 else 1
        changed = True

    # Mtu = 0 значит «авто» — это допустимо; иначе 576..1500.
    try:
        mtu = int(config.mtu or 0)
    except (TypeError, ValueError):
        mtu = 0
    if mtu != 0 and (mtu < 576 or mtu > 1500):
        config.mtu = 576 if mtu < 576 else 1500
        changed = True
    elif config.mtu != mtu:
        config.mtu = mtu
        changed = True
    # Порт вне диапазона — не «обрезаем», а возвращаем стандартный (как в C#).
    port = int(config.incy_port or 0)
    if port < 1 or port > 65535:
        config.incy_port = 10808
        changed = True

    if config.theme not in ("dark", "light"):
        config.theme = "dark"
        changed = True
    if config.lang not in ("ru", "en"):
        config.lang = "ru"
        changed = True
    if config.scenario not in ("auto", "games", "stream", "max", "browser"):
        config.scenario = "auto"
        changed = True
    if config.browser_vpn_mode not in ("off", "selected", "all"):
        config.browser_vpn_mode = "off"
        changed = True
    if not isinstance(getattr(config, "scan_stats", None), dict):
        config.scan_stats = {}
        changed = True
    if not isinstance(getattr(config, "xray_health", None), dict):
        config.xray_health = {}
        changed = True
    try:
        budget = int(config.scan_budget_seconds)
    except (TypeError, ValueError):
        budget = 600
    if budget < 60:
        budget = 600
    if budget != config.scan_budget_seconds:
        config.scan_budget_seconds = budget
        changed = True
    preset = str(config.preset or "")
    if "\\" in preset or "/" in preset or ".." in preset:
        config.preset = ""
        changed = True
    steps = migrate_config(config)
    if steps:
        changed = True
    return changed
