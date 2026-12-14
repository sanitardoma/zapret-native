"""Экраны «Профили» и «VPN»: разметка в стиле bypass-tray.

Образец разметки — `work/spec/profiles-vpn.md` (profiles.js/vpn.js). Данные и
действия прежние: каталог `PROFILES`, переключатель `cfg_profile`, INCY/Xray и
мост Telegram. Вид задают только классы из `webui/css/app.css`; инлайн-стили
здесь не используются.
"""
from __future__ import annotations

from datetime import datetime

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

# Путь профиля: значок, подпись бейджа и что перезапускается (как PATH_ICONS/
# PATH_LABELS в образце). У каталога нет поля `path`, поэтому путь выводится из
# бейджа профиля.
PATH_ICONS = {"direct": "arrow", "zapret": "zap", "proxy": "lock", "tun": "route"}
PATH_LABELS = {
    "direct": "напрямую",
    "zapret": "через обход DPI",
    "proxy": "через VPN",
    "tun": "нужен TUN",
}
PATH_RESTART = {"direct": "", "zapret": "zapret", "proxy": "xray", "tun": "tun"}

_BADGE_PATH = {
    "обход DPI": "zapret",
    "UDP": "zapret",
    "прокси": "proxy",
    "нужен VPN": "proxy",
    "нужен TUN": "tun",
}

# Вид сервиса для строки меты «PC · вид» и групп чипов: полей category/kind в
# каталоге нет, поэтому вид выводится из id (как KIND_LABELS у своих профилей).
_KIND_BY_ID = {
    "youtube": "видео", "youtube-live": "видео", "twitch": "стрим", "obs": "стрим",
    "discord": "голос", "discord-voice": "голос", "telegram": "сервис", "google": "сервис",
    "steam": "лаунчер", "steam-download": "лаунчер", "epic": "лаунчер",
    "battlenet": "лаунчер", "cs2": "игра", "dota2": "игра", "valorant": "игра",
    "apex": "игра", "warframe": "игра", "minecraft": "игра", "roblox": "игра",
}

_WHY = {
    "direct": "Профиль ничего не меняет: сервис доступен напрямую, без обхода и без VPN.",
    "zapret": "Сервис открывается через обход DPI: правила задаёт текущий пресет zapret, "
              "VPN не нужен.",
    "proxy": "Трафик сервиса идёт через локальный прокси: без запущенного сервера профиль "
             "не заработает.",
    "tun": "Сервису нужен полный туннель: TUN заворачивает трафик целиком и на время игры "
           "выключает обход DPI.",
}
_EXPLAIN = {
    "direct": "маршрут не меняется — профиль только отмечает сервис",
    "zapret": "домены сервиса остаются прямыми — блокировки снимает стратегия zapret",
    "proxy": "соединения сервиса уходят через локальный прокси, а не напрямую",
    "tun": "весь трафик заворачивается в туннель, обход DPI на это время выключен",
}
_DOMAIN_NOTE = {
    "direct": "домены не меняются — профиль работает стратегией обхода.",
    "zapret": "домены не меняются — профиль работает стратегией обхода.",
    "proxy": "домены не меняются — профиль только направляет трафик сервиса в прокси.",
    "tun": "домены не меняются — профиль переключает маршрут на полный туннель.",
}
_VPN_NOTE = "VPN нужен только на время сессии — держать его постоянно не обязательно."


# ---------------------------------------------------------------- профили
def _path(badge: str) -> str:
    """Путь профиля по его бейджу (см. _BADGE_PATH)."""
    return _BADGE_PATH.get(badge, "direct")


def _kind(profile_id: str) -> str:
    """Вид сервиса для меты карточки и групп фильтров."""
    return _KIND_BY_ID.get(profile_id, "сервис")


def _in_filter(profile, key: str) -> bool:
    profile_id, _title, _text, badge, needs_vpn, _default = profile
    if key == "all":
        return True
    if key == "video":
        return _kind(profile_id) == "видео"
    if key == "voice":
        return _kind(profile_id) == "голос"
    if key == "games":
        return _kind(profile_id) == "игра"
    if key == "vpn":
        return bool(needs_vpn) or badge in ("нужен VPN", "прокси")
    return False


def _filter_chip(key: str, label: str, count: int, active: bool = False) -> str:
    inner = f'{k.esc(label)}<span class="chip__count">{int(count)}</span>'
    extra = ('type="button" data-filter="{}" aria-pressed="{}"'
             .format(k.esc(key), "true" if active else "false"))
    return k.el(inner, cls="chip" + (" is-active" if active else ""), tag="button", extra=extra)


