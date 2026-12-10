"""Implicit OpenXR API layers (OpenKneeboard, ReShade, OpenXR-MotionCompensation, ...).

Read-only: the app lists and warns, it never turns a layer on or off. Same keys as
discovery.ps1. A value of 0 means enabled; a layer whose disable_environment variable
is set is off too. GUI: call implicit_layers(), or warnings(title) for preflight lines.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from . import winapi

KEY = r"SOFTWARE\Khronos\OpenXR\1\ApiLayers\Implicit"
ROOTS = ("HKLM\\" + KEY, "HKCU\\" + KEY, "HKLM\\SOFTWARE\\WOW6432Node\\" + KEY[len("SOFTWARE\\"):])
CRASHY = {"ea-wrc": ("reshade", "motioncompensation"), "beamng": ("reshade", "motioncompensation")}


@dataclass
class Layer:
    name: str
    manifest: str
    enabled: bool
    wow64: bool  # 32-bit only: 64-bit sims never load it


def implicit_layers(values=None, environ=None) -> list[Layer]:
    """`values` (root -> {manifest: dword}) and `environ` are for tests."""
    environ = os.environ if environ is None else environ
    out = []
    for root in ROOTS:
        vals = winapi.reg_values(root) if values is None else values.get(root, {})
        for path, val in vals.items():
            name, disable = Path(path).stem, ""
            try:
                j = json.loads(Path(path).read_text(encoding="utf-8", errors="replace"))["api_layer"]
                name, disable = j.get("name") or name, j.get("disable_environment") or ""
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass
            on = val == 0 and not (disable and environ.get(disable))
            out.append(Layer(name, path, on, "WOW6432Node" in root))
    return out


def warnings(title, layers: list[Layer] | None = None) -> list[str]:
    """Warning lines for this title: known crashes, and any layer in an anti-cheat game."""
    live = [l for l in (implicit_layers() if layers is None else layers) if l.enabled and not l.wow64]
    out = []
    bad = CRASHY.get(title.id, ())
    for l in live:
        if any(b in (l.name + " " + l.manifest).lower().replace("-", "").replace("_", "") for b in bad):
            out.append(f"{l.name} is known to crash {title.name}. Turn it off in its own app before you drive.")
    if title.anti_cheat != "none" and live:
        out.append(f"{title.name} has anti-cheat and these OpenXR layers load into it: "
                   f"{', '.join(l.name for l in live)}. Turn off any you don't need for it.")
    return out
