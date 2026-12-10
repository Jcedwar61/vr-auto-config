r"""Session history: one JSON line per VR session, in %LOCALAPPDATA%\VRAutoConfig\history.jsonl (last 2000 kept)."""
from __future__ import annotations

import json

from .paths import data_dir

FILE = "history.jsonl"
CAP = 2000
FIELDS = ("date", "sim", "title_id", "headset", "preset", "held", "minutes", "placement")


def _read() -> list[dict]:
    try:
        lines = (data_dir() / FILE).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if isinstance(d, dict):
            out.append(d)
    return out


def append(record: dict) -> None:
    rows = _read() + [{k: record.get(k) for k in FIELDS}]
    (data_dir() / FILE).write_text("".join(json.dumps(r) + "\n" for r in rows[-CAP:]), encoding="utf-8")


def load(sim: str | None = None) -> list[dict]:
    """Newest first; only one sim's sessions when sim is given."""
    return [r for r in reversed(_read()) if sim is None or r.get("sim") == sim]


def summary() -> list[dict]:
    """Per sim: sessions, total minutes, average held (None if never measured), last date. Most recent first."""
    out: dict[str, dict] = {}
    for r in load():
        s = out.setdefault(r.get("sim") or "?", {"sim": r.get("sim") or "?", "sessions": 0, "minutes": 0.0,
                                                 "_held": [], "last": r.get("date", "")})
        s["sessions"] += 1
        s["minutes"] += float(r.get("minutes") or 0)
        if r.get("held") is not None:
            s["_held"].append(float(r["held"]))
    for s in out.values():
        h = s.pop("_held")
        s["avg_held"] = sum(h) / len(h) if h else None
        s["minutes"] = round(s["minutes"], 1)
    return list(out.values())


def recent_titles(n: int = 5) -> list[str]:
    out: list[str] = []
    for r in load():
        tid = r.get("title_id")
        if tid and tid not in out:
            out.append(tid)
            if len(out) == n:
                break
    return out
