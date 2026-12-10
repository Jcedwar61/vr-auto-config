"""v1.1.0: CSP and PP-filter picks, the Quest charger reminder, re-check versions, scanner extras."""
import json
import os
from pathlib import Path

from vrautoconfig import acstack, quest, recheck, scanner


def _cm(tmp_path, versions):
    d = tmp_path / "cm" / "Temporary" / "Patch"
    d.mkdir(parents=True)
    (d / "Manifest.json").write_text(json.dumps(
        [{"version": v, "build": i, "tags": [t]} for i, (v, t) in enumerate(versions)]), encoding="utf-8")
    return tmp_path / "cm"


VERSIONS = [("0.1.79", "recommended"), ("0.2.11", "recommended"), ("0.3.0", "buggy"), ("0.3.1", "untested")]


def test_csp_recommends_newest_stable_and_cm_switches(tmp_path):
    st = acstack.AcStack(csp_version="0.2.11 (3465)", pure_version="3.27")
    r = acstack.recommend_csp(st, cm_folder=_cm(tmp_path, VERSIONS))
    assert r["action"] == "switch" and r["version"] == "0.3.1"
    assert "Content Manager does the switch" in r["text"] and "Pure 3.27" in r["text"]


def test_csp_never_downgrades(tmp_path):
    cm = _cm(tmp_path, VERSIONS)
    for cur in ("0.3.1 (4302)", "0.3.2-preview5"):
        r = acstack.recommend_csp(acstack.AcStack(csp_version=cur), cm_folder=cm)
        assert r["action"] == "keep" and r["version"] == cur


def test_csp_feature_floor(tmp_path):
    cm = _cm(tmp_path, [("0.1.79", "recommended"), ("0.2.7", "untested")])
    r = acstack.recommend_csp(acstack.AcStack(), cm_folder=cm)   # 0.2.7 is below the HT-fix floor
    assert r["version"] == "" and r["action"] == "keep"
    assert acstack.recommend_csp(acstack.AcStack(), ("NVIDIA VRS",), cm_folder=cm)["version"] == "0.2.7"


def test_pp_filters_ranked(tmp_path):
    pp = tmp_path / "ac" / "system" / "cfg" / "ppfilters"
    pp.mkdir(parents=True)
    files = {
        "default": "[YEBIS]\n",
        "pure": "[ABOUT]\nAUTHOR=Peter Boese\n[YEBIS]\n",
        "pureVR": "[ABOUT]\nAUTHOR=Peter Boese\n",
        "StormX-VR-LCS": "[ABOUT]\nAUTHOR=x\n[YEBIS]\n",
        "Screen VR": "[ABOUT]\nNOTES=VR mode\n[YEBIS]\n",
        "Photo": "[ABOUT]\nNOTES=Sol 2.2\n[YEBIS]\n",
        "Fancy": "; needs Extra FX on\n[YEBIS]\n",
    }
    for n, t in files.items():
        (pp / f"{n}.ini").write_text(t, encoding="utf-8")
    st = acstack.AcStack(ac_root=str(tmp_path / "ac"), pp_filters=sorted(files), pure_selected=True)
    r = acstack.rank_pp_filters(st)
    assert [x["name"] for x in r][:5] == ["pureVR", "pure", "StormX-VR-LCS", "Screen VR", "default"]
    assert {x["name"] for x in r if x["risky"]} == {"Photo", "Fancy"}
    assert all(x["risky"] for x in r[-2:])


def test_charger_reminder():
    assert quest.charger_reminder(None) == "" and quest.charger_reminder(90) == ""
    assert "65 W" in quest.charger_reminder(120)


def test_recheck(tmp_path, monkeypatch):
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"x")
    vers = {"nv": "621.24", "px": "2.0.4"}
    monkeypatch.setattr(recheck, "nvidia_driver", lambda: vers["nv"])
    monkeypatch.setattr(recheck, "pimax_play", lambda: vers["px"])
    monkeypatch.setattr(recheck.winapi, "file_version", lambda p: "1.0")
    assert recheck.changed_since_tune("assetto-corsa", [str(exe)]) == []   # never tuned
    recheck.record("assetto-corsa", [str(exe)])
    assert recheck.changed_since_tune("assetto-corsa", [str(exe)]) == []
    vers["nv"], vers["px"] = "625.10", ""            # Pimax unreadable now: not a change
    assert recheck.changed_since_tune("assetto-corsa", [str(exe)]) == ["NVIDIA driver: 621.24 -> 625.10"]


def test_xbox_and_pimax_games(tmp_path):
    (tmp_path / "XboxGames" / "Forza Horizon 5" / "Content").mkdir(parents=True)
    (tmp_path / "XboxGames" / "GameSave" / "wgs").mkdir(parents=True)
    xb = scanner.xbox_games([str(tmp_path)])
    assert [(g.name, g.source) for g in xb] == [("Forza Horizon 5", "Xbox")]
    man = tmp_path / "manifest"
    man.mkdir()
    game = tmp_path / "acc" / "acc.exe"
    game.parent.mkdir()
    game.write_bytes(b"")
    (man / "a.json").write_text(json.dumps({"name": "acc", "route": str(game)}), encoding="utf-8")
    (man / "b.json").write_text(json.dumps({"name": "AC", "route": "steam://launch/244210/VR"}), encoding="utf-8")
    assert [(g.name, g.path) for g in scanner.pimax_games(str(man))] == [("acc", str(game.parent))]


def test_xbox_unreal_cant_inject(tmp_path):
    exe = tmp_path / "Game" / "Content" / "Proj" / "Binaries" / "WinGDK" / "Proj-WinGDK-Shipping.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"++UE4+Release-4.27")
    r = scanner.classify([scanner.Game("Game", str(tmp_path / "Game"), "Xbox")], [], "", {}, {})
    assert r.uevr[0].rating == "Blocked" and "can't inject" in r.uevr[0].reason


def test_incremental_walk(tmp_path, monkeypatch):
    (tmp_path / "Games" / "One").mkdir(parents=True)
    (tmp_path / "Games" / "One" / "openvr_api.dll").write_bytes(b"")
    (tmp_path / "Games" / "One" / "One.exe").write_bytes(b"")
    old = {}
    first = scanner.walk_drives([str(tmp_path)], set(), new=old)
    assert [g.name for g in first] == ["One"]
    listed = []
    real = scanner._list_folder
    monkeypatch.setattr(scanner, "_list_folder", lambda d, e: listed.append(d) or real(d, e))
    new = {}
    again = scanner.walk_drives([str(tmp_path)], set(), old=old, new=new)
    assert [g.name for g in again] == ["One"] and listed == []   # nothing changed: nothing listed
    (tmp_path / "Games" / "Two").mkdir()
    (tmp_path / "Games" / "Two" / "Two.exe").write_bytes(b"")
    (tmp_path / "Games" / "Two" / "openxr_loader.dll").write_bytes(b"")
    third = scanner.walk_drives([str(tmp_path)], set(), old=new, new={})
    assert sorted(g.name for g in third) == ["One", "Two"]
    assert os.path.join(str(tmp_path), "Games") in listed and os.path.join(str(tmp_path), "Games", "One") not in listed


def test_scan_saves_index_and_full_fallback(tmp_path):
    drive = tmp_path / "drive"
    (drive / "G").mkdir(parents=True)
    scanner.scan([], drives=[str(drive)], games=[], fetch=lambda a: [])
    idx = json.loads((scanner.data_dir() / "scan-index.json").read_text(encoding="utf-8"))
    assert str(drive) in idx["folders"]
    scanner.scan([], drives=[str(drive)], games=[], fetch=lambda a: [], full=True)
