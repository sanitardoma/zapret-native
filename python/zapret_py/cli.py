"""Командная строка ZapretPy."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .checks import CheckResult, run_checks
from .config import Config, ConfigStore, autodetect_zapret_dir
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
    _, config, journal, engine = _build(args)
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
    store, config, journal, engine = _build(args)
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
