"""Экраны web-UI в стиле bypass-tray (MIT).

Разметка повторяет DOM и классы образца (`webui/css`), наполнение — наше:
схема путей, здоровье, проверки, подбор пресета и скорость.
"""
from __future__ import annotations

from . import webui_kit as k

# Сценарии: ключ, название, что включает (для таблицы «Чем отличаются?»).
SCENARIOS = [
    ("auto", "Просто работает", "general.bat, обход по умолчанию", "пресет zapret", "всем"),
    ("games", "Игры", "обход UDP, TUN для античита", "профиль игры", "играм"),
    ("stream", "Стримы", "стабильный аплоад, QUIC выключен", "пресет с UDP", "стримам"),
    ("max", "Максимум", "самый агрессивный пресет", "полный перебор", "сложным сетям"),
    ("browser", "Браузер", "приоритет HTTPS: QUIC выключен", "пресет browser-only", "браузеру"),
]

_PATH_LABEL = {"zapret": "через обход DPI", "vpn": "через VPN", "tun": "нужен TUN"}


# ---------------------------------------------------------------- помощники
def _rate_text(mbps: float) -> str:
    value = float(mbps or 0)
    if value <= 0:
        return ""
    if value < 1:
        return f"↓ {value * 1000:.0f} Кбит/с"
    return f"↓ {value:.1f} Мбит/с"


def _check(state, name: str) -> tuple[str, bool | None, str]:
    for item in state.checks:
        if str(item.get("name", "")).lower() == name.lower():
            ok = bool(item.get("ok"))
            ms = int(item.get("ms") or 0)
            # «0 мс» — это отсутствие замера, а не ответ; иначе провал цели
            # показывался как «ответ 0 мс» вместо причины ошибки.
            return ("работает" if ok else "не работает", ok, f"{ms} мс" if ms > 0 else "")
    return ("не проверено", None, "")


def _check_cause(state, name: str) -> str:
    """Причина провала конкретной цели — чтобы она была видна прямо на схеме."""
    for item in state.checks:
        if str(item.get("name", "")).lower() == name.lower() and not item.get("ok"):
            return str(item.get("cause") or item.get("error") or "сеть")
    return ""


def _dot_kind(ok: bool | None) -> str:
    if ok is None:
        return "off"
    return "on" if ok else "bad"


def _map_dest(title: str, *, owner: str, status_word: str = "", tone: str = "",
              detail: str = "", probe: dict | None = None, dest_id: str = "") -> str:
    parts = [f'<span class="map-dest__title">{k.esc(title)}</span>']
    if status_word:
        parts.append(f'<span class="map-dest__state map-dest__state--{tone or "unknown"}">'
                     f'<span class="dot dot--{_dot_kind(tone == "ok" if tone else None)}"></span>'
                     f'{k.esc(status_word)}</span>')
    if detail:
        parts.append(f'<span class="map-dest__detail">{k.esc(detail)}</span>')
    if probe:
        probe_button = k.button("Проверить", small=True, a=probe,
                                title="Проверить доступность цели и показать пинг")
        parts.append(f'<span class="map-dest__probe">{probe_button}</span>')
    tip = title + (f": {status_word}" if status_word else "") + (f" · {detail}" if detail else "")
    attrs = (f' data-dest="{k.esc(dest_id or title)}" data-owner="{k.esc(owner)}"'
             f' title="{k.esc(tip)}"')
    return f'<article class="map-dest"{attrs}>{"".join(parts)}</article>'


def _profile_dest(title: str, *, owner: str, badge: str = "", detail: str = "") -> str:
    badge_html = f'<span class="map-dest__badge">{k.esc(badge)}</span>' if badge else ""
    detail_html = f'<span class="map-dest__detail">{k.esc(detail)}</span>' if detail else ""
    return (f'<article class="map-dest map-dest--profile" data-dest="profile:{k.esc(title)}" '
            f'data-owner="{k.esc(owner)}">{badge_html}'
            f'<span class="map-dest__title">{k.esc(title)}</span>{detail_html}</article>')


def _map_node(key: str, icon_name: str, title: str, *, dot_kind: str, active: bool,
              muted: bool, body: str, profiles: str = "", hint: str = "") -> str:
    cls = "map-node"
    if key in ("wan", "direct", "zapret", "vpn", "tgws", "tun"):
        cls += f" map-node--{key}"
    if active:
        cls += " is-active"
    if muted:
        cls += " is-muted"
    profiles_html = f'<div class="map-node__profiles">{profiles}</div>' if profiles else ""
    title_attr = f' title="{k.esc(hint)}"' if hint else ""
    return (f'<article class="{cls}" id="dash-node-{key}"{title_attr}>'
            f'<div class="map-node__head">'
            f'<span class="map-node__icon">{k.icon(icon_name, "icon icon--sm")}</span>'
            f'<span class="map-node__title">{k.esc(title)}</span>'
            f'<span class="dot dot--{dot_kind}" id="dash-dot-{key}"></span></div>'
            f'<div class="map-node__body">{body}</div>{profiles_html}</article>')


