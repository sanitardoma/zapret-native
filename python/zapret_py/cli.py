"""Командная строка ZapretPy."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .checks import CheckResult, run_checks
from .config import Config, ConfigStore
from .engine import ZapretEngine, is_admin
from .journal import Journal
from .presets import list_presets, parse
from .scanner import Scanner


def _build(args: argparse.Namespace) -> tuple[ConfigStore, Config, Journal, ZapretEngine]:
    store = ConfigStore(args.config)
    config = store.load()
    if args.zapret:
        config.zapret_dir = args.zapret
    if args.runs:
        config.scan_runs = max(1, min(3, args.runs))
    data_dir = store.path.parent
    journal = Journal(data_dir / "zapret-py.log")
    if store.migrations:
        try:
            store.save(config)
            journal.info("Конфиг мигрирован: " + "; ".join(store.migrations))
        except OSError as error:
            journal.warn("Конфиг мигрирован в памяти, но не сохранён: " + str(error))
    engine = ZapretEngine(config, journal, data_dir)
    return store, config, journal, engine


def _print_table(headers: list[str], rows: list[list[str]]) -> None:
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(str(cell)))
    line = "  ".join(header.ljust(widths[index]) for index, header in enumerate(headers))
    print(line)
    print("  ".join("-" * width for width in widths))
    for row in rows:
        print("  ".join(str(cell).ljust(widths[index]) for index, cell in enumerate(row)))


def command_status(args: argparse.Namespace) -> int:
    _, config, _journal, engine = _build(args)
    print(f"ZapretPy {__version__}")
    print(f"Права администратора: {'да' if is_admin() else 'нет'}")
    print(f"Папка zapret: {config.zapret_dir or 'не задана'}")
    print(f"Пресет: {config.preset}")
    print(f"Движок установлен: {'да' if engine.installed else 'нет'}")
    print(f"Обход: {'запущен' if engine.running else 'остановлен'}")
    print(f"Драйвер WinDivert: {engine.driver_state()}")
    print(f"Служба zapret: {engine.service_state()}")
    foreign = engine.foreign_pids()
    print(f"Чужие процессы winws: {foreign if foreign else 'нет'}")
    presets = list_presets(config.zapret_dir) if config.zapret_dir else []
    print(f"Пресетов найдено: {len(presets)}")
    return 0


def command_presets(args: argparse.Namespace) -> int:
    _, config, _, _ = _build(args)
    presets = list_presets(config.zapret_dir) if config.zapret_dir else []
    if not presets:
        print("Пресеты не найдены: проверьте папку zapret")
        return 2
    rows: list[list[str]] = []
    ok_count = 0
    for name in presets:
        command = parse(config.zapret_dir, name)
        if command.ok:
            ok_count += 1
        rows.append([name, "ok" if command.ok else "ошибка", command.error or f"{len(command.args)} симв."])
    _print_table(["пресет", "разбор", "детали"], rows)
    print(f"\nРазобрано: {ok_count} из {len(presets)}")
    return 0 if ok_count == len(presets) else 2


def command_on(args: argparse.Namespace) -> int:
    store, config, _journal, engine = _build(args)
    if not engine.installed:
        print("Папка zapret не настроена. Укажите путь: --zapret <путь>", file=sys.stderr)
        return 2
    if not is_admin():
        print("Нужны права администратора: запустите терминал от имени администратора.", file=sys.stderr)
        return 3
    force = bool(getattr(args, "force", False))
    if force and engine.foreign_pids():
        engine.stop_service()
        engine.stop()
    started, error = engine.start(args.preset or config.preset)
    if not started:
        print(f"Не удалось запустить: {error}", file=sys.stderr)
        return 2
    ready = engine.wait_driver()
    store.save(config)
    print(f"Пресет: {config.preset}")
    print(f"Драйвер: {engine.driver_state()}")
    print(f"Команда: {engine.last_command}")
    return 0 if ready else 1


def command_off(args: argparse.Namespace) -> int:
    _, _, _, engine = _build(args)
    engine.stop()
    print("Обход остановлен")
    return 0


def _print_checks(results: list[CheckResult], config: Config) -> None:
    rows = []
    for item in results:
        detail = "ок" if item.ok else (item.cause or "сеть")
        if item.error:
            detail += f" · {item.error}"
        rows.append([item.name, detail, f"{item.ms} мс"])
    _print_table(["цель", "результат", "время"], rows)
    ok = sum(1 for item in results if item.ok)
    print(f"\nДоступно: {ok} из {len(results)}")
    config.last_ok_count = ok


def command_check(args: argparse.Namespace) -> int:
    store, config, _, _ = _build(args)
    targets = config.targets
    if args.only:
        needle = args.only.lower()
        targets = [item for item in targets if needle in item["name"].lower()]
    results = run_checks(targets, config.check_timeout, config.check_attempts, config.tls_mode)
    _print_checks(results, config)
    store.save(config)
    return 0 if all(item.ok for item in results) else 1


def _recommend(results: list[CheckResult], presets: list[str]) -> str:
    causes = [item.cause for item in results if not item.ok]
    hints: list[str] = []
    wanted: list[str] = []
    if any("RST" in cause for cause in causes):
        hints.append("провайдер рвёт TLS — нужны стратегии split/fake")
        wanted += ["split", "fake"]
    if any("таймаут" in cause for cause in causes):
        hints.append("таймауты — попробуйте oob/autottl")
        wanted += ["oob", "autottl", "ttl"]
    if any("UDP" in cause for cause in causes):
        hints.append("UDP-блок — нужен пресет с фильтром UDP (голос Discord)")
        wanted += ["udp", "discord"]
    if any("DNS" in cause for cause in causes):
        hints.append("DNS-блок — включите DoH или другой DNS")
    if not hints:
        return "Сеть в порядке — менять пресет не нужно."
    matches = []
    for preset in presets:
        if any(key in preset.lower() for key in wanted) and preset not in matches:
            matches.append(preset)
    text = "; ".join(hints) + "."
    if matches:
        text += " Подходящие пресеты: " + ", ".join(matches[:4]) + "."
    return text


def command_diagnose(args: argparse.Namespace) -> int:
    _, config, _, _ = _build(args)
    results = run_checks(config.targets, config.check_timeout, config.check_attempts, config.tls_mode)
    _print_checks(results, config)
    print("\nДиагноз: " + _recommend(results, config.presets))
    for item in results:
        if not item.ok:
            print(f"  {item.name}: {item.cause or 'сеть'}")
    return 0


def command_scan(args: argparse.Namespace) -> int:
    store, config, journal, engine = _build(args)
    if not engine.installed:
        print("Папка zapret не настроена.", file=sys.stderr)
        return 2
    if not is_admin():
        print("Подбор требует прав администратора.", file=sys.stderr)
        return 3
    if not config.presets:
        config.presets = list_presets(config.zapret_dir)
    scanner = Scanner(engine, config, journal)

    def progress(preset: str, index: int, total: int) -> None:
        print(f"[{index}/{total}] {preset}", flush=True)

    results = scanner.scan(progress=progress)
    rows = [
        [item.preset, f"{item.ok}/{item.total}", f"{item.stability * 100:.0f}%", f"{item.score:.0f}", item.error]
        for item in sorted(results, key=lambda item: item.score, reverse=True)
    ]
    _print_table(["пресет", "цели", "стаб.", "счёт", "ошибка"], rows)
    if scanner.best:
        print(f"\nЛучший: {scanner.best}")
        if args.enable:
            config.preset = scanner.best
            started, error = engine.start(scanner.best)
            if started:
                print("Лучший пресет включён")
            else:
                print(f"Не удалось включить: {error}", file=sys.stderr)
    store.save(config)
    return 0 if scanner.best else 1


def command_config(args: argparse.Namespace) -> int:
    store, config, _, _ = _build(args)
    if args.show:
        print(json.dumps(config.to_dict(), ensure_ascii=False, indent=2))
        return 0
    changed = False
    for item in args.set or []:
        name, separator, value = item.partition("=")
        if not separator or not hasattr(config, name.strip()):
            print(f"Неизвестный параметр: {item}", file=sys.stderr)
            return 2
        field = name.strip()
        current = getattr(config, field)
        target = type(current)(value) if not isinstance(current, bool) else value.lower() in {"1", "true", "да"}
        setattr(config, field, target)
        changed = True
        print(f"{field} = {target}")
    if changed:
        store.save(config)
        print(f"Сохранено: {store.path}")
    return 0


def command_gui(args: argparse.Namespace) -> int:
    from .gui import main as gui_main

    return gui_main(config_path=args.config, zapret_dir=args.zapret)


def _context(args: argparse.Namespace):
    from .blackbox import BlackBox
    from .health import ConfigHistory
    from .lanproxy import LanProxy
    from .telegram import TelegramBridge

    store, config, journal, engine = _build(args)
    data_dir = store.path.parent
    return (
        store,
        config,
        journal,
        engine,
        TelegramBridge(config, journal, data_dir),
        LanProxy(config, journal),
        ConfigHistory(data_dir),
        BlackBox(data_dir, journal),
    )


def _save(store: ConfigStore, config: Config, history=None) -> None:
    store.save(config)
    if history is not None:
        history.capture(store.path)


def command_telegram(args: argparse.Namespace) -> int:
    store, config, _journal, _, telegram, _, history, _ = _context(args)
    action = args.action or "status"
    if action == "download":
        ok, error = telegram.download()
        if not ok:
            print(f"Скачивание: {error}", file=sys.stderr)
            return 2
        _save(store, config, history)
        print(f"Скачано: {telegram.exe}")
        return 0
    if action == "on":
        ok, error = telegram.start()
        if not ok:
            print(f"Мост не запущен: {error}", file=sys.stderr)
            return 2
        _save(store, config, history)
        print(f"Мост запущен, ссылка: {config.tg_link or 'не найдена'}")
        return 0
    if action == "off":
        telegram.stop()
        return 0
    if action == "link":
        telegram.refresh_link()
        print(config.tg_link or "ссылка не найдена")
        return 0 if config.tg_link else 1
    if action == "open":
        telegram.refresh_link()
        return 0 if telegram.open_link() else 2
    print(f"Мост: {'запущен' if telegram.running else 'остановлен'}")
    print(f"Настроен: {'да' if telegram.configured else 'нет'}")
    print(f"Ссылка: {config.tg_link or 'нет'}")
    return 0


def command_lan(args: argparse.Namespace) -> int:
    store, config, _, _, _, lan, history, _ = _context(args)
    action = args.action or "status"
    if action == "on":
        config.lan_allow_lan = bool(getattr(args, "allow_lan", False))
        ok, error = lan.start()
        if not ok:
            print(f"LAN-прокси: {error}", file=sys.stderr)
            return 2
        config.lan_enabled = True
        _save(store, config, history)
        print(f"LAN-прокси: {lan.address}, логин {config.lan_user}, пароль {lan.ensure_password()}")
        return 0
    if action == "off":
        lan.stop()
        config.lan_enabled = False
        _save(store, config, history)
        print("LAN-прокси остановлен")
        return 0
    if action == "password":
        print(f"Логин: {config.lan_user}")
        print(f"Пароль: {lan.ensure_password()}")
        _save(store, config, history)
        return 0
    print(f"LAN-прокси: {'запущен' if lan.running else 'остановлен'}")
    print(f"Адрес: {lan.address}")
    print(f"Логин: {config.lan_user}")
    return 0


def command_health(args: argparse.Namespace) -> int:
    from .health import health_breakdown, health_label, health_score

    _, config, _, _, _, _, _, _ = _context(args)
    total = len(config.targets)
    ok = min(total, max(0, config.last_ok_count))
    score = health_score(ok, total, 0.0, 0, config.last_stability)
    print(f"Здоровье: {score} ({health_label(score)})")
    print(health_breakdown(ok, total, 0.0, 0, config.last_stability))
    return 0


def command_history(args: argparse.Namespace) -> int:
    from .health import ConfigHistory

    store, _config, _, _, _, _, history, _ = _context(args)
    action = args.action or "list"
    if action == "capture":
        ConfigHistory._last_capture = 0
        history.capture(store.path)
        print("Снимок создан")
        return 0
    entries = history.list()
    if not entries:
        print("Снимков нет")
        return 0
    if action == "restore":
        if not args.name:
            print("Укажите номер снимка: --name 0", file=sys.stderr)
            return 2
        index = int(args.name)
        if not 0 <= index < len(entries):
            print("Нет такого снимка", file=sys.stderr)
            return 2
        history.restore(entries[index], store.path)
        print(f"Восстановлен снимок {entries[index].path.name}")
        return 0
    for index, entry in enumerate(entries[:10]):
        print(f"{index:2}. {entry.path.name}  {ConfigHistory.diff(entry.path, store.path)}")
    return 0


def command_report(args: argparse.Namespace) -> int:
    _store, config, _journal, engine, telegram, lan, _, blackbox = _context(args)

    def state() -> str:
        return (
            f"Админ: {is_admin()}\nПапка zapret: {config.zapret_dir}\nПресет: {config.preset}\n"
            f"Обход: {'запущен' if engine.running else 'остановлен'}\nДрайвер: {engine.driver_state()}\n"
            f"Служба zapret: {engine.service_state()}\nTelegram: {'запущен' if telegram.running else 'остановлен'}\n"
            f"LAN-прокси: {'запущен' if lan.running else 'остановлен'}"
        )

    blackbox.state_provider = state
    path = blackbox.dump("по запросу")
    print(path or "не удалось сохранить отчёт")
    return 0 if path else 2



def command_tick(args: argparse.Namespace) -> int:
    from .behaviors import Ticker

    store, config, journal, engine = _build(args)
    actions = Ticker(config, engine, journal).tick()
    store.save(config)
    print("действия: " + (", ".join(actions) if actions else "нет"))
    return 0


def command_autostart(args: argparse.Namespace) -> int:
    from .behaviors import autostart_enabled, set_autostart

    action = args.action or "status"
    if action in {"on", "off"}:
        exe = args.exe or sys.executable
        ok = set_autostart(action == "on", exe)
        print("автозапуск включён" if action == "on" and ok else ("автозапуск выключен" if ok else "не удалось изменить автозапуск"))
        return 0 if ok else 2
    print("автозапуск: " + ("включён" if autostart_enabled() else "выключен"))
    return 0


def command_import_csharp(args: argparse.Namespace) -> int:
    from .config import config_from_csharp

    store, _, journal, _ = _build(args)
    source = Path(args.path)
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        print(f"Не удалось прочитать {source}: {error}", file=sys.stderr)
        return 2
    imported = config_from_csharp(data)
    store.save(imported)
    journal.info(f"Импортирован конфиг C#: {source}")
    print(f"Импортировано: пресет {imported.preset}, целей {len(imported.targets)}, папка {imported.zapret_dir}")
    return 0



def command_quic(args: argparse.Namespace) -> int:
    from . import quic as quic_module

    store, config, _, _ = _build(args)
    action = args.action or "status"
    if action == "on":
        created, commands = quic_module.apply(config.quic_discord)
        config.quic = True
        store.save(config)
        print(f"QUIC-блок: правил {created}")
        for command in commands:
            print("  " + command)
        return 0 if created else 1
    if action == "off":
        quic_module.remove()
        config.quic = False
        store.save(config)
        print("QUIC-блок снят")
        return 0
    print("QUIC-блок: " + ("активен" if quic_module.active() else "выключен"))
    return 0


def command_proxy(args: argparse.Namespace) -> int:
    from . import sysproxy

    store, config, _, _ = _build(args)
    action = args.action or "status"
    if action == "on":
        config.proxy_backup = sysproxy.snapshot()
        ok, error = sysproxy.apply_socks("127.0.0.1", config.incy_port)
        if ok:
            config.system_proxy = True
            store.save(config)
            print(f"Системный прокси включён: socks=127.0.0.1:{config.incy_port}")
            return 0
        print(error, file=sys.stderr)
        return 2
    if action == "off":
        ok, error = sysproxy.restore(config.proxy_backup)
        config.system_proxy = False
        store.save(config)
        print("Прокси возвращён" if ok else f"Не удалось вернуть: {error}", file=sys.stderr if not ok else sys.stdout)
        return 0 if ok else 2
    enabled, server = sysproxy.status()
    print(("включён: " if enabled else "выключен") + server)
    return 0


def command_incy(args: argparse.Namespace) -> int:
    from .incy import Incy

    _store, config, _, _ = _build(args)
    incy = Incy(config.incy_exe, config.incy_port)
    action = args.action or "status"
    if action == "on":
        ok, error = incy.start()
        if not ok:
            print(error, file=sys.stderr)
            return 2
        print(f"INCY запущен на порту {config.incy_port}")
        return 0
    if action == "off":
        incy.stop()
        print("INCY остановлен")
        return 0
    status = incy.status()
    print(f"INCY: установлен {status['installed']}, работает {status['running']}, порт {status['port']}")
    return 0



def command_ipv6(args: argparse.Namespace) -> int:
    from . import ipv6

    store, config, _, _ = _build(args)
    action = args.action or "status"
    if action in {"on", "off"}:
        adapter = config.ipv6_disabled_adapter or ipv6.active_adapter()
        if not adapter:
            print("Не определён активный адаптер", file=sys.stderr)
            return 2
        ok, error = ipv6.set_enabled(adapter, action == "on")
        if not ok:
            print(f"Не удалось: {error}", file=sys.stderr)
            return 2
        config.ipv6_disabled_adapter = "" if action == "on" else adapter
        store.save(config)
        print(f"IPv6 {'включён' if action == 'on' else 'выключен'} на {adapter}")
        return 0
    adapter, state = ipv6.status()
    label = "неизвестно" if state is None else ("включён" if state else "выключен")
    print(f"IPv6: {adapter or 'адаптер не определён'} — {label}")
    return 0


def command_discord(args: argparse.Namespace) -> int:
    from .portable import restart_discord

    _store, _config, journal, _ = _build(args)
    ok, commands = restart_discord(dry_run=bool(getattr(args, "dry_run", False)))
    for command in commands:
        print("  " + command)
    journal.info("Перезапуск Discord: " + ("да" if ok else "клиент не найден"))
    return 0 if ok else 1


def command_portable(args: argparse.Namespace) -> int:
    from . import portable

    store, _, _, _ = _build(args)
    print(f"portable: {'да' if portable.is_portable() else 'нет'}")
    print(f"конфиг: {store.path}")
    return 0



def command_update(args: argparse.Namespace) -> int:
    from . import __version__
    from .updateguard import check

    _store, config, _, _ = _build(args)
    info = check(args.url or config.update_manifest_url, __version__)
    if info.error:
        print(info.error)
        # «обновлений нет» — это успешная проверка, а не ошибка.
        return 0 if info.error == "обновлений нет" else 1
    print(f"Доступно обновление: {info.latest}")
    print(info.url)
    if info.notes:
        print(info.notes[:400])
    return 0



def command_conflicts(args: argparse.Namespace) -> int:
    from .conflicts import detect

    findings = detect()
    if not findings:
        print("Конфликтов не найдено")
        return 0
    for item in findings:
        print("  " + item)
    return 1


def command_add_domain(args: argparse.Namespace) -> int:
    from .lists import add_domain

    _store, config, journal, _ = _build(args)
    ok, message = add_domain(config.zapret_dir, args.domain, exclude=bool(args.exclude))
    print(message)
    if ok:
        journal.info(f"Домен добавлен: {args.domain} → {message}")
    return 0 if ok else 2



def command_mtu(args: argparse.Namespace) -> int:
    from .zapret_tools import measure_mtu

    value = measure_mtu()
    print(f"MTU до 1.1.1.1: {value}" if value else "MTU не определён: ICMP заблокирован или нет сети")
    return 0 if value else 1


def command_zapret_version(args: argparse.Namespace) -> int:
    from .zapret_tools import installed_version, latest_version

    _store, config, _, _ = _build(args)
    installed = installed_version(config.zapret_dir) or "неизвестно"
    print(f"Установлен zapret: {installed}")
    if not args.offline:
        latest = latest_version() or "не удалось узнать"
        print(f"Последний релиз: {latest}")
    return 0


def command_webui(args: argparse.Namespace) -> int:
    from .webui import main as web_main

    return web_main(config_path=args.config, zapret_dir=args.zapret)


def build_parser() -> argparse.ArgumentParser:






    parser = argparse.ArgumentParser(prog="zapret-py", description="Обход DPI на zapret (Python-порт «Запрета»)")
    parser.add_argument("--config", help="путь к config.json")
    parser.add_argument("--zapret", help="папка zapret (переопределяет настройки)")
    parser.add_argument("--runs", type=int, help="прогонов на пресет (1–3)")
    parser.add_argument("--version", action="version", version=f"ZapretPy {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("status", help="состояние: права, папка, драйвер, обход")
    subparsers.add_parser("presets", help="список пресетов и проверка разбора")
    on = subparsers.add_parser("on", help="включить обход")
    on.add_argument("--preset", help="имя пресета")
    on.add_argument("--force", action="store_true", help="остановить чужой обход/службу zapret")
    subparsers.add_parser("off", help="остановить обход")
    check = subparsers.add_parser("check", help="проверить цели")
    check.add_argument("--only", help="только цель, содержащая подстроку")
    subparsers.add_parser("diagnose", help="диагноз DPI и рекомендации")
    scan = subparsers.add_parser("scan", help="подобрать лучший пресет")
    scan.add_argument("--limit", type=int, help="ограничить число кандидатов")
    scan.add_argument("--enable", action="store_true", help="включить лучший пресет")
    cfg = subparsers.add_parser("config", help="показать или изменить настройки")
    cfg.add_argument("--show", action="store_true", help="вывести JSON конфига")
    cfg.add_argument("--set", action="append", help="параметр=значение")
    telegram = subparsers.add_parser("telegram", help="Telegram-мост tg-ws-proxy")
    telegram.add_argument("action", nargs="?", choices=["status", "download", "on", "off", "link", "open"], default="status")
    lan = subparsers.add_parser("lan", help="LAN-прокси для телефона")
    lan.add_argument("action", nargs="?", choices=["status", "on", "off", "password"], default="status")
    lan.add_argument("--allow-lan", action="store_true", help="доступ из локальной сети")
    subparsers.add_parser("health", help="здоровье соединения")
    history = subparsers.add_parser("history", help="снимки настроек")
    history.add_argument("action", nargs="?", choices=["list", "capture", "restore"], default="list")
    history.add_argument("--name", help="номер снимка")
    subparsers.add_parser("report", help="отчёт «плохо работает»")
    subparsers.add_parser("tick", help="один тик расписания и сторожей")
    autostart = subparsers.add_parser("autostart", help="автозапуск при входе")
    autostart.add_argument("action", nargs="?", choices=["status", "on", "off"], default="status")
    autostart.add_argument("--exe", help="путь к exe для автозапуска")
    importer = subparsers.add_parser("import-csharp", help="импорт config.json от C#-версии")
    importer.add_argument("path", help="путь к config.json")
    quic_parser = subparsers.add_parser("quic", help="QUIC-блок в брандмауэре")
    quic_parser.add_argument("action", nargs="?", choices=["status", "on", "off"], default="status")
    proxy_parser = subparsers.add_parser("proxy", help="системный прокси WinINET")
    proxy_parser.add_argument("action", nargs="?", choices=["status", "on", "off"], default="status")
    incy_parser = subparsers.add_parser("incy", help="INCY VPN")
    incy_parser.add_argument("action", nargs="?", choices=["status", "on", "off"], default="status")
    ipv6_parser = subparsers.add_parser("ipv6", help="IPv6 на активном адаптере")
    ipv6_parser.add_argument("action", nargs="?", choices=["status", "on", "off"], default="status")
    discord_parser = subparsers.add_parser("discord", help="перезапуск Discord")
    discord_parser.add_argument("--dry-run", action="store_true", help="только показать команды")
    subparsers.add_parser("portable", help="portable-режим и путь конфига")
    update_parser = subparsers.add_parser("update", help="проверка обновлений")
    update_parser.add_argument("--url", help="адрес манифеста")
    subparsers.add_parser("conflicts", help="конфликты окружения")
    domain_parser = subparsers.add_parser("add-domain", help="добавить домен в список zapret")
    domain_parser.add_argument("domain", help="домен, например example.com")
    domain_parser.add_argument("--exclude", action="store_true", help="в список исключений")
    subparsers.add_parser("mtu", help="измерить MTU до 1.1.1.1")
    version_parser = subparsers.add_parser("zapret-version", help="версия установленного zapret")
    version_parser.add_argument("--offline", action="store_true", help="без запроса к GitHub")
    subparsers.add_parser("webui", help="web-интерфейс (pywebview)")
    subparsers.add_parser("gui", help="графический интерфейс")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "status": command_status,
        "presets": command_presets,
        "on": command_on,
        "off": command_off,
        "check": command_check,
        "diagnose": command_diagnose,
        "scan": command_scan,
        "config": command_config,
        "telegram": command_telegram,
        "lan": command_lan,
        "health": command_health,
        "history": command_history,
        "report": command_report,
        "import-csharp": command_import_csharp,
        "tick": command_tick,
        "autostart": command_autostart,
        "quic": command_quic,
        "proxy": command_proxy,
        "incy": command_incy,
        "ipv6": command_ipv6,
        "discord": command_discord,
        "portable": command_portable,
        "update": command_update,
        "conflicts": command_conflicts,
        "add-domain": command_add_domain,
        "mtu": command_mtu,
        "zapret-version": command_zapret_version,
        "webui": command_webui,
        "gui": command_gui,
    }
    try:
        return handlers[args.command](args)
    except KeyboardInterrupt:
        print("\nПрервано")
        return 130
    except RuntimeError as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
