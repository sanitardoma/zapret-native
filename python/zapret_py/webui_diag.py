"""Экраны «Диагностика» и «Журнал»: разметка и классы как в bypass-tray.

Диагностика — тулбар, карточка состояния (`.diag-summary`) и список проверок
`.diag-item` (иконка, заголовок, пояснение, `.fact`, кнопка исправления).
Журнал — тулбар с чипами и поиском плюс `.card--flush` с `details.journal-item`.
Действия и ключи полей (`data-k`, `data-in`) — прежние.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from . import browserprobe
from . import webui_kit as k

# Склонения по правилам образца: 11–19 → many, иначе по последней цифре.
_PLURAL = {
    "проблема": ("проблема", "проблемы", "проблем"),
    "ошибка": ("ошибка", "ошибки", "ошибок"),
    "предупреждение": ("предупреждение", "предупреждения", "предупреждений"),
}

_LEVELS = {
    "ok": ("ok", "check", "успех"),
    "success": ("ok", "check", "успех"),
    "warn": ("warn", "warn", "предупреждение"),
    "warning": ("warn", "warn", "предупреждение"),
    "error": ("error", "alert", "ошибка"),
}
_INFO = ("info", "info", "информация")

_DIAG_ICONS = {"error": "alert", "warn": "warn"}


def _plural(count: int, forms: tuple[str, str, str]) -> str:
    one, few, many = forms
    value = abs(int(count)) % 100
    if 11 <= value <= 19:
        return many
    value %= 10
    if value == 1:
        return one
    if 2 <= value <= 4:
        return few
    return many


def _flow(*parts: str) -> str:
    return "".join(part for part in parts if part)


# ---------------------------------------------------------------- Диагностика
def _diag_item(tone: str, title: str, detail: str, *, action_label: str = "",
               action: dict | None = None, facts: tuple[str, ...] = ()) -> str:
    """`article.diag-item`: иконка → тело (заголовок, деталь, факты) → кнопка."""
    icon_html = k.icon(_DIAG_ICONS.get(tone, "check"), "icon")
    body = (f'<h3 class="diag-item__title">{k.esc(title)}</h3>'
            f'<div class="diag-item__detail">{k.esc(detail)}</div>')
    if facts:
        chips = "".join(f'<span class="fact">{k.esc(fact)}</span>' for fact in facts)
        body += f'<div class="diag-item__facts">{chips}</div>'
    button = k.button(action_label, a=action) if (action_label and action) else ""
    return (f'<article class="diag-item diag-item--{tone}">'
            f'<span class="diag-item__icon">{icon_html}</span>'
            f'<div class="diag-item__body">{body}</div>{button}</article>')


def _summary(errors: int, warnings: int) -> str:
    """`.diag-summary` — тон, иконка, заголовок и пояснение."""
    total = errors + warnings
    if total == 0:
        return ('<div class="diag-summary diag-summary--ok">'
                f'<span class="diag-summary__icon">{k.icon("check", "icon")}</span>'
                '<div><div class="card__title">Всё в порядке</div>'
                '<div class="inline-note">Проблем не найдено. Проверить сервисы можно '
                'кнопкой «Перепроверить».</div></div></div>')
    tone = "bad" if errors else "warn"
    parts = []
    if errors:
        parts.append(f"{errors} {_plural(errors, _PLURAL['ошибка'])}")
    if warnings:
        parts.append(f"{warnings} {_plural(warnings, _PLURAL['предупреждение'])}")
    return (f'<div class="diag-summary diag-summary--{tone}">'
            f'<span class="diag-summary__icon">'
            f'{k.icon("alert" if errors else "warn", "icon")}</span>'
            f'<div><div class="card__title">{total} '
            f'{_plural(total, _PLURAL["проблема"])}</div>'
            f'<div class="inline-note">{k.esc(" · ".join(parts) or "требуют внимания")}'
            '</div></div></div>')


def _toolbar() -> str:
    return k.toolbar(
        k.button("Перепроверить", primary=True, icon_name="refresh", a=k.act("reload")),
        k.button("Перезапустить Discord", a=k.act("restart_discord")),
        k.button("Discord через VPN", a=k.act("check_discord_route")),
        k.button("Остановить обход", a=k.act("stop_bypass")),
        k.button("Папка данных", a=k.act("open_data_dir")),
        k.button("Собрать отчёт", a=k.act("support_report")),
    )


def build_diagnostics(state) -> str:
    rows: list[tuple[str, str]] = []

    def add(tone: str, title: str, detail: str, label: str = "",
            action: dict | None = None, facts: tuple[str, ...] = ()) -> None:
        if tone in ("error", "warn") and not facts:
            facts = ("требует внимания",)
        rows.append((tone, _diag_item(tone, title, detail, action_label=label,
                                      action=action, facts=facts)))

    admin = bool(state.elevated)
    if getattr(state, "safe_mode_run", False):
        add("error", "Безопасный режим",
            "обход отключён после серии падений — перезапустите программу")
    add("info" if admin else "error", "Права администратора",
        "есть" if admin else "нет — обход не сможет запустить драйвер",
        "" if admin else "Запустить от имени администратора",
        k.act("restart_elevated") if not admin else None,
        ("есть",) if admin else ("нет прав",))

    snapshot = state.journal.snapshot()
    errors = sum(1 for _stamp, level, _text in snapshot if str(level).lower() == "error")
    warnings = sum(1 for _stamp, level, _text in snapshot if str(level).lower() == "warn")
    add("error" if errors else ("warn" if warnings else "info"), "Ошибки за сеанс",
        f"{errors} ошибок, {warnings} предупреждений", "Открыть журнал",
        k.act("nav_journal"))

    installed = bool(state.zapret_installed)
    add("info" if installed else "error", "Zapret",
        state.zapret_dir or "папка не найдена: " + str(state.zapret_dir),
        "Выбрать папку", k.act("go_settings"))

    add("info" if state.windivert_present else "warn", "WinDivert.dll",
        "на месте" if state.windivert_present else "файл не найден рядом с winws")

    presets = int(state.presets_count)
    add("info" if presets else "warn", "Пресеты",
        "{} шт., активный: {}".format(presets, state.config.preset or "не выбран")
        if presets else "не найдены", "Пересканировать", k.act("rescan_presets"))

    vpn_info = state.vpn_info
    provider = str(vpn_info.get("provider") or "не выбран")
    address = state.vpn_address or str(vpn_info.get("note") or "адрес неизвестен")
    add("info" if vpn_info.get("running") else "warn", "VPN-клиент",
        f"{provider} · {address}",
        "Открыть клиент" if vpn_info.get("running") else "Выбрать",
        k.act("vpn_open_client") if vpn_info.get("running") else k.act("go_settings"))
    add("info" if vpn_info.get("running") else "warn", "Порт VPN",
        f"{vpn_info.get('host') or '127.0.0.1'}:{vpn_info.get('port') or 0} "
        + ("слушает" if vpn_info.get("running") else "не слушает"),
        "Проверить", k.act("vpn_detect"))

    driver = str(state.driver_state)
    add("info" if driver.upper() == "RUNNING" else "warn", "Драйвер WinDivert", driver,
        facts=(driver,) if driver else ())

    # Проверки сети кэшируются в UiState и обновляются в фоне: экран
    # открывается сразу, строки дозаполняются после ответа PowerShell.
    dns_ok, system_dns_text = state.system_dns_state
    add("info" if dns_ok else "warn", "Системный DNS", system_dns_text)

    dns_text = state.dns_verdict_text
    pending = dns_text in ("не проверялось", "проверяется…")
    add("info" if (pending or "DoH включён" in dns_text) else "warn", "DNS-утечка", dns_text)

    ipv6_text = state.ipv6_verdict_text
    add("warn" if "мимо" in ipv6_text else "info", "IPv6-утечка", ipv6_text)

    add("info" if state.browser_probe_ok else "warn", "Проверка браузера",
        browserprobe.summary(), "Проверить браузер", k.act("browser_probe"))

    best = getattr(state.config, "best_presets", None) or {}
    network = state.network_name if state.network_name != "неизвестно" else ""
    if network and best.get(network):
        add("info", "Лучший пресет для сети «" + network + "»", best[network],
            "Применить", k.act("apply_best_preset"))

    target = state.autostart_target_text
    if target:
        stale = not __import__("pathlib").Path(target.strip('" ')).exists()
        add("warn" if stale else "info", "Автозапуск", target,
            "Починить" if stale else "", k.act("autostart_repair") if stale else None)

    if state.killswitch_active:
        add("warn", "Kill switch", "активен — трафик заблокирован",
            "Снять блокировку", k.act("killswitch_off"))
    else:
        add("info", "Kill switch",
            "готов (включён в настройках)" if state.config.kill_switch
            else "выключен в настройках")

    foreign = int(state.foreign_count)
    add("warn" if foreign > 0 else "info", "Чужие winws",
        f"{foreign} шт. вне папки zapret — не трогаем" if foreign > 0 else "не найдены")

    bypass = bool(state.engine.running)
    add("info", "Обход DPI",
        "запускается…" if state.scan.running else (
            f"запущен (PID {state.engine.our_pid()})" if bypass else "остановлен"),
        "Остановить" if bypass else "", k.act("stop_bypass") if bypass else None)

    add("info", "Сторожевой таймер",
        f"включён, не более {state.config.watchdog_restarts} перезапусков"
        if state.config.watchdog else "выключен", "Настройки", k.act("go_settings"))

    add("info", "Блокировка QUIC",
        "включена для браузеров (UDP 443)" if state.config.quic else "выключена",
        "Настройки", k.act("go_settings"))

    add("info", "Системный прокси",
        f"включён: {state.vpn_address or 'адрес не выбран'}" if state.config.system_proxy
        else "выключен", "Настройки", k.act("go_settings"))

    add("warn" if state.save_failed else "info", "Сохранение настроек",
        "последняя запись не удалась" if state.save_failed else "в порядке")

    autostart = bool(state.autostart_enabled)
    add("info", "Автозапуск",
        "включён (без прав)" if autostart else "выключен",
        "Открыть настройки", k.act("go_settings"))

    diagnosis = state.diagnosis
    add("info", "Диагноз DPI",
        diagnosis["summary"] if diagnosis else
        "ещё не запускался — покажет, что именно блокирует провайдер",
        "Диагностировать", k.act("diagnose"))
    if diagnosis:
        add("info", "Рекомендация", diagnosis["recommendation"])
        for item in diagnosis["rows"]:
            add("info" if item["ok"] else "warn", item["name"],
                item["verdict"] + (" · {} мс".format(item["ms"]) if item["ms"] > 0 else ""))

    add("info", "Плохо работает",
        "Собрать отчёт: здоровье, диагноз, журнал, конфиг без секретов",
        "Собрать", k.act("problem_report"))
    add("info", "Чёрный ящик", "Журнал и состояние за последние минуты в один файл",
        "Сохранить", k.act("blackbox"))
    add("info", "Конфликты", state.conflicts_text())
    add("info" if state.ipset_ok else "warn", "ipset", state.ipset_text,
        "" if state.ipset_ok else "Восстановить",
        None if state.ipset_ok else k.act("restore_ipset"))
    add("info", "MTU", f"{state.config.mtu} байт" if state.config.mtu > 0
        else "не определён", "Определить", k.act("measure_mtu"))
    add("info", "Отчёт диагностики", "Файл с конфигом (без секретов) и журналом",
        "Сохранить", k.act("export_diagnostics"))

    add("warn" if state.zapret_outdated else "info", "Версия zapret",
        "локально {}".format(state.zapret_local_version or "неизвестно")
        + (", на GitHub " + state.zapret_latest_version
           if state.zapret_latest_version else ""),
        "Проверить", k.act("check_zapret_version"))
    add("info", "Профиль TLS", state.tls_title, "Настройки", k.act("go_settings"))
    add("info", "Сеть", f"{state.network_name} · DoH {state.doh_state}")
    add("info", "LAN-прокси", state.lan_address if state.lan_running else "выключен",
        "Настройки", k.act("go_settings"))
    add("info", "Командная строка пресета", "winws2 и аргументы текущего пресета",
        "Показать", k.act("show_command"))
    add("info", "Вывод winws2",
        "есть строки (см. журнал)" if state.winws_output else "пока пусто",
        "Показать", k.act("show_winws_output"))
    add("info", "TUN", state.tun_text, "Настройки", k.act("go_settings"))
    if hasattr(state, "refilter_status_text"):
        add("info", "Re:filter", state.refilter_status_text(),
            "Проверить", k.act("refilter_check"))
    add("info", "Обновление zapret", "Скачать последний релиз с GitHub и переключиться",
        "Обновить", k.act("update_zapret"))
    add("info", "Настройки", str(state.store.path), "Открыть файл", k.act("open_config"))

    errors_total = sum(1 for tone, _html in rows if tone == "error")
    warnings_total = sum(1 for tone, _html in rows if tone == "warn")

    summary_card = k.card(
        k.card_head("Состояние", "Проверки выполняются офлайн, без интернета"),
        _summary(errors_total, warnings_total))

    help_card = k.accordion("Как читать диагностику и что делать", (
        '<ul class="help-list">'
        '<li>Строки с красным значком — ошибки, из-за которых функция не работает; '
        'жёлтые — предупреждения, которые стоит исправить. Зелёные и синие — норма.</li>'
        '<li>У каждой проблемы есть короткая причина и кнопка действия: например, '
        '«Запустить от имени администратора», «Выбрать папку» или «Проверить».</li>'
        '<li>Если сомневаетесь — нажмите «Собрать отчёт»: он сохранит настройки без '
        'секретов, журнал и диагностику. Личные данные в отчёт не попадают.</li>'
        '<li>Частые причины: нет прав администратора (не запустится WinDivert), не '
        'указана папка zapret, нет пресета, VPN-клиент не слушает порт, занят порт '
        'Xray или устарел список Re:filter.</li>'
        '</ul>'), k_section="diagnostics-help")

    if rows:
        listing = k.el("".join(html for _tone, html in rows), cls="diag-list", tag="section",
                       css_=k.st(display="flex", flex_direction="column", gap="16px"))
    else:
        listing = ('<div class="empty">' + k.icon("check", "icon")
                   + '<span class="empty__title">Всё в порядке</span>'
                   '<span class="inline-note">Проблем не найдено — ничего делать не нужно.'
                   "</span></div>")

    note_card = k.card(
        '<p class="inline-note">Discord идёт напрямую, если системный прокси и TUN '
        "выключены. Включите «Системный прокси» в настройках или TUN — трафик пойдёт "
        "через выбранный VPN-клиент (Xray, INCY или сторонний). Если через VPN Discord "
        "всё равно недоступен, выходной узел не пускает Cloudflare — смените сервер.</p>")

    history = state.scan_history_rows()
    history_card = ""
    if history:
        lines = [k.status(preset, text) for preset, text in history]
        history_card = k.card(
            k.card_head("История подборов", "Последние автоматические переборы пресетов"),
            k.col(6, *lines))

    return _flow(_toolbar(), summary_card, help_card, listing, note_card, history_card)


# ---------------------------------------------------------------- Журнал
def _relative(stamp: str) -> str:
    """`сегодня, 18:12` / `вчера, 09:40` / `04.12, 18:12` / `04.12.2025, 18:12`."""
    try:
        moment = datetime.strptime(str(stamp), "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return str(stamp or "")
    now = datetime.now()
    clock = moment.strftime("%H:%M")
    if moment.date() == now.date():
        return f"сегодня, {clock}"
    if moment.date() == (now - timedelta(days=1)).date():
        return f"вчера, {clock}"
    if moment.year == now.year:
        return f"{moment.strftime('%d.%m')}, {clock}"
    return f"{moment.strftime('%d.%m.%Y')}, {clock}"


def _journal_item(stamp: str, level: str, text: str) -> str:
    tone, icon_name, word = _LEVELS.get(str(level).lower(), _INFO)
    body = str(text)
    short = body if len(body) <= 120 else body[:120] + "…"
    return (f'<details class="journal-item journal-item--{tone}">'
            '<summary class="journal-item__summary">'
            f'<span class="journal-item__time">{k.esc(_relative(stamp))}</span>'
            f'{k.icon(icon_name, "icon journal-item__icon")}'
            f'<span class="journal-item__text">{k.esc(short)}</span>'
            f'{k.icon("chevron", "icon icon--sm journal-item__chevron")}'
            "</summary>"
            f'<div class="journal-item__body">{k.esc(body)}'
            f'<div class="journal-item__meta">{k.esc(stamp)} · {k.esc(word)}</div>'
            "</div></details>")


def build_journal(state) -> str:
    index = int(state.journal_filter_index)
    filters = k.chips(
        k.chip("Все", active=index == 0, a=k.act("journal_filter", 0)),
        k.chip("Ошибки", active=index == 1, a=k.act("journal_filter", 1)),
        k.chip("Предупреждения", active=index == 2, a=k.act("journal_filter", 2)),
    )
    toolbar = k.toolbar(
        filters,
        k.search("journal_search", "Поиск по тексту", state.journal_search),
        k.el(state.journal_hint(), cls="inline-note", k="journalHint"),
        k.toolbar_spacer(),
        k.button("Очистить", small=True, outline=True, a=k.act("journal_clear")),
        k.button("Открыть файл", small=True, a=k.act("journal_open")),
    )
    rows = state.journal_rows()
    if rows:
        body = "".join(_journal_item(*row) for row in rows)
    else:
        body = ('<div class="empty">' + k.icon("info", "icon")
                + '<span class="empty__title">Подходящих записей нет</span>'
                '<span class="inline-note">Измените фильтр или очистите поиск.</span></div>')
    listing = k.el(body, cls="card card--flush", tag="section", k="journalList")
    journal_help = k.accordion("Что такое журнал и как его использовать", (
        '<ul class="help-list">'
        '<li>Журнал хранит, что делала программа: включение и выключение обхода, '
        'подбор пресетов, проверки, ошибки VPN/Xray и обновления компонентов.</li>'
        '<li>Фильтр «Ошибки» и «Предупреждения» помогает быстро найти причину сбоя; '
        'поиск ищет по тексту. «Открыть файл» показывает полный журнал в блокноте.</li>'
        '<li>При обращении за помощью нажмите на Главной или в Диагностике «Собрать '
        'отчёт» — туда входит последний журнал без паролей и секретов.</li>'
        '</ul>'), k_section="journal-help")
    return _flow(toolbar, journal_help, listing)
