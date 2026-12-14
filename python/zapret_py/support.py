"""ZIP-отчёт для поддержки: диагностика, конфиг без секретов, журнал (как C# SupportBundle)."""
from __future__ import annotations

import json
import time
import zipfile
from pathlib import Path

SECRET_MARKERS = (
    "password", "token", "secret", "backup", "servers", "xray_link_input",
    "xray_subscription_url", "tg_link", "vpn_args", "tg_args",
)


def redact_config(text: str) -> str:
    try:
        data = json.loads(text)
    except ValueError:
        return "{}"
    if not isinstance(data, dict):
        return "{}"
    for key in list(data):
        if any(marker in key.lower() for marker in SECRET_MARKERS):
            data[key] = "***"
    return json.dumps(data, ensure_ascii=False, indent=2)


def _diagnostics(state) -> str:
    config = state.config
    lines = [
        "Запрет " + str(__import__("zapret_py").__version__),
        "Время: " + time.strftime("%Y-%m-%d %H:%M:%S"),
        "Права администратора: " + ("есть" if state.elevated else "нет"),
        "Режим: " + str(config.mode) + " · сценарий: " + str(config.scenario),
        "Zapret: " + str(config.zapret_dir) + " · пресет: " + str(config.preset),
        "Драйвер WinDivert: " + str(state.driver_state),
        "Обход: " + ("запущен" if state.engine_running else "остановлен"),
        "VPN: " + ("запущен" if state.incy.running else "остановлен"),
        "Браузерный VPN: " + str(getattr(config, "browser_vpn_mode", "off")),
        "Ошибок в журнале: " + str(state.journal.errors) +
        ", предупреждений: " + str(state.journal.warnings),
    ]
    return "\n".join(lines) + "\n"


def create(state) -> tuple[str, str]:
    """Собрать ZIP; вернуть (путь, ошибка)."""
    data_dir = Path(state.data_dir)
    reports = data_dir / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    path = reports / ("report-" + time.strftime("%Y%m%d-%H%M%S") + ".zip")
    try:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("diagnostics.txt", _diagnostics(state))
            config_path = Path(state.store.path)
            if config_path.exists():
                archive.writestr("config.json",
                                 redact_config(config_path.read_text(encoding="utf-8", errors="replace")))
            journal_path = getattr(state.journal, "path", None)
            if journal_path and Path(journal_path).exists():
                archive.write(journal_path, "journal.log")
            for name in ("winws.log", "tg-ws-proxy.log", "crash.log"):
                source = data_dir / name
                if source.exists():
                    archive.write(source, name)
    except OSError as error:
        return "", str(error)
    return str(path), ""
