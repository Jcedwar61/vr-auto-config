"""Runtime routing and launching for all 13 sims (milestone 2 did AC, iRacing and AMS2).

Before every launch the app checks: a headset is on, the system OpenXR runtime
matches it, system-wide OpenComposite is off, and OpenComposite sims have the
DLL in place. A DLL that a game update replaced is put back automatically
(backed up first). A runtime switch needs admin, so it is offered, not forced.
"""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import backup, headset, opencomposite, presets, runtimes, settings, winapi, xrlayers
from .catalog import Title

RUNTIME_WORD = {"pimax": "Pimax OpenXR", "vdxr": "VDXR", "steamvr": "SteamVR"}


@dataclass
class Step:
    name: str
    ok: bool | None
    detail: str
    fix_label: str = ""
    fix: Callable[[], str] | None = None


def route_word(title: Title, headset_name: str) -> str:
    xr = RUNTIME_WORD.get(runtimes.wanted_for(headset_name), "the headset's OpenXR runtime")
    if title.runtime == "opencomposite":
        return f"OpenComposite → {xr}"
    if title.runtime == "steamvr":
        return "SteamVR (Pimax driver)" if headset_name == "Crystal Light" else "SteamVR through VD (untested)"
    return xr


def oc_folders(title: Title, paths: list[str]) -> list[Path]:
    sub = title.extra.get("opencomposite_dir", "")
    return [Path(p) / sub for p in paths] if title.runtime == "opencomposite" else []


def preflight(title: Title, paths: list[str], headset_name: str, auto_fix_dll: bool = True) -> list[Step]:
    steps: list[Step] = []
    if headset_name in ("No headset", ""):
        steps.append(Step("Headset", False, "No headset found, so the launch is held. Turn the headset on."))
    elif headset_name == "Crystal Light and Quest 3":
        steps.append(Step("Headset", False, "Both headsets look connected. Disconnect one."))
    else:
        steps.append(Step("Headset", True, headset_name))

    want = runtimes.wanted_for(headset_name)
    cur = runtimes.active()
    if want:
        ok = bool(cur and cur.kind == want)
        steps.append(Step("System OpenXR runtime", ok,
                          f"{cur.name if cur else 'none'}" + ("" if ok else f" (should be {RUNTIME_WORD[want]})"),
                          "" if ok else f"Switch to {RUNTIME_WORD[want]} (admin prompt)",
                          None if ok else lambda: runtimes.switch_to(want, f"System runtime to {RUNTIME_WORD[want]}")))

    oc_on = runtimes.system_opencomposite_on()
    steps.append(Step("System-wide OpenComposite off", not oc_on,
                      "On: it would break SteamVR games like AMS2." if oc_on else "Off.",
                      "Switch it off" if oc_on else "", runtimes.system_opencomposite_off if oc_on else None))

    for folder in oc_folders(title, paths):
        st = opencomposite.check(folder)
        if st.state in ("valve", "old-opencomposite") and auto_fix_dll and folder.is_dir():
            try:  # a game update put Valve's DLL back: fix it, as the plan says
                opencomposite.install(folder, title.name)
                st = opencomposite.check(folder)
            except Exception as e:
                st = opencomposite.DllState(folder, "error", str(e))
        ok = st.state == "ok"
        steps.append(Step(f"OpenComposite DLL ({folder})", ok, st.detail,
                          "Place it" if st.state in ("valve", "old-opencomposite", "missing") else "",
                          (lambda f=folder: opencomposite.install(f, title.name))
                          if st.state in ("valve", "old-opencomposite", "missing") else None))
    if auto_fix_dll and headset_name == "Crystal Light":
        try:  # Pimax Play resets Quad Views when it restarts, so set it again before the launch
            note = presets.reapply_quad_views(title)
        except Exception as e:
            note = f"Couldn't set Quad Views again: {e}"
        if note:
            steps.append(Step("Pimax Quad Views", None, note))
    if headset_name == "Crystal Light":
        ver = headset.pimax_play_version()
        old = headset.pimax_play_too_old(ver) if ver else None
        steps.append(Step("Pimax Play version", True if old is False else None,  # a warning, not a block
                          f"{ver}: update Pimax Play (1.44.2 or 2.0.2 and newer fix Pimax OpenXR with OpenComposite)."
                          if old else ver if old is False else "Couldn't read Pimax Play's version."))
    try:
        layer_notes = xrlayers.warnings(title)
    except Exception as e:  # a warning only: never hold the launch over it
        layer_notes = [f"Couldn't read the OpenXR layers: {e}"]
    for note in layer_notes:
        steps.append(Step("OpenXR layers", None, note))
    if title.anti_cheat == "blocked":
        steps.append(Step("Anti-cheat", None, "No files are changed in this game; it uses the system runtime only."))
    return steps


