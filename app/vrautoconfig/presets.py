"""Layers 2 and 4 of a preset: Pimax Play's per-game file and each sim's own config files.

Rules (from the plan's safety section):
- Only keys that already exist are changed. A key a game update moved is skipped and listed.
  Two exceptions, both from the settings doc: CSP keys that exist in CSP's own defaults
  for your version go into your user file (that's how CSP stores changes), and PMR's
  <vr .../> line is added to game.xml, as the doc says.
- Nothing is written while the game is running (or Content Manager, for AC's video.ini).
- Every file is backed up first, then re-read to confirm only the target keys changed.
  If anything else changed, that file is put back straight away.
- Controls, force-feedback, telemetry, setups, saves and liveries are refused by the catalog check.
"""
from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import dataclasses
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import acstack, backup, winapi
from .catalog import Title
from .paths import data_dir

HEADSET_KEY = {"Crystal Light": "crystal", "Quest 3": "quest"}


@dataclass
class Change:
    title: str
    layer: str        # "Pimax Play", "Game" or "Virtual Desktop"
    label: str
    file: str
    key: str
    old: object
    new: object
    status: str       # change, add, same, no-file, no-key, manual
    note: str = ""
    spec: dict = field(default_factory=dict, repr=False)


STATUS_WORD = {"change": "✎ Will change", "add": "＋ Will add", "same": "✔ Already set",
               "no-file": "– File not found", "no-key": "– Key not in file (skipped)",
               "manual": "✋ Set by hand"}


# ---------- reading and writing text, keeping the file's own encoding ----------

def read_text(path: Path) -> tuple[str, str]:
    raw = path.read_bytes()
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16"), "utf-16"
    if len(raw) > 3 and raw[1:2] == b"\0" and raw[3:4] == b"\0":
        return raw.decode("utf-16-le"), "utf-16-le"
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig"), "utf-8-sig"
    return raw.decode("utf-8", errors="surrogateescape"), "utf-8"


def write_text(path: Path, text: str, enc: str) -> None:
    errors = "surrogateescape" if enc == "utf-8" else "strict"
    path.write_bytes(text.encode(enc, errors=errors))


