"""Assetto Corsa's stack: Content Manager, Custom Shaders Patch and Pure.
Detection only. It reads; it never edits CM, CSP or Pure files.
"""
from __future__ import annotations

import configparser
import os
import re
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from . import winapi


@dataclass
class AcStack:
    ac_roots: list[str] = field(default_factory=list)
    ac_root: str = ""                 # the one Content Manager uses
    ac_root_reason: str = ""
    cm_exes: list[str] = field(default_factory=list)
    cm_version: str = ""
    csp_version: str = ""
    csp_preview: bool = False
    pure_version: str = ""
    pure_selected: bool | None = None
    pp_filters: list[str] = field(default_factory=list)
    pp_filter: str = ""
    docs_cfg: str = ""
    onedrive: bool = False
    notes: list[str] = field(default_factory=list)


def documents() -> Path:
    if winapi.IS_WINDOWS:
        import ctypes
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:  # CSIDL_PERSONAL
            return Path(buf.value)
    return Path.home() / "Documents"


def cm_data() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", "")) / "AcTools Content Manager"


def _lzf(b: bytes) -> bytes:
    out = bytearray()
    i = 0
    while i < len(b):
        c = b[i]
        i += 1
        if c < 32:
            out += b[i:i + c + 1]
            i += c + 1
        else:
            n = c >> 5
            if n == 7:
                n += b[i]
                i += 1
            ref = len(out) - ((c & 31) << 8) - b[i] - 1
            i += 1
            if ref < 0:
                raise ValueError("bad LZF data")
            for k in range(n + 2):
                out.append(out[ref + k])
    return bytes(out)


def _cm_values_text(folder: Path) -> str:
    """CM keeps its settings in Values.data: plain text, or one header byte then LZF."""
    try:
        raw = (folder / "Values.data").read_bytes()
    except OSError:
        return ""
    for attempt in (lambda b: b, lambda b: _lzf(b[1:]), _lzf):
        try:
            text = attempt(raw).decode("utf-8", errors="replace")
        except (ValueError, IndexError):
            continue
        if text.startswith("version:") or text.startswith("acRootDirectory"):
            return text
    return ""


def cm_ac_root(folder: Path | None = None) -> str:
    text = _cm_values_text(folder or cm_data())
    m = re.search(r"^(?:_ac_root|acRootDirectory)\t([^\r\n]+)$", text, re.M)
    return m.group(1).replace("\\\\", "\\").strip().rstrip("\\/ ") if m else ""


def csp_version(docs: Path, ac_root: str) -> tuple[str, bool]:
    log = docs / "Assetto Corsa" / "logs" / "custom_shaders_patch.log"
    try:
        head = log.read_text(encoding="utf-8", errors="replace")[:4000]
        m = re.search(r"(\d+\.\d+\.\d+(?:-preview\w*)?)(?:\s*\((\d+)\)|/(\d+))?", head)
        if m:
            build = m.group(2) or m.group(3)
            v = m.group(1) + (f" ({build})" if build else "")
            return v, "preview" in head[:400].lower()
    except OSError:
        pass
    man = Path(ac_root) / "extension" / "config" / "data_manifest.ini"
    try:
        text = man.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"SHADERS_PATCH\s*=\s*([\w.\-]+)", text)
        b = re.search(r"SHADERS_PATCH_BUILD\s*=\s*(\d+)", text)
        if m:
            return m.group(1) + (f" ({b.group(1)})" if b else ""), "preview" in m.group(1).lower()
    except OSError:
        pass
    return "", False


def pure_version(ac_root: str) -> str:
    ext = Path(ac_root) / "extension"
    # Pure's own version is on its weather FX implementation; the controllers carry their own numbers.
    mans = list(ext.glob("weather/[Pp]ure/manifest.ini")) + list(ext.glob("weather/*ure*/manifest.ini"))
    for man in mans + list(ext.glob("config-ext/*ure*/manifest.ini")):
        try:
            m = re.search(r"^\s*VERSION\s*=\s*(.+)$", man.read_text(encoding="utf-8", errors="replace"), re.M | re.I)
            if m:
                return m.group(1).strip()
        except OSError:
            continue
    for cfg in ext.rglob("pure_config.ini"):
        try:
            m = re.search(r"version\s*=\s*([\w.\-]+)", cfg.read_text(encoding="utf-8", errors="replace"), re.I)
            if m:
                return m.group(1)
        except OSError:
            continue
        return "installed, version not found"
    return ""


