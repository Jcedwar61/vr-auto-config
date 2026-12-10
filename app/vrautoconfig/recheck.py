"""Re-check after updates: the versions in use at each tune, so a game, NVIDIA driver or
Pimax Play update can be spotted and a quick check run offered.

GUI / tune code: call record(title, [game exe paths]) after a tune. At app start or before a
launch, call changed_since_tune(title, [game exe paths]); if it returns anything, show a tray
notice offering a quick check run, listing the returned lines. Reads only; it writes just
its own JSON in the app's data folder.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import framelogs, winapi
from .paths import data_dir

FILE = "tune-versions.json"
PIMAX_EXE = r"C:\Program Files\Pimax\PimaxClient\pimaxui\PimaxClient.exe"


def nvidia_driver() -> str:
    exe = framelogs.nvidia_smi()
    if not exe:
        return ""
    out = winapi.run([exe, "--query-gpu=driver_version", "--format=csv,noheader"], 15)
    return out.strip().splitlines()[0].strip() if out.strip() else ""


def pimax_play() -> str:
    if os.path.isfile(PIMAX_EXE):
        return winapi.file_version(PIMAX_EXE)
    base = r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    for k in winapi.reg_subkeys(base):
        v = winapi.reg_values(base + "\\" + k)
        if str(v.get("DisplayName", "")).lower().replace(" ", "") == "pimaxplay":
            return str(v.get("DisplayVersion", ""))
    return ""


def current(paths: list[str]) -> dict[str, str]:
    """Version of each game .exe, the NVIDIA driver and Pimax Play ("" when not found)."""
    v = {f"Game ({Path(p).name})": winapi.file_version(p) or _stamp(p) for p in paths}
    v["NVIDIA driver"] = nvidia_driver()
    v["Pimax Play"] = pimax_play()
    return v


def _stamp(path: str) -> str:
    # Many game .exes carry no version info; size and date still change on an update.
    try:
        st = os.stat(path)
        return f"size {st.st_size}, date {int(st.st_mtime)}"
    except OSError:
        return ""


def _load() -> dict:
    try:
        return json.loads((data_dir() / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _id(title) -> str:
    return getattr(title, "id", None) or str(title)


def record(title, paths: list[str]) -> dict[str, str]:
    """Call after a tune: stores today's versions for this title."""
    data = _load()
    data[_id(title)] = current(paths)
    (data_dir() / FILE).write_text(json.dumps(data, indent=1), encoding="utf-8")
    return data[_id(title)]


def changed_since_tune(title, paths: list[str]) -> list[str]:
    """What changed since the last record() for this title, as plain lines. [] if nothing did,
    or if the title was never tuned. A part that can't be read now isn't counted as a change."""
    old = _load().get(_id(title))
    if not old:
        return []
    out = []
    for k, v in current(paths).items():
        if v and old.get(k) and v != old[k]:
            out.append(f"{k}: {old[k]} -> {v}")
    return out
