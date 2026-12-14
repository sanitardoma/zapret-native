"""Проверка обновлений по манифесту и скачивание с SHA-256 (порт UpdateGuard)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import threading
import time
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


def download(url: str, target: str, expected_sha: str = "",
             progress=None) -> tuple[bool, str]:
    """Скачать файл и проверить SHA-256.

    ``progress(percent, done_bytes, total_bytes)`` вызывается по мере чтения:
    обновление программы весит десятки мегабайт, и UI должен показывать ход.
    Недокачанный файл удаляется: иначе следующий запуск увидит «готовое» .new.
    """
    destination = Path(target)
    part = destination.with_name(destination.name + ".part")
    digest = hashlib.sha256()
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=120) as response:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            destination.parent.mkdir(parents=True, exist_ok=True)
            with open(part, "wb") as stream:
                while True:
                    chunk = response.read(262144)
                    if not chunk:
                        break
                    stream.write(chunk)
                    digest.update(chunk)
                    done += len(chunk)
                    if progress is not None:
                        percent = int(done * 100 / total) if total else 0
                        try:
                            progress(percent, done, total)
                        except Exception:  # noqa: BLE001, S110 - прогресс не критичен
                            pass
            # read(amt) при раннем обрыве соединения возвращает b"" без
            # исключения. Без сверки с Content-Length обрезанный exe считался
            # успешно скачанным (а при пустом expected_sha ещё и «проверенным»).
            if total and done != total:
                raise OSError(f"загрузка оборвана: получено {done} из {total} байт")
    except Exception as error:  # noqa: BLE001
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        return False, str(error)
    if expected_sha and digest.hexdigest() != expected_sha.replace("sha256:", "").lower():
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        return False, "SHA-256 не совпал"
    try:
        part.replace(destination)
    except OSError as error:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        return False, str(error)
    return True, ""


def stage_update(url: str, target_exe: str, expected_sha: str = "",
                 progress=None) -> tuple[bool, str]:
    """Скачать новый exe рядом и подготовить cmd-скрипт замены с перезапуском."""
    if not str(expected_sha or "").strip():
        return False, "в манифесте не указан SHA-256 — обновление отклонено"
    target = Path(target_exe)
    staged = target.with_suffix(target.suffix + ".new")
    ok, error = download(url, str(staged), expected_sha, progress=progress)
    if not ok:
        return False, error
    prepare_install(str(target), "")
    script = target.parent / "apply-update.cmd"
    body = (
        "@echo off\r\n"
        "ping 127.0.0.1 -n 4 >nul\r\n"
        f'move /y "{staged}" "{target}" >nul\r\n'
        "if errorlevel 1 exit /b 1\r\n"
        f'start "" "{target}"\r\n'
        'del "%~f0"\r\n'
    )
    try:
        script.write_text(body, encoding="cp866", errors="replace")
    except OSError as write_error:
        return False, str(write_error)
    return True, str(script)


def install(url: str, target_exe: str, expected_sha: str = "",
            progress=None) -> tuple[bool, str]:
    """Скачать обновление, подготовить замену и запустить скрипт (Updater.Install).

    Скрипт ждёт выхода программы, заменяет exe и запускает новый. Вызывающий код
    должен закрыть окно сразу после успеха. ``progress`` — см. :func:`download`.
    """
    ok, script = stage_update(url, target_exe, expected_sha, progress=progress)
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
    "if errorlevel 1 exit /b 1\r\n"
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
    prepare_install(str(target), "")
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

UPDATE_STATE = "update-state.json"
BOOT_HISTORY = "boot-history.json"


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, data: dict) -> bool:
    """Атомарно записать JSON состояния (обрыв питания не оставит полфайла)."""
    temporary = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(temporary, "w", encoding="utf-8", newline="") as stream:
            stream.write(json.dumps(data, ensure_ascii=False))
            stream.flush()
            try:
                os.fsync(stream.fileno())
            except OSError:
                pass
        os.replace(temporary, path)
        return True
    except OSError:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def _warn(log, message: str) -> None:
    if log is not None:
        try:
            log(message)
        except Exception:  # noqa: BLE001,S110 - журнал не должен мешать обновлению
            pass


def prepare_install(target_exe: str, version: str = "", log=None) -> None:
    """Перед заменой exe сохранить текущий как .old и записать маркер обновления."""
    target = Path(target_exe)
    old = target.with_name(target.name + ".old")
    try:
        if target.exists():
            shutil.copy2(target, old)
    except OSError as error:
        _warn(log, f"Обновление: не удалось сохранить копию {old.name}: {error}")
    if not _write_json(target.parent / UPDATE_STATE, {
        "version": version, "at": time.time(), "boots": 0, "previous": str(old),
    }):
        _warn(log, "Обновление: не удалось записать update-state.json — откат может не сработать")


def recover_on_start(target_exe: str | None = None, launch: bool = True, log=None) -> str:
    """Проверить маркер обновления: after 3 неудачных старта вернуть старый exe."""
    target = Path(target_exe or sys.executable)
    state = target.parent / UPDATE_STATE
    if not state.exists():
        return "none"
    data = _read_json(state)
    if not data:
        old_candidate = target.with_name(target.name + ".old")
        if not old_candidate.exists():
            return "none"
        # Маркер обновления повреждён, но старая версия есть: не считаем,
        # что обновления не было — иначе откат был бы потерян навсегда.
        data = {"boots": 2, "previous": str(old_candidate)}
    try:
        data["boots"] = int(data.get("boots", 0)) + 1
    except (TypeError, ValueError):
        data["boots"] = 1
    old = Path(str(data.get("previous", "")))
    if data["boots"] >= 3 and old.exists():
        script = target.parent / "rollback-update.cmd"
        body = (
            "@echo off\r\n"
            "ping 127.0.0.1 -n 4 >nul\r\n"
            f'copy /y "{old}" "{target}" >nul\r\n'
            "if errorlevel 1 exit /b 1\r\n"
            f'del "{state}" >nul\r\n'
            f'start "" "{target}"\r\n'
            f'del "{old}" >nul\r\n'
            'del "%~f0"\r\n'
        )
        try:
            script.write_text(body, encoding="cp866", errors="replace")
        except OSError as error:
            _warn(log, f"Откат обновления: не удалось записать скрипт: {error}")
            return "pending"
        if launch:
            try:
                from .winproc import popen_hidden
                popen_hidden(["cmd", "/c", str(script)])
            except OSError as error:
                _warn(log, f"Откат обновления: не удалось запустить скрипт: {error}")
                return "pending"
        return "rolled_back"
    if not _write_json(state, data):
        _warn(log, "Обновление: не удалось сохранить счётчик запусков update-state.json")
    return "pending"


def confirm_update(target_exe: str | None = None, log=None) -> None:
    """Обновление признано удачным: убрать маркер и старый exe."""
    target = Path(target_exe or sys.executable)
    for name in (UPDATE_STATE,):
        try:
            (target.parent / name).unlink(missing_ok=True)
        except OSError as error:
            _warn(log, f"Обновление: не удалось удалить {name}: {error}")
    try:
        target.with_name(target.name + ".old").unlink(missing_ok=True)
    except OSError as error:
        _warn(log, f"Обновление: не удалось удалить старую копию: {error}")


def mark_clean_exit(target_exe: str | None = None, log=None) -> None:
    """Штатный выход: следующий запуск не считается частью crash-loop."""
    target = Path(target_exe or sys.executable)
    if not _write_json(target.parent / BOOT_HISTORY, {"times": [], "clean": True}):
        _warn(log, "Журнал запусков: не удалось отметить чистый выход")


def record_boot(target_exe: str | None = None, log=None) -> bool:
    """Три запуска за 5 минут без штатного выхода — вероятный crash-loop.

    После чистого выхода история обнуляется: обычные перезапуски программы
    (обновление, «Выход» → запуск) больше не включают Safe Mode.
    """
    target = Path(target_exe or sys.executable)
    path = target.parent / BOOT_HISTORY
    now = time.time()
    data = _read_json(path)
    raw_times = data.get("times", [])
    if not isinstance(raw_times, list):
        raw_times = []
    times: list[float] = []
    for item in raw_times:
        try:
            value = float(item)
        except (TypeError, ValueError):
            continue
        if now - value < 300:
            times.append(value)
    if data.get("clean"):
        times = []
    times.append(now)
    if not _write_json(path, {"times": times, "clean": False}):
        _warn(log, "Журнал запусков: не удалось сохранить историю — crash-loop не отслеживается")
    return len(times) >= 3


def mark_healthy_later(target_exe: str | None = None, delay: float = 60.0, log=None) -> None:
    """Через минуту стабильной работы считать запуск удачным."""
    import time as _time

    _time.sleep(delay)
    confirm_update(target_exe, log=log)
    target = Path(target_exe or sys.executable)
    if not _write_json(target.parent / BOOT_HISTORY, {"times": [], "clean": True}):
        _warn(log, "Журнал запусков: не удалось отметить успешный запуск")
