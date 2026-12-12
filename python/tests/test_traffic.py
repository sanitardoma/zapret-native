"""Тесты скоростей по путям: VPN, zapret и оценка «напрямую».

Сеть не нужна: подменяем сэмплер (``Rates(sampler=...)``), а системные
вызовы — точечно через ``monkeypatch``.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from zapret_py import traffic


class Clock:
    """Управляемые монотонные часы: тест сам двигает время."""

    def __init__(self, start: float = 1000.0) -> None:
        self.value = start

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


class Frames:
    """Сэмплер по кадрам: последний кадр повторяется, вызовы считаются."""

    def __init__(self, frames) -> None:
        self.frames = list(frames)
        self.calls = 0

    def __call__(self) -> dict:
        self.calls += 1
        return self.frames[min(self.calls - 1, len(self.frames) - 1)]


def frame(*, vpn=None, reason: str = "", zapret=None, net=None) -> dict:
    """Кадр счётчиков: vpn/zapret — None значит «недоступно/не измеряется»."""
    return {
        "vpn": vpn,
        "vpn_reason": reason,
        "zapret": zapret,
        "net": {"in": 0, "out": 0} if net is None else net,
    }


def two_updates(sampler, clock: Clock, seconds: float = 1.0) -> dict:
    """Первый (нулевой) вызов, затем второй через ``seconds``."""
    rates = traffic.Rates(clock=clock, sampler=sampler)
    rates.update()
    clock.advance(seconds)
    return rates.update()


@pytest.mark.parametrize(("value", "expected"), [
    (0, "0 B/s"),
    (None, "0 B/s"),
    ("нет", "0 B/s"),
    (-5, "0 B/s"),
    (float("nan"), "0 B/s"),
    (1023, "1023 B/s"),
    (1024, "1.0 KB/s"),
    (1536, "1.5 KB/s"),
    (20275.2, "19.8 KB/s"),
    (1024 ** 2, "1.0 MB/s"),
    (1024 ** 3, "1.0 GB/s"),
])
def test_format_rate(value, expected: str) -> None:
    assert traffic.format_rate(value) == expected


def test_process_names_accept_single_string() -> None:
    assert traffic._normalize_names("Winws2.EXE") == ("winws2.exe",)
    assert traffic._normalize_names(("WINWS.EXE", "winws2.exe")) == (
        "winws.exe", "winws2.exe")


def test_first_update_is_zero() -> None:
    rates = traffic.Rates(clock=Clock(), sampler=Frames([
        frame(vpn={"in": 5_000_000, "out": 1_000_000},
              zapret={"in": 999, "out": 99},
              net={"in": 7_000_000, "out": 2_000_000})]))
    snap = rates.update()
    assert snap["vpn"] == {"in": 0.0, "out": 0.0, "available": True, "reason": ""}
    assert snap["zapret"] == {"in": None, "out": None, "measured": False}
    assert snap["direct"] == {"in": 0.0, "out": 0.0, "estimate": True}
    assert snap["at"] > 0


def test_vpn_deltas_and_ema() -> None:
    clock = Clock()
    sampler = Frames([
        frame(vpn={"in": 0, "out": 0}),
        frame(vpn={"in": 1024, "out": 0}),
        frame(vpn={"in": 3072, "out": 0}),
    ])
    rates = traffic.Rates(clock=clock, sampler=sampler)
    rates.update()
    clock.advance(1.0)
    first = rates.update()["vpn"]
    assert first["in"] == pytest.approx(409.6)  # 0.4 * 1024
    clock.advance(1.0)
    second = rates.update()["vpn"]
    # 0.4 * 2048 + 0.6 * 409.6
    assert second["in"] == pytest.approx(1064.96)
    assert second["out"] == pytest.approx(0.0)


def test_direct_is_estimate_of_net_minus_vpn() -> None:
    clock = Clock()
    sampler = Frames([
        frame(vpn={"in": 0, "out": 0}, net={"in": 0, "out": 0}),
        frame(vpn={"in": 0, "out": 0}, net={"in": 10_000, "out": 0}),
        frame(vpn={"in": 0, "out": 0}, net={"in": 20_000, "out": 0}),
    ])
    rates = traffic.Rates(clock=clock, sampler=sampler)
    rates.update()
    clock.advance(1.0)
    first = rates.update()["direct"]
    assert first == {"in": 4000.0, "out": 0.0, "estimate": True}
    clock.advance(1.0)
    second = rates.update()["direct"]
    assert second["in"] == pytest.approx(6400.0)  # 0.4*10000 + 0.6*4000


def test_direct_never_negative() -> None:
    clock = Clock()
    sampler = Frames([
        frame(vpn={"in": 0, "out": 0}, net={"in": 0, "out": 0}),
        frame(vpn={"in": 4000, "out": 0}, net={"in": 1000, "out": 0}),
    ])
    snap = two_updates(sampler, clock)
    assert snap["vpn"]["in"] == pytest.approx(1600.0)
    assert snap["direct"]["in"] == 0.0


def test_negative_deltas_are_zero() -> None:
    clock = Clock()
    sampler = Frames([
        frame(vpn={"in": 5000, "out": 5000}, net={"in": 5000, "out": 5000}),
        frame(vpn={"in": 1000, "out": 1000}, net={"in": 1000, "out": 1000}),
    ])
    snap = two_updates(sampler, clock)
    assert snap["vpn"]["in"] == 0.0
    assert snap["direct"]["in"] == 0.0


def test_zapret_not_measured_while_counter_still() -> None:
    clock = Clock()
    sampler = Frames([
        frame(zapret={"in": 4096, "out": 512}),
        frame(zapret={"in": 4096, "out": 512}),
    ])
    rates = traffic.Rates(clock=clock, sampler=sampler)
    rates.update()
    clock.advance(0.5)
    snap = rates.update()
    assert snap["zapret"] == {"in": None, "out": None, "measured": False}


def test_zapret_measured_after_counter_grows() -> None:
    clock = Clock()
    sampler = Frames([
        frame(zapret={"in": 4096, "out": 512}),
        frame(zapret={"in": 4096, "out": 512}),
        frame(zapret={"in": 4156, "out": 512}),
    ])
    rates = traffic.Rates(clock=clock, sampler=sampler)
    rates.update()
    clock.advance(0.5)
    rates.update()
    clock.advance(0.5)
    snap = rates.update()
    assert snap["zapret"]["measured"] is True
    assert snap["zapret"]["in"] == pytest.approx(48.0)  # 0.4 * (60 / 0.5)


def test_zapret_baseline_after_appearance_is_not_a_spike() -> None:
    clock = Clock()
    sampler = Frames([
        frame(zapret=None),
        frame(zapret={"in": 1_000_000, "out": 0}),
        frame(zapret={"in": 1_000_100, "out": 0}),
    ])
    rates = traffic.Rates(clock=clock, sampler=sampler)
    rates.update()
    clock.advance(0.5)
    appeared = rates.update()
    assert appeared["zapret"] == {"in": None, "out": None, "measured": False}
    clock.advance(0.5)
    grown = rates.update()
    assert grown["zapret"]["measured"] is True
    assert grown["zapret"]["in"] == pytest.approx(80.0)  # 0.4 * (100 / 0.5)


def test_zapret_growth_without_elapsed_time_marks_measured() -> None:
    clock = Clock()
    sampler = Frames([
        frame(zapret={"in": 100, "out": 0}),
        frame(zapret={"in": 200, "out": 0}),
    ])
    rates = traffic.Rates(clock=clock, sampler=sampler)
    rates.update()
    rates.update(force=True)  # часы не двигались: скорость 0, но счётчик вырос
    snap = rates.snapshot()
    assert snap["zapret"]["measured"] is True
    assert snap["zapret"]["in"] == 0.0


def test_vpn_unavailable_with_reason() -> None:
    clock = Clock()
    sampler = Frames([frame(vpn=None, reason=traffic.REASON_NO_STATS)])
    rates = traffic.Rates(clock=clock, sampler=sampler)
    first = rates.update()
    assert first["vpn"]["available"] is False
    assert first["vpn"]["reason"] == "нет StatsService"
    assert first["vpn"]["in"] == 0.0
    clock.advance(1.0)
    second = rates.update()
    assert second["vpn"]["in"] == 0.0


def test_vpn_goes_unavailable_to_zero_not_decay() -> None:
    clock = Clock()
    sampler = Frames([
        frame(vpn={"in": 0, "out": 0}),
        frame(vpn={"in": 10_240, "out": 0}),
        frame(vpn=None, reason=traffic.REASON_NOT_RUNNING),
    ])
    rates = traffic.Rates(clock=clock, sampler=sampler)
    rates.update()
    clock.advance(1.0)
    assert rates.update()["vpn"]["in"] == pytest.approx(4096.0)
    clock.advance(1.0)
    snap = rates.update()
    assert snap["vpn"]["in"] == 0.0
    assert snap["vpn"]["available"] is False
    assert snap["vpn"]["reason"] == "Xray не запущен"
    # Сеть при этом остаётся: без VPN весь трафик считается прямым.
    assert snap["direct"]["estimate"] is True


def test_update_is_cached_between_calls() -> None:
    clock = Clock()
    frames = Frames([frame(vpn={"in": 0, "out": 0})])
    rates = traffic.Rates(clock=clock, sampler=frames)
    rates.update()
    assert frames.calls == 1
    rates.update()
    assert frames.calls == 1
    clock.advance(0.4)
    rates.update()
    assert frames.calls == 1
    clock.advance(0.2)
    rates.update()
    assert frames.calls == 2
    rates.update(force=True)
    assert frames.calls == 3


def test_snapshot_returns_independent_copies() -> None:
    rates = traffic.Rates(clock=Clock(), sampler=Frames([
        frame(vpn={"in": 0, "out": 0})]))
    rates.update()
    snap = rates.snapshot()
    snap["vpn"]["in"] = 12345.0
    snap["direct"]["out"] = 777.0
    snap["zapret"]["measured"] = True
    fresh = rates.snapshot()
    assert fresh["vpn"]["in"] == 0.0
    assert fresh["direct"]["out"] == 0.0
    assert fresh["zapret"]["measured"] is False


def test_parse_stats_sums_all_traffic_names() -> None:
    text = (
        "stat: <\n"
        '  name: "inbound>>>socks>>>traffic>>>downlink"\n'
        "  value: 1234\n"
        ">\n"
        "stat: <\n"
        '  name: "inbound>>>api>>>traffic>>>downlink"\n'
        "  value: 6\n"
        ">\n"
        "stat: <\n"
        '  name: "inbound>>>socks>>>traffic>>>uplink"\n'
        "  value: 99\n"
        ">\n"
    )
    assert traffic.parse_stats(text) == {"in": 1240, "out": 99}


@pytest.mark.parametrize("text", ["", None, "нет соединения", 'name: "x"'])
def test_parse_stats_without_data_returns_none(text) -> None:
    assert traffic.parse_stats(text) is None


def test_sample_reports_missing_xray(monkeypatch) -> None:
    monkeypatch.setattr(traffic, "default_xray_exe", lambda: "")
    monkeypatch.setattr(traffic.winproc, "process_ids", lambda names: {})
    monkeypatch.setattr(traffic.winproc, "process_path", lambda pid: "")
    data = traffic.sample(xray_exe=str(Path("certainly-not-here") / "xray.exe"))
    assert data["vpn"] is None
    assert data["vpn_reason"] == "нет xray.exe"
    assert data["zapret"] is None
    assert set(data["net"]) == {"in", "out"}


def test_sample_reports_xray_not_running(monkeypatch) -> None:
    exe = str(Path("fake-xray") / "xray.exe")
    monkeypatch.setattr(traffic.os.path, "isfile", lambda path: str(path) == exe)
    monkeypatch.setattr(traffic.winproc, "process_ids", lambda names: {"xray.exe": []})
    data = traffic.sample(xray_exe=exe)
    assert data["vpn"] is None
    assert data["vpn_reason"] == "Xray не запущен"


def test_sample_reports_missing_stats_service(monkeypatch) -> None:
    exe = str(Path("fake-xray") / "xray.exe")
    monkeypatch.setattr(traffic.os.path, "isfile", lambda path: str(path) == exe)
    monkeypatch.setattr(traffic.winproc, "process_ids",
                        lambda names: {"xray.exe": [4242]})

    def fake_run(args, timeout=20):
        return subprocess.CompletedProcess(args, 1, b"", b"dial tcp: refused")

    monkeypatch.setattr(traffic.winproc, "run_hidden", fake_run)
    data = traffic.sample(xray_exe=exe)
    assert data["vpn"] is None
    assert data["vpn_reason"] == "нет StatsService"


def test_sample_parses_stats_and_builds_command(monkeypatch) -> None:
    exe = str(Path("fake-xray") / "xray.exe")
    monkeypatch.setattr(traffic.os.path, "isfile", lambda path: str(path) == exe)
    captured: dict = {}
    stdout = (
        b"stat: <\n"
        b'  name: "inbound>>>socks>>>traffic>>>downlink"\n'
        b"  value: 7000\n"
        b">\n"
        b"stat: <\n"
        b'  name: "inbound>>>socks>>>traffic>>>uplink"\n'
        b"  value: 300\n"
        b">\n"
    )

    def fake_run(args, timeout=20):
        captured["args"] = args
        return subprocess.CompletedProcess(args, 0, stdout, b"")

    monkeypatch.setattr(traffic.winproc, "process_ids",
                        lambda names: {"xray.exe": [4242]})
    monkeypatch.setattr(traffic.winproc, "run_hidden", fake_run)
    data = traffic.sample(xray_exe=exe, stats_port=9999)
    assert data["vpn"] == {"in": 7000, "out": 300}
    assert data["vpn_reason"] == ""
    command = captured["args"]
    assert command[0] == exe
    assert command[1:3] == ["api", "statsquery"]
    assert "--server=127.0.0.1:9999" in command
    assert command[-2:] == ["-pattern", ""]


def test_rates_default_sampler_does_not_raise() -> None:
    missing = str(Path("certainly-not-here") / "xray.exe")
    rates = traffic.Rates(xray_exe=missing, clock=Clock())
    snap = rates.update()
    assert snap["vpn"]["in"] == 0.0
    assert snap["direct"]["estimate"] is True
    assert snap["at"] > 0


@pytest.mark.skipif(os.name != "nt", reason="Windows API")
def test_if_table_bytes_reads_counters() -> None:
    total = traffic._if_table_bytes()
    assert isinstance(total["in"], int)
    assert isinstance(total["out"], int)
    assert total["in"] >= 0
    assert total["out"] >= 0
