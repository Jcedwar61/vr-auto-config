"""Small read helpers for Windows: PowerShell queries and the registry.

Everything here only reads. Changes go through backup.py and cpucheck.py.
"""
from __future__ import annotations

import json
import subprocess
import sys

IS_WINDOWS = sys.platform == "win32"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

if IS_WINDOWS:
    import winreg
else:  # lets the rest of the app import on other systems for tests
    winreg = None


def run(cmd: list[str], timeout: int = 60) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=NO_WINDOW,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout.decode("utf-8", errors="replace")


def ps_json(script: str, timeout: int = 60):
    """Run a PowerShell snippet whose output is piped to ConvertTo-Json. Returns a list."""
    if not IS_WINDOWS:
        return []
    full = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
            f"@({script}) | ConvertTo-Json -Depth 4 -Compress")
    out = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", full], timeout).strip()
    if not out:
        return []
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else [data]


_HIVES = {"HKLM": "HKEY_LOCAL_MACHINE", "HKCU": "HKEY_CURRENT_USER"}


def _hive(path: str):
    root, _, sub = path.partition("\\")
    return getattr(winreg, _HIVES.get(root, root)), sub


def reg_get(path: str, name: str):
    if not IS_WINDOWS:
        return None
    hive, sub = _hive(path)
    try:
        with winreg.OpenKey(hive, sub) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def reg_values(path: str) -> dict:
    if not IS_WINDOWS:
        return {}
    hive, sub = _hive(path)
    out = {}
    try:
        with winreg.OpenKey(hive, sub) as k:
            i = 0
            while True:
                try:
                    n, v, _ = winreg.EnumValue(k, i)
                except OSError:
                    break
                out[n] = v
                i += 1
    except OSError:
        pass
    return out


def reg_subkeys(path: str) -> list[str]:
    if not IS_WINDOWS:
        return []
    hive, sub = _hive(path)
    names = []
    try:
        with winreg.OpenKey(hive, sub) as k:
            i = 0
            while True:
                try:
                    names.append(winreg.EnumKey(k, i))
                except OSError:
                    break
                i += 1
    except OSError:
        pass
    return names


def fixed_drives() -> list[str]:
    if not IS_WINDOWS:
        return []
    import ctypes
    drives = []
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    for i in range(26):
        if mask & (1 << i):
            root = f"{chr(65 + i)}:\\"
            if ctypes.windll.kernel32.GetDriveTypeW(root) == 3:  # DRIVE_FIXED
                drives.append(root)
    return drives


def process_names() -> set[str] | None:
    """Lower-case names of running processes (without .exe). None if tasklist failed or timed out."""
    if not IS_WINDOWS:
        return set()
    out = run(["tasklist", "/fo", "csv", "/nh"], 30)
    names = set()
    for line in out.splitlines():
        if line.startswith('"'):
            names.add(line.split('","')[0].strip('"').lower().removesuffix(".exe"))
    return names or None  # Windows always has running processes: empty means the check failed


def file_version(path: str) -> str:
    """ProductVersion (or FileVersion) from an .exe or .dll's version info."""
    if not IS_WINDOWS:
        return ""
    import ctypes
    from ctypes import wintypes
    ver = ctypes.WinDLL("version")
    size = ver.GetFileVersionInfoSizeW(path, None)
    if not size:
        return ""
    buf = ctypes.create_string_buffer(size)
    if not ver.GetFileVersionInfoW(path, 0, size, buf):
        return ""
    ptr, n = ctypes.c_void_p(), wintypes.UINT()
    langs = []
    if ver.VerQueryValueW(buf, "\\VarFileInfo\\Translation", ctypes.byref(ptr), ctypes.byref(n)) and n.value >= 4:
        raw = ctypes.string_at(ptr.value, n.value)
        langs = [f"{int.from_bytes(raw[i:i+2], 'little'):04x}{int.from_bytes(raw[i+2:i+4], 'little'):04x}"
                 for i in range(0, n.value, 4)]
    for lang in langs + ["040904b0", "040904e4"]:
        for key in ("ProductVersion", "FileVersion"):
            if ver.VerQueryValueW(buf, f"\\StringFileInfo\\{lang}\\{key}", ctypes.byref(ptr), ctypes.byref(n)) and n.value:
                return ctypes.wstring_at(ptr.value, n.value).rstrip("\0").strip()
    return ""
