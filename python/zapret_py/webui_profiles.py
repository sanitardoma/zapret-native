"""Экраны «Профили» и «VPN»: порт ProfilesScreen и VpnScreen из Screens.cs."""
from __future__ import annotations

from . import webui_kit as k

# Каталог профилей — Model.cs (Profiles.All).
PROFILES = [
    ("youtube", "YouTube", "Основной видео-сервис: обход DPI без VPN.", "обход DPI", False, True),
    ("youtube-live", "YouTube Live", "Прямые трансляции и чат.", "обход DPI", False, True),
    ("discord", "Discord", "Клиент, голос и вложения.", "UDP", False, True),
    ("discord-voice", "Голос Discord", "Голосовой канал через обход UDP.", "UDP", False, True),
    ("google", "Google", "Поиск и сервисы Google.", "обход DPI", False, True),
    ("telegram", "Telegram", "Через локальный прокси или мост tg-ws-proxy.", "прокси", False, False),
    ("twitch", "Twitch", "Стримы и чат без буферизации.", "обход DPI", False, False),
    ("steam", "Steam", "Магазин и загрузки; часть CDN требует VPN.", "нужен VPN", False, False),
    ("steam-download", "Steam-загрузки", "Загрузки через VPN-профиль.", "нужен VPN", True, False),
    ("epic", "Epic Games", "Магазин и лаунчер.", "обход DPI", False, False),
    ("battlenet", "Battle.net", "Blizzard-лаунчер и игры.", "обход DPI", False, False),
    ("cs2", "CS2", "Игра с античитом: нужен TUN-режим.", "нужен TUN", True, False),
    ("dota2", "Dota 2", "Матчи и голос.", "обход DPI", False, False),
    ("valorant", "Valorant", "Vanguard конфликтует с обходом — только TUN.", "нужен TUN", True, False),
    ("apex", "Apex Legends", "Серверы EA и голос.", "нужен TUN", True, False),
    ("warframe", "Warframe", "Лаунчер и обновления.", "обход DPI", False, False),
    ("minecraft", "Minecraft", "Серверы и Realms.", "обход DPI", False, False),
    ("roblox", "Roblox", "Игра и студия.", "обход DPI", False, False),
    ("obs", "OBS", "Стрим на Twitch/YouTube: нужен стабильный аплоад.", "нужен VPN", True, False),
]


def _profile_card(state, profile_id: str, title: str, text: str, badge: str,
                  needs_vpn: bool, default: bool) -> str:
    on = state.profile_on(profile_id)
    title_row = [k.t(title, 13.5, k.c(k.TEXT), weight="semibold", wrap=False)]
    if badge:
        title_row.append(k.m(
            k.badge(badge, k.c(k.AMBER) if needs_vpn else k.c(k.TEXT_DIM),
                    k.c(k.AMBER_BG) if needs_vpn else k.c(k.RAISED)),
            left=8,
        ))
    top = k.el(
        k.el(
            k.el("".join(title_row), css_=k.st(display="flex", flex_direction="row", align_items="center"))
            + k.m(k.t(text, 11.5, k.c(k.TEXT_MUTE)), top=4),
            css_=k.st(display="flex", flex_direction="column", flex="1 1 auto", min_width="0"),
        )
        + k.el(k.switch(on, a=k.act("cfg_profile", profile_id)),
               css_=k.st(flex="0 0 auto", padding_top="2px")),
        css_=k.st(display="flex", flex_direction="row", align_items="flex-start", gap="12px"),
    )
    return k.card(top, 14)


def build_profiles(state) -> str:
    header = k.card(
        k.h2("Профили сервисов")
        + k.spacer(6)
        + k.body("Профиль отмечает сервис и подсказывает режим: обход DPI, UDP или VPN. Сами правила "
                 "обхода задаёт пресет, поэтому переключение профиля не перезапускает zapret."),
        18,
    )
    left_cards, right_cards = [], []
    for index, profile in enumerate(PROFILES):
        profile_id, title, text, badge, needs_vpn, default = profile
        card = _profile_card(state, profile_id, title, text, badge, needs_vpn, default)
        if index % 2 == 0:
            left_cards.append(k.m(card, right=14, bottom=10))
        else:
            right_cards.append(k.m(card, bottom=10))
    grid = k.el(
        k.el("".join(left_cards), css_=k.st(display="flex", flex_direction="column", min_width="0"))
        + k.el("".join(right_cards), css_=k.st(display="flex", flex_direction="column",
                                               min_width="0", margin="0 0 0 14px")),
        css_=k.st(display="grid", grid_template_columns="minmax(0,1fr) minmax(0,1fr)",
                  align_items="start"),
    )
    footer = k.row(
        10,
        k.button("Сохранить профили", True, a=k.act("save_profiles")),
        k.ghost("Включить рекомендуемые", a=k.act("recommend_profiles")),
    )
    return k.col(0, k.m(header, bottom=14), grid, k.spacer(6), footer)


