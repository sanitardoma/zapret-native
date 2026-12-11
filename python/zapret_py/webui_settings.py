"""Экран «Настройки»: порт SettingsScreen из Screens.cs.

Порядок секций и строк повторяет C#; действия — имена методов Api (act_*).
"""
from __future__ import annotations

from . import browserproxy
from . import webui_kit as k


def _switch_row(title: str, hint: str | None, value: bool, act_name: str, key: str) -> str:
    return k.row_item(title, hint, k.switch(value, a=k.act(act_name, key)))


def _input(value: str, key: str, *, width: float | None = None, multiline: bool = False,
           password: bool = False) -> str:
    return k.text_input(str(value), name=key, width=width, multiline=multiline, password=password)


def _picker(options: list[str], index: int, key: str, *, width: float = 190) -> str:
    return k.picker(options, index, a=k.act("cfg_pick", key), width=width)


def _section(title: str, hint: str | None, content: str) -> str:
    return k.m(k.card(k.col(0, k.card_header(title, hint, None), content), 18), bottom=14)


def build_settings(state) -> str:
    sections = [
        _section("Соединение", "Какой путь использовать по умолчанию", _mode_rows(state)),
        _section("Обход DPI", "Папка zapret и пресет", _bypass_rows(state)),
        _section("Стабильность", "Поведение при сбоях и завершении", _stability_rows(state)),
        _section("Сеть и автоматизация", "TLS, QUIC, скорость, расписание, телефон", _automation_rows(state)),
        _section("Безопасность и защита", "Откат, античит, пароль прокси, клавиши, домены", _security_rows(state)),
        _section("Интерфейс", "Тема и поведение окна", _interface_rows(state)),
        _section("Автозапуск", "Старт вместе с Windows", _autostart_rows(state)),
        _section("Программа", "Версия и файлы", _program_rows(state)),
        _section("Расширенные", "VPN, Telegram и данные", _advanced_rows(state)),
    ]
    search = k.el(
        '<input id="settings-search" type="text" autocomplete="off" '
        'placeholder="Поиск по настройкам" '
        'style="width:100%;box-sizing:border-box;background:' + k.c(k.RAISED) +
        ';border:1px solid ' + k.c(k.BORDER) + ';border-radius:10px;padding:10px 12px;color:' +
        k.c(k.TEXT) + ';font-size:13px;outline:none">',
        css_=k.st(margin="0 0 12px 0"),
    )
    wrapped = ["<div data-settings-section>" + section + "</div>" for section in sections]
    return k.col(0, search, *wrapped)


def _mode_rows(state) -> str:
    modes = ["Обход DPI", "VPN", "Обход + VPN", "Прямой путь"]
    index = {"dpi": 0, "vpn": 1, "hybrid": 2, "direct": 3}.get(str(state.config.mode), 0)
    return k.col(
        0,
        k.segment(modes, index, a=k.act("cfg_segment", "mode")),
        k.spacer(10),
        k.small("Режим — это подсказка для сценариев; фактическое состояние показывают кнопки на Главной."),
    )


