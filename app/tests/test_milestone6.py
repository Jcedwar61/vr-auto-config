"""Milestone 6: Restore per title and everything, text size, selftest's new checks, and the window itself."""
import os

import pytest

from vrautoconfig import backup, selftest, settings


def changed_file(tmp_path, name, label):
    f = tmp_path / name
    f.write_text("original\n", encoding="utf-8")
    s = backup.start(label)
    s.backup_file(f)
    f.write_text("changed\n", encoding="utf-8")
    return f


def test_restore_one_title_leaves_the_others(tmp_path):
    ac = changed_file(tmp_path, "ac.ini", "Balanced preset: Assetto Corsa (Crystal Light)")
    acc = changed_file(tmp_path, "acc.json", "Balanced preset: Assetto Corsa Competizione (Quest 3)")
    dll = changed_file(tmp_path, "openvr_api.dll", "Assetto Corsa: OpenComposite DLL")
    assert {i.label for i in backup.for_title("Assetto Corsa")} == {
        "Balanced preset: Assetto Corsa (Crystal Light)", "Assetto Corsa: OpenComposite DLL"}
    backup.restore_many(backup.for_title("Assetto Corsa"))
    assert ac.read_text() == "original\n" and dll.read_text() == "original\n"
    assert acc.read_text() == "changed\n"
    assert backup.for_title("Assetto Corsa") == []


def test_restore_everything_newest_first(tmp_path):
    f = tmp_path / "video.ini"
    f.write_text("v1\n", encoding="utf-8")
    s1 = backup.start("Balanced preset: Assetto Corsa (Crystal Light)")
    s1.backup_file(f)
    f.write_text("v2\n", encoding="utf-8")
    s2 = backup.start("Tune step: Assetto Corsa (Crystal Light)")
    s2.backup_file(f)
    f.write_text("v3\n", encoding="utf-8")
    other = changed_file(tmp_path, "x.json", "UEVR profile: Some Game")
    backup.restore_everything()
    assert f.read_text() == "v1\n" and other.read_text() == "original\n"
    assert all(i.restored for i in backup.sessions())


def test_font_size_setting_is_kept():
    assert settings.load()["font_pt"] == 10
    settings.save(font_pt=14)
    assert settings.load()["font_pt"] == 14


def test_selftest_auto_tune_and_quarantine_checks():
    lines = []
    assert selftest._in_temp_data(selftest._autotune, lines.append)
    assert selftest._in_temp_data(selftest._quarantine, lines.append)
    assert len(lines) == 5 and all(l.startswith("✔") for l in lines)


@pytest.fixture
def qapp(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_window_has_every_page_and_keyboard_shortcuts(qapp, monkeypatch):
    from PySide6.QtGui import QShortcut
    from vrautoconfig import catalog, gui
    monkeypatch.setattr(gui.MainWindow, "poll_headset", lambda self: None)  # no live checks in the test
    win = gui.MainWindow(catalog.load())
    names = [win.tabs.tabText(i) for i in range(win.tabs.count())]
    assert names == ["Library", "Routing", "Presets", "Tune", "UEVR", "CPU setup", "Restore", "Settings", "PC scan",
                     "History"]
    keys = {s.key().toString() for s in win.findChildren(QShortcut)}
    assert {f"Ctrl+{i}" for i in range(10)} <= keys
    gui.apply_font(16)
    assert qapp.font().pointSize() == 16 and win.headset_label.font().pointSizeF() == pytest.approx(19.2)
    # Anti-cheat titles are held on the Tune page until you tick the box
    win.tune.sim.setCurrentText("Le Mans Ultimate")
    assert not win.tune.buttons["Start &new tune"].isEnabled()
    win.tune.safe.setChecked(True)
    assert win.tune.buttons["Start &new tune"].isEnabled()
    win.close()


def test_ac_presets_use_the_same_ac_folder_as_routing(tmp_path, monkeypatch):
    """Two AC copies (F: and D:, like the dev PC). With CM's file unreadable, presets pick CM's drive, not the first copy."""
    from vrautoconfig import acstack, presets, scanner, winapi
    d, f = tmp_path / "assettocorsa", r"Z:\Steam\steamapps\common\assettocorsa"  # CM sits on Z:, like F: here
    d.mkdir()
    sims = [scanner.Found("Assetto Corsa", str(d), "Steam", "sim", title_id="assetto-corsa"),
            scanner.Found("Assetto Corsa", str(f), "Steam", "sim", title_id="assetto-corsa")]
    monkeypatch.setattr(scanner, "load_last", lambda: scanner.ScanResult(sims, [], [], 0, [], []))
    monkeypatch.setattr(winapi, "fixed_drives", lambda: [])
    monkeypatch.setattr(acstack, "find_cm_exes", lambda roots, drives: [r"Z:\CM\Content Manager.exe"])
    monkeypatch.setattr(acstack, "cm_ac_root", lambda folder=None: "")
    monkeypatch.setattr(winapi, "file_version", lambda p: "")
    assert presets.game_folders()["assetto-corsa"] == f
    monkeypatch.setattr(acstack, "cm_ac_root", lambda folder=None: str(d))
    assert presets.game_folders()["assetto-corsa"] == str(d)
