"""v1.2.0 GUI wiring: offscreen checks only. Nothing is applied, launched, restored or deleted for real."""
import zipfile

import pytest


@pytest.fixture
def qapp(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(qapp, monkeypatch):
    from vrautoconfig import catalog, gui, gtav
    monkeypatch.setattr(gui.MainWindow, "poll_headset", lambda self: None)
    monkeypatch.setattr(gtav, "find", lambda games=None: [])
    # run jobs at once, on this thread
    monkeypatch.setattr(gui, "start_job", lambda owner, fn, *a, on_done, on_progress=None: on_done(fn(*a, None)))
    w = gui.MainWindow(catalog.load())
    yield w
    w.close()


def _rec(sim, tid, held=0.9, date="2026-12-01 20:00"):
    return {"date": date, "sim": sim, "title_id": tid, "headset": "Quest 3", "preset": "Balanced", "held": held,
            "minutes": 30.0, "placement": ""}


def test_session_end_records_history_and_drift_notice(win, monkeypatch):
    from vrautoconfig import gui, history, presets, session
    t = win.titles[0]
    seen = []
    win.notice.connect(seen.append)
    monkeypatch.setattr(session, "after_record", lambda *a, **k: ("line", _rec(t.name, t.id)))
    monkeypatch.setattr(presets, "drift", lambda *a, **k: 3)
    monkeypatch.setattr(presets, "game_folders", lambda: {})
    win.session_ended(t, 0.0)
    assert history.load()[0]["title_id"] == t.id
    assert "line" in seen and f"{t.name}: 3 settings were put back. Click to re-apply." in seen
    assert win.drift_title is t
    win.open_drift()
    assert win.tabs.currentWidget() is win.presets and win.presets.current() is t
    win.notice.emit("something else")
    assert win.drift_title is None


def test_no_drift_no_notice(win, monkeypatch):
    from vrautoconfig import presets, session
    t = win.titles[0]
    seen = []
    win.notice.connect(seen.append)
    monkeypatch.setattr(session, "after_record", lambda *a, **k: ("", _rec(t.name, t.id)))
    monkeypatch.setattr(presets, "drift", lambda *a, **k: 0)
    win.session_ended(t, 0.0)
    assert seen == [] and win.drift_title is None


def test_history_tab_filter_and_summary(win):
    from vrautoconfig import history
    a, b = win.titles[0], win.titles[1]
    history.append(_rec(a.name, a.id, None))
    history.append(_rec(b.name, b.id, 0.5))
    win.tabs.setCurrentWidget(win.history)  # refreshes
    h = win.history
    assert h.t.rowCount() == 2 and h.sums.rowCount() == 2
    assert h.t.item(0, 1).text() == b.name and h.t.item(0, 4).text() == "50%" and h.t.item(1, 4).text() == "-"
    h.sim.setCurrentText(a.name)
    assert h.t.rowCount() == 1 and h.t.item(0, 1).text() == a.name


def test_tray_recent_menu(win):
    from PySide6.QtWidgets import QMenu
    from vrautoconfig import history
    m = QMenu()
    win.fill_recent(m)
    assert [x.text() for x in m.actions()] == ["No sims played yet"]
    win.recent_run = [win.titles[2].id]
    win.fill_recent(m)
    assert [x.text() for x in m.actions()] == [win.titles[2].name]
    history.append(_rec(win.titles[1].name, win.titles[1].id))
    win.fill_recent(m)
    acts = m.actions()
    assert [x.text() for x in acts] == [win.titles[1].name]
    assert [x.text() for x in acts[0].menu().actions()] == ["Get ready", "Launch"]
    calls = []
    win.get_ready = calls.append
    acts[0].menu().actions()[0].trigger()
    assert calls == [win.titles[1]]


def test_presets_folder_buttons(win, monkeypatch, tmp_path):
    from vrautoconfig import backup, presets
    p = win.presets
    monkeypatch.setattr(presets, "settings_folder", lambda *a: None)  # this PC's real games don't count here
    p.list.selectRow(0)
    assert not p.folder_btn.isEnabled() and not p.backups_btn.isEnabled()
    monkeypatch.setattr(presets, "settings_folder", lambda *a: tmp_path)
    monkeypatch.setattr(backup, "newest_folder_for", lambda name: tmp_path)
    p.show_preview()
    assert p.folder_btn.isEnabled() and p.backups_btn.isEnabled() and p.folder == tmp_path


def test_restore_size_and_clean_up(win, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from vrautoconfig import backup
    r = win.restore
    assert r.size_lab.text().startswith("Backups use ") and r.size_lab.text().endswith(" MB.")
    r.clean_up()
    assert r.log.toPlainText().startswith("Nothing to clean up")
    info = backup.SessionInfo("20250101-000000-x", "Old", "2025-01-01 00:00:00", 1, True)
    monkeypatch.setattr(backup, "cleanup_candidates", lambda days=90: [(info, 2**20)])
    asked, deleted = [], []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: asked.append(a[2]) or QMessageBox.StandardButton.No)
    monkeypatch.setattr(backup, "delete_sessions", lambda infos, days=90: deleted.append(infos) or ["Deleted Old."])
    r.clean_up()
    assert "1.0 MB" in asked[0] and deleted == []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
    r.clean_up()
    assert deleted == [[info]] and r.log.toPlainText() == "Deleted Old."


def test_settings_export_and_import(win, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    from vrautoconfig import settings
    sp = win.settings_page
    settings.save(quest_ip="1.2.3.4")
    z = tmp_path / "s.zip"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(z), ""))
    sp.export()
    assert z.is_file() and "settings.json" in sp.out.toPlainText()
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: warned.append(a[2]))
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("../evil.txt", "x")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(bad), ""))
    sp.import_zip()
    assert warned and warned[0].startswith("This zip can't be imported")
    settings.save(quest_ip="")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(z), ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
    sp.import_zip()
    assert settings.load()["quest_ip"] == "1.2.3.4"


def test_theme_combo_and_follow_windows(win, qapp, monkeypatch):
    from vrautoconfig import gui, settings, theme
    monkeypatch.setattr(theme, "windows_dark", lambda: False)
    sp = win.settings_page
    sp.theme.setCurrentIndex(2)  # Dark
    assert settings.load()["theme"] == "dark" and qapp._dark is True
    assert gui.status_colour("✔ OK").name() == theme.STATUS[True]["ok"]
    sp.theme.setCurrentIndex(0)  # Follow Windows (light here)
    assert qapp._dark is False and gui.status_colour("✖").name() == theme.STATUS[False]["bad"]
    monkeypatch.setattr(theme, "windows_dark", lambda: True)
    win.follow_windows()
    assert qapp._dark is True
    sp.theme.setCurrentIndex(1)  # Light: Windows is ignored
    win.follow_windows()
    assert qapp._dark is False
