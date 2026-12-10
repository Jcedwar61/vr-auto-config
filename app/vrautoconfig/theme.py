"""Light or dark: follow Windows (the default), or the choice in settings ("theme": system, light or dark)."""
from __future__ import annotations

from . import settings, winapi

PERSONALIZE = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
MODES = ("system", "light", "dark")

# Same keys as gui.status_colour: readable on each background.
STATUS = {True: {"ok": "#5cc97b", "warn": "#e8b54a", "bad": "#ff7a6e"},
          False: {"ok": "#1e7b34", "warn": "#9a6200", "bad": "#c4281c"}}


def windows_dark() -> bool:
    try:
        return winapi.reg_get(PERSONALIZE, "AppsUseLightTheme") == 0
    except Exception:
        return False


def mode() -> str:
    m = settings.load().get("theme", "system")
    return m if m in MODES else "system"


def want_dark() -> bool:
    m = mode()
    return windows_dark() if m == "system" else m == "dark"


def status_colours(dark: bool) -> dict[str, str]:
    return dict(STATUS[bool(dark)])


def apply(app, dark: bool) -> dict[str, str]:
    """Fusion style with a dark palette, or Fusion's standard light one. Returns the status colours to use."""
    from PySide6.QtGui import QColor, QPalette
    app.setStyle("Fusion")
    if not dark:
        app.setPalette(app.style().standardPalette())
        return status_colours(False)
    p = QPalette()
    R, c = QPalette.ColorRole, QColor
    for role, col in ((R.Window, "#202124"), (R.WindowText, "#e8eaed"), (R.Base, "#17181a"),
                      (R.AlternateBase, "#26282b"), (R.ToolTipBase, "#2b2d31"), (R.ToolTipText, "#e8eaed"),
                      (R.Text, "#e8eaed"), (R.PlaceholderText, "#9aa0a6"), (R.Button, "#2b2d31"),
                      (R.ButtonText, "#e8eaed"), (R.BrightText, "#ff7a6e"), (R.Link, "#8ab4f8"),
                      (R.LinkVisited, "#c58af9"), (R.Highlight, "#3d6fb4"), (R.HighlightedText, "#ffffff")):
        p.setColor(role, c(col))
    for role in (R.WindowText, R.Text, R.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, c("#80868b"))
    app.setPalette(p)
    return status_colours(True)
