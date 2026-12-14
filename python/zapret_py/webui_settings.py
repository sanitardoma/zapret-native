"""Экран «Настройки»: разметка и классы как в bypass-tray (webui/css).

Секции — аккордеоны образца (`.accordion`), внутри — `.field` с `.switch`,
степперами и кнопками. Состав строк, имена действий (`data-a`) и ключи полей
(`data-in`) перенесены из прежнего экрана без изменений.
"""
from __future__ import annotations

from . import browserproxy
from . import webui_kit as k

# Режим — подсказка для сценариев (Api.act_cfg_segment принимает индекс).
MODES = [("dpi", "Обход DPI"), ("vpn", "VPN"), ("hybrid", "Обход + VPN"), ("direct", "Прямой путь")]

SCAN_RUNS = ["1", "2", "3"]
SCAN_CANDIDATES = ["4", "6", "10", "Все"]
CHECK_TIMEOUTS = ["4", "6", "8", "12"]
CHECK_ATTEMPTS = ["1", "2", "3"]
SPEED_MINUTES = ["5", "10", "20", "30"]
TLS_MODES = ["TLS 1.2", "TLS 1.3", "авто (1.2 → 1.3)"]
LANGS = ["Русский", "English"]
AUTOSTART_WHEN = ["при входе в систему", "при загрузке (до входа)"]


# ---------------------------------------------------------------- помощники
def _flow(*parts: str) -> str:
    return "".join(part for part in parts if part)


def _field(label: str, *parts: str, hint: str = "") -> str:
    """`.field` вручную: подпись, произвольные строки и подсказка."""
    head = f'<span class="field__label">{k.esc(label)}</span>' if label else ""
    tail = f'<span class="field__hint">{k.esc(hint)}</span>' if hint else ""
    return f'<div class="field">{head}{_flow(*parts)}{tail}</div>'


def _switch(label: str, on: bool, action: dict, hint: str = "") -> str:
    return k.field("", k.switch(label, on=bool(on), a=action), hint)


def _shift(action: dict, delta: int) -> dict:
    """Действие с добавленным направлением — так работал прежний Ui.Picker."""
    return {"a": action["a"], "args": list(action["args"]) + [delta]}


def _stepper(options: list[str], index: int, action: dict) -> str:
    items = [str(item) for item in options]
    current = items[index] if 0 <= index < len(items) else (items[0] if items else "—")
    return k.row(
        4,
        k.button("‹", small=True, outline=True, a=_shift(action, -1)),
        k.badge(current),
        k.button("›", small=True, outline=True, a=_shift(action, 1)),
    )


def _pick(label: str, options: list[str], index: int, action: dict, hint: str = "") -> str:
    items = [str(item) for item in options]
    return k.field(label, _stepper(items, index, action),
                   hint or ("Варианты: " + " · ".join(items)))


def _buttons(*items: str, hint: str = "") -> str:
    return k.field("", k.row(8, *items), hint)


def _note(text: str) -> str:
    return f'<div class="inline-note">{k.esc(text)}</div>'


def _note_field(text: str) -> str:
    return f'<div class="field">{_note(text)}</div>'


def _kv_field(*pairs: tuple[str, str], label: str = "") -> str:
    rows = _flow(*(k.kv(name, str(value)) for name, value in pairs))
    return _field(label, rows)


def _rows_field(label: str, rows: list[str], hint: str = "") -> str:
    return _field(label, *rows, hint=hint)


# ---------------------------------------------------------------- каркас
def build_settings(state) -> str:
    return _flow(
        _intro(),
        _search(),
        k.accordion("Соединение", _connection(state), open=True, k_section="connection"),
        k.accordion("Обход DPI", _dpi(state), k_section="dpi"),
        k.accordion("Стабильность", _stability(state), k_section="stability"),
        k.accordion("Интерфейс", _interface(state), k_section="ui"),
        k.accordion("Программа", _program(state), k_section="program"),
        k.accordion("Компоненты", _components(state), k_section="components"),
        k.accordion("Расширенные", _advanced(state), k_section="advanced"),
    )


