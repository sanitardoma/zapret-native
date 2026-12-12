"""Тесты устойчивости: фоновые задачи, кэш проверок, границы рендера/тика."""
from __future__ import annotations

import time
from pathlib import Path

from tests.test_webui import make_state
from zapret_py import webui


def wait_job(state, name: str, timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = state.job(name)
        if job and job.get("done"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"задача {name} не завершилась")


def test_job_progress_and_result(tmp_path: Path) -> None:
    state = make_state(tmp_path)

    def worker(report):
        report(percent=40, message="качаю")
        report(percent=100, message="готово")
        return {"ok": True, "message": "серверов: +1"}

    assert state.start_job("xray", "Импорт", worker) is True
    job = wait_job(state, "xray")
    assert job["ok"] is True and job["percent"] == 100
    assert "готово" in state.job_line("xray") or "+1" in state.job_line("xray")


def test_job_dedupe_and_failure(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    release = {"go": False}

    def slow(worker_report):
        deadline = time.monotonic() + 2
        while not release["go"] and time.monotonic() < deadline:
            time.sleep(0.01)
        return {"ok": False, "error": "нет сети"}

    assert state.start_job("check", "Проверка", slow) is True
    assert state.start_job("check", "Проверка", slow) is False  # уже идёт
    release["go"] = True
    job = wait_job(state, "check")
    assert job["ok"] is False and "нет сети" in job["error"]
    assert any("нет сети" in text for _st, _lv, text in state.journal_rows())


def test_install_update_is_background(tmp_path: Path, monkeypatch) -> None:
    from zapret_py import updateguard

    state = make_state(tmp_path)
    state.config.update_manifest_url = "https://example.com/manifest.json"
    calls: list[str] = []

    def fake_check(url, version):
        calls.append("check")
        return updateguard.UpdateInfo(latest="9.9.9", url="https://example.com/app.exe",
                                      sha256="")

    def fake_install(url, target, sha="", progress=None):
        calls.append("install")
        if progress:
            progress(50, 5, 10)
        return True, str(tmp_path / "apply-update.cmd")

    monkeypatch.setattr(updateguard, "check", fake_check)
    monkeypatch.setattr(updateguard, "install", fake_install)
    api = webui.Api(state)
    start = time.perf_counter()
    result = api.call("install_update")
    elapsed = time.perf_counter() - start
    assert result.get("render") is True
    assert elapsed < 0.5  # окно не ждёт скачивание
    job = wait_job(state, "update")
    assert job["ok"] is True
    assert calls == ["check", "install"]


def test_bg_cache_returns_default_then_value(tmp_path: Path) -> None:
    state = make_state(tmp_path)
    produced: list[bool] = []

    def producer():
        produced.append(True)
        return "готово"

    first = state._bg_cache("probe-x", 60.0, producer, "проверяется…")
    assert first == "проверяется…"
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and not state._cache.get("probe-x"):
        time.sleep(0.01)
    assert produced
    assert state._bg_cache("probe-x", 60.0, producer, "проверяется…") == "готово"


def test_render_error_boundary(tmp_path: Path, monkeypatch) -> None:
    state = make_state(tmp_path)
    state.screen = "home"

    def broken(_state):
        raise RuntimeError("битый экран")

    monkeypatch.setattr(webui.screens, "BUILDERS", {"home": broken})
    api = webui.Api(state)
    page = api.render()["html"]
    assert "Экран не отрисовался" in page
    assert api.render()["theme"] == state.theme


def test_tick_error_boundary(tmp_path: Path, monkeypatch) -> None:
    state = make_state(tmp_path)

    def broken():
        raise RuntimeError("тик упал")

    monkeypatch.setattr(state, "periodic", broken)
    api = webui.Api(state)
    snap = api.tick()
    assert "pillTitle" in snap.get("text", {})


def test_shutdown_stops_tun_and_xray(tmp_path: Path, monkeypatch) -> None:
    from zapret_py import tun

    state = make_state(tmp_path)
    stopped: list[str] = []
    monkeypatch.setattr(tun, "status", lambda root: {"enabled": True, "running": True})
    monkeypatch.setattr(tun, "stop", lambda root, journal=None: stopped.append("tun") or {"ok": True})
    monkeypatch.setattr(type(state.xray), "running", property(lambda self: True))
    monkeypatch.setattr(state.xray, "stop", lambda: stopped.append("xray"))
    state.shutdown(True)
    assert "tun" in stopped and "xray" in stopped


def test_asset_cache_reuses_text(tmp_path: Path) -> None:
    first = webui._asset("css/tokens.css")
    second = webui._asset("css/tokens.css")
    assert first is second


def test_clean_exit_resets_crash_loop(tmp_path: Path) -> None:
    from zapret_py import updateguard

    exe = tmp_path / "ZapretPython.exe"
    exe.write_bytes(b"x")
    assert updateguard.record_boot(str(exe)) is False
    assert updateguard.record_boot(str(exe)) is False
    updateguard.mark_clean_exit(str(exe))
    assert updateguard.record_boot(str(exe)) is False
    assert updateguard.record_boot(str(exe)) is False
    assert updateguard.record_boot(str(exe)) is True


def test_journal_counters_and_health_day(tmp_path: Path) -> None:
    """Счётчики журнала существуют: без них падали health-день и отчёт."""
    state = make_state(tmp_path)
    state.journal.warn("предупреждение")
    state.journal.error("ошибка")
    assert state.journal.counters() == (1, 1)
    state.journal.clear()
    assert state.journal.counters() == (0, 0)
    state.record_health_day()  # не должно бросать AttributeError


def test_support_report_creates_zip(tmp_path: Path) -> None:
    from zapret_py import support

    state = make_state(tmp_path)
    state.journal.info("тест отчёта")
    path, error = support.create(state)
    assert path, error
    archive = Path(path)
    assert archive.is_file() and archive.suffix == ".zip"


def test_diagnostics_renders_fast_with_cached_probes(tmp_path: Path, monkeypatch) -> None:
    """Тяжёлые проверки идут в фоне: рендер диагностики не ждёт PowerShell."""
    import time as time_module

    from zapret_py import netinfo

    def slow(*args, **kwargs):
        time_module.sleep(2.0)
        return "ок"

    monkeypatch.setattr(netinfo, "ipv6_verdict", slow)
    state = make_state(tmp_path)
    state.screen = "diagnostics"
    api = webui.Api(state)
    start = time_module.perf_counter()
    api.render()
    elapsed = time_module.perf_counter() - start
    assert elapsed < 1.2  # проверка (2 с) ещё идёт, а экран уже отрисован
