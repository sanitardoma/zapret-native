"""Порт native/src/Ui.cs (и внутренних Kit-хелперов из Screens.cs) на HTML.

Правило паритета: сначала правим C#-версию, потом этот файл. Каждая функция
повторяет одноимённую из C# и принимает те же параметры, поэтому перенос
изменений — механическая работа, а не переписывание интерфейса.

Размеры WPF (DIP) = CSS-пиксели: масштаб DPI компенсируется в app.js.
"""
from __future__ import annotations

import html as _html
import json
import math
import re

from . import loc

# --- палитра: ключи из native/src/Theme.cs ---
BG = "bg"
SIDEBAR = "sidebar"
CARD = "card"
RAISED = "raised"
BORDER = "border"
BORDER_STRONG = "border-strong"
TEXT = "text"
TEXT_DIM = "text-dim"
TEXT_MUTE = "text-mute"
GREEN = "green"
GREEN_BG = "green-bg"
BLUE = "blue"
BLUE_BG = "blue-bg"
RED = "red"
RED_BG = "red-bg"
AMBER = "amber"
AMBER_BG = "amber-bg"
HOVER = "hover"
SELECTED = "selected"
CHIP_ON = "chip-on"
CHIP_OFF = "chip-off"
ACCENT_FG = "accent-fg"
TRACK = "track"


def c(name: str) -> str:
    """Цвет палитры: C# Brush → CSS-переменная темы."""
    return f"var(--{name})"


def esc(value) -> str:
    return _html.escape(str(value), quote=True)


def st(**props) -> str:
    parts = []
    for key, value in props.items():
        if value is None:
            continue
        parts.append("{}:{}".format(key.replace("_", "-"), value))
    return ";".join(parts)


def act(name: str, *args) -> dict:
    """Действие: имя метода Api.call и его аргументы."""
    return {"a": name, "args": list(args)}


def _attrs(*, a: dict | None = None, k: str | None = None, cls: str = "", extra: str = "") -> str:
    attrs = []
    if cls:
        attrs.append(f'class="{cls}"')
    if a:
        attrs.append('data-a="{}"'.format(esc(a["a"])))
        attrs.append("data-args=\"{}\"".format(esc(json.dumps(a["args"], ensure_ascii=False))))
    if k:
        attrs.append(f'data-k="{esc(k)}"')
    if extra:
        attrs.append(extra)
    return (" " + " ".join(attrs)) if attrs else ""


def el(inner: str = "", *, tag: str = "div", css_: str = "", cls: str = "",
       a: dict | None = None, k: str | None = None, extra: str = "") -> str:
    style = f' style="{css_}"' if css_ else ""
    return "<{}{}{}{}{}>{}</{}>".format(tag, style, _attrs(a=a, k=k, cls=cls, extra=extra), "", "", inner, tag)


def m(element: str, top: float = 0, right: float = 0, bottom: float = 0, left: float = 0) -> str:
    """Margin как у WPF FrameworkElement.Margin."""
    return el(element, css_=st(margin=f"{top}px {right}px {bottom}px {left}px"))


# ---------------------------------------------------------------- TextBlock
def t(text, size=12, color=None, *, weight=None, width=None, align=None,
      wrap=True, margin=None, k=None, cls="", line=None, family=None,
      trim=False) -> str:
    # Ui.T: подпись переводится по русскому ключу (native/src/Loc.cs).
    text = loc.t(str(text))
    css = st(
        font_size=f"{size}px",
        color=color or c(TEXT),
        font_weight=("600" if weight == "semibold" else ("700" if weight == "bold" else weight)),
        width=(f"{width}px") if isinstance(width, (int, float)) else width,
        text_align=align,
        white_space=("normal" if wrap else "nowrap"),
        overflow="hidden" if trim else None,
        text_overflow="ellipsis" if trim else None,
        margin=margin,
        line_height=line,
        font_family=family,
        flex="0 1 auto",
    )
    return el(esc(text), css_=css, k=k, cls=cls)


def h1(text, *, k=None) -> str:
    return t(text, 24, c(TEXT), weight="semibold", k=k)


def h2(text, *, k=None) -> str:
    return t(text, 15, c(TEXT), weight="semibold", k=k)


