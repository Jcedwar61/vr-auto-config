"""Auto-tune: read one run's frame log, find the limit, pick the next step, and save Tuned.

From the plan ("Presets and auto-tune", "When the CPU is the limit"):
- Budget: 11.1 ms at 90Hz, 12.5 ms at 80Hz, 13.9 ms at 72Hz.
- Stop when 99% of frames land at least 10% under budget (15% for F1 25, for its wobble bug).
- GPU-limited: render quality down in 0.05 steps, then the refresh rate.
  Quest 3: VDXR's render-resolution % (95-105) is the fine step, VD's quality preset the coarse one.
- CPU-limited: the CPU steps in order, each tested before the next.
- Headroom: render quality up (clarity goal only), never back to a value that already failed.
shortcut: auto-tune changes headset resolution and refresh only; in-game CPU steps are asked of
you and then tested. Upgrade when the in-game config editors have proven reliable.
"""
from __future__ import annotations

import dataclasses
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from .catalog import Title
from .framelogs import FrameLog
from .paths import data_dir

BUDGET_MS = {90: 11.1, 80: 12.5, 72: 13.9}
REFRESH_STEPS = {"Crystal Light": [90, 72], "Quest 3": [90, 80, 72]}
RQ_STEP, RQ_MIN, RQ_MAX = 0.05, 0.5, 1.5
VD_PCT = [105, 100, 95]
VD_QUALITY = ["Godlike", "Ultra", "High", "Medium", "Low", "Potato"]
STEAMVR_TITLES = {"automobilista-2", "f1-25"}   # XRFrameTools can't see these: SteamVR timing instead

# The CPU steps, in the plan's order. "app" ones the app does itself; "ask" ones you do in the game.
CPU_STEPS = [
    ("placement", "app", "Check which cores the sim runs on (a sim on the wrong cores looks CPU-limited)."),
    ("ai_cars", "ask", "Lower the AI or visible-car count (the biggest CPU setting in ACC, LMU and AMS2)."),
    ("mirrors", "ask", "Use virtual mirrors, or lower mirror quality and mirror frame rate."),
    ("single_pass", "ask", "Check single-pass rendering is on: CSP's Single Pass Stereo in AC, MVP in iRacing."),
    ("refresh", "app", "Lower the refresh rate."),
    ("reprojection", "app", "Turn on reprojection (Pimax Smart Smoothing or VD's SSW). A trade-off: it adds smearing."),
]
SINGLE_PASS_TITLES = {"assetto-corsa", "iracing"}


def margin_for(title_id: str) -> float:
    return 0.15 if title_id == "f1-25" else 0.10


def budget(hz: int) -> float:
    return BUDGET_MS.get(int(hz), round(1000 / hz, 1))


def _pct(values: list[float], weights: list[int] | None, q: float) -> float:
    if not values:
        return 0.0
    pairs = sorted(zip(values, weights or [1] * len(values)))
    total = sum(w for _, w in pairs)
    acc = 0
    for v, w in pairs:
        acc += w
        if acc >= q * total:
            return v
    return pairs[-1][0]


@dataclass
class Reading:
    hz: int
    budget: float
    target: float
    frames: int
    gpu_p99: float | None
    cpu_p99: float | None
    interval_p99: float
    under_target: float          # share of frames at least the margin under budget
    held: float                  # share of frames that kept the refresh rate
    limit: str                   # "gpu", "cpu" or "none"
    gpu_estimated: bool = False

    def line(self) -> str:
        def ms(v):
            return "?" if v is None else f"{v:.1f} ms"
        return (f"{self.frames} frames at {self.hz}Hz (budget {self.budget} ms, target {self.target:.1f} ms): "
                f"GPU 99th {ms(self.gpu_p99)}{' (from GPU load)' if self.gpu_estimated else ''}, "
                f"CPU 99th {ms(self.cpu_p99)}, {self.under_target:.0%} of frames under target, "
                f"{self.held:.0%} held {self.hz} fps.")