def _map_chip(key: str, label: str, *, active: bool, a: dict | None = None,
              disabled: bool = False, hint: str = "") -> str:
    import json

    cls = f"map-chip map-chip--{key}" + (" is-active" if active else " is-muted")
    extra = " disabled" if disabled else ""
    tip = hint or ("недоступно" if disabled else "")
    title_attr = f' title="{k.esc(tip)}"' if tip else ""
    action = k.esc(a["a"]) if a else ""
    args = k.esc(json.dumps(a["args"] if a else [], ensure_ascii=False))
    return (f'<button class="{cls}" id="dash-chip-{key}" type="button" '
            f'data-a="{action}" data-args="{args}"{extra}{title_attr}>'
            f'<span class="map-chip__dot"></span>'
            f'<span class="map-chip__label">{k.esc(label)}</span></button>')


def _node_rate(item, *, measured: bool = True, key: str = "") -> str:
    """Строка скорости узла: «↓ 12.3 KB/s ↑ 2.1 KB/s» или честное «не измеряется»."""
    if not measured or not isinstance(item, dict) or item.get("in") is None:
        return (f'<div class="map-node__metrics"><span data-k="{key}">'
                "скорость не измеряется</span></div>")
    from . import traffic

    line = (f"↓ {traffic.format_rate(item.get('in'))} "
            f"↑ {traffic.format_rate(item.get('out'))}")
    return (f'<div class="map-node__metrics"><span data-k="{key}">{k.esc(line)}</span></div>')


def outbound_text(rates: dict) -> str:
    """Строка «VPN ↓ … · напрямую ↓ …» из счётчиков Xray по outbound-тегам."""
    from . import traffic

    outbounds = rates.get("outbounds") or {}
    parts = []
    for tag, label in (("proxy", "VPN"), ("direct", "напрямую")):
        item = outbounds.get(tag)
        if isinstance(item, dict):
            parts.append(
                f"{label} ↓ {traffic.format_rate(item.get('in'))} "
                f"↑ {traffic.format_rate(item.get('out'))}"
            )
    return " · ".join(parts)


def _tun_chip(state, tun: dict) -> str:
    block = state.tun_block_reason if hasattr(state, "tun_block_reason") else ""
    enabled = bool(tun.get("enabled"))
    return _map_chip(
        "tun", "Выключить TUN" if enabled else "Включить TUN",
        active=enabled, a=k.act("tun_toggle"),
        disabled=not tun.get("available") or (not enabled and bool(block)),
        hint=str(tun.get("reason") or block or
                 "TUN: полный туннель для всех приложений (tun2socks + wintun). "
                 "Требует прав администратора и выключает обход DPI."),
    )


def _metrics(mbps: float, ping: int = 0) -> str:
    lines = []
    rate = _rate_text(mbps)
    if rate:
        lines.append(rate)
    if ping:
        lines.append(f"пинг {int(ping)} мс")
    if not lines:
        return ""
    return '<div class="map-node__metrics">' + "".join(
        f"<span>{k.esc(line)}</span>" for line in lines) + "</div>"


# ---------------------------------------------------------------- Главная
def _scenario_chips(state) -> str:
    active = str(getattr(state.config, "scenario", "auto") or "auto").lower()
    chips = []
    for key, title, *_rest in SCENARIOS:
        cls = "scenario-chip" + (" is-active" if key == active else "")
        chips.append(f'<button class="{cls}" type="button" data-a="apply_scenario" '
                     f'data-args=\'["{key}"]\' aria-pressed="{"true" if key == active else "false"}">'
                     f'{k.esc(title)}</button>')
    return f'<div class="scenario-chips" id="dash-scenarios">{"".join(chips)}</div>'


def _scenario_compare() -> str:
    rows = "".join(
        f'<tr><th scope="row">{k.esc(title)}</th><td>{k.esc(what)}</td>'
        f'<td>{k.esc(needs)}</td><td>{k.esc(who)}</td></tr>'
        for _key, title, what, needs, who in SCENARIOS
    )
    return (f'<div class="scenario-compare" id="dash-scenario-compare-panel">'
            f'<table class="scenario-table"><thead><tr><th scope="col">Сценарий</th>'
            f'<th scope="col">Что включает</th><th scope="col">Что нужно</th>'
            f'<th scope="col">Для кого</th></tr></thead><tbody>{rows}</tbody></table></div>')