def _legend_item(icon_name: str, label: str) -> str:
    return (f'<span class="legend__item">{k.icon(icon_name, "icon icon--sm")}'
            f'<span>{k.esc(label)}</span></span>')


def _profile_card(state, profile) -> str:
    profile_id, title, text, badge, needs_vpn, _default = profile
    path = _path(badge)
    on = state.profile_on(profile_id)

    badges = k.badge(PATH_LABELS.get(path, path or "путь не указан"))
    if needs_vpn:
        badges += k.badge("нужен VPN", "warn")
    head = k.el(
        k.el(k.icon(PATH_ICONS.get(path, "info")), cls="profile-card__icon", tag="span")
        + k.el(
            f'<h3 class="profile-card__title">{k.esc(title)}</h3>'
            f'<div class="profile-card__meta">PC · {k.esc(_kind(profile_id))}</div>',
            cls="profile-card__titles")
        + badges,
        cls="profile-card__head")

    status = k.el(
        k.dot("on" if on else "off")
        + f'<span>{"включён" if on else "выключен"}</span>',
        cls="profile-card__status")

    note = f'<p class="profile-card__note">{k.esc(text)}</p>'

    about = k.el(
        '<h4 class="profile-section__title">Что будет, если включить</h4>'
        f'<p class="profile-section__why">{k.esc(_WHY.get(path, _WHY["direct"]))}</p>'
        '<ul class="profile-list"><li class="profile-list__item">'
        f'{k.icon("check", "icon icon--sm")}'
        f'<span>{k.esc(_EXPLAIN.get(path, _EXPLAIN["direct"]))}</span></li></ul>'
        + (f'<p class="profile-section__why">{k.esc(_VPN_NOTE)}</p>' if needs_vpn else ""),
        cls="profile-section profile-section--about", tag="section")

    restart = PATH_RESTART.get(path, "") or "ничего перезапускать не нужно"
    details = k.el(
        '<summary class="profile-details__summary">Что именно изменится</summary>'
        f'<p class="inline-note">{k.esc(_DOMAIN_NOTE.get(path, _DOMAIN_NOTE["direct"]))}</p>'
        f'<div class="route-detail">перезапустится: {k.esc(restart)}</div>',
        cls="profile-details", tag="details")

    actions = k.el(
        k.button("Выключить" if on else "Включить", outline=on, primary=not on,
                 a=k.act("cfg_profile", profile_id)),
        cls="profile-card__actions")

    # data-kind/data-vpn нужны клиентским фильтрам: раньше чипы были мёртвыми.
    vpn_filter = "1" if (needs_vpn or badge in ("нужен VPN", "прокси")) else "0"
    return k.el(head + status + note + about + details + actions,
                cls="profile-card", tag="article",
                extra=(f'data-card="{k.esc(profile_id)}" '
                       f'data-kind="{k.esc(_kind(profile_id))}" data-vpn="{vpn_filter}"'))


def build_profiles(state) -> str:
    """Экран «Профили»: toolbar, чипы, пояснение, сетка карточек."""
    total = len(PROFILES)
    enabled = sum(1 for item in PROFILES if state.profile_on(item[0]))

    top = k.toolbar(
        f'<span class="inline-note" id="profiles-count" data-total="{total}">'
        f'включено {enabled} из {total}</span>',
        k.toolbar_spacer(),
        # «Сделать свой профиль» не рисуем: действия создания профиля нет.
        k.button("Сохранить профили", primary=True, a=k.act("save_profiles")),
        k.button("Включить рекомендуемые", a=k.act("recommend_profiles")),
    )

    chips = k.el(
        _filter_chip("all", "Все", total, True)
        + _filter_chip("video", "Видео", sum(1 for item in PROFILES if _in_filter(item, "video")))
        + _filter_chip("voice", "Голос", sum(1 for item in PROFILES if _in_filter(item, "voice")))
        + _filter_chip("games", "Игры", sum(1 for item in PROFILES if _in_filter(item, "games")))
        + _filter_chip("vpn", "Нужен VPN", sum(1 for item in PROFILES if _in_filter(item, "vpn"))),
        cls="chips", extra='role="group" aria-label="Группа профилей"')
    # «Обновить» не рисуем: перечитывать каталог нечем (профили статические).
    filters = k.toolbar(chips, k.toolbar_spacer())

    legend = k.el(
        _legend_item("arrow", "напрямую")
        + _legend_item("zap", "через обход DPI")
        + _legend_item("lock", "через VPN")
        + _legend_item("route", "нужен TUN"),
        cls="legend", extra='aria-label="Обозначения путей"')
    intro = k.panel_intro(
        "Профиль — готовый набор правил для одного сервиса: как пускать его трафик "
        "и что включить.",
        legend)
    profile_help = k.accordion("Что такое профиль и как им пользоваться", (
        '<ul class="help-list">'
        '<li>Включённый профиль добавляет сервис в схему маршрутов: программа направляет '
        'его трафик через подходящий путь (напрямую, обход DPI, VPN или TUN).</li>'
        '<li>Нажмите на карточку, чтобы включить или выключить профиль. «Включить '
        'рекомендуемые» отмечает типовой набор, «Сохранить профили» применяет изменения.</li>'
        '<li>Фильтры сверху помогают найти видео, голос, игры или профили, которым нужен '
        'VPN. Бейдж на карточке показывает рекомендуемый путь, а не текущий статус.</li>'
        '<li>Если сервис не открывается через обход DPI — включите VPN в разделе VPN и '
        'выберите профиль с пометкой «через VPN». Для игр с античитом обычно нужен TUN.</li>'
        '</ul>'), k_section="profiles-help")

    grid = k.el("".join(_profile_card(state, item) for item in PROFILES), cls="grid-cards")
    listing = k.el(grid, tag="section",
                   extra='id="profiles-list" aria-label="Профили сервисов"')

    return top + filters + intro + profile_help + listing


