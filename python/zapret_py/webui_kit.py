"""Компоненты web-UI в стиле bypass-tray (MIT, см. webui/css/README.md).

CSS берётся из образца как есть (`webui/css/tokens.css`, `app.css`, `map.css`),
поэтому здесь только элементы с нужными классами и разметкой.
Действия остаются нашими: data-a / data-args → Api.call, data-in → set_text.
"""
from __future__ import annotations

import json
from html import escape

# ---------------------------------------------------------------- Иконки (24×24, stroke)
ICON_PATHS = {
    "alert": '<circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/>'
             '<line x1="12" y1="16" x2="12.01" y2="16"/>',
    "warn": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 '
            '1.73-3z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    "info": '<circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/>'
            '<line x1="12" y1="8" x2="12.01" y2="8"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "x": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    "refresh": '<path d="M21 12a9 9 0 1 1-2.64-6.36"/><polyline points="21 3 21 9 15 9"/>',
    "search": '<circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
    "chevron": '<polyline points="9 18 15 12 9 6"/>',
    "shield": '<path d="M20 13c0 5-3.5 7.5-8 9-4.5-1.5-8-4-8-9V6l8-3 8 3z"/>',
    "globe": '<circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/>'
             '<path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 '
             '15.3 15.3 0 0 1 4-10z"/>',
    "route": '<circle cx="6" cy="19" r="3"/><path d="M9 19h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 '
             '0-7H15"/><circle cx="18" cy="5" r="3"/>',
    "zap": '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
    "lock": '<rect width="18" height="11" x="3" y="11" rx="2" ry="2"/>'
            '<path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    "arrow": '<line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/>',
    "send": '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
    "home": '<path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
            '<polyline points="9 22 9 12 15 12 15 22"/>',
    "layers": '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/>'
              '<polyline points="2 12 12 17 22 12"/>',
    "activity": '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
    "list": '<line x1="8" y1="6" x2="21" y2="6"/><line x1="8" y1="12" x2="21" y2="12"/>'
            '<line x1="8" y1="18" x2="21" y2="18"/><line x1="3" y1="6" x2="3.01" y2="6"/>'
            '<line x1="3" y1="12" x2="3.01" y2="12"/><line x1="3" y1="18" x2="3.01" y2="18"/>',
    "settings": '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 '
                '0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 '
                '0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 '
                '2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 '
                '2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 '
                '2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/>'
                '<circle cx="12" cy="12" r="3"/>',
    "moon": '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><line x1="12" y1="2" x2="12" y2="4"/>'
           '<line x1="12" y1="20" x2="12" y2="22"/><line x1="2" y1="12" x2="4" y2="12"/>'
           '<line x1="20" y1="12" x2="22" y2="12"/><line x1="5" y1="5" x2="6.5" y2="6.5"/>'
           '<line x1="17.5" y1="17.5" x2="19" y2="19"/><line x1="19" y1="5" x2="17.5" y2="6.5"/>'
           '<line x1="6.5" y1="17.5" x2="5" y2="19"/>',
    "power": '<path d="M12 2v10"/><path d="M18.4 6.6a9 9 0 1 1-12.77.04"/>',
}


def esc(value) -> str:
    return escape(str(value), quote=True)


def tr(text) -> str:
    """Перевод статичной подписи по словарю loc (точное совпадение)."""
    try:
        from . import loc

        return loc.t(str(text))
    except Exception:  # noqa: BLE001 - перевод не должен ломать рендер
        return str(text)


