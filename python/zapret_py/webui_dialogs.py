"""Оверлеи web-UI: мастер первого запуска и командная палитра.

Порт WizardWindow.cs и PaletteWindow.cs: те же размеры, тексты и состав команд.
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


def palette_actions(query: str) -> list[tuple[str, str, str]]:
    text = (query or "").strip().lower()
    if not text:
        return list(PALETTE_ACTIONS)
    return [item for item in PALETTE_ACTIONS
            if text in item[0].lower() or text in item[1].lower()]


def build_palette(state) -> str:
    """Командная палитра: 620×440, рамка 14, строка ввода и список."""
    query = state.palette_query
    items = palette_actions(query)
    rows = []
    for index, (title, hint, action) in enumerate(items):
        label = title if not hint else title + "  ·  " + hint
        selected = index == state.palette_index
        rows.append(
            k.el(
                k.t(label, 13.5, k.c(k.TEXT)),
                css_=k.st(
                    padding="6px 4px",
                    background="#3E3E3E" if selected else "transparent",
                    border="1px solid #7A7A7A" if selected else "1px solid transparent",
                    margin="1px 0",
                    white_space="pre-wrap",
                ),
                cls="click" if selected else "click hov",
                a=k.act("palette_run", index),
            )
        )
    if not rows:
        rows.append(k.el(k.t("Ничего не найдено", 13, k.c(k.TEXT_MUTE)), css_=k.st(padding="8px")))
    list_box = k.el("".join(rows), cls="palette-list", css_=k.st(
        display="flex", flex_direction="column", overflow_y="auto", flex="1 1 auto",
        min_height="0", margin="10px 0 0",
    ))
    hint = k.m(k.t("Enter — выполнить · Esc — закрыть · ↑↓ — выбор", 10.5, k.c(k.TEXT_MUTE),
                   wrap=False), top=8, left=2)
    inner = k.el(
        f'<input id="paletteInput" class="palette-input" autocomplete="off" value="{k.esc(query)}">'
        + list_box
        + hint,
        css_=k.st(display="flex", flex_direction="column", height="100%", min_height="0"),
    )
    panel = k.el(
        inner,
        css_=k.st(width="620px", height="440px", background=k.c(k.BG),
                  border=f"1px solid {k.c(k.BORDER)}", border_radius="14px", padding="14px",
                  display="flex", flex_direction="column", box_shadow="0 24px 64px rgba(0,0,0,.45)"),
    )
    return k.el(panel, cls="overlay")


def _wizard_texts(state) -> tuple[str, str, str]:
    step = state.wizard_step
    if step == 0:
        title = "Добро пожаловать в «Запрет»"
        body = ("Программа включает обход блокировок DPI (zapret) и умеет поднимать VPN INCY. "
                "Мастер займёт полминуты: проверим папку zapret, драйвер и при желании подберём пресет.")
        status = "Версия {} · {}".format(
            state.version, "права администратора есть" if state.elevated else "без прав администратора")
    elif step == 1:
        title = "Папка zapret"
        body = ("Укажите папку, где лежат winws2.exe, папка lua и lists. "
                "Если она уже настроена, шаг можно пропустить.")
        status = (f"Найдено: {state.config.zapret_dir} · пресетов {len(state.config.presets)}"
                  if state.zapret_installed else "Папка не настроена или в ней нет winws2.exe")
    elif step == 2:
        title = "Проверка окружения"
        body = ("Обход запускает драйвер WinDivert — для него нужны права администратора. "
                "Проверьте строки ниже; если прав нет, запустите программу от имени администратора.")
        status = "Драйвер WinDivert: {}\nПрава администратора: {}\nСеть: {} · IPv6: {}".format(
            state.driver_state, "есть" if state.elevated else "нет",
            state.network_name, state.ipv6_state)
    else:
        title = "Готово"
        body = ("Можно нажать «Готово»: настройки сохранятся. Подбор пресета запускается кнопкой "
                "«Подобрать и включить» на Главной (нужны права администратора).")
        status = "Пресет: {}\nTLS: {}\nАвтозапуск: {}".format(
            state.config.preset or "не выбран", state.tls_title,
            "включён" if state.autostart_enabled else "выключен")
    return title, body, status


def build_wizard(state) -> str:
    """Мастер первого запуска: 620×420, отступ 26, шаги 0..3."""
    title, body, status = _wizard_texts(state)
    content = k.el(
        k.t(title, 22, k.c(k.TEXT), weight="semibold")
        + k.m(k.t(body, 13, k.c(k.TEXT_DIM), line="20px"), top=16)
        + k.m(k.t(status, 12, k.c(k.TEXT_MUTE)), top=14)
        + k.m(k.el(k.ghost("Выбрать папку zapret", a=k.act("wizard_choose_folder")),
                   css_=k.st(display="flex", justify_content="flex-start")), top=16)
        + k.m(k.el(k.ghost("Открыть папку данных", a=k.act("wizard_open_data")),
                   css_=k.st(display="flex", justify_content="flex-start")), top=8),
        css_=k.st(display="flex", flex_direction="column", flex="1 1 auto", min_height="0"),
    )
    actions = k.el(
        _wizard_back(state)
        + k.m(k.ghost("Пропустить", a=k.act("wizard_skip")), left=10)
        + k.m(k.button("Готово" if state.wizard_step >= 3 else "Далее", True,
                       a=k.act("wizard_next")), left=10),
        css_=k.st(display="flex", flex_direction="row", justify_content="flex-end", margin="18px 0 0"),
    )
    panel = k.el(content + actions, css_=k.st(
        width="620px", height="420px", background=k.c(k.BG), border_radius="2px", padding="26px",
        display="flex", flex_direction="column", box_shadow="0 24px 64px rgba(0,0,0,.45)",
    ))
    return k.el(panel, cls="overlay", extra="data-drag=\"1\"")


def _wizard_back(state) -> str:
    if state.wizard_step <= 0:
        return ""
    return k.el(k.ghost("Назад", a=k.act("wizard_back")), css_=k.st(flex="0 0 auto"))
