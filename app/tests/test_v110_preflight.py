"""1.1.0 preflight: OpenXR layer warnings, Pimax Play version, EA WRC runtime switch, Get ready."""
import json

import pytest

from vrautoconfig import backup, headset, routing, runtimes, settings, winapi, xrlayers
from vrautoconfig.catalog import Title


def title(tid="test", name="Test Sim", anti_cheat="none"):
    return Title(tid, name, 123, ("Test",), ("test.exe",), anti_cheat, "headset-default", {})


def manifest(tmp_path, fname, name, disable=""):
    p = tmp_path / fname
    layer = {"name": name, "library_path": "x.dll", "api_version": "1.0"}
    if disable:
        layer["disable_environment"] = disable
    p.write_text(json.dumps({"file_format_version": "1.0.0", "api_layer": layer}), encoding="utf-8")
    return str(p)


@pytest.fixture
def no_system(monkeypatch):
    """Nothing real is read: no layers, no Pimax Play, no runtime."""
    monkeypatch.setattr(winapi, "reg_values", lambda path: {})
    monkeypatch.setattr(winapi, "reg_subkeys", lambda path: [])
    monkeypatch.setattr(runtimes, "active", lambda: None)
    monkeypatch.setattr(runtimes, "system_opencomposite_on", lambda path=None: False)


# 6: OpenXR implicit layers

def test_layers_read_names_enabled_and_disable_env(tmp_path):
    rs = manifest(tmp_path, "ReShade64_XR.json", "XR_APILAYER_reshade")
    mc = manifest(tmp_path, "mc.json", "XR_APILAYER_NOVENDOR_motion_compensation", disable="DISABLE_MC")
    kb = manifest(tmp_path, "kb.json", "XR_APILAYER_FREDEMMOTT_OpenKneeboard")
    values = {xrlayers.ROOTS[0]: {rs: 0, kb: 1}, xrlayers.ROOTS[1]: {mc: 0}, xrlayers.ROOTS[2]: {kb: 0}}
    layers = xrlayers.implicit_layers(values, environ={"DISABLE_MC": "1"})
    got = {(l.name, l.enabled, l.wow64) for l in layers}
    assert ("XR_APILAYER_reshade", True, False) in got
    assert ("XR_APILAYER_NOVENDOR_motion_compensation", False, False) in got  # disabled by env
    assert ("XR_APILAYER_FREDEMMOTT_OpenKneeboard", False, False) in got     # DWORD 1 = off
    assert ("XR_APILAYER_FREDEMMOTT_OpenKneeboard", True, True) in got
    assert xrlayers.ROOTS[2].startswith("HKLM\\SOFTWARE\\WOW6432Node\\Khronos")


def test_unreadable_manifest_uses_file_name(tmp_path):
    layers = xrlayers.implicit_layers({xrlayers.ROOTS[0]: {str(tmp_path / "gone.json"): 0}}, environ={})
    assert layers[0].name == "gone" and layers[0].enabled


def test_warnings_for_wrc_beamng_and_anti_cheat():
    rs = xrlayers.Layer("XR_APILAYER_reshade", "r.json", True, False)
    mc = xrlayers.Layer("XR_APILAYER_NOVENDOR_motion_compensation", "m.json", True, False)
    kb = xrlayers.Layer("OpenKneeboard", "k.json", True, False)
    off = xrlayers.Layer("XR_APILAYER_reshade", "r2.json", False, False)
    w = xrlayers.warnings(title("beamng", "BeamNG.drive"), [rs, mc, kb, off])
    assert len(w) == 2 and all("crash BeamNG" in x for x in w)
    w = xrlayers.warnings(title("ea-wrc", "EA Sports WRC", "blocked"), [mc, kb])
    assert any("crash EA Sports WRC" in x for x in w) and any("anti-cheat" in x and "OpenKneeboard" in x for x in w)
    assert xrlayers.warnings(title("acc", "ACC"), [rs, kb]) == []
    assert xrlayers.warnings(title("acc", "ACC", "blocked"), [off]) == []


def test_preflight_layer_steps_are_warnings_only(monkeypatch, no_system):
    monkeypatch.setattr(xrlayers, "implicit_layers",
                        lambda: [xrlayers.Layer("XR_APILAYER_reshade", "r.json", True, False)])
    steps = routing.preflight(title("beamng", "BeamNG.drive"), [], "Quest 3", auto_fix_dll=False)
    layer = [s for s in steps if s.name == "OpenXR layers"]
    assert layer and all(s.ok is None and s.fix is None for s in layer)


# 7: Pimax Play version

@pytest.mark.parametrize("ver,old", [("1.44.1", True), ("1.44.2", False), ("1.50.0.12", False), ("0.9", True),
                                     ("2.0.1.300", True), ("2.0.2", False), ("2.0.4.329", False), ("3.0", False),
                                     ("abc", None)])
def test_pimax_play_too_old(ver, old):
    assert headset.pimax_play_too_old(ver) is old


def test_pimax_play_version_from_uninstall_key(monkeypatch):
    key = headset.UNINSTALL[0] + "\\{X}_is1"
    monkeypatch.setattr(winapi, "reg_subkeys", lambda p: ["{X}_is1"] if p == headset.UNINSTALL[0] else [])
    monkeypatch.setattr(winapi, "reg_values", lambda p: {"DisplayName": "PimaxPlay", "DisplayVersion": "1.40.0",
                                                         "InstallLocation": "Z:\\nope\\"} if p == key else {})
    assert headset.pimax_play_version() == "1.40.0"


@pytest.mark.parametrize("ver,ok,word", [("1.30.0", None, "update"), ("2.0.4", True, "2.0.4"),
                                         ("", None, "Couldn't read")])