def _bypass_rows(state) -> str:
    presets = state.preset_options
    index = state.preset_index
    parts = [
        k.row_item("Папка zapret", "Где лежат winws2.exe, lua и lists",
                   k.row(8, k.ghost("Выбрать", a=k.act("choose_zapret_dir")),
                         k.ghost("Проверить", a=k.act("check_zapret")))),
        k.spacer(8),
        _input(state.config.zapret_dir, "zapret_dir"),
        k.m(k.col(0,
                  k.small("winws2 найден" if state.zapret_installed else
                          "winws2 не найден — проверьте папку"),
                  k.small("WinDivert.dll на месте" if state.windivert_present else
                          "WinDivert.dll не найден рядом с winws"),
                  k.small("Драйвер WinDivert: " + state.driver_state)), top=8),
    ]
    if not presets:
        parts.append(k.spacer(10))
        parts.append(k.row_item("Пресет обхода",
                                "В папке zapret нет .bat-пресетов — проверьте путь выше", None))
        return k.col(0, *parts)
    parts.append(k.spacer(10))
    parts.append(k.row_item("Пресет обхода", "Список .bat из папки zapret",
                            k.row(8, _picker(presets, index, "preset", width=190),
                                  k.ghost("Пересканировать", a=k.act("rescan_presets")))))
    parts.append(k.spacer(6))
    parts.append(_switch_row("Блокировать QUIC для браузеров", None, state.config.quic,
                             "set_quic", "quic"))
    parts.append(_switch_row("Discord: обход UDP", None, state.config.discord_udp,
                             "cfg_bool", "discord_udp"))
    parts.append(_switch_row("Сайты .ru/.su/.рф — напрямую", None, state.config.ru_direct,
                             "cfg_bool", "ru_direct"))
    parts.append(k.spacer(12))
    parts.append(_switch_row("Подбирать лучший пресет при включении", None, state.config.auto_scan,
                             "cfg_bool", "auto_scan"))
    parts.append(k.row_item("Прогонов на пресет", "Больше прогонов — надёжнее выбор, но дольше скан",
                            _picker(["1", "2", "3"], max(0, min(2, state.config.scan_runs - 1)),
                                    "scan_runs", width=120)))
    parts.append(k.spacer(8))
    candidates = ["4", "6", "10", "Все"]
    count_index = 1
    if state.config.scan_candidates == 4:
        count_index = 0
    elif state.config.scan_candidates == 10:
        count_index = 2
    elif state.config.scan_candidates <= 0:
        count_index = 3
    parts.append(k.row_item("Пресетов на подбор", "Сколько кандидатов проверять перед выбором",
                            _picker(candidates, count_index, "scan_candidates", width=120)))
    parts.append(k.spacer(8))
    parts.append(k.row_item("Тест скорости", "Адрес, отдающий поток данных для замера", None))
    parts.append(_input(state.config.speed_test_url, "speed_test_url"))
    return k.col(0, *parts)


def _stability_rows(state) -> str:
    timeouts = ["4", "6", "8", "12"]
    timeout_values = [4, 6, 8, 12]
    timeout_index = timeout_values.index(state.config.check_timeout) if state.config.check_timeout in timeout_values else 1
    return k.col(
        0,
        _switch_row("Останавливать обход и VPN при выходе", None, state.config.stop_on_exit,
                    "cfg_bool", "stop_on_exit"),
        _switch_row("Kill switch: блокировать трафик, если обход упал", None,
                    state.config.kill_switch, "cfg_bool", "kill_switch"),
        k.row_item("Браузерный VPN (PAC)", "Выбранные сайты идут через INCY, остальное — напрямую",
               k.picker(browserproxy.TITLES,
                        browserproxy.MODES.index(state.config.browser_vpn_mode)
                        if state.config.browser_vpn_mode in browserproxy.MODES else 0,
                        a=k.act("browser_vpn", state.config.browser_vpn_mode))),
    k.row_item("Список сайтов для браузерного VPN", None,
               k.ghost("Открыть список", a=k.act("browser_list"))),
    _switch_row("Голос Discord в браузерном режиме", None, state.config.browser_voice,
                "cfg_bool", "browser_voice"),
    _switch_row("Автопилот здоровья", "Возвращает доверенный пресет, если здоровье долго низкое",
                state.config.autopilot, "cfg_bool", "autopilot"),
    _switch_row("Следить за winws2 и перезапускать", None, state.config.watchdog,
                    "cfg_bool", "watchdog"),
        k.row_item("Таймаут проверки", "Сколько ждать ответа в одной попытке",
                   _picker(timeouts, timeout_index, "check_timeout", width=120)),
        k.row_item("Повторы проверки", "Одиночный сбой не должен портить оценку",
                   _picker(["1", "2", "3"], max(0, min(2, state.config.check_attempts - 1)),
                           "check_attempts", width=120)),
        _switch_row("Системный прокси на SOCKS INCY", None, state.config.system_proxy,
                    "set_system_proxy", "system_proxy"),
        k.spacer(8),
        k.small("Прокси пригодится программам, которые не умеют SOCKS. Прежние настройки "
                "сохраняются и возвращаются при выключении."),
    )


