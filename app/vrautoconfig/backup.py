"""Backups and one-click restore.

Every file, registry value or power plan is copied into a session folder
before it changes. Restore puts the whole session back. A restore-pending
file covers per-session changes, so a crash never leaves things half-changed.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from . import winapi
from .paths import data_dir

PENDING = "restore-pending.json"


def _root() -> Path:
    r = data_dir() / "backups"
    r.mkdir(parents=True, exist_ok=True)
    return r


@dataclass
class SessionInfo:
    id: str
    label: str
    created: str
    items: int
    restored: bool


class Session:
    def __init__(self, folder: Path, manifest: dict):
        self.folder = folder
        self.m = manifest
        self.failed: list[str] = []

    @property
    def id(self) -> str:
        return self.folder.name

    def _save(self) -> None:
        (self.folder / "manifest.json").write_text(json.dumps(self.m, indent=1), encoding="utf-8")

    # --- backing up ---

    def backup_file(self, path: str | Path) -> None:
        path = Path(path)
        if any(i["kind"] == "file" and i["path"] == str(path) for i in self.m["items"]):
            return  # first copy wins: it's the original
        item = {"kind": "file", "path": str(path), "existed": path.exists()}
        if path.exists():
            copy = self.folder / "files" / f"{len(self.m['items']):04d}_{path.name}"
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, copy)
            item["copy"] = str(copy.relative_to(self.folder))
        self.m["items"].append(item)
        self._save()

    def backup_reg(self, key: str, name: str) -> None:
        if any(i["kind"] == "reg" and i["key"] == key and i["name"] == name for i in self.m["items"]):
            return
        item = {"kind": "reg", "key": key, "name": name, "existed": False}
        if winapi.IS_WINDOWS:
            hive, sub = winapi._hive(key)
            try:
                with winapi.winreg.OpenKey(hive, sub) as k:
                    value, typ = winapi.winreg.QueryValueEx(k, name)
                item.update(existed=True, value=value, type=typ)
            except OSError:
                pass
        self.m["items"].append(item)
        self._save()

    def backup_power_plan(self) -> None:
        if any(i["kind"] == "powerplan" for i in self.m["items"]):
            return
        self.m["items"].append({"kind": "powerplan", "guid": active_power_plan()})
        self._save()

    # --- restoring ---

    def restore(self) -> list[str]:
        """Put everything back, newest change first. Returns a line per item."""
        log, failed = [], []
        for item in reversed(self.m["items"]):
            try:
                log.append(_restore_item(self.folder, item))
            except Exception as e:  # keep going: restore as much as possible
                what = item.get('path') or item.get('key') or item['kind']
                failed.append(str(what))
                log.append(f"Could not restore {what}: {e}")
        self.failed = failed
        if failed:  # stays unrestored, so it can be tried again
            log.append(f"Not marked restored: {len(failed)} item(s) failed ({', '.join(failed)}). Try again.")
        else:
            self.m["restored"] = time.strftime("%Y-%m-%d %H:%M:%S")
            clear_pending(self.id)
        self._save()
        return log


def _restore_item(folder: Path, item: dict) -> str:
    kind = item["kind"]
    if kind == "file":
        target = Path(item["path"])
        if item["existed"]:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(folder / item["copy"], target)
            return f"Restored {target}"
        if target.exists():
            target.unlink()
            return f"Removed {target}, which the app had created"
        return f"{target} was already gone"
    if kind == "reg" and item["key"].upper().startswith("HKLM"):
        from . import runtimes  # HKLM needs admin: one Windows prompt
        if item["existed"]:
            runtimes.elevated_reg_set(item["key"], item["name"], str(item["value"]))
            return f"Restored {item['key']}\\{item['name']}"
        runtimes.elevated_reg_delete(item["key"], item["name"])
        return f"Removed {item['key']}\\{item['name']}, which the app had created"
    if kind == "reg":
        hive, sub = winapi._hive(item["key"])
        wr = winapi.winreg
        if item["existed"]:
            with wr.CreateKeyEx(hive, sub, 0, wr.KEY_SET_VALUE) as k:
                wr.SetValueEx(k, item["name"], 0, item["type"], item["value"])
            return f"Restored {item['key']}\\{item['name']}"
        try:
            with wr.OpenKey(hive, sub, 0, wr.KEY_SET_VALUE) as k:
                wr.DeleteValue(k, item["name"])
        except OSError:
            pass
        return f"Removed {item['key']}\\{item['name']}, which the app had created"
    if kind == "powerplan":
        if item.get("guid"):
            set_power_plan(item["guid"])
        return f"Power plan set back to {item.get('guid')}"
    return f"Unknown backup item {kind}"


def start(label: str) -> Session:
    folder = _root() / time.strftime("%Y%m%d-%H%M%S")
    n = 1
    while folder.exists():
        folder = folder.with_name(folder.name.split("_")[0] + f"_{n}")
        n += 1
    folder.mkdir(parents=True)
    s = Session(folder, {"label": label, "created": time.strftime("%Y-%m-%d %H:%M:%S"), "items": [],
                         "restored": ""})
    s._save()
    return s


def load(session_id: str) -> Session:
    folder = _root() / session_id
    return Session(folder, json.loads((folder / "manifest.json").read_text(encoding="utf-8")))


def sessions() -> list[SessionInfo]:
    out = []
    for f in sorted(_root().iterdir(), reverse=True):
        try:
            m = json.loads((f / "manifest.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append(SessionInfo(f.name, m.get("label", ""), m.get("created", ""), len(m.get("items", [])),
                               bool(m.get("restored"))))
    return out


def for_title(name: str) -> list[SessionInfo]:
    """Sessions that changed this title (presets, tune steps, its DLL, its UEVR profile), not yet restored."""
    import re
    pat = re.compile(rf"(^|: ){re.escape(name)}($| \(|:)")
    return [s for s in sessions() if not s.restored and pat.search(s.label)]


def newest_folder_for(title_name: str) -> Path | None:
    """The newest backup folder for this title, restored or not."""
    import re
    pat = re.compile(rf"(^|: ){re.escape(title_name)}($| \(|:)")
    return next((_root() / s.id for s in sessions() if pat.search(s.label)), None)


# --- cleanup: old sessions that are already restored ---

def _size(folder: Path) -> int:
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())


def total_size() -> int:
    return _size(_root())


def _age_days(info: SessionInfo) -> float | None:
    for text, fmt in ((info.id[:15], "%Y%m%d-%H%M%S"), (info.created, "%Y-%m-%d %H:%M:%S")):
        try:
            return (time.time() - time.mktime(time.strptime(text, fmt))) / 86400
        except ValueError:
            pass
    return None


def _cleanable(info: SessionInfo, days: int, pending: list[str]) -> bool:
    age = _age_days(info)
    return info.restored and info.id not in pending and age is not None and age > days


def cleanup_candidates(days: int = 90) -> list[tuple[SessionInfo, int]]:
    """Restored sessions older than `days` (Self-test ones included), never unrestored or pending ones."""
    pending = _pending_ids()
    return [(s, _size(_root() / s.id)) for s in sessions() if _cleanable(s, days, pending)]


def delete_sessions(infos: list[SessionInfo], days: int = 90) -> list[str]:
    """Delete these backup folders, checking each again first. Only folders inside the backups folder."""
    root, log = _root().resolve(), []
    current = {s.id: s for s in sessions()}
    pending = _pending_ids()
    for info in infos:
        folder = (root / info.id).resolve()
        s = current.get(info.id)
        if folder.parent != root or s is None or not _cleanable(s, days, pending):
            log.append(f"Kept {info.id}: it isn't an old, restored backup.")
            continue
        try:
            shutil.rmtree(folder)
            log.append(f"Deleted {s.label} ({s.created}).")
        except OSError as e:
            log.append(f"Could not delete {info.id}: {e}")
    return log or ["Nothing to delete."]


def restore_many(infos: list[SessionInfo]) -> list[str]:
    """Restore several sessions, newest first, so each file ends up as it was before the oldest one."""
    log = []
    for info in sorted(infos, key=lambda i: i.id, reverse=True):
        log.append(f"— {info.label} ({info.created})")
        log += load(info.id).restore()
    return log or ["Nothing to restore."]


def restore_everything() -> list[str]:
    """Everything back to how it was before the app (every session not yet restored)."""
    return restore_many([s for s in sessions() if not s.restored and not s.label.startswith("Self-test")])


# --- restore pending: for changes meant to last one VR session only ---

def _pending_ids() -> list[str]:
    try:
        d = json.loads((data_dir() / PENDING).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if isinstance(d, dict) and "session" in d:  # the old single-id format
        return [d["session"]]
    return [str(x) for x in d.get("sessions", [])] if isinstance(d, dict) else []


def _write_pending(ids: list[str]) -> None:
    if ids:
        (data_dir() / PENDING).write_text(json.dumps({"sessions": ids}), encoding="utf-8")
    else:
        (data_dir() / PENDING).unlink(missing_ok=True)


def mark_pending(session: "Session | str") -> None:
    sid = session if isinstance(session, str) else session.id
    ids = _pending_ids()
    if sid not in ids:
        _write_pending(ids + [sid])


def clear_pending(session: "Session | str | None" = None) -> None:
    """Clear one session's pending entry, or all of them with no argument."""
    if session is None:
        _write_pending([])
        return
    sid = session if isinstance(session, str) else session.id
    _write_pending([i for i in _pending_ids() if i != sid])


