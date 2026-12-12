"""Экраны web-UI: порт native/src/Screens.cs.

Правило паритета: сначала правим C#-версию, потом этот файл. Имена функций и
порядок элементов повторяют C#, чтобы перенос правок был механическим.
"""
from __future__ import annotations

from . import webui_kit as k
from .webui_diag import build_diagnostics, build_journal
from .webui_profiles import build_profiles, build_vpn
from .webui_settings import build_settings

# ---------------------------------------------------------------- Главная
SCENARIOS = [
    ("auto", "Просто работает", "Пресет general.bat, обход по умолчанию"),
    ("games", "Игры", "Античит требует TUN — здесь только обход UDP"),
    ("stream", "Стримы", "Стабильный аплоад, QUIC выключен"),
    ("max", "Максимум", "Самый агрессивный пресет"),
    ("browser", "Браузер", "Приоритет HTTPS: QUIC выключен, браузер идёт по TCP 443"),
]


def _service_row(name: str) -> str:
    return k.el(
        k.dot(k.c(k.TEXT_MUTE), 6) + k.m(k.t(name, 12, k.c(k.TEXT_DIM), wrap=False), left=7),
        css_=k.st(display="flex", flex_direction="row", align_items="center", margin="4px 0"),
    )


def _build_speed_card(state) -> str:
    samples = state.speed_samples()
    header = k.card_header("Скорость", "Последние замеры сторожа скорости", None)
    if len(samples) < 2:
        return k.col(0, header, k.small("пока нет замеров — включите обход, сторож замерит скорость автоматически"))
    maximum = max([item[0] for item in samples] + [1])
    count = len(samples)
    points = []
    for index, (mbps, _at) in enumerate(samples):
        x = 0.0 if count == 1 else index / (count - 1) * 100.0
        y = 100.0 - min(100.0, mbps * 100.0 / maximum)
        points.append(f"{x:.2f},{y:.2f}")
    chart = (
        '<svg width="100%" height="56" viewBox="0 0 100 100" preserveAspectRatio="none" '
        'fill="none"><polyline points="{}" stroke="{}" stroke-width="2" stroke-linejoin="round" '
        'vector-effect="non-scaling-stroke"/></svg>'.format(" ".join(points), k.c(k.GREEN))
    )
    host = k.el(chart, css_=k.st(height="56px", overflow="hidden", margin="4px 0"))
    caption = k.small("максимум {} Мбит/с · последний {} Мбит/с ({})".format(
        maximum, samples[0][0], samples[0][1].strftime("%H:%M") if hasattr(samples[0][1], "strftime") else samples[0][1],
    ))
    return k.col(0, header, host, caption)


def _build_scan_card(state) -> str:
    scan = state.scan
    cancel = k.ghost("Остановить", a=k.act("cancel_scan"))
    cancel = k.el(cancel, css_=k.st(flex="0 0 auto"), k="scanCancel")
    if not scan.running:
        cancel = k.el(cancel, css_=k.st(flex="0 0 auto"), k="scanCancel", cls="hidden")
    scan_button = k.button("Подобрать и включить", True, a=k.act("start_scan"), k="scanButtonText")
    buttons = k.row(10, scan_button, cancel)
    auto_switch = k.switch(state.config.auto_scan, a=k.act("cfg_bool", "auto_scan"))
    parts = [
        k.card_header("Подбор пресета",
                      "По очереди включает пресеты, проверяет доступность, меряет пинг и скорость и оставляет лучший",
                      buttons),
        k.row_item("Подбирать при включении обхода", "Сначала подбор, потом включение лучшего пресета", auto_switch),
        k.m(k.small(scan.step_text(), k="scanStep"), top=10),
        k.m(k.progress(scan.percent(), k="scanBar"), top=6, bottom=8),
    ]
    if scan.best_text():
        parts.append(k.body(scan.best_text(), k="scanBest"))
    else:
        parts.append(k.body("", k="scanBest"))
    if scan.running or scan.done:
        parts.append(_scan_results(state))
    else:
        parts.append(k.el("", k="scanResults"))
    return k.col(0, *parts)