def _ini(path: Path) -> configparser.ConfigParser:
    cp = configparser.ConfigParser(strict=False, interpolation=None)
    try:
        cp.read_string(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, configparser.Error):
        pass
    return cp


def detect(ac_roots: list[str], cm_exes: list[str] | None = None, docs: Path | None = None,
           cm_folder: Path | None = None) -> AcStack:
    st = AcStack(ac_roots=list(ac_roots))
    docs = docs or documents()
    st.onedrive = "onedrive" in str(docs).lower()
    st.docs_cfg = str(docs / "Assetto Corsa" / "cfg")
    st.cm_exes = cm_exes or []
    if st.cm_exes:
        st.cm_version = winapi.file_version(st.cm_exes[0])
    root = cm_ac_root(cm_folder)
    if root and os.path.isdir(root):
        st.ac_root, st.ac_root_reason = root, "the folder Content Manager is set to"
    elif len(ac_roots) == 1:
        st.ac_root, st.ac_root_reason = ac_roots[0], "the only copy installed"
    elif ac_roots:
        near = [r for r in ac_roots for e in st.cm_exes if Path(r).drive.lower() == Path(e).drive.lower()]
        st.ac_root = (near or ac_roots)[0]
        st.ac_root_reason = "on the same drive as Content Manager" if near else "the first copy found"
        st.notes.append("Couldn't read which AC folder Content Manager uses, so this is a guess. "
                        "Check it matches CM's Settings > Assetto Corsa > AC root folder.")
    if not st.ac_root:
        st.notes.append("Assetto Corsa wasn't found.")
        return st
    st.csp_version, st.csp_preview = csp_version(docs, st.ac_root)
    if not (Path(st.ac_root) / "dwrite.dll").exists():
        st.notes.append("CSP isn't installed in this AC folder (no dwrite.dll).")
    elif not st.csp_version:
        st.notes.append("CSP is installed but hasn't written its log yet. Run AC once from Content Manager.")
    st.pure_version = pure_version(st.ac_root)
    pp = Path(st.ac_root) / "system" / "cfg" / "ppfilters"
    st.pp_filters = sorted(p.stem for p in pp.glob("*.ini")) if pp.is_dir() else []
    video = _ini(docs / "Assetto Corsa" / "cfg" / "video.ini")
    st.pp_filter = video.get("POST_PROCESS", "FILTER", fallback="")
    weather = _ini(docs / "Assetto Corsa" / "cfg" / "extension" / "weather_fx.ini")
    if weather.sections():
        st.pure_selected = "pure" in weather.get("BASIC", "IMPLEMENTATION", fallback="").lower()
    if st.onedrive:
        st.notes.append("OneDrive has moved your Documents folder. That's a common cause of lost or "
                        "reverted AC settings, so keep an eye on it.")
    return st


def find_cm_exes(ac_roots: list[str], drives: list[str]) -> list[str]:
    """Content Manager is portable: look in AC folders, the user's folders and the top of each drive."""
    found = set()
    home = Path.home()
    places = [Path(r) for r in ac_roots] + [home / "Desktop", home / "Downloads", documents()] + [Path(d) for d in drives]
    for base in places:
        for depth_glob in ("Content Manager*.exe", "*/Content Manager*.exe"):
            try:
                found.update(str(p) for p in base.glob(depth_glob))
            except OSError:
                pass
    return sorted(found)


# ---------- recommendations (read only: CM does every CSP switch, the user picks the filter in CM) ----------

# Feature minimums from docs/vr-sim-settings.md: NVIDIA VRS 0.1.78; the Hyperthreading fix came in the
# 0.2.7/0.2.8 previews, so the first stable build that surely has it is 0.2.8.
CSP_FEATURE_MIN = {"NVIDIA VRS": (0, 1, 78), "Hyperthreading fix": (0, 2, 8)}
# Pure major version -> lowest CSP it runs on. Unconfirmed (Pure's notes are on Patreon); old forum posts
# say Pure LCS needs 0.2.3. No upper limit is known, so a newer CSP minor gets a "check Pure" note.
PURE_CSP_MIN = {2: (0, 2, 0), 3: (0, 2, 3)}
CSP_FALLBACK = [{"version": "0.3.1", "build": 4302, "tags": ["untested"]}]   # CM's list, Oct 2026


def _vt(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v.split("(")[0].split("-")[0])[:3])


