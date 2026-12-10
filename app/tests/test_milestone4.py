"""Milestone 4 and 4b: frame-log readers, the auto-tune decisions, the Tuned preset, and the CPU guard."""
import json
import os
import random

import pytest

from vrautoconfig import catalog, cpuwatch, framelogs, session, tune, backup
from vrautoconfig.catalog import Title

TITLES = {t.id: t for t in catalog.load()}

# XRFrameTools' real CSV header (src/lib/CSVWriter.cpp), with its BOM and the trailing space it has.
XRFT_HEAD = ("Time (µs),Time (UTC),Time (Local),Display XrTime,Frame Interval (µs),FPS,Count,App CPU (µs),"
             "Render CPU (µs),Render GPU (µs),Wait CPU (µs),Begin CPU (µs),Submit CPU (µs),VRAM Budget,"
             "VRAM Current Usage ,VRAM Current Reservation,VRAM Available for Reservation,GPU API,"
             "GPU Clock Min (KHz),GPU Clock Max (KHz),GPU VRAM Clock Min (KHz),GPU VRAM Clock Max (KHz),"
             "GPU P-State Min,GPU P-State Max,GPU Limit Bits,GPU Thermal Limit,GPU Power Limit,GPU API Limit")


def xrft_csv(path, rows, gpu=True):
    """rows: (interval ms, app cpu ms, render cpu ms, gpu ms)."""
    lines = ["﻿" + XRFT_HEAD]
    for n, (iv, app, rcpu, g) in enumerate(rows):
        lines.append(",".join(str(x) for x in [n * 11111, "2026-11-28T20:00:00", "2026-11-28T20:00:00", 0,
                                                round(iv * 1000), round(1000 / iv, 1), 1, round(app * 1000),
                                                round(rcpu * 1000), round(g * 1000) if gpu else 0, 500, 50, 300,
                                                0, 0, 0, 0, "D3D11", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def sample(kind, n=600, seed=1):
    r = random.Random(seed)
    out = []
    for _ in range(n):
        if kind == "gpu":        # GPU busy past the 90Hz budget on many frames
            g, c = r.uniform(9.5, 12.5), r.uniform(4, 6)
        elif kind == "cpu":      # game CPU is the long pole
            g, c = r.uniform(6, 8), r.uniform(9.5, 12.5)
        else:                    # headroom: everything well under the 10.0 ms target
            g, c = r.uniform(5.5, 7.0), r.uniform(3, 5)
        iv = max(11.1, g, c) if max(g, c) <= 11.1 else 22.2
        out.append((iv, c * 0.7, c * 0.3, g))
    return out


@pytest.fixture
def logs(tmp_path):
    return {k: xrft_csv(tmp_path / f"{k}.csv", sample(k)) for k in ("gpu", "cpu", "headroom")}


def test_xrframetools_csv_is_read_with_its_real_headers(logs):
    log = framelogs.read_xrframetools_csv(logs["gpu"])
    assert log.frames == 600 and len(log.gpu) == 600 and len(log.cpu) == 600
    assert 9.4 < min(log.gpu) and max(log.gpu) < 12.6
    assert log.interval[0] in (11.111, 22.222) or 11 < log.interval[0] < 23


def test_xrframetools_without_gpu_time_uses_nvidia_smi(tmp_path):
    p = xrft_csv(tmp_path / "dx12.csv", [(11.1, 3, 1, 0)] * 300, gpu=False)
    log = framelogs.read_xrframetools_csv(p)
    assert log.gpu == [] and "nvidia-smi" in log.notes[0]
    smi = tmp_path / "gpu.csv"
    smi.write_text("2026/11/28 20:00:00.000, 99\n2026/11/28 20:00:00.500, 98\n" * 20, encoding="utf-8")
    log.gpu_load = framelogs.read_nvidia_smi(smi)
    assert log.gpu_load[:2] == [99.0, 98.0]
    r = tune.read(log, 90, "beamng")
    assert r.gpu_estimated and r.limit == "gpu"


def test_newest_log_prefers_a_csv_and_explains_binary_logs(tmp_path):
    folder = tmp_path / "Logs"
    folder.mkdir()
    (folder / "game-1.XRFTBinLog").write_bytes(b"XRFrameTools binary log\n")
    with pytest.raises(FileNotFoundError, match="Convert"):
        framelogs.newest_xrframetools(folder, converter="")
    xrft_csv(folder / "game-1.csv", sample("headroom", 100))
    assert framelogs.newest_xrframetools(folder, converter="").frames == 100


def test_steamvr_timing_csv_and_json(tmp_path):
    csvp = tmp_path / "frametiming.csv"
    csvp.write_text("m_flClientFrameIntervalMs,m_flTotalRenderGpuMs,m_flCompositorRenderCpuMs\n" +
                    "11.1,10.8,1.0\n" * 200, encoding="utf-8")
    log = framelogs.read_steamvr(csvp)
    assert log.source == "SteamVR" and log.frames == 200 and log.gpu[0] == 10.8
    jp = tmp_path / "frametiming.json"
    jp.write_text(json.dumps({"frames": [{"ClientFrameIntervalMs": 11.1, "TotalRenderGpuMs": 6.0}] * 200}),
                  encoding="utf-8")
    r = tune.read(framelogs.read_steamvr(jp), 90, "automobilista-2")
    assert r.limit == "none"
    with pytest.raises(ValueError):
        framelogs.read_steamvr(tmp_path / "gpu.csv" if (tmp_path / "gpu.csv").write_text("a,b\n1,2\n") else None)


def test_budgets_and_margins():
    assert (tune.budget(90), tune.budget(80), tune.budget(72)) == (11.1, 12.5, 13.9)
    assert tune.margin_for("f1-25") == 0.15 and tune.margin_for("le-mans-ultimate") == 0.10


def test_gpu_limited_lowers_render_quality_in_005_steps(logs):
    t = TITLES["le-mans-ultimate"]
    st = tune.start_state(t, "Crystal Light")
    assert st.render_quality == 0.8 and st.refresh_hz == 90
    r = tune.read(framelogs.read_xrframetools_csv(logs["gpu"]), st.refresh_hz, t.id)
    assert r.limit == "gpu"
    step = tune.next_step(st, r)
    assert (step.kind, step.action, step.by_app) == ("gpu", "render_quality", True)
    assert st.render_quality == 0.75


def test_gpu_limited_at_the_floor_lowers_refresh(logs):
    t = TITLES["le-mans-ultimate"]
    st = tune.start_state(t, "Crystal Light")
    st.render_quality = tune.RQ_MIN
    step = tune.next_step(st, tune.read(framelogs.read_xrframetools_csv(logs["gpu"]), 90, t.id))
    assert step.action == "refresh" and st.refresh_hz == 72 and "Pimax Play" in step.text
    q = tune.start_state(t, "Quest 3")
    for want in ("vd_pct", "vd_quality"):
        assert tune.next_step(q, tune.read(framelogs.read_xrframetools_csv(logs["gpu"]), 90, t.id)).action == want
    assert q.vd_pct == 100 and q.vd_quality == "High"  # Ultra, then 95%, then High at 100%
    q.vd_quality, q.vd_pct = "Potato", 95
    tune.next_step(q, tune.read(framelogs.read_xrframetools_csv(logs["gpu"]), 90, t.id))
    assert q.refresh_hz == 80  # Quest 3: 90, then 80, then 72


def test_cpu_limited_walks_the_cpu_steps_in_order(logs):
    t = TITLES["assetto-corsa"]
    st = tune.start_state(t, "Crystal Light")
    log = framelogs.read_xrframetools_csv(logs["cpu"])
    r = tune.read(log, 90, t.id)
    assert r.limit == "cpu"
    first = tune.next_step(st, r, placement_ok=False)
    assert first.action == "placement"
    actions = [tune.next_step(st, r, placement_ok=True).action for _ in range(5)]
    assert actions == ["ai_cars", "mirrors", "single_pass", "refresh", "reprojection"]
    assert st.render_quality == 0.85  # resolution never lowered for a CPU limit
    assert tune.next_step(st, r).kind == "stuck"
    # A sim without single-pass skips that step
    st2 = tune.start_state(TITLES["le-mans-ultimate"], "Crystal Light")
    acts = [tune.next_step(st2, r, placement_ok=True).action for _ in range(3)]
    assert acts == ["ai_cars", "mirrors", "refresh"]


def test_headroom_stops_and_saves_tuned(logs):
    t = TITLES["le-mans-ultimate"]
    st = tune.start_state(t, "Crystal Light", goal="smoothness", condition="night, wet, full grid")
    r = tune.read(framelogs.read_xrframetools_csv(logs["headroom"]), 90, t.id)
    assert r.limit == "none" and r.under_target >= 0.99
    step = tune.next_step(st, r)
    assert step.kind == "done"
    saved = tune.load_tuned(t.id, "Crystal Light")
    assert saved["render_quality"] == 0.8 and saved["condition"] == "night, wet, full grid" and saved["runs"] == 1


def test_clarity_raises_quality_but_never_back_to_a_failed_value(logs):
    t = TITLES["le-mans-ultimate"]
    st = tune.start_state(t, "Crystal Light", goal="clarity")
    head = tune.read(framelogs.read_xrframetools_csv(logs["headroom"]), 90, t.id)
    gpu = tune.read(framelogs.read_xrframetools_csv(logs["gpu"]), 90, t.id)
    assert tune.next_step(st, head).kind == "headroom" and st.render_quality == 0.85
    assert tune.next_step(st, gpu).kind == "gpu" and st.render_quality == 0.8
    assert tune.next_step(st, head).kind == "done"  # 0.85 already failed: stop at 0.80
    assert tune.load_tuned(t.id, "Crystal Light")["render_quality"] == 0.8
    assert len(st.runs) == 3  # within the plan's 3-5 runs


def test_f1_needs_15_percent(tmp_path):
    rows = [(13.9, 8.0, 3.0, 12.0)] * 300  # 12.0 ms: 13.7% under 72Hz's budget
    log = framelogs.read_xrframetools_csv(xrft_csv(tmp_path / "f1.csv", rows))
    assert tune.read(log, 72, "beamng").limit == "none"
    assert tune.read(log, 72, "f1-25").limit == "gpu"


def test_state_round_trips_and_instructions(logs):
    t = TITLES["automobilista-2"]
    st = tune.start_state(t, "Quest 3")
    tune.save_state(st)
    assert tune.load_state(t.id, "Quest 3") == st
    assert "SteamVR" in tune.instructions(t, st) and tune.measured_with(t) == "SteamVR frame timing"


def test_tune_step_writes_only_pimax_render_quality(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    t = TITLES["le-mans-ultimate"]
    f = tmp_path / "roaming" / "Pimax" / "AppConfig" / f"steam.app.{t.steam_app_id}.json"
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps({"piplay_display_quality_level": 1, "runtime_pixels_per_display_pixel_rate": 1.0,
                             "runtime_dbg_asw_enable": 0, "runtime_enable_openxr_quadviews_fr": 0}, indent=2),
                 encoding="utf-8")
    monkeypatch.setattr("vrautoconfig.winapi.process_names", lambda: set())
    st = tune.start_state(t, "Crystal Light")
    st.render_quality = 0.75
    log = tune.apply_step(t, st)
    assert log[0].startswith("✔")
    d = json.loads(f.read_text(encoding="utf-8"))
    assert d["runtime_pixels_per_display_pixel_rate"] == 0.75 and d["runtime_enable_openxr_quadviews_fr"] == 0
    assert backup.for_title(t.name)


# ---------- CPU guard ----------

def test_steamvr_guard_puts_balanced_back():
    plan = {"now": backup.BALANCED}
    g = cpuwatch.PowerGuard(lambda: plan["now"], lambda guid: plan.update(now=guid))
    assert g.poll(set()) == ""
    plan["now"] = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"  # SteamVR switched to High Performance
    assert "Balanced" in g.poll({"vrserver"}) and plan["now"] == backup.BALANCED
    # A plan you chose before SteamVR started is left alone
    g2 = cpuwatch.PowerGuard(lambda: "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c", lambda guid: pytest.fail("changed"))
    g2.poll(set())
    assert g2.poll({"vrserver"}) == ""


def test_placement_judge_and_watch():
    cache = list(range(0, 16))
    on_cache = [70.0] * 16 + [10.0] * 16
    off_cache = [10.0] * 16 + [70.0] * 16
    assert cpuwatch.judge(on_cache, cache) is True
    assert cpuwatch.judge(off_cache, cache) is False
    assert cpuwatch.judge([5.0] * 32, cache) is None
    ticks = {"t": 0}

    def sample():  # fake per-core counters: busy on the other cores
        ticks["t"] += 1
        return [((70 if i >= 16 else 10) * ticks["t"], 100 * ticks["t"]) for i in range(32)]

    assert cpuwatch.watch(lambda: True, seconds=1, every=0, sample=sample, sleep=lambda s: None, cache=cache) in (False, None)


def test_game_bar_first_then_pin_never_for_anti_cheat():
    acc = TITLES["acc"]
    assert cpuwatch.record(acc, None) == ""
    assert "Win+G" in cpuwatch.record(acc, False)
    assert not cpuwatch.placement(acc.id).get("pin")
    assert "pinned" in cpuwatch.record(acc, False) and cpuwatch.placement(acc.id)["pin"]
    lmu = TITLES["le-mans-ultimate"]
    cpuwatch.record(lmu, False)
    assert "anti-cheat" in cpuwatch.record(lmu, False) and not cpuwatch.placement(lmu.id).get("pin")
    assert "cache cores" in cpuwatch.record(TITLES["iracing"], True)


def test_session_watch_and_after_line(logs):
    t = TITLES["le-mans-ultimate"]
    w = session.SessionWatch([t])
    assert w.poll({"le mans ultimate"}, 100.0) == [("start", t, 100.0)]
    assert w.poll({"le mans ultimate"}, 110.0) == []
    assert w.poll(set(), 200.0) == [("end", t, 100.0)]
    line = session.after_line(t, "Crystal Light", 100.0, "LMU ran on the cache cores.",
                              log=framelogs.read_xrframetools_csv(logs["headroom"]))
    assert "held 90 fps on 100% of frames" in line and "cache cores" in line