def _diagram(state) -> str:
    bypass = state.engine_running
    vpn = state.vpn_running
    tg = state.tg_running
    tun = state.tun_info
    direct_active = not bypass and not vpn and not bool(tun.get("running"))
    preset = state.config.preset or ""
    presets_count = len(getattr(state.config, "presets", None) or [])
    samples = state.speed_samples()
    mbps = float(samples[0][0]) if samples else 0.0
    health = state.health()

    yt_word, _yt_ok, yt_ms = _check(state, "YouTube")
    dc_word, _dc_ok, dc_ms = _check(state, "Discord")
    tg_word, tg_ok, _tg_ms = _check(state, "Telegram")
    yt_cause = _check_cause(state, "YouTube")
    dc_cause = _check_cause(state, "Discord")
    tg_cause = _check_cause(state, "Telegram")

    if health.get("has_data"):
        score = int(health.get("score") or 0)
        if score >= 70:
            wan_main, wan_dot = "всё в порядке", "on"
        elif score >= 40:
            wan_main, wan_dot = "есть предупреждения", "wait"
        else:
            wan_main, wan_dot = "есть ошибки", "bad"
    else:
        wan_main, wan_dot = "проверка не проходила", "off"
    wan_body = ('<div class="map-node__meta">маршрут по умолчанию</div>'
                f'<div class="map-node__main">{k.esc(wan_main)}</div>'
                + _metrics(mbps, int(health.get("ping") or 0)))

    rates = state.traffic_rates
    refilter = state.refilter_info
    direct_body = ('<div class="map-node__meta">оценка</div>'
                   + _node_rate(rates.get("direct") or {}, key="rateDirect"))
    zapret_body = (f'<div class="map-node__main">пресетов: {presets_count}</div>'
                   f'<div class="map-node__meta">пресет: {k.esc(preset or "не выбран")}</div>'
                   + _node_rate(rates.get("zapret") or {},
                                measured=bool((rates.get("zapret") or {}).get("measured")),
                                key="rateZapret"))
    if state.scan.running:
        zapret_body += '<div class="map-node__meta">идёт подбор…</div>'
    vpn_info = state.vpn_info if isinstance(state.vpn_info, dict) else {}
    vpn_kind = str(vpn_info.get("kind") or "socks5").upper()
    vpn_host = str(vpn_info.get("host") or "127.0.0.1")
    vpn_port = vpn_info.get("port") or state.vpn_port
    vpn_body = (f'<div class="map-node__main">{k.esc("подключён" if vpn else "отключён")}</div>'
                f'<div class="map-node__meta">{k.esc(vpn_kind)} {k.esc(vpn_host)}:'
                f'{k.esc(str(vpn_port))}</div>'
                f'<div class="map-node__meta">{k.esc(state.vpn_provider or "VPN")}</div>'
                + _node_rate(rates.get("vpn") or {},
                             measured=bool((rates.get("vpn") or {}).get("available")),
                             key="rateVpn")
                + f'<div class="map-node__meta" data-k="rateOutbounds">'
                  f'{k.esc(outbound_text(rates))}</div>')
    tg_body = (f'<div class="map-node__main">{"порт 127.0.0.1:" + str(state.tg_port) if tg else "остановлен"}</div>'
               '<div class="map-node__meta">локальный MTProto-мост</div>')
    if tun.get("running"):
        tun_body = ('<div class="map-node__main" data-k="tunState">включён</div>'
                    f'<div class="map-node__meta">адаптер ZapretTun · {k.esc(str(tun.get("address") or ""))}</div>')
    elif tun.get("available"):
        tun_body = ('<div class="map-node__main" data-k="tunState">выключен</div>'
                    '<div class="map-node__meta">tun2socks + wintun</div>')
    else:
        tun_body = ('<div class="map-node__main" data-k="tunState">недоступен</div>'
                    f'<div class="map-node__meta">{k.esc(str(tun.get("reason") or "нет tun2socks"))}</div>')

    # Включённые профили — чипы внутри узлов и карточки в колонке адресатов.
    from .webui_profiles import PROFILES

    chip_rows: dict[str, list[str]] = {"zapret": [], "vpn": [], "tun": []}
    for profile_id, title, _text, badge, _needs_vpn, _default in PROFILES:
        if not state.profile_on(profile_id):
            continue
        owner = "tun" if "TUN" in badge else ("vpn" if "VPN" in badge else "zapret")
        chip_rows[owner].append(
            f'<span class="map-profile" title="{k.esc(title)}">'
            f'<span class="map-profile__icon">'
            f'{k.icon({"zapret": "zap", "vpn": "lock", "tun": "route"}[owner])}</span>'
            f'<span class="map-profile__name">{k.esc(title)}</span></span>')

    dests: dict[str, list[str]] = {"direct": [], "zapret": [], "vpn": [], "tgws": []}
    if tun.get("running"):
        rest_status, rest_tone, rest_detail = "через TUN", "ok", "весь трафик в туннель"
    elif direct_active:
        rest_status, rest_tone, rest_detail = "доступно", "ok", "без обхода и VPN"
    else:
        rest_status, rest_tone, rest_detail = "напрямую", "", "если не задан другой путь"
    dests["direct"].append(_map_dest("Остальные сайты", owner="direct",
                                     status_word=rest_status,
                                     tone=rest_tone,
                                     detail=rest_detail))
    dests["zapret"].append(_map_dest(
        "YouTube", owner="zapret", status_word=yt_word,
        tone="" if _yt_ok is None else ("ok" if _yt_ok else "fail"),
        detail=(f"ответ {yt_ms}" if yt_ms else
                (f"провал: {yt_cause}" if yt_cause else "")),
        probe=k.act("run_checks", True)))
    dests["zapret"].append(_map_dest(
        "Discord", owner="zapret", status_word=dc_word,
        tone="" if _dc_ok is None else ("ok" if _dc_ok else "fail"),
        detail=(f"ответ {dc_ms}" if dc_ms else
                (f"провал: {dc_cause}" if dc_cause else "")),
        probe=k.act("run_checks", True)))
    blocked_count = int(refilter.get("count") or 0)
    blocked_detail = (f"{blocked_count} доменов через VPN"
                      if refilter.get("enabled", True) else "список Re:filter выключен")
    dests["vpn"].append(_map_dest(
        "Заблокированные сайты", owner="vpn",
        status_word=("через VPN" if vpn else "VPN отключён"),
        tone="ok" if vpn else "", detail=blocked_detail, dest_id="blocked"))
    tg_detail = (f"через tg-ws-proxy · порт {state.tg_port}" if tg else "локальный мост")
    if tg_cause:
        tg_detail += f" · провал: {tg_cause}"
    dests["tgws"].append(_map_dest(
        "Telegram", owner="tgws", status_word=tg_word,
        tone="" if tg_ok is None else ("ok" if tg_ok else "fail"),
        detail=tg_detail, probe=k.act("tg_online")))
    seen = {"YouTube", "Discord", "Telegram"}
    for owner in ("zapret", "vpn"):
        for profile_id, title, _text, badge, _needs_vpn, _default in PROFILES:
            if not state.profile_on(profile_id) or title in seen:
                continue
            owner_of = "tun" if "TUN" in badge else ("vpn" if "VPN" in badge else "zapret")
            if owner_of != owner:
                continue
            dests[owner].append(
                _profile_dest(title, owner=owner, badge=_PATH_LABEL.get(owner, "")))

    def dests_html(owner: str) -> str:
        return (f'<div class="map-dests" id="dash-dests-{owner}" data-owner="{owner}">'
                f'{"".join(dests[owner])}</div>')

    branches = (
        _map_chip("direct", "Прямой путь", active=direct_active, a=k.act("stop_all"),
                  hint="Прямой путь без обхода и VPN. Нажмите, чтобы отключить обход, "
                       "VPN и TUN и пустить трафик напрямую через провайдера.")
        + _map_node("direct", "arrow", "Напрямую", dot_kind="on" if direct_active else "off",
                    active=direct_active, muted=not direct_active, body=direct_body,
                    hint="Напрямую: трафик идёт к провайдеру без обхода и VPN. "
                         "Скорость — оценка: вся сеть минус VPN.")
        + dests_html("direct")
        + _map_chip("zapret", "Выключить обход" if bypass else "Включить обход",
                    active=bypass, a=k.act("toggle_bypass"),
                    hint="Обход DPI (zapret): локально снимает блокировки выбранных "
                         "целей без VPN. Нажмите, чтобы включить или выключить.")
        + _map_node("zapret", "zap", "Через обход DPI", dot_kind="on" if bypass else "off",
                    active=bypass, muted=not bypass, body=zapret_body,
                    profiles="".join(chip_rows["zapret"]),
                    hint="Обход DPI (zapret/winws2): локально снимает блокировки для "
                         "выбранных целей без VPN. Чип на линии включает и выключает обход.")
        + dests_html("zapret")
        + _map_chip("vpn", "Отключить VPN" if vpn else "Подключить VPN",
                    active=vpn, a=k.act("toggle_vpn"),
                    hint="VPN: подключить или отключить выбранный клиент "
                         "(Xray, INCY или локальный SOCKS5/HTTP-прокси).")
        + _map_node("vpn", "lock", "Через VPN", dot_kind="on" if vpn else "off",
                    active=vpn, muted=not vpn, body=vpn_body,
                    profiles="".join(chip_rows["vpn"]),
                    hint="VPN: локальный SOCKS5-прокси на 127.0.0.1. Через него идут "
                         "приложения с настроенным прокси и серверы из сплита; скорость и "
                         "задержка — по данным Xray/провайдера.")
        + dests_html("vpn")
        + _map_chip("tgws", "Выключить мост" if tg else "Включить мост",
                    active=tg, a=k.act("tg_toggle"),
                    hint="Telegram-мост tg-ws-proxy: локальный MTProto-прокси для "
                         "Telegram. Остальной трафик не меняет.")
        + _map_node("tgws", "send", "tg-ws-proxy", dot_kind="on" if tg else "off",
                    active=tg, muted=not tg, body=tg_body,
                    hint="Telegram-мост tg-ws-proxy: локальный MTProto-прокси на "
                         "127.0.0.1, который помогает Telegram при блокировках. "
                         "Остальной трафик он не меняет.")
        + dests_html("tgws")
        + '<div class="map-tun-panel">'
        + _tun_chip(state, tun)
        + '<span class="map-tun-panel__hint">TUN выключает zapret</span></div>'
        + _map_node("tun", "route", "TUN",
                    dot_kind="on" if tun.get("running") else "off",
                    active=bool(tun.get("running")), muted=not tun.get("enabled"),
                    body=tun_body, profiles="".join(chip_rows["tun"]),
                    hint="TUN: весь трафик системы заворачивается в туннель tun2socks. "
                         "Нужны права администратора; на время TUN обход DPI останавливается.")
    )

    mark = ""
    try:
        if preset and preset.lower() != str(state.scenario_preset(
                str(getattr(state.config, "scenario", "auto")))).lower():
            mark = "настройки правлены вручную"
    except Exception:  # noqa: BLE001 - метка не должна ломать экран
        mark = ""
    active_scenario = next((item for item in SCENARIOS
                            if item[0] == str(getattr(state.config, "scenario", "auto")).lower()),
                           SCENARIOS[0])
    hint = f"Сценарий «{active_scenario[1]}»: {active_scenario[2]}."
    status_text = ("обход включён" if bypass else "обход выключен") + \
                  (" · VPN подключён" if vpn else "") + \
                  (" · TUN включён" if tun.get("running") else "") + \
                  (" · мост включён" if tg else "")
    status_line = (f'<div class="map-status" id="dash-status">'
                   f'{k.dot("on" if bypass or vpn or tg or tun.get("running") else "off")}'
                   f'<span class="map-status__text" data-k="pillTitle">{k.esc(status_text)}</span>'
                   f'<span class="map-status__time" data-k="pillSub"></span></div>')

    return k.card(
        k.card_head("Схема подключения",
                    "чип на линии переключает путь · наведите на узел для пояснения"),
        f'<div class="map-scenarios">{_scenario_chips(state)}'
        f'<span class="map-scenarios__mark">{k.esc(mark)}</span>'
        f'{k.button("Проверить всё", small=True, a=k.act("run_checks", False))}</div>',
        f'<div class="scenario-hint-row"><p class="scenario-hint">{k.esc(hint)}</p>'
        f'{k.button("Чем отличаются?", small=True, a=k.act("show_diagram_help"))}</div>',
        _scenario_compare() if getattr(state, "_diagram_help", False) else "",
        f'<div class="map" id="dash-map">'
        f'<svg class="map-svg" id="dash-lines" preserveAspectRatio="none" aria-hidden="true"></svg>'
        f'<div class="map-grid">'
        f'{_map_node("wan", "globe", "Интернет", dot_kind=wan_dot, active=wan_dot == "on", muted=False, body=wan_body)}'
        f'<span class="map-dests-title">Куда идёт трафик</span>'
        f'<div class="map-branches">{branches}</div></div></div>',
        f'<div class="map-status-row">{status_line}'
        f'{k.button("Отключить всё", small=True, outline=True, a=k.act("stop_all"))}</div>',
        cls="map-card",
    )


