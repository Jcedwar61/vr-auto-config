"""1.0.4: the audit fixes (AUDIT-2026-12-09)."""
import json
import re
import subprocess
from pathlib import Path

import pytest

from vrautoconfig import __version__, backup, opencomposite, presets, quest, settings, startup, winapi
from vrautoconfig.catalog import Title

ROOT = Path(__file__).resolve().parents[2]


def title(**extra) -> Title:
    return Title("test", "Test Sim", 123, ("Test",), ("test.exe",), "none", "headset-default", extra)


# 1: the Store PIN never leaks, even when adb times out with it on the command line

def test_pin_is_scrubbed_when_adb_times_out(monkeypatch):
    def fake_run(args, timeout=20):
        if args == ["devices"]:
            return "List\nabc\tdevice\n"
        raise subprocess.TimeoutExpired(["adb", *args], timeout)
    monkeypatch.setattr(quest, "_run", fake_run)
    monkeypatch.setattr(quest, "_pin", lambda: "246813")
    for fn in (quest.start_session, quest.end_session):
        msg = fn()
        assert "246813" not in msg and "****" in msg


# 2 and 4: pending sessions, crash recovery, partial restores

def _session_with_file(tmp_path, label):
    f = tmp_path / f"{len(list(tmp_path.glob('*.ini')))}.ini"
    f.write_text("a=1\n", encoding="utf-8")
    s = backup.start(label)
    s.backup_file(f)
    f.write_text("a=2\n", encoding="utf-8")
    return s, f


def test_pending_is_a_list_and_reads_the_old_format(tmp_path, data_dir):
    s1, f1 = _session_with_file(tmp_path, "Tune step: Test Sim (Crystal Light)")
    (data_dir / backup.PENDING).write_text(json.dumps({"session": s1.id}), encoding="utf-8")  # 1.0.3 format
    s2, f2 = _session_with_file(tmp_path, "XRFrameTools logging on for a tune")
    backup.mark_pending(s2)
    assert backup._pending_ids() == [s1.id, s2.id]
    backup.recover()
    assert f1.read_text(encoding="utf-8") == f2.read_text(encoding="utf-8") == "a=1\n"
    assert not (data_dir / backup.PENDING).exists()


def test_session_end_clears_only_that_titles_pending(tmp_path):
    s1, _ = _session_with_file(tmp_path, "Quad Views re-applied: Test Sim")
    s2, _ = _session_with_file(tmp_path, "Tune step: Other Sim (Crystal Light)")
    backup.mark_pending(s1)
    backup.mark_pending(s2)
    backup.session_ended("Test Sim")
    assert backup._pending_ids() == [s2.id]


def test_partial_restore_stays_unrestored_and_pending(tmp_path, monkeypatch):
    s, f = _session_with_file(tmp_path, "Tune step: Test Sim (Crystal Light)")
    backup.mark_pending(s)
    real = backup._restore_item
    monkeypatch.setattr(backup, "_restore_item", lambda folder, item: (_ for _ in ()).throw(OSError("locked")))
    log = backup.recover()
    assert any("failed" in line for line in log)
    assert backup._pending_ids() == [s.id]
    assert not backup.load(s.id).m["restored"]
    monkeypatch.setattr(backup, "_restore_item", real)  # the file is free again: the next start finishes it
    backup.recover()
    assert backup._pending_ids() == [] and backup.load(s.id).m["restored"]


def test_balanced_apply_is_not_pending(tmp_path, monkeypatch):
    f = tmp_path / "video.ini"
    f.write_text("[VIDEO]\nVSYNC=1\n", encoding="utf-8")
    t = title(settings=[{"file": str(f), "key": "VIDEO/VSYNC", "value": "0"}])
    monkeypatch.setattr(presets.winapi, "process_names", lambda: {"explorer"})
    presets.apply(t, "Crystal Light")
    assert backup._pending_ids() == []


# 3: restores refuse while a sim or Content Manager runs

def test_restore_blockers():
    t = title()
    assert presets.restore_blockers([t], {"test"}) == ["Test Sim is running (test.exe)"]
    assert "Content Manager" in presets.restore_blockers([t], {"content manager"})[0]
    assert presets.restore_blockers([t], {"explorer"}) == []


# 5: only a DLL whose version info says Valve, with no wrapper marker, is Valve's

def _ver(company: str) -> bytes:
    return "CompanyName".encode("utf-16-le") + b"\0\0" + company.encode("utf-16-le") + b"\0\0"


def test_wrappers_are_unknown_not_valve(tmp_path):
    cases = {b"Valve vrclient": "unknown",                        # plain strings are not enough
             _ver("Valve Corporation"): "valve",
             _ver("Valve Corporation") + b"OpenVR-FSR by fholger": "unknown",
             _ver("Valve Corporation") + b"vrperfkit": "unknown",
             _ver("Someone Else"): "unknown"}
    for i, (data, want) in enumerate(cases.items()):
        p = tmp_path / f"{i}.dll"
        p.write_bytes(b"MZ" + b"\0" * 100 + data)
        assert opencomposite.identify(p) == want, data


