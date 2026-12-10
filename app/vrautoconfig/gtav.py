"""GTA V in VR with LukeRoss's R.E.A.L. mod (milestone 5b). Story mode only, Legacy edition only.

The app never downloads the mod (it's on LukeRoss's Patreon). You download the zip; the app picks it up
from Downloads (or a dropped file), checks it in quarantine, asks your OK for each DLL/ASI, backs up,
then copies it into the GTA V folder. Uninstall restores the backup session.

GTA Online uses BattlEye. The mod's DLLs must never meet BattlEye, so:
- VR launches pass -nobattleye (story mode only; BattlEye off also blocks GTA Online).
- Any normal (non-VR) launch must call before_normal_launch() first, which removes the mod.
- The mod is only installed after you tick "story mode only" (settings key "gtav_story_only_ok").

What the GUI calls:
    find()                      -> GTA V folders found by the scanner (Steam, Epic)
    edition(folder)             -> "legacy" | "enhanced" | "" ; unsupported(folder) -> reason or ""
    pickup(folder=None)         -> R.E.A.L. zips in Downloads, newest first
    quarantine(zip)             -> Mod (check .rejected); needs_ok(mod) / approve(mod) for the DLL OK step
    existing_dlls(game)         -> {name: "ours" | "unknown"} DLLs/ASIs already in the game folder
    install(mod, game)          -> message; raises on anything unsafe
    uninstall(game)             -> log lines (restores the backup session)
    mod_state(game) / is_installed(game)
    before_normal_launch(game)  -> call before ANY non-VR launch; removes the mod or raises
    launch(game)                -> starts story mode in VR without BattlEye
    WARNING                     -> show next to the install button
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from . import backup, settings, tools
from .paths import data_dir
from .uevr import downloads

LABEL = "GTA V: R.E.A.L. mod"
MARKER = ".vrac-gtav-real.json"
APP_IDS = {"legacy": 271590, "enhanced": 3240220}
NO_BATTLEYE = "-nobattleye"
OK_KEY = "gtav_story_only_ok"
REFUSED_EXT = {".exe", ".com", ".scr", ".msi", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh",
               ".lnk", ".reg", ".sys", ".rpf"}
SKIPPED_EXT = {".bat", ".cmd"}  # R.E.A.L. ships RealConfig.bat; it is never installed or run
NEEDS_OK = {".dll", ".asi"}
# Files the mod (or Script Hook V / its loader) drops; any of these means a VR mod is in the folder.
MOD_SIGNS = ("realvr.asi", "00_realvrcompat.asi", "realvr.ini")

WARNING = ("GTA V VR is story mode only. Never play GTA Online with the R.E.A.L. mod installed: GTA Online "
           "uses BattlEye anti-cheat and modded files can get your account banned. The app starts VR with "
           "BattlEye off, which also blocks GTA Online, and removes the mod before any normal launch. "
           "If you start GTA V from Steam or the Rockstar launcher yourself, uninstall the mod first.")


# ---------- finding the game ----------

def find(games=None) -> list[Path]:
    """GTA V folders from the scanner's Steam and Epic lists."""
    if games is None:
        from . import scanner
        games = scanner.steam_games() + scanner.epic_games()
    return [Path(g.path) for g in games if "grand theft auto v" in g.name.lower() and Path(g.path).is_dir()]


def edition(folder: Path) -> str:
    folder = Path(folder)
    if (folder / "GTA5_Enhanced.exe").exists() or "enhanced" in folder.name.lower():
        return "enhanced"
    return "legacy" if (folder / "GTA5.exe").exists() else ""


def unsupported(folder: Path) -> str:
    """Why the mod can't go in this folder, or "" if it can."""
    ed = edition(folder)
    if ed == "enhanced":
        return ("GTA V Enhanced isn't supported by the R.E.A.L. mod. Install GTA V Legacy (free with Enhanced "
                "on Steam) and use that copy for VR.")
    if not ed:
        return f"No GTA5.exe in {folder}, so this isn't a GTA V Legacy folder."
    return ""


# ---------- pickup and quarantine ----------