def _intro() -> str:
    return k.card(
        '<p class="inline-note">Сверху — то, что нужно чаще всего. Глубокие параметры '
        "спрятаны в «Расширенных»: туда можно не заходить.</p>",
        k.accordion("Как пользоваться настройками и что где менять", (
            '<ul class="help-list">'
            '<li>Изменения применяются сразу или после «Сохранить» и сохраняются в '
            'config.json. Если что-то пошло не так, внизу «Расширенные» есть история '
            'снимков для восстановления.</li>'
            '<li><b>Соединение</b> — режим маршрутизации и выбор VPN. <b>Обход DPI</b> — '
            'папка zapret, пресет и параметры обхода. <b>Стабильность</b> — сторож '
            'скорости, автопереключение и откат при сбоях.</li>'
            '<li><b>Компоненты</b> — скачивание и обновление zapret, Xray, tg-ws-proxy, '
            'tun2socks и списка Re:filter. <b>Интерфейс</b> — тема, горячие клавиши, язык.</li>'
            '<li>Поиск сверху фильтрует разделы по названию. Если не знаете, что менять — '
            'вернитесь на Главную и нажмите «Подобрать и включить».</li>'
            '</ul>'), k_section="settings-help"),
        cls="settings-intro",
    )


def _search() -> str:
    # JS ищет #settings-search и прячет [data-settings-section] без совпадений.
    return k.toolbar(k.search("settings_search", "Поиск по настройкам",
                              extra='id="settings-search"'))


# ---------------------------------------------------------------- Соединение
def _connection(state) -> str:
    active = {"dpi": 0, "vpn": 1, "hybrid": 2, "direct": 3}.get(str(state.config.mode), 0)
    chips = k.chips(*[
        k.chip(title, active=(index == active), a=k.act("cfg_segment", "mode", index))
        for index, (_value, title) in enumerate(MODES)
    ])
    return _flow(
        k.field("Режим", chips,
                "Режим — это подсказка для сценариев; фактическое состояние показывают "
                "кнопки на Главной."),
        k.field("VPN-клиент", _vpn_chips(state),
                "INCY — не единственный клиент: подойдёт любой локальный SOCKS5/HTTP"),
        k.field("Поиск VPN",
                k.row(8, k.button("Определить VPN", small=True, a=k.act("vpn_detect"))),
                "Ищет запущенные локальные прокси (v2rayN, NekoRay, Clash, "
                "sing-box, Hiddify, Shadowsocks, Outline)"),
        _note_field("Сейчас: " + _vpn_status_text(state)),
    )


def _vpn_chips(state) -> str:
    from . import vpn as vpn_module

    provider = str(getattr(state.config, "vpn_provider", "auto") or "auto").lower()
    return k.chips(*[
        k.chip(title, active=(key == provider), a=k.act("vpn_set_provider", key))
        for key, title in vpn_module.MODES
    ])


def _vpn_status_text(state) -> str:
    info = state.vpn_info
    if not info.get("running"):
        return str(info.get("note") or "не подключён")
    return "{} · {}".format(info.get("provider") or "клиент",
                            state.vpn_address or "")


# ---------------------------------------------------------------- Обход DPI
def _dpi(state) -> str:
    parts = [
        k.field("Папка zapret",
                k.row(8,
                      k.text_input("zapret_dir", str(state.config.zapret_dir), r"C:\zapret"),
                      k.button("Выбрать", small=True, outline=True,
                               a=k.act("choose_zapret_dir")),
                      k.button("Проверить", small=True, a=k.act("check_zapret"))),
                "Где лежат winws2.exe, lua и lists"),
        _kv_field(("winws2", "найден" if state.zapret_installed else "не найден"),
                  ("WinDivert.dll",
                   "на месте" if state.windivert_present else "не найден"),
                  ("драйвер WinDivert", state.driver_state)),
    ]
    presets = [str(item) for item in state.preset_options]
    if presets:
        parts.append(k.field(
            "Пресет обхода",
            k.row(8, _stepper(presets, state.preset_index, k.act("cfg_pick", "preset")),
                  k.button("Пересканировать", small=True, outline=True,
                           a=k.act("rescan_presets"))),
            "Список .bat из папки zapret"))
    else:
        parts.append(k.field(
            "Пресет обхода",
            k.row(8, _note("В папке zapret нет .bat-пресетов — проверьте путь выше"),
                  k.button("Пересканировать", small=True, outline=True,
                           a=k.act("rescan_presets")))))
    count_index = 1
    if state.config.scan_candidates == 4:
        count_index = 0
    elif state.config.scan_candidates == 10:
        count_index = 2
    elif state.config.scan_candidates <= 0:
        count_index = 3
    parts += [
        _switch("Блокировать QUIC для браузеров", state.config.quic,
                k.act("set_quic", "quic")),
        _switch("Discord: обход UDP", state.config.discord_udp,
                k.act("cfg_bool", "discord_udp")),
        _switch("Сайты .ru/.su/.рф — напрямую", state.config.ru_direct,
                k.act("cfg_bool", "ru_direct")),
        _switch("Подбирать лучший пресет при включении", state.config.auto_scan,
                k.act("cfg_bool", "auto_scan")),
        _pick("Прогонов на пресет", SCAN_RUNS, max(0, min(2, state.config.scan_runs - 1)),
              k.act("cfg_pick", "scan_runs"),
              hint="Больше прогонов — надёжнее выбор, но дольше скан"),
        _pick("Пресетов на подбор", SCAN_CANDIDATES, count_index,
              k.act("cfg_pick", "scan_candidates"),
              hint="Сколько кандидатов проверять перед выбором"),
        k.field("Тест скорости",
                k.text_input("speed_test_url", str(state.config.speed_test_url),
                             "https://…/100mb.bin"),
                "Адрес, отдающий поток данных для замера"),
    ]
    return _flow(*parts)


