"""The one-time CPU setup check for the 7950X3D. It fixes what it can, only
when you press Fix, and backs up first."""
from __future__ import annotations

import ctypes
import os
import re
import webbrowser
from dataclasses import dataclass
from typing import Callable

from . import backup, winapi

AMD_CHIPSET_URL = "https://www.amd.com/en/support/download/drivers.html"
GAME_BAR_STORE = "ms-windows-store://pdp/?productid=9NZKPSTSNW4P"
GAMEBAR_KEY = r"HKCU\Software\Microsoft\GameBar"


@dataclass
class Check:
    name: str
    ok: bool | None          # None = just information
    detail: str
    fix_label: str = ""
    fix: Callable[[], str] | None = None


def l3_groups() -> list[tuple[int, list[int]]]:
    """(L3 size in MB, logical CPUs) for each L3 cache, from Windows."""
    if not winapi.IS_WINDOWS:
        return []
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    size = ctypes.c_uint32(0)
    k32.GetLogicalProcessorInformationEx(2, None, ctypes.byref(size))
    if not size.value:
        return []
    buf = ctypes.create_string_buffer(size.value)
    if not k32.GetLogicalProcessorInformationEx(2, buf, ctypes.byref(size)):
        return []
    raw, off, out = buf.raw, 0, []
    while off < size.value:
        rel = int.from_bytes(raw[off:off + 4], "little")
        sz = int.from_bytes(raw[off + 4:off + 8], "little")
        if sz <= 0:
            break
        if rel == 2 and raw[off + 8] == 3:  # cache relationship, level 3
            cache = int.from_bytes(raw[off + 12:off + 16], "little")
            mask = int.from_bytes(raw[off + 40:off + 48], "little")
            out.append((round(cache / 2**20), [i for i in range(64) if mask >> i & 1]))
        off += sz
    return out


def _cim(cls: str, props: str) -> list[dict]:
    return winapi.ps_json(f"Get-CimInstance {cls} | Select-Object {props}", 30)


def run_checks() -> list[Check]:
    checks: list[Check] = []

    # Chipset driver
    dev = winapi.ps_json("Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | "
                         "Where-Object { $_.FriendlyName -match 'V-Cache' } | Select-Object FriendlyName, Status", 30)
    svc = winapi.run(["sc", "query", "amd3dvcacheSvc"])
    running = "RUNNING" in svc
    ok = bool(dev) and running
    checks.append(Check(
        "AMD V-Cache driver", ok,
        ("V-Cache Performance Optimizer found and its service is running." if ok else
         "The V-Cache driver is installed, but its service (amd3dvcacheSvc) isn't running. Restarting the PC "
         "usually starts it again; if not, reinstall AMD's chipset driver." if dev else
         f"Device not found, service {'running' if running else 'not running'}. Install AMD's chipset driver."),
        "" if ok else "Open AMD's driver page", None if ok else lambda: (webbrowser.open(AMD_CHIPSET_URL), "Opened AMD's page.")[1]))

    # Game Mode
    gm = winapi.reg_get(GAMEBAR_KEY, "AutoGameModeEnabled")
    ok = gm != 0
    checks.append(Check("Game Mode", ok, "On." if ok else "Off.", "" if ok else "Turn on", None if ok else _game_mode_on))

    # Game Bar
    gb = winapi.ps_json("Get-AppxPackage -Name Microsoft.XboxGamingOverlay | Select-Object Version", 30)
    ok = bool(gb)
    checks.append(Check("Xbox Game Bar", ok, f"Installed, version {gb[0].get('Version')}." if ok else "Not installed.",
                        "" if ok else "Open in Microsoft Store",
                        None if ok else lambda: (os.startfile(GAME_BAR_STORE), "Opened the Store page.")[1]))

    # Power plan
    plan = backup.active_power_plan()
    ok = plan == backup.BALANCED
    checks.append(Check("Balanced power plan", ok, "Balanced is active." if ok else
                        f"Active plan is {plan or 'unknown'}. AMD's core parking only works on Balanced.",
                        "" if ok else "Switch to Balanced", None if ok else _balanced))

    # Cache cores and core count
    cpu = (_cim("Win32_Processor", "Name, NumberOfCores, NumberOfLogicalProcessors") or [{}])[0]
    groups = l3_groups()
    if len(groups) >= 2:
        big = max(groups)
        checks.append(Check("V-Cache cores", True, f"Logical CPUs {big[1][0]}-{big[1][-1]} have the {big[0]} MB cache."))
    elif groups:
        checks.append(Check("V-Cache cores", None, "One cache group is visible."))
    cores = cpu.get("NumberOfCores") or 0
    name = str(cpu.get("Name", "")).strip()
    if "7950X3D" in name and cores < 16:
        checks.append(Check("Both core groups on", False,
                            f"Only {cores} cores show. A BIOS setting such as X3D Turbo Mode has turned one group off."))
    elif name:
        checks.append(Check("Both core groups on", True, f"{name}: {cores} cores."))

    # RAM speed
    ram = _cim("Win32_PhysicalMemory", "Speed, ConfiguredClockSpeed")
    speeds = [r.get("ConfiguredClockSpeed") or 0 for r in ram]
    if speeds:
        run = min(speeds)
        ok = run >= 6000
        checks.append(Check("RAM speed (EXPO)", ok, f"Running at {run} MT/s." + (
            "" if ok else " EXPO looks off in the BIOS; the app can't change the BIOS.")))
    return checks


def _game_mode_on() -> str:
    s = backup.start("CPU setup: Game Mode on")
    s.backup_reg(GAMEBAR_KEY, "AutoGameModeEnabled")
    wr = winapi.winreg
    hive, sub = winapi._hive(GAMEBAR_KEY)
    with wr.CreateKeyEx(hive, sub, 0, wr.KEY_SET_VALUE) as k:
        wr.SetValueEx(k, "AutoGameModeEnabled", 0, wr.REG_DWORD, 1)
    return "Game Mode is on. Backed up first; Restore puts it back."


def _balanced() -> str:
    s = backup.start("CPU setup: Balanced power plan")
    s.backup_power_plan()
    backup.set_power_plan(backup.BALANCED)
    ok = backup.active_power_plan() == backup.BALANCED
    return "Switched to Balanced." if ok else "Windows didn't switch the plan. It may need admin rights."


def summary(checks: list[Check]) -> str:
    left = [c.name for c in checks if c.ok is False]
    return "CPU setup is complete." if not left else "Still to do: " + ", ".join(left) + "."