def cm_csp_versions(cm_folder: Path | None = None) -> list[dict]:
    """CM's own list of public CSP builds (Temporary/Patch/Manifest.json: version, build, tags)."""
    try:
        import json
        data = json.loads(((cm_folder or cm_data()) / "Temporary" / "Patch" / "Manifest.json")
                          .read_text(encoding="utf-8-sig"))
        return [e for e in data if isinstance(e, dict) and e.get("version")] or CSP_FALLBACK
    except (OSError, ValueError):
        return CSP_FALLBACK


def recommend_csp(st: AcStack, features=tuple(CSP_FEATURE_MIN), cm_folder: Path | None = None) -> dict:
    """GUI: recommend_csp(acstack.detect(...)) -> {"version", "action", "text"}.
    action is "keep" or "switch". Never recommends anything older than what's installed."""
    floor = max([CSP_FEATURE_MIN[f] for f in features if f in CSP_FEATURE_MIN] or [(0,)])
    pure_major = _vt(st.pure_version)[:1]
    if pure_major and pure_major[0] in PURE_CSP_MIN:
        floor = max(floor, PURE_CSP_MIN[pure_major[0]])
    cur = _vt(st.csp_version) if st.csp_version else ()
    ok = [e for e in cm_csp_versions(cm_folder)
          if "buggy" not in e.get("tags", []) and "preview" not in e["version"].lower() and _vt(e["version"]) >= floor]
    best = max(ok, key=lambda e: _vt(e["version"]))["version"] if ok else ""
    need = ", ".join(features) or "your preset"
    if cur and (not best or _vt(best) <= cur):
        kind = "preview" if st.csp_preview else "stable"
        return {"version": st.csp_version, "action": "keep",
                "text": f"Keep CSP {st.csp_version} ({kind}). Nothing newer and stable meets {need}"
                        f"{' and Pure ' + st.pure_version if st.pure_version else ''}. "
                        "The app never recommends going back to an older version."}
    if not best:
        return {"version": "", "action": "keep", "text": "No CSP version could be recommended."}
    text = (f"Recommended CSP: {best} (newest stable build with {need}). "
            f"{'You have ' + st.csp_version + '. ' if cur else ''}Content Manager does the switch: "
            "Settings > Custom Shaders Patch > About & Updates.")
    if st.pure_version and cur and _vt(best)[:2] > cur[:2]:
        text += f" Check Pure {st.pure_version}'s release notes support CSP {best} first."
    return {"version": best, "action": "switch", "text": text}


def _filter_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:3000]
    except OSError:
        return ""


def rank_pp_filters(st: AcStack) -> list[dict]:
    """GUI: rank_pp_filters(acstack.detect(...)) -> [{"name", "risky", "why"}], best first.
    Pure-made, then made for Pure, VR-made before screen ones; PureVR is the default pick.
    Sol-only or Extra FX filters are marked risky and go last. Recommends only; nothing is written."""
    folder = Path(st.ac_root) / "system" / "cfg" / "ppfilters"
    out = []
    for name in st.pp_filters:
        text = _filter_text(folder / f"{name}.ini")
        about = (re.search(r"^\[ABOUT\](.*?)(?=^\[|\Z)", text, re.S | re.M) or [None, ""])[1]
        header = "\n".join(l for l in text.splitlines() if l.startswith(";")) + about
        pure_made = name.lower().startswith("pure") or bool(re.search(r"^AUTHOR\s*=.*peter boese", about, re.I | re.M))
        for_pure = pure_made or bool(re.search(r"\bpure\b|\blcs\b", name + header, re.I))
        vr = bool(re.search(r"(?<![a-z])vr(?![a-z])", name + " " + header, re.I))
        sol_only = bool(re.search(r"\bsol\b", name + header, re.I)) and not for_pure
        extra_fx = bool(re.search(r"extra[ _]?fx", name + header, re.I))
        risky = sol_only or extra_fx
        why = ("Pure's own VR filter (default)" if name.lower() == "purevr" else
               "made for Sol only" if sol_only else "needs Extra FX, which doesn't work in VR" if extra_fx else
               ("Pure-made" if pure_made else "made for Pure" if for_pure else "screen filter") +
               (", VR-made" if vr else ""))
        pure = st.pure_selected is not False   # the Pure-first rules apply with Pure as the Weather FX
        score = (pure and name.lower() != "purevr", risky, pure and not pure_made, pure and not for_pure,
                 not vr, name.lower())
        out.append({"name": name, "risky": risky, "why": why, "_s": score})
    out.sort(key=lambda d: d.pop("_s"))
    return out