def _scan_results(state) -> str:
    scan = state.scan
    rows = []
    for row in scan.results:
        is_best = scan.best and row.preset.lower() == scan.best.lower()
        name_parts = [k.t(row.preset, 12, k.c(k.GREEN) if is_best else k.c(k.TEXT_DIM),
                          weight="semibold" if is_best else None, wrap=False, trim=True)]
        if is_best:
            name_parts.append(k.m(k.badge("лучший", k.c(k.GREEN), k.c(k.GREEN_BG)), left=8))
        name = k.el(k.el("".join(name_parts), css_=k.st(display="flex", flex_direction="row",
                                                         align_items="center", min_width="0")),
                    css_=k.st(display="flex", flex_direction="column", min_width="0"))
        if row.error:
            name += k.t(row.error, 10, k.c(k.RED))
        ok_text = (f"{row.ok} из {row.total}") if row.total > 0 else "—"
        ping_text = (f"{row.ping} мс") if row.ok > 0 else "—"
        if row.ok > 0 and row.runs > 1:
            ping_text += f" · стаб. {round(row.stability * 100)}%"
        speed_text = (f"{row.mbps:.1f} Мбит/с") if row.mbps > 0 else ("—" if row.ok > 0 else "")
        rows.append(
            k.el(
                k.el(name, css_=k.st(min_width="0", overflow="hidden"))
                + k.t(ok_text, 11.5, k.c(k.TEXT_DIM) if row.ok > 0 else k.c(k.TEXT_MUTE), wrap=False)
                + k.t(ping_text, 11.5, k.c(k.TEXT_MUTE), wrap=False)
                + k.t(speed_text, 11.5, k.c(k.TEXT_MUTE), wrap=False),
                css_=k.st(display="grid", grid_template_columns="minmax(0,1fr) 92px 86px 96px",
                          align_items="center", padding="4px 0"),
            )
        )
    return k.el("".join(rows), css_=k.st(display="flex", flex_direction="column"), k="scanResults")


def _build_health_card(state) -> str:
    health = state.health()
    if health["has_data"]:
        score_color = k.c(k.GREEN) if health["score"] >= 60 else (
            k.c(k.AMBER) if health["score"] >= 40 else k.c(k.RED))
        score_text = str(health["score"])
        label_text = health["label"]
        breakdown = health["breakdown"]
    else:
        score_color = k.c(k.TEXT_MUTE)
        score_text = "—"
        label_text = "нет данных"
        breakdown = "Запустите проверку на Главной — оценка появится сразу"
    score = k.t(score_text, 34, score_color, weight="semibold", wrap=False, k="healthScore")
    text = k.el(
        k.t(label_text, 14, k.c(k.TEXT), wrap=False, k="healthLabel")
        + k.t(breakdown, 11.5, k.c(k.TEXT_MUTE), k="healthBreakdown"),
        css_=k.st(display="flex", flex_direction="column"),
    )
    content = k.col(
        0,
        k.card_header("Здоровье соединения",
                      "Одна цифра: доступность, скорость, пинг и стабильность", None),
        k.el(score + k.m(text, left=14, top=2),
             css_=k.st(display="flex", flex_direction="row", align_items="flex-start")),
        k.m(k.t("По дням: " + state.health_days_summary(), 11, k.c(k.TEXT_MUTE), k="healthDays"), top=8),
        k.small("Считается по последним проверкам, замеру скорости и стабильности пресета — без обращения к сети."),
    )
    return k.m(k.card(content, 18), bottom=14)


def _node_card(title: str, status: str, detail: str, active: bool, key: str) -> str:
    color = k.c(k.GREEN) if active else k.c(k.TEXT_MUTE)
    return k.el(
        k.t(title, 13.5, k.c(k.TEXT), weight="semibold", wrap=False)
        + k.m(k.t(status, 12, color, wrap=False, k=key), top=3)
        + k.m(k.t(detail, 10.5, k.c(k.TEXT_MUTE), wrap=False, trim=True), top=2),
        css_=k.st(width="230px", height="92px", border_radius="12px", background=k.c(k.RAISED),
                  border=f"1px solid {k.c(k.BORDER_STRONG)}", padding="10px 14px",
                  display="flex", flex_direction="column"),
    )


def _traffic_card(title: str, lines: list[str], button: bool = True) -> str:
    body = k.t(title, 13, k.c(k.TEXT), weight="semibold", wrap=False)
    for line in lines:
        body += k.m(k.t(line, 10.5, k.c(k.TEXT_MUTE), wrap=True), top=3)
    if button:
        body += k.m(k.ghost("Проверить", a=k.act("run_checks", False)), top=8)
    return k.el(body, css_=k.st(border_radius="12px", background=k.c(k.RAISED),
                                border=f"1px solid {k.c(k.BORDER_STRONG)}", padding="10px 12px"))


def _help_block(state) -> str:
    if not getattr(state, "_diagram_help", False):
        return ""
    return k.m(k.card(k.col(0, k.card_header("Чем отличаются?", "Коротко о путях", None),
                            k.body("Обход DPI — zapret/winws2, трафик идёт напрямую, но разметка "
                                   "мешает провайдеру резать соединение. VPN — локальный SOCKS5 "
                                   "(INCY или Xray), весь трафик уходит через выбранный сервер. "
                                   "TUN нужен играм с античитом; в этой сборке он пока не перенесён.")), 16),
                top=10)


