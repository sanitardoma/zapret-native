"""Property/фаззинг-тесты парсеров и устойчивых вычислений (детерминированные)."""
from __future__ import annotations

import json
import random
import string

from zapret_py import refilter, scanhistory, scanner, xray
from zapret_py.checks import CheckResult
from zapret_py.config import Config


def test_parse_link_random_strings_never_raise() -> None:
    rng = random.Random(20261214)
    alphabets = string.ascii_letters + string.digits + ":/?#@[]%&=.-_+ ~"
    prefixes = ("vless://", "trojan://", "ss://", "vmess://", "http://", "")
    for _ in range(350):
        raw = rng.choice(prefixes) + "".join(
            rng.choice(alphabets) for _ in range(rng.randrange(0, 70))
        )
        parsed = xray.parse_link(raw)
        assert parsed is None or (
            isinstance(parsed, dict) and isinstance(parsed.get("port"), int)
            and 0 < int(parsed["port"]) < 65536
            and isinstance(parsed.get("host"), str)
        )


def test_parse_subscription_random_text_never_raise() -> None:
    rng = random.Random(42)
    chars = string.printable
    for _ in range(80):
        text = "".join(rng.choice(chars) for _ in range(rng.randrange(0, 180)))
        assert isinstance(xray.parse_subscription(text), list)


def test_refilter_parse_bytes_random_never_raise() -> None:
    rng = random.Random(7)
    for size in list(range(40)) + [80, 200, 600]:
        data = bytes(rng.randrange(256) for _ in range(size))
        result = refilter.parse_bytes(data)
        assert set(result) == {"ok", "count", "category"}
        assert isinstance(result["ok"], bool)
        assert isinstance(result["count"], int) and result["count"] >= 0


def test_score_and_stability_properties() -> None:
    rng = random.Random(3)
    for _ in range(100):
        total = rng.randrange(1, 20)
        ok = rng.randrange(0, total + 1)
        item = scanner.ScanResult(preset="p", ok=ok, total=total,
                                  ping=rng.randrange(0, 3000),
                                  mbps=rng.uniform(0, 500))
        value = scanner.score_of(item)
        assert value >= 0
        if ok == 0:
            assert value == 0
        scores = [rng.uniform(0, 200_000) for _ in range(rng.randrange(1, 8))]
        stability = scanner.stability_of(scores)
        assert 0.0 <= stability <= 1.0


def test_scanhistory_trend_is_bounded_and_ratio_valid() -> None:
    config = Config()
    for index in range(15):
        entry = scanhistory.record(
            config, "fp", "general.bat", ok=4 - (index % 3), total=4,
            score=float(1000 - index * 10), runs=2,
        )
        assert len(entry["trend"]) <= scanhistory.TREND_LIMIT
        assert all(0.0 <= value <= 1.0 for value in entry["ratio_trend"])
    trend = scanhistory.trend(config, "fp", "general.bat")
    assert len(trend["ratios"]) <= 10
    # Ранжирование идемпотентно и не теряет/не дублирует кандидатов.
    candidates = ["a.bat", "b.bat", "general.bat"]
    once = scanhistory.order_candidates(candidates, config, "fp")
    assert sorted(once) == sorted(candidates)
    assert scanhistory.order_candidates(once, config, "fp") == once


def test_config_seal_open_roundtrip_property() -> None:
    from zapret_py import dpapi

    if not dpapi.protect("probe"):
        return
    from zapret_py.config import open_config_secrets, seal_config_secrets

    rng = random.Random(11)
    for _ in range(8):
        server = {"name": "S", "link": "vless://" + "".join(
            rng.choice(string.ascii_lowercase) for _ in range(24)), "host": "h"}
        data = {"servers": [server], "preset": "general.bat",
                "tg_link": "tg://proxy?secret=" + str(rng.random())}
        sealed = seal_config_secrets(data)
        opened, error = open_config_secrets(sealed)
        assert error == ""
        assert opened == data
        assert json.dumps(sealed, ensure_ascii=False).find(server["link"]) < 0


def test_run_checks_result_shape_property(monkeypatch) -> None:
    def fake_http(name, url, timeout, tls_mode):
        return CheckResult(name=name, ok=bool(hash(url) % 2), ms=5)

    from zapret_py import checks

    monkeypatch.setattr(checks, "check_http", fake_http)
    targets = [{"name": f"t{i}", "url": f"https://example/{i}", "kind": "http"}
               for i in range(7)]
    results = checks.run_checks(targets, 1, 1, "12")
    assert len(results) == len(targets)
    assert [item.name for item in results] == [item["name"] for item in targets]
