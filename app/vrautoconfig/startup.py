r"""Start with Windows (HKCU Run key, frozen .exe only) and one copy at a time (named mutex)."""
from __future__ import annotations

import sys

from . import winapi

RUN_KEY = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "VRAutoConfig"
MUTEX = "VRAutoConfigSingleInstance"   # installer.iss AppMutex uses the same name
SERVER = "VRAutoConfigSingleInstance"  # QLocalServer name: a second launch asks the first to show itself

_mutex = None


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def run_command() -> str:
    return f'"{sys.executable}" --tray'


def set_autostart(on: bool) -> bool:
    """Write or remove the Run value. Only for the installed .exe; returns True if it changed anything."""
    if not (winapi.IS_WINDOWS and frozen()):
        return False
    wr = winapi.winreg
    hive, sub = winapi._hive(RUN_KEY)
    with wr.CreateKeyEx(hive, sub, 0, wr.KEY_SET_VALUE | wr.KEY_QUERY_VALUE) as k:
        if on:
            wr.SetValueEx(k, RUN_NAME, 0, wr.REG_SZ, run_command())
        else:
            try:
                wr.DeleteValue(k, RUN_NAME)
            except OSError:
                pass
    return True


def first_instance() -> bool:
    """True if this is the only copy running. Holds a named mutex for the app's lifetime."""
    global _mutex
    if not winapi.IS_WINDOWS:
        return True
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    _mutex = k32.CreateMutexW(None, False, MUTEX)
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS
