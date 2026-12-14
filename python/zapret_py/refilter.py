"""Список заблокированных доменов Re:filter для ядра Xray.

Файл ``<корень данных>/xray/geosite-refilter.dat`` собран проектом
Re-filter-lists (MIT): категория ``REFILTER`` с очищенным списком
заблокированных в РФ доменов. Подключается правилом
``ext:geosite-refilter.dat:REFILTER`` — домены идут через VPN, а
пользовательские маршруты, аудит и YouTube/Discord остаются выше списка.

Одного размера и сигнатуры мало: обрезанный GeoSiteList роняет Xray. Поэтому
файл проверяется минимальным разбором protobuf (категория + число доменов),
а свежескачанный — ещё и ``xray.exe -test`` на временном конфиге.

Сеть используется только в :func:`update`; :func:`ensure` работает офлайн,
кроме явного автоскачивания при отсутствии файла (не чаще раза в час).
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from .winproc import run_hidden

FILE_NAME = "geosite-refilter.dat"
CATEGORY = "REFILTER"
SOURCE_REPO = "1andrevich/Re-filter-lists"
SOURCE_URL = (
    "https://github.com/1andrevich/Re-filter-lists/releases/latest/download/geosite.dat"
)
USER_AGENT = "ZapretPy/4.4"
XRAY_EXE = "xray.exe"
STATE_NAME = "blocked-list.json"

#: Запасное значение для интерфейса, если файл ещё не разобран.
DOMAIN_COUNT = 81061
#: Минимальные требования к файлу (у настоящего списка ~1,7 МБ и ~81 тыс. доменов).
MIN_SIZE = 1_000_000
MIN_COUNT = 50_000
#: Повторная попытка автоскачивания — не чаще раза в час.
DOWNLOAD_INTERVAL = 3600
#: Сколько ждать ``xray -test``.
TEST_TIMEOUT = 60

_VALID_CACHE: dict[str, tuple[int, int, bool]] = {}


# ---- protobuf GeoSiteList -------------------------------------------------


def _read_varint(data: bytes, pos: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        if pos >= len(data):
            raise ValueError("varint за пределами файла")
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7
        if shift > 63:
            raise ValueError("слишком длинный varint")


def _take(data: bytes, pos: int) -> tuple[bytes, int]:
    """Length-delimited поле: содержимое и новая позиция."""
    length, pos = _read_varint(data, pos)
    end = pos + length
    if end > len(data):
        raise ValueError("длина поля выходит за файл")
    return data[pos:end], end


def _skip_field(data: bytes, pos: int, wire: int) -> int:
    if wire == 0:
        _value, pos = _read_varint(data, pos)
        return pos
    if wire == 1:
        return pos + 8
    if wire == 2:
        _blob, pos = _take(data, pos)
        return pos
    if wire == 5:
        return pos + 4
    raise ValueError(f"неизвестный wire-тип {wire}")


def _parse_site(blob: bytes) -> tuple[str, int]:
    """Одна запись GeoSite: код категории и число доменов."""
    pos = 0
    country = ""
    domains = 0
    size = len(blob)
    while pos < size:
        key, pos = _read_varint(blob, pos)
        field, wire = key >> 3, key & 7
        if field == 0:
            raise ValueError("нулевое поле")
        if field == 1 and wire == 2:
            raw, pos = _take(blob, pos)
            country = raw.decode("utf-8", "replace")
        elif field == 2 and wire == 2:
            _raw, pos = _take(blob, pos)
            domains += 1
        else:
            pos = _skip_field(blob, pos, wire)
            if pos > size:
                raise ValueError("поле выходит за запись")
    return country, domains


def parse_bytes(data: bytes) -> dict:
    """Минимальный разбор GeoSiteList из памяти: ``{ok, count, category}``.

    Считаются только домены категории :data:`CATEGORY`. Никогда не бросает
    наружу: при любой ошибке возвращает ``ok=False``.
    """
    try:
        pos = 0
        total = 0
        category = ""
        size = len(data)
        while pos < size:
            key, pos = _read_varint(data, pos)
            field, wire = key >> 3, key & 7
            if field == 0:
                raise ValueError("нулевое поле")
            if field == 1 and wire == 2:
                blob, pos = _take(data, pos)
                country, domains = _parse_site(blob)
                if country == CATEGORY:
                    category = country
                    total += domains
            else:
                pos = _skip_field(data, pos, wire)
                if pos > size:
                    raise ValueError("поле выходит за файл")
        return {"ok": True, "count": total, "category": category}
    except Exception:  # noqa: BLE001 - битый файл не должен ронять вызывающего
        return {"ok": False, "count": 0, "category": ""}


def _parse(target: Path) -> dict:
    try:
        data = target.read_bytes()
    except OSError:
        return {"ok": False, "count": 0, "category": ""}
    return parse_bytes(data)


# ---- пути и состояние -----------------------------------------------------


def bin_dir(root) -> Path:
    """Папка ядра: там же лежит скачанный список."""
    return Path(root) / "xray"


def path(root) -> Path:
    """Полный путь к файлу списка."""
    return bin_dir(root) / FILE_NAME


def state_path(root) -> Path:
    """Состояние списка (рядом с остальными JSON приложения)."""
    return Path(root) / STATE_NAME


def _read_state(root) -> dict:
    try:
        data = json.loads(state_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _atomic_write_json(target: Path, data: dict) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, target)


def _write_state(root, patch: dict) -> dict:
    state = _read_state(root)
    state.update(patch)
    try:
        _atomic_write_json(state_path(root), state)
    except OSError:
        pass
    return state


def _valid(target: Path) -> bool:
    """Файл — целый GeoSiteList с категорией REFILTER и достаточным числом."""
    try:
        stat = target.stat()
    except OSError:
        return False
    if not target.is_file() or stat.st_size <= MIN_SIZE:
        return False
    cached = _VALID_CACHE.get(str(target))
    if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
        return cached[2]
    parsed = _parse(target)
    good = bool(
        parsed["ok"] and parsed["category"] == CATEGORY and parsed["count"] > MIN_COUNT
    )
    _VALID_CACHE[str(target)] = (stat.st_mtime_ns, stat.st_size, good)
    return good


# ---- сеть -----------------------------------------------------------------


def _urlopen(url: str, timeout: float = 60.0):
    """Открыть URL с нашим User-Agent (отдельная функция — её подменяют тесты)."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(request, timeout=timeout)