def _home_help() -> str:
    """Пояснение к схеме и метрикам: что это, зачем и как читать."""
    body = (
        '<ul class="help-list">'
        '<li><b>Куда идёт трафик.</b> «Напрямую» — без обхода и VPN. «Обход DPI» — '
        'локальный zapret/winws2 снимает блокировки выбранных целей. «VPN» — локальный '
        'SOCKS5-прокси: через него идут приложения с прокси и серверы из сплита Re:filter. '
        '«Telegram» — отдельный мост tg-ws-proxy. TUN заворачивает в туннель весь трафик '
        'системы и на время работы останавливает обход DPI.</li>'
        '<li><b>Как читать цвета.</b> Зелёная точка и сплошная линия — путь активен; '
        'серая пунктирная — выключен; жёлтая — предупреждение; красная — ошибка.</li>'
        '<li><b>Скорость.</b> ↓ — входящая, ↑ — исходящая. Для «Напрямую» это оценка '
        '(вся сеть минус VPN), для обхода и VPN — данные счётчиков. «не измеряется» '
        'означает, что счётчик сейчас недоступен, а не нулевую скорость.</li>'
        '<li><b>Пинг.</b> Время ответа последних успешных проверок (медиана, мс). '
        'У VPN дополнительно показывается TCP-задержка выбранного сервера.</li>'
        '<li><b>Ошибки и препятствия.</b> В карточке «Маршруты и препятствия» красный '
        'или жёлтый статус объясняет, что мешает, а кнопка рядом — что нажать. '
        'После исправления нажмите «Проверить всё».</li>'
        '<li><b>С чего начать.</b> Выберите сценарий или нажмите «Подобрать и включить»: '
        'программа переберёт пресеты и включит лучший. «Проверить всё» покажет доступность '
        'целей и пинг. Если не работает VPN — откройте раздел VPN и проверьте сервер.</li>'
        '</ul>')
    return k.accordion("Как читать схему и что делать", body,
                       k_section="home-help")


