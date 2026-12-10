"""The scanner: finds installed games and sorts them into sims, native VR games
and UEVR candidates. It reads folder and file names only, plus each Unreal
game's .exe to find its engine version. Results that cost time are cached.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import winapi
from .catalog import Title
from .paths import data_dir

# ---------- what a found game looks like ----------


@dataclass
class Game:
    name: str
    path: str
    source: str                 # Steam, Epic, GOG, Installed programs, Drive scan
    steam_app_id: int = 0


@dataclass
class Found:
    name: str
    path: str
    source: str
    group: str                  # "sim", "native-vr", "uevr", "other"
    title_id: str = ""
    steam_app_id: int = 0
    vr: str = ""                # "yes", "vr-only", "possible", ""
    exe: str = ""
    engine: str = ""            # e.g. "4.27", "5.3", "" if unknown
    rating: str = ""            # UEVR rating
    reason: str = ""
    anti_cheat: list[str] = field(default_factory=list)


@dataclass
class ScanResult:
    sims: list[Found]
    native_vr: list[Found]
    uevr: list[Found]
    other_count: int
    missing_sims: list[str]
    notes: list[str]

    def to_json(self) -> str:
        return json.dumps({k: ([asdict(x) for x in v] if isinstance(v, list) and v and isinstance(v[0], Found) else v)
                           for k, v in self.__dict__.items()}, indent=1)


# ---------- launchers ----------

def _vdf_values(text: str, key: str) -> list[str]:
    return [m.replace("\\\\", "\\") for m in re.findall(rf'"{key}"\s+"(.*?)"', text)]


def steam_games(steam_root: str | None = None) -> list[Game]:
    root = steam_root or (winapi.reg_get(r"HKCU\Software\Valve\Steam", "SteamPath") or "").replace("/", "\\")
    if not root or not os.path.isdir(root):
        return []
    libs = [root]
    lf = Path(root) / "steamapps" / "libraryfolders.vdf"
    if lf.exists():
        libs = _vdf_values(lf.read_text(encoding="utf-8", errors="replace"), "path") or libs
    games = []
    for lib in dict.fromkeys(libs):
        for acf in sorted((Path(lib) / "steamapps").glob("appmanifest_*.acf")):
            t = acf.read_text(encoding="utf-8", errors="replace")
            appid = (_vdf_values(t, "appid") or ["0"])[0]
            name = (_vdf_values(t, "name") or [acf.stem])[0]
            inst = (_vdf_values(t, "installdir") or [""])[0]
            if inst:
                games.append(Game(name, str(Path(lib) / "steamapps" / "common" / inst), "Steam",
                                  int(appid) if appid.isdigit() else 0))
    return games


def epic_games(manifests: str | None = None) -> list[Game]:
    d = Path(manifests or Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests")
    games = []
    for f in d.glob("*.item") if d.is_dir() else []:
        try:
            j = json.loads(f.read_text(encoding="utf-8", errors="replace"))
        except ValueError:
            continue
        if j.get("InstallLocation"):
            games.append(Game(j.get("DisplayName", f.stem), j["InstallLocation"], "Epic"))
    return games


def gog_games() -> list[Game]:
    base = r"HKLM\SOFTWARE\WOW6432Node\GOG.com\Games"
    games = []
    for k in winapi.reg_subkeys(base):
        v = winapi.reg_values(base + "\\" + k)
        if v.get("path"):
            games.append(Game(v.get("gameName", k), v["path"], "GOG"))
    return games


def installed_programs() -> list[Game]:
    games = []
    for base in (r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
                 r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
                 r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"):
        for k in winapi.reg_subkeys(base):
            v = winapi.reg_values(base + "\\" + k)
            loc = str(v.get("InstallLocation") or "").strip('" ')
            if v.get("DisplayName") and loc and os.path.isdir(loc):
                games.append(Game(v["DisplayName"], loc, "Installed programs"))
    return games


def launcher_games() -> list[Game]:
    return steam_games() + epic_games() + gog_games()


def xbox_games(drives: list[str]) -> list[Game]:
    """Xbox / Game Pass installs: <drive>\\XboxGames\\<Game>\\Content, plus WindowsApps where
    Windows lets us list it (usually it doesn't). Both are marked "can't inject" when sorted."""
    games = []
    for d in drives:
        for base in (Path(d) / "XboxGames", Path(d) / "Program Files" / "WindowsApps"):
            try:
                kids = [p for p in base.iterdir() if p.is_dir()]
            except OSError:
                continue
            for p in kids:
                content = p / "Content"
                if (content / "MicrosoftGame.config").is_file() or (base.name == "XboxGames" and content.is_dir()):
                    games.append(Game(p.name.split("_")[0], str(p), "Xbox"))
    return games


def pimax_games(folder: str | None = None) -> list[Game]:
    """Pimax Play's game list: %APPDATA%\\Pimax\\manifest\\*.json. Only entries that point at a
    local .exe; Steam entries (steam:// routes) are already found through Steam."""
    d = Path(folder or Path(os.environ.get("APPDATA", "")) / "Pimax" / "manifest")
    games = []
    for f in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            j = json.loads(f.read_text(encoding="utf-8", errors="replace"))
        except ValueError:
            continue
        route = str(j.get("route") or "")
        if route.lower().endswith(".exe") and os.path.isfile(route):
            games.append(Game(j.get("name") or Path(route).stem, str(Path(route).parent), "Pimax Play"))
    return games


# ---------- drive scan ----------

SKIP_DIRS = {
    "windows", "$recycle.bin", "system volume information", "programdata", "recovery", "perflogs",
    "steamapps", "node_modules", ".git", "appdata", "windows kits", "microsoft sdks", "msocache",
    "config.msi", "intel", "amd", "nvidia", "nvidia corporation", "common files", "windowspowershell",
    "microsoft", "microsoft office", "windows defender", "windowsapps", "drivers", "$windows.~ws",
    "epic online services", "xboxgames",  # Xbox games come from xbox_games()
}
VR_DLLS = {"openvr_api.dll", "openxr_loader.dll"}
# Epic's overlay and the Unreal Engine's own helper programs have Shipping names but aren't games.
SHIPPING = re.compile(r"^(?!(EOSOverlayRenderer|BootstrapPackagedGame|UnrealGame|CrashReportClient)-).*-(Win64|WinGDK)-Shipping\.exe$", re.I)


def walk_drives(roots: list[str], catalog_exes: set[str], max_depth: int = 6,
                old: dict | None = None, new: dict | None = None) -> list[Game]:
    """Find game folders outside launchers by file names only.
    Incremental: `old` is the last scan's index (folder -> [mtime, subfolders, [name, root] or None]).
    A folder whose modified time hasn't changed is taken from it without listing. `new` gets this scan's index."""
    hits: dict[str, Game] = {}
    old = old or {}
    stack = [(r, 0) for r in roots]
    while stack:
        d, depth = stack.pop()
        try:
            mtime = os.stat(d).st_mtime
        except OSError:
            continue
        prev = old.get(d)
        if prev and prev[0] == mtime:
            subdirs, hit = prev[1], prev[2]
        else:
            subdirs, hit = _list_folder(d, catalog_exes)
            if subdirs is None:
                continue
        if new is not None:
            new[d] = [mtime, subdirs, hit]
        if hit:
            hits.setdefault(hit[1].lower(), Game(hit[0], hit[1], "Drive scan"))
        if depth < max_depth:
            stack += [(os.path.join(d, s), depth + 1) for s in subdirs]
    return list(hits.values())


def _list_folder(d: str, catalog_exes: set[str]):
    """(subfolders to walk, [name, root] or None); (None, None) if the folder can't be read."""
    try:
        entries = list(os.scandir(d))
    except OSError:
        return None, None
    names = {e.name.lower() for e in entries if e.is_file(follow_symlinks=False)}
    if "steam.exe" in names:
        return [], None  # the Steam client: its games come from the library files
    if os.path.isfile(os.path.join(d, "Engine", "Build", "Build.version")):
        return [], None  # an Unreal Engine install (for making games), not a game
    hit = None
    exe_hit = next((e.name for e in entries if e.is_file(follow_symlinks=False) and
                    (SHIPPING.search(e.name) or e.name.lower() in catalog_exes)), None)
    if exe_hit or names & VR_DLLS:
        root = _game_root(d, exe_hit)
        # Unity games: name from <Name>_Data rather than the install folder
        below = Path(d).parts[len(Path(root).parts):]
        hit = [below[0][:-5] if below and below[0].lower().endswith("_data") else Path(root).name, root]
    subdirs = [e.name for e in entries if e.is_dir(follow_symlinks=False)
               and e.name.lower() not in SKIP_DIRS and not e.name.startswith(".")]
    return subdirs, hit


def _game_root(folder: str, exe: str | None) -> str:
    p = Path(folder)
    parts = [x.lower() for x in p.parts]
    # Unreal: <root>\<Project or Engine>\Binaries\(Win64|WinGDK|ThirdParty)\...
    for i in range(3, len(parts) - 1):
        if parts[i] == "binaries" and parts[i + 1] in ("win64", "wingdk", "thirdparty"):
            return str(Path(*p.parts[:i - 1]))
    # Unity: <root>\<Name>_Data\Plugins\x86_64
    for i in range(max(1, len(parts) - 3), len(parts)):
        if parts[i].endswith("_data") and (Path(*p.parts[:i]) / (p.parts[i][:-5] + ".exe")).is_file():
            return str(Path(*p.parts[:i]))
    # DLLs often sit in a plugins or bin folder below the game's .exe
    for up in (p, p.parent, p.parent.parent):
        try:
            if any(f.suffix.lower() == ".exe" for f in up.iterdir() if f.is_file()):
                return str(up)
        except OSError:
            break
    return str(p)


# ---------- Unreal engine version ----------

UE_ASCII = re.compile(rb"\+\+UE([45])\+Release-(\d+\.\d+)")
UE_WIDE = re.compile(b"\\+\x00\\+\x00U\x00E\x00([45])\x00\\+\x00R\x00e\x00l\x00e\x00a\x00s\x00e\x00-\x00"
                     b"((?:\\d\x00)+\\.\x00(?:\\d\x00)+)")


def engine_version(exe: str, cache: dict) -> str:
    """Find the '++UE4+Release-4.27' style string inside the .exe. Cached by size and date."""
    try:
        st = os.stat(exe)
    except OSError:
        return ""
    key = f"{exe}|{st.st_size}|{int(st.st_mtime)}"
    if key in cache:
        return cache[key]
    found = ""
    try:
        with open(exe, "rb") as f:
            tail = b""
            while not found:
                chunk = f.read(16 * 1024 * 1024)
                if not chunk:
                    break
                buf = tail + chunk
                m = UE_ASCII.search(buf)
                if m:
                    found = m.group(2).decode()
                else:
                    m = UE_WIDE.search(buf)
                    if m:
                        found = m.group(2).replace(b"\x00", b"").decode()
                tail = buf[-200:]
    except OSError:
        pass
    cache[key] = found
    return found


def _ver_tuple(v: str) -> tuple[int, int]:
    try:
        a, b = v.split(".")[:2]
        return int(a), int(b)
    except ValueError:
        return (0, 0)


# ---------- Steam VR flags ----------

def steam_vr_flag(appid: int, cache: dict, fetch=None) -> str:
    """'vr-only', 'yes' or '' from Steam's store data. Cached; '?' means not fetched yet."""
    if not appid:
        return ""
    key = str(appid)
    if key in cache:
        return cache[key]
    fetch = fetch or _fetch_store_categories
    cats = fetch(appid)
    if cats is None:
        return "?"
    flag = "vr-only" if any("vr only" in c.lower() for c in cats) else (
        "yes" if any(re.search(r"\bvr\b", c, re.I) for c in cats) else "")
    cache[key] = flag
    return flag


def _fetch_store_categories(appid: int):
    url = f"https://store.steampowered.com/api/appdetails?appids={appid}&filters=categories"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "VRAutoConfig"})
        with urllib.request.urlopen(req, timeout=10) as r:
            j = json.loads(r.read().decode("utf-8"))
        time.sleep(0.3)  # stay well inside Steam's rate limit
    except Exception:
        return None
    d = (j.get(str(appid)) or {})
    if not d.get("success"):
        return []
    return [c.get("description", "") for c in (d.get("data") or {}).get("categories", [])]


