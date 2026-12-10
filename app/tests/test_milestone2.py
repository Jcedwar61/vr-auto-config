import json
from pathlib import Path

import pytest

from vrautoconfig import acstack, backup, catalog, opencomposite, routing, runtimes

TITLES = {t.id: t for t in catalog.load()}


def _pe64(extra: bytes) -> bytes:
    head = bytearray(512)
    head[0:2] = b"MZ"
    head[0x3C:0x40] = (0x80).to_bytes(4, "little")
    head[0x80:0x84] = b"PE\0\0"
    head[0x84:0x86] = (0x8664).to_bytes(2, "little")
    return bytes(head) + extra


VALVE_VERSION = "CompanyName".encode("utf-16-le") + b"\0\0" + "Valve Corporation".encode("utf-16-le") + b"\0\0"


@pytest.fixture
def oc_build(tmp_path):
    d = tmp_path / "OpenComposite" / "bin" / "x64"
    d.mkdir(parents=True)
    (d / "openvr_api.dll").write_bytes(_pe64(b"OpenComposite build 2025"))
    return tmp_path / "OpenComposite"


@pytest.fixture
def ac(tmp_path):
    root = tmp_path / "assettocorsa"
    (root / "system" / "x64").mkdir(parents=True)
    (root / "system" / "x64" / "openvr_api.dll").write_bytes(_pe64(VALVE_VERSION))
    return root


def test_pin_and_place_with_backup(oc_build, ac):
    opencomposite.pin_from(oc_build)
    folder = ac / "system" / "x64"
    assert opencomposite.check(folder).state == "valve"
    opencomposite.install(folder, "Assetto Corsa")
    assert opencomposite.check(folder).state == "ok"
    assert opencomposite.identify(folder / "openvr_api_original.dll") == "valve"
    # one-click restore puts Valve's DLL back and removes the extra copy
    backup.load(backup.sessions()[0].id).restore()
    assert opencomposite.identify(folder / "openvr_api.dll") == "valve"
    assert not (folder / "openvr_api_original.dll").exists()


def test_unknown_dll_is_never_overwritten(oc_build, ac):
    opencomposite.pin_from(oc_build)
    dll = ac / "system" / "x64" / "openvr_api.dll"
    dll.write_bytes(_pe64(b"some other mod"))
    with pytest.raises(ValueError):
        opencomposite.install(dll.parent, "AC")
    assert b"some other mod" in dll.read_bytes()


def test_pin_from_launcher_folder(tmp_path):
    b = tmp_path / "OpenComposite" / "Runtime" / "bin"
    b.mkdir(parents=True)
    (b / "vrclient.dll").write_bytes(b"MZ" + b"\0" * 600 + b"OpenComposite")  # 32-bit: skipped
    (b / "vrclient_x64.dll").write_bytes(_pe64(b"OpenComposite launcher build"))
    opencomposite.pin_from(tmp_path / "OpenComposite")
    assert b"launcher build" in opencomposite.pinned().read_bytes()


def test_rejects_32bit_or_non_oc(tmp_path):
    bad = tmp_path / "openvr_api.dll"
    bad.write_bytes(b"MZ" + b"\0" * 600 + b"OpenComposite")
    with pytest.raises(ValueError):
        opencomposite.pin_from(bad)


def test_preflight_routes_and_auto_fixes_after_update(oc_build, ac, monkeypatch):
    opencomposite.pin_from(oc_build)
    monkeypatch.setattr(runtimes, "active", lambda: runtimes.Runtime("pimax", "Pimax OpenXR", "x.json"))
    monkeypatch.setattr(runtimes, "system_opencomposite_on", lambda: False)
    t = TITLES["assetto-corsa"]
    # AC loads the DLL from its root (next to acs.exe). Stock AC has none there: offered, not auto-placed.
    steps = routing.preflight(t, [str(ac)], "Crystal Light")
    assert [s.fix_label for s in steps if s.ok is False] == ["Place it"]
    # an older OpenComposite in the root (placed by hand before) is updated automatically
    (ac / "openvr_api.dll").write_bytes(_pe64(b"OpenComposite build 2024"))
    steps = routing.preflight(t, [str(ac)], "Crystal Light")
    assert routing.ready(steps), steps
    assert opencomposite.check(ac).state == "ok"
    assert opencomposite.identify(ac / "system" / "x64" / "openvr_api.dll") == "valve"  # left alone
    assert routing.route_word(t, "Crystal Light") == "OpenComposite → Pimax OpenXR"
    # wrong runtime for the Quest: held, with a fix offered
    steps = routing.preflight(t, [str(ac)], "Quest 3")
    bad = [s for s in steps if s.ok is False]
    assert [s.name for s in bad] == ["System OpenXR runtime"] and bad[0].fix
    # no headset: held
    assert not routing.ready(routing.preflight(TITLES["iracing"], ["x"], "No headset"))
    assert routing.route_word(TITLES["automobilista-2"], "Crystal Light").startswith("SteamVR")


