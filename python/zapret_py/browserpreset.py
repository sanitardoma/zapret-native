"""Пресет «только браузер»: копия обычного пресета с фильтрами TCP 80/443 и UDP 443."""
from __future__ import annotations

import re
from pathlib import Path

NAME = "browser-only.bat"


def build(zapret_dir: str, base_preset: str, voice: bool = False) -> tuple[bool, str]:
    """Собрать browser-only.bat рядом с базовым пресетом; вернуть (успех, сообщение)."""
    folder = Path(zapret_dir or "")
    if not folder.is_dir():
        return False, "папка zapret не найдена"
    if not base_preset:
        return False, "не выбран базовый пресет"
    source = folder / base_preset
    if not source.is_file():
        return False, "пресет не найден: " + base_preset
    try:
        lines = source.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as error:
        return False, str(error)
    patched = False
    for index, line in enumerate(lines):
        if "winws2.exe" not in line.lower():
            continue
        # Убираем фильтры базового пресета и ставим браузерные.
        line = re.sub(r"--wf-tcp-out=\S+", "--wf-tcp-out=80,443", line)
        line = re.sub(r"--wf-udp-out=\S+",
                      "--wf-udp-out=443,19294-19344,50000-50100" if voice else "--wf-udp-out=443",
                      line)
        if "--wf-tcp-out=" not in line:
            line = line.replace('winws2.exe"', 'winws2.exe" --wf-tcp-out=80,443')
        if "--wf-udp-out=" not in line:
            udp = "--wf-udp-out=443,19294-19344,50000-50100" if voice else "--wf-udp-out=443"
            line = line.replace('winws2.exe"', 'winws2.exe" ' + udp)
        lines[index] = line
        patched = True
    if not patched:
        return False, "в пресете нет строки winws2.exe"
    try:
        (folder / NAME).write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError as error:
        return False, str(error)
    return True, NAME