def fmt(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return repr(v)
    return str(v)


def same(a, b) -> bool:
    if a is None:
        return False
    try:
        return abs(float(a) - float(b)) < 1e-6
    except (TypeError, ValueError):
        return fmt(a).lower() == fmt(b).lower()


def fmt_of(kind: str) -> str:
    return {".ini": "ini", ".json": "json", ".xml": "xml"}.get(kind.lower(), "")


# ---------- INI: line by line, so comments and spacing stay as they are ----------

_INI_LINE = re.compile(r"^(\s*[^=]+?\s*=[ \t]*)(.*?)([ \t]*(?:;|//).*)?$")


def _ini_find(lines: list[str], key: str):
    section, name = key.rsplit("/", 1) if "/" in key else ("", key)
    cur, last_in_section, found_section = "", None, False
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("[") and "]" in s:
            cur = s[1:s.index("]")]
            if cur.lower() == section.lower():
                found_section, last_in_section = True, i
            continue
        if cur.lower() != section.lower():
            continue
        if s:
            last_in_section = i
        m = re.match(r"\s*([^=;/\[]+?)\s*=", line)
        if m and m.group(1).lower() == name.lower():
            return i, last_in_section, found_section
    return None, last_in_section, found_section


def ini_get(text: str, key: str):
    lines = text.splitlines()
    i, _, _ = _ini_find(lines, key)
    if i is None:
        return None
    m = _INI_LINE.match(lines[i])
    return m.group(2).strip() if m else None


def ini_set(text: str, key: str, value, allow_add: bool = False) -> str:
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    i, last, has_section = _ini_find(lines, key)
    section, name = key.rsplit("/", 1) if "/" in key else ("", key)
    if i is not None:
        m = _INI_LINE.match(lines[i])
        lines[i] = m.group(1) + fmt(value) + (m.group(3) or "")
    elif not allow_add:
        raise KeyError(key)
    elif has_section:
        lines.insert(last + 1, f"{name}={fmt(value)}")
    else:
        if lines and lines[-1].strip():
            lines.append("")
        lines += [f"[{section}]", f"{name}={fmt(value)}"]
    return nl.join(lines) + (nl if text.endswith(("\n", "\r")) or i is None else "")


# ---------- JSON: parse, change, write back in the same style ----------

def _json_walk(obj, key: str):
    parts = key.split("/")
    for p in parts[:-1]:
        if not isinstance(obj, dict) or p not in obj:
            return None, parts[-1]
        obj = obj[p]
    return (obj if isinstance(obj, dict) else None), parts[-1]


def json_get(text: str, key: str):
    parent, leaf = _json_walk(json.loads(text), key)
    return parent.get(leaf) if parent is not None else None


def _coerce(old, new):
    if isinstance(old, bool):
        return new if isinstance(new, bool) else str(new).lower() in ("1", "true")
    if isinstance(old, int):
        return int(new) if float(new).is_integer() else float(new)
    if isinstance(old, float):
        return float(new)
    return new if isinstance(old, type(new)) else fmt(new)


def json_set_obj(obj, key: str, value) -> None:
    parent, leaf = _json_walk(obj, key)
    if parent is None or leaf not in parent:
        raise KeyError(key)
    parent[leaf] = _coerce(parent[leaf], value)


def json_dump(obj, like: str) -> str:
    nl = "\r\n" if "\r\n" in like else "\n"
    m = re.search(r"\{\s*?\n([ \t]+)\"", like)
    indent = m.group(1) if m else "  "
    sep = (",", " : ") if re.search(r'"\s+:', like) else (",", ": " if '": ' in like else ":")
    out = json.dumps(obj, indent=indent, separators=sep, ensure_ascii=False)
    out = out.replace("\n", nl)
    return out + (nl if like.endswith(("\n", "\r")) else "")


# ---------- XML: edit the text in place (tag@attr, tag[name=X]@attr, or tag for its text) ----------

_XML_KEY = re.compile(r"^(?P<tag>[\w.:-]+)(?:\[(?P<fa>\w+)=(?P<fv>[^\]]+)\])?(?:@(?P<attr>[\w.:-]+))?$")


def _xml_hits(text: str, key: str):
    k = _XML_KEY.match(key)
    tag, fa, fv, attr = k["tag"], k["fa"], k["fv"], k["attr"]
    if attr:
        hits = []
        for m in re.finditer(rf"<{re.escape(tag)}(?=[\s/>])[^>]*>", text):
            if fa and not re.search(rf'\s{fa}="{re.escape(fv)}"', m.group(0)):
                continue
            a = re.search(rf'(\s{re.escape(attr)}=")([^"]*)(")', m.group(0))
            if a:
                hits.append((m.start() + a.start(2), m.start() + a.end(2), a.group(2)))
        return hits
    return [(m.start(2), m.end(2), m.group(2))
            for m in re.finditer(rf"(<{re.escape(tag)}(?:\s[^>]*)?>)([^<]*)(</{re.escape(tag)}>)", text)]


def xml_get(text: str, key: str):
    hits = _xml_hits(text, key)
    return hits[0][2] if len(hits) == 1 else None


def xml_set(text: str, key: str, value) -> str:
    hits = _xml_hits(text, key)
    if len(hits) != 1:
        raise KeyError(key)
    a, b, _ = hits[0]
    return text[:a] + fmt(value) + text[b:]


def xml_create(text: str, snippet: str, after: str) -> str:
    i = text.find(after)
    if i < 0:
        raise KeyError(after)
    i += len(after)
    nl = "\r\n" if "\r\n" in text else "\n"
    nxt = re.match(r"\r?\n([ \t]*)", text[i:])
    return text[:i] + nl + (nxt.group(1) if nxt else "    ") + snippet + text[i:]


# ---------- one interface over the three formats ----------

def get(kind: str, text: str, key: str):
    if kind == "json":
        return json_get(text, key)
    return ini_get(text, key) if kind == "ini" else xml_get(text, key)


def set_many(kind: str, text: str, items: list[Change]) -> str:
    if kind == "json":
        obj = json.loads(text)
        for c in items:
            json_set_obj(obj, c.key, c.new)
        return json_dump(obj, text)
    for c in items:
        if kind == "ini":
            text = ini_set(text, c.key, c.new, allow_add=c.status == "add")
        elif c.status == "add":
            text = xml_create(text, c.spec["create"], c.spec["create_after"])
        else:
            text = xml_set(text, c.key, c.new)
    return text


def leaf(kind: str, key: str) -> str:
    if kind == "xml":
        k = _XML_KEY.match(key)
        return k["attr"] or k["tag"]
    return key.rsplit("/", 1)[-1]


def only_targets_changed(kind: str, old: str, new: str, items: list[Change]) -> list[str]:
    """Problems found when comparing the file before and after. Empty means all good."""
    problems = []
    try:
        for c in items:
            if not same(get(kind, new, c.key), c.new):
                problems.append(f"{c.key} reads back as {get(kind, new, c.key)!r}, not {c.new!r}")
    except ValueError as e:
        return [f"The file no longer reads as {kind}: {e}"]
    if kind == "json":
        expect = json.loads(old)
        for c in items:
            json_set_obj(expect, c.key, c.new)
        if json.loads(new) != expect:
            problems.append("Something other than the target keys changed.")
        return problems
    leaves = {leaf(kind, c.key).lower() for c in items}
    created = " ".join(c.spec.get("create", "") for c in items).lower()
    for line in difflib.ndiff(old.splitlines(), new.splitlines()):
        if line[:2] not in ("- ", "+ "):
            continue
        body = line[2:].strip().lower()
        if not body or (body.startswith("[") and line[0] == "+") or (body and body in created):
            continue
        if not any(re.search(rf"(^|[\s<\"/]){re.escape(l)}(\s*=|\"?\s*=|>|$|\s)", body) for l in leaves):
            problems.append(f"Unexpected change: {line.strip()}")
    return problems


# ---------- turning a catalog entry into a list of changes ----------

def places(game: str = "", title: Title | None = None) -> dict[str, str]:
    home = Path.home()
    return {"documents": str(acstack.documents()), "localappdata": os.environ.get("LOCALAPPDATA", ""),
            "appdata": os.environ.get("APPDATA", ""), "saved_games": str(home / "Saved Games"),
            "game": game, "steam_app_id": str(title.steam_app_id if title else "")}


PIMAX_LEVEL = {"off": -1, "performance": 0, "balanced": 1, "quality": 2, "ultimate": 3}


def expand(title: Title) -> list[dict]:
    """The title's [pimax] and [vd] tables become setting entries; [[settings]] are used as written."""
    out = []
    px = title.extra.get("pimax")
    if px and title.steam_app_id:
        f = "{appdata}/Pimax/AppConfig/steam.app.{steam_app_id}.json"

        def add(key, value, label, note=""):
            out.append({"layer": "Pimax Play", "file": f, "key": key, "crystal": value, "label": label, "note": note})

        if "render_quality" in px:
            add("piplay_display_quality_level", 3, "Render Quality: Custom")
            add("runtime_pixels_per_display_pixel_rate", float(px["render_quality"]), "Render Quality")
        for name, enable, level, label in (("center_rendering", "runtime_enable_foveated_rendering",
                                            "runtime_foveated_rendering_level", "Fixed Foveated Rendering"),
                                           ("quad_views", "runtime_enable_openxr_quadviews_fr",
                                            "runtime_quadviews_rendering_level", "OpenXR Quad Views")):
            if name in px:
                add(enable, 0 if px[name] == "off" else 1, f"{label} on/off")
                add(level, PIMAX_LEVEL[px[name]], f"{label} level ({px[name]})")
        if "smart_smoothing" in px:
            add("runtime_dbg_asw_enable", 1 if px["smart_smoothing"] else 0, "Smart Smoothing")
        if "sharpness" in px:
            add("runtime_gpu_upscaling_sharpness", float(px["sharpness"]), "Sharpening")
            add("runtime_gpu_upscaling_algorithm", 0, "GPU upscaling: None")
        for k, label in (("refresh_hz", "Refresh rate (Hz)"), ("fov_crop", "FOV crop")):
            if k in px:
                out.append({"layer": "Pimax Play", "manual": True, "label": label, "crystal": px[k],
                            "note": "Pimax Play keeps this for the whole headset, not per game. Set it in Pimax Play."})
    vd = title.extra.get("vd", {})
    for k, label in (("quality", "VR Graphics Quality"), ("fps", "VR Frame Rate"), ("ssw", "Synchronous SpaceWarp")):
        if k in vd:
            out.append({"layer": "Virtual Desktop", "manual": True, "label": label, "quest": vd[k],
                        "note": "Set in the headset, in Virtual Desktop's Streaming tab. Untested: the Quest isn't here."})
    for n in title.extra.get("manual", []):
        out.append({"layer": "Game", "manual": True, "label": n.get("label", ""), "value": n.get("value", ""),
                    "note": n.get("note", "")})
    files = title.extra.get("files", {})  # short names for long paths
    missing = title.extra.get("missing_note", "")
    out += [dict(s, layer=s.get("layer", "Game"), file=files.get(s["file"], s["file"]),
                 missing_note=s.get("missing_note", missing)) for s in title.extra.get("settings", [])]
    return out


def value_for(spec: dict, headset: str):
    k = HEADSET_KEY.get(headset)
    if k and k in spec:
        return spec[k]
    return spec.get("value")


def resolve(spec_path: str, pl: dict[str, str]) -> Path:
    return Path(spec_path.format(**pl))


def plan(title: Title, headset: str, game: str = "", remap: Callable[[Path], Path] | None = None) -> list[Change]:
    pl = places(game, title)
    out: list[Change] = []
    cache: dict[Path, str | None] = {}
    for spec in expand(title):
        new = value_for(spec, headset)
        if new is None:
            continue
        label = spec.get("label") or spec.get("key", "")
        if spec.get("manual"):
            out.append(Change(title.name, spec["layer"], label, "", "", None, new, "manual", spec.get("note", ""), spec))
            continue
        if "{game}" in spec["file"] and not game:
            out.append(Change(title.name, spec["layer"], label, spec["file"], spec["key"], None, new, "no-file",
                              "Game folder not known yet: run the Library scan.", spec))
            continue
        real = resolve(spec["file"], pl)
        path = remap(real) if remap else real
        if path not in cache:
            try:
                cache[path] = read_text(path)[0]
            except OSError:
                cache[path] = None
        text = cache[path]
        kind = fmt_of(path.suffix)
        c = Change(title.name, spec["layer"], label, str(path), spec["key"], None, new, "", spec.get("note", ""), spec)
        if text is None:
            c.status = "no-file"
            c.note = spec.get("missing_note") or ("Pimax Play makes this file when you change any setting for this "
                                                  "game in its game list. Do that once, then preview again."
                                                  if spec["layer"] == "Pimax Play" else
                                                  "Not found. Start the game once so it writes its settings.")
        else:
            try:
                c.old = get(kind, text, spec["key"])
            except ValueError as e:
                c.status, c.note = "no-key", f"The file couldn't be read: {e}"
                out.append(c)
                continue
            if c.old is None and kind == "ini" and spec.get("defaults"):
                try:  # CSP: the key exists in CSP's own defaults for this version
                    dflt = read_text(resolve(spec["defaults"], pl))[0]
                    if ini_get(dflt, spec["key"]) is not None:
                        c.old, c.status = f"(CSP default {ini_get(dflt, spec['key'])})", "add"
                except OSError:
                    pass
            if c.old is None and kind == "xml" and spec.get("create"):
                c.status = "add"
            if not c.status:
                c.status = "no-key" if c.old is None else ("same" if same(c.old, new) else "change")
            if c.status == "no-key" and not c.note:
                c.note = "This key isn't in your file at this game version, so it's skipped."
        out.append(c)
    return out


# ---------- applying ----------

def running_blockers(title: Title, changes: list[Change], procs: set[str] | None = None) -> list[str]:
    procs = winapi.process_names() if procs is None else procs
    if procs is None:
        return ["Windows couldn't list the running programs, so the app can't check the game is closed"]
    out = [f"{title.name} is running ({e})" for e in title.exe_names
           if e.lower().removesuffix(".exe") in procs]
    for c in changes:
        for p in c.spec.get("needs_closed", []):
            if p.lower() in procs and f"{p} is open" not in out:
                out.append(f"{p} is open (it owns {Path(c.file).name})")
    return out


def write_changes(changes: list[Change], session=None) -> list[str]:
    """Write every change/add, file by file. Backs up first; re-reads; puts a file back if anything else moved."""
    log = []
    todo = [c for c in changes if c.status in ("change", "add")]
    files: dict[str, list[Change]] = {}
    for c in todo:
        files.setdefault(c.file, []).append(c)
    for f, items in files.items():
        path = Path(f)
        kind = fmt_of(path.suffix)
        old, enc = read_text(path)
        if session:
            session.backup_file(path)
        spare = path.with_name(path.name + ".vrac-tmp")
        try:
            try:
                shutil.copy2(path, spare)
            except OSError as e:
                log.append(f"✖ {path.name}: not changed (couldn't make a spare copy: {e}).")
                continue
            try:
                write_text(path, set_many(kind, old, items), enc)
                problems = only_targets_changed(kind, old, read_text(path)[0], items)
            except (KeyError, ValueError) as e:
                problems = [f"couldn't set {e}"]
            except OSError as e:
                problems = [f"couldn't write it: {e}"]
            if problems:
                try:
                    shutil.copy2(spare, path)
                    log.append(f"✖ {path.name}: put back unchanged. " + "; ".join(problems))
                except OSError as e:
                    log.append(f"✖ {path.name}: " + "; ".join(problems) + f". Couldn't put it back ({e}): "
                               "restore the backup session.")
            else:
                log.append(f"✔ {path.name}: {len(items)} setting(s) set, nothing else changed.")
        finally:
            try:
                spare.unlink(missing_ok=True)
            except OSError:
                pass
    return log


def apply(title: Title, headset: str, game: str = "") -> list[str]:
    changes = plan(title, headset, game)
    blockers = running_blockers(title, changes)
    if blockers:
        raise RuntimeError("Close these first, then press Apply again: " + "; ".join(blockers) + ".")
    if not any(c.status in ("change", "add") for c in changes):
        return ["Nothing to change: everything the app can set is already set."]
    s = backup.start(f"Balanced preset: {title.name} ({headset})")
    log = write_changes(changes, s)
    if any(line.startswith("✔") for line in log):
        mark_applied(title.id, headset)
    return log


def restore_blockers(titles: list[Title] | None = None, procs: set[str] | None = None) -> list[str]:
    """Running sims (and Content Manager, which owns AC's files) that a restore would write under."""
    if titles is None:
        from . import catalog
        titles = catalog.load()
    procs = winapi.process_names() if procs is None else procs
    if procs is None:
        return ["Windows couldn't list the running programs, so the app can't check the games are closed"]
    out = [f"{t.name} is running ({e})" for t in titles for e in t.exe_names
           if e.lower().removesuffix(".exe") in procs]
    if "content manager" in procs:
        out.append("Content Manager is open (it owns Assetto Corsa's files)")
    return out


# ---------- remembering what was applied (for the Quad Views re-apply at launch) ----------

def _applied_file() -> Path:
    return data_dir() / "applied-presets.json"


def mark_applied(title_id: str, headset: str) -> None:
    try:
        d = json.loads(_applied_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault(title_id, [])
    if headset not in d[title_id]:
        d[title_id].append(headset)
    _applied_file().write_text(json.dumps(d), encoding="utf-8")


def was_applied(title_id: str, headset: str) -> bool:
    try:
        return headset in json.loads(_applied_file().read_text(encoding="utf-8")).get(title_id, [])
    except (OSError, ValueError):
        return False


def reapply_quad_views(title: Title) -> str:
    """Pimax Play resets Quad Views when it restarts, so before a launch the app sets it again,
    but only for titles whose Balanced preset you applied on the Crystal Light."""
    if "quad_views" not in title.extra.get("pimax", {}) or not was_applied(title.id, "Crystal Light"):
        return ""
    qv = [c for c in plan(title, "Crystal Light") if "quadviews" in c.key and c.status == "change"]
    if not qv:
        return ""
    s = backup.start(f"Quad Views re-applied: {title.name}")
    backup.mark_pending(s)  # session-only: cleared when the sim closes, put back after a crash
    return " ".join(write_changes(qv, s))


def _tuned_title(title: Title, headset: str) -> tuple[Title, bool]:
    """The title with its saved Tuned values swapped into [pimax] (Crystal Light), and whether one exists."""
    from . import tune
    tuned = tune.load_tuned(title.id, headset) if headset == "Crystal Light" else None
    if not tuned or "render_quality" not in tuned:
        return title, False
    px = dict(title.extra.get("pimax", {}), render_quality=tuned["render_quality"],
              smart_smoothing=bool(tuned.get("reprojection")))
    return dataclasses.replace(title, extra=dict(title.extra, pimax=px)), True


def drift(title: Title, headset: str, game: str = "") -> int:
    """How many applied settings have since changed in the files (read-only). 0 if nothing was applied.
    With a Tuned preset, its values are what's expected; if only Tuned was applied, only its keys count."""
    from . import tune
    applied = was_applied(title.id, headset)
    t, tuned = _tuned_title(title, headset)
    if not applied and not tuned:
        return 0
    return sum(1 for c in plan(t, headset, game) if c.status == "change"
               and (applied or c.key in tune.PIMAX_TUNE_KEYS))


def settings_folder(title: Title, headset: str, game: str = "") -> Path | None:
    """The folder of the title's first planned settings file that exists."""
    for c in plan(title, headset, game):
        if c.file and "{" not in c.file and Path(c.file).is_file():
            return Path(c.file).parent
    return None


def latest_session(title: Title):
    for info in backup.sessions():
        if info.label.startswith(f"Balanced preset: {title.name} (") and not info.restored:
            return backup.load(info.id)
    return None


def game_folders() -> dict[str, str]:
    """Each title's install folder from the last Library scan. For AC, the folder Content Manager uses."""
    from . import scanner
    last = scanner.load_last()
    out: dict[str, str] = {}
    for f in (last.sims if last else []):
        out.setdefault(f.title_id, f.path)
    # AC: the same pick as the Routing tab (CM's root, else CM's drive), never just the first copy scanned.
    roots = [f.path for f in (last.sims if last else []) if f.title_id == "assetto-corsa"]
    cm_root = acstack.cm_ac_root()
    if cm_root and os.path.isdir(cm_root):
        out["assetto-corsa"] = cm_root
    elif len(roots) > 1:
        out["assetto-corsa"] = acstack.detect(roots, acstack.find_cm_exes(roots, winapi.fixed_drives())).ac_root
    return out