# ---------------------------------------------------------------- Стабильность
def _stability(state) -> str:
    timeouts = [str(item) for item in CHECK_TIMEOUTS]
    timeout_value = str(state.config.check_timeout)
    timeout_index = timeouts.index(timeout_value) if timeout_value in timeouts else 1
    mode = str(state.config.browser_vpn_mode)
    mode_index = browserproxy.MODES.index(mode) if mode in browserproxy.MODES else 0
    mtu = int(state.config.mtu or 0)
    parts = [
        _switch("Останавливать обход и VPN при выходе", state.config.stop_on_exit,
                k.act("cfg_bool", "stop_on_exit")),
        _switch("Kill switch: блокировать трафик, если обход упал", state.config.kill_switch,
                k.act("cfg_bool", "kill_switch")),
        _pick("Браузерный VPN (PAC)", browserproxy.TITLES, mode_index,
              k.act("browser_vpn", mode),
              hint="Выбранные сайты идут через локальный SOCKS5, остальное — напрямую"),
        _buttons(k.button("Открыть список сайтов", small=True, outline=True,
                          a=k.act("browser_list"))),
        _switch("Голос Discord в браузерном режиме", state.config.browser_voice,
                k.act("cfg_bool", "browser_voice")),
        _switch("Автопилот здоровья", state.config.autopilot, k.act("cfg_bool", "autopilot"),
                "Возвращает доверенный пресет, если здоровье долго низкое"),
        _switch("Следить за winws2 и перезапускать", state.config.watchdog,
                k.act("cfg_bool", "watchdog")),
        _pick("Таймаут проверки", timeouts, timeout_index,
              k.act("cfg_pick", "check_timeout"),
              hint="Сколько ждать ответа в одной попытке"),
        _pick("Повторы проверки", CHECK_ATTEMPTS,
              max(0, min(2, state.config.check_attempts - 1)),
              k.act("cfg_pick", "check_attempts"),
              hint="Одиночный сбой не должен портить оценку"),
        _switch("Системный прокси на локальный SOCKS5", state.config.system_proxy,
                k.act("set_system_proxy", "system_proxy"),
                "Прокси пригодится программам, которые не умеют SOCKS. Прежние настройки "
                "сохраняются и возвращаются при выключении."),
        _switch("Откат при плохом пресете", state.config.rollback_on_worse,
                k.act("cfg_bool", "rollback_on_worse"),
                "Если после смены пресета целей стало заметно меньше — вернуть предыдущий"),
        _switch("Пауза на время античита", state.config.anti_cheat_pause,
                k.act("cfg_bool", "anti_cheat_pause"),
                "WinDivert конфликтует с FACEIT/Vanguard/EAC — обход приостанавливается"),
        k.field("Процессы античитов",
                k.text_input("anti_cheat_list", str(state.config.anti_cheat_list),
                             "FACEIT,Vanguard"),
                "Через запятую"),
        _switch("LAN-прокси: доступ из локальной сети", state.config.lan_allow_lan,
                k.act("set_lan_allow", "lan_allow_lan"),
                "По умолчанию только этот компьютер; пароль обязателен"),
        k.field("Пароль LAN-прокси",
                k.row(8, k.text_input("lan_password", state.lan_password, "пароль"),
                      k.button("Новый", small=True, a=k.act("new_lan_password"))),
                "Хранится зашифрованным (DPAPI)"),
        k.field("Горячие клавиши (Ctrl+Alt+буква)",
                k.row(8,
                      k.text_input("hotkey_bypass", str(state.config.hotkey_bypass), "Z"),
                      k.text_input("hotkey_vpn", str(state.config.hotkey_vpn), "V"),
                      k.text_input("hotkey_discord", str(state.config.hotkey_discord), "D")),
                "Буквы латиницей"),
        k.field("Второе окно расписания",
                k.row(8,
                      k.text_input("schedule_on2", str(state.config.schedule_on2), "08:00"),
                      k.text_input("schedule_off2", str(state.config.schedule_off2), "23:00")),
                "Необязательно: ЧЧ:ММ"),
        k.field("Домен в обход",
                k.row(8,
                      k.text_input("domain", "", "example.com"),
                      k.button("Добавить", small=True, a=k.act("add_domain")),
                      k.button("Убрать", small=True, a=k.act("remove_domain"))),
                "Добавить или убрать из list-general-user.txt"),
        _rows_field("MTU", [k.row(8,
                                  k.badge(f"{mtu} байт" if mtu > 0 else "не определён"),
                                  k.button("Определить", small=True,
                                           a=k.act("measure_mtu")))]),
    ]
    return _flow(*parts)