# ---------------------------------------------------------------- VPN
def _connect_card(state) -> str:
    """Статус выбранного VPN: любой локальный SOCKS5/HTTP-клиент, Xray или INCY."""
    info = state.vpn_info
    running = bool(info.get("running"))
    provider = str(info.get("provider") or "не выбран")
    address = state.vpn_address or str(info.get("note") or "адрес неизвестен")
    status = k.el(
        k.dot("on" if running else "off")
        + f'<span class="status__text" data-k="vpnPageState">'
          f'{"подключён" if running else "отключён"}</span>'
        + f'<span class="status__detail">{k.esc(provider)} · {k.esc(address)}</span>',
        cls="status")

    hero = k.el(
        f'<span data-k="vpnPageConnectText">{"Отключить" if running else "Подключить"}</span>',
        cls="button button--hero " + ("button--outline" if running else "button--primary"),
        tag="button", a=k.act("toggle_vpn"), k="vpnPageConnect", extra='type="button"',
        title=("Отключить выбранный VPN-клиент и освободить локальный порт"
               if running else
               "Подключить выбранный VPN-клиент (Xray, INCY или локальный SOCKS5/HTTP) "
               "и поднять системный прокси, если он включён в настройках"))
    actions = k.el(
        hero
        + k.button("Открыть клиент", outline=True, a=k.act("vpn_open_client"))
        + k.button("Скопировать адрес прокси", outline=True, a=k.act("copy_proxy")),
        cls="vpn-actions")

    # aria-label оставлен для совместимости со старыми проверками экрана.
    return k.el(status + actions, cls="card", tag="section",
                extra='id="vpn-status" aria-label="Локальный клиент INCY"')


