"""Where things live: bundled resources, and the app's data folder."""
from __future__ import annotations

import os
import sys
from pathlib import Path

PKG = Path(__file__).parent


def resource_dir(name: str) -> Path:
    # PyInstaller puts bundled files under sys._MEIPASS; from source they sit in the package.
    base = getattr(sys, "_MEIPASS", None)
    if base:
        for p in (Path(base) / "vrautoconfig" / name, Path(base) / name):
            if p.exists():
                return p
    return PKG / name


def data_dir() -> Path:
    """%LOCALAPPDATA%\\VRAutoConfig, or VRAC_DATA_DIR when set (tests)."""
    override = os.environ.get("VRAC_DATA_DIR")
    base = Path(override) if override else Path(os.environ.get("LOCALAPPDATA", Path.home())) / "VRAutoConfig"
    base.mkdir(parents=True, exist_ok=True)
    return base
