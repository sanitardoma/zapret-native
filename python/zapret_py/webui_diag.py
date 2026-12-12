"""Экраны «Диагностика» и «Журнал»: порт DiagnosticsScreen и JournalScreen."""
from __future__ import annotations

from . import behaviors, browserprobe, killswitch, netinfo
from . import webui_kit as k


def _row(color: str, title: str, detail: str, action: str | None = None,
         act_name: str | None = None, *, extra: str = "") -> str:
    text = k.el(
        k.t(title, 13, k.c(k.TEXT), weight="semibold", wrap=False)
        + k.t(detail, 11.5, k.c(k.TEXT_MUTE)),
        css_=k.st(display="flex", flex_direction="column", min_width="0"),
    )
    grid = k.el(
        k.m(k.dot(k.c(color), 9), right=10) + text + (
            k.chip(action, False, a=k.act(act_name)) if action and act_name else ""),
        css_=k.st(display="grid", grid_template_columns="auto minmax(0,1fr) auto",
                  align_items="center", padding="6px 0"),
    )
    return grid + extra


def build_diagnostics(state) -> str:
    rows = []
    add = rows.append
    add(k.card_header("Состояние", "Проверки выполняются офлайн, без интернета", None))

    if getattr(state, "safe_mode_run", False):
        add(_row(k.AMBER, "Безопасный режим", "обход отключён после серии падений — перезапустите программу"))
    admin = state.elevated
    add(_row(k.GREEN if admin else k.RED, "Права администратора",
             "есть" if admin else "нет — обход не сможет запустить драйвер",
             None if admin else "Запустить от имени администратора",
             None if admin else "restart_elevated"))

    errors = getattr(state.journal, "errors", 0)
    warnings = getattr(state.journal, "warnings", 0)
    add(_row(k.GREEN if not errors else k.AMBER, "Ошибки за сеанс",
             f"{errors} ошибок, {warnings} предупреждений", "Открыть журнал", "nav_journal"))

    installed = state.zapret_installed
    add(_row(k.GREEN if installed else k.RED, "Zapret",
             state.zapret_dir or "папка не найдена: " + state.zapret_dir,
             "Выбрать папку", "go_settings"))

    add(_row(k.GREEN if state.windivert_present else k.AMBER, "WinDivert.dll",
             "на месте" if state.windivert_present else "файл не найден рядом с winws"))

    presets = state.presets_count
    add(_row(k.GREEN if presets else k.AMBER, "Пресеты",
             "{} шт., активный: {}".format(presets, state.config.preset or "не выбран")
             if presets else "не найдены", "Пересканировать", "rescan_presets"))

    incy = state.incy_installed
    add(_row(k.GREEN if incy else k.AMBER, "INCY (VPN)",
             state.incy_exe if incy else "не найден: " + state.incy_exe,
             "Указать путь", "go_settings"))

    port_open = state.vpn_port_open
    add(_row(k.GREEN if port_open else k.TEXT_MUTE, "Порт VPN",
             "127.0.0.1:{}{}".format(state.incy_port, " слушает" if port_open else " не слушает")))

    driver = state.driver_state
    add(_row(k.GREEN if driver.upper() == "RUNNING" else k.AMBER, "Драйвер WinDivert", driver))

    dns_ok, system_dns_text = netinfo.system_dns()
    add(_row(k.GREEN if dns_ok else k.AMBER, "Системный DNS", system_dns_text))
    dns_text = netinfo.dns_verdict(getattr(state, "doh_state", ""))
    add(_row(k.GREEN if "DoH включён" in dns_text else k.AMBER, "DNS-утечка", dns_text))
    ipv6_text = netinfo.ipv6_verdict(
        bool(getattr(getattr(state, "incy", None), "running", False)))
    add(_row(k.AMBER if "мимо" in ipv6_text else k.TEXT_MUTE, "IPv6-утечка", ipv6_text))
    add(_row(k.GREEN if browserprobe.ok() else k.AMBER, "Проверка браузера",
             browserprobe.summary(), "Проверить браузер", "browser_probe"))
    best = getattr(state.config, "best_presets", None) or {}
    try:
        from .behaviors import network_name

        network = network_name()
    except Exception:  # noqa: BLE001 - имя сети не критично
        network = ""
    if network and best.get(network):
        add(_row(k.GREEN, "Лучший пресет для сети «" + network + "»", best[network],
                 "Применить", "apply_best_preset"))
    target = behaviors.autostart_target()
    if target:
        stale = not __import__("pathlib").Path(target.strip('" ')).exists()
        add(_row(k.AMBER if stale else k.TEXT_MUTE, "Автозапуск", target,
                 "Починить" if stale else None, "autostart_repair" if stale else None))
    if killswitch.active():
        add(_row(k.AMBER, "Kill switch", "активен — трафик заблокирован",
                 "Снять блокировку", "killswitch_off"))
    else:
        add(_row(k.TEXT_MUTE, "Kill switch",
                 "готов (включён в настройках)" if state.config.kill_switch
                 else "выключен в настройках"))

    foreign = state.foreign_count
    add(_row(k.AMBER if foreign > 0 else k.TEXT_MUTE, "Чужие winws",
             f"{foreign} шт. вне папки zapret — не трогаем" if foreign > 0 else "не найдены"))

    bypass = state.engine.running
    add(_row(k.GREEN if bypass else k.TEXT_MUTE, "Обход DPI",
             "запускается…" if state.scan.running else (
                 f"запущен (PID {state.engine.our_pid()})" if bypass else "остановлен"),
             "Остановить" if bypass else None, "stop_bypass" if bypass else None))

    add(_row(k.GREEN if state.config.watchdog else k.TEXT_MUTE, "Сторожевой таймер",
             f"включён, не более {state.config.watchdog_restarts} перезапусков"
             if state.config.watchdog else "выключен", "Настройки", "go_settings"))

    add(_row(k.GREEN if state.config.quic else k.TEXT_MUTE, "Блокировка QUIC",
             "включена для браузеров (UDP 443)" if state.config.quic else "выключена",
             "Настройки", "go_settings"))

    add(_row(k.GREEN if state.config.system_proxy else k.TEXT_MUTE, "Системный прокси",
             f"включён: socks=127.0.0.1:{state.incy_port}" if state.config.system_proxy else "выключен",
             "Настройки", "go_settings"))

    add(_row(k.AMBER if state.save_failed else k.GREEN, "Сохранение настроек",
             "последняя запись не удалась" if state.save_failed else "в порядке"))

    autostart = state.autostart_enabled
    add(_row(k.GREEN if autostart else k.TEXT_MUTE, "Автозапуск",
             "включён (без прав)" if autostart else "выключен", "Открыть настройки", "go_settings"))

    diagnosis = state.diagnosis
    add(_row(k.TEXT_MUTE, "Диагноз DPI",
             diagnosis["summary"] if diagnosis else
             "ещё не запускался — покажет, что именно блокирует провайдер",
             "Диагностировать", "diagnose"))
    extra = ""
    if diagnosis:
        extra = k.m(k.small(diagnosis["recommendation"]), top=2)
        shown = 0
        for item in diagnosis["rows"]:
            if item["ok"] and shown >= 4:
                continue
            extra += _row(k.GREEN if item["ok"] else k.AMBER, item["name"],
                          item["verdict"] + (" · {} мс".format(item["ms"]) if item["ms"] > 0 else ""))
            shown += 1
    add(k.spacer(1))

    add(_row(k.RED, "Плохо работает", "Собрать отчёт: здоровье, диагноз, журнал, конфиг без секретов",
             "Собрать", "problem_report"))
    add(_row(k.TEXT_MUTE, "Чёрный ящик", "Журнал и состояние за последние минуты в один файл",
             "Сохранить", "blackbox"))
    add(_row(k.TEXT_MUTE, "Конфликты", state.conflicts_text()))
    add(_row(k.GREEN, "ipset", state.ipset_text,
             None if state.ipset_ok else "Восстановить", None if state.ipset_ok else "restore_ipset"))
    add(_row(k.TEXT_MUTE, "MTU", f"{state.config.mtu} байт" if state.config.mtu > 0
             else "не определён", "Определить", "measure_mtu"))
    add(_row(k.TEXT_MUTE, "Отчёт диагностики", "Файл с конфигом (без секретов) и журналом",
             "Сохранить", "export_diagnostics"))

    zapret_new = state.zapret_outdated
    add(_row(k.AMBER if zapret_new else k.GREEN, "Версия zapret",
             "локально {}{}".format(state.zapret_local_version or "неизвестно",
                                ", на GitHub " + state.zapret_latest_version
                                if state.zapret_latest_version else ""),
             "Проверить", "check_zapret_version"))
    add(_row(k.TEXT_MUTE, "Профиль TLS", state.tls_title, "Настройки", "go_settings"))
    add(_row(k.TEXT_MUTE, "Сеть", f"{state.network_name} · DoH {state.doh_state}"))
    add(_row(k.GREEN if state.lan_running else k.TEXT_MUTE, "LAN-прокси",
             state.lan_address if state.lan_running else "выключен", "Настройки", "go_settings"))
    add(_row(k.TEXT_MUTE, "Командная строка пресета", "winws2 и аргументы текущего пресета",
             "Показать", "show_command"))
    add(_row(k.TEXT_MUTE, "Вывод winws2",
             "есть строки (см. журнал)" if state.winws_output else "пока пусто",
             "Показать", "show_winws_output"))
    add(_row(k.TEXT_MUTE, "TUN (INCY)", state.tun_text, "Открыть INCY", "open_incy"))
    add(_row(k.AMBER, "Обновление zapret", "Скачать последний релиз с GitHub и переключиться",
             "Обновить", "update_zapret"))
    add(_row(k.TEXT_MUTE, "Настройки", str(state.store.path), "Открыть файл", "open_config"))

    card = k.card(k.col(0, *rows), 18)
    actions = k.el(
        k.row(0,
              k.button("Перепроверить", True, a=k.act("reload")),
              k.m(k.ghost("Перезапустить Discord", a=k.act("restart_discord")), left=10),
              k.m(k.ghost("Проверить Discord через VPN", a=k.act("check_discord_route")), left=10),
              k.m(k.ghost("Остановить обход", a=k.act("stop_bypass")), left=10),
              k.m(k.ghost("Папка данных", a=k.act("open_data_dir")), left=10),
     k.m(k.ghost("Собрать отчёт", a=k.act("support_report")), left=10)),
        css_=k.st(display="flex", flex_direction="row", margin="14px 0 0"),
    )
    parts = [card, actions, k.small(
        "Данные INCY: маршрут Discord идёт через прокси (не direct), системный прокси в Windows выключен, "
        "TUN не включён. Поэтому клиент Discord ходит напрямую — включите «Системный прокси на SOCKS INCY» "
        "или TUN в INCY. Если и через VPN Discord недоступен, выходной узел не пускает Cloudflare — "
        "смените сервер в INCY.")]
    history = state.scan_history_rows()
    if history:
        rows = [k.card_header("История подборов", "Последние автоматические переборы пресетов", None)]
        for preset, text in history:
            rows.append(_row(k.GREEN, preset, text))
            rows.append(k.spacer(1))
        parts.append(k.m(k.card(k.col(0, *rows), 18), top=14))
    return k.col(0, *parts)