def test_valve_signed_dll_without_version_info_is_valve(tmp_path):
    cert = b"0..U....Valve Corporation0.."
    head = bytearray(0x200)
    head[0:2], head[0x3C:0x40] = b"MZ", (0x80).to_bytes(4, "little")
    head[0x80:0x84] = b"PE\0\0"
    head[0x98:0x9A] = (0x20B).to_bytes(2, "little")        # PE32+
    sec = 0x98 + 112 + 32                                    # data directory 4: certificates
    head[sec:sec + 4], head[sec + 4:sec + 8] = (0x200).to_bytes(4, "little"), len(cert).to_bytes(4, "little")
    p = tmp_path / "openvr_api.dll"
    p.write_bytes(bytes(head) + cert)
    assert opencomposite.identify(p) == "valve"
    p.write_bytes(bytes(head) + cert + b"vrperfkit")
    assert opencomposite.identify(p) == "unknown"


# 6 and 7: mark applied only on success; OSError per file is handled and the spare always goes

def test_nothing_written_is_not_marked_applied(tmp_path, monkeypatch):
    f = tmp_path / "video.ini"
    f.write_text("[VIDEO]\nVSYNC=1\n", encoding="utf-8")
    t = title(settings=[{"file": str(f), "key": "VIDEO/VSYNC", "value": "0"}])
    monkeypatch.setattr(presets.winapi, "process_names", lambda: {"explorer"})
    monkeypatch.setattr(presets, "write_text", lambda *a: (_ for _ in ()).throw(PermissionError("read-only")))
    log = presets.apply(t, "Crystal Light")
    assert log[0].startswith("✖") and "read-only" in log[0]
    assert not presets.was_applied("test", "Crystal Light")
    assert f.read_text(encoding="utf-8") == "[VIDEO]\nVSYNC=1\n"
    assert not list(tmp_path.glob("*.vrac-tmp"))


def test_one_bad_file_does_not_stop_the_others(tmp_path, monkeypatch):
    a, b = tmp_path / "a.ini", tmp_path / "b.ini"
    for f in (a, b):
        f.write_text("[V]\nX=1\n", encoding="utf-8")
    t = title(settings=[{"file": str(a), "key": "V/X", "value": "2"}, {"file": str(b), "key": "V/X", "value": "2"}])
    real = presets.write_text
    monkeypatch.setattr(presets, "write_text",
                        lambda p, *r: (_ for _ in ()).throw(OSError("locked")) if p.name == "a.ini" else real(p, *r))
    log = presets.write_changes(presets.plan(t, "Crystal Light"))
    assert log[0].startswith("✖") and log[1].startswith("✔")
    assert "X=2" in b.read_text(encoding="utf-8") and not list(tmp_path.glob("*.vrac-tmp"))


# 8: a failed process list is None, and blocks writes instead of meaning "nothing runs"

def test_failed_process_list(monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "run", lambda *a, **k: "")
    assert winapi.process_names() is None
    monkeypatch.setattr(presets.winapi, "process_names", lambda: None)
    assert presets.running_blockers(title(), []) and presets.restore_blockers([title()])


# 9 and 10: the PIN message matches the check; Quest over the network

def test_pin_message_matches_the_check():
    with pytest.raises(ValueError, match="4 to 8 digits"):
        quest.save_pin("123")


def test_quest_ip_runs_adb_connect_first(monkeypatch):
    calls = []
    monkeypatch.setattr(quest, "_run", lambda args, timeout=20: calls.append(args) or "List\n")
    settings.save(quest_ip="192.168.1.50")
    msg = quest.connected()
    assert calls[0] == ["connect", "192.168.1.50:5555"] and "wireless debugging" in msg


# 11 to 15: packaging

def test_settings_defaults_and_autostart_only_when_frozen():
    assert settings.load()["start_with_windows"] is True
    assert startup.set_autostart(True) is False  # running from source: the Run key is left alone
    assert startup.run_command().endswith("--tray")


def test_version_in_one_place_and_installer_bits():
    iss = (ROOT / "packaging" / "installer.iss").read_text(encoding="utf-8")
    cmd = (ROOT / "packaging" / "build.cmd").read_text(encoding="utf-8")
    assert __version__.count(".") == 2
    assert not re.search(r"\d+\.\d+\.\d+", iss + cmd)
    assert f"AppMutex={startup.MUTEX}" in iss and "CloseApplications=yes" in iss and "uninsdeletevalue" in iss
    assert (ROOT / "packaging" / "app.ico").read_bytes()[:4] == b"\0\0\1\0"
    assert (ROOT / "app" / "vrautoconfig" / "resources" / "app.ico").exists()