def _automation_rows(state) -> str:
    tls_index = {"12": 0, "13": 1, "auto": 2}.get(str(state.config.tls_mode), 0)
    minutes = ["5", "10", "20", "30"]
    minutes_index = minutes.index(str(state.config.speed_watch_minutes)) if str(
        state.config.speed_watch_minutes) in minutes else 1
    parts = [
        k.row_item("Профиль TLS", "1.2 работает там, где DPI режет 1.3 (Discord)",
                   _picker(["TLS 1.2", "TLS 1.3", "авто (1.2 → 1.3)"], tls_index, "tls_mode",
                           width=170)),
        _switch_row("QUIC-блок и для Discord", None, state.config.quic_discord, "cfg_bool",
                    "quic_discord"),
        _switch_row("Перезапускать Discord после смены пресета", None,
                    state.config.restart_discord_on_switch, "cfg_bool", "restart_discord_on_switch"),
        _switch_row("Сторож скорости", None, state.config.speed_watch, "cfg_bool", "speed_watch"),
        k.row_item("Интервал замера", "Как часто проверять скорость",
                   _picker(minutes, minutes_index, "speed_watch_minutes", width=110)),
        k.row_item("Порог скорости", "Мбит/с, ниже — искать пресет заново",
                   _input(state.config.speed_watch_min_mbps, "speed_watch_min_mbps", width=90)),
        _switch_row("Расписание", "Включать и выключать обход по времени",
                    state.config.schedule_enabled, "cfg_bool", "schedule_enabled"),
        k.row_item("Включить / выключить", "Время ЧЧ:ММ",
                   k.row(8, _input(state.config.schedule_on, "schedule_on", width=80),
                         _input(state.config.schedule_off, "schedule_off", width=80))),
        _switch_row("Горячие клавиши",
                    "Ctrl+Alt+Z обход, Ctrl+Alt+V VPN, Ctrl+Alt+D Discord",
                    state.config.hotkeys, "set_hotkeys", "hotkeys"),
        k.spacer(10),
        k.small("Сеть: " + state.network_name),
        _switch_row("Свой пресет для каждой сети", None, state.config.net_profiles_enabled,
                    "cfg_bool", "net_profiles_enabled"),
        k.row_item("Запомнить пресет для этой сети", "При подключении к ней пресет переключится сам",
                   k.ghost("Запомнить", a=k.act("remember_network"))),
        _switch_row("LAN-прокси для телефона", "HTTP-прокси поверх обхода: " + state.lan_address,
                    state.lan_running if state.config.lan_enabled else False,
                    "toggle_lan", "lan_enabled"),
        k.row_item("Порт LAN-прокси", "По умолчанию 10809",
                   _input(state.config.lan_port, "lan_port", width=90)),
        k.row_item("Логин и пароль", "Логин и пароль для телефона",
                   k.row(8, _input(state.config.lan_user, "lan_user", width=140),
                         _input(state.lan_password, "lan_password", width=140, password=True))),
        k.spacer(10),
        k.small("IPv6: " + state.ipv6_state),
        k.row_item("IPv6", "Иногда провайдер отдаёт IPv6, который ломает обход",
                   k.ghost("Выключить / включить", a=k.act("toggle_ipv6"))),
        k.row_item("Прямой запуск winws2", "Без .bat: видна командная строка и вывод движка",
                   k.switch(state.config.direct_winws, a=k.act("cfg_bool", "direct_winws"))),
        k.spacer(8),
        k.row_item("Доп. аргументы winws2", "Добавляются к разобранной команде пресета", None),
        _input(state.config.extra_args, "extra_args"),
        k.spacer(10),
        _switch_row("DNS over HTTPS", f"Windows 11: шифрованный DNS (сейчас: {state.doh_state})",
                    state.doh_state == "включён", "set_doh", "doh"),
        k.spacer(10),
        k.small("Отпечаток сети: {} · известных сетей: {}".format(
            state.fingerprint or "определяется…", len(state.config.fingerprint_presets))),
        _switch_row("Пресет по времени суток", "Переключать пресет по часу, если для него запомнен выбор",
                    state.config.time_of_day_presets, "cfg_bool", "time_of_day_presets"),
        k.ghost("Запомнить пресет для этого часа", a=k.act("remember_hour")),
    ]
    for hour in sorted(state.config.hour_presets):
        parts.append(k.row_item(f"{hour}:00", "пресет: " + state.config.hour_presets[hour],
                                k.ghost("Убрать", a=k.act("remove_hour", hour))))
    parts.append(k.spacer(8))
    parts.append(k.small("Профили сетей: " + ("пока пусто" if not state.config.network_presets else "")))
    for name in sorted(state.config.network_presets):
        parts.append(k.row_item(name, "пресет: " + state.config.network_presets[name],
                                k.ghost("Удалить", a=k.act("remove_network", name))))
    return k.col(0, *parts)


