"""Менеджер компонентов обхода: состояние, обновления, установка.

Компоненты: zapret (служба обхода), Xray-core, tg-ws-proxy, tun2socks и
список заблокированных доменов Re:filter. Модуль только описывает состояние,
сравнивает его с последним релизом на GitHub и ставит бинарники в корень
данных приложения (``root``). Само обновление zapret — отдельная кнопка
приложения, поэтому здесь оно возвращается действием ``zapret_update``.

Сеть трогают только :func:`check_updates` и :func:`install`; :func:`status`
работает офлайн и берёт последние теги из кэша ``components.json``.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from . import refilter
from .winproc import run_hidden

USER_AGENT = "ZapretPy/4.4"
GITHUB_API = "https://api.github.com/repos/{repo}/releases/latest"

ZAPRET_REPO = "Flowseal/zapret-discord-youtube"
XRAY_REPO = "XTLS/Xray-core"
TGWS_REPO = "Flowseal/tg-ws-proxy"
TUN2SOCKS_REPO = "xjasonlyu/tun2socks"

#: Какой файл релиза нам подходит.
XRAY_ASSET_MARK = "windows-64"
TGWS_ASSET = "TgWsProxy_windows.exe"
TUN2SOCKS_ASSET = "tun2socks-windows-amd64.zip"
#: WinTun в архив tun2socks не входит: берём официальную сборку.
WINTUN_URL = "https://www.wintun.net/builds/wintun-0.14.1.zip"
#: Зеркала официального wintun.dll (сборка 0.14.1): wintun.net иногда не
#: отдаётся целиком, а GitHub отдаёт тот же подписанный файл.
WINTUN_MIRRORS = (
    ("https://raw.githubusercontent.com/appium/appium-ios-tuntap/master/"
     "vendor/wintun/bin/amd64/wintun.dll"),
)
WINTUN_MIN_SIZE = 300_000
TUN2SOCKS_FILES = ("tun2socks.exe", "wintun.dll")

CACHE_NAME = "components.json"
#: Теги меняются не чаще раза в пару месяцев: 6 часов кэша хватает, чтобы не
#: дёргать GitHub на каждый показ окна и при этом не врать сутками.
CACHE_TTL = 6 * 3600
#: Общий дедлайн запроса к GitHub на компонент (включая разрешение имени).
CHECK_TIMEOUT = 20.0
#: Кэш версии, которую отдаёт сам бинарник (``--version`` запускает процесс).
VERSION_TTL = 600
ZAPRET_UPDATE_MESSAGE = "Обновляется кнопкой «Обновить zapret»"

#: Порядок карточек в интерфейсе.
COMPONENT_IDS = ("zapret", "xray", "tgws", "tun2socks", "refilter")
TITLES = {
    "zapret": "zapret",
    "xray": "Xray-core",
    "tgws": "tg-ws-proxy",
    "tun2socks": "tun2socks",
    "refilter": "Список Re:filter",
}
#: Компоненты, у которых есть релиз на GitHub с тегом.
REPOS = {
    "zapret": ZAPRET_REPO,
    "xray": XRAY_REPO,
    "tgws": TGWS_REPO,
    "tun2socks": TUN2SOCKS_REPO,
}

XRAY_VERSION_RE = re.compile(r"Xray\s+v?(\d+(?:\.\d+)+)", re.IGNORECASE)
_VERSION_CACHE: dict[str, tuple[float, str]] = {}


# ---- конфиг и пути ---------------------------------------------------------


def _cfg_value(cfg, name: str, default=None):
    """Значение из :class:`zapret_py.config.Config`, dict или пустого конфига."""
    if cfg is None:
        return default
    if isinstance(cfg, dict):
        return cfg.get(name, default)
    return getattr(cfg, name, default)


def _as_path(value) -> Path | None:
    raw = str(value or "").strip()
    return Path(raw) if raw else None


def zapret_dir(root, cfg=None) -> Path:
    """Папка zapret: из конфига, иначе ``root/zapret``."""
    configured = _as_path(_cfg_value(cfg, "zapret_dir", ""))
    return configured if configured is not None else Path(root) / "zapret"


def xray_dir(root) -> Path:
    return Path(root) / "xray"


def xray_exe(root, cfg=None) -> Path:
    """xray.exe: из ``cfg.xray_exe``, иначе ``root/xray/xray.exe``."""
    configured = _as_path(_cfg_value(cfg, "xray_exe", ""))
    return configured if configured is not None else xray_dir(root) / "xray.exe"


def tgws_dir(root) -> Path:
    return Path(root) / "tgws"


def tgws_exe(root, cfg=None) -> Path:
    """tg-ws-proxy: из ``cfg.tg_exe``, иначе ``root/tgws/TgWsProxy_windows.exe``."""
    configured = _as_path(_cfg_value(cfg, "tg_exe", ""))
    return configured if configured is not None else tgws_dir(root) / TGWS_ASSET


def tun_dir(root) -> Path:
    return Path(root) / "tun"


# ---- версии ----------------------------------------------------------------


def same_tag(left, right) -> bool:
    """Грубое сравнение версий: теги совпали без ``v`` и регистра."""
    first = str(left or "").strip().lower().removeprefix("v")
    second = str(right or "").strip().lower().removeprefix("v")
    return bool(first) and bool(second) and first == second


def _mtime_text(target: Path) -> str:
    try:
        return time.strftime("%Y-%m-%d", time.localtime(target.stat().st_mtime))
    except OSError:
        return ""


def _run_version(exe: Path, args: tuple[str, ...] = ("-version",),
                 timeout: float = 5.0) -> str:
    """Первая непустая строка вывода бинарника (без окон консоли)."""
    try:
        completed = run_hidden([str(exe), *args], timeout=timeout)
    except Exception:  # noqa: BLE001 - версия не критична для статуса
        return ""
    raw = b"".join(part for part in (completed.stdout, completed.stderr) if part)
    text = raw.decode("utf-8", "replace")
    for line in text.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return ""


def _cached_version(key: str, produce) -> str:
    """Версия бинарника с кэшем :data:`VERSION_TTL`."""
    now = time.monotonic()
    cached = _VERSION_CACHE.get(key)
    if cached and now - cached[0] < VERSION_TTL:
        return cached[1]
    try:
        value = str(produce() or "")
    except Exception:  # noqa: BLE001 - сломанный бинарник не роняет статус
        value = ""
    _VERSION_CACHE[key] = (now, value)
    return value


def _file_stamp(target: Path) -> int:
    try:
        return target.stat().st_mtime_ns
    except OSError:
        return 0


def _xray_version(exe: Path) -> str:
    """Версия из первой строки ``xray.exe -version`` (``Xray 1.2.3``)."""
    if not exe.is_file():
        return ""

    def produce() -> str:
        line = _run_version(exe, ("-version",))
        match = XRAY_VERSION_RE.search(line)
        return match.group(1) if match else ""

    return _cached_version(f"xray|{exe}|{_file_stamp(exe)}", produce)


def _tun2socks_version(exe: Path) -> str:
    """Версия из первой строки ``tun2socks --version``, иначе дата файла."""
    if not exe.is_file():
        return ""

    def produce() -> str:
        return _run_version(exe, ("--version",)) or _mtime_text(exe)

    return _cached_version(f"tun2socks|{exe}|{_file_stamp(exe)}", produce)


# ---- кэш последних тегов ---------------------------------------------------


def cache_path(root) -> Path:
    return Path(root) / CACHE_NAME


def _read_cache(root) -> dict:
    try:
        data = json.loads(cache_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_cache(root, data: dict) -> None:
    try:
        target = cache_path(root)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(temporary, target)
    except OSError:
        pass


def _cache_latest(root) -> dict:
    latest = _read_cache(root).get("latest")
    if not isinstance(latest, dict):
        return {}
    return {str(key): str(value or "") for key, value in latest.items()}


def _remember_latest(root, component_id: str, tag: str) -> None:
    """Запомнить установленный тег и последний известный тег компонента."""
    tag = str(tag or "").strip()
    if not tag:
        return
    cache = _read_cache(root)
    latest = cache.get("latest")
    latest = dict(latest) if isinstance(latest, dict) else {}
    latest[component_id] = tag
    cache["latest"] = latest
    installed = cache.get("installed")
    installed = dict(installed) if isinstance(installed, dict) else {}
    installed[component_id] = tag
    cache["installed"] = installed
    cache.setdefault("checked", 0.0)
    _write_cache(root, cache)


def _installed_versions(root) -> dict:
    """Теги, которые приложение само установило (components.json → installed)."""
    installed = _read_cache(root).get("installed")
    if not isinstance(installed, dict):
        return {}
    return {str(key): str(value or "") for key, value in installed.items()}


# ---- GitHub ----------------------------------------------------------------


def _api(url: str, timeout: float = 25.0) -> dict:
    """GET JSON с GitHub: без Accept и User-Agent API отвечает 403."""
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8", "replace"))
    return data if isinstance(data, dict) else {}


def _api_with_deadline(url: str, timeout: float = CHECK_TIMEOUT) -> dict:
    """GET JSON с общим дедлайном, включая разрешение имени.

    ``urlopen(timeout=...)`` ограничивает только сокетные операции: зависший
    DNS (``getaddrinfo``) этим таймаутом не прерывается. Поэтому запрос идёт
    в отдельном потоке, а ждём его не дольше ``timeout`` — иначе обращение к
    GitHub вешает вызывающего на минуты.
    """
    result: dict = {}
    done = threading.Event()

    def worker() -> None:
        try:
            result["value"] = _api(url, timeout=max(1.0, float(timeout)))
        except Exception as exc:  # noqa: BLE001 - причину отдаём вызывающему
            result["error"] = exc
        finally:
            done.set()

    threading.Thread(target=worker, daemon=True, name="zapret-py-github").start()
    if not done.wait(max(0.1, float(timeout))):
        raise TimeoutError(f"GitHub не ответил за {timeout:g} с")
    if "error" in result:
        raise result["error"]
    return result.get("value") or {}


def _latest_tag(repo: str, timeout: float = CHECK_TIMEOUT) -> str:
    release = _api_with_deadline(GITHUB_API.format(repo=repo), timeout)
    tag = str(release.get("tag_name") or "").strip()
    if not tag:
        raise LookupError(f"GitHub не отдал тег для {repo}")
    return tag


def _latest_asset(repo: str, *, exact: str = "", contains: str = "",
                  suffix: str = "", timeout: float = CHECK_TIMEOUT) -> dict:
    """Найти файл в последнем релизе: точное имя, подстрока или расширение."""
    release = _api_with_deadline(GITHUB_API.format(repo=repo), timeout)
    assets = release.get("assets") or []
    chosen = None
    if exact:
        chosen = next(
            (item for item in assets
             if str(item.get("name") or "").lower() == exact.lower()),
            None,
        )
    if chosen is None and contains:
        chosen = next(
            (item for item in assets
             if contains.lower() in str(item.get("name") or "").lower()),
            None,
        )
    if chosen is None and suffix:
        chosen = next(
            (item for item in assets
             if str(item.get("name") or "").lower().endswith(suffix.lower())),
            None,
        )
    if chosen is None:
        raise LookupError(f"в релизе {repo} не найден подходящий файл")
    return {
        "name": str(chosen.get("name") or ""),
        "url": str(chosen.get("browser_download_url") or ""),
        "tag": str(release.get("tag_name") or ""),
        "size": int(chosen.get("size") or 0),
    }


# ---- загрузка и распаковка -------------------------------------------------


def _download(url: str, target: Path, progress=None) -> Path:
    """Скачать файл, сообщая о ходе через ``progress(percent, mb_done, mb_total)``.

    Пишет рядом ``<target>.part`` и подменяет цель только после успешной
    загрузки: оборванный файл не должен выглядеть установленным.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            with open(part, "wb") as handle:
                while True:
                    chunk = response.read(262144)
                    if not chunk:
                        break
                    handle.write(chunk)
                    done += len(chunk)
                    if progress is not None and total:
                        # Чужой колбэк не должен ломать загрузку.
                        with contextlib.suppress(Exception):
                            progress(int(done * 100 / total),
                                     done // 1048576, total // 1048576)
            if total and done != total:
                raise OSError(f"загрузка оборвана: получено {done} из {total} байт")
        os.replace(part, target)
    except Exception:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return target


def _zip_member(archive: zipfile.ZipFile, name: str) -> bytes:
    """Содержимое файла из архива по имени без учёта пути и регистра."""
    wanted = name.lower()
    for member in archive.namelist():
        base = member.replace("\\", "/").rsplit("/", 1)[-1].lower()
        if base == wanted:
            return archive.read(member)
    return b""


def _zip_executable(archive: zipfile.ZipFile, prefix: str) -> bytes:
    """Exe из Go-сборки: в архиве он лежит как ``tun2socks-windows-amd64.exe``.

    Сборка tun2socks (Makefile: ``zip ... tun2socks-windows-amd64.exe``)
    кладёт файл с суффиксом платформы, поэтому ищем по префиксу, а ставим
    уже как ``tun2socks.exe``.
    """
    wanted = prefix.lower()
    for member in archive.namelist():
        base = member.replace("\\", "/").rsplit("/", 1)[-1].lower()
        if base.startswith(wanted) and base.endswith(".exe"):
            return archive.read(member)
    return b""


def _write_bytes(target: Path, data: bytes) -> Path:
    """Записать файл через ``.part``: половина бинарника не станет рабочей."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    try:
        part.write_bytes(data)
        os.replace(part, target)
    except OSError:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return target


def _write_bundle(directory: Path, payloads: dict[str, bytes], names) -> None:
    """Заменить несколько файлов как один: при сбое вернуть уже заменённые."""
    targets = {name: directory / name for name in names}
    backups: dict[str, bytes | None] = {}
    for name, target in targets.items():
        backups[name] = target.read_bytes() if target.is_file() else None
    written: list[str] = []
    try:
        for name in names:
            _write_bytes(targets[name], payloads[name])
            written.append(name)
    except Exception:
        for name in reversed(written):
            previous = backups[name]
            try:
                if previous is None:
                    targets[name].unlink(missing_ok=True)
                else:
                    _write_bytes(targets[name], previous)
            except OSError:
                pass
        raise


# ---- статус ----------------------------------------------------------------


def _item(component_id: str, *, installed: bool, version="", latest="",
          note="") -> dict:
    latest_text = str(latest or "")
    version_text = str(version or "")
    update = False
    if latest_text:
        if not installed:
            update = True
        elif version_text and version_text != "установлен":
            update = not same_tag(version_text, latest_text)
        # Версия установленного компонента неизвестна — не выдумываем
        # «доступно обновление»: сравнивать нечего.
    return {
        "id": component_id,
        "title": TITLES[component_id],
        "installed": bool(installed),
        "version": version_text,
        "latest": latest_text,
        "update_available": update,
        "note": str(note or ""),
    }


def _status_one(root: Path, cfg, component_id: str, latest: str) -> dict:
    if component_id == "zapret":
        directory = zapret_dir(root, cfg)
        installed = (directory / "winws2.exe").is_file()
        bats = len(list(directory.glob("*.bat"))) if directory.is_dir() else 0
        version = str(_cfg_value(cfg, "zapret_version", "") or "")
        if installed and not version:
            try:
                from . import zapret_tools

                version = zapret_tools.installed_version(str(directory))
            except Exception:  # noqa: BLE001 - версия не критична для статуса
                version = ""
        if installed and not version:
            version = _installed_versions(root).get(component_id, "")
        note = f"стратегий .bat: {bats}" if installed else "winws2.exe не найден"
        return _item(component_id, installed=installed, version=version,
                     latest=latest, note=note)

    if component_id == "xray":
        exe = xray_exe(root, cfg)
        installed = exe.is_file()
        version = _xray_version(exe) if installed else ""
        note = "" if version or not installed else "версия не определена"
        return _item(component_id, installed=installed, version=version,
                     latest=latest, note=note)

    if component_id == "tgws":
        exe = tgws_exe(root, cfg)
        installed = exe.is_file()
        version = str(_cfg_value(cfg, "tg_version", "") or "")
        if installed and not version:
            version = _installed_versions(root).get(component_id, "")
        if installed and not version:
            version = "установлен"
        note = exe.name if installed else "не установлен"
        return _item(component_id, installed=installed, version=version,
                     latest=latest, note=note)

    if component_id == "tun2socks":
        directory = tun_dir(root)
        exe = directory / "tun2socks.exe"
        installed = exe.is_file()
        version = _tun2socks_version(exe) if installed else ""
        if not installed:
            note = "не установлен"
        elif not (directory / "wintun.dll").is_file():
            note = "нет wintun.dll"
        else:
            note = ""
        return _item(component_id, installed=installed, version=version,
                     latest=latest, note=note)

    data = refilter.info(root, cfg)
    note = (f"доменов: {data['count']}" if data["installed"]
            else "список не скачан")
    return _item(component_id, installed=bool(data["installed"]),
                 version=str(data.get("version") or ""), latest=latest,
                 note=note)


def status(root, cfg=None) -> list[dict]:
    """Снимок компонентов без сети: ``latest`` — только из кэша.

    ``cfg`` — :class:`zapret_py.config.Config` (или dict/None): из него
    берутся пути, ``zapret_version``/``tg_version``. Без конфига остаются
    только пути от ``root``.
    """
    root = Path(root)
    latest = _cache_latest(root)
    items: list[dict] = []
    for component_id in COMPONENT_IDS:
        try:
            items.append(
                _status_one(root, cfg, component_id, latest.get(component_id, ""))
            )
        except Exception as exc:  # noqa: BLE001 - одна карточка не роняет список
            items.append(_item(component_id, installed=False,
                               note=f"ошибка проверки: {type(exc).__name__}"))
    return items


# ---- проверка обновлений ---------------------------------------------------


def check_updates(root, cfg=None, force: bool = False) -> dict:
    """Свежие теги релизов GitHub: ``{ok, checked, latest, errors, cached}``.

    Кэш — :data:`CACHE_TTL`; ошибки по компоненту попадают в ``errors`` и не
    бросаются наружу. Прежний тег из кэша при сетевой ошибке сохраняется.
    """
    root = Path(root)
    cache = _read_cache(root)
    latest = _cache_latest(root)
    try:
        checked = float(cache.get("checked") or 0)
    except (TypeError, ValueError):
        checked = 0.0
    now = time.time()
    if not force and 0 <= now - checked < CACHE_TTL:
        return {"ok": True, "checked": checked, "latest": latest,
                "errors": {}, "cached": True}
    errors: dict[str, str] = {}
    for component_id, repo in REPOS.items():
        try:
            latest[component_id] = _latest_tag(repo)
        except Exception as exc:  # noqa: BLE001 - сеть: ошибка в отчёт
            errors[component_id] = f"{type(exc).__name__}: {exc}"[:300]
    cache = dict(cache)
    cache.update({"checked": now, "latest": latest})
    _write_cache(root, cache)
    return {"ok": not errors, "checked": now, "latest": latest,
            "errors": errors, "cached": False}


# ---- установка -------------------------------------------------------------


def install(root, cfg=None, component_id: str = "", progress=None) -> dict:
    """Поставить или обновить компонент: ``{ok, message, path}`` + детали.

    Запуском и обновлением самого zapret управляет приложение, поэтому здесь
    только действие ``zapret_update``; список Re:filter обновляет
    :func:`zapret_py.refilter.update` (действие ``refilter_update``).
    """
    root = Path(root)
    cid = str(component_id or "").strip().lower()
    try:
        if cid == "zapret":
            return {
                "ok": False,
                "message": ZAPRET_UPDATE_MESSAGE,
                "path": str(zapret_dir(root, cfg)),
                "action": "zapret_update",
            }
        if cid == "refilter":
            return {
                "ok": True,
                "message": "Список обновляется отдельной командой",
                "path": str(refilter.path(root)),
                "action": "refilter_update",
            }
        if cid == "xray":
            return _install_xray(root, progress)
        if cid == "tgws":
            return _install_tgws(root, progress)
        if cid == "tun2socks":
            return _install_tun2socks(root, progress)
        return {"ok": False, "message": f"неизвестный компонент: {component_id}",
                "path": ""}
    except Exception as exc:  # noqa: BLE001 - наружу только dict
        return {"ok": False, "message": f"{type(exc).__name__}: {exc}", "path": ""}


def _install_xray(root: Path, progress=None) -> dict:
    asset = _latest_asset(XRAY_REPO, contains=XRAY_ASSET_MARK, suffix=".zip")
    target = xray_dir(root) / "xray.exe"
    archive_path = xray_dir(root) / "xray-windows.zip"
    try:
        _download(asset["url"], archive_path, progress)
        with zipfile.ZipFile(archive_path) as archive:
            payload = _zip_member(archive, "xray.exe")
        if not payload:
            raise ValueError("в архиве Xray нет xray.exe")
        _write_bytes(target, payload)
    finally:
        try:
            archive_path.unlink(missing_ok=True)
        except OSError:
            pass
    _remember_latest(root, "xray", asset["tag"])
    return {"ok": True, "message": f"Xray-core {asset['tag']} установлен",
            "path": str(target), "version": asset["tag"]}


def _install_tgws(root: Path, progress=None) -> dict:
    asset = _latest_asset(TGWS_REPO, exact=TGWS_ASSET)
    target = tgws_dir(root) / TGWS_ASSET
    _download(asset["url"], target, progress)
    size = target.stat().st_size if target.is_file() else 0
    if size <= 0:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        raise ValueError("файл tg-ws-proxy не скачался")
    _remember_latest(root, "tgws", asset["tag"])
    return {"ok": True, "message": f"tg-ws-proxy {asset['tag']} установлен",
            "path": str(target), "version": asset["tag"]}


def _wintun_from_zip(payload: bytes) -> bytes:
    """wintun.dll для amd64 из официального архива; пусто, если его нет."""
    if not payload:
        return b""
    import io

    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            for member in archive.namelist():
                if member.replace("\\", "/").lower().endswith("amd64/wintun.dll"):
                    return archive.read(member)
    except (zipfile.BadZipFile, OSError):
        return b""
    return b""


def _download_wintun(directory: Path) -> bytes:
    """wintun.dll 0.14.1: сначала wintun.net, затем зеркало на GitHub.

    Файл проверяется по размеру и сигнатуре PE: обрезанная закачка не должна
    выглядеть установленным драйвером.
    """
    directory.mkdir(parents=True, exist_ok=True)
    try:
        request = urllib.request.Request(WINTUN_URL, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=45) as response:
            payload = response.read()
        data = _wintun_from_zip(payload)
        if len(data) >= WINTUN_MIN_SIZE and data[:2] == b"MZ":
            return data
    except Exception:  # noqa: BLE001 - сайт wintun.net бывает недоступен
        data = b""
    for url in WINTUN_MIRRORS:
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=45) as response:
                data = response.read()
            if len(data) >= WINTUN_MIN_SIZE and data[:2] == b"MZ":
                return data
        except Exception:  # noqa: BLE001 - пробуем следующее зеркало
            data = b""
    return b""


def _install_tun2socks(root: Path, progress=None) -> dict:
    asset = _latest_asset(TUN2SOCKS_REPO, exact=TUN2SOCKS_ASSET,
                          contains="windows-amd64", suffix=".zip")
    directory = tun_dir(root)
    archive_path = directory / "tun2socks.zip"
    payloads: dict[str, bytes] = {}
    try:
        _download(asset["url"], archive_path, progress)
        with zipfile.ZipFile(archive_path) as archive:
            payloads = {
                "tun2socks.exe": _zip_executable(archive, "tun2socks"),
                "wintun.dll": _zip_member(archive, "wintun.dll"),
            }
    finally:
        try:
            archive_path.unlink(missing_ok=True)
        except OSError:
            pass
    name = str(asset.get("name") or TUN2SOCKS_ASSET)
    if not payloads.get("tun2socks.exe"):
        raise ValueError(f"в архиве {name} нет исполняемого файла tun2socks-*.exe")
    if not payloads.get("wintun.dll"):
        # Официальная сборка намеренно не содержит WinTun: качаем отдельно.
        payloads["wintun.dll"] = _download_wintun(directory)
        if not payloads["wintun.dll"]:
            raise ValueError(
                f"в архиве {name} нет wintun.dll, а скачать WinTun не удалось. "
                f"Скачайте wintun.dll (wintun.net) и положите в {directory}"
            )
    _write_bundle(directory, payloads, TUN2SOCKS_FILES)
    _remember_latest(root, "tun2socks", asset["tag"])
    return {"ok": True, "message": f"tun2socks {asset['tag']} установлен",
            "path": str(directory / "tun2socks.exe"), "version": asset["tag"]}
