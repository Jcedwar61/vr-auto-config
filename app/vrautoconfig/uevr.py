"""UEVR profiles and injection through Chihuahua (MIT). UEVR itself is never bundled.

1. Find profile: opens the game's search page on uevr-profiles.com, PCVR Central, Nexus Mods and
   GitHub. No scraping: you pick and download. shortcut: one click per game to download;
   upgrade when a profile site provides a feed.
2. Pickup: profile zips in your Downloads folder, or dropped on the window.
3. Quarantine: each zip unpacks into the app's quarantine folder first. A path that escapes the
   folder, a link, or any .exe/.bat/.cmd/.ps1/.vbs (and the like) rejects the whole zip.
   DLLs in plugins\\ and Lua in scripts\\ wait for your OK, and are asked about again if they change.
   DLLs or Lua anywhere else are rejected.
4. Install: backs up, then replaces the whole %APPDATA%\\UnrealVRMod\\<exe name> folder. Never merges.
   A folder the app didn't install is only replaced after you say so. The zip itself is never
   renamed, moved or edited.
5. Build: recorded per game. From the profile's notes when they say; otherwise "unknown", which
   tries the nightly first, with stable as the fallback.
6. Launch: `chihuahua.exe "<game exe>" --delay N --runtime OpenXR --uevr-build Nightly|Release`.
   Anti-cheat games are blocked. After a crash the delay goes up and it retries once.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import urllib.parse
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from . import backup, scanner, settings, tools, winapi
from .paths import data_dir

REFUSED_EXT = {".exe", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".scr",
               ".com", ".msi", ".msp", ".lnk", ".hta", ".cpl", ".reg", ".jar", ".sys", ".pif"}
WAIT_FOR_OK = {".dll": "plugins", ".lua": "scripts"}
PROFILE_MARKERS = {"config.txt", "cvars_standard.txt", "cvars_data.txt"}
PROFILE_DIRS = {"uobjecthook", "plugins", "scripts"}
MARKER = ".vrac-profile.json"
CRASHY_OVERLAYS = {"rtss": "RivaTuner", "razer synapse": "Razer", "razercentralservice": "Razer",
                   "overwolf": "Overwolf"}


def profiles_root() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "UnrealVRMod"


def search_urls(game: str) -> dict[str, str]:
    q = urllib.parse.quote_plus(game)
    return {"uevr-profiles.com": f"https://uevr-profiles.com/?s={q}",
            "PCVR Central": f"https://pcvrcentral.com/mods?search={q}",
            "Nexus Mods": f"https://www.nexusmods.com/search/?gsearch={q}+uevr&gsearchtype=mods",
            "GitHub": f"https://github.com/search?q={urllib.parse.quote_plus(game + ' uevr')}&type=repositories"}


# ---------- quarantine ----------

@dataclass
class Quarantined:
    zip: str
    folder: str = ""
    files: list[str] = field(default_factory=list)       # paths inside the profile
    waiting: dict[str, str] = field(default_factory=dict)  # DLL/Lua path -> sha256, waiting for your OK
    rejected: str = ""
    notes: str = ""
    zip_sha256: str = ""


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _profile_base(names: list[PurePosixPath]) -> tuple[str, ...]:
    """Profiles are often zipped inside one folder; find the folder that holds config.txt and friends."""
    for n in sorted(names, key=lambda p: len(p.parts)):
        if n.name.lower() in PROFILE_MARKERS or (len(n.parts) > 1 and n.parts[-2].lower() in PROFILE_DIRS):
            return n.parts[:-1] if n.name.lower() in PROFILE_MARKERS else n.parts[:-2]
    return ()


def looks_like_profile(zip_path: Path) -> bool:
    try:
        with zipfile.ZipFile(zip_path) as zf:
            return any(PurePosixPath(n.replace("\\", "/")).name.lower() in PROFILE_MARKERS for n in zf.namelist())
    except (OSError, zipfile.BadZipFile):
        return False


def inspect(zip_path: Path) -> Quarantined:
    """Check every name in the zip before anything is unpacked."""
    q = Quarantined(str(zip_path))
    try:
        q.zip_sha256 = tools.sha256_file(Path(zip_path))
        with zipfile.ZipFile(zip_path) as zf:
            infos = [i for i in zf.infolist() if not i.is_dir()]
            names = []
            for i in infos:
                p = tools.safe_name(i.filename)
                if tools.is_link(i):
                    raise tools.UnsafeZip(f"'{i.filename}' is a link")
                names.append(p)
    except tools.UnsafeZip as e:
        q.rejected = f"Rejected: {e}."
        return q
    except (OSError, zipfile.BadZipFile) as e:
        q.rejected = f"Not a zip the app can read: {e}."
        return q
    base = _profile_base(names)
    if not base and not any(n.name.lower() in PROFILE_MARKERS for n in names):
        q.notes = "No config.txt found, so this may not be a UEVR profile."
    for n in names:
        rel = PurePosixPath(*n.parts[len(base):]) if n.parts[:len(base)] == base and len(n.parts) > len(base) else n
        ext = rel.suffix.lower()
        if ext in REFUSED_EXT:
            q.rejected = f"Rejected: it contains a program or script ({rel}). Profiles never need one."
            return q
        if ext in WAIT_FOR_OK:
            if len(rel.parts) < 2 or rel.parts[0].lower() != WAIT_FOR_OK[ext]:
                q.rejected = f"Rejected: {rel} is a {ext} outside {WAIT_FOR_OK[ext]}\\, where profiles never put one."
                return q
        q.files.append(str(rel))
    return q


def quarantine(zip_path: Path) -> Quarantined:
    """inspect(), then unpack into the quarantine folder. Nothing outside it is touched."""
    q = inspect(zip_path)
    if q.rejected:
        return q
    folder = data_dir() / "quarantine" / f"{_norm(Path(zip_path).stem)[:40]}-{q.zip_sha256[:10]}"
    raw = folder.with_name(folder.name + "-raw")
    for d in (folder, raw):
        shutil.rmtree(d, ignore_errors=True)
    raw.mkdir(parents=True)
    try:
        with zipfile.ZipFile(zip_path) as zf:
            tools.extract(zf, raw)
        names = [PurePosixPath(p.relative_to(raw).as_posix()) for p in raw.rglob("*") if p.is_file()]
        base = raw.joinpath(*_profile_base(names))
        shutil.copytree(base, folder)
    except (tools.UnsafeZip, OSError, zipfile.BadZipFile) as e:
        q.rejected = f"Rejected while unpacking: {e}."
        shutil.rmtree(folder, ignore_errors=True)
        return q
    finally:
        shutil.rmtree(raw, ignore_errors=True)
    q.folder = str(folder)
    q.files = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    q.waiting = {f: tools.sha256_file(folder / f) for f in q.files if Path(f).suffix.lower() in WAIT_FOR_OK}
    return q


# ---------- approvals for DLLs and Lua ----------

def _approved_file() -> Path:
    return data_dir() / "uevr-approved.json"


def _approved() -> dict:
    try:
        return json.loads(_approved_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def needs_ok(stem: str, q: Quarantined) -> dict[str, str]:
    """The DLLs and Lua scripts you haven't OK'd for this game yet, or that changed since you did."""
    ok = _approved().get(stem.lower(), {})
    return {f: h for f, h in q.waiting.items() if ok.get(f) != h}


def approve(stem: str, q: Quarantined) -> None:
    d = _approved()
    d.setdefault(stem.lower(), {}).update(q.waiting)
    _approved_file().write_text(json.dumps(d, indent=1), encoding="utf-8")


# ---------- install ----------

class ForeignProfile(Exception):
    pass


def installed_info(stem: str) -> dict | None:
    try:
        return json.loads((profiles_root() / stem / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def install(q: Quarantined, stem: str, game: str = "", replace_foreign: bool = False) -> str:
    if q.rejected or not q.folder:
        raise RuntimeError(q.rejected or "This zip hasn't been unpacked into quarantine.")
    left = needs_ok(stem, q)
    if left:
        raise PermissionError("These need your OK first: " + ", ".join(left))
    target = profiles_root() / stem
    old = [p for p in target.rglob("*") if p.is_file()] if target.is_dir() else []
    if old and not installed_info(stem) and not replace_foreign:
        raise ForeignProfile(f"{target} already has a profile the app didn't install (yours, or another UEVR "
                             "manager's). It's only replaced if you say so, and it's backed up first.")
    src = Path(q.folder)
    s = backup.start(f"UEVR profile: {game or stem}")
    for p in old:
        s.backup_file(p)
    for f in q.files + [MARKER]:
        s.backup_file(target / f)
    for p in old:  # replace the whole folder, never merge
        p.unlink()
    for f in q.files:
        dst = target / f
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / f, dst)
    (target / MARKER).write_text(json.dumps({"zip": Path(q.zip).name, "zip_sha256": q.zip_sha256, "game": game,
                                             "installed": time.strftime("%Y-%m-%d %H:%M"),
                                             "files": len(q.files)}, indent=1), encoding="utf-8")
    note = guess_build(src)
    set_build(stem, *note)
    set_pick(stem, Path(q.zip))
    return (f"Installed {Path(q.zip).name} for {game or stem} ({len(q.files)} files). The old folder is backed "
            f"up; Restore puts it back. UEVR build: {note[0]}" + (" (from the profile's notes)." if note[1] else
                                                                   " (unknown: nightly first, stable if it fails)."))


# ---------- Downloads pickup ----------

def downloads() -> Path:
    if winapi.IS_WINDOWS:
        v = winapi.reg_get(r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
                           "{374DE290-123F-4565-9164-39C4925E467B}")
        if v:
            return Path(os.path.expandvars(str(v)))
    return Path.home() / "Downloads"


def pickup(games: list[tuple[str, str]], folder: Path | None = None, days: int = 30) -> list[tuple[Path, str]]:
    """Profile zips in Downloads from the last `days` days: (zip, exe stem it matches or "")."""
    folder = folder or downloads()
    out = []
    since = time.time() - days * 86400
    keys = [(_norm(name), _norm(stem.replace("-Win64-Shipping", "").replace("-WinGDK-Shipping", "")), stem)
            for name, stem in games]
    try:
        zips = [p for p in folder.glob("*.zip") if p.stat().st_mtime >= since]
    except OSError:
        return []
    for z in sorted(zips, key=lambda p: -p.stat().st_mtime):
        if not looks_like_profile(z):
            continue
        n = _norm(z.stem)
        match = next((stem for name, short, stem in keys if (name and name in n) or (len(short) > 3 and short in n)), "")
        out.append((z, match))
    return out


# ---------- the UEVR build per game ----------

def _builds_file() -> Path:
    return data_dir() / "uevr-builds.json"


def builds() -> dict:
    try:
        return json.loads(_builds_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def set_build(stem: str, build: str, known: bool, delay: int | None = None) -> None:
    d = builds()
    rec = d.setdefault(stem.lower(), {"delay": 20})
    rec.update(build=build, known=known)
    if delay is not None:
        rec["delay"] = delay
    _builds_file().write_text(json.dumps(d, indent=1), encoding="utf-8")


def build_for(stem: str) -> dict:
    return builds().get(stem.lower(), {"build": "Nightly", "known": False, "delay": 20})


def guess_build(folder: Path) -> tuple[str, bool]:
    """Read the profile's own notes (readme files, not UEVR's settings) for which build it wants."""
    for p in folder.rglob("*"):
        if p.suffix.lower() not in (".txt", ".md") or p.name.lower() in PROFILE_MARKERS:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace").lower()[:20000]
        except OSError:
            continue
        if "nightly" in text:
            return "Nightly", True
        if re.search(r"\b(stable|release)\b.{0,20}\buevr\b|\buevr\b.{0,20}\b(stable|1\.0\d?)\b", text):
            return "Release", True
    return "Nightly", False


# ---------- launch through Chihuahua ----------

def blocked_reason(found) -> str:
    if getattr(found, "rating", "") == "Blocked" or getattr(found, "anti_cheat", None):
        return f"{found.name} is blocked: {found.reason or 'anti-cheat'}. UEVR is never injected into it."
    return ""


def warnings(procs: set[str]) -> list[str]:
    seen = sorted({v for k, v in CRASHY_OVERLAYS.items() if any(p.startswith(k) for p in procs)})
    out = [f"{name} is running. Its overlay is known to crash UEVR games; close it first." for name in seen]
    out.append("If Windows HDR is on, turn it off for UEVR games: it can wash out or crash the injected view.")
    return out


def command(chihuahua: str, game_exe: str, delay: int, build: str, steam_app_id: int = 0,
            runtime: str = "OpenXR", nohmd: bool = False, attach: bool = False) -> list[str]:
    cmd = [chihuahua, game_exe, "--delay", str(delay), "--runtime", runtime, "--uevr-build", build]
    if attach:
        # Chihuahua always starts something, then waits for the game's process. For a game that's
        # already running, it starts a no-op instead of a second copy of the game, then injects.
        return cmd + ["--launch-cmd", "cmd.exe", "--launch-args", "/c exit"]
    if steam_app_id:
        cmd += ["--launch-cmd", f"steam://rungameid/{steam_app_id}"]
    if nohmd:
        cmd += ["--launch-args", "-nohmd"]
    return cmd


def has_own_vr_plugin(game_root: str) -> bool:
    """Games that ship Unreal's own VR plugins get -nohmd (Chihuahua nullifies those plugins too)."""
    root = Path(game_root)
    for pat in ("Engine/Plugins/Runtime/OpenXR", "Engine/Plugins/Runtime/Steam/SteamVR", "Engine/Plugins/Runtime/Oculus*"):
        if any(root.glob(pat)):
            return True
    return False


