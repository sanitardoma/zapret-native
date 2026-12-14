"""Разбор .bat-пресетов zapret в готовую команду winws2 (порт PresetParser.cs)."""
from __future__ import annotations

import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .winproc import run_hidden

EXE_NAMES = ("winws2.exe", "winws.exe")


@dataclass
class PresetCommand:
    exe: str = ""
    args: str = ""
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error


def list_presets(zapret_dir: str | Path) -> list[str]:
    directory = Path(zapret_dir)
    if not directory.is_dir():
        return []
    return sorted(
        item.name
        for item in directory.glob("*.bat")
        if item.is_file() and item.name.lower() != "service.bat"
    )


def _join_winws_line(lines: list[str]) -> str:
    builder: list[str] = []
    capture = False
    for raw in lines:
        line = (raw or "").strip()
        if not line:
            continue
        if line.startswith("::") or line.lower().startswith("rem "):
            continue
        if not capture:
            lowered = line.lower()
            if "winws2.exe" not in lowered and "winws.exe" not in lowered:
                continue
            capture = True
        continued = line.endswith("^")
        if continued:
            line = line[:-1].rstrip()
        builder.append(line)
        if not continued:
            break
    return " ".join(builder)


def _probe_variables(zapret_dir: Path, timeout: float = 8.0) -> dict[str, str]:
    """Значения переменных, которые пресет берёт из service.bat."""
    variables: dict[str, str] = {}
    script = Path(tempfile.gettempdir()) / f"zapret-vars-{os.getpid()}.cmd"
    body = "\r\n".join(
        [
            "@echo off",
            f'cd /d "{zapret_dir}"',
            "call service.bat load_youtube_ws >nul 2>&1",
            "call service.bat load_game_filter >nul 2>&1",
            "set YoutubeWSOptions",
            "set YoutubeWSProfile",
            "set GameFilterTCP",
            "set GameFilterUDP",
            "set GameFilter",
            "",
        ]
    )
    try:
        script.write_text(body, encoding="ascii", errors="replace")
        completed = run_hidden(
            [os.environ.get("COMSPEC", "cmd.exe"), "/c", str(script)],
            cwd=str(zapret_dir),
            capture_output=True,
            check=False,
            timeout=timeout,
        )
        output = completed.stdout.decode("cp866", errors="replace")
        for line in output.splitlines():
            value = line.strip()
            if "=" not in value:
                continue
            name, _, data = value.partition("=")
            name = name.strip()
            if name:
                variables[name] = data.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    finally:
        try:
            script.unlink(missing_ok=True)
        except OSError:
            pass
    return variables


_VARIABLE_CACHE: dict[str, dict[str, str]] = {}


def _variables_for(zapret_dir: Path) -> dict[str, str]:
    key = str(zapret_dir).lower()
    if key not in _VARIABLE_CACHE:
        _VARIABLE_CACHE[key] = _probe_variables(zapret_dir)
    return _VARIABLE_CACHE[key]


def _value(variables: dict[str, str], name: str, fallback: str) -> str:
    value = variables.get(name, "")
    return value if value else fallback


def _expand(text: str, zapret_dir: Path, variables: dict[str, str]) -> tuple[str, str]:
    root = str(zapret_dir.resolve())
    replacements = [
        ("%~dp0", root + "\\"),
        ("%BIN%", root + "\\bin\\"),
        ("%LISTS%", root + "\\lists\\"),
        ("%LUA%", root + "\\lua\\"),
        ("%GameFilterTCP%", _value(variables, "GameFilterTCP", "12")),
        ("%GameFilterUDP%", _value(variables, "GameFilterUDP", "12")),
        ("%GameFilter%", _value(variables, "GameFilter", "12")),
        ("%YoutubeWSOptions%", _value(variables, "YoutubeWSOptions", "")),
        ("%YoutubeWSProfile%", _value(variables, "YoutubeWSProfile", "")),
    ]
    for source, target in replacements:
        text = text.replace(source, target)
    open_index = text.find("%")
    if open_index >= 0:
        close_index = text.find("%", open_index + 1)
        if close_index > open_index:
            name = text[open_index + 1 : close_index]
            if name and " " not in name and '"' not in name and "\\" not in name:
                return text, f"прямой запуск не поддерживается: неизвестная переменная %{name}%"
    while "  " in text:
        text = text.replace("  ", " ")
    return text, ""



def _cut_pipe(text: str) -> str:
    """Отрезать cmd-пайп/перенаправление: это не аргументы winws2."""
    in_quotes = False
    for index, symbol in enumerate(text):
        if symbol == '"':
            in_quotes = not in_quotes
            continue
        if symbol == "|" and not in_quotes:
            return text[:index].strip()
    return text

def parse(zapret_dir: str | Path, preset: str) -> PresetCommand:
    """Разобрать пресет; в ошибке — причина, в exe/args — готовая команда."""
    directory = Path(zapret_dir)
    if not preset:
        return PresetCommand(error="не задана папка zapret или пресет")
    bat = directory / preset
    if not bat.is_file():
        return PresetCommand(error=f"пресет не найден: {preset}")
    try:
        lines = bat.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as error:
        return PresetCommand(error=f"не удалось прочитать пресет: {error}")
    joined = _join_winws_line(lines)
    if not joined:
        return PresetCommand(error="в пресете не найдена строка winws2.exe")
    lowered = joined.lower()
    exe_name = ""
    index = -1
    for candidate in EXE_NAMES:
        index = lowered.find(candidate.lower())
        if index >= 0:
            exe_name = candidate
            break
    if index < 0:
        return PresetCommand(error="в пресете не найден winws")
    args = joined[index + len(exe_name) :].strip()
    args = args.lstrip('" ')
    args = _cut_pipe(args)
    args, expand_error = _expand(args, directory, _variables_for(directory))
    if expand_error:
        return PresetCommand(error=expand_error)
    exe = directory / "bin" / exe_name
    if not exe.is_file():
        return PresetCommand(error=f"не найден {exe_name}")
    return PresetCommand(exe=str(exe), args=args)