def _routes_card(state) -> str:
    """Понятная таблица маршрутов: состояние, скорость, пинг, препятствие, действие."""
    from . import routeinfo

    routes = routeinfo.build_routes(state)
    tone, verdict = routeinfo.verdict(routes)
    tone_icon = {"ok": "check", "warn": "warn", "bad": "alert", "off": "info"}.get(tone, "info")
    rows = []
    for item in routes:
        dotkind = {"ok": "on", "warn": "wait", "bad": "bad", "off": "off"}.get(item.tone, "off")
        action = ""
        if item.action_label and item.action:
            action = k.button(
                item.action_label, small=True, a=item.action,
                title=f"{item.action_label}: {item.advice or item.detail}",
            )
        rows.append(
            f'<article class="route-row route-row--{item.tone}'
            f'{" route-row--active" if item.active else ""}" data-route="{item.key}">'
            f'<div class="route-row__head">'
            f'<span class="route-row__icon">{k.icon(item.icon, "icon icon--sm")}</span>'
            f'<span class="route-row__title">{k.esc(item.title)}</span>'
            f'{k.dot(dotkind)}'
            f'<span class="route-row__status" data-k="route_{item.key}_status">'
            f'{k.esc(item.status)}</span></div>'
            f'<div class="route-row__detail" data-k="route_{item.key}_detail">'
            f'{k.esc(item.detail)}</div>'
            f'<div class="route-row__metrics">'
            f'<span class="route-metric"><span class="route-metric__label">скорость</span> '
            f'<b data-k="route_{item.key}_speed">{k.esc(item.speed)}</b></span>'
            f'<span class="route-metric"><span class="route-metric__label">пинг</span> '
            f'<b data-k="route_{item.key}_ping">{k.esc(item.ping)}</b></span>'
            f'{action}</div>'
            f'<div class="route-row__advice" data-k="route_{item.key}_advice">'
            f'{k.esc(item.advice)}</div>'
            '</article>')
    verdict_html = (
        f'<div class="route-verdict route-verdict--{tone}">'
        f'{k.icon(tone_icon, "icon icon--sm")}'
        f'<span data-k="routeVerdict">{k.esc(verdict)}</span></div>')
    return k.card(
        k.card_head("Маршруты и препятствия",
                    "куда идёт трафик, скорость, пинг · что мешает и что нажать"),
        verdict_html,
        f'<div class="route-list">{"".join(rows)}</div>',
        '<div class="route-legend">'
        f'{k.dot("on")} работает · {k.dot("wait")} предупреждение · '
        f'{k.dot("bad")} ошибка · {k.dot("off")} выключено</div>',
        _home_help(),
        cls="routes-card",
    )