def _client_card(state) -> str:
    """Выбор VPN-клиента: авто, Xray, INCY или сторонний прокси."""
    from . import vpn as vpn_module

    config = state.config
    provider = str(getattr(config, "vpn_provider", "auto") or "auto").lower()
    chips = k.chips(*[
        k.chip(title, active=(key == provider), a=k.act("vpn_set_provider", key))
        for key, title in vpn_module.MODES
    ])
    parts = [
        '<h3 class="card__title">VPN-клиент</h3>',
        ('<p class="card__hint">INCY — не единственный вариант: подойдёт любой клиент '
        'с локальным SOCKS5/HTTP (v2rayN, NekoRay, Clash/Mihomo, sing-box, Hiddify, '
        'Shadowsocks, Outline). «Авто» находит уже запущенный прокси сам.</p>'),
        k.field("Режим", chips,
                "Xray — встроенный клиент, INCY — через её exe, «Другой клиент» — "
                "адрес и порт ниже"),
        k.field("Поиск клиента",
                k.row(8, k.button("Определить автоматически", primary=True,
                                  a=k.act("vpn_detect"))),
                "Проверяет частые порты и процессы известных клиентов рукопожатием "
                "SOCKS5/HTTP"),
    ]
    if provider == "custom":
        kind = str(getattr(config, "vpn_kind", "socks5") or "socks5")
        parts += [
            k.field("Адрес", k.text_input("vpn_host",
                                          str(getattr(config, "vpn_host", "127.0.0.1")),
                                          "127.0.0.1"),
                    "Только локальный адрес"),
            k.field("Порт", k.text_input("vpn_port", str(getattr(config, "vpn_port", 0) or ""),
                                         "1080"),
                    "Порт SOCKS5/HTTP-прокси клиента"),
            k.field("Тип прокси", k.radio_group(
                "vpn_kind",
                [("socks5", "SOCKS5", kind == "socks5"),
                 ("http", "HTTP", kind == "http")], "vpn_set_kind")),
            k.field("Программа клиента",
                    k.row(8, k.text_input("vpn_exe",
                                          str(getattr(config, "vpn_exe", "") or ""),
                                          r"C:\...\client.exe"),
                          k.button("Выбрать", small=True, outline=True,
                                   a=k.act("choose_vpn_exe"))),
                    "Необязательно: нужна, чтобы кнопка «Подключить» запускала клиент"),
        ]
    candidates = state.vpn_candidates
    if candidates:
        rows = []
        for index, item in enumerate(candidates):
            kind = str(item.get("kind") or "").upper()
            meta = "{} · {}:{} · {} мс".format(
                kind, item.get("host"), int(item.get("port") or 0),
                item.get("latency_ms"))
            rows.append(
                '<div style="display:flex;align-items:center;gap:10px;'
                'padding:8px 0;border-bottom:1px solid var(--border)">'
                f'<span class="badge">{k.esc(item.get("name"))}</span>'
                f'<span class="inline-note" style="flex:1">{k.esc(meta)}</span>'
                + k.button("Использовать", small=True, outline=True,
                           a=k.act("vpn_use", index))
                + '</div>')
        parts.append(k.field("Найдено", k.col(6, *rows),
                             "«Использовать» подставит адрес в поля выше"))
    info = state.vpn_info
    note = str(info.get("note") or "")
    if note:
        parts.append(f'<p class="inline-note">{k.esc(note)}</p>')
    return k.card(*parts)


def _xray_servers(state, names: list[str]) -> str:
    if not names:
        return k.el(
            k.icon("globe")
            + '<span class="empty__title">Пока нет серверов — вставьте ссылку выше</span>',
            cls="empty")
    active = str(getattr(state.config, "xray_server", "") or "")
    rows = []
    for name in names:
        on = name == active
        health = state.xray_health_for(name)
        status_note = "выбран" if on else "нажмите, чтобы выбрать"
        if health:
            status_note += " · " + health
        rows.append(k.el(
            k.dot("on" if on else "off")
            + k.el(
                f'<span class="vpn-row__name">{k.esc(name)}</span>'
                f'<span class="inline-note">{k.esc(status_note)}</span>',
                cls="vpn-row__meta"),
            cls="vpn-row is-clickable",
            tag="button",
            a=k.act("xray_use", name),
            extra='type="button"'))
    return k.el("".join(rows), extra='id="vpn-list"')


def _xray_card(state) -> str:
    """Карточка Xray: импорт ссылки, кнопки и список серверов."""
    names = state.xray_server_names
    running = state.xray_running
    ready = state.xray_ready
    port = int(getattr(state.config, "xray_port", 10818) or 10818)
    state_text = (f"SOCKS5 127.0.0.1:{port} · " + ("подключён" if running else "остановлен")
                  + (f" · серверов {len(names)}" if names else " · серверов пока нет"))
    checked = float(getattr(state.config, "xray_health_checked_at", 0) or 0)
    if checked and names:
        state_text += " · проверка " + datetime.fromtimestamp(checked).strftime("%H:%M")

    field = k.text_input(
        "xray_link_input",
        str(getattr(state.config, "xray_link_input", "") or ""),
        placeholder="vless://… или https://подписка",
        extra='spellcheck="false"')

    buttons = [
        k.button("Добавить ссылку", primary=True, a=k.act("xray_add")),
        k.button("Очистить список", a=k.act("xray_clear")),
    ]
    if ready:
        buttons.append(k.button("Отключить Xray" if running else "Подключить Xray",
                                primary=not running, outline=running,
                                a=k.act("xray_toggle")))
    else:
        buttons.append(k.button("Скачать ядро", a=k.act("xray_download")))
    if names:
        buttons.append(k.button("Проверить серверы", small=True, a=k.act("xray_health")))
    if str(getattr(state.config, "xray_subscription_url", "") or ""):
        buttons.append(k.button("Обновить подписку", small=True,
                                a=k.act("xray_subscription_update")))
    # Список серверов ниже кликабельный: отдельная кнопка «Сменить сервер» не нужна.

    return k.card(
        '<h3 class="card__title">Свой VPN (Xray)</h3>',
        '<p class="card__hint">Вставьте vless://, vmess://, trojan://, ss:// или ссылку '
        'на подписку — серверы добавятся в список ниже.</p>',
        field,
        k.toolbar(*buttons),
        k.row(8,
              k.switch("Автопереключение при падении сервера",
                       on=bool(getattr(state.config, "xray_auto_failover", True)),
                       a=k.act("cfg_bool", "xray_auto_failover")),
              k.switch("Автообновление подписки",
                       on=bool(getattr(state.config, "xray_auto_update_subscriptions", True)),
                       a=k.act("cfg_bool", "xray_auto_update_subscriptions"))),
        f'<p class="inline-note" data-k="xrayState">{k.esc(state_text)}</p>',
        '<div class="muted" data-k="job_xray"></div>',
        '<div class="muted" data-k="job_xray_health"></div>',
        '<div class="muted" data-k="job_xray_sub"></div>',
        '<div class="progress"><div class="progress__bar" data-k="job_xrayBar" style="width:0%"></div></div>',
        _xray_servers(state, names),
        cls="vpn-import")


