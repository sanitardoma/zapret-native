"""Каркас окна web-UI в стиле bypass-tray: сайдбар, шапка, экран и оверлеи."""
from __future__ import annotations

from . import webui_kit as k

# Порядок и иконки навигации — как в index.html образца.
NAV_ITEMS = [
    ("home", "Главная", "home"),
    ("profiles", "Профили", "layers"),
    ("vpn", "VPN", "shield"),
    ("diagnostics", "Диагностика", "activity"),
    ("journal", "Журнал", "list"),
]

# Заголовок экрана и подзаголовок (подзаголовок показываем в «Настройках»).
TITLES = {
    "home": ("Главная", "Схема подключения и проверки"),
    "profiles": ("Профили", "Сервисы, игры и стримы: что включает профиль"),
    "vpn": ("VPN", "Серверы, подключение и Telegram"),
    "diagnostics": ("Диагностика", "Что не так и что с этим делать"),
    "journal": ("Журнал", "Всё, что делает программа"),
    "settings": ("Настройки", "Соединение, обход, интерфейс, автозапуск"),
}

NAV_HINTS = {
    "home": "Главная: схема маршрутов, скорость, пинг, проверки и подбор пресета",
    "profiles": "Профили: готовые правила для игр, видео, голоса и VPN-сервисов",
    "vpn": "VPN: серверы Xray, локальные SOCKS5/HTTP-клиенты, Telegram-мост",
    "diagnostics": "Диагностика: что мешает, почему и что нажать",
    "journal": "Журнал: что делала программа и какие были ошибки",
    "settings": "Настройки: соединение, обход, компоненты, интерфейс",
}


def brand() -> str:
    return ('<a class="brand" data-a="nav" data-args=\'["home"]\'>'
            '<span class="brand__mark" aria-hidden="true"></span>'
            '<span class="brand__name">Запрет</span></a>')


def nav_item(key: str, title: str, icon_name: str, active: str) -> str:
    cls = "nav__item" + (" is-active" if key == active else "")
    hint = k.esc(NAV_HINTS.get(key, title))
    return (f'<a class="{cls}" data-a="nav" data-args=\'["{key}"]\' title="{hint}">'
            f'{k.icon(icon_name, "nav__icon")}<span>{k.esc(k.tr(title))}</span></a>')


def sidebar(state, active: str) -> str:
    items = "".join(nav_item(key, title, icon_name, active)
                    for key, title, icon_name in NAV_ITEMS)
    foot = ('<div class="sidebar__foot">'
            f'{nav_item("settings", "Настройки", "settings", active)}</div>')
    return f'<aside class="sidebar" aria-label="Навигация">{brand()}' \
           f'<nav class="nav">{items}</nav>{foot}</aside>'


def topbar(state, active: str) -> str:
    title, subtitle = TITLES.get(active, TITLES["home"])
    theme_icon = "sun" if state.theme == "light" else "moon"
    return (f'<header class="topbar">'
            f'<div class="topbar__heading">'
            f'<h1 class="topbar__title">{k.esc(k.tr(title))}</h1>'
            f'<div class="topbar__subtitle">{k.esc(k.tr(subtitle))}</div></div>'
            f'<div class="topbar__spacer"></div>'
            f'{k.icon_button(theme_icon, a=k.act("toggle_theme"), title=k.tr("Сменить тему"))}'
            f'{k.icon_button("power", a=k.act("exit"), title=k.tr("Выход"))}'
            f'</header>')


def shell(state, active: str, content: str, overlay: str = "") -> str:
    toast = '<div class="toast" id="toast" role="status" hidden></div>'
    body = f'<main class="view" id="view">{content}</main>'
    return (f'<div class="shell">{sidebar(state, active)}'
            f'<div class="content">{topbar(state, active)}{body}</div></div>'
            f'{overlay}{toast}')