def launch(found, run=subprocess.run, chihuahua: str | None = None, retry: bool = True, attach: bool = False) -> str:
    """Start the game through Chihuahua and inject. Waits for Chihuahua to finish (run this off the UI thread).
    attach=True injects into the game that's already running: one try, a short delay, nothing saved."""
    why = blocked_reason(found)
    if why:
        raise PermissionError(why)
    stem = Path(found.exe).stem
    exe = chihuahua or tools.chihuahua_exe()
    rec = build_for(stem)
    tries = [rec["build"]] + (["Release"] if rec["build"] == "Nightly" and not rec.get("known") and not attach else [])
    delay = ATTACH_DELAY if attach else int(rec.get("delay", 20))
    msgs = []
    for i, build in enumerate(tries):
        for attempt in range(2 if retry and not attach else 1):
            cmd = command(exe, found.exe, delay, build, found.steam_app_id,
                          nohmd=not attach and has_own_vr_plugin(found.path), attach=attach)
            r = run(cmd, creationflags=winapi.NO_WINDOW, capture_output=True)
            if r.returncode == 0:
                set_build(stem, build, rec.get("known", False) or i > 0, None if attach else delay)
                return " ".join(msgs + [f"Injected UEVR ({build}, {delay} s delay) through Chihuahua."])
            delay += 15  # after a crash: a longer wait, then one retry
            msgs.append(f"{build} with {delay - 15} s delay failed.")
    if attach:
        return " ".join(msgs + ["Injection didn't work. Try Launch from the UEVR tab, which waits longer."])
    set_build(stem, rec["build"], rec.get("known", False), delay)
    return " ".join(msgs + ["Injection didn't work. Try the injector by hand, or another profile."])