def _health_card(state) -> str:
    health = state.health()
    if health.get("has_data"):
        score = int(health.get("score") or 0)
        label = health.get("label") or ""
        breakdown = health.get("breakdown") or ""
        ok = "on" if score >= 70 else ("wait" if score >= 40 else "bad")
        title = f"{score} · {label}"
    else:
        ok = "off"
        title = "нет данных"
        breakdown = "запустите проверку — оценка появится сразу"
    extra = ""
    if health.get("has_data"):
        extra = k.col(
            6,
            k.progress(int(health.get("score") or 0)),
            k.kv("Цели", f"{health.get('ok', 0)} из {health.get('total', 0)}"),
            k.kv("Скорость", f"{float(health.get('mbps') or 0):.1f} Мбит/с"),
            k.kv("Пинг", f"{int(health.get('ping') or 0)} мс"),
            k.kv("Стабильность", f"{round(float(health.get('stability') or 0) * 100)}%"),
        )
    body = k.col(
        8,
        k.el(k.dot(ok) + f'<span class="status__text" data-k="healthTitle">{k.esc(title)}</span>',
             cls="status"),
        k.muted(breakdown) if not health.get("has_data") else "",
        extra,
        k.muted("По дням: " + state.health_days_summary()),
        k.muted("Считается по последним проверкам, замеру скорости и стабильности пресета."),
    )
    return k.card(k.card_head("Здоровье соединения",
                              "одна цифра: доступность, скорость, пинг и стабильность"), body,
                  k.accordion(
                      "Что означает оценка и как её поднять", (
                          '<ul class="help-list">'
                          '<li>Оценка 0–100 складывается из доступности целей (60%), '
                          'скорости (20%), пинга (10%) и стабильности пресета (10%).</li>'
                          '<li>Низкая доступность — часть сайтов не открывается: проверьте '
                          'ошибки в таблице ниже и попробуйте другой пресет или VPN.</li>'
                          '<li>Низкая скорость — включите сторож скорости или проверьте '
                          'другой сервер VPN/пресет.</li>'
                          '<li>Высокий пинг или низкая стабильность — вероятны перегрузка '
                          'канала или нестабильный сервер; выберите другой сервер.</li>'
                          '<li>Оценка обновляется после «Проверить всё» и замеров скорости; '
                          'простое открытие окна её не меняет.</li></ul>')))


