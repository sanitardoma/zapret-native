"""Скорости по путям: VPN (Xray), обход DPI (winws) и «напрямую».

Три пути отличаются честностью источника:

* **VPN** — накопительные ``downlink``/``uplink`` из StatsService Xray
  (``xray api statsquery``). На Windows ``GetProcessIoCounters`` не видит байты
  сокетов, поэтому I/O-счётчик процесса Xray для VPN бесполезен — единственный
  достоверный источник это сам Xray. Если статистики нет (не скачан
  ``xray.exe``, ядро не запущено, в конфиге нет api-инбаунда), скорость не
  выдаётся за ноль: ``available: False`` и причина по-русски.

* **Обход DPI** — I/O-счётчики процессов ``winws2.exe``/``winws.exe``
  (``GetProcessIoCounters``). На Windows сокеты в этот счётчик не попадают:
  пока он ни разу не вырос, ``measured: False``, а скорости — ``None``
  («не измеряется»), а не ложные «0 B/s». После роста счётчика — измеренные
  значения.

* **Напрямую** — оценка: байты сетевых интерфейсов минус VPN, не меньше нуля
  (``estimate: True``). Счётчики петель и NDIS-фильтров не суммируются: петля
  в интерфейсах не растёт, а фильтры (WFP/QoS) дублируют родительский адаптер.
  Оценка приблизительная: к прямому трафику примешиваются накладные расходы
  прокси (заголовки TLS/TCP), зато выдуманных байтов она не показывает.

``psutil`` в проекте нет, поэтому счётчики читаются через ``ctypes``
(kernel32/iphlpapi), а запуск и перечисление процессов — через
:mod:`zapret_py.winproc` (без окон консоли и без ``tasklist``).
"""
from __future__ import annotations

import ctypes
import os
import re
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

from . import winproc

#: Имена процессов обхода DPI (сравнение в нижнем регистре).
WINWS_NAMES = ("winws2.exe", "winws.exe")

#: Имя процесса ядра Xray.
XRAY_NAME = "xray.exe"

#: Порт StatsService Xray по умолчанию (api-инбаунд на localhost).
STATS_PORT = 10085

#: Сглаживание EMA: вес нового замера.
EMA_ALPHA = 0.4

#: Минимальный интервал между опросами: чаще снимок отдаёт последнее.
MIN_INTERVAL = 0.5

#: Сколько ждать ``xray api statsquery`` (локальный вызов, не сеть).
STATS_TIMEOUT = 10

#: Причины, по которым статистика VPN недоступна.
REASON_NO_EXE = "нет xray.exe"
REASON_NOT_RUNNING = "Xray не запущен"
REASON_NO_STATS = "нет StatsService"
REASON_NO_DATA = "нет данных"

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

#: Константы из netioapi.h: петля и туннели в «прямой» трафик не входят.
IF_TYPE_SOFTWARE_LOOPBACK = 24
IF_TYPE_TUNNEL = 131

#: ifdef.h: IF_MAX_STRING_SIZE и IF_MAX_PHYS_ADDRESS_LENGTH.
IF_MAX_STRING_SIZE = 256
IF_MAX_PHYS_ADDRESS_LENGTH = 32

#: Флаг FilterInterface в MIB_IF_ROW2.InterfaceAndOperStatusFlags: счётчики
#: такого интерфейса дублируют родительский адаптер (WFP, QoS, WiFi-фильтры).
FILTER_INTERFACE_FLAG = 0x02

#: Слова в Alias/Description, по которым узнаётся VPN-адаптер (TUN/TAP).
TUN_MARKERS = ("wintun", "tun2socks", "tap-windows", "tap adapter",
               "wireguard", "openvpn", "tailscale", "zerotier")

