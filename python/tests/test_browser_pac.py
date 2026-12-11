"""Тесты браузерного VPN (PAC), проверки браузера и голоса в браузерном пресете."""
from __future__ import annotations

from zapret_py import browserpreset, browserprobe, browserproxy


def test_read_domains_and_build_pac(tmp_path) -> None:
    (tmp_path / "browser-vpn.txt").write_text(
        "# комментарий\nyoutube.com\n.discord.com\n", encoding="utf-8")
    domains = browserproxy.read_domains(tmp_path)
    assert domains == ["youtube.com", "discord.com"]
    pac = browserproxy.build_pac(domains, False, 10808)
    assert "SOCKS5 127.0.0.1:10808" in pac
    assert "dnsDomainIs" in pac
    assert "youtube.com" in pac
    assert 'return "DIRECT";' in pac


def test_build_pac_all_traffic() -> None:
    pac = browserproxy.build_pac([], True, 10808)
    assert "return proxy;" in pac
    assert "DIRECT" not in pac.split("function")[1].split("var proxy")[1].split(";")[0]


def test_apply_writes_pac_and_backup(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(browserproxy, "_write", lambda url: None)
    monkeypatch.setattr(browserproxy, "snapshot", lambda: '{"ProxyEnable": 0}')
    backup, info = browserproxy.apply("selected", tmp_path, 10808, "")
    assert backup
    assert (tmp_path / "browser.pac").exists()
    assert "домен" in info


def test_browser_voice_adds_discord_udp(tmp_path) -> None:
    (tmp_path / "general.bat").write_text(
        'start "zapret" /min "%BIN%winws2.exe" --wf-tcp-out=1 --wf-udp-out=2 ^\n',
        encoding="utf-8")
    ok, _ = browserpreset.build(str(tmp_path), "general.bat", True)
    assert ok is True
    content = (tmp_path / "browser-only.bat").read_text(encoding="utf-8")
    assert "--wf-udp-out=443,19294-19344,50000-50100" in content


def test_probe_summary(monkeypatch) -> None:
    monkeypatch.setattr(browserprobe, "_cache", (0.0, [
        {"title": "TLS 1.2", "ok": True, "detail": "ок"},
        {"title": "DoH", "ok": False, "detail": "выключен"},
    ]))
    summary = browserprobe.summary()
    assert "TLS 1.2: ок" in summary
    assert "DoH: выключен" in summary
