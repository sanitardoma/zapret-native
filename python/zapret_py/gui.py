"""Графический интерфейс ZapretPy на tkinter (тёмная тема)."""
from __future__ import annotations

import queue
import threading
import time
import tkinter as tk
from collections.abc import Callable
from tkinter import filedialog, messagebox, ttk
from typing import cast

from . import __version__
from . import tray as tray_module
from .behaviors import Ticker
from .blackbox import BlackBox
from .checks import run_checks
from .config import Config, ConfigStore
from .engine import ZapretEngine, is_admin
from .health import ConfigHistory, health_breakdown, health_label, health_score
from .hotkeys import HotkeyManager
from .journal import Journal
from .lanproxy import LanProxy
from .locale import t
from .presets import list_presets
from .scanner import Scanner
from .telegram import TelegramBridge
from .wizard import needs_wizard, show_wizard

BG = "#11161d"
PANEL = "#161d26"
RAISED = "#1d2733"
BORDER = "#2a3542"
TEXT = "#e8eef5"
MUTED = "#93a3b5"
GREEN = "#35d07f"
AMBER = "#f2b134"
RED = "#ef5b5b"


class App:
    def __init__(self, root: tk.Tk, store: ConfigStore, config: Config, journal: Journal, engine: ZapretEngine):
        self.root = root
        self.store = store
        self.config = config
        self.journal = journal
        self.engine = engine
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.busy = False
        self.data_dir = store.path.parent
        self.telegram = TelegramBridge(config, journal, self.data_dir)
        self.lan = LanProxy(config, journal)
        self.history = ConfigHistory(self.data_dir)
        self.blackbox = BlackBox(self.data_dir, journal, lambda: self._state_text())
        self.ticker = Ticker(config, engine, journal)
        self.hotkeys: HotkeyManager | None = None
        self._build()
        self._install_hotkeys()
        self.tray: tray_module.Tray | None = None
        self._setup_tray()
        self._poll()

    # ---------- интерфейс ----------
    def _build(self) -> None:
        self.root.title(f"{t('title', self.config.lang)} (Python) {__version__}")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.geometry("1000x700")
        self.root.configure(bg=BG)
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=PANEL, foreground=TEXT, padding=(14, 7))
        style.map("TNotebook.Tab", background=[("selected", RAISED)], foreground=[("selected", GREEN)])
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT, rowheight=24, borderwidth=0)
        style.configure("Treeview.Heading", background=RAISED, foreground=MUTED, borderwidth=0)
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=TEXT)
        style.configure("TEntry", fieldbackground=RAISED, foreground=TEXT)

        header = tk.Frame(self.root, bg=BG, padx=18, pady=12)
        header.pack(fill="x")
        tk.Label(header, text="Запрет", font=("Segoe UI", 20, "bold"), bg=BG, fg=TEXT).pack(side="left")
        tk.Label(header, text=f"Python-порт {__version__}", font=("Segoe UI", 9), bg=BG, fg=MUTED).pack(side="left", padx=(10, 0), pady=(8, 0))
        self.status_label = tk.Label(header, text="проверяю…", font=("Segoe UI", 11), bg=BG, fg=MUTED)
        self.status_label.pack(side="right")

        actions = tk.Frame(self.root, bg=BG, padx=18)
        actions.pack(fill="x")
        self.toggle_button = self._button(actions, t("enable", self.config.lang), self.on_toggle, GREEN, dark_text=True)
        self.scan_button = self._button(actions, t("scan", self.config.lang), self.on_scan)
        self.check_button = self._button(actions, t("check", self.config.lang), self.on_check)
        self.diag_button = self._button(actions, t("diagnose", self.config.lang), self.on_diagnose)
        self._button(actions, t("data", self.config.lang), self.on_open_data)

        notebook = ttk.Notebook(self.root)
        notebook.pack(fill="both", expand=True, padx=18, pady=12)

        overview = tk.Frame(notebook, bg=BG)
        notebook.add(overview, text=t("tab_overview", self.config.lang))
        self.info = tk.Text(overview, height=8, bg=PANEL, fg=TEXT, relief="flat", font=("Consolas", 10), padx=12, pady=10)
        self.info.pack(fill="x", pady=(0, 10))
        self.info.configure(state="disabled")
        self.checks_tree = self._tree(overview, ("цель", "результат", "время"), (240, 320, 120))

        scan_tab = tk.Frame(notebook, bg=BG)
        notebook.add(scan_tab, text=t("tab_scan", self.config.lang))
        self.scan_tree = self._tree(scan_tab, ("пресет", "цели", "стабильность", "счёт"), (320, 120, 140, 120))
        self.scan_progress = tk.Label(scan_tab, text="", bg=BG, fg=MUTED, anchor="w")
        self.scan_progress.pack(fill="x")

        journal_tab = tk.Frame(notebook, bg=BG)
        notebook.add(journal_tab, text=t("tab_journal", self.config.lang))
        self.journal_text = tk.Text(journal_tab, bg=PANEL, fg=TEXT, relief="flat", font=("Consolas", 9), padx=10, pady=8)
        scroll = ttk.Scrollbar(journal_tab, command=self.journal_text.yview)
        self.journal_text.configure(yscrollcommand=scroll.set)
        self.journal_text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        vpn_tab = tk.Frame(notebook, bg=BG, padx=8, pady=10)
        notebook.add(vpn_tab, text=t("tab_vpn", self.config.lang))
        self.tg_label = tk.Label(vpn_tab, text="", bg=BG, fg=TEXT, anchor="w", justify="left", font=("Consolas", 10))
        self.tg_label.pack(fill="x", pady=(0, 8))
        self.tg_link = tk.Entry(vpn_tab, bg=RAISED, fg=TEXT, relief="flat", width=90)
        self.tg_link.pack(fill="x", pady=(0, 8))
        row = tk.Frame(vpn_tab, bg=BG)
        row.pack(fill="x")
        self._button(row, "Скачать tg-ws-proxy", self.on_tg_download)
        self._button(row, "Включить мост", self.on_tg_toggle)
        self._button(row, "Открыть в Telegram", self.on_tg_open)
        self._button(row, "Копировать ссылку", self.on_tg_copy)

        diag_tab = tk.Frame(notebook, bg=BG, padx=8, pady=10)
        notebook.add(diag_tab, text=t("tab_diag", self.config.lang))
        self.health_label = tk.Label(diag_tab, text="", bg=BG, fg=TEXT, anchor="w", justify="left", font=("Segoe UI", 12))
        self.health_label.pack(fill="x", pady=(0, 8))
        self.recommend_label = tk.Label(diag_tab, text="", bg=BG, fg=MUTED, anchor="w", justify="left", wraplength=900)
        self.recommend_label.pack(fill="x", pady=(0, 10))
        row2 = tk.Frame(diag_tab, bg=BG)
        row2.pack(fill="x")
        self._button(row2, "Обновить здоровье", self.on_health)
        self._button(row2, "Собрать отчёт", self.on_report)
        self._button(row2, "Чёрный ящик", self.on_blackbox)

        settings = tk.Frame(notebook, bg=BG, padx=8, pady=10)
        notebook.add(settings, text=t("tab_settings", self.config.lang))
        self.zapret_var = tk.StringVar(value=self.config.zapret_dir)
        self.preset_var = tk.StringVar(value=self.config.preset)
        self.runs_var = tk.IntVar(value=self.config.scan_runs)
        self.lang_var = tk.StringVar(value=self.config.lang)
        tk.Label(settings, text="Папка zapret", bg=BG, fg=TEXT).grid(row=0, column=0, sticky="w", pady=6)
        tk.Entry(settings, textvariable=self.zapret_var, width=64, bg=RAISED, fg=TEXT, relief="flat").grid(row=0, column=1, pady=6, padx=8)
        self._make_button(settings, "Выбрать", self.on_browse).grid(row=0, column=2, padx=4)
        tk.Label(settings, text="Пресет", bg=BG, fg=TEXT).grid(row=1, column=0, sticky="w", pady=6)
        self.preset_box = ttk.Combobox(settings, textvariable=self.preset_var, width=50, values=self.config.presets)
        self.preset_box.grid(row=1, column=1, sticky="w", pady=6, padx=8)
        tk.Label(settings, text="Прогонов на пресет", bg=BG, fg=TEXT).grid(row=2, column=0, sticky="w", pady=6)
        ttk.Spinbox(settings, from_=1, to=3, textvariable=self.runs_var, width=5).grid(row=2, column=1, sticky="w", pady=6, padx=8)
        tk.Label(settings, text="Язык / Language", bg=BG, fg=TEXT).grid(row=3, column=0, sticky="w", pady=6)
        ttk.Combobox(settings, textvariable=self.lang_var, values=["ru", "en"], width=8).grid(row=3, column=1, sticky="w", pady=6, padx=8)
        self._make_button(settings, "Сохранить", self.on_save).grid(row=4, column=1, sticky="w", pady=10, padx=8)
        self._refresh_info()

    def _make_button(self, parent: tk.Misc, text: str, command, color: str = RAISED, dark_text: bool = False) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=color,
            fg="#08110c" if dark_text else TEXT,
            activebackground=color,
            activeforeground=TEXT,
            relief="flat",
            font=("Segoe UI", 10, "bold"),
            padx=14,
            pady=7,
            cursor="hand2",
        )

    def _button(self, parent: tk.Misc, text: str, command, color: str = RAISED, dark_text: bool = False) -> tk.Button:
        button = self._make_button(parent, text, command, color, dark_text)
        button.pack(side="left", padx=(0, 8))
        return button

    def _tree(self, parent: tk.Misc, columns: tuple[str, ...], widths: tuple[int, ...]) -> ttk.Treeview:
        tree = ttk.Treeview(parent, columns=columns, show="headings", height=12)
        for name, width in zip(columns, widths):
            tree.heading(name, text=name.capitalize())
            tree.column(name, width=width, anchor="w")
        tree.pack(fill="both", expand=True)
        return tree

    # ---------- действия ----------
    def _run(self, title: str, worker) -> None:
        if self.busy:
            messagebox.showinfo("Запрет", "Дождитесь завершения текущей операции")
            return
        self.busy = True
        self.status_label.configure(text=title, fg=AMBER)

        def runner() -> None:
            try:
                worker()
            except Exception as error:  # noqa: BLE001 - UI не должен падать
                self.journal.error(f"Операция: {type(error).__name__}: {error}")
                self.events.put(("status", (f"ошибка: {error}", RED)))
            finally:
                self.events.put(("done", None))

        threading.Thread(target=runner, daemon=True).start()

    def _done(self, message: str, color: str = TEXT) -> None:
        self.events.put(("status", (message, color)))

    def on_toggle(self) -> None:
        def worker() -> None:
            try:
                if self.engine.running:
                    self.engine.stop()
                    self._done("обход остановлен", MUTED)
                elif not self.engine.installed:
                    self._done("папка zapret не настроена", RED)
                elif not is_admin():
                    self._done("нужны права администратора", RED)
                else:
                    started, error = self.engine.start(self.config.preset)
                    if started and self.engine.wait_driver():
                        self._done("обход включён", GREEN)
                    else:
                        self._done(error or "драйвер не поднялся", RED)
            finally:
                self.events.put(("refresh", None))

        self._run("переключаю обход…", worker)

    def on_check(self) -> None:
        def worker() -> None:
            results = run_checks(self.config.targets, self.config.check_timeout, self.config.check_attempts, self.config.tls_mode)
            self.config.last_ok_count = sum(1 for item in results if item.ok)
            self.store.save(self.config)
            self.events.put(("checks", results))
            self._done(f"проверки: {self.config.last_ok_count} из {len(results)}", GREEN if self.config.last_ok_count == len(results) else AMBER)

        self._run("проверяю цели…", worker)

    def on_diagnose(self) -> None:
        def worker() -> None:
            from .cli import _recommend

            results = run_checks(self.config.targets, self.config.check_timeout, self.config.check_attempts, self.config.tls_mode)
            self.events.put(("checks", results))
            self.events.put(("diagnosis", _recommend(results, self.config.presets)))
            self._done("диагноз готов", TEXT)

        self._run("ставлю диагноз…", worker)

    def on_scan(self) -> None:
        def worker() -> None:
            try:
                if not self.config.presets:
                    self.config.presets = list_presets(self.config.zapret_dir)
                scanner = Scanner(self.engine, self.config, self.journal)

                def progress(preset: str, index: int, total: int) -> None:
                    self.events.put(("progress", f"[{index}/{total}] {preset}"))

                results = scanner.scan(progress=progress)
                self.events.put(("scan", (results, scanner.best)))
                if scanner.best:
                    self.config.preset = scanner.best
                    self.store.save(self.config)
                    self._done(f"лучший: {scanner.best}", GREEN)
                else:
                    self._done("рабочий пресет не найден", RED)
            except RuntimeError as error:
                self._done(str(error), RED)
            finally:
                self.events.put(("refresh", None))

        self._run("подбираю пресет…", worker)

    def _state_text(self) -> str:
        return (
            f"Админ: {is_admin()}\nПапка zapret: {self.config.zapret_dir}\nПресет: {self.config.preset}\n"
            f"Обход: {'запущен' if self.engine.running else 'остановлен'}\n"
            f"Драйвер: {self.engine.driver_state()}\nСлужба zapret: {self.engine.service_state()}\n"
            f"Telegram: {'запущен' if self.telegram.running else 'остановлен'}"
        )

    def _refresh_vpn(self) -> None:
        state = "запущен" if self.telegram.running else "остановлен"
        self.tg_label.configure(
            text=f"Мост: {state}\nНастроен: {'да' if self.telegram.configured else 'нет'}\n"
            f"Путь: {self.telegram.exe if self.telegram.configured else 'не скачан'}"
        )
        self.tg_link.delete(0, "end")
        self.tg_link.insert(0, self.config.tg_link or "")

    def _refresh_health(self) -> None:
        total = len(self.config.targets)
        ok = min(total, max(0, self.config.last_ok_count))
        score = health_score(ok, total, 0.0, 0, self.config.last_stability)
        self.health_label.configure(text=f"Здоровье: {score} ({health_label(score)})\n" + health_breakdown(ok, total, 0.0, 0, self.config.last_stability))

    def on_tg_download(self) -> None:
        def worker() -> None:
            ok, error = self.telegram.download()
            self.store.save(self.config)
            self.history.capture(self.store.path)
            self._done(f"tg-ws-proxy: {'скачан' if ok else error}", GREEN if ok else RED)
            self.events.put(("vpn", None))

        self._run("скачиваю tg-ws-proxy…", worker)

    def on_tg_toggle(self) -> None:
        def worker() -> None:
            if self.telegram.running:
                self.telegram.stop()
                self._done("мост остановлен", MUTED)
            else:
                ok, error = self.telegram.start()
                self.store.save(self.config)
                self._done("мост запущен" if ok else error, GREEN if ok else RED)
            self.events.put(("vpn", None))

        self._run("переключаю мост…", worker)

    def on_tg_open(self) -> None:
        if not self.telegram.open_link():
            messagebox.showwarning("Запрет", "Ссылка ещё не получена")
        self.events.put(("vpn", None))

    def on_tg_copy(self) -> None:
        if self.config.tg_link:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.config.tg_link)
            self._done("ссылка скопирована", GREEN)
        self.events.put(("vpn", None))

    def on_health(self) -> None:
        self._refresh_health()
        self._done("здоровье обновлено", TEXT)

    def on_report(self) -> None:
        path = self.blackbox.dump("по запросу")
        self._done("отчёт сохранён" if path else "не удалось", GREEN if path else RED)
        if path:
            messagebox.showinfo("Запрет", path)

    def on_blackbox(self) -> None:
        path = self.blackbox.dump("по запросу")
        self._done("чёрный ящик сохранён" if path else "не удалось", GREEN if path else RED)
    def on_save(self) -> None:
        self.config.zapret_dir = self.zapret_var.get().strip()
        self.config.preset = self.preset_var.get().strip()
        self.config.lang = self.lang_var.get()
        try:
            self.config.scan_runs = max(1, min(3, int(self.runs_var.get())))
        except (TypeError, ValueError):
            self.config.scan_runs = 2
        self.config.presets = list_presets(self.config.zapret_dir)
        self.store.save(self.config)
        self.preset_box.configure(values=self.config.presets)
        self._done("настройки сохранены", GREEN)
        self._refresh_info()

    def on_browse(self) -> None:
        selected = filedialog.askdirectory(title="Папка zapret")
        if selected:
            self.zapret_var.set(selected)

    def on_open_data(self) -> None:
        import os

        try:
            os.startfile(self.store.path.parent)  # type: ignore[attr-defined]
        except OSError:
            pass

    # ---------- обновление ----------
    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "status":
                    text, color = cast(tuple[str, str], payload)
                    self.status_label.configure(text=text, fg=color)
                elif kind == "done":
                    self.busy = False
                elif kind == "refresh":
                    self._refresh_info()
                elif kind == "checks":
                    self._fill_checks(payload)  # type: ignore[arg-type]
                elif kind == "scan":
                    self._fill_scan(*payload)  # type: ignore[misc]
                elif kind == "progress":
                    self.scan_progress.configure(text=str(payload))
                elif kind == "vpn":
                    self._refresh_vpn()
                elif kind == "tray":
                    self._tray_action(str(payload))
                elif kind == "hotkey":
                    self._hotkey_action(str(payload))
                elif kind == "diagnosis":
                    self._append_info(f"Диагноз: {payload}")
        except queue.Empty:
            pass
        now = time.time()
        if now - getattr(self, "_last_watch", 0) > 30:
            self._last_watch = now
            try:
                self.telegram.watchdog_tick()
                self.ticker.tick()
            except Exception as error:  # noqa: BLE001
                self.journal.warn(f"Сторож Telegram: {error}")
        self.root.after(200, self._poll)



    def _setup_tray(self) -> None:
        if not self.config.tray:
            return
        self.tray = tray_module.Tray(
            {
                "toggle": lambda: self.events.put(("tray", "toggle")),
                "scan": lambda: self.events.put(("tray", "scan")),
                "check": lambda: self.events.put(("tray", "check")),
                "exit": lambda: self.events.put(("tray", "exit")),
            },
            self.config.lang,
        )
        if not self.tray.start():
            self.tray = None
            self.journal.warn("Трей недоступен: установите pystray и Pillow")

    def _tray_action(self, action: str) -> None:
        if action == "toggle":
            self.on_toggle()
        elif action == "scan":
            self.on_scan()
        elif action == "check":
            self.on_check()
        elif action == "exit":
            self.on_close()

    def _install_hotkeys(self) -> None:
        if not self.config.hotkeys:
            return
        bindings: dict[str, Callable[[], None]] = {}
        if self.config.hotkey_bypass:
            bindings[self.config.hotkey_bypass] = lambda: self.events.put(("hotkey", "toggle"))
        if self.config.hotkey_discord:
            bindings[self.config.hotkey_discord] = lambda: self.events.put(("hotkey", "discord"))
        if not bindings:
            return
        self.hotkeys = HotkeyManager(bindings)
        if not self.hotkeys.start():
            self.journal.warn("Горячие клавиши не зарегистрированы (заняты другой программой)")

    def on_close(self) -> None:
        if self.hotkeys is not None:
            self.hotkeys.stop()
        if self.tray is not None:
            self.tray.stop()
        if self.config.stop_on_exit:
            try:
                self.engine.stop()
            except Exception as error:  # noqa: BLE001
                self.journal.warn(f"Остановка при выходе: {error}")
        self.root.destroy()

    def _hotkey_action(self, action: str) -> None:
        if action == "toggle":
            self.on_toggle()
        elif action == "discord":
            from .portable import restart_discord

            self._run("перезапускаю Discord…", lambda: restart_discord())

    def _refresh_info(self) -> None:
        foreign = self.engine.foreign_pids()
        state = "запущен" if self.engine.running else "остановлен"
        if foreign and not self.engine.our_pid():
            state += f" (служба zapret, pid {foreign[0]})"
        lines = [
            f"Права администратора : {'да' if is_admin() else 'нет'}",
            f"Папка zapret          : {self.config.zapret_dir or 'не задана'}",
            f"Пресет                : {self.config.preset}",
            f"Обход                 : {state}",
            f"Драйвер WinDivert     : {self.engine.driver_state()}",
            f"Пресетов              : {len(self.config.presets)}",
        ]
        self.info.configure(state="normal")
        self.info.delete("1.0", "end")
        self.info.insert("1.0", "\n".join(lines))
        self.info.configure(state="disabled")
        self.status_label.configure(text=state, fg=GREEN if self.engine.running else MUTED)
        self.toggle_button.configure(text=t("disable", self.config.lang) if self.engine.running else t("enable", self.config.lang))
        self._refresh_journal()
        if hasattr(self, "tg_label"):
            self._refresh_vpn()
            self._refresh_health()

    def _refresh_journal(self) -> None:
        self.journal_text.delete("1.0", "end")
        self.journal_text.insert("1.0", self.journal.as_text())

    def _fill_checks(self, results) -> None:  # type: ignore[no-untyped-def]
        for item in self.checks_tree.get_children():
            self.checks_tree.delete(item)
        for result in results:
            detail = "ок" if result.ok else (result.cause or "сеть")
            if result.error:
                detail += f" · {result.error}"
            self.checks_tree.insert("", "end", values=(result.name, detail, f"{result.ms} мс"))

    def _fill_scan(self, results, best: str) -> None:  # type: ignore[no-untyped-def]
        for item in self.scan_tree.get_children():
            self.scan_tree.delete(item)
        for result in sorted(results, key=lambda item: item.score, reverse=True):
            mark = "★ " if result.preset == best else ""
            self.scan_tree.insert(
                "",
                "end",
                values=(mark + result.preset, f"{result.ok}/{result.total}", f"{result.stability * 100:.0f}%", f"{result.score:.0f}"),
            )

    def _append_info(self, text: str) -> None:
        self.info.configure(state="normal")
        self.info.insert("end", "\n" + text)
        self.info.configure(state="disabled")


def main(config_path: str | None = None, zapret_dir: str | None = None) -> int:
    store = ConfigStore(config_path)
    config = store.load()
    if zapret_dir:
        config.zapret_dir = zapret_dir
    if not config.presets and config.zapret_dir:
        config.presets = list_presets(config.zapret_dir)
    journal = Journal(store.path.parent / "zapret-py.log")
    engine = ZapretEngine(config, journal, store.path.parent)
    root = tk.Tk()
    App(root, store, config, journal, engine)
    if needs_wizard(config):
        root.after(300, lambda: show_wizard(root, config, store))
    root.mainloop()
    return 0
