import os
import time
import zipfile

import pytest

from vrautoconfig import backup, gtav, settings


def make_game(tmp_path, enhanced=False):
    g = tmp_path / ("Grand Theft Auto V Enhanced" if enhanced else "Grand Theft Auto V")
    g.mkdir()
    (g / ("GTA5_Enhanced.exe" if enhanced else "GTA5.exe")).write_bytes(b"MZgame")
    (g / "bink2w64.dll").write_bytes(b"game dll")
    return g


def make_zip(path, extra=None):
    files = {"REAL r8/RealVR.asi": b"asi", "REAL r8/RealVR.ini": b"[Defaults]", "REAL r8/d3d11.dll": b"dll",
             "REAL r8/Settings/High/settings.xml": b"<x/>", "REAL r8/RealConfig.bat": b"@echo off"}
    files.update(extra or {})
    with zipfile.ZipFile(path, "w") as zf:
        for n, b in files.items():
            zf.writestr(n, b)
    return path


def ready(tmp_path, **kw):
    settings.save(**{gtav.OK_KEY: True})
    m = gtav.quarantine(make_zip(tmp_path / "GTAV_REAL_r8.zip", **kw))
    assert not m.rejected, m.rejected
    gtav.approve(m)
    return m


def test_edition_and_unsupported(tmp_path):
    assert gtav.edition(make_game(tmp_path)) == "legacy"
    enh = make_game(tmp_path, enhanced=True)
    assert gtav.edition(enh) == "enhanced" and "Enhanced" in gtav.unsupported(enh)
    assert gtav.unsupported(tmp_path) != ""


def test_quarantine_checks(tmp_path):
    m = gtav.quarantine(make_zip(tmp_path / "a.zip"))
    assert sorted(m.files) == ["RealVR.asi", "RealVR.ini", "Settings/High/settings.xml", "d3d11.dll"]
    assert m.skipped == ["RealConfig.bat"] and set(m.waiting) == {"RealVR.asi", "d3d11.dll"}
    assert gtav.needs_ok(m)
    gtav.approve(m)
    assert not gtav.needs_ok(m)
    assert "program" in gtav.quarantine(make_zip(tmp_path / "b.zip", {"REAL r8/x.exe": b"MZ"})).rejected
    assert "outside" in gtav.quarantine(make_zip(tmp_path / "c.zip", {"../evil.dll": b"x"})).rejected
    with zipfile.ZipFile(tmp_path / "d.zip", "w") as zf:
        zf.writestr("config.txt", "uevr")
    assert "isn't the R.E.A.L." in gtav.quarantine(tmp_path / "d.zip").rejected


def test_pickup(tmp_path):
    make_zip(tmp_path / "real.zip")
    with zipfile.ZipFile(tmp_path / "other.zip", "w") as zf:
        zf.writestr("readme.txt", "x")
    old = make_zip(tmp_path / "old.zip")
    os.utime(old, (time.time() - 90 * 86400,) * 2)
    assert gtav.pickup(tmp_path) == [tmp_path / "real.zip"]


def test_install_uninstall_round_trip(tmp_path):
    g = make_game(tmp_path)
    m = ready(tmp_path)
    assert gtav.mod_state(g) == "none" and not gtav.is_installed(g)
    msg = gtav.install(m, g)
    assert "RealConfig.bat" in msg and not (g / "RealConfig.bat").exists()
    assert (g / "RealVR.asi").read_bytes() == b"asi" and gtav.mod_state(g) == "ours"
    assert gtav.existing_dlls(g) == {"RealVR.asi": "ours", "bink2w64.dll": "unknown", "d3d11.dll": "ours"}
    assert [s.label for s in backup.for_title("GTA V")] == [gtav.LABEL]
    gtav.install(m, g)  # reinstall over its own copy is fine
    gtav.uninstall(g)
    assert gtav.mod_state(g) == "none" and not (g / "d3d11.dll").exists() and not (g / gtav.MARKER).exists()
    assert (g / "GTA5.exe").read_bytes() == b"MZgame" and (g / "bink2w64.dll").read_bytes() == b"game dll"


def test_install_refusals(tmp_path):
    g = make_game(tmp_path)
    m = gtav.quarantine(make_zip(tmp_path / "r.zip"))
    with pytest.raises(PermissionError, match="story mode"):
        gtav.install(m, g)
    settings.save(**{gtav.OK_KEY: True})
    with pytest.raises(PermissionError, match="OK"):
        gtav.install(m, g)
    gtav.approve(m)
    with pytest.raises(RuntimeError, match="Enhanced"):
        gtav.install(m, make_game(tmp_path, enhanced=True))
    (g / "d3d11.dll").write_bytes(b"someone else's")  # e.g. ReShade
    with pytest.raises(RuntimeError, match="won't overwrite"):
        gtav.install(m, g)
    assert (g / "d3d11.dll").read_bytes() == b"someone else's" and not (g / "RealVR.asi").exists()
    (g / "d3d11.dll").unlink()
    (g / "RealVR.asi").write_bytes(b"another hub's")
    with pytest.raises(RuntimeError, match="didn't install"):
        gtav.install(m, g)
    assert gtav.mod_state(g) == "other" and gtav.is_installed(g)
    with pytest.raises(RuntimeError, match="Online"):
        gtav.before_normal_launch(g)


def test_launch_and_normal_launch_guard(tmp_path):
    g = make_game(tmp_path)
    calls = []
    with pytest.raises(RuntimeError):
        gtav.launch(g, run=lambda *a, **k: calls.append(a))
    gtav.install(ready(tmp_path), g)
    gtav.launch(g, run=lambda cmd, cwd: calls.append(cmd))
    assert calls == [[str(g / "PlayGTAV.exe"), "-nobattleye"]]
    assert gtav.before_normal_launch(g) and gtav.mod_state(g) == "none"
    assert gtav.before_normal_launch(g) == []
    assert "Online" in gtav.WARNING and "BattlEye" in gtav.WARNING
