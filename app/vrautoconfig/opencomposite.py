"""OpenComposite's openvr_api.dll, placed per game, never system-wide.

The app keeps one pinned OpenComposite build in its data folder. Before every
launch it checks each OpenComposite sim's DLL and puts it back if a game update
replaced it. It never overwrites a DLL it doesn't recognise.
"""
from __future__ import annotations

import hashlib
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import backup
from .paths import data_dir

DLL = "openvr_api.dll"
ORIGINAL = "openvr_api_original.dll"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# Wrappers that also call themselves openvr_api.dll. Any of these makes a DLL "unknown": never touched.
WRAPPER_MARKERS = (b"vrperfkit", b"openvr-fsr", b"openvr_fsr", b"fholger", b"fidelityfx", b"openvr_mod",
                   b"image scaling")


def version_field(data: bytes, key: str) -> str:
    """A value (CompanyName, ProductName...) from the DLL's version resource, read straight from the bytes."""
    i = data.find(key.encode("utf-16-le") + b"\0\0")
    if i < 0:
        return ""
    i += len(key) * 2 + 2
    while i < len(data) - 1 and data[i:i + 2] == b"\0\0":  # padding to the value
        i += 2
    end = i
    while end < len(data) - 1 and data[end:end + 2] != b"\0\0":
        end += 2
    return data[i:end].decode("utf-16-le", errors="replace")


def signer_blob(data: bytes) -> bytes:
    """The PE's Authenticode certificate table (the security data directory), or b''."""
    try:
        pe = int.from_bytes(data[0x3C:0x40], "little")
        opt = pe + 24
        magic = int.from_bytes(data[opt:opt + 2], "little")
        dirs = opt + (112 if magic == 0x20B else 96)
        off = int.from_bytes(data[dirs + 32:dirs + 36], "little")
        size = int.from_bytes(data[dirs + 36:dirs + 40], "little")
    except (ValueError, IndexError):
        return b""
    return data[off:off + size] if data[pe:pe + 4] == b"PE\0\0" and off and size else b""


def identify(path: Path) -> str:
    """'opencomposite', 'valve' or 'unknown'. Valve's only if its version resource or its code-signing
    certificate names Valve (Valve's own openvr_api.dll has no version info, but is signed by Valve)
    and it carries no wrapper marker (OpenVR-FSR, vrperfkit...); anything else is left alone."""
    try:
        data = path.read_bytes()
    except OSError:
        return "missing"
    if b"OpenComposite" in data or b"opencomposite" in data:
        return "opencomposite"
    low = data.lower()
    if any(m in low for m in WRAPPER_MARKERS):
        return "unknown"
    if "valve" in (version_field(data, "CompanyName") + version_field(data, "ProductName")).lower() \
            or b"Valve" in signer_blob(data):
        return "valve"
    return "unknown"


# ---------- the pinned build ----------

def pinned_dir() -> Path:
    d = data_dir() / "opencomposite"
    d.mkdir(parents=True, exist_ok=True)
    return d


def pinned() -> Path | None:
    p = pinned_dir() / DLL
    return p if p.exists() else None


def pin_from(source: Path) -> str:
    """Take a 64-bit OpenComposite DLL (a file, or a folder holding one) as the pinned build."""
    source = Path(source)
    if source.is_dir():
        cands = [p for p in source.rglob(DLL) if identify(p) == "opencomposite"]
        cands.sort(key=lambda p: ("x64" not in str(p).lower() and "64" not in p.parent.name, -p.stat().st_mtime))
        if not cands:  # the OpenComposite launcher ships the same DLL as Runtime\bin\vrclient_x64.dll
            cands = [p for p in source.rglob("vrclient_x64.dll") if identify(p) == "opencomposite"]
        if not cands:
            raise ValueError(f"No OpenComposite {DLL} found in {source}.")
        source = cands[0]
    if identify(source) != "opencomposite":
        raise ValueError(f"{source} isn't an OpenComposite DLL.")
    if source.read_bytes()[:2] != b"MZ" or not _is_64bit(source):
        raise ValueError(f"{source} isn't a 64-bit DLL.")
    old = pinned()
    if old:  # keep the previous build, as the plan asks
        shutil.copy2(old, pinned_dir() / "openvr_api.previous.dll")
    shutil.copy2(source, pinned_dir() / DLL)
    (pinned_dir() / "source.txt").write_text(f"{source}\nsha256 {sha256(source)}\n", encoding="utf-8")
    return f"Pinned OpenComposite from {source}."


def _is_64bit(path: Path) -> bool:
    data = path.read_bytes()[:4096]
    pe = int.from_bytes(data[0x3C:0x40], "little")
    return data[pe:pe + 4] == b"PE\0\0" and int.from_bytes(data[pe + 4:pe + 6], "little") == 0x8664


# ---------- per game ----------

@dataclass
class DllState:
    folder: Path
    state: str      # "ok", "missing", "valve", "old-opencomposite", "unknown", "no-pinned"
    detail: str


def check(folder: Path) -> DllState:
    target = folder / DLL
    pin = pinned()
    kind = identify(target)
    if not pin:
        return DllState(folder, "no-pinned", "No OpenComposite build chosen yet.")
    if kind == "opencomposite":
        if sha256(target) == sha256(pin):
            return DllState(folder, "ok", "OpenComposite is in place.")
        return DllState(folder, "old-opencomposite", "A different OpenComposite build is in place.")
    if kind == "valve":
        return DllState(folder, "valve", "SteamVR's original DLL is there (a game update may have put it back).")
    if kind == "missing":
        return DllState(folder, "missing", "No openvr_api.dll in the folder.")
    return DllState(folder, "unknown", "An openvr_api.dll the app doesn't recognise is there, so it won't touch it.")


def install(folder: Path, title: str) -> str:
    st = check(folder)
    if st.state == "ok":
        return st.detail
    if st.state in ("no-pinned", "unknown"):
        raise ValueError(st.detail)
    target, original = folder / DLL, folder / ORIGINAL
    s = backup.start(f"{title}: OpenComposite DLL")
    s.backup_file(target)
    if st.state == "valve":
        s.backup_file(original)
        shutil.copy2(target, original)  # keep Valve's DLL beside it, like the guides do
    shutil.copy2(pinned(), target)
    if check(folder).state != "ok":
        raise RuntimeError("The DLL didn't verify after copying. Restore the backup session to undo.")
    return f"OpenComposite placed in {folder}. Backed up first."
