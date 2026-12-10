"""v1.1.0 GUI wiring: offscreen checks only. Nothing is applied, launched or injected."""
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
    w = gui.MainWindow(catalog.load())
    yield w
    w.close()


def test_new_settings_defaults():
    from vrautoconfig import settings
    cfg = settings.load()
    assert cfg["uevr_hotkey"] == "Ctrl+Alt+U" and cfg["flat2vr_url"] == ""
    assert cfg["wrc_steamvr_openxr"] is False and cfg["gtav_story_only_ok"] is False


def test_gtav_section_off_until_opt_in(win):
    u = win.uevr
    assert not u.gtav_ok.isChecked()
    assert all(not b.isEnabled() for b in u.gtav_buttons)
    install = next(b for b in u.gtav_buttons if b.text().startswith("I&nstall"))
    assert not install.isEnabled()


def test_settings_page_saves_wrc_and_validates_hotkey(win):
    from vrautoconfig import settings
    sp = win.settings_page
    sp.wrc.setChecked(True)
    assert settings.load()["wrc_steamvr_openxr"] is True
    sp.hotkey.setText("Ctrl+Nope")
    sp.set_hotkey()
    assert sp.hotkey_err.text().startswith("✖") and settings.load()["uevr_hotkey"] == "Ctrl+Alt+U"
    sp.hotkey.setText("Ctrl+Alt+J")
    sp.set_hotkey()  # no hotkey installed in tests, so nothing is registered
    assert settings.load()["uevr_hotkey"] == "Ctrl+Alt+J"


def test_library_has_launch_and_columns(win):
    from vrautoconfig import scanner
    t = win.titles[0]
    r = scanner.ScanResult([scanner.Found(t.name, "C:/nowhere", "Steam", "sim", title_id=t.id)], [], [], 0, [], [])
    calls = []
    win.library.launch = calls.append
    win.library.show_result(r, "Test")
    s = win.library.sims
    heads = [s.horizontalHeaderItem(i).text() for i in range(s.columnCount())]
    assert heads[1:4] == ["Runtime", "Preset", "VR mod"]
    assert s.item(0, 3).text() == "-"
    s.cellWidget(0, 7).click()
    assert calls == [t]


def test_routing_shows_info_rows_and_ac_advice(win):
    assert "CSP" in win.routing.ac.toMarkdown()