# ---------------------------------------------------------------- Интерфейс
def _interface(state) -> str:
    dark = state.theme != "light"
    return _flow(
        _pick("Язык", LANGS, 1 if state.config.lang == "en" else 0,
              k.act("cfg_pick", "lang"), hint="Русский или английский интерфейс"),
        k.field("Тема",
                k.chips(k.chip("Тёмная", active=dark, a=k.act("set_theme_segment", 0)),
                        k.chip("Светлая", active=not dark, a=k.act("set_theme_segment", 1)))),
        _switch("Запускать свёрнутым в трей", state.config.start_minimized,
                k.act("cfg_bool", "start_minimized")),
        _switch("Включать обход при старте", state.config.start_bypass,
                k.act("cfg_bool", "start_bypass")),
    )


# ---------------------------------------------------------------- Программа
def _job_line(state, name: str, empty: str = "") -> str:
    line = state.job_line(name) if hasattr(state, "job_line") else ""
    return line or empty


def _job_field(label: str, *buttons: dict, names: tuple[str, ...] = (),
               hint: str = "") -> str:
    """Поле с кнопками и строками/полосами фоновых задач (data-k для тика)."""
    controls = k.row(8, *[k.button(text, small=True, a=action)
                          for text, action in zip(("Проверить", "Установить"), buttons)])
    rows = []
    for name in names:
        rows.append(f'<div class="muted" data-k="job_{name}"></div>')
        rows.append('<div class="progress"><div class="progress__bar" '
                    f'data-k="job_{name}Bar" style="width:0%"></div></div>')
    return k.field(label, k.col(6, controls, *rows), hint)