def read(log: FrameLog, hz: int, title_id: str) -> Reading:
    b = budget(hz)
    target = b * (1 - margin_for(title_id))
    w = log.weight or None
    held = sum(wt for iv, wt in zip(log.interval, w or [1] * len(log.interval)) if iv <= b * 1.05) / max(1, log.frames)
    gpu = log.gpu or None
    gpu_est = False
    if not gpu and log.gpu_load:
        # No GPU time in the log: GPU work is about the frame time times the GPU's busy share.
        load = _pct(log.gpu_load, None, 0.95) / 100
        frame = max(b, _pct(log.interval, w, 0.5))
        gpu, gpu_est = [frame * load] * len(log.interval), True
    cpu = log.cpu or None
    cost = []
    for i, iv in enumerate(log.interval):
        parts = [x[i] for x in (gpu, cpu) if x]
        cost.append(max(parts) if parts else iv)
    under = sum(wt for c, wt in zip(cost, w or [1] * len(cost)) if c <= target) / max(1, log.frames)
    if not (gpu or cpu):
        under = held if _pct(log.interval, w, 0.99) <= b * 1.02 else 0.0  # interval only: can't see headroom
    g99 = _pct(gpu, w, 0.99) if gpu else None
    c99 = _pct(cpu, w, 0.99) if cpu else None
    if under >= 0.99:
        limit = "none"
    elif g99 is not None and (c99 is None or g99 >= c99):
        limit = "gpu"
    elif c99 is not None:
        limit = "cpu"
    else:
        limit = "gpu" if (log.gpu_load and _pct(log.gpu_load, None, 0.5) >= 95) else "cpu"
    return Reading(hz, b, round(target, 2), log.frames, g99, c99, _pct(log.interval, w, 0.99), under, held, limit, gpu_est)


# ---------- the state of one tuning run, per title and headset ----------

@dataclass
class TuneState:
    title_id: str
    headset: str
    goal: str = "smoothness"         # or "clarity"
    condition: str = ""              # e.g. "night, wet, full grid"
    render_quality: float = 0.85     # Crystal Light (Pimax Render Quality)
    vd_pct: int = 100                # Quest 3 (VDXR render resolution %)
    vd_quality: str = "Ultra"        # Quest 3 (VD quality preset)
    refresh_hz: int = 90
    reprojection: bool = False
    failed: list = field(default_factory=list)      # settings that missed the target
    cpu_done: list = field(default_factory=list)
    runs: list = field(default_factory=list)
    done: bool = False

    def render_key(self) -> str:
        if self.headset == "Quest 3":
            return f"{self.vd_quality}/{self.vd_pct}%/{self.refresh_hz}"
        return f"{self.render_quality:.2f}/{self.refresh_hz}"


def start_state(title: Title, headset: str, goal: str = "smoothness", condition: str = "") -> TuneState:
    px, vd = title.extra.get("pimax", {}), title.extra.get("vd", {})
    hz = int((vd.get("fps") if headset == "Quest 3" else px.get("refresh_hz")) or 90)
    return TuneState(title.id, headset, goal, condition, float(px.get("render_quality", 0.85)), 100,
                     str(vd.get("quality", "Ultra")), hz if hz in BUDGET_MS else 90)


def _file(kind: str, title_id: str, headset: str) -> Path:
    d = data_dir() / kind
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{title_id}__{headset.replace(' ', '')}.json"


def save_state(st: TuneState) -> None:
    _file("tune", st.title_id, st.headset).write_text(json.dumps(dataclasses.asdict(st), indent=1), encoding="utf-8")