def session_ended(title_name: str) -> None:
    """A sim closed normally: its session-only changes (and XRFrameTools logging) are no longer pending."""
    import re
    pat = re.compile(rf"(^|: ){re.escape(title_name)}($| \(|:)")
    for sid in _pending_ids():
        try:
            label = load(sid).m.get("label", "")
        except (OSError, ValueError):
            label = ""
        if not label or pat.search(label) or label.startswith("XRFrameTools logging"):
            clear_pending(sid)


def recover() -> list[str]:
    """Called at startup: if the app or a game crashed mid-session, put those changes back.
    A session whose restore was partial stays pending, to be tried again next start."""
    keep, log = [], []
    for sid in reversed(_pending_ids()):  # newest first
        try:
            s = load(sid)
            if s.m.get("restored"):
                continue
            log += s.restore()
            if s.failed:
                keep.append(sid)
        except (OSError, ValueError, KeyError) as e:
            log.append(f"A restore was pending but couldn't be read: {e}")
    _write_pending(list(reversed(keep)))
    return log


# --- power plan helpers (used by the CPU check) ---

BALANCED = "381b4222-f694-41f0-9685-ff5bb260df2e"


def active_power_plan() -> str:
    out = winapi.run(["powercfg", "/getactivescheme"])
    import re
    m = re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", out, re.I)
    return m.group(0).lower() if m else ""


