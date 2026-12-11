"""Тесты Python-паритета, часть 3: отчёт, история здоровья, лучший пресет."""
from __future__ import annotations

from zapret_py import support, webui


def test_redact_config_hides_secrets() -> None:
    text = '{"TgPassword": "p", "ProxyBackup": "b", "Preset": "general.bat"}'
    redacted = support.redact_config(text)
    assert "***" in redacted
    assert "general.bat" in redacted
    assert '"p"' not in redacted


def test_redact_config_bad_json() -> None:
    assert support.redact_config("not json") == "{}"


def test_health_days_summary_empty() -> None:
    state = webui._demo_state("home")
    state.config.health_days = []
    assert state.health_days_summary() == "ещё нет данных"


def test_health_days_summary_rows() -> None:
    state = webui._demo_state("home")
    state.config.health_days = [
        {"date": "2026-12-11", "ok": 3, "total": 4, "speed": 28},
        {"date": "2026-12-10", "ok": 4, "total": 4, "speed": 0},
    ]
    summary = state.health_days_summary()
    assert "11.12: 3/4 · 28 Мбит/с" in summary
    assert "10.12: 4/4" in summary
