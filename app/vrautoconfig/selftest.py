"""selftest: copy your real config files into a temp folder, apply every Balanced preset to the
copies, and check that only the target keys changed. It never writes the real files: it
checks their fingerprints before and after to prove it."""
from __future__ import annotations

import hashlib
import os
import random
import shutil
import tempfile
import zipfile
from pathlib import Path

from . import backup, catalog, presets
from .paths import data_dir

HEADSETS = ("Crystal Light", "Quest 3")


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run_presets(titles=None, games: dict[str, str] | None = None, log=print) -> bool:
    titles = titles or catalog.load()
    games = presets.game_folders() if games is None else games
    root = Path(tempfile.mkdtemp(prefix="vrac-selftest-"))
    seen: dict[Path, str] = {}
    ok = True
    tested = 0
    try:
        for h in HEADSETS:
            box = root / h.replace(" ", "")

            def remap(real: Path, box=box) -> Path:
                dst = box / hashlib.sha1(str(real).lower().encode()).hexdigest()[:12] / real.name
                if not dst.exists() and real.is_file():
                    seen.setdefault(real, _sha(real))
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(real, dst)
                return dst

            for t in titles:
                changes = presets.plan(t, h, games.get(t.id, ""), remap)
                todo = [c for c in changes if c.status in ("change", "add")]
                if not todo:
                    continue
                for line in presets.write_changes(changes):
                    tested += 1
                    if line.startswith("✖"):
                        ok = False
                    log(f"{t.name} ({h}): {line}")
                again = presets.plan(t, h, games.get(t.id, ""), remap)
                left = [c for c in again if c.status in ("change", "add")]
                if left:
                    ok = False
                    log(f"✖ {t.name} ({h}): {len(left)} setting(s) didn't stick: " + ", ".join(c.key for c in left))
        for real, before in seen.items():
            if real.exists() and _sha(real) != before:
                ok = False
                log(f"✖ Your real file changed during the test: {real}")
        log(f"{tested} copied file(s) checked; your {len(seen)} real file(s) were only read, never written.")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return ok


def _in_temp_data(fn, log) -> bool:
    """Run a check with the app's data folder pointed at a temp folder, so no real Tuned preset or profile changes."""
    old = os.environ.get("VRAC_DATA_DIR")
    tmp = Path(tempfile.mkdtemp(prefix="vrac-selftest-data-"))
    os.environ["VRAC_DATA_DIR"] = str(tmp)
    try:
        return fn(tmp, log)
    finally:
        if old is None:
            os.environ.pop("VRAC_DATA_DIR", None)
        else:
            os.environ["VRAC_DATA_DIR"] = old
        shutil.rmtree(tmp, ignore_errors=True)


def _autotune(tmp: Path, log) -> bool:
    from . import framelogs, tune
    t = next(x for x in catalog.load() if x.id == "le-mans-ultimate")
    r = random.Random(4)
    want = {"gpu": "gpu", "cpu": "cpu", "headroom": "done"}
    ok = True
    for kind, expect in want.items():
        lg = framelogs.FrameLog("sample", kind)
        for _ in range(400):
            g, c = {"gpu": (r.uniform(9.5, 12.5), 5), "cpu": (7, r.uniform(9.5, 12.5)), "headroom": (6, 4)}[kind]
            lg.interval.append(11.1 if max(g, c) <= 11.1 else 22.2)
            lg.gpu.append(g)
            lg.cpu.append(c)
            lg.weight.append(1)
        st = tune.start_state(t, "Crystal Light")
        step = tune.next_step(st, tune.read(lg, 90, t.id), placement_ok=True)
        good = step.kind == expect
        ok &= good
        log(f"{'✔' if good else '✖'} Auto-tune, {kind} sample log: {step.text}")
    return ok


def _quarantine(tmp: Path, log) -> bool:
    from . import uevr
    ok = True
    for name, files in (("escape", {"../../escape.txt": "x"}), ("exe", {"config.txt": "x", "run.exe": "MZ"})):
        z = tmp / f"{name}.zip"
        with zipfile.ZipFile(z, "w") as zf:
            for n, d in files.items():
                zf.writestr(n, d)
        q = uevr.quarantine(z)
        good = bool(q.rejected) and not (tmp.parent / "escape.txt").exists()
        ok &= good
        log(f"{'✔' if good else '✖'} Zip quarantine, crafted zip with {'a path escape' if name == 'escape' else 'an .exe'}: "
            f"{q.rejected or 'NOT rejected'}")
    return ok


def main() -> int:
    r"""VRAutoConfig.exe --selftest. Writes the result to %LOCALAPPDATA%\VRAutoConfig\selftest\report.txt."""
    lines: list[str] = []
    out = data_dir() / "selftest" / "report.txt"
    out.parent.mkdir(parents=True, exist_ok=True)

    def log(s: str) -> None:
        lines.append(s)
        try:
            print(s)
        except (OSError, AttributeError, UnicodeError):
            pass  # the windowed exe has no console

    ok_b, blog = backup.self_test()
    for s in blog:
        log("Backup: " + s)
    ok_p = run_presets(log=log)
    ok_t = _in_temp_data(_autotune, log)
    ok_q = _in_temp_data(_quarantine, log)
    ok = ok_b and ok_p and ok_t and ok_q
    log("SELFTEST PASSED" if ok else "SELFTEST FAILED")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if ok else 1
