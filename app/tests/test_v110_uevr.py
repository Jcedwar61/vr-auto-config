"""1.1.0 UEVR: inject hotkey, Flat2VR link, profile variants, resolution-scale tuning. Fixtures only."""
import ctypes
import json
import os
import subprocess
import time
import zipfile
from ctypes import wintypes
from pathlib import Path

import pytest

from vrautoconfig import backup, hotkey, scanner, settings, tune, uevr, winapi


# ---------- hotkey ----------

def test_parse_hotkey():
    assert hotkey.parse("Ctrl+Alt+U") == (0x2 | 0x1, ord("U"))
    assert hotkey.parse("shift + win + f5") == (0x4 | 0x8, 0x74)
    assert hotkey.parse("Ctrl+7") == (0x2, ord("7"))
    for bad in ("U", "Ctrl+Hyper+U", "Ctrl+Space", "Ctrl+F25", ""):
        with pytest.raises(ValueError):
            hotkey.parse(bad)


def test_hotkey_from_settings():
    assert hotkey.current() == "Ctrl+Alt+U"
    settings.save(uevr_hotkey="Ctrl+Shift+J")
    assert hotkey.current() == "Ctrl+Shift+J"


def test_filter_calls_back_on_wm_hotkey_only():
    hits = []
    f = hotkey.HotkeyFilter(lambda: hits.append(1))
    msg = wintypes.MSG()
    msg.message, msg.wParam = hotkey.WM_HOTKEY, hotkey.HOTKEY_ID
    assert f.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(msg)) == (True, 0)
    msg.wParam = 1  # someone else's hotkey
    assert f.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(msg)) == (False, 0)
    msg.message, msg.wParam = 0x0100, hotkey.HOTKEY_ID
    assert f.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(msg)) == (False, 0)
    assert hits == [1]


# ---------- inject into the game in front ----------

def _scan(tmp_path, uevr_found=(), sims=()):
    (tmp_path / "appdata").mkdir(exist_ok=True)
    r = scanner.ScanResult(list(sims), [], list(uevr_found), 0, [], [])
    (tmp_path / "appdata" / "last-scan.json").write_text(r.to_json(), encoding="utf-8")


def _ue_game(tmp_path, name="Stray", ac=False) -> Path:
    root = tmp_path / "games" / name
    exe = root / name / "Binaries" / "Win64" / f"{name}-Win64-Shipping.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ ++UE4+Release-4.27 ")
    if ac:
        (root / "EasyAntiCheat").mkdir()
    return exe


def _ok(calls):
    def run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)
    return run


def test_inject_running_game_uses_attach_and_keeps_delay(tmp_path):
    exe = _ue_game(tmp_path)
    calls = []
    msg = uevr.inject_foreground(run=_ok(calls), chihuahua="c.exe", exe=str(exe))
    assert "Injected" in msg and len(calls) == 1
    cmd = calls[0]
    assert cmd[1] == str(exe) and cmd[cmd.index("--delay") + 1] == str(uevr.ATTACH_DELAY)
    assert cmd[cmd.index("--launch-cmd") + 1] == "cmd.exe"  # no second copy of the game
    assert "steam://" not in " ".join(cmd) and "-nohmd" not in cmd
    assert uevr.build_for(exe.stem)["delay"] == 20  # the normal launch delay isn't overwritten


def test_inject_refuses_anti_cheat_non_unreal_and_sims(tmp_path):
    no_run = lambda *a, **k: pytest.fail("ran")
    ac = _ue_game(tmp_path, "Racer", ac=True)
    with pytest.raises(PermissionError, match="anti-cheat|Anti-cheat"):
        uevr.inject_foreground(run=no_run, chihuahua="c.exe", exe=str(ac))
    with pytest.raises(PermissionError, match="isn't an Unreal game"):
        uevr.inject_foreground(run=no_run, chihuahua="c.exe", exe=str(tmp_path / "notepad.exe"))
    with pytest.raises(PermissionError, match="which game"):
        uevr.inject_foreground(run=no_run, chihuahua="c.exe", exe="")
    sim_root = tmp_path / "games" / "ACC"
    sim_exe = sim_root / "AC2" / "Binaries" / "Win64" / "AC2-Win64-Shipping.exe"
    _scan(tmp_path, sims=[scanner.Found("ACC", str(sim_root), "Steam", "sim", title_id="acc")])
    with pytest.raises(PermissionError, match="own VR"):
        uevr.inject_foreground(run=no_run, chihuahua="c.exe", exe=str(sim_exe))


def test_inject_uses_last_scan_rating(tmp_path):
    exe = _ue_game(tmp_path, "Locked")
    f = scanner.Found("Locked", str(exe.parents[3]), "Xbox", "uevr", exe=str(exe), rating="Blocked",
                      reason="Locked Game Pass folder: can't inject")
    _scan(tmp_path, uevr_found=[f])
    with pytest.raises(PermissionError, match="Game Pass"):
        uevr.inject_foreground(run=lambda *a, **k: pytest.fail("ran"), chihuahua="c.exe", exe=str(exe))


# ---------- Flat2VR ----------