# ---------- sorting ----------

VR_TOOLS = re.compile(r"steamvr|virtual desktop|openxr|redistributable|proton|steam linux runtime|"
                      r"steamworks|ovr advanced|fpsvr|oculus|wmr|pimax|pvrhome|vrchat creator|uevr|"
                      r"crewchief|simhub|hello_xr|^steam$", re.I)
XBOX_NOTE = "Xbox / Game Pass copy: can't inject"
ANTI_CHEAT_RE = re.compile(r"easyanticheat|battleye|eaanticheat|anticheat|vanguard|javelin", re.I)


def _anti_cheat_files(path: str) -> list[str]:
    found = set()
    base = Path(path)
    try:
        for p in list(base.iterdir()) + [c for d in base.iterdir() if d.is_dir() for c in d.iterdir()]:
            if ANTI_CHEAT_RE.search(p.name):
                found.add(p.name)
    except OSError:
        pass
    return sorted(found)


def _find(path: str, pattern: re.Pattern, depth: int = 4) -> str:
    base_depth = len(Path(path).parts)
    for dirpath, dirs, files in os.walk(path):
        if len(Path(dirpath).parts) - base_depth >= depth:
            dirs[:] = []
        for f in files:
            if pattern.search(f):
                return os.path.join(dirpath, f)
    return ""


