"""Тесты: разбор пресетов, конфиг, счёт и стабильность."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from zapret_py.config import Config, ConfigStore
from zapret_py.presets import list_presets, parse
from zapret_py.scanner import ScanResult, median_score, score_of, stability_of


def _zapret_dir() -> str:
    return os.environ.get("ZAPRET_DIR") or Config().zapret_dir


def test_parse_all_presets() -> None:
    directory = _zapret_dir()
    if not directory or not Path(directory, "service.bat").is_file():
        pytest.skip("zapret не установлен")
    presets = list_presets(directory)
    assert presets, "в папке zapret нет .bat"
    failures = []
    for preset in presets:
        command = parse(directory, preset)
        if not command.ok:
            failures.append(f"{preset}: {command.error}")
            continue
        assert command.exe.lower().endswith(("winws2.exe", "winws.exe"))
        assert "%" not in command.args, f"осталась переменная в {preset}: {command.args}"
        assert "--wf" in command.args or "--dpi" in command.args or "--filter" in command.args
    assert not failures, "не разобраны пресеты:\n" + "\n".join(failures)


def test_parse_missing_preset(tmp_path: Path) -> None:
    command = parse(tmp_path, "none.bat")
    assert not command.ok
    assert "не найден" in command.error


def test_config_roundtrip(tmp_path: Path) -> None:
    store = ConfigStore(tmp_path / "config.json")
    config = Config(zapret_dir=str(tmp_path))
    config.preset = "general.bat"
    config.scan_runs = 3
    config.last_ok_count = 7
    store.save(config)
    store.save(config)
    loaded = store.load()
    assert loaded.zapret_dir == str(tmp_path)
    assert loaded.preset == "general.bat"
    assert loaded.scan_runs == 3
    assert loaded.last_ok_count == 7
    assert store.path.with_suffix(".json.bak").exists()


def test_config_invalid_json(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text("{ broken", encoding="utf-8")
    loaded = ConfigStore(path).load()
    # Как в C#: по умолчанию пресет не выбран, его подставляет скан папки zapret.
    assert loaded.preset == ""
    assert loaded.check_timeout == 6
    assert loaded.discord_udp is True


def test_scan_runs_clamped() -> None:
    assert Config(scan_runs=0).scan_runs == 1
    assert Config(scan_runs=9).scan_runs == 3


def test_score_formula() -> None:
    perfect = ScanResult(preset="a", ok=12, total=12, ping=100, mbps=250)
    assert score_of(perfect) > 124_000
    broken = ScanResult(preset="b", ok=0, total=12)
    assert score_of(broken) == 0


def test_stability_math() -> None:
    assert stability_of([10, 10, 10]) == 1.0
    assert stability_of([10, 2]) < 0.9
    assert median_score([3, 9, 5]) == 5
    mixed = ScanResult(preset="c", ok=6, total=12, ping=300, mbps=50)
    assert 0 < score_of(mixed) < score_of(ScanResult(preset="d", ok=12, total=12, ping=300, mbps=50))
