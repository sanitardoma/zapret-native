"""Проверка обновлений по манифесту и скачивание с SHA-256 (порт UpdateGuard)."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import urllib.request
from dataclasses import dataclass
from pathlib import Path

USER_AGENT = "ZapretPy/0.2"


@dataclass
class UpdateInfo:
    latest: str = ""
    url: str = ""
    sha256: str = ""
    notes: str = ""
    error: str = ""

    @property
    def available(self) -> bool:
        return bool(self.latest and self.url and not self.error)


def parse_version(text: str) -> tuple[int, ...]:
    numbers = re.findall(r"\d+", str(text))
    return tuple(int(number) for number in numbers[:4]) or (0,)


def is_newer(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def check(manifest_url: str, current_version: str, timeout: float = 8.0) -> UpdateInfo:
    info = UpdateInfo()
    if not manifest_url:
        info.error = "не задан адрес манифеста"
        return info
    try:
        request = urllib.request.Request(manifest_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception as error:  # noqa: BLE001
        info.error = str(error)
        return info
    if not isinstance(data, dict):
        info.error = "некорректный манифест"
        return info
    info.latest = str(data.get("version") or data.get("tag_name") or data.get("tag") or "")
    info.url = str(data.get("url") or data.get("download") or data.get("html_url") or "")
    info.sha256 = str(data.get("sha256") or data.get("sha") or "").lower()
    info.notes = str(data.get("notes") or data.get("body") or "")
    if not is_newer(info.latest, current_version):
        info.error = "обновлений нет"
    return info


def download(url: str, target: str, expected_sha: str = "") -> tuple[bool, str]:
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=120) as response:
            payload = response.read()
    except Exception as error:  # noqa: BLE001
        return False, str(error)
    if expected_sha and hashlib.sha256(payload).hexdigest() != expected_sha.replace("sha256:", "").lower():
        return False, "SHA-256 не совпал"
    try:
        with open(target, "wb") as stream:
            stream.write(payload)
    except OSError as error:
        return False, str(error)
    return True, ""


def stage_update(url: str, target_exe: str, expected_sha: str = "") -> tuple[bool, str]:
    """Скачать новый exe рядом и подготовить cmd-скрипт замены с перезапуском."""
    target = Path(target_exe)
    staged = target.with_suffix(target.suffix + ".new")
    ok, error = download(url, str(staged), expected_sha)
    if not ok:
        return False, error
    script = target.parent / "apply-update.cmd"
    body = (
        "@echo off\r\n"
        "ping 127.0.0.1 -n 4 >nul\r\n"
        f'move /y "{staged}" "{target}" >nul\r\n'
        f'start "" "{target}"\r\n'
        'del "%~f0"\r\n'
    )
    try:
        script.write_text(body, encoding="cp866", errors="replace")
    except OSError as write_error:
        return False, str(write_error)
    return True, str(script)


def install(url: str, target_exe: str, expected_sha: str = "") -> tuple[bool, str]:
    """Скачать обновление, подготовить замену и запустить скрипт (Updater.Install).

    Скрипт ждёт выхода программы, заменяет exe и запускает новый. Вызывающий код
    должен закрыть окно сразу после успеха.
    """
    ok, script = stage_update(url, target_exe, expected_sha)
    if not ok:
        return False, script
    try:
        from .winproc import popen_hidden

        popen_hidden(["cmd", "/c", script], close_fds=True)
    except OSError as error:
        return False, str(error)
    return True, script


APPLY_SCRIPT = (
    "@echo off\r\n"
    "ping 127.0.0.1 -n 4 >nul\r\n"
    'move /y "{staged}" "{target}" >nul\r\n'
    'start "" "{target}"\r\n'
    'del "%~f0"\r\n'
)


def available_in_folder(folder: str) -> str:
    """Что лежит в папке update рядом с программой (Updater.Available)."""
    directory = Path(folder)
    try:
        files = sorted(item.name for item in directory.glob("*.exe") if item.is_file())
    except OSError:
        return ""
    return files[0] if files else ""


def install_from_folder(folder: str, target_exe: str) -> tuple[bool, str]:
    """Установить exe из папки update: копия рядом, скрипт замены и перезапуск."""
    directory = Path(folder)
    candidates = sorted(item for item in directory.glob("*.exe") if item.is_file())
    if not candidates:
        return False, "в папке update нет exe"
    target = Path(target_exe)
    staged = target.with_suffix(target.suffix + ".new")
    try:
        shutil.copyfile(candidates[0], staged)
    except OSError as error:
        return False, str(error)
    script = target.parent / "apply-update.cmd"
    try:
        script.write_text(APPLY_SCRIPT.format(staged=staged, target=target),
                          encoding="cp866", errors="replace")
    except OSError as error:
        return False, str(error)
    try:
        from .winproc import popen_hidden

        popen_hidden(["cmd", "/c", str(script)], close_fds=True)
    except OSError as error:
        return False, str(error)
    return True, str(script)
