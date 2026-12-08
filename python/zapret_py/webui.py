"""Web-интерфейс «Запрета» на pywebview: макет C#-версии, мост к Python-ядру."""
from __future__ import annotations

import webbrowser
from pathlib import Path

from . import __version__
from .checks import run_checks
from .config import ConfigStore
from .engine import ZapretEngine, is_admin
from .health import health_label, health_score
from .journal import Journal
from .presets import list_presets

HTML = Path(__file__).resolve().parent.parent / "webui" / "index.html"


class Api:
    def __init__(self, store: ConfigStore, config, journal: Journal, engine: ZapretEngine):
        self.store = store
        self.config = config
        self.journal = journal
        self.engine = engine
        self.window = None
        self._checks: list[dict] = []

    def state(self) -> dict:
        total = len(self.config.targets)
        ok = min(total, max(0, self.config.last_ok_count))
        score = health_score(ok, total, 0.0, 0, self.config.last_stability)
        return {
            "version": __version__,
            "running": self.engine.running,
            "preset": self.config.preset,
            "zapret_dir": self.config.zapret_dir,
            "ok": ok,
            "total": total,
            "mbps": self.config.last_speed_mbps,
            "ping": 0,
            "health": score,
            "health_label": health_label(score),
            "checks": self._checks,
            "profiles": self.config.network_presets,
            "incy_running": False,
            "tg_running": False,
            "log": "\n".join(f"{stamp} [{level}] {text}" for stamp, level, text in self.journal.snapshot(80)),
            "admin": is_admin(),
        }

    def toggle(self) -> dict:
        if self.engine.running:
            self.engine.stop()
            return {"running": False}
        if not is_admin():
            return {"error": "нужны права администратора"}
        started, error = self.engine.start(self.config.preset)
        if not started:
            return {"error": error}
        self.engine.wait_driver(8)
        self.store.save(self.config)
        return {"running": self.engine.running}

    def check(self) -> list[dict]:
        results = run_checks(self.config.targets, self.config.check_timeout, self.config.check_attempts, self.config.tls_mode)
        self._checks = [{"name": item.name, "ok": item.ok, "ms": item.ms, "cause": item.cause} for item in results]
        self.config.last_ok_count = sum(1 for item in results if item.ok)
        self.store.save(self.config)
        return self._checks

    def diagnose(self) -> str:
        from .cli import _recommend

        results = run_checks(self.config.targets, self.config.check_timeout, self.config.check_attempts, self.config.tls_mode)
        self._checks = [{"name": item.name, "ok": item.ok, "ms": item.ms, "cause": item.cause} for item in results]
        return _recommend(results, self.config.presets)

    def save(self, zapret_dir: str, preset: str) -> bool:
        self.config.zapret_dir = zapret_dir.strip()
        self.config.preset = preset.strip()
        self.config.presets = list_presets(self.config.zapret_dir)
        self.store.save(self.config)
        return True

    def incy(self) -> dict:
        from .incy import Incy

        client = Incy(self.config.incy_exe, self.config.incy_port)
        if client.running:
            client.stop()
        else:
            client.start()
        return {"running": client.running}

    def scenario(self, name: str) -> dict:
        match = {
            "work": "general.bat",
            "discord": "general (SIMPLE FAKE).bat",
            "youtube": "general (SIMPLE FAKE ALT).bat",
        }
        preset = match.get(name, "")
        if preset and (Path(self.config.zapret_dir) / preset).is_file():
            self.config.preset = preset
            self.store.save(self.config)
            if self.engine.running:
                self.engine.start(preset)
        return {"preset": self.config.preset}

    def hide(self) -> None:
        if self.window is not None:
            self.window.minimize()

    def minimize(self) -> None:
        if self.window is not None:
            self.window.minimize()

    def maximize(self) -> None:
        if self.window is not None:
            self.window.toggle_fullscreen()

    def close(self) -> None:
        if self.window is not None:
            self.window.destroy()


def main(config_path: str | None = None, zapret_dir: str | None = None) -> int:
    try:
        import webview
    except ImportError:
        print("pywebview не установлен: pip install pywebview")
        if HTML.exists():
            webbrowser.open(HTML.as_uri())
        return 2
    store = ConfigStore(config_path)
    config = store.load()
    if zapret_dir:
        config.zapret_dir = zapret_dir
    journal = Journal(store.path.parent / "zapret-py.log")
    engine = ZapretEngine(config, journal, store.path.parent)
    api = Api(store, config, journal, engine)
    window = webview.create_window(
        "Запрет",
        HTML.as_uri(),
        js_api=api,
        width=1400,
        height=925,
        frameless=True,
        background_color="#101317",
    )
    api.window = window
    webview.start()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