@dataclass
class Mod:
    zip: str
    folder: str = ""
    files: list[str] = field(default_factory=list)        # paths relative to the game folder
    waiting: dict[str, str] = field(default_factory=dict)  # DLL/ASI -> sha256, waiting for your OK
    skipped: list[str] = field(default_factory=list)       # .bat files that are never installed
    rejected: str = ""
    zip_sha256: str = ""


def _names(zip_path: Path) -> list[PurePosixPath]:
    with zipfile.ZipFile(zip_path) as zf:
        out = []
        for i in zf.infolist():
            if tools.is_link(i):
                raise tools.UnsafeZip(f"'{i.filename}' is a link")
            if not i.is_dir():
                out.append(tools.safe_name(i.filename))
        return out


def _base(names: list[PurePosixPath]) -> tuple[str, ...] | None:
    """The folder inside the zip that holds RealVR.asi (the mod is often zipped inside one folder)."""
    for n in sorted(names, key=lambda p: len(p.parts)):
        if n.suffix.lower() == ".asi" and "real" in n.name.lower():
            return n.parts[:-1]
    return None


def looks_like_real(zip_path: Path) -> bool:
    try:
        return _base(_names(zip_path)) is not None
    except (OSError, zipfile.BadZipFile, tools.UnsafeZip):
        return False


def pickup(folder: Path | None = None, days: int = 60) -> list[Path]:
    """R.E.A.L. zips in Downloads from the last `days` days, newest first."""
    folder = folder or downloads()
    since = time.time() - days * 86400
    try:
        zips = [p for p in folder.glob("*.zip") if p.stat().st_mtime >= since]
    except OSError:
        return []
    return [z for z in sorted(zips, key=lambda p: -p.stat().st_mtime) if looks_like_real(z)]


def quarantine(zip_path: Path) -> Mod:
    """Check every name, then unpack into the app's quarantine folder. Nothing outside it is touched."""
    m = Mod(str(zip_path))
    try:
        m.zip_sha256 = tools.sha256_file(Path(zip_path))
        names = _names(zip_path)
    except tools.UnsafeZip as e:
        m.rejected = f"Rejected: {e}."
        return m
    except (OSError, zipfile.BadZipFile) as e:
        m.rejected = f"Not a zip the app can read: {e}. If the mod came as .rar or .7z, unzip it and zip it again."
        return m
    base = _base(names)
    if base is None:
        m.rejected = "Rejected: no RealVR .asi inside, so this isn't the R.E.A.L. mod."
        return m
    for n in names:
        if n.suffix.lower() in REFUSED_EXT:
            m.rejected = f"Rejected: it contains {n.name}, a program or game archive the mod never needs."
            return m
    folder = data_dir() / "quarantine" / f"gtav-real-{m.zip_sha256[:10]}"
    raw = folder.with_name(folder.name + "-raw")
    for d in (folder, raw):
        shutil.rmtree(d, ignore_errors=True)
    raw.mkdir(parents=True)
    try:
        with zipfile.ZipFile(zip_path) as zf:
            tools.extract(zf, raw)
        shutil.copytree(raw.joinpath(*base), folder)
    except (tools.UnsafeZip, OSError, zipfile.BadZipFile) as e:
        m.rejected = f"Rejected while unpacking: {e}."
        shutil.rmtree(folder, ignore_errors=True)
        return m
    finally:
        shutil.rmtree(raw, ignore_errors=True)
    m.folder = str(folder)
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            rel = p.relative_to(folder).as_posix()
            (m.skipped if p.suffix.lower() in SKIPPED_EXT else m.files).append(rel)
    m.waiting = {f: tools.sha256_file(folder / f) for f in m.files if Path(f).suffix.lower() in NEEDS_OK}
    return m


# ---------- the DLL OK step ----------

def _approved_file() -> Path:
    return data_dir() / "gtav-approved.json"