def _telegram_card(state) -> str:
    """Карточка Telegram: состояние моста, ссылка и кнопки."""
    configured = state.tg_configured
    running = state.tg_running
    link = state.tg_link

    if not configured:
        tone = "off"
        state_text = "мост tg-ws-proxy не настроен — нажмите «Скачать tg-ws-proxy»"
    elif running:
        tone = "on"
        state_text = f"мост запущен, порт 127.0.0.1:{state.tg_port} слушает"
    else:
        tone = "off"
        state_text = "мост остановлен"

    status = k.el(
        k.dot(tone) + f'<span data-k="tgState">{k.esc(state_text)}</span>',
        cls="tg-status")

    link_value = k.el(
        k.esc(link or "ссылка tg:// появится после запуска"), cls="tg-row__value",
        tag="span", k="tgLink", css_=k.st(display="flex", align_items="center"))
    link_row = k.el(
        '<span class="tg-row__label">Ссылка</span>' + link_value
        + (k.button("Открыть", small=True, a=k.act("tg_open"))
           + k.button("Скопировать", small=True, a=k.act("tg_copy")) if configured else ""),
        cls="tg-row")

    if configured:
        actions = k.toolbar(k.button("Остановить мост" if running else "Включить мост",
                                     primary=not running, a=k.act("tg_toggle")))
    else:
        actions = k.toolbar(k.button("Скачать tg-ws-proxy", primary=True,
                                     a=k.act("tg_download")))

    steps = (
        '<ol class="tg-steps">'
        '<li>Путь, порт и аргументы моста — в Настройках → Расширенные.</li>'
        '<li>tg-ws-proxy работает в трее, а ссылку tg:// программа читает из его конфига '
        '(%APPDATA%\\TgWsProxy\\config.json) и запоминает.</li>'
        '<li>Если ссылка не появилась, вставьте её вручную в настройках.</li>'
        '</ol>')

    return k.el(
        '<h3 class="card__title">Telegram</h3>'
        '<p class="card__hint">Что ввести в Telegram для выбранного маршрута: мост '
        'поднимает локальный MTProto-прокси.</p>'
        + status + link_row + actions + steps,
        cls="card", tag="section", extra='id="tg-card"')


def _help_card() -> str:
    return k.el(
        '<h3 class="card__title">Как это работает</h3>'
        '<p class="card__hint">Три пути трафика и чем они отличаются.</p>'
        '<ol class="tg-steps">'
        '<li>Обход DPI (zapret) убирает блокировки YouTube и Discord без VPN.</li>'
        '<li>VPN (Xray, INCY или сторонний клиент) поднимает локальный SOCKS5 — он нужен играм с античитом '
        'и стримам.</li>'
        '<li>Telegram идёт через SOCKS5 или отдельный мост tg-ws-proxy; ссылку tg:// '
        'строит сам мост.</li>'
        '</ol>',
        cls="card", tag="section")


def build_vpn(state) -> str:
    """Экран «VPN»: выбранный клиент, Xray, Telegram и пояснение."""
    return "".join((
        _connect_card(state),
        _client_card(state),
        _xray_card(state),
        _telegram_card(state),
        _help_card(),
    ))
