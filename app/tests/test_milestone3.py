"""Milestone 3: Balanced presets (Pimax Play, in-game files, NVIDIA, Quest helper, selftest)."""
import hashlib
import json
from pathlib import Path

import pytest

from vrautoconfig import backup, catalog, nvidia, presets, quest, selftest
from vrautoconfig.catalog import Title

TITLES = {t.id: t for t in catalog.load()}


def title(**extra) -> Title:
    return Title("test", "Test Sim", 123, ("Test",), ("test.exe",), "none", "headset-default", extra)


def test_every_sim_has_a_balanced_preset():
    assert len(TITLES) == 13
    for t in TITLES.values():
        assert t.extra.get("pimax"), t.id
        assert presets.plan(t, "Crystal Light"), t.id
    for tid in ("acc", "rfactor-2", "dirt-rally-2"):  # OpenComposite sims get a DLL folder like AC
        assert "opencomposite_dir" in TITLES[tid].extra
    assert TITLES["acc"].extra["opencomposite_dir"].endswith("OpenVRv1_5_17/Win64")
    assert TITLES["rfactor-2"].extra["opencomposite_dir"] == "Bin64"


def test_catalog_refuses_controls_and_telemetry(tmp_path):
    good = (catalog.resource_dir("catalog") / "acc.toml").read_text(encoding="utf-8")
    for bad in ('file = "{documents}/x/controls.json"\nkey = "a"\nvalue = 1',
                'file = "{documents}/x/hardware.xml"\nkey = "udp@port"\nvalue = 1',
                'file = "{documents}/iRacing/app.ini"\nkey = "a/b"\nvalue = 1'):
        (tmp_path / "x.toml").write_text(good + "\n[[settings]]\n" + bad + "\n", encoding="utf-8")
        with pytest.raises(catalog.CatalogError):
            catalog.load(tmp_path)


def test_ini_keeps_comments_and_only_changes_targets(tmp_path):
    f = tmp_path / "rendererDX11OpenXR.ini"
    f.write_bytes(b"[Graphics Options]\r\nMSAASamples=2     \t; 2, 4 or 8\r\nShaderQuality=3\r\n[Other]\r\nMSAASamples=9\r\n")
    t = title(settings=[{"file": str(f), "key": "Graphics Options/MSAASamples", "value": "4"}])
    ch = presets.plan(t, "Crystal Light")
    assert [c.status for c in ch if c.layer == "Game"] == ["change"]
    assert presets.write_changes(ch)[0].startswith("✔")
    assert f.read_bytes() == b"[Graphics Options]\r\nMSAASamples=4     \t; 2, 4 or 8\r\nShaderQuality=3\r\n[Other]\r\nMSAASamples=9\r\n"


def test_missing_key_is_skipped_not_added(tmp_path):
    f = tmp_path / "video.ini"
    f.write_text("[VIDEO]\nVSYNC=1\n", encoding="utf-8")
    t = title(settings=[{"file": str(f), "key": "VIDEO/NEWKEY", "value": "1"}])
    ch = [c for c in presets.plan(t, "Quest 3") if c.layer == "Game"]
    assert ch[0].status == "no-key"
    presets.write_changes(ch)
    assert f.read_text(encoding="utf-8") == "[VIDEO]\nVSYNC=1\n"


def test_csp_key_from_defaults_goes_into_the_user_file(tmp_path):
    user = tmp_path / "docs" / "vr_tweaks.ini"
    user.parent.mkdir()
    user.write_text("", encoding="utf-8")
    dflt = tmp_path / "ac" / "extension" / "config" / "vr_tweaks.ini"
    dflt.parent.mkdir(parents=True)
    dflt.write_text("[SINGLE_PASS_STEREO]\nUSE_VRS=1 ; Active; 1 or 0\nVRS_AREA=2 ; area\n", encoding="utf-8")
    t = title(settings=[{"file": str(user), "defaults": "{game}/extension/config/vr_tweaks.ini",
                         "key": "SINGLE_PASS_STEREO/VRS_AREA", "crystal": "2", "quest": "1"},
                        {"file": str(user), "defaults": "{game}/extension/config/vr_tweaks.ini",
                         "key": "SINGLE_PASS_STEREO/NOT_IN_THIS_VERSION", "value": "1"}])
    ch = presets.plan(t, "Quest 3", str(tmp_path / "ac"))
    assert [c.status for c in ch if c.layer == "Game"] == ["add", "no-key"]
    assert presets.write_changes(ch)[0].startswith("✔")
    assert user.read_text(encoding="utf-8").split() == ["[SINGLE_PASS_STEREO]", "VRS_AREA=1"]
    assert dflt.read_text(encoding="utf-8").startswith("[SINGLE_PASS_STEREO]\nUSE_VRS=1")  # defaults untouched