# ---------- inject hotkey: the game in front, already running ----------

ATTACH_DELAY = 3


def foreground_exe() -> str:
    """Full path of the exe that owns the window in front, or "" (not Windows, or no access)."""
    if not winapi.IS_WINDOWS:
        return ""
    import ctypes
    from ctypes import wintypes
    user32, k32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    k32.OpenProcess.restype = wintypes.HANDLE
    hwnd = user32.GetForegroundWindow()
    pid = wintypes.DWORD()
    if not hwnd or not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)) or not pid.value:
        return ""
    h = k32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        ok = k32.QueryFullProcessImageNameW(wintypes.HANDLE(h), 0, buf, ctypes.byref(n))
        return buf.value if ok else ""
    finally:
        k32.CloseHandle(wintypes.HANDLE(h))


def found_for_exe(exe: str):
    """The scanner's view of a running exe: the last scan's entry, else rated fresh (anti-cheat included).
    Raises PermissionError with a plain reason for sims, native VR games and non-Unreal games."""
    if not exe:
        raise PermissionError("Couldn't tell which game is in front. Click into the game, then press the hotkey.")
    key = os.path.normcase(os.path.normpath(exe))
    last = scanner.load_last()
    if last:
        for f in last.uevr:
            if f.exe and os.path.normcase(os.path.normpath(f.exe)) == key:
                return f
        for f in last.sims + last.native_vr:
            if f.path and key.startswith(os.path.normcase(os.path.normpath(f.path)) + os.sep):
                raise PermissionError(f"{f.name} has its own VR, so UEVR isn't injected into it.")
    if not scanner.SHIPPING.match(Path(exe).name):
        raise PermissionError(f"{Path(exe).name} isn't an Unreal game, so UEVR can't be injected into it.")
    root = scanner._game_root(str(Path(exe).parent), exe)
    return scanner._rate_unreal(scanner.Game(Path(root).name, root, "Running"), exe,
                                {p.name.lower() for p in profiles_root().glob("*")}, {})


