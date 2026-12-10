"""Export and import the app's own settings as a zip (to move them to another PC, or keep a copy).

Only the app's small settings files. Never backups, tools, the OpenComposite DLLs or quarantine.
Import backs up every file it replaces first, so it can be undone from the Backups tab.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

from . import backup, tools
from .paths import data_dir

FILES = ("settings.json", "applied-presets.json", "uevr-approved.json", "uevr-builds.json", "uevr-picks.json",
         "placement.json", "tune-versions.json", "history.jsonl")
TUNED = re.compile(r"^tuned/[\w.-]+\.json$")   # tune.save_tuned: tuned\<title>__<headset>.json
MAX_BYTES, MAX_FILES = 20 * 2**20, 500


def allowed(rel: str) -> bool:
    return rel in FILES or bool(TUNED.match(rel))


def _local_files() -> list[str]:
    d = data_dir()
    out = [f for f in FILES if (d / f).is_file()]
    if (d / "tuned").is_dir():
        out += [f"tuned/{p.name}" for p in sorted((d / "tuned").glob("*.json"))]
    return [f for f in out if allowed(f)]


def export(zip_path: str | Path) -> list[str]:
    """Write the zip. Returns the files put in it."""
    names = _local_files()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in names:
            zf.write(data_dir() / rel, rel)
    return names


def _members(zf: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    """The zip's files, after the same checks tools.extract makes, plus: only names from the allowed list."""
    infos = zf.infolist()
    if len(infos) > MAX_FILES:
        raise tools.UnsafeZip(f"too many files ({len(infos)})")
    if sum(i.file_size for i in infos) > MAX_BYTES:
        raise tools.UnsafeZip("it unpacks to more than 20 MB")
    out = []
    for i in infos:
        rel = str(tools.safe_name(i.filename))
        if tools.is_link(i):
            raise tools.UnsafeZip(f"'{i.filename}' is a link")
        if i.is_dir():
            continue
        if not allowed(rel):
            raise tools.UnsafeZip(f"'{i.filename}' isn't one of the app's settings files")
        out.append(i)
    return out


def preview(zip_path: str | Path) -> list[str]:
    """The files an import would write (relative to the app's data folder). Raises tools.UnsafeZip if unsafe."""
    with zipfile.ZipFile(zip_path) as zf:
        return [str(tools.safe_name(i.filename)) for i in _members(zf)]


def import_zip(zip_path: str | Path) -> list[str]:
    """Back up every file it replaces (one 'Settings import' backup), then write them. Returns log lines."""
    d = data_dir()
    with zipfile.ZipFile(zip_path) as zf:
        members = _members(zf)
        if not members:
            return ["Nothing to import: the zip has none of the app's settings files."]
        s = backup.start("Settings import")
        log = []
        for i in members:
            rel = str(tools.safe_name(i.filename))
            target = d.joinpath(*rel.split("/"))
            s.backup_file(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(zf.read(i))
            log.append(f"Imported {rel}")
    return log + ["Restart the app so every setting is read again."]