def test_json_keeps_style_types_and_other_sections(tmp_path):
    f = tmp_path / "Settings.JSON"
    data = {"Controls": {"Steering": 1.5}, "Graphic Options": {"Max Framerate": 0.0, "Shadows": 4, "x#": "help"}}
    f.write_text(json.dumps(data, indent=4).replace("\n", "\r\n") + "\r\n", encoding="utf-8")
    t = title(settings=[{"file": str(f), "key": "Graphic Options/Max Framerate", "value": 87},
                        {"file": str(f), "key": "Graphic Options/Shadows", "value": 2}])
    assert presets.write_changes(presets.plan(t, "Crystal Light"))[0].startswith("✔")
    text = f.read_bytes().decode()
    assert '"Max Framerate": 87.0' in text and '"Shadows": 2' in text and "\r\n    \"Controls\"" in text
    assert json.loads(text)["Controls"] == {"Steering": 1.5}


def test_pimax_per_game_file(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    cfg = tmp_path / "Pimax" / "AppConfig"
    cfg.mkdir(parents=True)
    f = cfg / "steam.app.123.json"
    f.write_text('{\n   "piplay_display_quality_level" : -1,\n   "runtime_enable_openxr_quadviews_fr" : 1,\n'
                 '   "runtime_pixels_per_display_pixel_rate" : 1,\n   "runtime_quadviews_rendering_level" : 0\n}\n',
                 encoding="utf-8")
    t = title(pimax={"render_quality": 0.8, "quad_views": "balanced", "refresh_hz": 90, "smart_smoothing": False})
    ch = presets.plan(t, "Crystal Light")
    by = {c.key: c for c in ch}
    assert by["runtime_pixels_per_display_pixel_rate"].status == "change"
    assert by["runtime_dbg_asw_enable"].status == "no-key"  # not in this game's file: skipped
    assert any(c.status == "manual" and "Refresh" in c.label for c in ch)
    assert not presets.plan(t, "Quest 3") or all(c.layer != "Pimax Play" for c in presets.plan(t, "Quest 3"))
    presets.write_changes(ch)
    d = json.loads(f.read_text(encoding="utf-8"))
    assert d == {"piplay_display_quality_level": 3, "runtime_enable_openxr_quadviews_fr": 1,
                 "runtime_pixels_per_display_pixel_rate": 0.8, "runtime_quadviews_rendering_level": 1}
    assert '" : 3' in f.read_text(encoding="utf-8")  # Pimax's own spacing kept

    # Quad Views is set again before launch, but only once you've applied the preset
    f.write_text(f.read_text(encoding="utf-8").replace('"runtime_quadviews_rendering_level" : 1',
                                                       '"runtime_quadviews_rendering_level" : 0'), encoding="utf-8")
    assert presets.reapply_quad_views(t) == ""
    presets.mark_applied("test", "Crystal Light")
    assert presets.reapply_quad_views(t).startswith("✔")
    assert json.loads(f.read_text(encoding="utf-8"))["runtime_quadviews_rendering_level"] == 1


def test_xml_attribute_text_and_pmr_line(tmp_path):
    ams = tmp_path / "graphicsconfigdx11.xml"
    ams.write_text('<data>\n  <prop name="AntiAlias" antialias="0" />\n  <prop name="Vsync" vsync="1" />\n</data>\n')
    rr = tmp_path / "graphics_options.xml"
    rr.write_text('<g>\n  <multiSampleLevel type="uint32">2</multiSampleLevel>\n</g>\n')
    pmr = tmp_path / "game.xml"
    pmr.write_text('<?xml version="1.0"?>\n<game>\n    <startMode>1</startMode>\n</game>\n')
    t = title(settings=[{"file": str(ams), "key": "prop[name=AntiAlias]@antialias", "value": "2"},
                        {"file": str(rr), "key": "multiSampleLevel", "value": "8"},
                        {"file": str(pmr), "key": "vr@enabled", "value": "true",
                         "create": '<vr enabled="true" overlayHeadLocked="false"/>', "create_after": "<game>"}])
    log = presets.write_changes(presets.plan(t, "Crystal Light"))
    assert all(l.startswith("✔") for l in log), log
    assert 'antialias="2"' in ams.read_text() and 'vsync="1"' in ams.read_text()
    assert ">8<" in rr.read_text()
    assert pmr.read_text() == ('<?xml version="1.0"?>\n<game>\n    <vr enabled="true" overlayHeadLocked="false"/>'
                               '\n    <startMode>1</startMode>\n</game>\n')
    assert [c.status for c in presets.plan(t, "Crystal Light") if c.layer == "Game"] == ["same"] * 3


def test_a_bad_write_is_put_back(tmp_path, monkeypatch):
    f = tmp_path / "video.ini"
    f.write_text("[VIDEO]\nVSYNC=1\nOTHER=5\n", encoding="utf-8")
    t = title(settings=[{"file": str(f), "key": "VIDEO/VSYNC", "value": "0"}])
    monkeypatch.setattr(presets, "set_many", lambda kind, text, items: text.replace("OTHER=5", "OTHER=6"))
    log = presets.write_changes(presets.plan(t, "Crystal Light"))
    assert log[0].startswith("✖")
    assert f.read_text(encoding="utf-8") == "[VIDEO]\nVSYNC=1\nOTHER=5\n"


def test_apply_waits_for_the_game_to_close_then_backs_up_and_restores(tmp_path, monkeypatch):
    f = tmp_path / "video.ini"
    f.write_text("[CAMERA]\nMODE=DEFAULT\n", encoding="utf-8")
    t = title(settings=[{"file": str(f), "key": "CAMERA/MODE", "value": "OPENVR", "needs_closed": ["content manager"]}])
    monkeypatch.setattr(presets.winapi, "process_names", lambda: {"content manager"})
    with pytest.raises(RuntimeError, match="Content Manager|content manager"):
        presets.apply(t, "Crystal Light")
    monkeypatch.setattr(presets.winapi, "process_names", lambda: {"test"})
    with pytest.raises(RuntimeError, match="running"):
        presets.apply(t, "Crystal Light")
    monkeypatch.setattr(presets.winapi, "process_names", lambda: set())
    presets.apply(t, "Crystal Light")
    assert "MODE=OPENVR" in f.read_text(encoding="utf-8")
    presets.latest_session(t).restore()
    assert f.read_text(encoding="utf-8") == "[CAMERA]\nMODE=DEFAULT\n"
    assert presets.latest_session(t) is None


def test_selftest_never_writes_the_real_files(tmp_path):
    real = tmp_path / "real.ini"
    real.write_text("[A]\nB=1\n", encoding="utf-8")
    before = hashlib.sha256(real.read_bytes()).hexdigest()
    t = title(settings=[{"file": str(real), "key": "A/B", "value": "2"}])
    lines = []
    assert selftest.run_presets([t], {}, lines.append)
    assert hashlib.sha256(real.read_bytes()).hexdigest() == before
    assert any("✔" in l for l in lines)


def test_selftest_on_this_pcs_real_files():
    """On the dev PC this runs every preset against copies of his real files. Elsewhere it finds none."""
    lines = []
    assert selftest.run_presets(log=lines.append), "\n".join(lines)


def test_nvidia_profile_is_wrc_only_and_needs_npi(monkeypatch):
    assert [t for t in TITLES.values() if t.extra.get("nvidia")] == [TITLES["ea-wrc"]]
    nip = nvidia.nip_text("EA SPORTS WRC", "WRC.exe")
    assert "<string>wrc.exe</string>" in nip and "8102046" in nip and "Base Profile" not in nip
    monkeypatch.setattr(nvidia, "find_npi", lambda: None)
    with pytest.raises(RuntimeError, match="Profile Inspector"):
        nvidia.apply(TITLES["ea-wrc"])


def test_quest_helper_is_a_clear_no_op_without_adb(monkeypatch):
    monkeypatch.setattr(quest, "adb", lambda: None)
    for fn in (quest.start_session, quest.end_session, quest.battery):
        assert "adb isn't installed" in fn()
    assert quest.recover() == ""


def test_quest_session_switches_and_never_logs_the_pin(monkeypatch, data_dir):
    calls, state = [], {}

    def fake_run(args, timeout=20):
        calls.append(args)
        if args == ["devices"]:
            return "List of devices attached\n2G0YC1234\tdevice\n"
        if "SET_PROPERTY" in args:
            for a in args:
                if a.startswith("disable_"):
                    k, _, v = a.split(":")
                    state[k] = v
            return "Result: Bundle[{}]"
        if "GET_PROPERTY" in args:
            return "Result: Bundle[{" + ", ".join(f"{k}={v}" for k, v in state.items()) + "}]"
        return "  level: 81\n"

    monkeypatch.setattr(quest, "_run", fake_run)
    monkeypatch.setattr(quest, "_pin", lambda: "4321")
    assert "are off" in quest.start_session()
    assert state == dict.fromkeys(quest.PROPS, "true")
    assert "left open" in quest.recover() and state == dict.fromkeys(quest.PROPS, "false")
    assert quest.battery() == "Quest battery: 81%"
    assert not (data_dir / quest.PENDING).exists()