def _has_vr_dll(path: str) -> bool:
    return bool(_find(path, re.compile(r"^(openvr_api|openxr_loader)\.dll$", re.I), 3))


def match_title(g: Game, titles: list[Title]) -> Title | None:
    folder = Path(g.path).name.lower()
    for t in titles:
        if t.steam_app_id and g.steam_app_id == t.steam_app_id:
            return t
        if folder in {f.lower() for f in t.folder_names}:
            return t
    for t in titles:
        if g.source == "Drive scan" and any(Path(g.path, e).exists() for e in t.exe_names):
            return t
    return None


def classify(games: list[Game], titles: list[Title], uevr_profiles: str,
             vr_cache: dict, ue_cache: dict, fetch=None) -> ScanResult:
    seen: dict[str, Game] = {}
    for g in games:  # launchers first, so their names win over folder names
        key = os.path.normcase(os.path.normpath(g.path))
        if g.path and os.path.isdir(g.path) and key not in seen:
            seen[key] = g
    sims, native, uevr, notes = [], [], [], []
    other = 0
    found_titles = set()
    profiles = {p.name.lower() for p in Path(uevr_profiles).iterdir()} if os.path.isdir(uevr_profiles) else set()
    for g in seen.values():
        if VR_TOOLS.search(g.name):
            continue
        t = match_title(g, titles)
        if t:
            found_titles.add(t.id)
            sims.append(Found(t.name, g.path, g.source, "sim", title_id=t.id, steam_app_id=g.steam_app_id,
                              vr="yes", anti_cheat=_anti_cheat_files(g.path),
                              reason=XBOX_NOTE if g.source == "Xbox" else ""))
            continue
        flag = steam_vr_flag(g.steam_app_id, vr_cache, fetch) if g.source == "Steam" else ""
        exe = _find(g.path, SHIPPING, 5)
        if flag in ("yes", "vr-only"):
            native.append(Found(g.name, g.path, g.source, "native-vr", steam_app_id=g.steam_app_id, vr=flag,
                                reason="Steam lists VR support"))
            continue
        if exe:
            uevr.append(_rate_unreal(g, exe, profiles, ue_cache))
            continue
        if flag == "?" and g.source == "Steam":
            notes.append(f"Steam's store data couldn't be read for {g.name}; it's checked again next scan.")
        if g.source == "Pimax Play" or _has_vr_dll(g.path):
            native.append(Found(g.name, g.path, g.source, "native-vr", steam_app_id=g.steam_app_id, vr="possible",
                                reason="In Pimax Play's game list; confirm it's a VR game" if g.source == "Pimax Play"
                                else "VR runtime files in its folder; confirm it's a VR game"))
            continue
        other += 1
    missing = [t.name for t in titles if t.id not in found_titles]
    key = lambda f: f.name.lower()
    return ScanResult(sorted(sims, key=key), sorted(native, key=key), sorted(uevr, key=key), other, missing, notes)