def test_preflight_pimax_play_step(monkeypatch, no_system, ver, ok, word):
    monkeypatch.setattr(headset, "pimax_play_version", lambda: ver)
    monkeypatch.setattr(routing.presets, "reapply_quad_views", lambda t: "")
    steps = routing.preflight(title(), [], "Crystal Light", auto_fix_dll=False)
    s = next(s for s in steps if s.name == "Pimax Play version")
    assert s.ok is ok and word in s.detail
    assert not any(s.name == "Pimax Play version" for s in routing.preflight(title(), [], "Quest 3", False))


# 8: EA WRC runtime exception

class FakeXR:
    def __init__(self, monkeypatch, kind="pimax"):
        self.kind = kind
        self.sets = []
        monkeypatch.setattr(runtimes, "active", lambda: runtimes.Runtime(self.kind, self.kind, f"{self.kind}.json"))
        monkeypatch.setattr(runtimes, "installed", lambda: [runtimes.Runtime("pimax", "Pimax", "pimax.json")])
        monkeypatch.setattr(runtimes, "steamvr_runtime", lambda: runtimes.Runtime("steamvr", "SteamVR", "steamvr.json"))
        monkeypatch.setattr(runtimes, "elevated_reg_set", self.set)
        monkeypatch.setattr(runtimes, "elevated_reg_delete", lambda k, n: None)
        monkeypatch.setattr(backup.Session, "backup_reg", lambda s, key, name: self.backup_reg(s, key, name))

    def set(self, key, name, value):
        self.sets.append(value)
        self.kind = runtimes._kind(value, "")

    def backup_reg(self, s, key, name):
        s.m["items"].append({"kind": "reg", "key": key, "name": name, "existed": True,
                             "value": f"{self.kind}.json", "type": 1})
        s._save()


WRC = title("ea-wrc", "EA Sports WRC", "blocked")


def test_wrc_off_by_default_does_nothing(monkeypatch):
    xr = FakeXR(monkeypatch)
    assert routing.wrc_before_launch(WRC) == "" and xr.sets == [] and backup.sessions() == []
    settings.save(wrc_steamvr_openxr=True)
    assert routing.wrc_before_launch(title("acc", "ACC")) == "" and xr.sets == []


def test_wrc_switches_marks_pending_and_puts_back(monkeypatch):
    xr = FakeXR(monkeypatch)
    settings.save(wrc_steamvr_openxr=True)
    assert "SteamVR" in routing.wrc_before_launch(WRC)
    assert xr.kind == "steamvr"
    (info,) = backup.sessions()
    assert info.label == "EA Sports WRC: system runtime to SteamVR"
    assert backup._pending_ids() == [info.id]
    assert routing.wrc_before_launch(WRC) == ""  # already SteamVR: no second switch
    assert "put back" in routing.wrc_after_close(WRC)
    assert xr.kind == "pimax" and backup._pending_ids() == []
    assert routing.wrc_after_close(WRC) == ""


def test_wrc_crash_is_recovered_at_startup(monkeypatch):
    xr = FakeXR(monkeypatch)
    settings.save(wrc_steamvr_openxr=True)
    routing.wrc_before_launch(WRC)
    backup.recover()
    assert xr.kind == "pimax" and backup._pending_ids() == []


def test_wrc_session_ended_matches_label(monkeypatch):
    FakeXR(monkeypatch)
    settings.save(wrc_steamvr_openxr=True)
    routing.wrc_before_launch(WRC)
    backup.session_ended("EA Sports WRC")
    assert backup._pending_ids() == []


def test_wrc_declined_prompt_is_not_pending(monkeypatch):
    xr = FakeXR(monkeypatch)
    monkeypatch.setattr(runtimes, "elevated_reg_set", lambda k, n, v: None)  # admin prompt declined
    settings.save(wrc_steamvr_openxr=True)
    assert "didn't switch" in routing.wrc_before_launch(WRC)
    assert backup._pending_ids() == [] and xr.kind == "pimax"


def test_switch_to_still_makes_its_own_session(monkeypatch):
    FakeXR(monkeypatch)
    assert "now" in runtimes.switch_to("steamvr", "System runtime to SteamVR")
    assert [i.label for i in backup.sessions()] == ["System runtime to SteamVR"]


# 4: Get ready for…

def test_get_ready_reuses_preflight_with_auto_fixes(monkeypatch):
    seen = {}

    def fake(t, paths, hs, auto_fix_dll=True):
        seen["auto"] = auto_fix_dll
        return [routing.Step("Headset", True, hs),
                routing.Step("System OpenXR runtime", False, "VDXR", "Switch to Pimax OpenXR (admin prompt)", lambda: ""),
                routing.Step("Pimax Quad Views", None, "Set again")]
    monkeypatch.setattr(routing, "preflight", fake)
    lines = routing.get_ready(title("iracing", "iRacing"), [], "Crystal Light")
    assert seen["auto"] is True
    assert lines[0] == "iRacing isn't ready yet:"
    assert "Needs a fix: System OpenXR runtime" in lines[2] and "Switch to Pimax" in lines[2]
    assert lines[3] == "Note: Pimax Quad Views: Set again"


def test_get_ready_all_ok(monkeypatch, no_system):
    monkeypatch.setattr(xrlayers, "implicit_layers", lambda: [])
    monkeypatch.setattr(runtimes, "active", lambda: runtimes.Runtime("vdxr", "VDXR", "vdxr.json"))
    lines = routing.get_ready(title("iracing", "iRacing"), [], "Quest 3")
    assert lines[0].startswith("Ready for iRacing")