def body(text, *, k=None) -> str:
    return t(text, 13, c(TEXT_DIM), k=k)


def small(text, *, k=None, cls="") -> str:
    return t(text, 11.5, c(TEXT_MUTE), k=k, cls=cls)


def mono(text, *, size=12, color=None, k=None, cls="sel") -> str:
    return t(text, size, color or c(TEXT_DIM), k=k, family="Consolas, monospace", cls=cls)


# ---------------------------------------------------------------- Иконки
_TOKEN = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|-?\d*\.?\d+(?:[eE][-+]?\d+)?")


def _arc_points(x1, y1, rx, ry, phi, large, sweep, x2, y2, samples=48):
    """Точки эллиптической дуги SVG (spec F.6.5) для подсчёта границ."""
    if rx == 0 or ry == 0 or (x1 == x2 and y1 == y2):
        return [(x1, y1), (x2, y2)]
    rx, ry = abs(rx), abs(ry)
    rad = math.radians(phi % 360)
    cos_phi, sin_phi = math.cos(rad), math.sin(rad)
    dx, dy = (x1 - x2) / 2.0, (y1 - y2) / 2.0
    x1p = cos_phi * dx + sin_phi * dy
    y1p = -sin_phi * dx + cos_phi * dy
    scale = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if scale > 1:
        rx *= math.sqrt(scale)
        ry *= math.sqrt(scale)
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    factor = 0.0 if den == 0 else math.sqrt(max(0.0, num / den))
    if large == sweep:
        factor = -factor
    cxp = factor * rx * y1p / ry
    cyp = -factor * ry * x1p / rx
    cx = cos_phi * cxp - sin_phi * cyp + (x1 + x2) / 2.0
    cy = sin_phi * cxp + cos_phi * cyp + (y1 + y2) / 2.0

    def angle(ux, uy, vx, vy):
        dot = ux * vx + uy * vy
        length = math.hypot(ux, uy) * math.hypot(vx, vy)
        if length == 0:
            return 0.0
        value = max(-1.0, min(1.0, dot / length))
        sign = -1.0 if (ux * vy - uy * vx) < 0 else 1.0
        return sign * math.acos(value)

    theta1 = angle(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    delta = angle((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and delta > 0:
        delta -= 2 * math.pi
    elif sweep and delta < 0:
        delta += 2 * math.pi
    points = []
    for i in range(samples + 1):
        theta = theta1 + delta * i / samples
        px = cx + rx * math.cos(theta) * cos_phi - ry * math.sin(theta) * sin_phi
        py = cy + rx * math.cos(theta) * sin_phi + ry * math.sin(theta) * cos_phi
        points.append((px, py))
    return points


def path_bounds(data: str):
    """Границы геометрии: WPF Stretch=Uniform масштабирует путь по его bounds."""
    tokens = _TOKEN.findall(data)
    points: list[tuple[float, float]] = []
    cx = cy = 0.0
    start = (0.0, 0.0)
    command = ""
    i = 0
    n = len(tokens)

    def num():
        nonlocal i
        value = float(tokens[i])
        i += 1
        return value

    while i < n:
        token = tokens[i]
        if token.isalpha():
            command = token
            i += 1
            if command in "Zz":
                cx, cy = start
                points.append((cx, cy))
                continue
        if command in "Mm":
            x, y = num(), num()
            if command == "m":
                cx, cy = cx + x, cy + y
            else:
                cx, cy = x, y
            start = (cx, cy)
            points.append((cx, cy))
            command = "l" if command == "m" else "L"
        elif command in "Ll":
            x, y = num(), num()
            cx, cy = (cx + x, cy + y) if command == "l" else (x, y)
            points.append((cx, cy))
        elif command in "Hh":
            x = num()
            cx = cx + x if command == "h" else x
            points.append((cx, cy))
        elif command in "Vv":
            y = num()
            cy = cy + y if command == "v" else y
            points.append((cx, cy))
        elif command in "Cc":
            x1, y1, x2, y2, x, y = (num() for _ in range(6))
            if command == "c":
                x1, y1, x2, y2, x, y = cx + x1, cy + y1, cx + x2, cy + y2, cx + x, cy + y
            points.extend([(x1, y1), (x2, y2), (x, y)])
            cx, cy = x, y
        elif command in "SsQq":
            if command in "Ss":
                x2, y2, x, y = (num() for _ in range(4))
                if command == "s":
                    x2, y2, x, y = cx + x2, cy + y2, cx + x, cy + y
                points.extend([(x2, y2), (x, y)])
            else:
                x1, y1, x, y = (num() for _ in range(4))
                if command == "q":
                    x1, y1, x, y = cx + x1, cy + y1, cx + x, cy + y
                points.extend([(x1, y1), (x, y)])
            cx, cy = x, y
        elif command in "Tt":
            x, y = num(), num()
            cx, cy = (cx + x, cy + y) if command == "t" else (x, y)
            points.append((cx, cy))
        elif command in "Aa":
            rx, ry, rot, large, sweep, x, y = (num() for _ in range(7))
            if command == "a":
                x, y = cx + x, cy + y
            points.extend(_arc_points(cx, cy, rx, ry, rot, int(large), int(sweep), x, y))
            cx, cy = x, y
        else:
            i += 1
    if not points:
        return (0.0, 0.0, 24.0, 24.0)
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    left, top = min(xs), min(ys)
    width = max(max(xs) - left, 0.01)
    height = max(max(ys) - top, 0.01)
    return (left, top, width, height)


def icon(data: str, size: float, stroke: str, thickness: float = 1.7, *, k=None) -> str:
    """Ui.Icon: путь 24×24, Stretch=Uniform, толщина штриха не масштабируется."""
    x, y, w, h = path_bounds(data)
    key = (f' data-k="{esc(k)}"') if k else ""
    return (
        f'<svg{key} viewBox="{x:.3f} {y:.3f} {w:.3f} {h:.3f}" width="{size}" height="{size}" '
        f'preserveAspectRatio="xMidYMid meet" fill="none" stroke="{stroke}" stroke-width="{thickness}" '
        'stroke-linecap="round" stroke-linejoin="round" style="flex:0 0 auto">'
        f'<path d="{data}" vector-effect="non-scaling-stroke"/></svg>'
    )


ICON_SHIELD = "M12 2 L20 5 V11 C20 16 16.5 20.2 12 22 C7.5 20.2 4 16 4 11 V5 Z"
ICON_HOME = "M3 11 L12 3 L21 11 V21 H14 V14 H10 V21 H3 Z"
ICON_GRID = "M3 3 H10 V10 H3 Z M14 3 H21 V10 H14 Z M3 14 H10 V21 H3 Z M14 14 H21 V21 H14 Z"
ICON_PULSE = "M2 12 H6 L9 5 L13 19 L16 12 H22"
ICON_LINES = "M4 6 H20 M4 12 H20 M4 18 H14"
ICON_SLIDERS = "M4 7 H20 M4 12 H20 M4 17 H20"
ICON_MOON = "M15 3 A9 9 0 1 0 21 15 A7 7 0 0 1 15 3 Z"
ICON_MINUS = "M5 12 H19"
ICON_SQUARE = "M6 6 H18 V18 H6 Z"
ICON_RESTORE = "M8 8 H16 V16 H8 Z M4 4 H12"
ICON_CLOSE = "M6 6 L18 18 M18 6 L6 18"
ICON_LEFT = "M15 6 L9 12 L15 18"
ICON_RIGHT = "M9 6 L15 12 L9 18"
ICON_GLOBE = "M12 2 A10 10 0 1 0 12.01 2 M2 12 H22 M12 2 C16 6 16 18 12 22 M12 2 C8 6 8 18 12 22"


# ---------------------------------------------------------------- Контейнеры
def card(child: str, padding: float = 18, *, k=None) -> str:
    return el(child, css_=st(
        background=c(CARD),
        border=f"1px solid {c(BORDER)}",
        border_radius="14px",
        padding=f"{padding}px",
        flex="0 0 auto",
    ), k=k)


def row(gap: float, *items) -> str:
    inner = "".join(item for item in items if item)
    return el(inner, css_=st(display="flex", flex_direction="row", gap=f"{gap}px",
                               align_items="flex-start", min_width="0", flex="0 0 auto"))


def col(gap: float, *items) -> str:
    inner = "".join(item for item in items if item)
    return el(inner, css_=st(display="flex", flex_direction="column", gap=f"{gap}px",
                               align_items="stretch", min_width="0", flex="0 0 auto"))


def grow(child: str) -> str:
    return el(child, css_=st(flex="1 1 auto", min_width="0", display="flex", flex_direction="column"))


def grid(columns, *children) -> str:
    """Grid: columns — список ширин ('star', 'auto' или число px)."""
    template = []
    for item in columns:
        if item == "star":
            template.append("minmax(0,1fr)")
        elif item == "auto":
            template.append("auto")
        else:
            template.append(f"{item}px")
    inner = "".join(children)
    return el(inner, css_=st(display="grid", grid_template_columns=" ".join(template),
                               align_items="start", flex="0 0 auto"))


def canvas(width: float, height: float) -> str:
    return el("", css_=st(position="relative", width=f"{width}px", height=f"{height}px",
                           flex="0 0 auto"))


def place(canvas_html: str, element: str, left: float, top: float, width: float | None = None) -> str:
    """Canvas.SetLeft/SetTop: элемент позиционируется абсолютно внутри canvas."""
    css = st(position="absolute", left=f"{left}px", top=f"{top}px",
             width=(f"{width}px") if width else None, margin="0")
    marker = "</div>"
    index = canvas_html.rfind(marker)
    return canvas_html[:index] + el(element, css_=css) + canvas_html[index:]


def spacer(height: float = 0, width: float = 0) -> str:
    if height:
        return el("", css_=st(height=f"{height}px", flex="0 0 auto"))
    return el("", css_=st(width=f"{width}px", flex="0 0 auto"))


def dot(color: str, size: float, *, k=None) -> str:
    return el("", css_=st(width=f"{size}px", height=f"{size}px",
                           border_radius="50%", background=color, flex="0 0 auto"), k=k)


def divider() -> str:
    return el("", css_=st(height="1px", background=c(BORDER), margin="8px 0"))


def line_svg(width: float, height: float, coords, stroke: str, thickness: float = 1.6,
             dashed: bool = False, *, k=None) -> str:
    """Line из WPF: координаты в системе канвы."""
    x1, y1, x2, y2 = coords
    dash = ' stroke-dasharray="4 4"' if dashed else ""
    return (
        '<svg data-k="{}" width="{}" height="{}" viewBox="0 0 {} {}" fill="none" '
        'stroke="{}" stroke-width="{}" stroke-linecap="round"{}>'
        '<line x1="{}" y1="{}" x2="{}" y2="{}" vector-effect="non-scaling-stroke"/></svg>'
    ).format(esc(k or ""), width, height, width, height, stroke, thickness, dash, x1, y1, x2, y2)


# ---------------------------------------------------------------- Элементы управления
def chip(text: str, active: bool, *, a: dict | None = None, k: str | None = None,
         box_k: str | None = None, tooltip: str | None = None) -> str:
    css = st(
        background=c(CHIP_ON) if active else c(CHIP_OFF),
        border="1px solid %s" % (c(GREEN) if active else c(BORDER)),
        border_radius="999px",
        padding="7px 13px",
        flex="0 0 auto",
    )
    return el(t(text, 12.5, c(GREEN) if active else c(TEXT_DIM), weight="semibold", wrap=False, k=k),
              css_=css, cls=("click hov" if not active else "click"), a=a, k=box_k,
              extra=(f'title="{esc(tooltip)}"') if tooltip else "")


def button(text: str, primary: bool, *, a: dict | None = None, k: str | None = None,
           box_k: str | None = None) -> str:
    css = st(
        background=c(GREEN) if primary else c(RAISED),
        border="1px solid %s" % (c(GREEN) if primary else c(BORDER)),
        border_radius="10px",
        padding="9px 15px",
        flex="0 0 auto",
    )
    label = t(text, 13, c(ACCENT_FG) if primary else c(TEXT), weight="semibold", wrap=False, k=k)
    return el(label, css_=css, cls=("click" if primary else "click hov"), a=a, k=box_k)


def ghost(text: str, *, a: dict | None = None, k: str | None = None) -> str:
    css = st(
        background="transparent",
        border=f"1px solid {c(BORDER)}",
        border_radius="10px",
        padding="7px 12px",
        flex="0 0 auto",
    )
    return el(t(text, 12.5, c(TEXT_DIM), weight="semibold", wrap=False, k=k), css_=css, cls="click hov", a=a)


def link(text: str, *, a: dict | None = None) -> str:
    return el(t(text, 12.5, c(BLUE), wrap=False), css_=st(flex="0 0 auto"), cls="click", a=a)


def icon_button(data: str, tooltip: str, *, a: dict | None = None, k: str | None = None,
                size: float = 16, box: float = 32) -> str:
    css = st(width=f"{box}px", height=f"{box}px", border_radius="8px",
             background="transparent", display="flex", align_items="center",
             justify_content="center", flex="0 0 auto")
    return el(icon(data, size, c(TEXT_DIM), k=k), css_=css, cls="click hov", a=a,
              extra=f'title="{esc(tooltip)}"')


def switch(on: bool, *, a: dict | None = None, k: str | None = None) -> str:
    """Ui.Switch: дорожка 42×24, бегунок 18 с отступом 3 и сдвигом 18."""
    track = el("", css_=st(width="18px", height="18px", border_radius="50%", background="#FFFFFF",
                           position="absolute", left="3px", top="3px",
                           transform="translateX(18px)" if on else "none",
                           transition="transform .12s ease"))
    return el(track, css_=st(
        width="42px", height="24px", border_radius="12px", position="relative",
        background=c(GREEN) if on else c(TRACK), flex="0 0 auto",
    ), cls="click", a=a, k=k)


def badge(text: str, fg: str, bg: str) -> str:
    return el(t(text, 10.5, fg, weight="semibold", wrap=False),
              css_=st(background=bg, border_radius="999px", padding="3px 9px", flex="0 0 auto"))


def text_input(value: str, *, name: str | None = None, multiline: bool = False,
               password: bool = False, width: float | None = None, k: str | None = None,
               placeholder: str | None = None) -> str:
    """Ui.Input: TextBox с сохранением по паузе в наборе (350 мс, как в C#)."""
    css = st(
        font_size="13px",
        color=c(TEXT),
        background=c(RAISED),
        border=f"1px solid {c(BORDER)}",
        border_radius="4px",
        padding="8px 10px",
        width=(f"{width}px") if width else "100%",
        min_height=("96px" if multiline else None),
        resize="vertical" if multiline else None,
        flex="0 0 auto",
        font_family="Consolas, monospace" if password else None,
    )
    attrs = []
    if name:
        attrs.append(f'data-in="{esc(name)}"')
    if k:
        attrs.append(f'data-k="{esc(k)}"')
    if placeholder:
        attrs.append(f'placeholder="{esc(placeholder)}"')
    attr_text = (" " + " ".join(attrs)) if attrs else ""
    if multiline:
        return '<textarea style="{}"{}>{}</textarea>'.format(css, attr_text, esc(value or ""))
    return '<input type="text" style="{}" value="{}"{}>'.format(css, esc(value or ""), attr_text)


def picker(options: list[str], index: int, *, a: dict | None = None, k: str | None = None,
           width: float = 190) -> str:
    """Ui.Picker: ◀ значение ▶ в рамке."""
    current = index if 0 <= index < len(options) else 0
    label = t(options[current] if options else "—", 12.5, c(TEXT), align="center", wrap=False, k=k)
    label = el(label, css_=st(min_width=f"{width}px", flex="1 1 auto", padding="4px 0"))
    prev_button = icon_button(ICON_LEFT, "Предыдущий", a=act(a["a"], *a["args"], -1) if a else None, size=16, box=28)
    next_button = icon_button(ICON_RIGHT, "Следующий", a=act(a["a"], *a["args"], 1) if a else None, size=16, box=28)
    inner = el(prev_button + label + next_button,
               css_=st(display="flex", flex_direction="row", align_items="center", gap="2px"))
    return el(inner, css_=st(background=c(RAISED), border=f"1px solid {c(BORDER)}",
                              border_radius="10px", padding="2px 4px", flex="0 0 auto"))


def segment(options: list[str], index: int, *, a: dict | None = None) -> str:
    """Ui.Segment: группа вкладок в общей рамке."""
    chips = []
    for i, option in enumerate(options):
        selected = i == index
        label = t(option, 12.5, c(TEXT) if selected else c(TEXT_DIM), wrap=False)
        inner = el(label, css_=st(padding="4px 10px", flex="0 0 auto"))
        item_css = st(
            background=c(CARD) if selected else "transparent",
            border_radius="8px",
            padding="2px 4px",
            flex="0 0 auto",
            margin_left=("4px" if i else None),
        )
        chips.append(el(inner, css_=item_css, cls="click",
                        a=act(a["a"], *a["args"], i) if a else None))
    inner = el("".join(chips), css_=st(display="flex", flex_direction="row", align_items="center"))
    return el(inner, css_=st(background=c(RAISED), border=f"1px solid {c(BORDER)}",
                              border_radius="11px", padding="4px",
                              display="inline-flex", align_self="flex-start", flex="0 0 auto"))


def progress(value: float, *, k: str | None = None) -> str:
    """ProgressBar: дорожка 6px с зелёной заливкой."""
    fill = el("", css_=st(height="100%", background=c(GREEN), border_radius="3px",
                          width=f"{max(0.0, min(100.0, value))}%"))
    return el(fill, css_=st(height="6px", background=c(RAISED), border_radius="3px",
                            overflow="hidden", flex="0 0 auto"), k=k)


# ---------------------------------------------------------------- Составные строки
def row_item(title: str, subtitle: str | None, right: str | None, *, k: str | None = None) -> str:
    """Ui.RowItem: слева заголовок и подсказка, справа элемент управления."""
    text_parts = [t(title, 13, c(TEXT), weight="semibold")]
    if subtitle:
        text_parts.append(m(t(subtitle, 11.5, c(TEXT_MUTE), wrap=True), top=2))
    left = el("".join(text_parts), css_=st(display="flex", flex_direction="column", flex="1 1 auto",
                                            min_width="0"))
    inner = left + (el(right, css_=st(flex="0 0 auto", display="flex", align_items="center"))
                    if right else "")
    return el(inner, css_=st(display="flex", flex_direction="row", align_items="center",
                              gap="12px", padding="6px 0"), k=k)


def section_header(title: str, hint: str | None) -> str:
    parts = [t(title, 13, c(TEXT), weight="semibold")]
    if hint:
        parts.append(m(t(hint, 11.5, c(TEXT_MUTE), margin="3px 0 0"), top=3))
    return el("".join(parts), css_=st(display="flex", flex_direction="column", margin="4px 0 6px"))


def card_header(title: str, hint: str | None, right: str | None) -> str:
    """Kit.CardHeader: заголовок карточки с подсказкой и опциональным элементом справа."""
    parts = [t(title, 15, c(TEXT), weight="semibold")]
    if hint:
        parts.append(m(t(hint, 11.5, c(TEXT_MUTE), margin="3px 0 0"), top=3))
    left = el("".join(parts), css_=st(display="flex", flex_direction="column", flex="1 1 auto", min_width="0"))
    inner = left + (el(right, css_=st(flex="0 0 auto", display="flex", align_items="center")) if right else "")
    return el(inner, css_=st(display="flex", flex_direction="row", align_items="center",
                              gap="12px", margin="0 0 14px"))


def status_line(label: str, value: str, color: str) -> str:
    """Kit.StatusLine: точка, подпись, значение."""
    inner = dot(color, 7) + m(t(label, 12, c(TEXT_DIM), wrap=False), left=7, right=6) + \
        t(value, 12, color, weight="semibold", wrap=False)
    return el(el(inner, css_=st(display="flex", flex_direction="row", align_items="center")),
              css_=st(margin="3px 0"))


def cause_text(cause: str | None, error: str | None) -> str:
    if cause:
        return cause
    return error or "сеть"


def scroll(content: str, *, k: str | None = None) -> str:
    """Ui.Scroll: вертикальная прокрутка контента экрана."""
    return el(content, cls="content", k=k or "content")