def _checks_card(state) -> str:
    rows = []
    for item in state.checks:
        ok = bool(item.get("ok"))
        detail = "доступно" if ok else k.cause_text(item.get("cause"), item.get("error"))
        rows.append(
            '<div class="status" style="padding:6px 0;border-bottom:1px solid var(--border)">'
            f'{k.dot("on" if ok else "bad")}'
            f'<span class="status__text">{k.esc(item.get("name", ""))}</span>'
            f'<span class="status__detail">{k.esc(detail)}</span>'
            f'<span class="status__time">{int(item.get("ms") or 0)} мс</span></div>')
    return k.card(
        k.card_head("Проверки", "YouTube, Discord, Google, голос по UDP и задержка",
                    k.actions(k.button("Только Discord", small=True, a=k.act("run_checks", True)),
                              k.button("Проверить всё", primary=True, small=True,
                                       a=k.act("run_checks", False)))),
        f'<div data-k="resultsHint" class="muted">{k.esc(state.checks_hint())}</div>',
        f'<div data-k="checksResults">{"".join(rows)}</div>',
        k.accordion("Что проверяется, что значат ошибки и как читать", (
            '<ul class="help-list">'
            '<li>Проверки идут напрямую, через обход DPI и VPN одновременно: так видно, '
            'какой путь реально даёт доступ к YouTube, Discord, Google и Telegram.</li>'
            '<li>«не работает» и причина: <b>таймаут</b> — пакеты не доходят (блокировка '
            'или медленный путь), <b>сброс</b> — соединение разорвали, <b>DNS</b> — не '
            'удалось определить адрес, <b>UDP</b> — проблема с голосом/QUIC.</li>'
            '<li>Пинг в миллисекундах — время ответа успешных проверок; прочерк означает '
            'нет данных. Низкий пинг лучше для игр и звонков.</li>'
            '<li>Кнопка «Проверить всё» запускает полный набор, «Только Discord» — '
            'быструю проверку одного сервиса. Результаты сохраняются в журнале.</li>'
            '</ul>'), k_section="checks-help"))


