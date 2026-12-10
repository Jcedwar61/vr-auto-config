from pathlib import Path

from vrautoconfig.discovery import parse_checklist, resource, scan_command

SAMPLE = """# VR Auto-Config discovery report

## Checklist from the plan

| Item | Status | What this run found |
| --- | --- | --- |
| RAM running speed (EXPO on?) | Answered | Running at 6000 MT/s, so EXPO looks on. |
| Is OpenComposite on system-wide right now | Answered | No. |

## System

| not | a | checklist row |
"""


def test_parse_checklist():
    items = parse_checklist(SAMPLE)
    assert [i.item for i in items] == ["RAM running speed (EXPO on?)", "Is OpenComposite on system-wide right now"]
    assert items[0].status == "Answered"
    assert items[0].detail.startswith("Running at 6000")


def test_script_is_bundled_and_read_only():
    script = resource("discovery.ps1")
    assert script.exists()
    text = script.read_text(encoding="utf-8")
    for banned in ("Set-ItemProperty", "Remove-Item", "New-ItemProperty", "Stop-Process", "Set-Service",
                   "powercfg /s", "powercfg /setactive", "reg add", "reg delete", "Move-Item", "Rename-Item"):
        assert banned.lower() not in text.lower(), banned
    cmd = scan_command(script)
    assert cmd[-1] == "-NoOpen" and "-File" in cmd
