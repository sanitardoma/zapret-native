"""Оверлеи web-UI в стиле bypass-tray: мастер первого запуска и командная палитра.

Мастер — `.overlay > .overlay__panel > .wizard-card` с `ol.wizard-steps`,
телом шага в `.wizard-panel` и футером `.wizard-footer` («Назад»,
«Пропустить», «Далее»/«Готово»). Палитра — поле `#paletteInput` и список
`.palette-list` из `.palette-item` (активный — `is-active`).
Действия (`data-a`) — прежние; шаги 0..3 из старого мастера сохранены.
"""
from __future__ import annotations

from . import webui_kit as k

# Состав команд палитры (PaletteWindow.BuildActions).
PALETTE_ACTIONS = [
    ("Включить / выключить обход", "Z", "toggle_bypass"),
    ("Подобрать пресет и включить", "скан", "start_scan"),
    ("Диагноз DPI", "объяснить блокировки", "diagnose"),
    ("Отчёт «плохо работает»", "собрать файл для разбора", "problem_report"),
    ("Чёрный ящик", "журнал и состояние в файл", "blackbox"),
    ("Главная", "Схема подключения и проверки", "nav_home"),
    ("Профили", "Сервисы, игры и стримы", "nav_profiles"),
    ("VPN", "Подключение и Telegram", "nav_vpn"),
    ("Диагностика", "Что не так и что делать", "nav_diagnostics"),
    ("Журнал", "События приложения", "nav_journal"),
    ("Настройки", "история, сеть, язык", "nav_settings"),
    ("Перезапустить Discord", "", "restart_discord"),
    ("Копировать ссылку Telegram", "", "tg_copy"),
    ("Открыть папку данных", "", "open_data_dir"),
    ("Открыть папку zapret", "", "open_zapret_dir"),
]

# Подписи шагов мастера (4 шага прежнего кода).
WIZARD_STEPS = ["Добро пожаловать", "Папка zapret", "Проверка окружения", "Готово"]


def palette_actions(query: str) -> list[tuple[str, str, str]]:
    text = (query or "").strip().lower()
    if not text:
        return list(PALETTE_ACTIONS)
    return [item for item in PALETTE_ACTIONS
            if text in item[0].lower() or text in item[1].lower()]


def build_palette(state) -> str:
    """Командная палитра: поле поиска, список совпадений и подсказка по клавишам."""
    query = str(state.palette_query or "")
    items = palette_actions(query)
    index = int(state.palette_index)
    rows = []
    for position, (title, hint, _action) in enumerate(items):
        label = title if not hint else f"{title} · {hint}"
        cls = "palette-item" + (" is-active" if position == index else "")
        rows.append(k.el(k.esc(label), cls=cls, a=k.act("palette_run", position)))
    if not rows:
        rows.append(k.el("Ничего не найдено", cls="inline-note"))
    body = (
        f'<input class="search" id="paletteInput" type="search" autocomplete="off" '
        f'placeholder="Команда или действие…" value="{k.esc(query)}">'
        f'<div class="palette-list">{"".join(rows)}</div>'
        '<div class="inline-note">Enter — выполнить · Esc — закрыть · ↑↓ — выбор</div>'
    )
    content = k.el(body, css_=k.st(display="flex", flex_direction="column", gap="8px"))
    panel = k.el(content, cls="overlay__panel", css_=k.st(width="min(560px, 100%)"))
    return k.el(panel, cls="overlay")


# ---------------------------------------------------------------- мастер
def _wizard_texts(state) -> tuple[str, str, list[str]]:
    step = int(state.wizard_step)
    if step == 0:
        title = "Добро пожаловать в «Запрет»"
        body = ("Программа включает обход блокировок DPI (zapret) и умеет поднимать VPN INCY. "
                "Мастер займёт полминуты: проверим папку zapret, драйвер и при желании подберём "
                "пресет.")
        status = ["Версия {} · {}".format(
            state.version,
            "права администратора есть" if state.elevated else "без прав администратора")]
    elif step == 1:
        title = "Папка zapret"
        body = ("Укажите папку, где лежат winws2.exe, папка lua и lists. "
                "Если она уже настроена, шаг можно пропустить.")
        status = [(f"Найдено: {state.config.zapret_dir} · пресетов "
                   f"{len(state.config.presets)}")
                  if state.zapret_installed
                  else "Папка не настроена или в ней нет winws2.exe"]
    elif step == 2:
        title = "Проверка окружения"
        body = ("Обход запускает драйвер WinDivert — для него нужны права администратора. "
                "Проверьте строки ниже; если прав нет, запустите программу от имени "
                "администратора.")
        status = [f"Драйвер WinDivert: {state.driver_state}",
                  f"Права администратора: {'есть' if state.elevated else 'нет'}",
                  f"Сеть: {state.network_name} · IPv6: {state.ipv6_state}"]
    else:
        title = "Готово"
        body = ("Можно нажать «Готово»: настройки сохранятся. Подбор пресета запускается "
                "кнопкой «Подобрать и включить» на Главной (нужны права администратора).")
        status = [f"Пресет: {state.config.preset or 'не выбран'}",
                  f"TLS: {state.tls_title}",
                  f"Автозапуск: {'включён' if state.autostart_enabled else 'выключен'}"]
    return title, body, status


def build_wizard(state) -> str:
    step = max(0, min(len(WIZARD_STEPS) - 1, int(state.wizard_step)))
    title, body, lines = _wizard_texts(state)
    steps = []
    for index, label in enumerate(WIZARD_STEPS):
        cls = "wizard-step"
        if index == step:
            cls += " is-current"
        elif index < step:
            cls += " is-done"
        steps.append(
            '<li class="wizard-step-item">'
            f'<div class="{cls}">'
            f'<span class="wizard-step__num">{index + 1}</span>'
            f'<span class="wizard-step__label">{k.esc(label)}</span></div></li>')
    if len(lines) > 1:
        status = ('<ul class="wizard-list">'
                  + "".join(f"<li>{k.esc(line)}</li>" for line in lines) + "</ul>")
    else:
        status = f'<p class="inline-note">{k.esc(lines[0])}</p>' if lines else ""
    panel = (
        '<div class="wizard-panel">'
        f"<h2>{k.esc(title)}</h2>"
        f"<p>{k.esc(body)}</p>"
        f"{status}"
        '<div class="wizard-footer__nav">'
        + k.button("Выбрать папку zapret", outline=True, a=k.act("wizard_choose_folder"))
        + k.button("Открыть папку данных", outline=True, a=k.act("wizard_open_data"))
        + "</div></div>"
    )
    footer = (
        '<div class="wizard-footer">'
        '<div class="wizard-footer__nav">'
        + k.button("Назад", disabled=(step == 0), a=k.act("wizard_back"))
        + k.button("Пропустить", outline=True, a=k.act("wizard_skip"))
        + k.button("Открыть заново", outline=True, a=k.act("wizard_reset"))
        + "</div>"
        '<div class="wizard-footer__nav">'
        + k.button("Готово" if step >= 3 else "Далее", primary=True, a=k.act("wizard_next"))
        + "</div></div>"
    )
    card = ('<div class="wizard-card">'
            '<ol class="wizard-steps">' + "".join(steps) + "</ol>"
            + panel + footer + "</div>")
    return k.el(k.el(card, cls="overlay__panel"), cls="overlay")
