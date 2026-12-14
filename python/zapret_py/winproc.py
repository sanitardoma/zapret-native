"""Скрытый запуск процессов и перечисление по именам — без окон консоли.

Зачем: окно приложения — GUI без консоли (pywebview, PyInstaller ``--windowed``).
Каждый ``subprocess.run(["tasklist", ...])`` или ``sc query`` запускает консольную
программу, а без ``CREATE_NO_WINDOW`` Windows создаёт для неё новое окно консоли.
Состояние опрашивается раз в секунду, поэтому оболочка мигала окнами и плодила
``conhost.exe`` — вплоть до отказа системы.

Здесь два средства:

* :func:`run_hidden` — ``subprocess.run`` с ``CREATE_NO_WINDOW`` и скрытым окном;
* :func:`process_ids` / :func:`all_process_names` — перечисление процессов через
  снимок Toolhelp32, вообще без дочерних процессов (как в C#-версии).
"""
from __future__ import annotations

import ctypes
import os
import subprocess
from ctypes import wintypes

CREATE_NO_WINDOW = 0x08000000
TH32CS_SNAPPROCESS = 0x00000002
PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
MAX_PATH = 260


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * MAX_PATH),
    ]


def startup_info():
    """STARTUPINFO со скрытым окном: подстраховка к флагу CREATE_NO_WINDOW."""
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    return info


def run_hidden(arguments, *, timeout: float = 20, check: bool = False,
               capture_output: bool = True, **kwargs) -> subprocess.CompletedProcess:
    """Как subprocess.run, но без окна консоли (Windows)."""
    if os.name == "nt":
        kwargs.setdefault("creationflags", CREATE_NO_WINDOW)
        kwargs.setdefault("startupinfo", startup_info())
    return subprocess.run(
        arguments,
        capture_output=capture_output,
        check=check,
        timeout=timeout,
        **kwargs,
    )


def popen_hidden(arguments, **kwargs) -> subprocess.Popen:
    """Popen без окна консоли: для фоновых скриптов и вспомогательных программ."""
    if os.name == "nt":
        kwargs.setdefault("creationflags", CREATE_NO_WINDOW)
        kwargs.setdefault("startupinfo", startup_info())
    return subprocess.Popen(arguments, **kwargs)


def _kernel32():
    return ctypes.windll.kernel32


def _bind_snapshot(kernel32) -> None:
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.Process32FirstW.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]


def all_process_names() -> set[str]:
    """Имена запущенных процессов в нижнем регистре (снимок Toolhelp32)."""
    if os.name != "nt":
        return set()
    kernel32 = _kernel32()
    _bind_snapshot(kernel32)
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == ctypes.c_void_p(-1).value:
        return set()
    names: set[str] = set()
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    try:
        if not kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            return names
        while True:
            if entry.szExeFile:
                names.add(entry.szExeFile.lower())
            if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                break
    finally:
        kernel32.CloseHandle(snapshot)
    return names


def process_ids(names) -> dict[str, list[int]]:
    """Идентификаторы процессов по именам: {"winws2.exe": [123], ...}."""
    wanted = [str(name).lower() for name in names]
    result: dict[str, list[int]] = {name: [] for name in wanted}
    if os.name != "nt" or not wanted:
        return result
    kernel32 = _kernel32()
    _bind_snapshot(kernel32)
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == ctypes.c_void_p(-1).value:
        return result
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    try:
        if not kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            return result
        while True:
            name = (entry.szExeFile or "").lower()
            if name in result:
                result[name].append(int(entry.th32ProcessID))
            if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                break
    finally:
        kernel32.CloseHandle(snapshot)
    return result


def _normalize_names(names) -> set[str]:
    if isinstance(names, str):
        names = (names,)
    return {
        str(name).replace("/", "\\").rsplit("\\", 1)[-1].lower()
        for name in names
        if str(name or "").strip()
    }


def terminate(pid: int, expected_names=None) -> bool:
    """Завершить процесс по идентификатору без taskkill (и без окна консоли).

    Если передан ``expected_names``, имя проверяется через тот же handle, по
    которому затем вызывается TerminateProcess. Между снимком PID и открытием
    процесса Windows мог переиспользовать PID, и старый код убивал уже чужой
    процесс; удерживаемый handle гарантирует, что имя и завершение относятся к
    одному и тому же объекту процесса.
    """
    if os.name != "nt" or not pid:
        return False
    kernel32 = _kernel32()
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, wintypes.UINT]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    wanted = _normalize_names(expected_names) if expected_names is not None else set()
    if expected_names is not None and not wanted:
        return False
    access = PROCESS_TERMINATE
    if wanted:
        access |= PROCESS_QUERY_LIMITED_INFORMATION
    handle = kernel32.OpenProcess(access, False, int(pid))
    if not handle:
        return False
    try:
        if wanted:
            kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
            kernel32.QueryFullProcessImageNameW.argtypes = [
                ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR,
                ctypes.POINTER(wintypes.DWORD),
            ]
            size = wintypes.DWORD(32768)
            buffer = ctypes.create_unicode_buffer(size.value)
            if not kernel32.QueryFullProcessImageNameW(
                handle, 0, buffer, ctypes.byref(size)
            ):
                return False
            actual = buffer.value.replace("/", "\\").rsplit("\\", 1)[-1].lower()
            if actual not in wanted:
                return False
        return bool(kernel32.TerminateProcess(handle, 1))
    finally:
        kernel32.CloseHandle(handle)


def terminate_names(names) -> int:
    """Завершить все процессы с указанными именами, вернуть их число."""
    wanted = [str(name) for name in names]
    found = process_ids(wanted)
    count = 0
    for pids in found.values():
        for pid in pids:
            if terminate(pid, expected_names=wanted):
                count += 1
    return count


ERROR_ALREADY_EXISTS = 183


def acquire_single_instance(name: str = "Local\\ZapretPy.Single"):
    """Создать мьютекс одного экземпляра; None — программа уже запущена."""
    if os.name != "nt":
        return 1
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    handle = kernel32.CreateMutexW(None, False, name)
    if not handle:
        return 1
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        return None
    return handle


def focus_existing_window(title: str = "Запрет — обход блокировок") -> bool:
    """Показать и поднять окно уже запущенного экземпляра."""
    if os.name != "nt":
        return False
    user32 = ctypes.windll.user32
    user32.FindWindowW.restype = ctypes.c_void_p
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    handle = user32.FindWindowW(None, title)
    if not handle:
        return False
    user32.ShowWindow(ctypes.c_void_p(handle), 9)
    user32.SetForegroundWindow(ctypes.c_void_p(handle))
    return True

def process_path(pid: int) -> str:
    """Полный путь exe процесса (QueryFullProcessImageNameW); пусто, если нет прав."""
    if os.name != "nt" or not pid:
        return ""
    kernel32 = _kernel32()
    process_query_limited_information = 0x1000
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wintypes.DWORD,
                                                    wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.OpenProcess(process_query_limited_information, False, int(pid))
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return ""
        return buffer.value
    finally:
        kernel32.CloseHandle(handle)