def _check_line(state, name: str) -> tuple[str, bool | None, str]:
    for item in state.checks:
        if str(item.get("name", "")).lower() == name.lower():
            return ("работает" if item.get("ok") else "не работает",
                    bool(item.get("ok")), f"{int(item.get('ms') or 0)} мс")
    return ("не проверено", None, "")


def _path_row(chip: str, node: str, traffic: str) -> str:
    return k.m(k.el(chip + node + traffic, css_=k.st(
        display="grid", grid_template_columns="150px 240px minmax(0,1fr)",
        gap="12px", align_items="center")), bottom=10)


def _build_diagram(state) -> str:
    samples = state.speed_samples()
    speed_text = f"↓ {samples[-1][0]:.1f} Мбит/с" if samples else ""
    active_scenario = str(getattr(state.config, "scenario", "auto") or "auto").lower()
    tabs = k.el("".join(
        k.chip(title, key == active_scenario, a=k.act("apply_scenario", key))
        for key, title, _hint in SCENARIOS
    ), css_=k.st(display="flex", flex_direction="row", gap="8px", flex_wrap="wrap"))

    internet = k.el(
        k.row(8, k.dot(k.c(k.GREEN), 8), k.t("Интернет", 13, k.c(k.TEXT), weight="semibold", wrap=False))
        + k.m(k.t("маршрут по умолчанию", 10.5, k.c(k.TEXT_MUTE)), top=4)
        + k.m(k.t("всё в порядке" if (state.engine_running or state.vpn_running) else "прямой путь", 12,
                  k.c(k.GREEN) if (state.engine_running or state.vpn_running) else k.c(k.TEXT_MUTE)), top=2)
        + (k.m(k.t(speed_text, 10.5, k.c(k.TEXT_MUTE), k="internetSpeed"), top=2) if speed_text else ""),
        css_=k.st(width="170px", border_radius="12px", background=k.c(k.RAISED),
                  border=f"1px solid {k.c(k.BORDER_STRONG)}", padding="10px 12px"),
    )

    bypass_active = state.engine_running
    direct_chip = k.chip("Прямой путь", not bypass_active and not state.vpn_running)
    bypass_chip = k.chip("Выключить обход" if bypass_active else "Включить обход", False,
                         a=k.act("toggle_bypass"), k="bypassChipText", box_k="bypassChip")
    vpn_chip = k.chip("Отключить VPN" if state.vpn_running else "Подключить VPN", False,
                      a=k.act("toggle_vpn"), k="vpnChipText", box_k="vpnChip")
    tg_chip = k.chip("Выключить мост" if state.tg_running else "Включить мост", False,
                     a=k.act("tg_toggle"))
    tun_chip = k.chip("TUN недоступен", False)

    yt_state, _yt_ok, yt_ms = _check_line(state, "YouTube")
    dc_state, _dc_ok, dc_ms = _check_line(state, "Discord")
    tg_state, _tg_ok, tg_ms = _check_line(state, "Telegram")

    bypass_node = _node_card("Через обход DPI", "включён" if bypass_active else "выключен",
                             f"пресет: {state.config.preset or 'не выбран'}", bypass_active, "bypassState")
    vpn_node = _node_card("Через VPN", f"подключён · {state.vpn_provider}" if state.vpn_running else "отключён",
                          f"SOCKS5 127.0.0.1:{state.vpn_port}", state.vpn_running, "vpnState")
    tg_node = _node_card("tg-ws-proxy", f"порт 127.0.0.1:{state.tg_port}" if state.tg_running else "остановлен",
                         "MTProto-мост для Telegram", state.tg_running, "tgState")
    direct_node = _node_card("Напрямую", "без обхода", "трафик идёт как есть", False, "directState")
    tun_node = _node_card("TUN", "не поддерживается", "нужен wintun + tun2socks", False, "tunState")

    rows = (
        _path_row(direct_chip, direct_node,
                  _traffic_card("Остальные сайты", ["прямой путь", "без обхода и VPN"],
                                button=False))
        + _path_row(bypass_chip, bypass_node,
                    _traffic_card("YouTube и Discord", [
                        f"YouTube: {yt_state}" + (f" · {yt_ms}" if yt_ms else ""),
                        f"Discord: {dc_state}" + (f" · {dc_ms}" if dc_ms else ""),
                    ]))
        + _path_row(vpn_chip, vpn_node,
                    _traffic_card("Заблокированные сайты", [
                        f"через {state.vpn_provider or 'VPN'}" if state.vpn_running else "VPN отключён",
                        "игры с античитом — только TUN",
                    ]))
        + _path_row(tg_chip, tg_node,
                    _traffic_card("Telegram", [
                        f"{tg_state}" + (f" · {tg_ms}" if tg_ms else ""),
                        "локальный MTProto-прокси",
                    ]))
        + _path_row(tun_chip, tun_node,
                    _traffic_card("Игры с античитом", ["TUN пока не перенесён", "используйте INCY/Xray"], button=False))
    )

    status = k.el(
        k.t("настройки правлены вручную", 11, k.c(k.TEXT_MUTE), wrap=False)
        + k.m(k.ghost("Проверить всё", a=k.act("run_checks", False)), left=10),
        css_=k.st(display="flex", flex_direction="row", align_items="center"),
    )
    content = k.col(
        0,
        k.card_header("Схема подключения", "чип на линии переключает путь",
                      k.ghost("Чем отличаются?", a=k.act("show_diagram_help"))),
        k.m(tabs, bottom=8),
        k.m(status, bottom=10),
        k.el(internet + k.m(k.small("Слева — интернет, справа — куда идёт трафик"), left=14),
             css_=k.st(display="flex", flex_direction="row", align_items="center")),
        k.m(k.el(rows, css_=k.st(display="flex", flex_direction="column")), top=8),
        _help_block(state),
    )
    return k.m(k.card(content, 18), bottom=14)


