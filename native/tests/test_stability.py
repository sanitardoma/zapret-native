import pytest

from zapret_py.config import Config
from zapret_py.health import ConfigHistory
from zapret_py.journal import Journal
from zapret_py.scanner import Scanner


def test_history_restore_keeps_snapshot(tmp_path):
    config_path = tmp_path / 'config.json'
    config_path.write_text('{\"lang\": \"ru\"}', encoding='utf-8')
    history = ConfigHistory(tmp_path)
    ConfigHistory._last_capture = 0
    history.capture(config_path)
    config_path.write_text('{\"lang\": \"en\"}', encoding='utf-8')
    ConfigHistory._last_capture = 0
    history.capture(config_path)
    entries = history.list()
    older = next(item for item in entries if '\"ru\"' in item.path.read_text(encoding='utf-8'))
    history.restore(older, config_path)
    assert older.path.exists(), 'снимок должен остаться после отката'
    assert '\"ru\"' in config_path.read_text(encoding='utf-8')


class StubEngine:
    installed = True
    running = False

    def __init__(self):
        self.stops = 0

    def start(self, preset):
        return False, 'нет прав'

    def stop(self):
        self.stops += 1


def test_scanner_does_not_stop_existing_bypass(tmp_path, monkeypatch):
    import zapret_py.scanner as scanner_module

    monkeypatch.setattr(scanner_module, 'is_admin', lambda: True)
    engine = StubEngine()
    config = Config()
    config.presets = ['a.bat']
    config.scan_runs = 1
    config.targets = []
    scanner = Scanner(engine, config, Journal())
    scanner.scan()
    assert engine.stops == 0, 'скан не должен останавливать чужой обход'