"""Every session on the 7950X3D: the SteamVR power-plan guard and the placement watch.

- SteamVR guard: if SteamVR switches Windows off Balanced while it starts, put Balanced back.
  Only when Balanced was the plan before SteamVR started, so a plan you chose yourself is left alone.
- Placement watch: for the first minutes of a session, compare how busy the cache cores are with the
  other cores. shortcut: this reads load on each core, not each thread's core, so it can misread a
  sim that uses few threads. Upgrade when it flags a sim wrongly.
- Game Bar first: the first time a sim lands on the wrong cores, you're asked to mark it as a game in
  Game Bar. Only if it's still wrong after that is it pinned to the cache cores, at every launch.
  Never pinned while Game Bar handles it, and never in anti-cheat titles until that's been checked.
  shortcut: a sim restarted by its own launcher loses the pin. Upgrade when that happens with one of your sims.
"""
from __future__ import annotations

import ctypes
import json
import time
from typing import Callable

from . import backup, cpucheck, winapi
from .catalog import Title
from .paths import data_dir


# ---------- SteamVR power-plan guard ----------

class PowerGuard:
    def __init__(self, get_plan: Callable[[], str] = backup.active_power_plan,
                 set_plan: Callable[[str], None] = backup.set_power_plan):
        self.get, self.set = get_plan, set_plan
        self.before = ""

    def poll(self, procs: set[str]) -> str:
        """Call every poll. Returns a notice when it put Balanced back."""
        if "vrserver" not in procs:
            self.before = self.get()
            return ""
        if self.before != backup.BALANCED:
            return ""
        now = self.get()
        if now and now != backup.BALANCED:
            try:
                self.set(backup.BALANCED)
            except Exception as e:
                return f"SteamVR changed the power plan, and switching back to Balanced failed: {e}"
            return "SteamVR switched the power plan; it's back on Balanced (AMD's core parking needs it)."
        return ""


# ---------- per-core load ----------

class _PPI(ctypes.Structure):  # SYSTEM_PROCESSOR_PERFORMANCE_INFORMATION
    _fields_ = [("Idle", ctypes.c_longlong), ("Kernel", ctypes.c_longlong), ("User", ctypes.c_longlong),
                ("Dpc", ctypes.c_longlong), ("Interrupt", ctypes.c_longlong), ("Count", ctypes.c_ulong)]


def core_times() -> list[tuple[int, int]]:
    """(busy, total) 100ns ticks per logical CPU since boot."""
    if not winapi.IS_WINDOWS:
        return []
    import os
    n = os.cpu_count() or 1
    arr = (_PPI * n)()
    ret = ctypes.c_ulong()
    if ctypes.windll.ntdll.NtQuerySystemInformation(8, ctypes.byref(arr), ctypes.sizeof(arr), ctypes.byref(ret)):
        return []
    return [(p.Kernel + p.User - p.Idle, p.Kernel + p.User) for p in arr]


def loads(a: list[tuple[int, int]], b: list[tuple[int, int]]) -> list[float]:
    return [100 * (b2 - b1) / max(1, t2 - t1) for (b1, t1), (b2, t2) in zip(a, b)]


def judge(per_core: list[float], cache: list[int]) -> bool | None:
    """True = busy on the cache cores, False = busy on the other cores, None = too little load to tell."""
    if not per_core or not cache:
        return None
    on = [per_core[i] for i in cache if i < len(per_core)]
    off = [v for i, v in enumerate(per_core) if i not in set(cache)]
    if not on or not off:
        return None
    a, b = sum(on) / len(on), sum(off) / len(off)
    if max(a, b) < 15:
        return None
    return not (b > a * 1.2)


def cache_cores() -> list[int]:
    groups = cpucheck.l3_groups()
    return max(groups)[1] if len(groups) >= 2 else []


def watch(running: Callable[[], bool], seconds: int = 180, every: float = 5.0,
          sample=core_times, sleep=time.sleep, cache: list[int] | None = None) -> bool | None:
    """Sample per-core load while the sim runs, for the first few minutes. One cheap system call each time."""
    cache = cache_cores() if cache is None else cache
    votes: list[bool] = []
    last = sample()
    end = time.monotonic() + seconds
    while time.monotonic() < end and running():
        sleep(every)
        now = sample()
        v = judge(loads(last, now), cache)
        if v is not None:
            votes.append(v)
        last = now
    if len(votes) < 3:
        return None
    return sum(votes) >= len(votes) / 2


# ---------- Game Bar first, pinning as the fallback ----------

def _state_file():
    return data_dir() / "placement.json"


def _state() -> dict:
    try:
        return json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def placement(title_id: str) -> dict:
    return _state().get(title_id, {})


def can_pin(title: Title) -> bool:
    return title.anti_cheat == "none"


def record(title: Title, ok: bool | None) -> str:
    """After a watch: remember the result and say what happens next. Returns a line for the notice."""
    if ok is None:
        return ""
    d = _state()
    s = d.setdefault(title.id, {})
    s["last"] = "cache cores" if ok else "wrong cores"
    s["when"] = time.strftime("%Y-%m-%d %H:%M")
    msg = ""
    if ok:
        msg = f"{title.name} ran on the cache cores."
    elif s.get("pin"):
        msg = f"{title.name} ran on the wrong cores even pinned. Check the CPU setup tab."
    elif not s.get("asked_gamebar"):
        s["asked_gamebar"] = s["when"]
        msg = (f"{title.name} ran on the wrong cores. Next time it's running, press Win+G, open Settings and tick "
               "'Remember this is a game'. That's how AMD's driver finds it.")
    elif can_pin(title):
        s["pin"] = True
        msg = f"{title.name} still ran on the wrong cores, so it'll be pinned to the cache cores at every launch."
    else:
        msg = (f"{title.name} still ran on the wrong cores. It has anti-cheat, so it isn't pinned until pinning "
               "is confirmed safe for it.")
    _state_file().write_text(json.dumps(d, indent=1), encoding="utf-8")
    return msg


def pids(name: str) -> list[int]:
    out = winapi.run(["tasklist", "/fo", "csv", "/nh", "/fi", f"IMAGENAME eq {name}"], 30)
    res = []
    for line in out.splitlines():
        parts = line.strip('"').split('","')
        if len(parts) > 1 and parts[0].lower() == name.lower() and parts[1].isdigit():
            res.append(int(parts[1]))
    return res


def pin(title: Title, cores: list[int] | None = None) -> str:
    """Pin the running sim to the cache cores (only when placement says so). Lasts until it exits."""
    if not (placement(title.id).get("pin") and can_pin(title) and winapi.IS_WINDOWS):
        return ""
    cores = cache_cores() if cores is None else cores
    if not cores:
        return ""
    mask = sum(1 << c for c in cores)
    k32 = ctypes.windll.kernel32
    done = 0
    for exe in title.exe_names:
        for pid in pids(exe):
            h = k32.OpenProcess(0x0200 | 0x0400, False, pid)  # SET_INFORMATION | QUERY_INFORMATION
            if h:
                done += bool(k32.SetProcessAffinityMask(h, ctypes.c_size_t(mask)))
                k32.CloseHandle(h)
    return f"Pinned {title.name} to the cache cores." if done else ""

