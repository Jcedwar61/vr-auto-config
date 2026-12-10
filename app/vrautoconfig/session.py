"""Watching VR sessions: which sim started and stopped, for the tray notices.

At launch: a short notice (headset · title · runtime · preset), the pin if placement needs one,
and the placement watch. After the session: one line, such as "held 90 fps on 99% of frames",
plus what the placement watch found.
"""
from __future__ import annotations

import time

from . import framelogs, tune
from .catalog import Title


class SessionWatch:
    def __init__(self, titles: list[Title]):
        self.titles = titles
        self.running: dict[str, float] = {}     # title id -> start time

    def poll(self, procs: set[str], now: float | None = None) -> list[tuple[str, Title, float]]:
        """("start" | "end", title, start time) for each change since the last poll."""
        now = time.time() if now is None else now
        out = []
        for t in self.titles:
            up = any(e.lower().removesuffix(".exe") in procs for e in t.exe_names)
            if up and t.id not in self.running:
                self.running[t.id] = now
                out.append(("start", t, now))
            elif not up and t.id in self.running:
                out.append(("end", t, self.running.pop(t.id)))
        return out


def hz_for(title: Title, headset: str) -> int:
    tuned = tune.load_tuned(title.id, headset)
    if tuned:
        return int(tuned["refresh_hz"])
    src = title.extra.get("vd", {}).get("fps") if headset == "Quest 3" else title.extra.get("pimax", {}).get("refresh_hz")
    return int(src or 90)


def preset_word(title: Title, headset: str) -> str:
    return "Tuned" if tune.load_tuned(title.id, headset) else "Balanced"


def after_line(title: Title, headset: str, started: float, placement_msg: str = "", log=None) -> str:
    """One line after a session. Frame numbers only if an XRFrameTools log was written during it."""
    return after_record(title, headset, started, placement_msg, log)[0]


def after_record(title: Title, headset: str, started: float, placement_msg: str = "", log=None,
                 now: float | None = None) -> tuple[str, dict]:
    """after_line's line, plus the history record for history.append (held is None without frame numbers)."""
    held = None
    parts = []
    if log is None and title.id not in tune.STEAMVR_TITLES:
        try:
            log = framelogs.newest_xrframetools(since=started)
        except Exception:
            log = None
    if log and log.interval:
        hz = hz_for(title, headset)
        r = tune.read(log, hz, title.id)
        held = float(r.held)
        parts.append(f"{title.name}: held {hz} fps on {r.held:.0%} of frames")
    if placement_msg:
        parts.append(placement_msg)
    now = time.time() if now is None else now
    rec = {"date": time.strftime("%Y-%m-%d %H:%M", time.localtime(now)), "sim": title.name, "title_id": title.id,
           "headset": headset, "preset": preset_word(title, headset), "held": held,
           "minutes": round(max(0.0, now - started) / 60, 1), "placement": placement_msg}
    return ". ".join(parts), rec