def set_power_plan(guid: str) -> None:
    subprocess.run(["powercfg", "/setactive", guid], check=True, capture_output=True,
                   creationflags=winapi.NO_WINDOW)


# --- the milestone 1 check: back up, change, restore, confirm ---

def self_test() -> tuple[bool, list[str]]:
    """Make a test change to the app's own test file (and a test registry value on
    Windows), restore it, and check everything is back. Touches nothing else."""
    log = []
    test_file = data_dir() / "selftest" / "test.ini"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("[test]\nvalue=original\n", encoding="utf-8")
    new_file = test_file.with_name("created.ini")
    new_file.unlink(missing_ok=True)
    key, name = r"HKCU\Software\VRAutoConfig\SelfTest", "Value"

    s = start("Self-test: backup and restore")
    s.backup_file(test_file)
    s.backup_file(new_file)
    test_file.write_text("[test]\nvalue=changed\n", encoding="utf-8")
    new_file.write_text("made by the self-test\n", encoding="utf-8")
    log.append("Changed the test file and created a second one.")
    if winapi.IS_WINDOWS:
        wr = winapi.winreg
        hive, sub = winapi._hive(key)
        with wr.CreateKeyEx(hive, sub, 0, wr.KEY_SET_VALUE) as k:
            wr.SetValueEx(k, name, 0, wr.REG_SZ, "original")
        s.backup_reg(key, name)
        with wr.CreateKeyEx(hive, sub, 0, wr.KEY_SET_VALUE) as k:
            wr.SetValueEx(k, name, 0, wr.REG_SZ, "changed")
        log.append("Changed the test registry value.")

    log += s.restore()
    ok = test_file.read_text(encoding="utf-8") == "[test]\nvalue=original\n" and not new_file.exists()
    if winapi.IS_WINDOWS:
        ok = ok and winapi.reg_get(key, name) == "original"
    log.append("Everything is back as it was." if ok else "Something did not come back. See the lines above.")
    return ok, log