def load_state(title_id: str, headset: str) -> TuneState | None:
    try:
        return TuneState(**json.loads(_file("tune", title_id, headset).read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None


def save_tuned(st: TuneState, r: Reading) -> Path:
    p = _file("tuned", st.title_id, st.headset)
    keep = {"render_quality": st.render_quality} if st.headset == "Crystal Light" else \
        {"vd_quality": st.vd_quality, "vd_pct": st.vd_pct}
    p.write_text(json.dumps({"title_id": st.title_id, "headset": st.headset, "goal": st.goal,
                             "condition": st.condition or "not stated", "refresh_hz": st.refresh_hz,
                             "reprojection": st.reprojection, **keep, "runs": len(st.runs),
                             "result": r.line(), "saved": time.strftime("%Y-%m-%d %H:%M")}, indent=1),
                 encoding="utf-8")
    return p


def load_tuned(title_id: str, headset: str) -> dict | None:
    try:
        return json.loads(_file("tuned", title_id, headset).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---------- the next step ----------

@dataclass
class Step:
    kind: str           # "done", "gpu", "cpu", "headroom", "stuck"
    action: str         # what to change, e.g. "render_quality", "refresh", "vd_pct", "ai_cars", ""
    text: str           # plain words for the user
    by_app: bool = False


def _refresh_down(st: TuneState) -> int | None:
    steps = REFRESH_STEPS.get(st.headset, [90, 72])
    lower = [h for h in steps if h < st.refresh_hz]
    return lower[0] if lower else None


def _gpu_step(st: TuneState) -> Step:
    if st.headset == "Quest 3":
        if st.vd_pct > VD_PCT[-1]:
            st.vd_pct = next(p for p in VD_PCT if p < st.vd_pct)
            return Step("gpu", "vd_pct", f"GPU-limited. In the headset, set VDXR's render resolution to {st.vd_pct}%.")
        i = VD_QUALITY.index(st.vd_quality) if st.vd_quality in VD_QUALITY else 1
        if i + 1 < len(VD_QUALITY):
            st.vd_quality, st.vd_pct = VD_QUALITY[i + 1], 100
            return Step("gpu", "vd_quality", f"GPU-limited. In the headset, set VD's quality to {st.vd_quality} "
                                             "and the render resolution back to 100%.")
    elif round(st.render_quality - RQ_STEP, 2) >= RQ_MIN:
        st.render_quality = round(st.render_quality - RQ_STEP, 2)
        return Step("gpu", "render_quality", f"GPU-limited. Render Quality down to {st.render_quality:.2f}.", True)
    hz = _refresh_down(st)
    if hz:
        st.refresh_hz = hz
        return Step("gpu", "refresh", f"GPU-limited at the lowest render setting. Set the refresh rate to {hz}Hz "
                                      f"in {'Pimax Play' if st.headset == 'Crystal Light' else 'the headset'}.")
    return _reprojection(st, "GPU")


def _reprojection(st: TuneState, what: str) -> Step:
    if not st.reprojection:
        st.reprojection = True
        name = "Pimax Smart Smoothing" if st.headset == "Crystal Light" else "VD's SSW"
        return Step(what.lower(), "reprojection", f"{what}-limited with nothing left to lower. Last resort: turn on "
                                                   f"{name}. It's a trade-off: it adds smearing.",
                    st.headset == "Crystal Light")
    return Step("stuck", "", f"Still {what}-limited with every step used. Lower in-game settings, then tune again.")


def _cpu_step(st: TuneState, title_id: str, placement_ok: bool | None) -> Step:
    for name, who, text in CPU_STEPS:
        if name in st.cpu_done:
            continue
        if name == "single_pass" and title_id not in SINGLE_PASS_TITLES:
            st.cpu_done.append(name)
            continue
        if name == "placement":
            st.cpu_done.append(name)
            if placement_ok is False:
                return Step("cpu", "placement", "CPU-limited, and the sim ran on the wrong cores. Fix placement "
                                                "first (CPU setup tab, or mark it as a game in Game Bar), then run again.")
            continue  # on the right cores (or not watched): go on to the next step now
        if name == "refresh":
            st.cpu_done.append(name)
            hz = _refresh_down(st)
            if hz:
                st.refresh_hz = hz
                return Step("cpu", "refresh", f"CPU-limited. Set the refresh rate to {hz}Hz in "
                                              f"{'Pimax Play' if st.headset == 'Crystal Light' else 'the headset'}.")
            continue
        if name == "reprojection":
            return _reprojection(st, "CPU")
        st.cpu_done.append(name)
        return Step("cpu", name, f"CPU-limited (resolution won't help). {text} Then run again.")
    return _reprojection(st, "CPU")


def next_step(st: TuneState, r: Reading, placement_ok: bool | None = None) -> Step:
    """Decide what to do after a run. Changes st to the next settings to test (and saves Tuned when done)."""
    st.runs.append({"settings": st.render_key(), "reading": r.line(), "limit": r.limit,
                    "when": time.strftime("%Y-%m-%d %H:%M")})
    if r.limit == "none":
        if st.goal == "clarity" and st.headset == "Crystal Light" and not st.reprojection:
            up = round(st.render_quality + RQ_STEP, 2)
            cost = max(x for x in (r.gpu_p99, r.cpu_p99, 0.0) if x is not None)
            tried = f"{up:.2f}/{st.refresh_hz}" in st.failed
            if r.gpu_p99 is not None and cost <= r.target * 0.9 and up <= RQ_MAX and not tried:
                st.render_quality = up
                save_state(st)
                return Step("headroom", "render_quality", f"Headroom. Render Quality up to {up:.2f} for more clarity.", True)
        st.done = True
        save_tuned(st, r)
        save_state(st)
        return Step("done", "", f"Done: {r.under_target:.0%} of frames are at least "
                                f"{margin_for(st.title_id):.0%} under budget. Saved as Tuned.")
    st.failed.append(st.render_key())
    step = _gpu_step(st) if r.limit == "gpu" else _cpu_step(st, st.title_id, placement_ok)
    save_state(st)
    return step


def measured_with(title: Title) -> str:
    return "SteamVR frame timing" if title.id in STEAMVR_TITLES else "XRFrameTools"


def instructions(title: Title, st: TuneState) -> str:
    """What to run for the next test, in plain words."""
    kind = "a live race start against AI at your usual grid size" if any(
        s in st.cpu_done for s in ("ai_cars", "mirrors", "single_pass")) else \
        "the same replay for 2 minutes (night, wet and a full grid, where the sim has them)"
    if st.goal == "clarity" and not st.cpu_done:
        kind = "the same replay for 2 minutes (a solo daytime run is fine for a clarity tune)"
    if st.headset == "Quest 3":
        now = f"VD quality {st.vd_quality}, VDXR resolution {st.vd_pct}%, {st.refresh_hz}Hz (set these in the headset)"
    else:
        now = f"Render Quality {st.render_quality:.2f}, {st.refresh_hz}Hz"
    log = measured_with(title)
    extra = (" Start SteamVR's frame timing and save it when you exit." if log.startswith("SteamVR") else
             " XRFrameTools logging must be on (the button below turns it on for an hour).")
    return (f"Test {len(st.runs) + 1}: {now}. Start {title.name}, run {kind}, then quit the game "
            f"and press Read newest log.{extra}")


# ---------- applying a step (Crystal Light: Pimax Play's per-game file, backed up) ----------

PIMAX_TUNE_KEYS = {"piplay_display_quality_level", "runtime_pixels_per_display_pixel_rate", "runtime_dbg_asw_enable"}


def pimax_changes(title: Title, st: TuneState, game: str = "", remap=None):
    """The Pimax Play changes for this step: Balanced's file and keys with the tuned values swapped in."""
    from . import presets
    px = dict(title.extra.get("pimax", {}), render_quality=st.render_quality, smart_smoothing=st.reprojection)
    t = dataclasses.replace(title, extra=dict(title.extra, pimax=px))
    return [c for c in presets.plan(t, "Crystal Light", game, remap) if c.key in PIMAX_TUNE_KEYS]


def apply_step(title: Title, st: TuneState, game: str = "") -> list[str]:
    from . import backup, presets
    if st.headset != "Crystal Light":
        return ["Nothing for the app to write: Quest 3 settings are set in the headset."]
    changes = pimax_changes(title, st, game)
    blockers = presets.running_blockers(title, changes)
    if blockers:
        raise RuntimeError("Close these first: " + "; ".join(blockers) + ".")
    todo = [c for c in changes if c.status in ("change", "add")]
    if not todo:
        missing = [c for c in changes if c.status == "no-file"]
        return [missing[0].note] if missing else ["Already set."]
    s = backup.start(f"Tune step: {title.name} (Crystal Light)")
    backup.mark_pending(s)  # session-only: cleared when the sim closes, put back after a crash
    return presets.write_changes(changes, s)


# ---------- UEVR games: UEVR's resolution scale (in its per-game config.txt, backed up) ----------

def uevr_scale_step(scale: float, limit: str, goal: str = "smoothness") -> float | None:
    """The next scale to test after a run, in the same 0.05 steps as Render Quality: down when
    GPU-limited, up on headroom for the clarity goal. None: nothing to change (done, or CPU-limited)."""
    if limit == "gpu" and round(scale - RQ_STEP, 2) >= RQ_MIN:
        return round(scale - RQ_STEP, 2)
    if limit == "none" and goal == "clarity" and round(scale + RQ_STEP, 2) <= RQ_MAX:
        return round(scale + RQ_STEP, 2)
    return None


def apply_uevr_scale(game: str, scale: float) -> str:
    """GUI: game is the exe stem (the folder in %APPDATA%/UnrealVRMod). Backs up config.txt, changes
    only UEVR's resolution-scale key, and marks it session-only like the other tune steps."""
    from . import backup, uevr, winapi
    procs = winapi.process_names() or set()
    if game.lower() in procs:
        raise RuntimeError(f"Close {game} first: UEVR saves its config.txt when the game exits.")
    if not uevr.config_path(game).parent.is_dir():
        raise RuntimeError(f"No UEVR profile folder for {game} yet. Install a profile, or inject once, first.")
    s = backup.start(f"Tune step: {game} (UEVR resolution scale)")
    backup.mark_pending(s)
    uevr.write_scale(game, scale, s)
    return f"UEVR resolution scale set to {uevr.read_scale(game):.2f} for {game}."
