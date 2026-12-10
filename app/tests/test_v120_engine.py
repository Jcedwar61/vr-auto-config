"""v1.2.0 engine: drift, history, folder helpers, backup cleanup, settings export/import, theme."""
import json
import os
import time
import zipfile
from pathlib import Path

import pytest

from vrautoconfig import backup, history, presets, session, settings, theme, tools, transfer, tune, winapi
from vrautoconfig.catalog import Title


def _title():
    return Title("demo", "Demo Sim", 123, ("Demo",), ("demo.exe",), "none", "openxr",
                 {"pimax": {"render_quality": 0.8, "smart_smoothing": False},
                  "settings": [{"file": "{game}/cfg.ini", "key": "x/fov", "crystal": 90, "label": "FOV"}]})


def _pimax_file():
    p = Path(os.environ["APPDATA"]) / "Pimax" / "AppConfig" / "steam.app.123.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def test_drift_balanced_and_tuned(tmp_path):
    t, game = _title(), tmp_path / "game"
    game.mkdir()
    (game / "cfg.ini").write_text("[x]\nfov=90\n", encoding="utf-8")
    pf = _pimax_file()
    pf.write_text(json.dumps({"piplay_display_quality_level": 3, "runtime_pixels_per_display_pixel_rate": 0.8,
                              "runtime_dbg_asw_enable": 0}), encoding="utf-8")
    assert presets.drift(t, "Crystal Light", str(game)) == 0          # never applied
    presets.mark_applied(t.id, "Crystal Light")
    assert presets.drift(t, "Crystal Light", str(game)) == 0
    (game / "cfg.ini").write_text("[x]\nfov=70\n", encoding="utf-8")
    assert presets.drift(t, "Crystal Light", str(game)) == 1
    # Tuned 0.9 is now expected: render quality counts as drifted too
    st = tune.TuneState(t.id, "Crystal Light", render_quality=0.9)
    tune.save_tuned(st, type("R", (), {"line": lambda self: "ok"})())
    assert presets.drift(t, "Crystal Light", str(game)) == 2
    assert presets.settings_folder(t, "Crystal Light", str(game)) == pf.parent
    assert pf.read_text(encoding="utf-8").count("0.8")                    # read-only


def test_history_cap_order_summary(monkeypatch):
    monkeypatch.setattr(history, "CAP", 5)
    for i in range(7):
        history.append({"date": f"2026-12-0{i + 1}", "sim": "A" if i % 2 else "B", "title_id": f"t{i % 3}",
                        "headset": "Quest 3", "preset": "Balanced", "held": 0.9 if i % 2 else None,
                        "minutes": 10, "placement": "", "junk": 1})
    rows = history.load()
    assert len(rows) == 5 and rows[0]["date"] == "2026-12-07" and "junk" not in rows[0]
    assert [r["sim"] for r in history.load("A")] == ["A", "A"]
    s = {r["sim"]: r for r in history.summary()}
    assert s["A"]["sessions"] == 2 and s["A"]["avg_held"] == pytest.approx(0.9) and s["B"]["avg_held"] is None
    assert s["B"]["minutes"] == 30 and s["B"]["last"] == "2026-12-07"
    assert history.recent_titles(2) == ["t0", "t2"]


def test_after_record_keeps_line():
    t = _title()
    line, rec = session.after_record(t, "Crystal Light", 1000.0, "Placement fine", log=None, now=1000.0 + 600)
    assert line == session.after_line(t, "Crystal Light", 1000.0, "Placement fine") == "Placement fine"
    assert rec["minutes"] == 10 and rec["held"] is None and rec["sim"] == "Demo Sim" and rec["preset"] == "Balanced"


def _aged(label, days, restored=True):
    s = backup.start(label)
    old = time.time() - days * 86400
    new = backup._root() / time.strftime("%Y%m%d-%H%M%S", time.localtime(old))
    while new.exists():
        new = new.with_name(new.name + "_1")
    s.folder.rename(new)
    s = backup.load(new.name)
    if restored:
        s.m["restored"] = "yes"
        s._save()
    return s


def test_newest_folder_and_cleanup():
    old_r = _aged("Balanced preset: Demo Sim (Crystal Light)", 200)
    _aged("Balanced preset: Demo Sim (Quest 3)", 200, restored=False)
    selftest = _aged("Self-test: backup and restore", 120)
    pend = _aged("Tune step: Demo Sim (Crystal Light)", 150)
    backup.mark_pending(pend)
    recent = _aged("Balanced preset: Demo Sim (Crystal Light)", 5)
    assert backup.newest_folder_for("Demo Sim") == recent.folder
    assert backup.newest_folder_for("Other") is None
    ids = {i.id for i, _ in backup.cleanup_candidates(90)}
    assert ids == {old_r.id, selftest.id}
    assert backup.total_size() > 0
    fake = backup.SessionInfo("..", "x", "", 0, True)
    log = backup.delete_sessions([i for i, _ in backup.cleanup_candidates(90)] + [fake, backup.sessions()[0]])
    assert not old_r.folder.exists() and not selftest.folder.exists() and recent.folder.exists()
    assert sum(1 for line in log if line.startswith("Kept")) == 2


def test_export_import_roundtrip(tmp_path, data_dir):
    settings.save(font_pt=14)
    history.append({"sim": "A"})
    (data_dir / "tuned").mkdir()
    (data_dir / "tuned" / "demo__CrystalLight.json").write_text("{}", encoding="utf-8")
    (data_dir / "backups").mkdir(exist_ok=True)
    (data_dir / "tools").mkdir()
    (data_dir / "tools" / "x.exe").write_text("x", encoding="utf-8")
    z = tmp_path / "out.zip"
    names = transfer.export(z)
    assert set(names) == {"settings.json", "history.jsonl", "tuned/demo__CrystalLight.json"}
    assert transfer.preview(z) == names
    settings.save(font_pt=9)
    log = transfer.import_zip(z)
    assert settings.load()["font_pt"] == 14 and any("settings.json" in line for line in log)
    s = backup.sessions()[0]
    assert s.label == "Settings import" and s.items == 3
    backup.load(s.id).restore()
    assert settings.load()["font_pt"] == 9


@pytest.mark.parametrize("name", ["../evil.json", "C:/x/settings.json", "backups/a.json", "tools/x.exe",
                                  "tuned/../settings.json"])
def test_import_refuses_bad_names(tmp_path, name):
    z = tmp_path / "bad.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr(name, "{}")
    with pytest.raises(tools.UnsafeZip):
        transfer.preview(z)
    with pytest.raises(tools.UnsafeZip):
        transfer.import_zip(z)
    assert backup.sessions() == []


def test_theme(monkeypatch):
    monkeypatch.setattr(winapi, "reg_get", lambda p, n: 0)
    assert theme.windows_dark() and theme.mode() == "system" and theme.want_dark()
    monkeypatch.setattr(winapi, "reg_get", lambda p, n: 1 / 0)
    assert not theme.windows_dark()
    settings.save(theme="dark")
    assert theme.want_dark()
    settings.save(theme="nonsense")
    assert theme.mode() == "system"
    assert set(theme.status_colours(True)) == {"ok", "warn", "bad"}


def test_theme_apply_palette():
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QPalette
    app = QApplication.instance() or QApplication([])
    cols = theme.apply(app, True)
    assert app.palette().color(QPalette.ColorRole.Window).lightness() < 60 and cols["ok"] == "#5cc97b"
    theme.apply(app, False)
    assert app.palette().color(QPalette.ColorRole.Window).lightness() > 150