def _rate_unreal(g: Game, exe: str, profiles: set[str], ue_cache: dict) -> Found:
    stem = Path(exe).stem
    f = Found(g.name, g.path, g.source, "uevr", steam_app_id=g.steam_app_id, exe=exe,
              anti_cheat=_anti_cheat_files(g.path))
    f.engine = engine_version(exe, ue_cache)
    # Packed exes hide the version string; only UE5 ships MsQuic, so at least say "5.x"
    if not f.engine and len(Path(exe).parents) > 3 and \
            (Path(exe).parents[3] / "Engine" / "Binaries" / "ThirdParty" / "MsQuic").is_dir():
        f.engine = "5.x"
    ver = _ver_tuple(f.engine)
    if "windowsapps" in exe.lower():
        f.rating, f.reason = "Blocked", "Locked Game Pass folder: can't inject"
    elif g.source == "Xbox":
        f.rating, f.reason = "Blocked", XBOX_NOTE
    elif f.anti_cheat:
        f.rating, f.reason = "Blocked", "Anti-cheat: " + ", ".join(f.anti_cheat)
    elif ver != (0, 0) and ver < (4, 8):
        f.rating, f.reason = "Blocked", f"Unreal {f.engine} is older than UEVR supports"
    elif ver >= (5, 5):
        f.rating, f.reason = "Needs a nightly", f"Unreal {f.engine}: stable UEVR covers 4.8 to 5.4"
    elif stem.lower() in profiles:
        f.rating, f.reason = "Ready", "Compatible, and a profile is installed"
    else:
        f.rating = "Likely"
        f.reason = ("Unreal 5, exact version not found; no profile yet" if f.engine == "5.x" else
                    "Compatible, no profile yet" if f.engine else "Engine version unknown; no profile yet")
    if "-WinGDK-" in exe:
        f.reason += " (Game Pass copy)"
    return f