def _build_checks_card(state) -> str:
    buttons = k.row(
        0,
        k.m(k.ghost("Только Discord", a=k.act("run_checks", True)), left=8),
        k.button("Проверить всё", True, a=k.act("run_checks", False)),
    )
    rows = []
    for item in state.checks:
        detail = "доступно" if item["ok"] else k.cause_text(item.get("cause"), item.get("error"))
        if item["ok"] and item.get("error"):
            detail = "доступно · " + item["error"]
        if not item["ok"]:
            error = item.get("error") or ""
            if len(error) > 80:
                error = error[:80] + "…"
            detail = k.cause_text(item.get("cause"), None) if not error else (
                k.cause_text(item.get("cause"), None) + " · " + error)
        text = k.el(
            k.t(item["name"], 12.5, k.c(k.TEXT), weight="semibold", wrap=False)
            + k.t(detail, 10.5, k.c(k.TEXT_MUTE) if item["ok"] else k.c(k.RED)),
            css_=k.st(display="flex", flex_direction="column", min_width="0"),
        )
        rows.append(
            k.el(
                k.m(k.dot(k.c(k.GREEN) if item["ok"] else k.c(k.RED), 8), right=8)
                + text
                + k.t("{} мс".format(item["ms"]), 11, k.c(k.TEXT_MUTE), wrap=False),
                css_=k.st(display="grid", grid_template_columns="auto minmax(0,1fr) auto",
                          align_items="center", gap="0", padding="5px 0"),
            )
        )
    content = k.col(
        0,
        k.card_header("Проверки",
                      "YouTube, Discord, Google, голос по UDP и задержка по каждой цели", buttons),
        k.m(k.t(state.checks_hint(), 11.5, k.c(k.TEXT_MUTE), k="resultsHint"), bottom=8),
        k.el("".join(rows), css_=k.st(display="flex", flex_direction="column"), k="checksResults"),
    )
    return k.card(content, 18)


def _scenario_row(state, key: str, title: str, hint: str) -> str:
    active = state.config.scenario.lower() == key.lower()
    return k.el(
        k.t(title, 12.5, k.c(k.TEXT) if active else k.c(k.TEXT_DIM), weight="semibold", wrap=False)
        + k.t(hint, 10.5, k.c(k.TEXT_MUTE)),
        css_=k.st(padding="8px 10px", border_radius="9px", margin="1px 0",
                  background=k.c(k.SELECTED) if active else "transparent"),
        cls="click" if active else "click hov",
        a=k.act("apply_scenario", key),
    )


def _build_scenarios(state) -> str:
    content = k.col(
        0,
        k.card_header("Сценарии", "Быстрые наборы под задачу", None),
        *[_scenario_row(state, key, title, hint) for key, title, hint in SCENARIOS],
    )
    return k.card(content, 18)


def _build_tips() -> str:
    content = k.col(
        0,
        k.card_header("Подсказка", None, None),
        k.body("Если YouTube не открывается — включите обход DPI. Если не работает Discord-голос — "
               "проверьте профиль «Голос Discord» и пресет с UDP."),
        k.spacer(8),
        k.body("VPN нужен для игр с античитом и стримов из OBS: античиты не уживаются с WinDivert."),
    )
    return k.card(content, 18)


def build_dashboard(state) -> str:
    return k.col(
        0,
        _build_diagram(state),
        _build_health_card(state),
        k.m(_build_checks_card(state), bottom=14),
        k.m(k.card(_build_scan_card(state), 18), top=14),
        k.m(k.card(_build_speed_card(state), 18), top=14),
    )


BUILDERS = {
    "home": build_dashboard,
    "profiles": build_profiles,
    "vpn": build_vpn,
    "diagnostics": build_diagnostics,
    "journal": build_journal,
    "settings": build_settings,
}
