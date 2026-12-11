"""Системные инструменты: MTU, версии zapret, DoH, ipset и обновление zapret.

Порт native/src/ZapretUpdater.cs, NetworkInfo (DoH) и ZapretLists (ipset).
Правило паритета: сначала правка в C#, потом здесь.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from .winproc import run_hidden

USER_AGENT = "ZapretPy/0.5"
REPO = "Flowseal/zapret-discord-youtube"
VERSION_URL = f"https://raw.githubusercontent.com/{REPO}/main/.service/version.txt"
RELEASE_API = f"https://api.github.com/repos/{REPO}/releases/latest"
DOH_TEMPLATE = "https://cloudflare-dns.com/dns-query"
DOH_SERVERS = ("1.1.1.1", "1.0.0.1")
# Архив меньше этого размера считаем битым (как в ZapretUpdater.DownloadAndPrepare).
MIN_ARCHIVE_BYTES = 100_000


def _decode(data: bytes) -> str:
    for encoding in ("cp866", "utf-8", "cp1251"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("cp866", errors="replace")


def _run(arguments: list[str], timeout: int = 20) -> tuple[bool, str]:
    try:
        completed = run_hidden(arguments, capture_output=True, check=False, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as error:
        return False, str(error)
    output = _decode(completed.stdout) + _decode(completed.stderr)
    return completed.returncode == 0, output.strip()


# ---------------------------------------------------------------- MTU
def _ping_ok(output: str) -> bool:
    lowered = output.lower()
    return "ttl=" in lowered or "ttl " in lowered


def measure_mtu(host: str = "1.1.1.1", timeout: float = 1.0) -> int | None:
    """Подобрать MTU пингом с DF: 1472…1200, вернуть размер пакета + 28."""
    for size in range(1472, 1199, -20):
        try:
            completed = run_hidden(
                ["ping", "-n", "1", "-f", "-l", str(size), "-w", str(int(timeout * 1000)), host],
                capture_output=True,
                check=False,
                timeout=timeout + 2,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        output = _decode(completed.stdout)
        if _ping_ok(output):
            return size + 28
    return None


# ---------------------------------------------------------------- Версии
def local_version(zapret_dir: str) -> str:
    """Версия установленного zapret из service.bat (LOCAL_VERSION=x.y.z), как в C#."""
    if not zapret_dir:
        return ""
    service = Path(zapret_dir) / "service.bat"
    if not service.is_file():
        return ""
    try:
        for line in service.read_text(encoding="utf-8", errors="replace").splitlines():
            text = line.strip()
            if not text.lower().startswith("set") or "local_version" not in text.lower():
                continue
            if "=" not in text:
                continue
            return text.split("=", 1)[1].strip().strip('"').strip()
    except OSError:
        return ""
    return ""


def installed_version(zapret_dir: str) -> str:
    """Локальная версия: service.bat, затем version.txt (у старых сборок его нет)."""
    value = local_version(zapret_dir)
    if value:
        return value
    root = Path(zapret_dir)
    for name in ("version.txt", "VERSION", "version"):
        file = root / name
        if not file.is_file():
            continue
        try:
            text = file.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        match = re.search(r"\d+(?:\.\d+)+", text)
        if match:
            return match.group(0)
    return ""