def ready(steps: list[Step]) -> bool:
    return all(s.ok is not False for s in steps)


def get_ready(title: Title, paths: list[str], headset_name: str) -> list[str]:
    """Tray "Get ready for…": for sims you start from their own launcher (iRacing, Content Manager).
    Runs the same preflight as launch, with auto fixes (DLL, Quad Views), and returns lines for a
    tray notice. Fixes that need a click (runtime switch) are named, not done."""
    steps = preflight(title, paths, headset_name, auto_fix_dll=True)
    mark = {True: "OK", False: "Needs a fix", None: "Note"}
    lines = [f"Ready for {title.name}. Drive from its launcher." if ready(steps)
             else f"{title.name} isn't ready yet:"]
    for s in steps:
        lines.append(f"{mark[s.ok]}: {s.name}: {s.detail}" + (f" (open the app: {s.fix_label})" if s.fix_label else ""))
    return lines


# --- EA WRC runtime exception: opt-in, settings key "wrc_steamvr_openxr" (default off) ---

WRC_LABEL = "{}: system runtime to SteamVR"  # "Name: ..." so backup.session_ended(name) clears it


def _wrc_on(title: Title) -> bool:
    return title.id == "ea-wrc" and bool(settings.load().get("wrc_steamvr_openxr", False))


def wrc_before_launch(title: Title) -> str:
    """GUI: call after preflight, right before starting EA WRC. Switches the system OpenXR runtime
    to SteamVR (admin prompt), backed up and marked pending so a crash puts it back. "" when off."""
    if not _wrc_on(title):
        return ""
    cur = runtimes.active()
    if cur and cur.kind == "steamvr":
        return ""
    s = backup.start(WRC_LABEL.format(title.name))
    backup.mark_pending(s)
    msg = runtimes.switch_to("steamvr", s.m["label"], session=s)
    now = runtimes.active()
    if not (now and now.kind == "steamvr"):
        backup.clear_pending(s)
    return msg


def wrc_after_close(title: Title) -> str:
    """GUI: call when EA WRC closes. Puts the system runtime back (admin prompt) and clears pending."""
    if title.id != "ea-wrc":
        return ""
    label = WRC_LABEL.format(title.name)
    todo = [i for i in backup.sessions() if i.label == label and not i.restored and i.items]
    if not todo:
        return ""
    log = backup.restore_many(todo)
    return "System OpenXR runtime put back after EA WRC." if not any("Could not" in l for l in log) else " ".join(log)


def launch(title: Title, paths: list[str], cm_exes: list[str]) -> str:
    """Start the title the way you'd normally start it."""
    if title.id == "assetto-corsa" and cm_exes:
        _start(cm_exes[0])
        return "Started Content Manager. Drive from there as usual."
    if title.id == "iracing":
        for p in paths:
            ui = Path(p) / "iRacingUI.exe"
            if ui.exists():
                _start(str(ui))
                return "Started iRacing. Drive from its UI as usual."
    if title.steam_app_id and any("steamapps" in p.lower() for p in paths):
        _start(f"steam://rungameid/{title.steam_app_id}")
        return f"Asked Steam to start {title.name}."
    return f"Start {title.name} from its own launcher (EA app or similar). It's already routed."


def _start(target: str) -> None:
    if winapi.IS_WINDOWS:
        os.startfile(target)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", target])


def background_fix(titles: list[Title], sim_paths: dict[str, list[str]], procs: set[str]) -> list[str]:
    """Called every poll: if Content Manager is open (but AC isn't running yet), make
    sure AC's DLL is in place, so launches from CM are covered too."""
    notes = []
    if "content manager" in procs and "acs" not in procs:
        for t in titles:
            if t.id != "assetto-corsa":
                continue
            for folder in oc_folders(t, sim_paths.get(t.id, [])):
                st = opencomposite.check(folder)
                if st.state in ("valve", "old-opencomposite") and folder.is_dir():
                    try:
                        notes.append(opencomposite.install(folder, t.name))
                    except Exception as e:
                        notes.append(f"Couldn't put OpenComposite back in {folder}: {e}")
    return notes