def _program(state) -> str:
    parts = [
        _rows_field("", [k.kv("Версия", f"{state.version} · python-сборка")]),
        _switch("Проверять обновления программы", state.config.check_app_updates,
                k.act("cfg_bool", "check_app_updates"),
                "Раз в сутки тихо смотрит манифест"),
        _buttons(k.button("Запустить мастер заново", small=True,
                          a=k.act("wizard_reset")),
                 hint="Показать заново: папка zapret, драйвер, пресет"),
        _job_field("Обновление программы",
                   k.act("check_updates"), k.act("install_update"),
                   names=("check", "update"),
                   hint="Проверка и скачивание идут в фоне — окно не ждёт сеть"),
        k.field("Автозапуск",
                k.row(8, k.switch("Запускать при входе в Windows",
                                  on=bool(state.autostart_enabled),
                                  a=k.act("set_autostart"))),
                "Задача планировщика с правами администратора — без запроса UAC"),
        _pick("Когда запускать", AUTOSTART_WHEN, 1 if state.config.autostart_boot else 0,
              k.act("cfg_pick", "autostart_boot"),
              hint="При загрузке обход поднимается до входа в Windows"),
        _switch("Сторожевая задача", state.config.auto_restart,
                k.act("cfg_bool", "auto_restart"),
                "Раз в 5 минут проверяет, что программа запущена "
                "(если её закрыли — откроет снова)"),
        _note_field("Текущий режим: " + state.autostart_mode_text),
        _rows_field("Конфиг", [k.row(8, _note(str(state.store.path)),
                                     k.button("Открыть", small=True,
                                              a=k.act("open_config")))]),
        _rows_field("Данные и журнал",
                    [k.row(8, _note(str(state.data_dir)),
                           k.button("Открыть папку", small=True,
                                    a=k.act("open_data_dir")))]),
    ]
    snapshots = state.snapshots()
    if not snapshots:
        parts.append(_field("История настроек",
                            _note("снимков пока нет — они появятся после изменения настроек"),
                            hint="Снимки config.json: видно отличия, можно вернуть"))
    else:
        rows = [
            k.row(8, k.badge(label), _note(diff),
                  k.button("Вернуть", small=True, outline=True,
                           a=k.act("restore_snapshot", index)))
            for index, (label, diff) in enumerate(snapshots[:10])
        ]
        parts.append(_rows_field("История настроек", rows,
                                 "Снимки config.json: видно отличия, можно вернуть"))
    parts.append(_buttons(
        k.button("Экспорт", small=True, a=k.act("export_config")),
        k.button("Импорт", small=True, outline=True, a=k.act("import_config")),
        hint="Сохранить config.json в выбранный файл или применить чужой"))
    if state.update_available:
        parts.append(_rows_field(
            "Обновление",
            [k.row(8, k.badge("в папке update лежит " + state.update_available, "warn"),
                   k.button("Установить", small=True, primary=True,
                            a=k.act("install_update")))],
            "Положите ZapretNative.exe в папку update рядом с программой"))
    else:
        parts.append(_rows_field(
            "Обновления",
            [k.row(8, _note("Положите ZapretNative.exe в папку update рядом с программой"),
                   k.button("Открыть папку", small=True, a=k.act("open_base_dir")))]))
    parts += [
        k.field("Автообновление",
                k.row(8, k.text_input("update_manifest_url",
                                      str(state.config.update_manifest_url),
                                      "https://…/update.json"),
                      k.button("Проверить", small=True, a=k.act("check_updates"))),
                "JSON-манифест: version, url, sha256"),
        _buttons(k.button("Открыть страницу релизов", small=True, outline=True,
                          a=k.act("open_releases"))),
    ]
    return _flow(*parts)