#: Строки «байты» в выводе ``netstat -e`` (ru/en): запасной источник.
NETSTAT_LABELS = frozenset({"bytes", "байт", "байты", "байтов"})
_NETSTAT_LINE = re.compile(r"^\s*(\S+)\s+(\d+)\s+(\d+)\s*$")
_STAT_ENTRY = re.compile(r'name\s*:\s*"([^"]+)"(.*?)(?=name\s*:\s*"|\Z)', re.DOTALL)
_STAT_VALUE = re.compile(r"value\s*:\s*(\d+)")


class IO_COUNTERS(ctypes.Structure):
    """IO_COUNTERS из winnt.h: шесть ULONGLONG, нужны два счётчика передачи."""

    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class MIB_IF_ROW2(ctypes.Structure):
    """MIB_IF_ROW2 из netioapi.h (Windows Vista+).

    Порядок полей — из mingw-w64 ``netioapi.h``: ``OutOctets`` идёт **после**
    ``InBroadcastOctets``, а не сразу за ``InOctets``. Сдвиг здесь на одно поле
    даёт правдоподобные, но чужие числа, поэтому порядок и полный размер
    структуры (1352 байта на x64) важны для шага по таблице.
    """

    _fields_ = [
        ("InterfaceLuid", ctypes.c_uint64),
        ("InterfaceIndex", ctypes.c_uint32),
        ("InterfaceGuid", ctypes.c_ubyte * 16),
        ("Alias", ctypes.c_wchar * (IF_MAX_STRING_SIZE + 1)),
        ("Description", ctypes.c_wchar * (IF_MAX_STRING_SIZE + 1)),
        ("PhysicalAddressLength", ctypes.c_uint32),
        ("PhysicalAddress", ctypes.c_ubyte * IF_MAX_PHYS_ADDRESS_LENGTH),
        ("PermanentPhysicalAddress", ctypes.c_ubyte * IF_MAX_PHYS_ADDRESS_LENGTH),
        ("Mtu", ctypes.c_uint32),
        ("Type", ctypes.c_uint32),
        ("TunnelType", ctypes.c_uint32),
        ("MediaType", ctypes.c_uint32),
        ("PhysicalMediumType", ctypes.c_uint32),
        ("AccessType", ctypes.c_uint32),
        ("DirectionType", ctypes.c_uint32),
        ("InterfaceAndOperStatusFlags", ctypes.c_ubyte),
        ("OperStatus", ctypes.c_uint32),
        ("AdminStatus", ctypes.c_uint32),
        ("MediaConnectState", ctypes.c_uint32),
        ("NetworkGuid", ctypes.c_ubyte * 16),
        ("ConnectionType", ctypes.c_uint32),
        ("TransmitLinkSpeed", ctypes.c_uint64),
        ("ReceiveLinkSpeed", ctypes.c_uint64),
        ("InOctets", ctypes.c_uint64),
        ("InUcastPkts", ctypes.c_uint64),
        ("InNUcastPkts", ctypes.c_uint64),
        ("InDiscards", ctypes.c_uint64),
        ("InErrors", ctypes.c_uint64),
        ("InUnknownProtos", ctypes.c_uint64),
        ("InUcastOctets", ctypes.c_uint64),
        ("InMulticastOctets", ctypes.c_uint64),
        ("InBroadcastOctets", ctypes.c_uint64),
        ("OutOctets", ctypes.c_uint64),
        ("OutUcastPkts", ctypes.c_uint64),
        ("OutNUcastPkts", ctypes.c_uint64),
        ("OutDiscards", ctypes.c_uint64),
        ("OutErrors", ctypes.c_uint64),
        ("OutUcastOctets", ctypes.c_uint64),
        ("OutMulticastOctets", ctypes.c_uint64),
        ("OutBroadcastOctets", ctypes.c_uint64),
        ("OutQLen", ctypes.c_uint64),
    ]


class _MIB_IF_TABLE2_HEADER(ctypes.Structure):
    """Начало MIB_IF_TABLE2: ULONG NumEntries + выровненный массив строк."""

    _fields_ = [("NumEntries", ctypes.c_uint32), ("Table", MIB_IF_ROW2 * 1)]


