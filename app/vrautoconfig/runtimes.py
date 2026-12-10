"""OpenXR and OpenVR runtimes: which are installed, which is active, and
switching them with a backup.

The system OpenXR runtime follows the headset: Pimax OpenXR for the Crystal
Light, VDXR for the Quest 3. Pimax Play and VD usually switch it themselves;
the app checks it right before every launch and offers the switch if not.
"""
from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import backup, winapi

XR_KEY = r"HKLM\SOFTWARE\Khronos\OpenXR\1"


@dataclass
class Runtime:
    kind: str       # "pimax", "vdxr", "steamvr", "other"
    name: str
    json_path: str


def _kind(path: str, name: str) -> str:
    s = (path + " " + name).lower()
    if "pimax" in s or "piopenxr" in s:
        return "pimax"
    if "virtualdesktop" in s or "vdxr" in s or "virtual desktop" in s:
        return "vdxr"
    if "steamxr" in s or "steamvr" in s:
        return "steamvr"
    return "other"


def installed() -> list[Runtime]:
    out = []
    for path in winapi.reg_values(XR_KEY + r"\AvailableRuntimes"):
        name = ""
        try:
            name = json.loads(Path(path).read_text(encoding="utf-8", errors="replace"))["runtime"].get("name", "")
        except (OSError, ValueError, KeyError, AttributeError):
            pass
        out.append(Runtime(_kind(path, name), name or Path(path).stem, path))
    return out


def active() -> Runtime | None:
    path = str(winapi.reg_get(XR_KEY, "ActiveRuntime") or "")
    if not path:
        return None
    match = next((r for r in installed() if os.path.normcase(r.json_path) == os.path.normcase(path)), None)
    return match or Runtime(_kind(path, ""), Path(path).stem, path)


def wanted_for(headset_name: str) -> str:
    return {"Crystal Light": "pimax", "Quest 3": "vdxr"}.get(headset_name, "")


def steamvr_runtime() -> Runtime | None:
    """SteamVR often isn't listed under AvailableRuntimes (it isn't on the dev PC):
    look for steamxr_win64.json in its Steam library instead."""
    from . import scanner
    for g in scanner.steam_games():
        p = Path(g.path) / "steamxr_win64.json"
        if g.steam_app_id == 250820 and p.is_file():
            return Runtime("steamvr", "SteamVR", str(p))
    return None


def switch_to(kind: str, label: str, session: "backup.Session | None" = None) -> str:
    """Make `kind` the system runtime. HKLM needs admin, so Windows shows one prompt.
    Pass `session` to put the backup in a session you made (e.g. to mark it pending)."""
    rt = next((r for r in installed() if r.kind == kind), None)
    if not rt and kind == "steamvr":
        rt = steamvr_runtime()
    if not rt:
        return f"No {kind} runtime is installed."
    s = session or backup.start(label)
    s.backup_reg(XR_KEY, "ActiveRuntime")
    elevated_reg_set(XR_KEY, "ActiveRuntime", rt.json_path)
    now = active()
    return f"System OpenXR runtime is now {rt.name}." if now and now.kind == kind else \
        "Windows didn't switch the runtime (was the admin prompt declined?)."


def elevated_reg_set(key: str, name: str, value: str) -> None:
    _elevated_reg(["add", key, "/v", name, "/t", "REG_SZ", "/d", value, "/f"])


def elevated_reg_delete(key: str, name: str) -> None:
    _elevated_reg(["delete", key, "/v", name, "/f"])


def _elevated_reg(args: list[str]) -> None:
    quoted = ",".join("'" + a.replace("'", "''") + "'" for a in args)
    ps = f"Start-Process reg.exe -ArgumentList @({quoted}) -Verb RunAs -Wait -WindowStyle Hidden"
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
                   capture_output=True, creationflags=winapi.NO_WINDOW, timeout=120)


# ---------- OpenVR: system-wide OpenComposite must stay off ----------

def vrpath_file() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", "")) / "openvr" / "openvrpaths.vrpath"


def system_opencomposite_on(path: Path | None = None) -> bool:
    path = path or vrpath_file()
    try:
        runtimes = json.loads(path.read_text(encoding="utf-8")).get("runtime") or []
    except (OSError, ValueError, AttributeError):
        return False
    return bool(runtimes) and "opencomposite" in str(runtimes[0]).lower()


def system_opencomposite_off(path: Path | None = None) -> str:
    """Move SteamVR to the front of the OpenVR runtime list, with a backup."""
    path = path or vrpath_file()
    data = json.loads(path.read_text(encoding="utf-8"))
    rts = data.get("runtime") or []
    steam = [r for r in rts if "opencomposite" not in str(r).lower()]
    if not steam:
        return "SteamVR isn't in the OpenVR runtime list, so OpenComposite was left on. Start SteamVR once to add it."
    s = backup.start("Switch system-wide OpenComposite off")
    s.backup_file(path)
    data["runtime"] = steam + [r for r in rts if r not in steam]
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return "System-wide OpenComposite is off. SteamVR is the OpenVR runtime again."