def _xray_card(state) -> str:
    servers = list(getattr(state.config, "servers", None) or [])
    names = state.xray_server_names
    running = state.xray_running
    state_text = k.t(
        f"SOCKS5 127.0.0.1:{state.config.xray_port} · " +
        ("подключён" if running else "остановлен") +
        (f" · серверов {len(servers)}" if servers else " · серверов пока нет"),
        12, k.c(k.BLUE) if running else k.c(k.TEXT_MUTE), k="xrayState")
    buttons = []
    if state.xray_ready:
        buttons.append(k.button("Отключить Xray" if running else "Подключить Xray", not running,
                                a=k.act("xray_toggle")))
    else:
        buttons.append(k.button("Скачать Xray", True, a=k.act("xray_download")))
    if names:
        buttons.append(k.ghost("Сменить сервер", a=k.act("cfg_pick", "xray_server")))
    content = k.col(
        0,
        k.card_header("Свой VPN (Xray)",
                      "Вставьте vless://, vmess://, trojan://, ss:// или ссылку на подписку", None),
        k.text_input(str(getattr(state.config, "xray_link_input", "") or ""),
                     name="xray_link_input", width=640,
                     placeholder="vless://… или https://подписка"),
        k.m(k.row(10, k.button("Добавить ссылку", True, a=k.act("xray_add")),
                  k.ghost("Очистить список", a=k.act("xray_clear"))), top=8),
        k.m(state_text, top=10),
        k.m(k.row(10, *buttons), top=8) if buttons else "",
    )
    return k.card(content, 18)


def build_vpn(state) -> str:
    return k.col(0, k.m(_connect_card(state), bottom=14), k.m(_xray_card(state), bottom=14),
                    k.m(_telegram_card(state), bottom=14),
                 _help_card())


def _connect_card(state) -> str:
    vpn = state.incy_running
    state_text = k.t("подключён" if vpn else "отключён", 18,
                     k.c(k.BLUE) if vpn else k.c(k.TEXT), weight="semibold", wrap=False,
                     k="vpnPageState")
    port_text = k.t(f"SOCKS5 127.0.0.1:{state.incy_port}", 12, k.c(k.TEXT_MUTE), wrap=False,
                    k="vpnPagePort")
    connect = k.button("Отключить VPN" if vpn else "Подключить VPN", not vpn,
                       a=k.act("toggle_vpn"), k="vpnPageConnectText", box_k="vpnPageConnect")
    buttons = k.row(
        10,
        connect,
        k.ghost("Открыть INCY", a=k.act("open_incy")),
        k.ghost("Копировать адрес прокси", a=k.act("copy_proxy")),
    )
    content = k.col(
        0,
        k.card_header("Локальный клиент INCY",
                      "Серверы выбираются в самом INCY, программа поднимает его и ждёт порт", None),
        state_text,
        k.m(port_text, top=4, bottom=14),
        buttons,
    )
    return k.card(content, 18)


def _telegram_card(state) -> str:
    configured = state.tg_configured
    running = state.tg_running
    link = state.tg_link
    state_text = k.t("мост не настроен" if not configured else (
        f"мост запущен, порт 127.0.0.1:{state.tg_port}" if running else "мост остановлен"),
        13, k.c(k.TEXT_DIM), k="tgState")
    link_text = k.t(link or "ссылка tg:// появится после запуска", 11, k.c(k.TEXT_MUTE),
                    k="tgLink")
    if configured:
        first = k.button("Остановить мост" if running else "Включить мост", not running,
                         a=k.act("tg_toggle"))
        buttons = k.row(10, first,
                        k.ghost("Открыть в Telegram", a=k.act("tg_open")),
                        k.ghost("Копировать ссылку", a=k.act("tg_copy")))
    else:
        buttons = k.button("Скачать tg-ws-proxy", True, a=k.act("tg_download"))
    content = k.col(
        0,
        k.card_header("Telegram", "Локальный MTProto-прокси tg-ws-proxy", None),
        state_text,
        k.m(link_text, top=6),
        k.spacer(12),
        buttons,
        k.spacer(10),
        k.small("Путь, порт и аргументы — в Настройках → Расширенные. tg-ws-proxy работает в трее, "
                "а ссылку tg:// программа читает из его конфига (%APPDATA%\\TgWsProxy\\config.json) "
                "и запоминает. Если ссылка не появилась, вставьте её вручную в настройках."),
    )
    return k.card(content, 18)


def _help_card() -> str:
    content = k.col(
        0,
        k.card_header("Как это работает", None, None),
        k.body("1. Обход DPI (zapret) убирает блокировки YouTube и Discord без VPN."),
        k.spacer(6),
        k.body("2. VPN (INCY) поднимает локальный SOCKS5 — он нужен играм с античитом и стримам."),
        k.spacer(6),
        k.body("3. Telegram идёт через SOCKS5 или отдельный мост; ссылку tg:// строит сам мост."),
    )
    return k.card(content, 18)
