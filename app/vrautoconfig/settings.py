r"""The app's own settings (text size, start with Windows, Quest IP), in %LOCALAPPDATA%\VRAutoConfig\settings.json."""
from __future__ import annotations

import json

from .paths import data_dir

DEFAULTS = {"font_pt": 10, "start_with_windows": True, "quest_ip": "", "uevr_hotkey": "Ctrl+Alt+U", "flat2vr_url": "",
            "wrc_steamvr_openxr": False, "gtav_story_only_ok": False, "theme": "system"}
FONT_SIZES = [9, 10, 11, 12, 14, 16, 18, 20]


def load() -> dict:
    try:
        return {**DEFAULTS, **json.loads((data_dir() / "settings.json").read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save(**changes) -> dict:
    d = {**load(), **changes}
    (data_dir() / "settings.json").write_text(json.dumps(d, indent=1), encoding="utf-8")
    return d