def test_system_opencomposite_off(tmp_path):
    vr = tmp_path / "openvrpaths.vrpath"
    vr.write_text(json.dumps({"runtime": ["C:\\OpenComposite", "C:\\Steam\\steamapps\\common\\SteamVR"]}), encoding="utf-8")
    assert runtimes.system_opencomposite_on(vr)
    runtimes.system_opencomposite_off(vr)
    assert not runtimes.system_opencomposite_on(vr)
    backup.load(backup.sessions()[0].id).restore()
    assert runtimes.system_opencomposite_on(vr)


def test_ac_stack_detection(tmp_path):
    docs = tmp_path / "Docs"
    (docs / "Assetto Corsa" / "logs").mkdir(parents=True)
    (docs / "Assetto Corsa" / "logs" / "custom_shaders_patch.log").write_text(
        "Custom Shaders Patch v0.3.1 (4302)\nstuff\n", encoding="utf-8")
    (docs / "Assetto Corsa" / "cfg").mkdir(parents=True)
    (docs / "Assetto Corsa" / "cfg" / "video.ini").write_text("[POST_PROCESS]\nENABLED=1\nFILTER=PureVR\n", encoding="utf-8")
    d, f = tmp_path / "D" / "assettocorsa", tmp_path / "F" / "assettocorsa"
    for r in (d, f):
        (r / "system" / "cfg" / "ppfilters").mkdir(parents=True)
    (f / "dwrite.dll").write_bytes(b"MZ")
    (f / "system" / "cfg" / "ppfilters" / "PureVR.ini").write_text("", encoding="utf-8")
    ctrl = f / "extension" / "weather-controllers" / "pureCtrl"
    ctrl.mkdir(parents=True)
    (ctrl / "manifest.ini").write_text("[ABOUT]\nVERSION = 1.3\n", encoding="utf-8")  # controller, not Pure
    man = f / "extension" / "weather" / "pure"
    man.mkdir(parents=True)
    (man / "manifest.ini").write_text("[ABOUT]\nNAME=Pure\nVERSION = 3.27\n", encoding="utf-8")
    (docs / "Assetto Corsa" / "cfg" / "extension").mkdir()
    (docs / "Assetto Corsa" / "cfg" / "extension" / "weather_fx.ini").write_text(
        "[BASIC]\nCONTROLLER='pureCtrl static'\nIMPLEMENTATION=Pure LCS\n", encoding="utf-8")
    cm = tmp_path / "cm"
    cm.mkdir()
    # real CM format: one header byte, then LZF; here an all-literal LZF stream; paths have doubled backslashes
    body = ("version: 2\n_ac_root\t" + str(f).replace("\\", "\\\\") + "\n").encode()
    lzf = b"".join(bytes([len(body[i:i + 32]) - 1]) + body[i:i + 32] for i in range(0, len(body), 32))
    (cm / "Values.data").write_bytes(b"\x0b" + lzf)
    st = acstack.detect([str(d), str(f)], [], docs=docs, cm_folder=cm)
    assert st.ac_root == str(f) and "Content Manager" in st.ac_root_reason
    assert st.csp_version == "0.3.1 (4302)"
    assert st.pure_version == "3.27" and st.pure_selected is True
    (docs / "Assetto Corsa" / "logs" / "custom_shaders_patch.log").write_text(
        "CSP v0.3.1/4302, enabled\n", encoding="utf-8")  # the real log's format
    assert acstack.csp_version(docs, str(f))[0] == "0.3.1 (4302)"
    assert st.pp_filter == "PureVR" and st.pp_filters == ["PureVR"]