def _security_rows(state) -> str:
    return k.col(
        0,
        _switch_row("Откат при плохом пресете",
                    "Если после смены пресета целей стало заметно меньше — вернуть предыдущий",
                    state.config.rollback_on_worse, "cfg_bool", "rollback_on_worse"),
        _switch_row("Пауза на время античита",
                    "WinDivert конфликтует с FACEIT/Vanguard/EAC — обход приостанавливается",
                    state.config.anti_cheat_pause, "cfg_bool", "anti_cheat_pause"),
        k.row_item("Процессы античитов", "Через запятую", None),
        _input(state.config.anti_cheat_list, "anti_cheat_list"),
        k.spacer(10),
        _switch_row("LAN-прокси: доступ из локальной сети",
                    "По умолчанию только этот компьютер; пароль обязателен",
                    state.config.lan_allow_lan, "set_lan_allow", "lan_allow_lan"),
        k.row_item("Пароль LAN-прокси", "Хранится зашифрованным (DPAPI)",
                   k.row(8, _input(state.lan_password, "lan_password", width=160, password=True),
                         k.ghost("Новый", a=k.act("new_lan_password")))),
        k.spacer(10),
        k.small("Горячие клавиши (Ctrl+Alt+буква)"),
        k.row_item("Обход / VPN / Discord", "Буквы латиницей",
                   k.row(8, _input(state.config.hotkey_bypass, "hotkey_bypass", width=60),
                         _input(state.config.hotkey_vpn, "hotkey_vpn", width=60),
                         _input(state.config.hotkey_discord, "hotkey_discord", width=60))),
        k.spacer(10),
        k.row_item("Второе окно расписания", "Необязательно: ЧЧ:ММ",
                   k.row(8, _input(state.config.schedule_on2, "schedule_on2", width=80),
                         _input(state.config.schedule_off2, "schedule_off2", width=80))),
        k.spacer(10),
        k.row_item("Домен в обход", "Добавить или убрать из list-general-user.txt",
                   k.row(8, k.text_input("", name="domain", width=220),
                         k.ghost("Добавить", a=k.act("add_domain")),
                         k.ghost("Убрать", a=k.act("remove_domain")))),
        k.row_item("MTU", f"{state.config.mtu} байт" if state.config.mtu > 0 else "не определён",
                   k.ghost("Определить", a=k.act("measure_mtu"))),
    )


def _interface_rows(state) -> str:
    return k.col(
        0,
        k.row_item("Язык", "Русский или английский интерфейс",
                   _picker(["Русский", "English"], 1 if state.config.lang == "en" else 0,
                           "lang", width=150)),
        k.row_item("Тема", "Тёмная или светлая",
                   k.segment(["Тёмная", "Светлая"], 0 if state.theme == "dark" else 1,
                             a=k.act("set_theme_segment"))),
        _switch_row("Запускать свёрнутым в трей", None, state.config.start_minimized,
                    "cfg_bool", "start_minimized"),
        _switch_row("Включать обход при старте", None, state.config.start_bypass,
                    "cfg_bool", "start_bypass"),
    )


def _autostart_rows(state) -> str:
    return k.col(
        0,
        k.row_item("Автозапуск",
                   "Задача планировщика с правами администратора — без запроса UAC",
                   k.switch(state.autostart_enabled, a=k.act("set_autostart"))),
        k.row_item("Когда запускать", "При загрузке обход поднимается до входа в Windows",
                   _picker(["при входе в систему", "при загрузке (до входа)"],
                           1 if state.config.autostart_boot else 0, "autostart_boot", width=210)),
        _switch_row("Сторожевая задача",
                    "Раз в 5 минут проверяет, что программа запущена (если её закрыли — откроет снова)",
                    state.config.auto_restart, "cfg_bool", "auto_restart"),
        k.spacer(6),
        k.small("Текущий режим: " + state.autostart_mode_text),
    )


