"""Локализация RU/EN и мастер первого запуска."""
from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, ttk

from .config import Config, ConfigStore

STRINGS: dict[str, dict[str, str]] = {
    "ru": {
        "title": "Запрет",
        "enable": "Включить обход",
        "disable": "Остановить обход",
        "scan": "Подобрать и включить",
        "check": "Проверить всё",
        "diagnose": "Диагноз DPI",
        "data": "Открыть папку данных",
        "tab_overview": "Обзор",
        "tab_scan": "Подбор",
        "tab_journal": "Журнал",
        "tab_vpn": "VPN / Telegram",
        "tab_diag": "Диагностика",
        "tab_settings": "Настройки",
        "wizard_title": "Первый запуск",
        "wizard_text": "Укажите папку zapret и выберите пресет. Позже это можно изменить в настройках.",
        "folder": "Папка zapret",
        "browse": "Выбрать",
        "preset": "Пресет",
        "later": "Позже",
        "finish": "Готово",
    },
    "en": {
        "title": "Zapret",
        "enable": "Enable bypass",
        "disable": "Stop bypass",
        "scan": "Scan and enable",
        "check": "Check all",
        "diagnose": "DPI diagnosis",
        "data": "Open data folder",
        "tab_overview": "Overview",
        "tab_scan": "Scan",
        "tab_journal": "Journal",
        "tab_vpn": "VPN / Telegram",
        "tab_diag": "Diagnostics",
        "tab_settings": "Settings",
        "wizard_title": "First launch",
        "wizard_text": "Choose the zapret folder and a preset. You can change this later in settings.",
        "folder": "zapret folder",
        "browse": "Browse",
        "preset": "Preset",
        "later": "Later",
        "finish": "Finish",
    },
}


def t(key: str, lang: str = "ru") -> str:
    table = STRINGS.get(lang) or STRINGS["ru"]
    return table.get(key) or STRINGS["ru"].get(key, key)


def needs_wizard(config: Config) -> bool:
    return not config.wizard_done or not config.zapret_dir


def show_wizard(root: tk.Tk, config: Config, store: ConfigStore) -> None:
    """Простой мастер: папка zapret + пресет, затем отметка wizard_done."""
    from .presets import list_presets

    window = tk.Toplevel(root)
    window.title(t("wizard_title", config.lang))
    window.geometry("560x260")
    window.transient(root)
    window.grab_set()
    tk.Label(window, text=t("wizard_text", config.lang), wraplength=520, justify="left").pack(
        anchor="w", padx=14, pady=(14, 8)
    )
    folder_var = tk.StringVar(value=config.zapret_dir)
    preset_var = tk.StringVar(value=config.preset or "general.bat")

    row = tk.Frame(window)
    row.pack(fill="x", padx=14, pady=4)
    tk.Label(row, text=t("folder", config.lang), width=14, anchor="w").pack(side="left")
    tk.Entry(row, textvariable=folder_var, width=42).pack(side="left", padx=6)

    def browse() -> None:
        selected = filedialog.askdirectory(title=t("folder", config.lang))
        if selected:
            folder_var.set(selected)

    tk.Button(row, text=t("browse", config.lang), command=browse).pack(side="left")

    row2 = tk.Frame(window)
    row2.pack(fill="x", padx=14, pady=4)
    tk.Label(row2, text=t("preset", config.lang), width=14, anchor="w").pack(side="left")
    combo = ttk.Combobox(row2, textvariable=preset_var, width=40)
    combo.pack(side="left", padx=6)

    def refresh_presets(*_args) -> None:
        combo.configure(values=list_presets(folder_var.get()))

    folder_var.trace_add("write", refresh_presets)
    refresh_presets()

    def finish() -> None:
        config.zapret_dir = folder_var.get().strip()
        config.preset = preset_var.get().strip()
        config.presets = list_presets(config.zapret_dir)
        config.wizard_done = True
        store.save(config)
        window.destroy()

    buttons = tk.Frame(window)
    buttons.pack(fill="x", padx=14, pady=10)
    tk.Button(buttons, text=t("finish", config.lang), command=finish).pack(side="right")
    tk.Button(buttons, text=t("later", config.lang), command=window.destroy).pack(side="right", padx=8)