# ---------------------------------------------------------------- Расширенные
def _network_rows(state) -> list[str]:
    minutes = [str(item) for item in SPEED_MINUTES]
    minutes_value = str(state.config.speed_watch_minutes)
    minutes_index = minutes.index(minutes_value) if minutes_value in minutes else 1
    tls_index = {"12": 0, "13": 1, "auto": 2}.get(str(state.config.tls_mode), 0)
    parts = [
        _pick("Профиль TLS", TLS_MODES, tls_index, k.act("cfg_pick", "tls_mode"),
              hint="1.2 работает там, где DPI режет 1.3 (Discord)"),
        _switch("QUIC-блок и для Discord", state.config.quic_discord,
                k.act("cfg_bool", "quic_discord")),
        _switch("Перезапускать Discord после смены пресета",
                state.config.restart_discord_on_switch,
                k.act("cfg_bool", "restart_discord_on_switch")),
        _switch("Сторож скорости", state.config.speed_watch,
                k.act("cfg_bool", "speed_watch")),
        _pick("Интервал замера", minutes, minutes_index,
              k.act("cfg_pick", "speed_watch_minutes"),
              hint="Как часто проверять скорость"),
        k.field("Порог скорости",
                k.text_input("speed_watch_min_mbps", str(state.config.speed_watch_min_mbps),
                             "5"),
                "Мбит/с, ниже — искать пресет заново"),
        _switch("Расписание", state.config.schedule_enabled,
                k.act("cfg_bool", "schedule_enabled"),
                "Включать и выключать обход по времени"),
        k.field("Включить / выключить",
                k.row(8,
                      k.text_input("schedule_on", str(state.config.schedule_on), "08:00"),
                      k.text_input("schedule_off", str(state.config.schedule_off), "23:00")),
                "Время ЧЧ:ММ"),
        _switch("Горячие клавиши", state.config.hotkeys,
                k.act("set_hotkeys", "hotkeys"),
                "Ctrl+Alt+Z обход, Ctrl+Alt+V VPN, Ctrl+Alt+D Discord"),
        _note_field("Сеть: " + state.network_name),
        _switch("Свой пресет для каждой сети", state.config.net_profiles_enabled,
                k.act("cfg_bool", "net_profiles_enabled")),
        _buttons(k.button("Запомнить пресет для этой сети", small=True,
                          a=k.act("remember_network")),
                 hint="При подключении к ней пресет переключится сам"),
        _switch("LAN-прокси для телефона",
                state.lan_running if state.config.lan_enabled else False,
                k.act("toggle_lan", "lan_enabled"),
                "HTTP-прокси поверх обхода: " + state.lan_address),
        k.field("Порт LAN-прокси",
                k.text_input("lan_port", str(state.config.lan_port), "10809"),
                "По умолчанию 10809"),
        k.field("Логин и пароль",
                k.row(8,
                      k.text_input("lan_user", str(state.config.lan_user), "логин"),
                      k.text_input("lan_password", state.lan_password, "пароль")),
                "Логин и пароль для телефона"),
        _note_field("IPv6: " + state.ipv6_state),
        _buttons(k.button("Выключить / включить IPv6", small=True, outline=True,
                          a=k.act("toggle_ipv6")),
                 hint="Иногда провайдер отдаёт IPv6, который ломает обход"),
        _switch("Прямой запуск winws2", state.config.direct_winws,
                k.act("cfg_bool", "direct_winws"),
                "Без .bat: видна командная строка и вывод движка"),
        k.field("Доп. аргументы winws2",
                k.text_input("extra_args", str(state.config.extra_args), ""),
                "Добавляются к разобранной команде пресета"),
        _switch("DNS over HTTPS", state.doh_state == "включён", k.act("set_doh", "doh"),
                f"Windows 11: шифрованный DNS (сейчас: {state.doh_state})"),
        _note_field("Отпечаток сети: {} · известных сетей: {}".format(
            state.fingerprint or "определяется…", len(state.config.fingerprint_presets))),
        _switch("Пресет по времени суток", state.config.time_of_day_presets,
                k.act("cfg_bool", "time_of_day_presets"),
                "Переключать пресет по часу, если для него запомнен выбор"),
        _buttons(k.button("Запомнить пресет для этого часа", small=True,
                          a=k.act("remember_hour"))),
    ]
    for hour in sorted(state.config.hour_presets):
        parts.append(_rows_field(
            f"{hour}:00",
            [k.row(8, _note("пресет: " + state.config.hour_presets[hour]),
                   k.button("Убрать", small=True, outline=True,
                            a=k.act("remove_hour", hour)))]))
    if not state.config.network_presets:
        parts.append(_field("Профили сетей", _note("пока пусто")))
    for name in sorted(state.config.network_presets):
        parts.append(_rows_field(
            name,
            [k.row(8, _note("пресет: " + state.config.network_presets[name]),
                   k.button("Удалить", small=True, outline=True,
                            a=k.act("remove_network", name)))]))
    return parts


def _vpn_rows(state) -> list[str]:
    return [
        k.field("INCY (режим INCY)",
                k.row(8, k.text_input("incy_exe", str(state.incy_exe), r"C:\INCY\incy.exe"),
                      k.button("Выбрать", small=True, outline=True,
                               a=k.act("choose_incy_exe"))),
                "Путь к incy.exe — нужен только в режиме INCY"),
        _note_field("incy.exe найден" if state.incy_installed else
                    "incy.exe не найден — режим INCY недоступен (Xray и сторонние клиенты работают)"),
        k.field("Порт SOCKS5", k.text_input("incy_port", str(state.config.incy_port), "10808"),
                "По умолчанию 10808"),
        k.field("tg-ws-proxy",
                k.row(8, k.text_input("tg_exe", str(state.config.tg_exe),
                                      r"C:\TgWsProxy\TgWsProxy_windows.exe"),
                      k.button("Выбрать", small=True, outline=True,
                               a=k.act("choose_tg_exe")),
                      k.button("Скачать заново" if state.tg_configured else "Скачать",
                               small=True, a=k.act("tg_download"))),
                "Путь к TgWsProxy_windows.exe"),
        k.field("Порт Telegram-моста",
                k.text_input("tg_port", str(state.config.tg_port), "1443"),
                "По умолчанию 1443"),
        k.field("Аргументы tg-ws-proxy",
                k.text_input("tg_args", str(state.config.tg_args), ""),
                "Передаются при запуске (необязательно)"),
        k.field("Ссылка Telegram",
                k.text_input("tg_link", str(state.config.tg_link), "tg://proxy?…"),
                "tg://proxy?… — ловится из вывода или вставляется вручную"),
        _switch("Запускать мост при старте", state.config.tg_auto_start,
                k.act("cfg_bool", "tg_auto_start")),
        _switch("Перезапускать мост при падении", state.config.tg_watchdog,
                k.act("cfg_bool", "tg_watchdog")),
    ]