#: Смещение первой строки в таблице (8 байт на x64: NumEntries + выравнивание).
_ROW_OFFSET = _MIB_IF_TABLE2_HEADER.Table.offset

_iphlpapi = None
_kernel32 = None


def _iphlpapi_lib():
    """iphlpapi с сигнатурами GetIfTable2/FreeMibTable (один раз)."""
    global _iphlpapi
    if _iphlpapi is None:
        library = ctypes.WinDLL("iphlpapi")
        library.GetIfTable2.argtypes = [ctypes.POINTER(ctypes.POINTER(MIB_IF_ROW2))]
        library.GetIfTable2.restype = ctypes.c_uint32
        library.FreeMibTable.argtypes = [ctypes.c_void_p]
        library.FreeMibTable.restype = None
        _iphlpapi = library
    return _iphlpapi


def _kernel32_lib():
    """kernel32 с сигнатурами OpenProcess/GetProcessIoCounters/CloseHandle."""
    global _kernel32
    if _kernel32 is None:
        library = ctypes.WinDLL("kernel32", use_last_error=True)
        library.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL,
                                        wintypes.DWORD]
        library.OpenProcess.restype = wintypes.HANDLE
        library.GetProcessIoCounters.argtypes = [wintypes.HANDLE,
                                                 ctypes.POINTER(IO_COUNTERS)]
        library.GetProcessIoCounters.restype = wintypes.BOOL
        library.CloseHandle.argtypes = [wintypes.HANDLE]
        library.CloseHandle.restype = wintypes.BOOL
        _kernel32 = library
    return _kernel32


def _pair(in_value=0, out_value=0) -> dict:
    return {"in": in_value, "out": out_value}


def default_xray_exe() -> str:
    """Путь к ядру Xray по умолчанию: ``%LOCALAPPDATA%\\ZapretPy\\xray\\xray.exe``."""
    base = os.environ.get("LOCALAPPDATA") or ""
    if not base:
        return ""
    return str(Path(base) / "ZapretPy" / "xray" / "xray.exe")


def _process_io(pid: int) -> tuple[int, int] | None:
    """Накопительные байты I/O процесса (ReadTransfer/WriteTransfer) или None.

    ``GetProcessIoCounters`` на Windows не учитывает сокеты — для winws это
    ожидаемо, поэтому ноль сам по себе не означает «нет трафика».
    """
    if os.name != "nt" or not pid:
        return None
    kernel32 = _kernel32_lib()
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False,
                                  int(pid))
    if not handle:
        return None
    try:
        counters = IO_COUNTERS()
        if not kernel32.GetProcessIoCounters(handle, ctypes.byref(counters)):
            return None
        return int(counters.ReadTransferCount), int(counters.WriteTransferCount)
    finally:
        kernel32.CloseHandle(handle)


def _winws_io(found: dict, names) -> dict | None:
    """Суммарный I/O процессов обхода; None — ни одного живого процесса."""
    total_in = 0
    total_out = 0
    seen = False
    for name in names:
        for pid in found.get(name, []):
            counters = _process_io(pid)
            if counters is None:
                continue
            seen = True
            total_in += counters[0]
            total_out += counters[1]
    return _pair(total_in, total_out) if seen else None


def _skip_row(row) -> bool:
    """Пропускать ли строку таблицы интерфейсов (петля, туннель, фильтр)."""
    if int(row.Type) in (IF_TYPE_SOFTWARE_LOOPBACK, IF_TYPE_TUNNEL):
        return True
    if int(row.InterfaceAndOperStatusFlags) & FILTER_INTERFACE_FLAG:
        return True
    text = (str(row.Alias) + " " + str(row.Description)).lower()
    return any(marker in text for marker in TUN_MARKERS)


