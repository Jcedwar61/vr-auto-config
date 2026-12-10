"""Quest 3 helper over ADB (Google's Android debug tool, not Meta software).

At session start it turns off the boundary, autosleep and blocking dialogs, and turns them
back on afterwards, using the SET_PROPERTY call on Meta's scriptable-testing page. Meta warns
these stay off across reboots (burn-in, battery drain), so a crash is covered too: a pending
file makes the next app start switch them back on. It also reads the battery level.

The Store PIN the call needs is kept only in Windows Credential Manager, never in files or logs.

shortcut: untested. adb isn't installed and the Quest isn't here, so every call is a no-op
with a clear message when adb or the headset is missing.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from . import winapi
from .paths import data_dir

PROPS = ("disable_guardian", "disable_dialogs", "disable_autosleep")
CRED = "VRAutoConfig/QuestStorePIN"
PENDING = "quest-session-pending"


def adb() -> str | None:
    found = shutil.which("adb")
    if found:
        return found
    for p in (data_dir() / "tools" / "platform-tools" / "adb.exe",
              Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk" / "platform-tools" / "adb.exe"):
        if p.exists():
            return str(p)
    return None


def _run(args: list[str], timeout: int = 20) -> str:
    exe = adb()
    if not exe:
        raise RuntimeError("adb isn't installed. Get Google's platform-tools and unzip them into "
                           f"{data_dir() / 'tools'}, so adb.exe is in {data_dir() / 'tools' / 'platform-tools'}.")
    r = subprocess.run([exe, *args], capture_output=True, timeout=timeout, creationflags=winapi.NO_WINDOW,
                       stdin=subprocess.DEVNULL)
    return (r.stdout + r.stderr).decode("utf-8", errors="replace")


def connected() -> str:
    """'' when a Quest is connected and authorised, else the reason it isn't.
    With a Quest IP saved in settings, runs `adb connect <ip>:5555` first (the USB-C port holds the Ethernet adapter)."""
    from . import settings
    ip = str(settings.load().get("quest_ip") or "").strip()
    if ip:
        _run(["connect", ip if ":" in ip else f"{ip}:5555"])
    lines = [l for l in _run(["devices"]).splitlines()[1:] if l.strip()]
    if any(l.endswith("\tdevice") for l in lines):
        return ""
    if any("unauthorized" in l for l in lines):
        return "The Quest is connected but hasn't allowed this PC. Put it on and accept the USB debugging prompt."
    return ("No Quest found over ADB. Connect it with a USB cable (developer mode is already on), or over the "
            "network: turn on wireless debugging on the Quest, then put its IP address in the Quest IP setting "
            "(the app runs adb connect <quest-ip>:5555 for you).")


# ---------- the Store PIN, in Windows Credential Manager only ----------

def _cred_api():
    import ctypes
    from ctypes import wintypes

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                    ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
                    ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
                    ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]
    return ctypes, CREDENTIAL


def save_pin(pin: str) -> None:
    if not re.fullmatch(r"\d{4,8}", pin):
        raise ValueError("The Store PIN is 4 to 8 digits.")
    ctypes, CREDENTIAL = _cred_api()
    blob = pin.encode("utf-16-le")
    c = CREDENTIAL(Type=1, TargetName=CRED, CredentialBlobSize=len(blob),
                   CredentialBlob=ctypes.cast(ctypes.create_string_buffer(blob, len(blob)), ctypes.POINTER(ctypes.c_char)),
                   Persist=2, UserName="Quest")
    if not ctypes.windll.advapi32.CredWriteW(ctypes.byref(c), 0):
        raise OSError("Windows Credential Manager didn't accept the PIN.")


def _pin() -> str:
    if not winapi.IS_WINDOWS:
        return ""
    ctypes, CREDENTIAL = _cred_api()
    p = ctypes.POINTER(CREDENTIAL)()
    if not ctypes.windll.advapi32.CredReadW(CRED, 1, 0, ctypes.byref(p)):
        return ""
    try:
        return ctypes.string_at(p.contents.CredentialBlob, p.contents.CredentialBlobSize).decode("utf-16-le")
    finally:
        ctypes.windll.advapi32.CredFree(p)


# ---------- the session switches ----------

def _set(off: bool) -> str:
    why = connected()
    if why:
        return why
    pin = _pin()
    if not pin:
        return "Save your Meta Store PIN first (it's kept in Windows Credential Manager only)."
    v = "true" if off else "false"
    args = ["shell", "content", "call", "--uri", "content://com.oculus.rc", "--method", "SET_PROPERTY"]
    for p in PROPS:
        args += ["--extra", f"{p}:b:{v}"]
    try:  # never let the PIN reach a message, the tray or a log: the command line holds it
        out = _scrub(_run(args + ["--extra", f"PIN:s:{pin}"]), pin)
    except Exception as e:
        return "The Quest call failed: " + _scrub(str(e), pin)
    back = read_back()
    want = {p: v for p in PROPS}
    if all(back.get(p) == want[p] for p in PROPS):
        return ""
    return f"The Quest didn't confirm the change: {out.strip()[:200] or back}"


def _scrub(text: str, pin: str) -> str:
    return text.replace(pin, "****") if pin else text


def read_back() -> dict[str, str]:
    out = _run(["shell", "content", "call", "--uri", "content://com.oculus.rc", "--method", "GET_PROPERTY"])
    return dict(re.findall(r"(disable_\w+)=(true|false)", out))


def start_session() -> str:
    """Boundary, dialogs and autosleep off for the race."""
    try:
        err = _set(True)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        return str(e)
    if err:
        return err
    (data_dir() / PENDING).write_text("on", encoding="utf-8")
    return "Boundary, dialogs and autosleep are off. Press End session when you're done."


def end_session() -> str:
    """Switch them back on. Meta warns they stay off across reboots otherwise."""
    try:
        err = _set(False)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        return str(e)
    if err:
        return err
    (data_dir() / PENDING).unlink(missing_ok=True)
    return "Boundary, dialogs and autosleep are back on."


def recover() -> str:
    """At app start: if a session was left open (crash), switch the settings back on."""
    if not (data_dir() / PENDING).exists():
        return ""
    return "Quest helper: a session was left open. " + end_session()


def battery() -> str:
    try:
        why = connected()
        if why:
            return why
        m = re.search(r"level:\s*(\d+)", _run(["shell", "dumpsys", "battery"]))
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        return str(e)
    return f"Quest battery: {m.group(1)}%" if m else "The Quest didn't report its battery level."


def charger_reminder(minutes: int | None) -> str:
    """GUI: charger_reminder(planned race length in minutes, or None) -> reminder text, or "".
    The Quest 3 battery won't last a long race on its own.
    (No Wi-Fi or bitrate warning: VD Streamer's readable files on this PC don't record either.)"""
    if minutes is None or minutes <= 90:
        return ""
    return (f"This race is planned at {minutes} minutes. Plug the Quest 3 into a power pass-through "
            "adapter with a charger of at least 65 W, or the battery may run out mid-race.")