def _download(url: str, target: Path, progress=None) -> None:
    """Скачать файл в ``target``; ``progress(percent, mb_done, mb_total)``."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with _urlopen(url) as response:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        with open(target, "wb") as handle:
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


def _auto_allowed(root) -> bool:
    state = _read_state(root)
    try:
        last = float(state.get("last_attempt") or 0)
    except (TypeError, ValueError):
        last = 0.0
    return time.time() - last >= DOWNLOAD_INTERVAL


def due_for_update(root, interval_hours: float = 24.0) -> bool:
    """Пора ли обновлять список по расписанию (последняя попытка старше N часов)."""
    state = _read_state(root)
    try:
        last = float(state.get("last_attempt") or 0)
        interval = max(1.0, float(interval_hours or 24.0)) * 3600.0
    except (TypeError, ValueError):
        last, interval = 0.0, 24 * 3600.0
    return time.time() - last >= interval


# ---- установка и обновление ----------------------------------------------


def ensure(root, auto_download: bool = True) -> Path | None:
    """Гарантирует рабочий файл рядом с ядром.

    Валидный файл не перезаписывается. Если его нет и разрешено
    автоскачивание, пробуем :func:`update` (не чаще раза в час) и
    возвращаем ``None``, если валидного файла так и нет.
    """
    target = path(root)
    if _valid(target):
        return target
    if not auto_download or not _auto_allowed(root):
        return None
    update(root)
    return target if _valid(target) else None


def _xray_test(root, data_path: Path) -> tuple[bool, str]:
    """Проверить файл через ``xray.exe -test`` на временном конфиге.

    Возвращает ``(ok, message)``. Если ядро недоступно — доверяем разбору
    (``ok=True`` с предупреждением).
    """
    exe = bin_dir(root) / XRAY_EXE
    if not exe.is_file():
        return True, "xray.exe не найден — проверен только разбор файла"
    try:
        with tempfile.TemporaryDirectory(prefix="zapret-py-refilter-") as tmp:
            folder = Path(tmp)
            shutil.copyfile(data_path, folder / FILE_NAME)
            config_data = {
                "log": {"loglevel": "warning"},
                "inbounds": [{
                    "tag": "test",
                    "listen": "127.0.0.1",
                    "port": 18099,
                    "protocol": "socks",
                    "settings": {"auth": "noauth", "udp": False},
                }],
                "outbounds": [{"tag": "direct", "protocol": "freedom"}],
                "routing": {"rules": [{
                    "type": "field",
                    "outboundTag": "direct",
                    "domain": [route_rule(root)],
                }]},
            }
            config_path = folder / "config.json"
            config_path.write_text(
                json.dumps(config_data, ensure_ascii=False), encoding="utf-8"
            )
            env = dict(os.environ, XRAY_LOCATION_ASSET=str(folder))
            completed = run_hidden(
                [str(exe), "-test", "-c", str(config_path)],
                timeout=TEST_TIMEOUT,
                cwd=str(exe.parent),
                env=env,
            )
            output = (completed.stdout or b"") + (completed.stderr or b"")
            text = output.decode("utf-8", "replace")
            if completed.returncode == 0:
                return True, ""
            return False, text[-600:].strip() or f"код {completed.returncode}"
    except subprocess.TimeoutExpired:
        return False, f"xray -test не завершился за {TEST_TIMEOUT} с"
    except OSError as exc:
        return True, f"xray -test не запустился: {type(exc).__name__}"


def update(root, progress=None) -> dict:
    """Скачать свежий список, проверить и атомарно заменить файл.

    ``progress(percent, mb_done, mb_total)`` вызывается по мере загрузки.
    При ошибке временный файл удаляется, старый список не трогается, а время
    попытки пишется в состояние — чтобы не долбить сеть каждый старт.
    """
    root = Path(root)
    target = path(root)
    part = target.with_name(target.name + ".part")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        _download(SOURCE_URL, part, progress)
        if not _valid(part):
            raise ValueError("файл не прошёл разбор GeoSiteList/REFILTER")
        tested, message = _xray_test(root, part)
        if not tested:
            raise RuntimeError("xray -test: " + (message or "ошибка"))
        parsed = _parse(part)
        os.replace(part, target)
        at = time.time()
        size = target.stat().st_size
        state = _write_state(root, {
            "at": at,
            "size": size,
            "count": int(parsed.get("count") or 0),
            "source": SOURCE_REPO,
            "category": CATEGORY,
            "version": time.strftime("%d%m%Y", time.localtime(at)),
            "error": "",
            "last_attempt": at,
        })
        stat = target.stat()
        _VALID_CACHE[str(target)] = (stat.st_mtime_ns, stat.st_size, True)
        result = {
            "ok": True,
            "path": str(target),
            "size": size,
            "count": int(state.get("count") or 0),
            "updated": at,
            "version": str(state.get("version") or ""),
        }
        if message:
            result["warning"] = message
        return result
    except Exception as exc:  # noqa: BLE001 - наружу отдаём только dict
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        _write_state(root, {
            "last_attempt": time.time(),
            "error": f"{type(exc).__name__}: {exc}"[:300],
        })
        return {"ok": False, "path": str(target), "error": f"{type(exc).__name__}: {exc}"}


def info(root, cfg=None) -> dict:
    """Состояние списка: включён ли, установлен ли, сколько доменов и когда."""
    root = Path(root)
    target = path(root)
    state = _read_state(root)
    installed = _valid(target)
    count = 0
    try:
        count = int(state.get("count") or 0)
    except (TypeError, ValueError):
        count = 0
    category = str(state.get("category") or CATEGORY)
    if installed:
        parsed = _parse(target)
        if parsed["ok"]:
            count = int(parsed["count"] or 0)
            category = str(parsed["category"] or category)
    if not count:
        count = DOMAIN_COUNT
    size = 0
    updated = 0.0
    if installed:
        try:
            stat = target.stat()
            size = stat.st_size
            updated = stat.st_mtime
        except OSError:
            installed = False
    try:
        state_at = float(state.get("at") or 0)
    except (TypeError, ValueError):
        state_at = 0.0
    if state_at:
        updated = state_at
    return {
        "installed": installed,
        "count": int(count),
        "size": int(size),
        "updated": float(updated),
        "version": str(state.get("version") or ""),
        "source": SOURCE_REPO,
        "category": category,
        "enabled": _enabled(cfg),
    }


def _enabled(cfg) -> bool:
    """Значение ``blocked_list_enabled``; без конфига список считается включённым."""
    if cfg is None:
        return True
    if isinstance(cfg, dict):
        return bool(cfg.get("blocked_list_enabled", True))
    return bool(getattr(cfg, "blocked_list_enabled", True))


def route_rule(root=None) -> str:
    """Правило Xray для файла; ``root`` оставлен для единообразия вызовов."""
    return f"ext:{FILE_NAME}:{CATEGORY}"