def _if_table_bytes() -> dict:
    """Суммарные байты интерфейсов через GetIfTable2 (без петли и фильтров)."""
    if os.name != "nt":
        return _pair(0, 0)
    iphlpapi = _iphlpapi_lib()
    table = ctypes.POINTER(MIB_IF_ROW2)()
    if iphlpapi.GetIfTable2(ctypes.byref(table)) != 0:
        raise OSError("GetIfTable2")
    try:
        base = ctypes.addressof(table.contents)
        count = int(ctypes.c_uint32.from_address(base).value)
        if count <= 0:
            return _pair(0, 0)
        rows = (MIB_IF_ROW2 * count).from_address(base + _ROW_OFFSET)
        total_in = 0
        total_out = 0
        for row in rows:
            if _skip_row(row):
                continue
            total_in += int(row.InOctets)
            total_out += int(row.OutOctets)
        return _pair(total_in, total_out)
    finally:
        iphlpapi.FreeMibTable(table)


def _decode(payload) -> str:
    """Текст из вывода дочернего процесса (консоль Windows бывает cp866)."""
    if isinstance(payload, bytes):
        for encoding in ("utf-8", "cp866"):
            try:
                return payload.decode(encoding)
            except UnicodeDecodeError:
                continue
        return payload.decode("utf-8", errors="replace")
    return str(payload or "")


def _netstat_bytes() -> dict:
    """Запасной источник байтов: ``netstat -e``, строка «Bytes»/«Байт»."""
    try:
        completed = winproc.run_hidden(["netstat", "-e"], timeout=10)
    except (OSError, subprocess.SubprocessError):
        return _pair(0, 0)
    for encoding in ("cp866", "utf-8"):
        try:
            text = (completed.stdout or b"").decode(encoding)
        except (AttributeError, UnicodeDecodeError):
            continue
        for line in text.splitlines():
            match = _NETSTAT_LINE.match(line)
            if match and match.group(1).lower() in NETSTAT_LABELS:
                return _pair(int(match.group(2)), int(match.group(3)))
    return _pair(0, 0)


#: Работает ли ctypes-путь: None — ещё не пробовали, False — только netstat.
_if_table_ok: bool | None = None


def _net_bytes() -> dict:
    """Байты всех интерфейсов: GetIfTable2, при отказе — ``netstat -e``."""
    global _if_table_ok
    if _if_table_ok is not False:
        try:
            total = _if_table_bytes()
        except Exception:  # noqa: BLE001 - счётчики не должны ронять снимок
            _if_table_ok = False
        else:
            _if_table_ok = True
            return total
    return _netstat_bytes()


def parse_stats(text) -> dict | None:
    """Разобрать protobuf-текст ``statsquery``: сумма downlink/uplink.

    Имена имеют вид ``inbound>>>socks>>>traffic>>>downlink``; суммируются все
    ``...>>>traffic>>>downlink`` (это «в») и ``...>>>traffic>>>uplink`` («из»).
    Нет ни одной такой записи — None, чтобы отличить «нет статистики» от нуля.
    """
    total_in = 0
    total_out = 0
    found = False
    for match in _STAT_ENTRY.finditer(str(text or "")):
        name = match.group(1)
        value = _STAT_VALUE.search(match.group(2))
        if value is None:
            continue
        # Считаем только inbound: при включённой статистике outbound те же
        # байты пришли бы второй раз и VPN-скорость удвоилась.
        if not name.startswith("inbound>>>"):
            continue
        if name.endswith(">>>traffic>>>downlink"):
            total_in += int(value.group(1))
            found = True
        elif name.endswith(">>>traffic>>>uplink"):
            total_out += int(value.group(1))
            found = True
    return _pair(total_in, total_out) if found else None


def parse_outbound_stats(text) -> dict[str, dict[str, int]]:
    """Разобрать счётчики по outbound-тегам: ``{"proxy": {"in", "out"}, ...}``.

    Имена: ``outbound>>>proxy>>>traffic>>>downlink``. Нужны, чтобы показать,
    сколько реально ушло через VPN (``proxy``), а сколько — напрямую (``direct``).
    """
    result: dict[str, dict[str, int]] = {}
    for match in _STAT_ENTRY.finditer(str(text or "")):
        parts = match.group(1).split(">>>")
        if len(parts) != 4 or parts[0] != "outbound" or parts[2] != "traffic":
            continue
        value = _STAT_VALUE.search(match.group(2))
        if value is None:
            continue
        direction = "in" if parts[3] == "downlink" else "out" if parts[3] == "uplink" else ""
        if not direction:
            continue
        tag = parts[1]
        entry = result.setdefault(tag, {"in": 0, "out": 0})
        entry[direction] += int(value.group(1))
    return result