def latest_version(repo: str = REPO, timeout: float = 8.0) -> str:
    try:
        request = urllib.request.Request(VERSION_URL, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            text = response.read().decode("utf-8", errors="replace").strip()
    except Exception:  # noqa: BLE001
        text = ""
    if text:
        match = re.search(r"\d+(?:\.\d+)+", text)
        if match:
            return match.group(0)
    try:
        request = urllib.request.Request(
            f"https://api.github.com/repos/{repo}/releases/latest",
            headers={"User-Agent": USER_AGENT},
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return ""
    tag = str(data.get("tag_name") or data.get("name") or "")
    match = re.search(r"\d+(?:\.\d+)+", tag)
    return match.group(0) if match else ""


# ---------------------------------------------------------------- DoH (Windows 11)
def parse_doh_output(output: str) -> str:
    """Разбор `netsh dns show global`: включён / выключен / не поддерживается."""
    lowered = output.lower()
    if "doh" not in lowered and "шифрован" not in lowered:
        return "не поддерживается системой"
    enabled = "yes" in lowered or "да" in lowered
    return "включён" if enabled else "выключен"


def doh_state() -> str:
    ok, output = _run(["netsh", "dns", "show", "global"], timeout=10)
    if not ok and not output:
        return "не поддерживается системой"
    return parse_doh_output(output)


def set_doh(enabled: bool) -> tuple[bool, str]:
    """Включить или выключить DNS over HTTPS (Windows 11), как Platform.cs SetDoh."""
    if enabled:
        for server in DOH_SERVERS:
            _run(["netsh", "dns", "delete", "encryption", f"server={server}"])
        for server in DOH_SERVERS:
            _run(["netsh", "dns", "add", "encryption", f"server={server}",
                  f"dohtemplate={DOH_TEMPLATE}", "autoupgrade=yes"])
        ok, output = _run(["netsh", "dns", "set", "global", "doh=yes"])
    else:
        ok, output = _run(["netsh", "dns", "set", "global", "doh=no"])
    if not ok:
        return False, output or "команда DoH не выполнена"
    return True, ""


# ---------------------------------------------------------------- ipset
def ipset_state(zapret_dir: str) -> str:
    """Состояние ipset-all.txt: loaded / stub / empty / missing / unknown."""
    try:
        file = Path(zapret_dir) / "lists" / "ipset-all.txt"
        if not file.is_file():
            return "missing"
        text = file.read_text(encoding="utf-8", errors="replace")
        lines = [line for line in text.splitlines() if line.strip()]
        if not lines:
            return "empty"
        if len(lines) <= 2 and "203.0.113.113" in text:
            return "stub"
        return "loaded"
    except OSError:
        return "unknown"


def restore_ipset(zapret_dir: str) -> tuple[bool, str]:
    """Вернуть полный ipset из ipset-all.txt.backup (заглушку сохраняем рядом)."""
    import time

    lists = Path(zapret_dir) / "lists"
    file = lists / "ipset-all.txt"
    backup = lists / "ipset-all.txt.backup"
    if not backup.is_file():
        return False, "нет файла ipset-all.txt.backup"
    try:
        if file.is_file():
            stamp = time.strftime("%Y%m%d-%H%M%S")
            shutil.copyfile(file, lists / f"ipset-all.txt.stub-{stamp}")
        shutil.copyfile(backup, file)
    except OSError as error:
        return False, str(error)
    return True, ""


# ---------------------------------------------------------------- Обновление zapret
def safe_tag(tag: str) -> str:
    """Тег релиза → безопасное имя папки: буквы, цифры, точка, дефис, подчёркивание."""
    if not tag:
        return "new"
    text = tag.strip().lstrip("vV")
    builder = "".join(symbol for symbol in text
                      if symbol.isalnum() or symbol in ".-_")
    result = builder.strip(".-_")
    if not result or len(result) > 40 or ".." in result:
        return ""
    return result


def zip_asset(release: dict) -> str:
    """Первый zip-ассет релиза, иначе zipball."""
    for asset in release.get("assets") or []:
        url = str(asset.get("browser_download_url") or "")
        if url.lower().endswith(".zip"):
            return url
    return str(release.get("zipball_url") or "")


def zip_digest(release: dict) -> str:
    """digest zip-ассета из release JSON GitHub (sha256:...), если он есть."""
    for asset in release.get("assets") or []:
        url = str(asset.get("browser_download_url") or "")
        if url.lower().endswith(".zip"):
            return str(asset.get("digest") or "")
    return ""


def _flatten(target: Path) -> None:
    """Распаковка может дать вложенную папку — поднимаем содержимое на уровень выше."""
    if (target / "service.bat").is_file():
        return
    directories = [item for item in target.iterdir() if item.is_dir()]
    if len(directories) != 1:
        return
    inner = directories[0]
    for entry in list(inner.iterdir()):
        destination = target / entry.name
        if destination.exists():
            continue
        shutil.move(str(entry), str(destination))
    try:
        inner.rmdir()
    except OSError:
        pass


USER_LISTS = (
    "list-general-user.txt",
    "list-exclude-user.txt",
    "ipset-exclude-user.txt",
    "list-vpn-only.txt",
)


def _migrate_user_lists(old_dir: Path, new_dir: Path, log=None) -> None:
    old_lists, new_lists = old_dir / "lists", new_dir / "lists"
    if old_lists.is_dir() and new_lists.is_dir():
        for name in USER_LISTS:
            source = old_lists / name
            try:
                if source.is_file() and source.stat().st_size >= 2:
                    shutil.copyfile(source, new_lists / name)
            except OSError as error:
                if log:
                    log(f"Не удалось перенести {name}: {error}")
    old_utils, new_utils = old_dir / "utils", new_dir / "utils"
    if old_utils.is_dir() and new_utils.is_dir():
        for file in old_utils.glob("*.enabled"):
            try:
                shutil.copyfile(file, new_utils / file.name)
            except OSError:
                continue


def fetch_release(timeout: float = 30.0) -> dict:
    request = urllib.request.Request(RELEASE_API, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def prepare_update(current_dir: str, log=None) -> tuple[str, str]:
    """Скачать последний релиз, распаковать рядом и перенести пользовательские списки.

    Возвращает (путь новой папки, ошибка). При ошибке путь пустой,
    текущая папка остаётся нетронутой — как в ZapretUpdater.DownloadAndPrepare.
    """
    def emit(message: str) -> None:
        if log:
            log(message)

    if not current_dir:
        return "", "папка zapret не задана"
    try:
        release = fetch_release()
    except Exception as error:  # noqa: BLE001
        return "", f"не удалось получить релиз: {error}"
    tag = str(release.get("tag_name") or "")
    url = zip_asset(release)
    if not url:
        return "", "в релизе нет zip-архива"
    target_tag = safe_tag(tag)
    if not target_tag:
        return "", "некорректный тег релиза"
    parent = Path(current_dir).resolve().parent
    target = parent / f"zapret-discord-youtube-{target_tag}"
    if str(target).lower() == str(Path(current_dir).resolve()).lower():
        return "", "эта версия уже установлена"

    emit(f"Скачивание zapret {tag}: {url}")
    temporary = Path(tempfile.gettempdir()) / f"zapret-update-{tag or 'new'}.zip"
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=600) as response:
            data = response.read()
        if len(data) < MIN_ARCHIVE_BYTES:
            return "", "архив подозрительно маленький"
        digest = zip_digest(release)
        if digest.lower().startswith("sha256:"):
            expected = digest.split(":", 1)[1].strip().lower()
            actual = hashlib.sha256(data).hexdigest()
            if actual != expected:
                return "", "SHA-256 архива не совпал с релизом — скачивание отклонено"
            emit("SHA-256 архива совпал с релизом")
        temporary.write_bytes(data)
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(temporary) as archive:
            archive.extractall(target)
        _flatten(target)
        if not (target / "service.bat").is_file():
            shutil.rmtree(target, ignore_errors=True)
            return "", "в архиве нет service.bat"
        _migrate_user_lists(Path(current_dir), target, log)
        emit(f"Готово: {target}")
        return str(target), ""
    except Exception as error:  # noqa: BLE001
        shutil.rmtree(target, ignore_errors=True)
        return "", str(error)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
