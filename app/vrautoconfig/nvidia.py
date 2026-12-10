"""Layer 3: an NVIDIA profile, only for the title that needs its own (EA WRC today).

It uses NVIDIA Profile Inspector's command line if NPI is installed, and writes a .nip file
holding just that game's profile. It never touches the global profile.

shortcut: untested. NPI isn't on the dev PC yet, and the driver keeps no file the app can
back up, so undo is NPI's own "Restore profile to NVIDIA defaults" on that profile.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from xml.sax.saxutils import escape

from . import winapi
from .catalog import Title
from .paths import data_dir

EXE = "nvidiaProfileInspector.exe"
# (name, setting ID, value) from the settings doc's WRC section.
SETTINGS = [("Low Latency Mode: On (max pre-rendered frames 1)", 0x007BA09E, 1),
            ("Texture filtering - Quality: Quality", 0x00CE2691, 0),
            ("Texture filtering - Negative LOD bias: Allow", 0x0019BB68, 0)]
INSTALL_NOTE = ("NVIDIA Profile Inspector isn't installed, so WRC's NVIDIA profile isn't set. Get it from "
                "github.com/Orbmu2k/nvidiaProfileInspector/releases and unzip it into "
                f"{data_dir() / 'tools' / 'nvidiaProfileInspector'}, then press Check again.")


def find_npi() -> Path | None:
    home = Path.home()
    places = [data_dir() / "tools", home / "Desktop", home / "Downloads", home / "Documents",
              Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
              Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))]
    for base in places:
        for pattern in (EXE, f"*/{EXE}", f"*/*/{EXE}"):
            try:
                for p in base.glob(pattern):
                    return p
            except OSError:
                continue
    return None


def nip_text(profile: str, exe: str) -> str:
    rows = "".join(
        f"      <ProfileSetting>\n        <SettingNameInfo>{escape(n)}</SettingNameInfo>\n"
        f"        <SettingID>{sid}</SettingID>\n        <SettingValue>{v}</SettingValue>\n"
        f"        <ValueType>Dword</ValueType>\n      </ProfileSetting>\n" for n, sid, v in SETTINGS)
    return ('<?xml version="1.0" encoding="utf-16"?>\n<ArrayOfProfile>\n  <Profile>\n'
            f"    <ProfileName>{escape(profile)}</ProfileName>\n    <Executeables>\n"
            f"      <string>{escape(exe.lower())}</string>\n    </Executeables>\n"
            f"    <Settings>\n{rows}    </Settings>\n  </Profile>\n</ArrayOfProfile>\n")


def preview(title: Title) -> list[str]:
    nv = title.extra.get("nvidia")
    if not nv:
        return []
    head = f"NVIDIA profile '{nv['profile']}' ({nv['exe']}), not the global profile:"
    return [head] + [f"  • {n}" for n, _, _ in SETTINGS] + ([] if find_npi() else [INSTALL_NOTE])


def apply(title: Title) -> str:
    nv = title.extra.get("nvidia")
    if not nv:
        return ""
    npi = find_npi()
    if not npi:
        raise RuntimeError(INSTALL_NOTE)
    nip = data_dir() / "nvidia" / f"{title.id}.nip"
    nip.parent.mkdir(parents=True, exist_ok=True)
    nip.write_text(nip_text(nv["profile"], nv["exe"]), encoding="utf-16")
    r = subprocess.run([str(npi), "-silentImport", str(nip)], capture_output=True, timeout=60,
                       creationflags=winapi.NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError(f"NVIDIA Profile Inspector returned {r.returncode}. Nothing else was changed.")
    return (f"Imported the '{nv['profile']}' profile with NPI. To undo: open NPI, pick that profile and press "
            "'Restore profile to NVIDIA defaults'.")