def _resolve_xray_exe(configured: str, pids) -> str:
    """Живой путь к xray.exe: явный, стандартный, затем путь самого процесса."""
    for candidate in (configured, default_xray_exe()):
        if candidate and os.path.isfile(candidate):
            return candidate
    for pid in pids or ():
        try:
            path = winproc.process_path(int(pid))
        except Exception:  # noqa: BLE001 - чужой процесс без прав
            path = ""
        if path:
            return path
    return ""


def _query_stats(exe: str, stats_port: int) -> tuple[dict | None, str, dict]:
    """Спросить у Xray накопительные байты; отказ — причина, а не нули."""
    command = [exe, "api", "statsquery", f"--server=127.0.0.1:{int(stats_port)}",
               "-pattern", ""]
    try:
        completed = winproc.run_hidden(command, timeout=STATS_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None, REASON_NO_STATS, {}
    if completed.returncode != 0:
        return None, REASON_NO_STATS, {}
    text = _decode(completed.stdout)
    stats = parse_stats(text)
    outbounds = parse_outbound_stats(text)
    if stats is None:
        return None, REASON_NO_STATS, outbounds
    return stats, "", outbounds


def _normalize_names(names) -> tuple[str, ...]:
    """Имена процессов в нижнем регистре; одна строка — тоже допустима."""
    if isinstance(names, str):
        return (names.lower(),)
    return tuple(str(name).lower() for name in names)


def sample(xray_exe: str = "", stats_port: int = STATS_PORT,
           winws_names=WINWS_NAMES) -> dict:
    """Сырой снимок счётчиков: VPN, zapret и все интерфейсы.

    ``vpn`` — накопительные байты Xray или ``None``; ``vpn_reason`` объясняет
    отказ. ``zapret`` — накопительный I/O процессов обхода или ``None``, если
    ни один не запущен. Исключения наружу не выходят.
    """
    names = _normalize_names(winws_names)
    try:
        found = winproc.process_ids([*names, XRAY_NAME])
    except Exception:  # noqa: BLE001 - перечисление не должно ронять снимок
        found = {}
    pids = list(found.get(XRAY_NAME, []))
    vpn = None
    outbounds: dict[str, dict[str, int]] = {}
    exe = _resolve_xray_exe(str(xray_exe or ""), pids)
    if not exe:
        reason = REASON_NO_EXE
    elif not pids:
        reason = REASON_NOT_RUNNING
    else:
        vpn, reason, outbounds = _query_stats(exe, stats_port)
    return {
        "vpn": vpn,
        "vpn_reason": reason,
        "zapret": _winws_io(found, names),
        "net": _net_bytes(),
        "outbounds": outbounds,
    }


def _rate(current, previous, interval: float) -> float:
    """Байты/с между снимками; отрицательная дельта (рестарт) — ноль."""
    if interval <= 0:
        return 0.0
    try:
        delta = float(current or 0) - float(previous or 0)
    except (TypeError, ValueError):
        return 0.0
    return delta / interval if delta > 0 else 0.0


def _smooth(old: dict, new_in: float, new_out: float) -> dict:
    """EMA: новый замер с весом ``EMA_ALPHA``, прежнее значение — остальное."""
    keep = 1.0 - EMA_ALPHA
    return {
        "in": round(EMA_ALPHA * float(new_in) + keep * float(old["in"]), 2),
        "out": round(EMA_ALPHA * float(new_out) + keep * float(old["out"]), 2),
    }


class Rates:
    """Скорости по путям из последовательных снимков :func:`sample`.

    ``update()`` считает дельты счётчиков за интервал между вызовами и
    сглаживает их EMA (``EMA_ALPHA``). Первый вызов всегда даёт нули: считать
    дельту ещё не от чего. ``force`` игнорирует кэш ``MIN_INTERVAL``.

    VPN берётся из накопительных ``downlink``/``uplink`` Xray (downlink = «в»,
    uplink = «из»); недоступная статистика даёт ``available: False``, причину и
    нули вместо выдуманной скорости.

    zapret измеряется через I/O процесса, но на Windows сокеты туда не
    попадают: пока счётчик ни разу не вырос, ``measured`` ложно, а скорости
    отдаются как ``None`` — «не измеряется», а не «0 B/s».

    ``direct`` — оценка (сеть минус VPN), наружу идёт с ``estimate: True``.

    ``sampler`` нужен тестам: подменяет системный источник кадров. Кадр — это
    ``{"vpn": {"in", "out"} | None, "vpn_reason": str,
    "zapret": {"in", "out"} | None, "net": {"in", "out"}}``.
    """

    def __init__(self, *, xray_exe: str = "", stats_port: int = STATS_PORT,
                 winws_names=WINWS_NAMES, clock=time.monotonic,
                 sampler=None) -> None:
        self._xray_exe = str(xray_exe or "")
        self._stats_port = int(stats_port or STATS_PORT)
        self._winws_names = _normalize_names(winws_names)
        self._clock = clock
        self._sampler = sampler
        self._previous: dict | None = None
        self._previous_at: float | None = None
        self._last_poll: float | None = None
        self._at = 0.0
        self._vpn = _pair(0.0, 0.0)
        self._direct = _pair(0.0, 0.0)
        self._zapret = _pair(0.0, 0.0)
        self._zapret_measured = False
        self._vpn_available = False
        self._vpn_reason = REASON_NO_DATA
        self._outbounds: dict[str, dict[str, float]] = {}

    @property
    def values(self) -> dict:
        """Последние скорости (копия, не ссылка на внутреннее состояние)."""
        return self.snapshot()

    def snapshot(self) -> dict:
        """Публичный снимок скоростей; каждый вызов — независимые словари."""
        measured = bool(self._zapret_measured)
        return {
            "vpn": {
                "in": float(self._vpn["in"]),
                "out": float(self._vpn["out"]),
                "available": bool(self._vpn_available),
                "reason": "" if self._vpn_available else self._vpn_reason,
            },
            "zapret": {
                "in": float(self._zapret["in"]) if measured else None,
                "out": float(self._zapret["out"]) if measured else None,
                "measured": measured,
            },
            "direct": {
                "in": float(self._direct["in"]),
                "out": float(self._direct["out"]),
                "estimate": True,
            },
            "outbounds": {
                str(tag): {"in": float(value.get("in", 0.0)),
                           "out": float(value.get("out", 0.0))}
                for tag, value in self._outbounds.items()
            },
            "at": float(self._at),
        }

    def _read(self) -> dict:
        """Кадр счётчиков: подмена из тестов или системный :func:`sample`."""
        if self._sampler is not None:
            return self._sampler()
        return sample(self._xray_exe, self._stats_port, self._winws_names)

    def _apply_vpn(self, current_vpn, reason, previous_vpn,
                   interval: float) -> tuple[float, float]:
        """Доступность и скорости VPN; нет статистики — нули и причина."""
        if current_vpn is None:
            self._vpn_available = False
            self._vpn_reason = str(reason or REASON_NO_STATS)
            self._vpn = _pair(0.0, 0.0)
            return 0.0, 0.0
        self._vpn_available = True
        self._vpn_reason = ""
        if previous_vpn is None:
            return 0.0, 0.0
        return (_rate(current_vpn.get("in"), previous_vpn.get("in"), interval),
                _rate(current_vpn.get("out"), previous_vpn.get("out"), interval))

    def update(self, force: bool = False) -> dict:
        """Опрос не чаще ``MIN_INTERVAL`` (``force`` — мимо кэша).

        Первый вызов даёт нули: дельту считать не от чего. Нулевой или
        отрицательный интервал — тоже нули, а не деление на ноль.
        """
        now = float(self._clock())
        if (not force and self._last_poll is not None
                and now - self._last_poll < MIN_INTERVAL):
            return self.snapshot()
        try:
            current = self._read()
        except Exception:  # noqa: BLE001 - снимок не должен ронять интерфейс
            return self.snapshot()
        previous = self._previous
        interval = (0.0 if previous is None or self._previous_at is None
                    else now - self._previous_at)
        self._previous = current
        self._previous_at = now
        self._last_poll = now
        self._at = time.time()
        vpn_in, vpn_out = self._apply_vpn(
            current.get("vpn"), current.get("vpn_reason"),
            previous.get("vpn") if previous else None, interval)
        if previous is None:
            return self.snapshot()
        if self._vpn_available:
            self._vpn = _smooth(self._vpn, vpn_in, vpn_out)
        zapret_in, zapret_out = 0.0, 0.0
        zapret_now = current.get("zapret")
        zapret_before = previous.get("zapret")
        # Счётчик процесса на Windows сокеты не видит: пока он ни разу не
        # вырос — это «не измеряется», а не честный ноль.
        if zapret_now is None or zapret_before is None:
            # Процесс исчез/появился: старый EMA-хвост — не текущая скорость.
            self._zapret = _pair(0.0, 0.0)
            self._zapret_measured = False
        else:
            delta_in = (int(zapret_now.get("in") or 0)
                        - int(zapret_before.get("in") or 0))
            delta_out = (int(zapret_now.get("out") or 0)
                         - int(zapret_before.get("out") or 0))
            if delta_in < 0 or delta_out < 0:
                # Счётчик уменьшился — winws2 перезапустился. Начинаем с
                # новой базовой точки, а не показываем затухание старой.
                self._zapret = _pair(0.0, 0.0)
                self._zapret_measured = False
            else:
                if delta_in > 0 or delta_out > 0:
                    self._zapret_measured = True
                if interval > 0:
                    zapret_in = max(0.0, float(delta_in)) / interval
                    zapret_out = max(0.0, float(delta_out)) / interval
                self._zapret = _smooth(self._zapret, zapret_in, zapret_out)
        net_now = current.get("net") or {}
        net_before = previous.get("net") or {}
        net_in = _rate(net_now.get("in"), net_before.get("in"), interval)
        net_out = _rate(net_now.get("out"), net_before.get("out"), interval)
        # Остаток сети после прокси; отрицательное значение — шум округления.
        self._direct = _smooth(self._direct, max(0.0, net_in - vpn_in),
                               max(0.0, net_out - vpn_out))
        current_outbounds = current.get("outbounds") or {}
        previous_outbounds = previous.get("outbounds") or {}
        outbounds: dict[str, dict[str, float]] = {}
        if isinstance(current_outbounds, dict):
            for tag, current_value in current_outbounds.items():
                if not isinstance(current_value, dict):
                    continue
                previous_value = previous_outbounds.get(tag) if isinstance(
                    previous_outbounds, dict) else {}
                previous_value = previous_value if isinstance(previous_value, dict) else {}
                outbounds[str(tag)] = {
                    "in": _rate(current_value.get("in"), previous_value.get("in"), interval),
                    "out": _rate(current_value.get("out"), previous_value.get("out"), interval),
                }
        self._outbounds = outbounds
        return self.snapshot()


def format_rate(value) -> str:
    """Скорость по-человечески: ``19.8 KB/s``, KB = 1024, один знак."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "0 B/s"
    if not number > 0:  # заодно ловит NaN
        number = 0.0
    for limit, suffix in ((1024 ** 3, "GB/s"), (1024 ** 2, "MB/s"),
                          (1024, "KB/s")):
        if number >= limit:
            return f"{number / limit:.1f} {suffix}"
    return f"{int(number)} B/s"
