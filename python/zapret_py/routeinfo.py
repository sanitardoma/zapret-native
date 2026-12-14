"""Понятная сводка по маршрутам трафика для Главной.

Один источник правды для схемы и карточки «Маршруты»: куда идёт трафик,
активен ли путь, какая скорость/задержка, что мешает и что нажать.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from statistics import median
from typing import Any

from . import traffic


@dataclass
class RouteInfo:
    key: str
    title: str
    icon: str
    active: bool
    tone: str  # ok | warn | bad | off
    status: str
    detail: str = ""
    speed: str = "—"
    ping: str = "—"
    advice: str = ""
    action_label: str = ""
    action: dict[str, Any] | None = field(default=None)


def _checks(state) -> list[dict[str, Any]]:
    try:
        return [item for item in state.checks if isinstance(item, dict)]
    except Exception:  # noqa: BLE001 - сводка не должна ломать отрисовку
        return []


def checks_summary(state) -> dict[str, Any]:
    items = _checks(state)
    ok_items = [item for item in items if item.get("ok")]
    ok = len(ok_items)
    total = len(items)
    values = sorted(int(item.get("ms") or 0) for item in ok_items
                    if int(item.get("ms") or 0) > 0)
    ping = int(median(values)) if values else 0
    failed = [
        f"{item.get('name') or '?'}: {item.get('cause') or item.get('error') or 'сеть'}"
        for item in items if not item.get("ok")
    ]
    return {"items": items, "ok": ok, "total": total, "ping": ping,
            "failed": failed}


def _rate(item: Any, *, available: bool = True) -> str:
    if not available or not isinstance(item, dict) or item.get("in") is None:
        return "—"
    return (f"↓ {traffic.format_rate(item.get('in'))} "
            f"↑ {traffic.format_rate(item.get('out'))}")


def _ping_text(ms: Any) -> str:
    try:
        value = int(ms or 0)
    except (TypeError, ValueError):
        value = 0
    return f"{value} мс" if value > 0 else "—"


def _failed_text(summary: dict[str, Any], limit: int = 3) -> str:
    failures = list(summary.get("failed") or [])
    if not failures:
        return ""
    text = ", ".join(failures[:limit])
    if len(failures) > limit:
        text += f" и ещё {len(failures) - limit}"
    return text


def _tun_block(state) -> str:
    try:
        return str(getattr(state, "tun_block_reason", "") or "")
    except Exception:  # noqa: BLE001
        return ""


def build_routes(state) -> list[RouteInfo]:
    """Собрать пять строк-маршрутов: напрямую, обход DPI, VPN, Telegram, TUN."""
    config = state.config
    rates = state.traffic_rates if isinstance(getattr(state, "traffic_rates", None), dict) else {}
    summary = checks_summary(state)
    ping = _ping_text(summary["ping"])
    failed_text = _failed_text(summary)
    bypass = bool(getattr(state, "engine_running", False))
    info = state.vpn_info if isinstance(state.vpn_info, dict) else {}
    vpn_running = bool(info.get("running"))
    tun = state.tun_info if isinstance(state.tun_info, dict) else {}
    tun_running = bool(tun.get("running"))
    tg_running = bool(getattr(state, "tg_running", False))
    direct_active = not bypass and not vpn_running and not tun_running
    raw_outbounds = rates.get("outbounds")
    outbounds = raw_outbounds if isinstance(raw_outbounds, dict) else {}

    # 1. Напрямую ---------------------------------------------------------
    raw_direct = rates.get("direct")
    direct_rate = raw_direct if isinstance(raw_direct, dict) else {}
    direct_tone, direct_status = ("off", "не используется") if not direct_active else ("ok", "работает")
    direct_advice = ""
    if direct_active:
        if summary["failed"]:
            direct_tone, direct_status = "warn", "работает, но есть блокировки"
            direct_advice = "Провайдер или сеть блокируют: " + failed_text + ". Включите обход DPI или VPN."
        elif not summary["items"]:
            direct_advice = "Нажмите «Проверить всё», чтобы увидеть доступность целей и пинг."
    direct = RouteInfo(
        "direct", "Напрямую через провайдера", "arrow", direct_active, direct_tone,
        direct_status,
        "Трафик без обхода и VPN. Скорость — оценка: вся сеть минус VPN.",
        _rate(direct_rate) if direct_active else "—",
        ping if direct_active else "—",
        direct_advice,
    )

    # 2. Обход DPI --------------------------------------------------------
    installed = bool(getattr(getattr(state, "engine", None), "installed", True))
    preset = str(getattr(config, "preset", "") or "")
    raw_bypass = rates.get("zapret")
    bypass_rate = raw_bypass if isinstance(raw_bypass, dict) else {}
    bypass_measured = bool(bypass_rate.get("measured"))
    if not installed:
        bypass_row = RouteInfo(
            "zapret", "Обход DPI (zapret)", "zap", False, "bad", "недоступен",
            "zapret не найден — обход не может запуститься.",
            action_label="Настройки", action={"a": "go_settings", "args": []},
        )
        bypass_row.advice = "Укажите папку zapret в мастере или настройках (нужен winws2.exe и service.bat)."
    elif not preset:
        bypass_row = RouteInfo(
            "zapret", "Обход DPI (zapret)", "zap", False, "warn", "не выбран пресет",
            "zapret установлен, но стратегия не выбрана.",
            action_label="Подобрать", action={"a": "start_scan", "args": []},
        )
        bypass_row.advice = "Нажмите «Подобрать и включить» — программа проверит пресеты и включит лучший."
    elif not bypass:
        bypass_row = RouteInfo(
            "zapret", "Обход DPI (zapret)", "zap", False, "off", "выключен",
            f"Установлен, выбран пресет {preset}.",
            action_label="Включить", action={"a": "toggle_bypass", "args": []},
        )
        bypass_row.advice = "Нажмите «Включить обход» — трафик целей пойдёт через обход DPI."
    else:
        tone, status, advice = "ok", "работает", ""
        detail = f"Пресет {preset or '—'}"
        action_label, action = "", None
        if summary["failed"]:
            tone = "bad" if summary["ok"] == 0 else "warn"
            status = "включён, но есть ошибки"
            detail = f"Не открываются: {failed_text}"
            advice = "Проверьте цели или выберите другой пресет/запустите подбор заново."
            action_label, action = "Проверить всё", {"a": "run_checks", "args": [False]}
        elif summary["items"]:
            detail = f"{summary['ok']} из {summary['total']} целей доступны через обход"
        else:
            advice = "Проверьте цели, чтобы увидеть пинг и ошибки."
            action_label, action = "Проверить всё", {"a": "run_checks", "args": [False]}
        speed = _rate(bypass_rate, available=bypass_measured) if bypass_measured else "не измеряется"
        bypass_row = RouteInfo(
            "zapret", "Обход DPI (zapret)", "zap", True, tone, status, detail,
            speed, ping, advice, action_label, action,
        )

    # 3. VPN --------------------------------------------------------------
    source = str(info.get("source") or "")
    provider = str(info.get("provider") or "VPN")
    vpn_out = outbounds.get("proxy") if isinstance(outbounds.get("proxy"), dict) else None
    raw_vpn = rates.get("vpn")
    vpn_rate = raw_vpn if isinstance(raw_vpn, dict) else {}
    if vpn_running:
        kind = str(info.get("kind") or "socks5")
        detail = f"{provider} · {info.get('host') or '127.0.0.1'}:{info.get('port') or '—'}"
        tone, status, advice = "ok", "работает", ""
        action_label, action = "", None
        vpn_ping = _ping_text(info.get("latency_ms"))
        if source == "xray":
            server = state.xray._server() if hasattr(state.xray, "_server") else None
            server = server if isinstance(server, dict) else {}
            name = str(server.get("name") or "")
            health = getattr(config, "xray_health", None)
            entry = health.get(name) if isinstance(health, dict) and name else None
            detail += f" · сервер {name or '—'}"
            if isinstance(entry, dict) and entry:
                if entry.get("ok"):
                    vpn_ping = _ping_text(entry.get("latency_ms")) + " (TCP)"
                else:
                    tone = "bad"
                    status = f"сервер {name or '—'} недоступен"
                    advice = ("Нажмите «Проверить серверы»: при включённом автопереключении "
                              "будет выбран резервный сервер.")
                    action_label, action = "Проверить серверы", {"a": "xray_health", "args": []}
            else:
                advice = "Здоровье серверов ещё не проверялось — нажмите «Проверить серверы»."
                action_label, action = "Проверить серверы", {"a": "xray_health", "args": []}
            ref_info = state.refilter_info if isinstance(getattr(state, "refilter_info", None), dict) else {}
            if ref_info.get("enabled", True) and ref_info.get("installed"):
                detail += " · сплит по Re:filter"
        elif vpn_ping == "—" and int(info.get("latency_ms") or 0) > 0:
            vpn_ping = _ping_text(info.get("latency_ms")) + " (SOCKS)"
        if kind == "http":
            advice = (advice + " " if advice else "") + (
                "HTTP-прокси: TUN и PAC работают только с SOCKS5."
            )
        speed = _rate(vpn_out) if vpn_out is not None else _rate(
            vpn_rate, available=bool(vpn_rate.get("available")))
        vpn_row = RouteInfo(
            "vpn", f"VPN ({provider})", "lock", True, tone, status, detail,
            speed, vpn_ping, advice, action_label, action,
        )
    else:
        note = str(info.get("note") or "")
        detail = note or f"Режим: {getattr(config, 'vpn_provider', 'auto')}"
        advice = "Откройте раздел VPN, выберите сервер Xray или подключите локальный прокси."
        action_label, action = "Открыть VPN", {"a": "nav", "args": ["vpn"]}
        mode = str(getattr(config, "vpn_provider", "auto") or "auto").lower()
        if mode == "xray" and not (getattr(config, "servers", None) or []):
            advice = "Добавьте ссылку vless://, vmess://, trojan://, ss:// или подписку в разделе VPN."
        vpn_row = RouteInfo(
            "vpn", f"VPN ({provider if provider and provider != 'VPN' else 'не выбран'})",
            "lock", False, "off", "не подключён", detail, "—", "—", advice,
            action_label, action,
        )

    # 4. Telegram ---------------------------------------------------------
    tg_check = next((item for item in summary["items"]
                     if "telegram" in str(item.get("name") or "").lower()), None)
    tg_ping = _ping_text(tg_check.get("ms")) if tg_check and tg_check.get("ok") else "—"
    if tg_running:
        tone, status = "ok", "мост работает"
        detail = f"Локальный MTProto-прокси 127.0.0.1:{getattr(state, 'tg_port', 0)}"
        advice = ""
        if tg_check is not None and not tg_check.get("ok"):
            tone, status = "warn", "мост работает, Telegram не отвечает"
            advice = "Проверьте Telegram или остановите мост и проверьте доступ напрямую."
        tg_row = RouteInfo(
            "tgws", "Telegram (tg-ws-proxy)", "send", True, tone, status,
            detail, "—", tg_ping, advice,
        )
    else:
        configured = bool(getattr(state, "tg_configured", False))
        detail = "Мост настроен, но остановлен" if configured else "tg-ws-proxy не настроен"
        advice = ("Включите мост, если Telegram не работает напрямую; ссылку tg:// "
                  "можно открыть или скопировать в разделе VPN.")
        tg_row = RouteInfo(
            "tgws", "Telegram (tg-ws-proxy)", "send", False, "off", "выключен",
            detail, "—", "—", advice, "Открыть VPN", {"a": "nav", "args": ["vpn"]},
        )

    # 5. TUN --------------------------------------------------------------
    block = _tun_block(state)
    if tun_running:
        tun_row = RouteInfo(
            "tun", "TUN (полный туннель)", "route", True, "ok", "включён",
            f"Адаптер {tun.get('adapter') or 'ZapretTun'} · весь трафик системы идёт в туннель",
            _rate(vpn_rate, available=bool(vpn_rate.get("available"))),
            ping,
            "TUN конфликтует с winws: обход DPI на время TUN остановлен.",
            "Выключить TUN", {"a": "tun_toggle", "args": []},
        )
    elif not tun.get("available"):
        tun_row = RouteInfo(
            "tun", "TUN (полный туннель)", "route", False, "off", "недоступен",
            str(tun.get("reason") or "tun2socks/wintun не установлены"),
            "—", "—",
            "Установите tun2socks и wintun в Настройки → Компоненты.", "",
        )
    elif block:
        # Без подключённого VPN блокировка TUN — нормальное состояние, а не
        # проблема соединения. Предупреждаем только когда пользователь уже в VPN.
        tun_tone = "warn" if vpn_running else "off"
        tun_row = RouteInfo(
            "tun", "TUN (полный туннель)", "route", False, tun_tone,
            "недоступен" if vpn_running else "выключен",
            block, "—", "—",
            "TUN включайте только после подключения VPN с известным адресом сервера.",
        )
    else:
        tun_row = RouteInfo(
            "tun", "TUN (полный туннель)", "route", False, "off", "выключен",
            "Полный туннель для всех приложений; требует прав администратора.",
            "—", "—",
            "Включайте для игр/античита или приложений без прокси. TUN конфликтует с обходом DPI.",
            "Включить TUN", {"a": "tun_toggle", "args": []},
        )

    return [direct, bypass_row, vpn_row, tg_row, tun_row]


def problems(routes: list[RouteInfo]) -> list[RouteInfo]:
    """Маршруты с предупреждением/ошибкой — то, что стоит показать сверху."""
    return [item for item in routes if item.tone in ("warn", "bad") and item.advice]


def active_names(routes: list[RouteInfo]) -> list[str]:
    names = []
    mapping = {"direct": "напрямую", "zapret": "обход DPI", "vpn": "VPN",
               "tgws": "Telegram-мост", "tun": "TUN"}
    for item in routes:
        if item.active:
            names.append(mapping.get(item.key, item.title))
    return names


def verdict(routes: list[RouteInfo]) -> tuple[str, str]:
    """(tone, текст) для верхней плашки «Куда идёт трафик»."""
    problem_rows = problems(routes)
    active = active_names(routes)
    current = " + ".join(active) if active else "нет активного пути"
    if any(item.tone == "bad" for item in problem_rows):
        return "bad", f"Активно: {current} · есть ошибки — смотрите подсказки ниже"
    if problem_rows:
        return "warn", f"Активно: {current} · есть предупреждения"
    return "ok", f"Активно: {current} · критичных препятствий не найдено"