def _component_row(row: dict) -> str:
    """Строка компонента: имя, версия, бейдж и кнопка действия."""
    cid = str(row.get("id") or "")
    version = str(row.get("version") or "")
    latest = str(row.get("latest") or "")
    if row.get("update_available"):
        state_badge = k.badge("есть " + (latest or "обновление"), "warn")
    elif latest:
        state_badge = k.badge("актуально", "ok")
    else:
        state_badge = k.badge("не проверено", "muted")
    if cid == "zapret":
        button = k.button("Обновить zapret", small=True, a=k.act("update_zapret"))
    elif cid == "refilter":
        button = k.button("Обновить список", small=True, a=k.act("refilter_update"))
    elif not row.get("installed"):
        button = k.button("Установить", small=True, primary=True,
                          a=k.act("component_install", cid))
    elif row.get("update_available"):
        button = k.button("Обновить", small=True, primary=True,
                          a=k.act("component_install", cid))
    else:
        button = ""
    return ('<div class="status" style="padding:8px 0;border-bottom:1px solid var(--border)">'
            f'<span class="status__text">{k.esc(str(row.get("title") or cid))}</span>'
            f'<span class="status__detail">{k.esc(version or "не установлен")}</span>'
            f'{state_badge}'
            f'<span class="status__time">{button}</span></div>')


def _components(state) -> str:
    rows = state.components_rows
    refilter = state.refilter_info
    tun = state.tun_info
    refilter_on = bool(refilter.get("enabled", True))
    list_rows = "".join(_component_row(row) for row in rows)
    if not list_rows:
        list_rows = _note("Список компонентов пуст — нажмите «Проверить обновления».")
    blocker = state.refilter_status_text()
    tun_state = ("включён" if tun.get("running") else
                 "выключен" if tun.get("available") else "движок не установлен")
    return _flow(
        k.field("", k.row(
            8,
            k.button("Проверить обновления", small=True, a=k.act("components_check")),
        ), "Проверка идёт через GitHub: версии zapret, Xray, tg-ws-proxy, tun2socks и списка Re:filter"),
        '<div class="muted" data-k="job_components"></div>',
        '<div class="progress"><div class="progress__bar" data-k="job_componentsBar" '
        'style="width:0%"></div></div>',
        '<div class="muted" data-k="job_refilter"></div>',
        '<div class="progress"><div class="progress__bar" data-k="job_refilterBar" '
        'style="width:0%"></div></div>',
        list_rows,
        _field("Заблокированные сайты (Re:filter)",
               k.row(8, k.switch("Идти через VPN по списку Re:filter", on=refilter_on,
                                 a=k.act("refilter_toggle")),
                     k.switch("Автообновление по расписанию",
                              on=bool(getattr(state.config, "refilter_auto_update", True)),
                              a=k.act("cfg_bool", "refilter_auto_update")),
                     k.button("Проверить список", small=True, a=k.act("refilter_check")),
                     k.button("Обновить список", small=True, a=k.act("refilter_update"))),
               hint=blocker),
        _field("TUN (полный туннель)",
               k.row(8,
                     k.switch("Включить TUN", on=bool(tun.get("running")),
                              a=k.act("tun_toggle")),
                     (k.button("Скачать tun2socks", small=True, primary=True,
                               a=k.act("tun_install"))
                      if not tun.get("available") else "")),
               hint=f"Сейчас: {tun_state}. Требует прав администратора и VPN, "
                    "конфликтует с обходом DPI — обход будет остановлен."),
    )


def _advanced(state) -> str:
    return _flow(*_network_rows(state), *_vpn_rows(state))
