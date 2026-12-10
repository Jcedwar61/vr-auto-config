"""Milestone 0: runs the read-only discovery scan and reads its report.

The scan itself is resources/discovery.ps1. It only reads the PC and writes
its report under %LOCALAPPDATA%\\VRAutoConfig\\discovery\\.
"""
from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from .paths import resource_dir


def resource(name: str) -> Path:
    return resource_dir("resources") / name


@dataclass
class ChecklistItem:
    item: str
    status: str
    detail: str


def parse_checklist(report_text: str) -> list[ChecklistItem]:
    """Read the '## Checklist from the plan' table out of report.md."""
    items: list[ChecklistItem] = []
    in_section = False
    for line in report_text.splitlines():
        if line.startswith("## "):
            if in_section:
                break
            in_section = line.strip() == "## Checklist from the plan"
            continue
        if not in_section or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[0] == "Item" or set(cells[0]) <= {"-", " "}:
            continue
        items.append(ChecklistItem(cells[0], cells[1], " | ".join(cells[2:])))
    return items


def scan_command(script: Path) -> list[str]:
    return [
        "powershell.exe", "-NoProfile", "-NonInteractive",
        "-ExecutionPolicy", "Bypass",  # applies to this one run only
        "-File", str(script), "-NoOpen",
    ]


def run_scan(on_line, script: Path | None = None) -> Path | None:
    """Run the scan, calling on_line(text) for each output line. Returns report.md's path."""
    script = script or resource("discovery.ps1")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console window flashing up
    proc = subprocess.Popen(
        scan_command(script), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL, creationflags=flags,
    )
    report: Path | None = None
    assert proc.stdout is not None
    for raw in proc.stdout:
        line = raw.decode("utf-8", errors="replace").rstrip()
        if line.startswith("REPORT: "):
            report = Path(line[len("REPORT: "):].strip())
        on_line(line)
    proc.wait()
    if proc.returncode != 0:
        on_line(f"The scan exited with code {proc.returncode}.")
    return report if report and report.exists() else None


def reports_root() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "VRAutoConfig" / "discovery"
