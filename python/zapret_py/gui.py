"""Графический интерфейс ZapretPy на tkinter (тёмная тема)."""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import __version__
from .checks import run_checks
from .config import Config, ConfigStore
from .engine import ZapretEngine, is_admin
from .journal import Journal
from .presets import list_presets
from .scanner import Scanner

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
        self._build()
        self._poll()

    # ---------- интерфейс ----------
    def _build(self) -> None:
        self.root.title(f"Запрет (Python) {__version__}")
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
        self.toggle_button = self._button(actions, "Включить обход", self.on_toggle, GREEN, dark_text=True)
        self.scan_button = self._button(actions, "Подобрать и включить", self.on_scan)
        self.check_button = self._button(actions, "Проверить всё", self.on_check)
        self.diag_button = self._button(actions, "Диагноз DPI", self.on_diagnose)
        self._button(actions, "Открыть папку данных", self.on_open_data)

        notebook = ttk.Notebook(self.root)
        notebook.pack(fill="both", expand=True, padx=18, pady=12)

        overview = tk.Frame(notebook, bg=BG)
        notebook.add(overview, text="Обзор")
        self.info = tk.Text(overview, height=8, bg=PANEL, fg=TEXT, relief="flat", font=("Consolas", 10), padx=12, pady=10)
        self.info.pack(fill="x", pady=(0, 10))
        self.info.configure(state="disabled")
        self.checks_tree = self._tree(overview, ("цель", "результат", "время"), (240, 320, 120))

        scan_tab = tk.Frame(notebook, bg=BG)
        notebook.add(scan_tab, text="Подбор")
        self.scan_tree = self._tree(scan_tab, ("пресет", "цели", "стабильность", "счёт"), (320, 120, 140, 120))
        self.scan_progress = tk.Label(scan_tab, text="", bg=BG, fg=MUTED, anchor="w")
        self.scan_progress.pack(fill="x")

        journal_tab = tk.Frame(notebook, bg=BG)
        notebook.add(journal_tab, text="Журнал")
        self.journal_text = tk.Text(journal_tab, bg=PANEL, fg=TEXT, relief="flat", font=("Consolas", 9), padx=10, pady=8)
        scroll = ttk.Scrollbar(journal_tab, command=self.journal_text.yview)
        self.journal_text.configure(yscrollcommand=scroll.set)
        self.journal_text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        settings = tk.Frame(notebook, bg=BG, padx=8, pady=10)
        notebook.add(settings, text="Настройки")
        self.zapret_var = tk.StringVar(value=self.config.zapret_dir)
        self.preset_var = tk.StringVar(value=self.config.preset)
        self.runs_var = tk.IntVar(value=self.config.scan_runs)
        tk.Label(settings, text="Папка zapret", bg=BG, fg=TEXT).grid(row=0, column=0, sticky="w", pady=6)
        tk.Entry(settings, textvariable=self.zapret_var, width=64, bg=RAISED, fg=TEXT, relief="flat").grid(row=0, column=1, pady=6, padx=8)
        self._make_button(settings, "Выбрать", self.on_browse).grid(row=0, column=2, padx=4)
        tk.Label(settings, text="Пресет", bg=BG, fg=TEXT).grid(row=1, column=0, sticky="w", pady=6)
        self.preset_box = ttk.Combobox(settings, textvariable=self.preset_var, width=50, values=self.config.presets)
        self.preset_box.grid(row=1, column=1, sticky="w", pady=6, padx=8)
        tk.Label(settings, text="Прогонов на пресет", bg=BG, fg=TEXT).grid(row=2, column=0, sticky="w", pady=6)
        ttk.Spinbox(settings, from_=1, to=3, textvariable=self.runs_var, width=5).grid(row=2, column=1, sticky="w", pady=6, padx=8)
        self._make_button(settings, "Сохранить", self.on_save).grid(row=3, column=1, sticky="w", pady=10, padx=8)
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
        threading.Thread(target=worker, daemon=True).start()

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

    def on_save(self) -> None:
        self.config.zapret_dir = self.zapret_var.get().strip()
        self.config.preset = self.preset_var.get().strip()
        self.config.scan_runs = max(1, min(3, int(self.runs_var.get())))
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
                    text, color = payload  # type: ignore[misc]
                    self.status_label.configure(text=text, fg=color)
                    self.busy = False
                elif kind == "refresh":
                    self._refresh_info()
                elif kind == "checks":
                    self._fill_checks(payload)  # type: ignore[arg-type]
                elif kind == "scan":
                    self._fill_scan(*payload)  # type: ignore[misc]
                elif kind == "progress":
                    self.scan_progress.configure(text=str(payload))
                elif kind == "diagnosis":
                    self._append_info(f"Диагноз: {payload}")
        except queue.Empty:
            pass
        self.root.after(200, self._poll)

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
        self.toggle_button.configure(text="Остановить обход" if self.engine.running else "Включить обход")
        self._refresh_journal()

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
    root.mainloop()
    return 0