def icon(name: str, cls: str = "icon") -> str:
    body = ICON_PATHS.get(name, ICON_PATHS["info"])
    return (f'<svg class="{cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            f'{body}</svg>')


def el(inner: str = "", *, cls: str = "", tag: str = "div", a: dict | None = None,
       k: str | None = None, title: str = "", extra: str = "", css_: str = "") -> str:
    attrs = []
    if cls:
        attrs.append(f'class="{cls}"')
    if css_:
        attrs.append(f'style="{css_}"')
    if title:
        attrs.append(f'title="{esc(title)}"')
    if a:
        attrs.append(f'data-a="{esc(a.get("a", ""))}"')
        attrs.append('data-args="{}"'.format(esc(json.dumps(a.get("args", []), ensure_ascii=False))))
    if k:
        attrs.append(f'data-k="{esc(k)}"')
    if extra:
        attrs.append(extra)
    return f'<{tag} {" ".join(attrs)}>{inner}</{tag}>'


def act(name: str, *args) -> dict:
    return {"a": name, "args": list(args)}


def st(**props) -> str:
    """Инлайн-стиль только для раскладки (отступы/флекс), вид задаёт CSS."""
    parts = []
    for key, value in props.items():
        if value is None or value == "":
            continue
        parts.append(f"{key.replace('_', '-')}:{value}")
    return ";".join(parts)


def spacer(height: float) -> str:
    return f'<div style="height:{height}px;flex:0 0 auto"></div>'


# ---------------------------------------------------------------- раскладка
def row(gap: float, *items: str) -> str:
    inner = "".join(item for item in items if item)
    return f'<div style="display:flex;align-items:center;gap:{gap}px;min-width:0">{inner}</div>'


def col(gap: float, *items: str) -> str:
    inner = "".join(item for item in items if item)
    return f'<div style="display:flex;flex-direction:column;gap:{gap}px;min-width:0">{inner}</div>'


def spaced(child: str, top: float = 0, bottom: float = 0, left: float = 0, right: float = 0) -> str:
    return f'<div style="margin:{top}px {right}px {bottom}px {left}px">{child}</div>'


# ---------------------------------------------------------------- карточки
def card(*parts: str, cls: str = "") -> str:
    body = "".join(part for part in parts if part)
    return el(body, cls=("card " + cls).strip(), tag="section")


def card_head(title: str, hint: str = "", right: str = "") -> str:
    parts = [f'<h2 class="card__title">{esc(tr(title))}</h2>']
    if hint:
        parts.append(f'<span class="card__hint">{esc(tr(hint))}</span>')
    if right:
        parts.append(f'<div style="margin-left:auto;display:flex;gap:8px;align-items:center">'
                     f'{right}</div>')
    return el("".join(parts), cls="card__head")


def page_title(text: str) -> str:
    return f'<h1 class="page-title">{esc(tr(text))}</h1>'


def muted(text: str, tag: str = "div") -> str:
    return f'<{tag} class="muted">{esc(text)}</{tag}>'


# ---------------------------------------------------------------- контролы
def button(label: str, *, primary: bool = False, danger: bool = False, outline: bool = False,
           small: bool = False, disabled: bool = False, icon_name: str = "",
           a: dict | None = None, k: str | None = None, title: str = "") -> str:
    cls = "button"
    if primary:
        cls += " button--primary"
    if danger:
        cls += " button--danger"
    if outline:
        cls += " button--outline"
    if small:
        cls += " button--small"
    inner = (icon(icon_name, "icon icon--sm") if icon_name else "") + esc(tr(label))
    return el(inner, cls=cls, tag="button", a=a, k=k, title=title,
              extra=' type="button"' + (" disabled" if disabled else ""))


def icon_button(icon_name: str, *, a: dict | None = None, title: str = "", k: str | None = None,
                cls: str = "icon-button") -> str:
    return el(icon(icon_name, "icon-button__icon"), cls=cls, tag="button", a=a, title=title, k=k)


def chip(label: str, *, active: bool = False, count: int | None = None,
         a: dict | None = None) -> str:
    inner = esc(tr(label))
    if count is not None:
        inner += f'<span class="chip__count">{int(count)}</span>'
    return el(inner, cls="chip" + (" is-active" if active else ""), tag="button", a=a)


def chips(*items: str) -> str:
    return el("".join(item for item in items if item), cls="chips")


def search(k: str, placeholder: str, value: str = "", extra: str = "") -> str:
    return (f'<input class="search" type="search" data-in="{esc(k)}" '
            f'placeholder="{esc(placeholder)}" value="{esc(value)}" {extra}>')


def badge(text: str, kind: str = "") -> str:
    cls = "badge" + (f" badge--{kind}" if kind else "")
    return f'<span class="{cls}">{esc(tr(text))}</span>'


def dot(kind: str = "off") -> str:
    return f'<span class="dot dot--{kind}"></span>'


def kv(label: str, value: str, kind: str = "") -> str:
    cls = "kv" + (f" kv--{kind}" if kind else "")
    return f'<div class="{cls}"><span>{esc(tr(label))}</span><span>{esc(tr(value))}</span></div>'


def progress(percent: float) -> str:
    width = max(0.0, min(100.0, float(percent or 0)))
    return f'<div class="progress"><div class="progress__bar" style="width:{width:.0f}%"></div></div>'


def status(text: str, detail: str = "", time_: str = "") -> str:
    parts = [f'<span class="status__text">{esc(tr(text))}</span>']
    if detail:
        parts.append(f'<span class="status__detail">{esc(detail)}</span>')
    if time_:
        parts.append(f'<span class="status__time">{esc(time_)}</span>')
    return el("".join(parts), cls="status")


def toolbar(*parts: str) -> str:
    return el("".join(part for part in parts if part), cls="toolbar")


def toolbar_spacer() -> str:
    return '<span class="toolbar__spacer"></span>'


def actions(*parts: str) -> str:
    return el("".join(part for part in parts if part), cls="actions")


def panel_intro(text: str = "", *extra: str) -> str:
    body = f'<p class="panel-intro__text">{esc(text)}</p>' if text else ""
    body += "".join(part for part in extra if part)
    return el(body, cls="panel-intro")


def legend(items: list[tuple[str, str]]) -> str:
    body = "".join(
        f'<span class="legend__item">{icon(name)}<span>{esc(label)}</span></span>'
        for name, label in items
    )
    return el(body, cls="legend")


def tile(name: str, detail: str = "", note: str = "", note_kind: str = "",
         a: dict | None = None, badges: str = "", k: str | None = None) -> str:
    head = f'<span class="tile__name">{esc(tr(name))}</span>{badges}'
    body = [el(head, cls="tile__head")]
    if detail:
        body.append(f'<div class="tile__detail">{esc(detail)}</div>')
    if note:
        cls = "tile__note" + (f" tile__note--{note_kind}" if note_kind else "")
        body.append(f'<div class="{cls}">{esc(note)}</div>')
    cls = "tile" + (" tile--action" if a else "")
    return el("".join(body), cls=cls, a=a, tag="button" if a else "div", k=k)


# ---------------------------------------------------------------- формы
def field(label: str, control: str, hint: str = "", k: str | None = None) -> str:
    body = f'<span class="field__label">{esc(tr(label))}</span>' if label else ""
    body += el(control, cls="field__row")
    if hint:
        body += f'<span class="field__hint">{esc(hint)}</span>'
    return el(body, cls="field", k=k)


def switch(label: str, *, on: bool, a: dict, k: str | None = None) -> str:
    checked = " checked" if on else ""
    args = esc(json.dumps(a["args"], ensure_ascii=False))
    key_attr = f' data-k="{esc(k)}"' if k else ""
    return (f'<label class="switch"{key_attr}>'
            f'<input type="checkbox"{checked} data-a="{esc(a["a"])}" data-args="{args}">'
            f'<span>{esc(tr(label))}</span></label>')


def select(options: list[tuple[str, str]], *, value: str, a: dict, k: str | None = None,
           disabled: bool = False, label: str = "") -> str:
    chosen = "".join(
        f'<option value="{esc(key)}"{" selected" if key == value else ""}>{esc(tr(text))}</option>'
        for key, text in options
    )
    extra = ' disabled' if disabled else ""
    aria = f' aria-label="{esc(label)}"' if label else ""
    key_attr = f' data-k="{esc(k)}"' if k else ""
    return (f'<select class="search" data-a="{esc(a["a"])}" '
            f'data-args="{esc(json.dumps(a["args"], ensure_ascii=False))}"{key_attr}{aria}{extra}>'
            f'{chosen}</select>')


def text_input(k: str, value: str, placeholder: str = "", extra: str = "", cls: str = "search") -> str:
    return (f'<input class="{cls}" type="text" data-in="{esc(k)}" value="{esc(value)}" '
            f'placeholder="{esc(placeholder)}" {extra}>')


def radio_group(name: str, items: list[tuple[str, str, bool]], a_name: str) -> str:
    body = []
    for value, label, active in items:
        checked = " checked" if active else ""
        body.append(
            f'<label class="switch"><input type="radio" name="{esc(name)}"{checked} '
            f'data-a="{esc(a_name)}" data-args="{esc(json.dumps([value], ensure_ascii=False))}">'
            f'<span>{esc(tr(label))}</span></label>')
    return el("".join(body), cls="field__row")


def accordion(title: str, body: str, *, open: bool = False, k_section: str = "") -> str:
    opened = " open" if open else ""
    marker = f' data-settings-section="{esc(k_section)}"' if k_section else ""
    return (f'<details class="accordion"{opened}{marker}>'
            f'<summary class="accordion__head">{esc(tr(title))}'
            f'{icon("chevron", "accordion__chevron")}</summary>'
            f'<div class="accordion__body">{body}</div></details>')

# ---------------------------------------------------------------- цвета для снимков
# Совместимость: webui.py собирает точечные снимки статусов по этим строкам.
TEXT = "var(--text)"
TEXT_DIM = "var(--text-2)"
TEXT_MUTE = "var(--text-muted)"
GREEN = "var(--success)"
RED = "var(--error)"
BLUE = "var(--accent)"
AMBER = "var(--warn)"
CARD = "var(--surface)"
RAISED = "var(--surface-2)"
BORDER = "var(--border)"
BORDER_STRONG = "var(--border-strong)"
SELECTED = "var(--surface-3)"
SIDEBAR = "var(--surface)"
BG = "var(--bg)"
CHIP_ON = "var(--surface-3)"
CHIP_OFF = "var(--surface-2)"
BLUE_BG = "var(--success-tint)"
GREEN_BG = "var(--success-tint)"
ACCENT_FG = "var(--accent-contrast)"
TRACK = "var(--surface-3)"


def c(value: str) -> str:
    return value

def cause_text(cause: str | None, error: str | None) -> str:
    return cause or error or "сеть"