def _program_rows(state) -> str:
    parts = [
        k.row_item("Версия", f"{state.version} · python-сборка", None),
        _switch_row("Проверять обновления программы", "Раз в сутки тихо смотрит манифест",
                    state.config.check_app_updates, "cfg_bool", "check_app_updates"),
        k.row_item("Мастер первого запуска", "Показать заново: папка zapret, драйвер, пресет",
                   k.ghost("Запустить", a=k.act("wizard_reset"))),
        k.row_item("Конфиг", str(state.store.path), k.ghost("Открыть", a=k.act("open_config"))),
        k.row_item("Данные и журнал", str(state.data_dir),
                   k.ghost("Открыть папку", a=k.act("open_data_dir"))),
        k.row_item("История настроек", "Снимки config.json: видно отличия, можно вернуть", None),
    ]
    snapshots = state.snapshots()
    if not snapshots:
        parts.append(k.small("снимков пока нет — они появятся после изменения настроек"))
    else:
        for index, (label, diff) in enumerate(snapshots[:5]):
            parts.append(k.row_item(label, diff, k.ghost("Вернуть", a=k.act("restore_snapshot", index))))
    parts += [
        k.row_item("Экспорт настроек", "Сохранить config.json в выбранный файл",
                   k.ghost("Экспорт", a=k.act("export_config"))),
        k.row_item("Импорт настроек", "Применить config.json и перезапустить программу",
                   k.ghost("Импорт", a=k.act("import_config"))),
    ]
    if state.update_available:
        parts.append(k.row_item("Обновление", "В папке update лежит версия " + state.update_available,
                                k.ghost("Установить", a=k.act("install_update"))))
    else:
        parts.append(k.row_item("Обновления", "Положите ZapretNative.exe в папку update рядом с программой",
                                k.ghost("Открыть папку", a=k.act("open_base_dir"))))
    parts += [
        k.spacer(8),
        k.row_item("Автообновление", "JSON-манифест: version, url, sha256",
                   k.ghost("Проверить", a=k.act("check_updates"))),
        _input(state.config.update_manifest_url, "update_manifest_url"),
        k.spacer(8),
        k.row_item("Релизы", "Страница с версиями",
                   k.ghost("Открыть", a=k.act("open_releases"))),
    ]
    return k.col(0, *parts)


def _advanced_rows(state) -> str:
    return k.col(
        0,
        k.row_item("INCY (VPN)", "Путь к incy.exe",
                   k.ghost("Выбрать", a=k.act("choose_incy_exe"))),
        _input(state.incy_exe, "incy_exe"),
        k.small("incy.exe найден" if state.incy_installed else
                "incy.exe не найден — VPN и системный прокси не заработают"),
        k.spacer(8),
        k.row_item("Порт SOCKS5", "По умолчанию 10808",
                   _input(state.config.incy_port, "incy_port", width=120)),
        k.spacer(8),
        k.row_item("tg-ws-proxy", "Путь к TgWsProxy_windows.exe",
                   k.row(8, k.ghost("Выбрать", a=k.act("choose_tg_exe")),
                         k.ghost("Скачать заново" if state.tg_configured else "Скачать",
                                 a=k.act("tg_download")))),
        _input(state.config.tg_exe, "tg_exe"),
        k.spacer(8),
        k.row_item("Порт Telegram-моста", "По умолчанию 1443",
                   _input(state.config.tg_port, "tg_port", width=90)),
        k.spacer(8),
        k.row_item("Аргументы tg-ws-proxy", "Передаются при запуске (необязательно)", None),
        _input(state.config.tg_args, "tg_args"),
        k.spacer(8),
        k.row_item("Ссылка Telegram", "tg://proxy?… — ловится из вывода или вставляется вручную", None),
        _input(state.config.tg_link, "tg_link"),
        _switch_row("Запускать мост при старте", None, state.config.tg_auto_start,
                    "cfg_bool", "tg_auto_start"),
        _switch_row("Перезапускать мост при падении", None, state.config.tg_watchdog,
                    "cfg_bool", "tg_watchdog"),
    )