def test_flat2vr_url():
    assert uevr.flat2vr_url() == uevr.FLAT2VR_URL
    settings.save(flat2vr_url="https://example.test/thread")
    assert uevr.flat2vr_url() == "https://example.test/thread"


# ---------- variants ----------

def _zip(folder: Path, name: str, comment: bytes = b"", age_days: float = 0) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / name
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("config.txt", "VR_WorldScale=1.000000\n")
        zf.comment = comment
    t = time.time() - age_days * 86400
    os.utime(p, (t, t))
    return p


def test_variants_list_and_pick(tmp_path):
    dl = tmp_path / "dl"
    a = _zip(dl, "Stray_UEVR_by_Alice_v2.zip", age_days=2)
    b = _zip(dl, "stray-profile.zip", comment=b"Author: Bob", age_days=1)
    _zip(dl, "OtherGame.zip")
    v = uevr.variants("Stray", "Stray-Win64-Shipping", dl)
    assert [x["zip"] for x in v] == [b, a]  # newest first, other games left out
    assert v[0]["author"] == "Bob" and v[1]["author"] == "Alice"
    assert v[0]["date"] == time.strftime("%Y-%m-%d", time.localtime(b.stat().st_mtime))
    assert v[0]["source"] == "unknown" and not any(x["picked"] for x in v)
    assert uevr.chosen_zip("Stray", "Stray-Win64-Shipping", dl) == b
    uevr.set_pick("Stray-Win64-Shipping", a)
    assert uevr.chosen_zip("Stray", "Stray-Win64-Shipping", dl) == a
    assert json.loads((tmp_path / "appdata" / "uevr-picks.json").read_text())["stray-win64-shipping"] == a.name


@pytest.mark.skipif(not winapi.IS_WINDOWS, reason="Zone.Identifier is an NTFS stream")
def test_variant_source_from_zone_identifier(tmp_path):
    z = _zip(tmp_path / "dl", "Stray_profile.zip")
    try:
        Path(str(z) + ":Zone.Identifier").write_text(
            "[ZoneTransfer]\nZoneId=3\nReferrerUrl=https://www.nexusmods.com/stray/mods/1\n"
            "HostUrl=https://cdn.example.test/x.zip\n", encoding="utf-8")
    except OSError:
        pytest.skip("no NTFS streams here")
    assert uevr.variants("Stray", "Stray-Win64-Shipping", tmp_path / "dl")[0]["source"] == "nexusmods.com"


def test_install_remembers_pick(tmp_path):
    z = _zip(tmp_path / "dl", "Stray_by_Carol.zip")
    q = uevr.quarantine(z)
    uevr.install(q, "Stray-Win64-Shipping", "Stray")
    assert uevr.picks()["stray-win64-shipping"] == z.name


# ---------- resolution scale ----------

def test_scale_steps():
    assert tune.uevr_scale_step(1.0, "gpu") == 0.95
    assert tune.uevr_scale_step(tune.RQ_MIN, "gpu") is None
    assert tune.uevr_scale_step(1.0, "cpu") is None
    assert tune.uevr_scale_step(1.0, "none") is None
    assert tune.uevr_scale_step(1.0, "none", "clarity") == 1.05
    assert tune.uevr_scale_step(tune.RQ_MAX, "none", "clarity") is None


def test_apply_scale_changes_one_key_backed_up_and_pending(tmp_path, monkeypatch):
    monkeypatch.setattr(winapi, "process_names", lambda: {"explorer"})
    cfg = uevr.config_path("Stray-Win64-Shipping")
    cfg.parent.mkdir(parents=True)
    original = b"VR_WorldScale=1.000000\r\nOpenXR_ResolutionScale=1.000000\r\nVR_DepthScale=1.000000\r\n"
    cfg.write_bytes(original)
    msg = tune.apply_uevr_scale("Stray-Win64-Shipping", 0.95)
    assert "0.95" in msg
    assert cfg.read_bytes() == original.replace(b"ResolutionScale=1.000000", b"ResolutionScale=0.950000")
    sid = backup._pending_ids()[-1]  # session-only, like the other tune steps
    backup.load(sid).restore()
    assert cfg.read_bytes() == original


def test_apply_scale_adds_missing_key_and_refuses(tmp_path, monkeypatch):
    monkeypatch.setattr(winapi, "process_names", lambda: {"explorer"})
    with pytest.raises(RuntimeError, match="No UEVR profile"):
        tune.apply_uevr_scale("Nope-Win64-Shipping", 0.9)
    cfg = uevr.config_path("Stray-Win64-Shipping")
    cfg.parent.mkdir(parents=True)
    cfg.write_bytes(b"VR_WorldScale=1.000000")
    tune.apply_uevr_scale("Stray-Win64-Shipping", 9)  # clamped to UEVR's maximum
    assert cfg.read_bytes() == b"VR_WorldScale=1.000000\nOpenXR_ResolutionScale=3.000000\n"
    monkeypatch.setattr(winapi, "process_names", lambda: {"stray-win64-shipping"})
    with pytest.raises(RuntimeError, match="Close"):
        tune.apply_uevr_scale("Stray-Win64-Shipping", 1.0)