def build_journal(state) -> str:
    toolbar = k.el(
        k.segment(["Все", "Ошибки", "Предупреждения"], state.journal_filter_index,
                  a=k.act("journal_filter"))
        + k.m(k.text_input(state.journal_search, name="journal_search", width=240), left=12)
        + k.m(k.ghost("Очистить", a=k.act("journal_clear")), left=12)
        + k.m(k.ghost("Открыть файл", a=k.act("journal_open")), left=8),
        css_=k.st(display="flex", flex_direction="row", align_items="center", margin="0 0 12px"),
    )
    rows = []
    for stamp, level, text in state.journal_rows():
        rows.append(
            k.el(
                k.m(k.t(stamp, 11.5, k.c(k.TEXT_MUTE), wrap=False, family="Consolas, monospace"), right=10)
                + k.m(k.t(level.upper(), 10.5, k.c(state.level_color(level)), weight="semibold",
                          wrap=False, width=52), right=10)
                + k.t(text, 12, k.c(k.TEXT_DIM)),
                css_=k.st(display="grid", grid_template_columns="auto auto minmax(0,1fr)",
                          align_items="start", padding="3px 0"),
            )
        )
    content = k.col(
        0,
        toolbar,
        k.m(k.t(state.journal_hint(), 11.5, k.c(k.TEXT_MUTE), k="journalHint"), bottom=10),
        k.el("".join(rows), css_=k.st(display="flex", flex_direction="column"), k="journalList"),
    )
    return k.card(content, 18)