def inject_foreground(run=subprocess.run, chihuahua: str | None = None, exe: str | None = None) -> str:
    """For the hotkey: inject UEVR into the running game in front, through the same checks as Launch.
    GUI: call off the UI thread (it waits for Chihuahua); a PermissionError's text is the refusal to show."""
    found = found_for_exe(foreground_exe() if exe is None else exe)
    return launch(found, run, chihuahua, retry=False, attach=True)


# ---------- Flat2VR Discord ----------

# flat2vr.com redirects to this invite (checked Dec 9, 2026).
FLAT2VR_URL = "https://discord.com/invite/ZFSCSDe"


def flat2vr_url() -> str:
    """GUI: the "Open thread" button opens this; then the usual pickup() finds the zip in Downloads."""
    return settings.load().get("flat2vr_url") or FLAT2VR_URL


# ---------- profile variants: several zips for one game ----------

def _picks_file() -> Path:
    return data_dir() / "uevr-picks.json"


def picks() -> dict:
    try:
        return json.loads(_picks_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def set_pick(stem: str, zip_path: Path) -> None:
    d = picks()
    d[stem.lower()] = Path(zip_path).name
    _picks_file().write_text(json.dumps(d, indent=1), encoding="utf-8")


def _source(zip_path: Path) -> str:
    """Where Windows says the file came from (its Zone.Identifier note, read only)."""
    try:
        text = Path(str(zip_path) + ":Zone.Identifier").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    urls = dict(re.findall(r"^(ReferrerUrl|HostUrl)=(\S+)", text, re.M))
    url = urls.get("ReferrerUrl") or urls.get("HostUrl") or ""
    return urllib.parse.urlparse(url).netloc.removeprefix("www.")


def _author(zip_path: Path) -> str:
    try:
        with zipfile.ZipFile(zip_path) as zf:
            comment = zf.comment.decode("utf-8", errors="replace").strip()
    except (OSError, zipfile.BadZipFile):
        comment = ""
    m = re.search(r"\b(?:author|by)\b\s*[:=]?\s*([^\r\n,;]{2,40})", comment, re.I) or \
        re.search(r"(?:^|[ _.-])by[ _.-]+([A-Za-z0-9][A-Za-z0-9 ]{1,30}?)(?:[ _.-]+v?\d|$)", zip_path.stem, re.I)
    return m.group(1).strip() if m else ""


def variants(name: str, stem: str, folder: Path | None = None, days: int = 30) -> list[dict]:
    """GUI: every profile zip for this game, newest first, as {zip, author, source, date, picked}.
    Show the list, call set_pick(stem, zip) for the choice, then chosen_zip() -> quarantine() -> install()."""
    pick = picks().get(stem.lower())
    out = []
    for z, match in pickup([(name, stem)], folder, days):
        if match != stem:
            continue
        out.append({"zip": z, "author": _author(z) or "unknown", "source": _source(z) or "unknown",
                    "date": time.strftime("%Y-%m-%d", time.localtime(z.stat().st_mtime)), "picked": z.name == pick})
    return out


def chosen_zip(name: str, stem: str, folder: Path | None = None, days: int = 30) -> Path | None:
    """The zip to install: your pick if it's still there, else the newest."""
    v = variants(name, stem, folder, days)
    return next((x["zip"] for x in v if x["picked"]), v[0]["zip"] if v else None)


# ---------- auto-tune: UEVR's resolution scale ----------

SCALE_KEY = "OpenXR_ResolutionScale"   # UEVR's src/mods/vr/runtimes/OpenXR.hpp: 0.1 to 3.0, default 1.0
SCALE_MIN, SCALE_MAX = 0.1, 3.0


def config_path(stem: str) -> Path:
    return profiles_root() / stem / "config.txt"


def read_scale(stem: str) -> float:
    try:
        m = re.search(rf"^{SCALE_KEY}=([\d.]+)", config_path(stem).read_text(encoding="utf-8", errors="replace"), re.M)
        return float(m.group(1)) if m else 1.0
    except (OSError, ValueError):
        return 1.0


def write_scale(stem: str, scale: float, session) -> None:
    """Back up config.txt into session, then change only the resolution-scale line."""
    p = config_path(stem)
    scale = min(SCALE_MAX, max(SCALE_MIN, round(float(scale), 2)))
    session.backup_file(p)
    raw = p.read_bytes().decode("utf-8", errors="replace") if p.exists() else ""
    nl = "\r\n" if "\r\n" in raw else "\n"
    line = f"{SCALE_KEY}={scale:.6f}"
    new, n = re.subn(rf"^{SCALE_KEY}=[^\r\n]*", line, raw, count=1, flags=re.M)
    if not n:
        new = raw + ("" if not raw or raw.endswith("\n") else nl) + line + nl
    p.write_bytes(new.encode("utf-8"))