def _scan_card(state) -> str:
    scan = state.scan
    rows = []
    for row in scan.results:
        best = scan.best and row.preset.lower() == scan.best.lower()
        ok_text = f"{row.ok} из {row.total}" if row.total else "—"
        failed = [
            f"{item.get('name') or '?'}: {item.get('cause') or 'сеть'}"
            for item in row.checks
            if not item.get("ok")
        ]
        if failed:
            ok_text += " · провал: " + ", ".join(failed[:3])
        ping_text = f"{row.ping} мс" if row.ok else "—"
        speed_text = f"{row.mbps:.1f} Мбит/с" if row.mbps else ""
        rows.append(
            '<div class="status" style="padding:6px 0;border-bottom:1px solid var(--border)">'
            f'<span class="status__text">{k.esc(row.preset)}</span>'
            f'{k.badge("лучший", "ok") if best else ""}'
            f'<span class="status__detail">{k.esc(ok_text)}</span>'
            f'<span class="status__detail">{k.esc(ping_text)}</span>'
            f'<span class="status__time">{k.esc(speed_text)}</span></div>')
    results = (f'<div data-k="scanResults">{"".join(rows)}</div>'
               if (scan.running or scan.done) else '<div data-k="scanResults"></div>')
    cancel = k.button("Остановить", small=True, a=k.act("cancel_scan"))
    cancel = f'<span data-k="scanCancel" class="{"hidden" if not scan.running else ""}">{cancel}</span>'
    body = k.col(
        8,
        k.field("Подбирать при включении обхода",
                k.switch("Сначала подбор, потом включение лучшего пресета",
                         on=bool(state.config.auto_scan), a=k.act("cfg_bool", "auto_scan"))),
        f'<div class="muted" data-k="scanStep">{k.esc(scan.step_text())}</div>',
        '<div class="progress"><div class="progress__bar" data-k="scanBar" '
        f'style="width:{scan.percent()}%"></div></div>',
        f'<div data-k="scanBest">{k.esc(scan.best_text())}</div>',
        (f'<div class="muted" data-k="scanTrend">'
         f'{k.esc(state.scan_trend_text(scan.best))}</div>'
         if scan.best and hasattr(state, "scan_trend_text") else ""),
        results,
        k.actions(k.button("Подобрать и включить", primary=True, a=k.act("start_scan"),
                           k="scanButtonText"), cancel),
    )
    return k.card(k.card_head("Подбор пресета",
                              "включает пресеты по очереди и оставляет лучший"), body,
                  k.accordion("Как работает автоподбор и как им пользоваться", (
                      '<ul class="help-list">'
                      '<li>«Подобрать и включить» по очереди запускает кандидатов, делает '
                      'несколько раундов и измеряет доступность целей, пинг и скорость. '
                      'Побеждает пресет с лучшей суммой показателей и стабильностью.</li>'
                      '<li>Первый прогон может занять несколько минут: это нормально. '
                      'Кнопка «Остановить» прерывает подбор без применения результата.</li>'
                      '<li>История подборов хранится по отпечатку сети (шлюз, DNS, MTU): '
                      'на другой сети кандидаты ранжируются заново. Тренд показывает, '
                      'не ухудшился ли любимый пресет со временем.</li>'
                      '<li>Переключатель «Сначала подбор, потом включение» автоматически '
                      'подбирает пресет при первом включении обхода.</li>'
                      '</ul>'), k_section="scan-help"))


def _speed_card(state) -> str:
    samples = state.speed_samples()
    if len(samples) < 2:
        return k.card(k.card_head("Скорость", "последние замеры сторожа скорости"),
                      k.muted("пока нет замеров — включите обход, сторож замерит скорость сам"))
    maximum = max([item[0] for item in samples] + [1.0])
    points = []
    for index, (mbps, _at) in enumerate(samples):
        x = index / (len(samples) - 1) * 100.0
        y = 100.0 - min(100.0, mbps * 100.0 / maximum)
        points.append(f"{x:.2f},{y:.2f}")
    chart = ('<svg width="100%" height="56" viewBox="0 0 100 100" preserveAspectRatio="none" '
             'fill="none"><polyline points="{}" stroke="var(--accent)" stroke-width="2" '
             'vector-effect="non-scaling-stroke" stroke-linejoin="round"/></svg>')
    when = samples[0][1].strftime("%H:%M") if hasattr(samples[0][1], "strftime") else samples[0][1]
    return k.card(
        k.card_head("Скорость", "замеры сторожа скорости"),
        f'<div style="height:56px">{chart.format(" ".join(points))}</div>',
        k.kv("Максимум", f"{maximum:.1f} Мбит/с"),
        k.kv("Последний", f"{float(samples[0][0]):.1f} Мбит/с в {when}"))


def build_dashboard(state) -> str:
    return k.col(
        16,
        _diagram(state),
        _routes_card(state),
        _health_card(state),
        _checks_card(state),
        _scan_card(state),
        _speed_card(state),
    )


# ---------------------------------------------------------------- прочие экраны
def build_profiles(state) -> str:
    from .webui_profiles import build_profiles as impl

    return impl(state)


def build_vpn(state) -> str:
    from .webui_profiles import build_vpn as impl

    return impl(state)


def build_diagnostics(state) -> str:
    from .webui_diag import build_diagnostics as impl

    return impl(state)


def build_journal(state) -> str:
    from .webui_diag import build_journal as impl

    return impl(state)


def build_settings(state) -> str:
    from .webui_settings import build_settings as impl

    return impl(state)


BUILDERS = {
    "home": build_dashboard,
    "profiles": build_profiles,
    "vpn": build_vpn,
    "diagnostics": build_diagnostics,
    "journal": build_journal,
    "settings": build_settings,
}
