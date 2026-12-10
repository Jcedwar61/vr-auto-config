"""The UEVR inject hotkey: a global Windows hotkey (default Ctrl+Alt+U, settings key "uevr_hotkey").

GUI: keep the object install(app, callback) returns (it's the event filter); call uninstall(app, f) on exit.
callback runs on the UI thread, so it should start uevr.inject_foreground off the UI thread (start_job).
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter

from . import settings, winapi

DEFAULT = "Ctrl+Alt+U"
HOTKEY_ID = 0x5645  # "VE"
WM_HOTKEY = 0x0312
MOD_NOREPEAT = 0x4000
MODS = {"alt": 0x1, "ctrl": 0x2, "control": 0x2, "shift": 0x4, "win": 0x8}


def parse(text: str) -> tuple[int, int]:
    """"Ctrl+Alt+U" -> (modifier flags, virtual-key code). Letters, digits and F1-F24, with at least one modifier."""
    *mods, key = [p.strip().lower() for p in (text or "").split("+")]
    flags = 0
    for m in mods:
        if m not in MODS:
            raise ValueError(f"Unknown modifier '{m}' in '{text}'. Use Ctrl, Alt, Shift or Win.")
        flags |= MODS[m]
    if not flags:
        raise ValueError(f"'{text}' needs Ctrl, Alt, Shift or Win, so it doesn't fire while you type.")
    if len(key) == 1 and key.isalnum() and key.isascii():
        return flags, ord(key.upper())
    if key[:1] == "f" and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        return flags, 0x70 + int(key[1:]) - 1
    raise ValueError(f"Unknown key '{key}' in '{text}'. Use a letter, a digit or F1-F24.")


def current() -> str:
    return settings.load().get("uevr_hotkey") or DEFAULT


class HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self.callback()
                return True, 0
        return False, 0


def register(text: str | None = None) -> str:
    """Register for this (the UI) thread. Returns "" on success, else why not, in plain words."""
    text = text or current()
    try:
        mods, vk = parse(text)
    except ValueError as e:
        return str(e)
    if not winapi.IS_WINDOWS:
        return "Hotkeys work on Windows only."
    user32 = ctypes.WinDLL("user32")
    user32.UnregisterHotKey(None, HOTKEY_ID)
    if not user32.RegisterHotKey(None, HOTKEY_ID, mods | MOD_NOREPEAT, vk):
        return f"{text} is already used by another program. Pick another hotkey."
    return ""


def install(app, callback, text: str | None = None) -> tuple[HotkeyFilter, str]:
    """Hook WM_HOTKEY into Qt and register the hotkey. Returns (filter to keep, "" or why it failed)."""
    f = HotkeyFilter(callback)
    app.installNativeEventFilter(f)
    return f, register(text)


def uninstall(app, f: HotkeyFilter) -> None:
    app.removeNativeEventFilter(f)
    if winapi.IS_WINDOWS:
        ctypes.WinDLL("user32").UnregisterHotKey(None, HOTKEY_ID)
