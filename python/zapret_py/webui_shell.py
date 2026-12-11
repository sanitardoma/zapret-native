"""Каркас окна web-UI: порт native/src/MainWindow.cs (боковая навигация, шапка, статус)."""
from __future__ import annotations

from . import webui_kit as k

# Порядок и иконки навигации — как в MainWindow.NavItem.
NAV_ITEMS = [
    ("home", "Главная", k.ICON_HOME),
    ("profiles", "Профили", k.ICON_GRID),
    ("vpn", "VPN", k.ICON_SHIELD),
    ("diagnostics", "Диагностика", k.ICON_PULSE),
    ("journal", "Журнал", k.ICON_LINES),
    ("settings", "Настройки", k.ICON_SLIDERS),
]

# MainWindow.Navigate: заголовок и подзаголовок экрана.
TITLES = {
    "home": ("Главная", "Схема подключения и проверки"),
    "profiles": ("Профили", "Сервисы, игры и стримы: что включает профиль"),
    "vpn": ("VPN", "Серверы, подключение и Telegram"),
    "diagnostics": ("Диагностика", "Что не так и что с этим делать"),
    "journal": ("Журнал", "Всё, что делает программа"),
    "settings": ("Настройки", "Соединение, обход, интерфейс, автозапуск"),
}


def sidebar(state, active: str) -> str:
    logo = k.el(
        k.row(
            0,
            k.el(
                k.icon(k.ICON_SHIELD, 18, k.c(k.GREEN)),
                css_=k.st(width="34px", height="34px", border_radius="10px", background=k.c(k.GREEN_BG),
                          display="flex", align_items="center", justify_content="center", flex="0 0 auto"),
            ),
            k.m(
                k.el(
                    k.t("Запрет", 16, k.c(k.TEXT), weight="semibold", wrap=False)
                    + k.t(f"v{state.version} · нативно", 10.5, k.c(k.TEXT_MUTE), wrap=False),
                    css_=k.st(display="flex", flex_direction="column", justify_content="center"),
                ),
                left=10,
            ),
        ),
        css_=k.st(display="flex", flex_direction="row", align_items="center",
                  margin="18px 18px 14px 18px", flex="0 0 auto"),
    )

    items = []
    for key, title, icon_data in NAV_ITEMS:
        selected = key == active
        item_inner = k.el(
            k.icon(icon_data, 17, k.c(k.GREEN) if selected else k.c(k.TEXT_DIM))
            + k.m(k.t(title, 13, k.c(k.TEXT) if selected else k.c(k.TEXT_DIM),
                      weight="semibold" if selected else None, wrap=False), left=10),
            css_=k.st(display="flex", flex_direction="row", align_items="center"),
        )
        items.append(
            k.el(
                item_inner,
                css_=k.st(border_radius="10px", padding="9px 12px", margin="2px 0",
                          background=k.c(k.SELECTED) if selected else "transparent"),
                cls="click" if selected else "click hov",
                a=k.act("nav", key),
            )
        )
    nav = k.el("".join(items), css_=k.st(display="flex", flex_direction="column", margin="4px 10px 0 10px"))

    pill_inner = k.el(
        k.row(
            0,
            k.m(
                k.dot(k.c(k.TEXT_MUTE), 8, k="pillDot"),
                right=8,
            ),
            k.el(
                k.t(state.mode_text(), 12.5, k.c(k.TEXT), weight="semibold", wrap=False, k="pillTitle")
                + k.t(state.pill_sub_text(), 10.5, k.c(k.TEXT_MUTE), wrap=False, k="pillSub"),
                css_=k.st(display="flex", flex_direction="column", flex="1 1 auto", min_width="0"),
            ),
        ),
        css_=k.st(display="flex", flex_direction="row", align_items="center", min_width="0"),
    )
    pill = k.el(
        pill_inner,
        css_=k.st(background=k.c(k.RAISED), border=f"1px solid {k.c(k.BORDER)}",
                  border_radius="12px", padding="10px 12px", margin="0 0 8px"),
    )
    footer = k.el(
        pill + k.m(k.ghost("Свернуть в трей", a=k.act("hide_to_tray")), top=0),
        css_=k.st(display="flex", flex_direction="column", margin="0 12px 14px 12px", flex="0 0 auto"),
    )

    return k.el(
        logo + k.el(nav, css_=k.st(flex="1 1 auto", min_height="0", overflow="hidden")) + footer,
        css_=k.st(width="232px", flex="0 0 232px", background=k.c(k.SIDEBAR),
                  border_right=f"1px solid {k.c(k.BORDER)}", display="flex",
                  flex_direction="column", min_height="0"),
    )


def window_button(glyph: str, danger: bool, a: dict, k_key: str | None = None) -> str:
    css = k.st(width="38px", height="30px", border_radius="8px", background="transparent",
               display="flex", align_items="center", justify_content="center",
               margin="2px", flex="0 0 auto")
    cls = "click hov-red" if danger else "click hov"
    return k.el(k.icon(glyph, 11, k.c(k.TEXT_DIM), 1.5, k=k_key), css_=css, cls=cls, a=a)


def header(state, active: str) -> str:
    title, subtitle = TITLES.get(active, TITLES["home"])
    titles = k.el(
        k.t(title, 19, k.c(k.TEXT), weight="semibold", wrap=False, k="screenTitle")
        + k.t(subtitle, 11.5, k.c(k.TEXT_MUTE), wrap=False, k="screenSubtitle"),
        css_=k.st(display="flex", flex_direction="column", flex="1 1 auto", min_width="0"),
    )
    drag = k.el(titles, css_=k.st(display="flex", flex_direction="column", flex="1 1 auto",
                                  min_width="0", cursor="default"), extra="data-drag=\"1\"")
    right = k.el(
        k.icon_button(k.ICON_MOON, "Светлая или тёмная тема", a=k.act("toggle_theme"))
        + k.m(k.ghost("Отключить всё", a=k.act("stop_all")), left=8)
        + k.m(k.ghost("Выход", a=k.act("exit")), left=8, right=12)
        + ("" if getattr(state, "native_frame", False) else
           window_button(k.ICON_MINUS, False, k.act("minimize"))
           + window_button(k.ICON_SQUARE, False, k.act("maximize"), k_key="maxGlyph")
           + window_button(k.ICON_CLOSE, True, k.act("close"))),
        css_=k.st(display="flex", flex_direction="row", align_items="center", flex="0 0 auto"),
    )
    return k.el(drag + right, css_=k.st(
        height="64px", flex="0 0 64px", display="flex", flex_direction="row",
        align_items="center", justify_content="space-between", gap="12px",
        border_bottom=f"1px solid {k.c(k.BORDER)}", background=k.c(k.BG),
        padding="0 12px 0 24px",
    ))


def shell(state, active: str, content: str, overlay: str = "") -> str:
    body = k.el(k.el(content, cls="content"), css_=k.st(
        flex="1 1 auto", min_height="0", display="flex", flex_direction="column",
        padding="10px 24px 18px 24px",
    ))
    main = k.el(header(state, active) + body,
                css_=k.st(flex="1 1 auto", min_width="0", display="flex", flex_direction="column"))
    handles = "" if getattr(state, "native_frame", False) else "".join(
        f'<div class="resize-handle rs-{edge}" data-resize="{edge}"></div>'
        for edge in ("r", "b", "br")
    )
    return k.el(
        sidebar(state, active) + main + overlay + handles,
        css_=k.st(display="flex", flex_direction="row", height="100%"),
    )