def needs_ok(m: Mod) -> dict[str, str]:
    """DLLs and ASIs you haven't OK'd yet, or that changed since you did."""
    try:
        ok = json.loads(_approved_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        ok = {}
    return {f: h for f, h in m.waiting.items() if ok.get(f) != h}


def approve(m: Mod) -> None:
    try:
        ok = json.loads(_approved_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        ok = {}
    ok.update(m.waiting)
    _approved_file().write_text(json.dumps(ok, indent=1), encoding="utf-8")


# ---------- install / uninstall ----------

def _marker(game: Path) -> dict | None:
    try:
        return json.loads((Path(game) / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def mod_state(game: Path) -> str:
    """"ours" (the app installed it), "other" (a VR mod someone else put there) or "none"."""
    if _marker(game):
        return "ours"
    names = {p.name.lower() for p in Path(game).glob("*")} if Path(game).is_dir() else set()
    return "other" if names & set(MOD_SIGNS) else "none"


def is_installed(game: Path) -> bool:
    return mod_state(game) != "none"


def existing_dlls(game: Path) -> dict[str, str]:
    """Every DLL/ASI in the game folder's top level: "ours" if the app put that exact file there, else "unknown"."""
    mine = (_marker(game) or {}).get("hashes", {})
    out = {}
    for p in sorted(Path(game).glob("*")):
        if p.is_file() and p.suffix.lower() in NEEDS_OK:
            out[p.name] = "ours" if mine.get(p.name) == tools.sha256_file(p) else "unknown"
    return out


def install(m: Mod, game: Path) -> str:
    game = Path(game)
    if not settings.load().get(OK_KEY, False):
        raise PermissionError("Tick 'story mode only' first: " + WARNING)
    reason = unsupported(game)
    if reason:
        raise RuntimeError(reason)
    if m.rejected or not m.folder:
        raise RuntimeError(m.rejected or "This zip hasn't been checked in quarantine.")
    left = needs_ok(m)
    if left:
        raise PermissionError("These need your OK first: " + ", ".join(left))
    if mod_state(game) == "other":
        raise RuntimeError(f"A VR mod the app didn't install is already in {game}. Remove it with the tool "
                           "that installed it, then try again.")
    if mod_state(game) == "ours":
        uninstall(game)
    mine = (_marker(game) or {}).get("files", [])
    clash = [f for f in m.files if (game / f).exists() and f not in mine]
    if clash:
        raise RuntimeError("Not installed: these files are already in the game folder and the app doesn't know "
                           "them, so it won't overwrite them: " + ", ".join(clash))
    src = Path(m.folder)
    s = backup.start(LABEL)
    for f in m.files + [MARKER]:
        s.backup_file(game / f)
    for f in m.files:
        dst = game / f
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / f, dst)
    hashes = {f: tools.sha256_file(game / f) for f in m.files if "/" not in f and Path(f).suffix.lower() in NEEDS_OK}
    (game / MARKER).write_text(json.dumps({"zip": Path(m.zip).name, "zip_sha256": m.zip_sha256, "session": s.id,
                                           "installed": time.strftime("%Y-%m-%d %H:%M"), "files": m.files,
                                           "hashes": hashes}, indent=1), encoding="utf-8")
    skipped = f" Not installed: {', '.join(m.skipped)}." if m.skipped else ""
    return (f"Installed {Path(m.zip).name} into {game} ({len(m.files)} files), backed up first.{skipped} "
            "Uninstall puts the folder back.")


def uninstall(game: Path) -> list[str]:
    info = _marker(game)
    if not info:
        raise RuntimeError("The app didn't install a VR mod in this folder, so there's nothing for it to remove.")
    s = backup.load(info["session"])
    log = s.restore()
    if s.failed:
        raise RuntimeError("Some mod files couldn't be removed (is GTA V still running?): " + ", ".join(s.failed))
    return log


# ---------- launching ----------

def before_normal_launch(game: Path) -> list[str]:
    """Call before ANY non-VR launch of GTA V. Removes the app's mod; refuses if someone else's mod is there."""
    state = mod_state(game)
    if state == "ours":
        return uninstall(game)
    if state == "other":
        raise RuntimeError("A VR mod the app didn't install is in the GTA V folder. Remove it before playing "
                           "normally or online: " + WARNING)
    return []


def command(game: Path) -> list[str]:
    return [str(Path(game) / "PlayGTAV.exe"), NO_BATTLEYE]


def launch(game: Path, run=subprocess.Popen):
    """Story mode in VR, BattlEye off. Only with the app's own mod install on GTA V Legacy."""
    reason = unsupported(game)
    if reason:
        raise RuntimeError(reason)
    if mod_state(game) != "ours":
        raise RuntimeError("The R.E.A.L. mod isn't installed by the app in this folder.")
    return run(command(game), cwd=str(game))