# ---------- the whole scan ----------

def _load(name: str) -> dict:
    p = data_dir() / name
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(name: str, data: dict) -> None:
    (data_dir() / name).write_text(json.dumps(data, indent=0), encoding="utf-8")


def scan(titles: list[Title], progress=lambda s: None, drives: list[str] | None = None,
         games: list[Game] | None = None, fetch=None, full: bool = False) -> ScanResult:
    """GUI: scan(titles, progress) rescans only folders changed since last time; full=True rescans everything."""
    vr_cache, ue_cache = _load("steam-vr-cache.json"), _load("unreal-cache.json")
    index = {} if full else _load("scan-index.json")
    progress("Reading Steam, Epic and GOG libraries")
    found = list(games) if games is not None else launcher_games()
    drives = winapi.fixed_drives() if drives is None else drives
    exes = {e.lower() for t in titles for e in t.exe_names}
    old = index.get("folders", {}) if index.get("exes") == sorted(exes) else {}  # new catalog: full scan
    new: dict = {}
    found += xbox_games(drives) + pimax_games()
    for d in drives:
        progress(f"Scanning drive {d}" + (" (changed folders only)" if old else ""))
        found += walk_drives([d], exes, old=old, new=new)
    if games is None:
        found += [g for g in installed_programs() if any(
            Path(g.path).name.lower() in {f.lower() for f in t.folder_names} for t in titles)]
    progress("Sorting what was found (first run reads Steam's VR flags, which takes a while)")
    profiles = os.path.join(os.environ.get("APPDATA", ""), "UnrealVRMod")
    result = classify(found, titles, profiles, vr_cache, ue_cache, fetch)
    _save("steam-vr-cache.json", vr_cache)
    _save("unreal-cache.json", ue_cache)
    _save("scan-index.json", {"exes": sorted(exes), "folders": new})
    (data_dir() / "last-scan.json").write_text(result.to_json(), encoding="utf-8")
    return result


def load_last() -> ScanResult | None:
    p = data_dir() / "last-scan.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return ScanResult(
            [Found(**x) for x in d.get("sims", [])], [Found(**x) for x in d.get("native_vr", [])],
            [Found(**x) for x in d.get("uevr", [])], d.get("other_count", 0),
            d.get("missing_sims", []), d.get("notes", []))
    except (OSError, ValueError, TypeError):
        return None
