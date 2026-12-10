"""Which headset is on: the Crystal Light by its USB device and Pimax's service,
the Quest 3 by the VD Streamer and VDXR being the active runtime.

shortcut: the Quest 3 check is untested. It assumes VD makes VDXR the active
OpenXR runtime while the headset is connected, which milestone 0 couldn't confirm.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from . import winapi

PIMAX_VID = "VID_34A4"  # seen on the dev PC in the milestone 0 scan
XR_KEY = r"HKLM\SOFTWARE\Khronos\OpenXR\1"


@dataclass
class HeadsetState:
    crystal_light: bool = False
    quest3: bool = False
    details: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        if self.crystal_light and self.quest3:
            return "Crystal Light and Quest 3"
        if self.crystal_light:
            return "Crystal Light"
        if self.quest3:
            return "Quest 3"
        return "No headset"


def pimax_usb_devices() -> list[str]:
    rows = winapi.ps_json(
        f"Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | "
        f"Where-Object {{ $_.InstanceId -match '{PIMAX_VID}' }} | Select-Object FriendlyName, InstanceId", 30)
    return [r.get("FriendlyName") or r.get("InstanceId", "") for r in rows]


def active_runtime() -> str:
    return str(winapi.reg_get(XR_KEY, "ActiveRuntime") or "")


def detect(usb=None, procs=None, runtime=None) -> HeadsetState:
    usb = pimax_usb_devices() if usb is None else usb
    procs = (winapi.process_names() or set()) if procs is None else procs
    runtime = active_runtime() if runtime is None else runtime
    st = HeadsetState()
    pimax_service = any("pimax" in p or p.startswith("piservice") or p == "pi_server" for p in procs)
    st.crystal_light = bool(usb)
    if usb:
        st.details.append("Crystal Light connected")  # one headset makes many USB entries, so no count
    st.details.append("Pimax service running" if pimax_service else "Pimax service not running")
    streamer = any("virtualdesktop.streamer" in p for p in procs)
    vdxr = "virtualdesktop" in runtime.lower() or "vdxr" in runtime.lower()
    st.quest3 = streamer and vdxr
    if st.quest3:
        st.details.append("Quest 3 connected (via Virtual Desktop)")
    st.details.append("VD Streamer running" if streamer else "VD Streamer not running")
    if runtime:
        st.details.append(f"OpenXR runtime: {os.path.basename(runtime)}")
    if streamer and not vdxr:
        st.details.append("Quest 3 detection is untested: VD is running but VDXR isn't the active runtime")
    return st


UNINSTALL = (r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
             r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
             r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")


def pimax_play_version() -> str:
    """Pimax Play's version, read-only: its uninstall entry ("PimaxPlay" on the dev PC), then the
    exe's version info (PimaxClient.exe), falling back to DisplayVersion. "" if not found."""
    for root in UNINSTALL:
        for sub in winapi.reg_subkeys(root):
            v = winapi.reg_values(root + "\\" + sub)
            if "pimaxplay" not in str(v.get("DisplayName", "")).lower().replace(" ", ""):
                continue
            loc = str(v.get("InstallLocation") or r"C:\Program Files\Pimax").strip('"')
            for exe in (str(v.get("DisplayIcon", "")).split(",")[0].strip('"'),
                        os.path.join(loc, "PimaxClient", "pimaxui", "PimaxClient.exe")):
                ver = winapi.file_version(exe) if exe.lower().endswith(".exe") and os.path.isfile(exe) else ""
                if ver:
                    return ver
            if v.get("DisplayVersion"):
                return str(v["DisplayVersion"])
    return ""


def pimax_play_too_old(version: str) -> bool | None:
    """True below 1.44.2 (1.x line) or 2.0.2 (2.x line), the versions that fixed Pimax OpenXR
    with OpenComposite. None if the version can't be read."""
    try:
        v = tuple(int(x) for x in version.strip().split(".")[:3])
    except ValueError:
        return None
    if v[0] <= 1:
        return v < (1, 44, 2)
    return v < (2, 0, 2) if v[0] == 2 else False
