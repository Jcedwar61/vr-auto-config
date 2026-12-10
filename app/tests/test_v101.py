"""1.0.1 fixes found by debugging the installed 1.0.0."""
import re

from vrautoconfig import headset, scanner

MANY_PIMAX = [f"Pimax device {i}" for i in range(14)]  # one headset shows up as many USB entries
VDXR = r"C:\Program Files\Virtual Desktop Streamer\OpenXR\virtualdesktop-openxr.json"


def _no_counts(st):
    assert not any(re.search(r"\d+\s+\w*\s*devices?", d, re.I) for d in st.details), st.details


def test_headset_details_have_no_device_count():
    both = headset.detect(usb=MANY_PIMAX, procs={"piservice", "virtualdesktop.streamer"}, runtime=VDXR)
    assert both.name == "Crystal Light and Quest 3"
    assert "Crystal Light connected" in both.details
    assert "Quest 3 connected (via Virtual Desktop)" in both.details
    _no_counts(both)

    quest = headset.detect(usb=[], procs={"virtualdesktop.streamer"}, runtime=VDXR)
    assert quest.name == "Quest 3"
    assert "Quest 3 connected (via Virtual Desktop)" in quest.details
    assert "Crystal Light connected" not in quest.details
    _no_counts(quest)

    cl = headset.detect(usb=MANY_PIMAX, procs={"piservice"}, runtime=r"C:\Pimax\PiOpenXR_64.json")
    assert cl.name == "Crystal Light" and "Crystal Light connected" in cl.details
    assert not any("Quest 3 connected" in d for d in cl.details)
    _no_counts(cl)


def test_scan_skips_epic_overlay_and_unreal_engine_installs(tmp_path):
    def exe(p):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"MZ")

    exe(tmp_path / "Epic Games" / "Launcher" / "Portal" / "Extras" / "Overlay" / "EOSOverlayRenderer-Win64-Shipping.exe")
    exe(tmp_path / "Epic Games" / "Epic Online Services" / "managedArtifacts" / "abc" / "EOSOverlayRenderer-Win64-Shipping.exe")
    eng = tmp_path / "UE" / "UE_5.8" / "Engine"
    exe(eng / "Binaries" / "Win64" / "UnrealGame-Win64-Shipping.exe")
    exe(eng / "Binaries" / "Win64" / "SomeTool-Win64-Shipping.exe")
    (eng / "Build").mkdir(parents=True)
    (eng / "Build" / "Build.version").write_text("{}")
    exe(tmp_path / "Games" / "Real Game" / "RealGame" / "Binaries" / "Win64" / "RealGame-Win64-Shipping.exe")
    found = scanner.walk_drives([str(tmp_path)], set())
    assert [g.name for g in found] == ["Real Game"]


# ---------- 1.0.2 ----------

def _qt(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_fill_drops_old_row_buttons(monkeypatch):
    """Routing's check list kept the last sim's 'Place it' button on rows of the next sim."""
    _qt(monkeypatch)
    from PySide6.QtWidgets import QPushButton
    from vrautoconfig import gui
    t = gui.table(["Check", "Result", "Details", ""], 2)
    gui.fill(t, [["DLL", "✖", "Valve's DLL", ""]])
    t.setCellWidget(0, 3, QPushButton("Place it"))
    gui.fill(t, [["Headset", "✔", "Crystal Light", ""], ["Anti-cheat", "ℹ", "No files are changed", ""]])
    assert t.cellWidget(0, 3) is None and t.cellWidget(1, 3) is None


def test_vcache_service_stopped_is_not_called_missing_driver(monkeypatch):
    from vrautoconfig import cpucheck, winapi
    monkeypatch.setattr(winapi, "ps_json", lambda cmd, t=30: [{"FriendlyName": "AMD 3D V-Cache Performance Optimizer"}]
                        if "V-Cache" in cmd else [])
    monkeypatch.setattr(winapi, "run", lambda cmd, *a, **k: "STATE : 1 STOPPED" if "amd3dvcacheSvc" in cmd else "")
    c = next(c for c in cpucheck.run_checks() if c.name == "AMD V-Cache driver")
    assert c.ok is False and "installed" in c.detail and "isn't running" in c.detail
