"""The app window and tray icon."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QInputDialog, QLineEdit, QFileDialog, QGroupBox, QSplitter, QApplication, QHBoxLayout, QHeaderView, QLabel, QMainWindow, QMenu, QMessageBox, QPlainTextEdit,
    QPushButton, QStyle, QSystemTrayIcon, QTableWidget, QTableWidgetItem, QTabWidget, QTextBrowser,
    QVBoxLayout, QWidget,
)

from . import (__version__, acstack, backup, catalog, cpucheck, cpuwatch, framelogs, gtav, headset, history, hotkey,
               nvidia, opencomposite, presets, quest, recheck, routing, runtimes, scanner, session, settings, startup,
               theme, tools, transfer, tune, uevr, winapi)
from .paths import resource_dir
from .discovery import parse_checklist, reports_root, run_scan

APP_NAME = "VR Auto-Config"

# Status words come first so the meaning never depends on colour alone.
STATUS_MARK = {"Answered": "✔ Answered", "Partly": "◐ Partly", "Needs a live test": "▶ Needs a live test",
               "Unclear": "? Unclear", "Not covered": "– Not covered", "Needs research": "… Needs research"}


# ---------- running slow work off the UI thread ----------

class _Signals(QObject):
    progress = Signal(str)
    done = Signal(object)


def start_job(owner, fn, *args, on_done, on_progress=None) -> None:
    sig = _Signals()
    jobs = owner.__dict__.setdefault("_jobs", set())  # keeps the signals alive until the job is done
    jobs.add(sig)
    sig.done.connect(on_done)
    # let go a little later, from the UI thread, so the worker has finished with it (the headset check runs
    # every 10 seconds, and keeping every job forever made the app grow all day)
    sig.done.connect(lambda _: QTimer.singleShot(2000, lambda: jobs.discard(sig)))
    if on_progress:
        sig.progress.connect(on_progress)

    def run() -> None:
        try:
            result = fn(*args, sig.progress.emit)
        except BaseException as e:  # shown to the user, never a crash
            result = e
        sig.done.emit(result)

    QThreadPool.globalInstance().start(run)


MARGIN, GAP = 10, 8   # the same spacing on every tab
MAX_COL = 360         # no column but the wide one grows past this; the full text is in its tooltip


_STATUS: dict[str, str] = {}  # the status colours for the theme in use (set by use_theme)


def dark_mode() -> bool:
    return theme.want_dark()


def use_theme() -> None:
    """Light or dark, from the Settings choice (or Windows). Lists pick up the new colours when they next refresh."""
    global _STATUS
    app = QApplication.instance()
    app._dark = dark_mode()
    _STATUS = theme.apply(app, app._dark)


def status_colour(text: str) -> QColor | None:
    """OK green, needs-a-look amber, problem red: the same in every list. The words still say it, too."""
    t = text.lstrip()
    kind = ("ok" if t.startswith(("✔", "✎", "＋")) else "bad" if t.startswith("✖") else
            "warn" if t.startswith(("◐", "▶", "?", "…", "✋")) else "")
    if not kind:
        return None
    return QColor((_STATUS or theme.status_colours(dark_mode()))[kind])


def mb(n: int) -> str:
    return f"{n / 2**20:.1f} MB"


def table(headers: list[str], stretch: int) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    h = t.horizontalHeader()
    h.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)  # you can drag a column wider
    h.setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
    h.setMinimumSectionSize(48)
    t.setProperty("stretch", stretch)
    t.setWordWrap(False)  # one line per row; long text is shortened in the middle and shown whole in a tooltip
    t.setTextElideMode(Qt.TextElideMode.ElideMiddle)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    t.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
    return t


def fit(t: QTableWidget) -> None:
    """Size each column to its text (buttons included), capped so one long path can't squash the rest."""
    stretch = t.property("stretch")
    for c in range(t.columnCount()):
        if c == stretch:
            continue
        t.resizeColumnToContents(c)
        w = t.columnWidth(c)
        for r in range(t.rowCount()):
            b = t.cellWidget(r, c)
            if b:
                w = max(w, b.sizeHint().width() + 12)
        t.setColumnWidth(c, min(w, MAX_COL))


def fill(t: QTableWidget, rows: list[list[str]]) -> None:
    t.setRowCount(0)  # drops the old rows' buttons too, so a button never stays on a row it doesn't belong to
    t.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            text = str(val)
            item = QTableWidgetItem(text)
            if len(text) > 30:
                item.setToolTip(text)
            colour = status_colour(text)
            if colour:
                item.setForeground(colour)
            t.setItem(r, c, item)
    fit(t)


def cell_button(t: QTableWidget, r: int, c: int, text: str, fn, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    b.clicked.connect(fn)
    if tip:
        b.setToolTip(tip)
    t.setCellWidget(r, c, b)
    return b


def button(text: str, fn, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setMinimumSize(96, 30)  # every button the same height, and none too small to hit
    b.clicked.connect(fn)
    if tip:
        b.setToolTip(tip)
    return b


def button_row(look: list[QWidget], change: list[QWidget], middle: QWidget | None = None) -> QHBoxLayout:
    """Look-only buttons on the left; buttons that change something on the right, after a divider."""
    row = QHBoxLayout()
    row.setSpacing(GAP)
    for w in look:
        row.addWidget(w)
    if middle is not None:
        row.addWidget(middle, 1)
    else:
        row.addStretch(1)
    if change:
        line = QFrame()
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        row.addWidget(line)
        for w in change:
            row.addWidget(w)
    return row


def page_layout(w: QWidget) -> QVBoxLayout:
    lay = QVBoxLayout(w)
    lay.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN)
    lay.setSpacing(GAP)
    return lay


def heading(text: str) -> QLabel:
    l = QLabel(text)
    f = l.font()
    f.setBold(True)
    l.setFont(f)
    return l


def titled(text: str, w: QWidget) -> QWidget:
    """A list with a bold heading above it (used inside splitters)."""
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(4)
    lay.addWidget(heading(text))
    lay.addWidget(w, 1)
    return box


class _Enter(QObject):
    def __init__(self, parent, fn):
        super().__init__(parent)
        self.fn = fn

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.KeyPress and ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.fn()
            return True
        return False


def on_enter(t: QTableWidget, fn) -> None:
    """Enter on a list row does the row's main action, so the app works without a mouse."""
    t.installEventFilter(_Enter(t, fn))


def apply_font(pt: int) -> None:
    app = QApplication.instance()
    f = app.font()
    f.setPointSize(int(pt))
    app.setFont(f)
    for w in app.allWidgets():  # widgets with their own font (the headset line) keep their size ratio
        if w.property("big"):
            g = w.font()
            g.setPointSizeF(pt * 1.2)
            w.setFont(g)


def label(text: str) -> QLabel:
    l = QLabel(text)
    l.setWordWrap(True)
    l.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return l


def exe_paths(t, paths: list[str]) -> list[str]:
    """The title's game .exes that exist in its install folders (for the re-check after updates)."""
    return [str(Path(p) / n) for p in paths for n in t.exe_names if (Path(p) / n).is_file()]


# ---------- pages ----------

class LibraryPage(QWidget):
    def __init__(self, titles):
        super().__init__()
        self.titles = titles
        self.btn = button("&Scan all drives", self.start, "Looks through Steam, Epic, GOG and every fixed drive. "
                          "It only reads folder and file names; nothing is changed.")
        self.full_btn = button("Full &rescan", lambda: self.start(full=True), "Rescans every folder, not just the "
                               "ones that changed since the last scan. Slower; nothing is changed.")
        self.status = label("Finds every installed game and sorts it into sims, native VR games and UEVR candidates. "
                            "It reads folder and file names only.")
        top = button_row([self.btn, self.full_btn], [], self.status)
        self.headset = "No headset"
        self.launch = None  # set by the main window: the Routing tab's launch (checks first)
        self.last: scanner.ScanResult | None = None
        self.tabs = QTabWidget()
        self.sims = table(["Sim", "Runtime", "Preset", "VR mod", "Found through", "Anti-cheat files", "Folder", ""], 6)
        self.vr = table(["Game", "VR", "Why", "Folder"], 3)
        self.ue = table(["Game", "Rating", "Unreal", "Why", "Folder"], 4)
        self.tabs.addTab(self.sims, "Sims")
        self.tabs.addTab(self.vr, "Native VR games")
        self.tabs.addTab(self.ue, "UEVR candidates")
        lay = page_layout(self)
        lay.addLayout(top)
        lay.addWidget(self.tabs, 1)
        self.load_last()

    def load_last(self) -> None:
        import json
        from .paths import data_dir
        p = data_dir() / "last-scan.json"
        if p.exists():
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                self.show_result(scanner.ScanResult(
                    [scanner.Found(**x) for x in d.get("sims", [])], [scanner.Found(**x) for x in d.get("native_vr", [])],
                    [scanner.Found(**x) for x in d.get("uevr", [])], d.get("other_count", 0),
                    d.get("missing_sims", []), d.get("notes", [])), "Last scan")
            except (ValueError, TypeError):
                pass

    def set_headset(self, name: str) -> None:
        if name != self.headset:
            self.headset = name
            if self.last:
                self.show_result(self.last, "Last scan")

    def start(self, full: bool = False) -> None:
        self.btn.setEnabled(False)
        self.full_btn.setEnabled(False)
        start_job(self, lambda p: scanner.scan(self.titles, p, full=full), on_done=self.done,
                  on_progress=lambda s: self.status.setText(s + "…"))

    def done(self, res) -> None:
        self.btn.setEnabled(True)
        self.full_btn.setEnabled(True)
        if isinstance(res, Exception):
            self.status.setText(f"The scan failed: {res}")
            return
        self.show_result(res, "Scan finished")

    def show_result(self, r: scanner.ScanResult, head: str) -> None:
        self.last = r
        vr_word = {"vr-only": "VR only", "yes": "VR supported", "possible": "Possible VR"}
        by_id = {t.id: t for t in self.titles}
        rows = []
        for f in r.sims:
            t = by_id.get(f.title_id)
            mod = "UEVR profile" if f.exe and uevr.installed_info(Path(f.exe).stem) else "-"
            rows.append([f.name, routing.route_word(t, self.headset) if t else "?",
                         session.preset_word(t, self.headset) if t else "?", mod, f.source,
                         ", ".join(f.anti_cheat) or "none", f.path, ""])
        fill(self.sims, rows)
        for i, f in enumerate(r.sims):
            t = by_id.get(f.title_id)
            if t:
                cell_button(self.sims, i, 7, "Launch", lambda _=False, t=t: self.launch and self.launch(t),
                            "Runs the Routing checks first, then starts the sim (same as the Routing tab).")
        fit(self.sims)
        fill(self.vr, [[f.name, vr_word.get(f.vr, f.vr), f.reason, f.path] for f in r.native_vr])
        fill(self.ue, [[f.name, f.rating, f.engine or "?", f.reason, f.path] for f in r.uevr])
        self.tabs.setTabText(0, f"Sims ({len(r.sims)})")
        self.tabs.setTabText(1, f"Native VR games ({len(r.native_vr)})")
        self.tabs.setTabText(2, f"UEVR candidates ({len(r.uevr)})")
        msg = f"{head}: {len({f.title_id for f in r.sims})} of {len(self.titles)} sims, {len(r.native_vr)} native VR games, " \
              f"{len(r.uevr)} Unreal games, {r.other_count} other games."
        if r.missing_sims:
            msg += " Not found: " + ", ".join(r.missing_sims) + "."
        if r.notes:
            msg += f" {len(r.notes)} games' Steam VR flags will be read next scan."
        self.status.setText(msg)


class RoutingPage(QWidget):
    """Send each sim to the right runtime for the headset that's on, and launch it."""
    notice = Signal(str)

    def __init__(self, titles):
        super().__init__()
        self.titles = list(titles)
        self.headset = "No headset"
        self.stack: acstack.AcStack | None = None

        self.oc_label = label("")
        oc_btn = button("Choose &OpenComposite…", self.choose_oc,
                        "Pick the folder with the OpenComposite build. It's copied into the app's own folder; "
                        "no game is changed until you press Place it on one.")
        oc_row = button_row([], [oc_btn], self.oc_label)

        self.list = table(["Sim", "Route for this headset", "Ready to launch", ""], 1)
        self.list.itemSelectionChanged.connect(self.show_steps)
        on_enter(self.list, self.launch_current)
        self.steps = table(["Check", "Result", "Details", ""], 2)
        self.ac = QTextBrowser()
        ac_box = QGroupBox("Assetto Corsa: Content Manager, CSP and Pure")
        QVBoxLayout(ac_box).addWidget(self.ac)

        check_btn = button("&Check again", self.refresh, "Reads the runtimes and DLLs again. Changes nothing.")
        top = button_row([check_btn], [], label("Each sim goes to the right runtime for the headset that's on. "
                                                "These checks also run right before every launch."))

        split = QSplitter(Qt.Orientation.Vertical)
        split.setChildrenCollapsible(False)
        split.addWidget(titled("Sims", self.list))
        split.addWidget(titled("Checks for the selected sim", self.steps))
        split.addWidget(ac_box)
        split.setSizes([300, 180, 170])
        lay = page_layout(self)
        lay.addLayout(top)
        lay.addLayout(oc_row)
        lay.addWidget(split, 1)
        self.paths: dict[str, list[str]] = {}
        self.refresh()

    def set_headset(self, name: str) -> None:
        if name != self.headset:
            self.headset = name
            self.refresh()

    def sim_paths(self) -> dict[str, list[str]]:
        last = scanner.load_last()
        paths: dict[str, list[str]] = {}
        for f in (last.sims if last else []):
            paths.setdefault(f.title_id, []).append(f.path)
        return paths

    def refresh(self) -> None:
        self.paths = self.sim_paths()
        pin = opencomposite.pinned()
        self.oc_label.setText(f"OpenComposite build: {(opencomposite.pinned_dir() / 'source.txt').read_text(encoding='utf-8').splitlines()[0]}"
                              if pin else "OpenComposite build: none chosen yet. Choose the folder holding the 64-bit OpenXR build.")
        drives = winapi.fixed_drives()
        roots = self.paths.get("assetto-corsa", [])
        self.stack = acstack.detect(roots, acstack.find_cm_exes(roots, drives))
        if self.stack.ac_root:
            self.paths["assetto-corsa"] = [self.stack.ac_root]  # only the copy CM uses
        self.show_stack()
        rows = []
        for t in self.titles:
            if t.id not in self.paths:
                rows.append([t.name, "not found (run the Library scan first)", "", ""])
                continue
            steps = routing.preflight(t, self.paths[t.id], self.headset, auto_fix_dll=False)
            rows.append([t.name, routing.route_word(t, self.headset), "✔ Yes" if routing.ready(steps) else "✖ Not yet", ""])
        fill(self.list, rows)
        for r, t in enumerate(self.titles):
            if t.id in self.paths:
                cell_button(self.list, r, 3, "Launch", lambda _=False, t=t: self.launch(t),
                            "Runs the checks, puts back an OpenComposite DLL a game update removed (backed up), then starts the sim.")
        fit(self.list)
        self.show_steps()

    def current(self):
        r = self.list.currentRow()
        return self.titles[r] if 0 <= r < len(self.titles) else None

    def launch_current(self) -> None:
        t = self.current()
        if t and t.id in self.paths:
            self.launch(t)

    def show_steps(self) -> None:
        t = self.current()
        if not t or t.id not in self.paths:
            fill(self.steps, [])
            return
        steps = routing.preflight(t, self.paths[t.id], self.headset, auto_fix_dll=False)
        word = {True: "✔ OK", False: "✖ Needs a fix", None: "ℹ Info"}
        fill(self.steps, [[s.name, word[s.ok], s.detail, ""] for s in steps])
        for r, s in enumerate(steps):
            if s.fix:
                cell_button(self.steps, r, 3, s.fix_label + "…", lambda _=False, s=s: self.fix(s),
                            "Asks first, and backs up before changing anything.")
        fit(self.steps)

    def fix(self, s: routing.Step) -> None:
        if QMessageBox.question(self, "Fix", f"{s.fix_label}?\n\n{s.detail}\n\nThis is backed up first.") \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            QMessageBox.information(self, "Fix", s.fix())
        except Exception as e:
            QMessageBox.warning(self, "Fix", f"That didn't work: {e}")
        self.refresh()

    def launch(self, t) -> None:
        steps = routing.preflight(t, self.paths.get(t.id, []), self.headset)  # re-places a DLL an update removed
        if not routing.ready(steps):
            bad = "\n".join(f"• {s.name}: {s.detail}" for s in steps if s.ok is False)
            QMessageBox.warning(self, "Launch held", f"{t.name} isn't ready:\n\n{bad}\n\nFix these in the Routing tab.")
            self.refresh()
            return
        if self.headset == "Quest 3":
            mins, ok = QInputDialog.getInt(self, "Race length", f"How long is the race in {t.name}, in minutes?\n"
                                           "(Cancel to skip.)", 60, 1, 1440)
            reminder = quest.charger_reminder(mins if ok else None)
            if reminder:
                QMessageBox.information(self, "Quest 3 battery", reminder)
        try:
            wrc = routing.wrc_before_launch(t)  # does nothing unless the EA WRC setting is on
        except Exception as e:
            wrc = f"Couldn't switch the runtime to SteamVR: {e}"
        cm = self.stack.cm_exes if self.stack else []
        msg = routing.launch(t, self.paths.get(t.id, []), cm) + (f"\n\n{wrc}" if wrc else "")
        self.notice.emit(f"{self.headset} · {t.name} · {routing.route_word(t, self.headset)} · "
                         f"{session.preset_word(t, self.headset)}")
        self.launched = getattr(self, "launched", set()) | {t.id}
        QMessageBox.information(self, "Launch", msg)

    def choose_oc(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Folder with the OpenComposite build (OpenXR, 64-bit)",
                                                  str(Path.home() / "Desktop"))
        if not folder:
            return
        try:
            QMessageBox.information(self, "OpenComposite", opencomposite.pin_from(Path(folder)))
        except Exception as e:
            QMessageBox.warning(self, "OpenComposite", str(e))
        self.refresh()

    def show_stack(self) -> None:
        st = self.stack
        if not st:
            return
        lines = [f"**AC folder:** {st.ac_root or 'not found'}" + (f" ({st.ac_root_reason})" if st.ac_root_reason else ""),
                 f"**Content Manager:** {', '.join(st.cm_exes) or 'not found'}" + (f", version {st.cm_version}" if st.cm_version else ""),
                 f"**CSP:** {st.csp_version or 'unknown'}" + (" (preview)" if st.csp_preview else ""),
                 f"**Pure:** {st.pure_version or 'not found'}" + ("" if st.pure_selected is None else
                                                                   (", selected as Weather FX" if st.pure_selected else ", not the selected Weather FX")),
                 f"**PP filter:** {st.pp_filter or 'unknown'} ({len(st.pp_filters)} installed)",
                 f"**Settings folder:** {st.docs_cfg}"]
        try:  # recommendations only; nothing is written
            lines.append(f"**CSP advice:** {acstack.recommend_csp(st)['text']}")
            top = acstack.rank_pp_filters(st)[:5]
            if top:
                lines.append("**PP filters, best first:** " + "; ".join(
                    f"{'✖ risky: ' if f['risky'] else ''}{f['name']} ({f['why']})" for f in top))
        except Exception as e:
            lines.append(f"*CSP advice unavailable: {e}*")
        self.ac.setMarkdown("\n\n".join(lines + [f"*{n}*" for n in st.notes]))


class PresetsPage(QWidget):
    """Milestone 3: the Balanced preset for each sim. Preview first; nothing is applied until you press Apply."""

    def __init__(self, titles):
        super().__init__()
        self.titles = list(titles)
        self.games: dict[str, str] = {}
        self.changes: list[presets.Change] = []
        self.headset = QComboBox()
        self.headset.addItems(["Crystal Light", "Quest 3"])
        self.headset.currentTextChanged.connect(lambda _: self.refresh())
        again = button("Pre&view again", self.refresh, "Reads every sim's settings files again. Changes nothing.")
        hlab = QLabel("&Headset:")
        hlab.setBuddy(self.headset)
        self.intro = label("The Balanced preset for each sim, from the settings doc. Pick a sim to see exactly "
                           "what would change. Nothing changes until you press Apply, and Apply backs up first.")
        top = button_row([hlab, self.headset, again], [])

        self.list = table(["Sim", "Will change", "Already set", "Skipped", "Set by hand"], 0)
        self.list.itemSelectionChanged.connect(self.show_preview)
        on_enter(self.list, self.apply)
        self.preview = table(["Layer", "Setting", "Now", "Balanced", "Status", "File and notes"], 5)
        self.apply_btn = button("A&pply…", self.apply, "Writes the settings marked Will change. Asks first and backs "
                                "up every file first.")
        self.restore_btn = button("Rest&ore…", self.restore, "Puts back the files from the last time you applied "
                                  "Balanced to this sim.")
        self.nv_btn = button("Set &NVIDIA profile…", self.apply_nvidia, "Sets this game's own NVIDIA driver profile. "
                             "The global profile isn't touched.")
        self.info = label("")
        self.folder = self.backups = None
        self.folder_btn = button("Open settings &folder", lambda: os.startfile(str(self.folder)),
                                 "Opens the folder with this sim's settings file in Explorer.")
        self.backups_btn = button("Open bac&kups", lambda: os.startfile(str(self.backups)),
                                  "Opens this sim's newest backup folder in Explorer.")
        row = button_row([self.folder_btn, self.backups_btn], [self.apply_btn, self.restore_btn, self.nv_btn],
                         self.info)

        qbox = QGroupBox("Quest 3 helper (over ADB, untested)")
        self.qlabel = label("Turns the boundary, autosleep and blocking dialogs off for a race, and back on after.")
        qb = {text: button(text, lambda _=False, fn=fn, text=text: self.quest(fn, text), tip)
              for text, fn, tip in (("Battery", quest.battery, "Reads the headset's battery level."),
                                    ("Save Store PIN…", None, "Kept in Windows Credential Manager only, never in a file."),
                                    ("Start session", quest.start_session, "Turns the boundary, autosleep and "
                                     "blocking dialogs off until End session."),
                                    ("End session", quest.end_session, "Turns them back on."))}
        ql = button_row([qb["Battery"]], [qb["Save Store PIN…"], qb["Start session"], qb["End session"]], self.qlabel)
        ql.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN)
        qbox.setLayout(ql)

        split = QSplitter(Qt.Orientation.Vertical)
        split.setChildrenCollapsible(False)
        split.addWidget(titled("Sims (pick one to preview)", self.list))
        split.addWidget(titled("What Balanced would change", self.preview))
        split.setSizes([330, 300])
        self.preview.setTextElideMode(Qt.TextElideMode.ElideRight)  # notes first, then the file; the tooltip has it all
        lay = page_layout(self)
        lay.addWidget(self.intro)
        lay.addLayout(top)
        lay.addWidget(split, 1)
        lay.addLayout(row)
        lay.addWidget(qbox)
        self.refresh()

    def set_headset(self, name: str) -> None:
        if name in ("Crystal Light", "Quest 3") and name != self.headset.currentText():
            self.headset.setCurrentText(name)

    def refresh(self) -> None:
        self.games = presets.game_folders()
        h = self.headset.currentText()
        rows = []
        for t in self.titles:
            ch = presets.plan(t, h, self.games.get(t.id, ""))
            n = lambda *s: str(sum(c.status in s for c in ch))
            rows.append([t.name, n("change", "add"), n("same"), n("no-file", "no-key"), n("manual")])
        fill(self.list, rows)
        self.show_preview()

    def current(self):
        r = self.list.currentRow()
        return self.titles[r] if 0 <= r < len(self.titles) else None

    def select(self, t) -> None:
        ids = [x.id for x in self.titles]
        if t.id in ids:
            self.list.selectRow(ids.index(t.id))

    def show_preview(self) -> None:
        t = self.current()
        self.apply_btn.setEnabled(bool(t))
        self.restore_btn.setEnabled(bool(t and presets.latest_session(t)))
        self.nv_btn.setVisible(bool(t and t.extra.get("nvidia")))
        self.folder = presets.settings_folder(t, self.headset.currentText(), self.games.get(t.id, "")) if t else None
        self.backups = backup.newest_folder_for(t.name) if t else None
        self.folder_btn.setEnabled(bool(self.folder))
        self.backups_btn.setEnabled(bool(self.backups))
        if not t:
            fill(self.preview, [])
            self.info.setText("Pick a sim above.")
            return
        self.changes = presets.plan(t, self.headset.currentText(), self.games.get(t.id, ""))
        fill(self.preview, [[c.layer, c.label, "" if c.old is None else c.old, c.new,
                             presets.STATUS_WORD.get(c.status, c.status),
                             " · ".join(x for x in (c.note, c.file) if x)] for c in self.changes]
             + [["NVIDIA", line.strip(" •"), "", "", "", ""] for line in nvidia.preview(t)])
        todo = sum(c.status in ("change", "add") for c in self.changes)
        self.info.setText(f"{todo} setting(s) would change." if todo else "Nothing for the app to change.")

    def apply(self) -> None:
        t, h = self.current(), self.headset.currentText()
        todo = [c for c in self.changes if c.status in ("change", "add")]
        if not t or not todo:
            QMessageBox.information(self, "Apply", "Nothing to change for this sim.")
            return
        files = sorted({c.file for c in todo})
        text = (f"Apply Balanced for {t.name} on the {h}?\n\n{len(todo)} setting(s) in:\n"
                + "\n".join(f"• {f}" for f in files)
                + "\n\nEvery file is backed up first, and Restore puts it all back.")
        if QMessageBox.question(self, "Apply Balanced preset", text) != QMessageBox.StandardButton.Yes:
            return
        try:
            QMessageBox.information(self, "Apply", "\n".join(presets.apply(t, h, self.games.get(t.id, ""))))
        except Exception as e:
            QMessageBox.warning(self, "Apply", str(e))
        self.refresh()

    def restore(self) -> None:
        t = self.current()
        s = presets.latest_session(t) if t else None
        if not s:
            return
        if restore_blocked(self) or QMessageBox.question(
                self, "Restore", f"Put back everything from '{s.m['label']}' ({s.m['created']})?") \
                != QMessageBox.StandardButton.Yes:
            return
        QMessageBox.information(self, "Restore", "\n".join(s.restore()))
        self.refresh()

    def apply_nvidia(self) -> None:
        t = self.current()
        if not t:
            return
        text = "\n".join(nvidia.preview(t)) + "\n\nThe global profile isn't touched. Go ahead?"
        if QMessageBox.question(self, "NVIDIA profile", text) != QMessageBox.StandardButton.Yes:
            return
        try:
            QMessageBox.information(self, "NVIDIA profile", nvidia.apply(t))
        except Exception as e:
            QMessageBox.warning(self, "NVIDIA profile", str(e))

    def quest(self, fn, text) -> None:
        if fn is None:  # the PIN goes straight to Windows Credential Manager
            pin, ok = QInputDialog.getText(self, "Meta Store PIN", "Your Meta Store PIN (kept in Windows Credential "
                                           "Manager only, never in a file):", QLineEdit.EchoMode.Password)
            if ok and pin:
                try:
                    quest.save_pin(pin.strip())
                    self.qlabel.setText("PIN saved in Windows Credential Manager.")
                except Exception as e:
                    self.qlabel.setText(str(e))
            return
        self.qlabel.setText(f"{text}…")
        start_job(self, lambda p: fn(), on_done=lambda r: self.qlabel.setText(str(r)))


class CpuPage(QWidget):
    def __init__(self):
        super().__init__()
        self.btn = button("&Run CPU setup check", self.start, "Reads the chipset driver, Game Mode, Game Bar, power "
                          "plan, cache cores and RAM speed. Changes nothing.")
        self.status = label("Checks that games can run on the cores with the big cache. "
                            "Nothing changes unless you press a Fix button, and every fix is backed up.")
        top = button_row([self.btn], [], self.status)
        self.t = table(["Check", "Result", "Details", ""], 2)
        lay = page_layout(self)
        lay.addLayout(top)
        lay.addWidget(self.t, 1)

    def start(self) -> None:
        self.btn.setEnabled(False)
        self.status.setText("Checking…")
        start_job(self, lambda p: cpucheck.run_checks(), on_done=self.done)

    def done(self, checks) -> None:
        self.btn.setEnabled(True)
        if isinstance(checks, Exception):
            self.status.setText(f"The check failed: {checks}")
            return
        word = {True: "✔ OK", False: "✖ Needs a fix", None: "ℹ Info"}
        fill(self.t, [[c.name, word[c.ok], c.detail, ""] for c in checks])
        for r, c in enumerate(checks):
            if c.fix:
                cell_button(self.t, r, 3, c.fix_label + "…", lambda _=False, c=c: self.fix(c), "Asks first.")
        fit(self.t)
        self.status.setText(cpucheck.summary(checks))

    def fix(self, c: cpucheck.Check) -> None:
        if QMessageBox.question(self, "Fix", f"{c.fix_label}?\n\n{c.detail}") != QMessageBox.StandardButton.Yes:
            return
        try:
            QMessageBox.information(self, "Fix", c.fix())
        except Exception as e:
            QMessageBox.warning(self, "Fix", f"That didn't work: {e}")
        self.start()


class TunePage(QWidget):
    """Milestones 4 and 4b: a guided tuning run. It says what to run, reads the newest log, and picks the next step."""

    def __init__(self, titles):
        super().__init__()
        self.titles = list(titles)
        self.state: tune.TuneState | None = None
        self.gpu = framelogs.GpuLogger()
        self.sim = QComboBox()
        self.sim.addItems([t.name for t in self.titles])
        self.headset = QComboBox()
        self.headset.addItems(["Crystal Light", "Quest 3"])
        self.goal = QComboBox()
        self.goal.addItems(["Smoothness", "Clarity"])
        self.condition = QLineEdit(placeholderText="Condition, e.g. night, wet, full grid")
        top = QHBoxLayout()
        top.setSpacing(GAP)
        for text, w in (("&Sim:", self.sim), ("Head&set:", self.headset), ("&Goal:", self.goal)):
            lab = QLabel(text)
            lab.setBuddy(w)
            top.addWidget(lab)
            top.addWidget(w)
        top.addWidget(self.condition, 1)
        self.safe = QCheckBox("I've checked the frame logger is safe with this title, and I'll tune offline")
        self.buttons = {}
        for text, fn, tip in (
                ("Start &new tune", self.new, "Starts a fresh tune from Balanced for this sim and headset."),
                ("Start GP&U logging", self.toggle_gpu, "Records GPU load with nvidia-smi while you drive."),
                ("&Read newest log", self.read_newest, "Reads the newest frame log and says what to change next."),
                ("Read a log &file…", self.read_file, "Pick a frame log yourself."),
                ("XRFrameTools &logging on (1 hour)…", self.xrft_on, "Turns XRFrameTools' logging on for an hour "
                 "(backed up first; it turns itself off)."),
                ("&Apply this step…", self.apply_step, "Writes the next Render Quality into Pimax Play's file for this "
                 "game. Asks first and backs up first.")):
            self.buttons[text] = button(text, fn, tip)
        b = list(self.buttons.values())
        row = button_row(b[:4], b[4:])
        self.out = QTextBrowser()
        lay = page_layout(self)
        lay.addWidget(label("Tuning finds the best Render Quality and refresh rate for a sim. Each test is one run "
                            "of the game; the app reads the frame log afterwards and says what to change next. "
                            "Pimax Play's per-game file is the only thing it writes, backed up first."))
        lay.addLayout(top)
        lay.addWidget(self.safe)
        lay.addLayout(row)
        lay.addWidget(self.out, 1)
        for w in (self.sim, self.headset):
            w.currentTextChanged.connect(lambda _: self.load())
        self.safe.toggled.connect(lambda _: self.render())
        self.load()

    def title(self):
        return self.titles[self.sim.currentIndex()]

    def set_headset(self, name: str) -> None:
        if name in ("Crystal Light", "Quest 3") and name != self.headset.currentText():
            self.headset.setCurrentText(name)

    def blocked(self) -> str:
        t = self.title()
        if t.anti_cheat == "none" or self.safe.isChecked():
            return ""
        has = "has anti-cheat" if t.anti_cheat == "blocked" else "may have anti-cheat (not confirmed yet)"
        return (f"{t.name} {has}. The frame logger loads inside the game, so it's tuned "
                "only offline, and only once you've checked the logger is safe for it. Tick the box above when you have.")

    def load(self) -> None:
        t = self.title()
        self.state = tune.load_state(t.id, self.headset.currentText())
        self.safe.setVisible(t.anti_cheat != "none")
        self.render()

    def render(self, extra: str = "") -> None:
        t, h = self.title(), self.headset.currentText()
        lines = []
        why = self.blocked()
        for b in self.buttons.values():
            b.setEnabled(not why)
        if why:
            lines.append(f"**Held:** {why}")
        tuned = tune.load_tuned(t.id, h)
        if tuned:
            keep = (f"Render Quality {tuned['render_quality']:.2f}" if "render_quality" in tuned else
                    f"VD {tuned['vd_quality']}, {tuned['vd_pct']}%")
            lines.append(f"**Tuned ({tuned['goal']}, from {tuned['condition']}):** {keep}, {tuned['refresh_hz']}Hz"
                         f"{', reprojection on' if tuned['reprojection'] else ''}. Saved {tuned['saved']} after "
                         f"{tuned['runs']} run(s). {tuned['result']}")
        st = self.state
        if extra:
            lines.append(extra)
        if not st:
            lines.append("Press **Start new tune** to begin.")
        else:
            if not st.done:
                lines.append("**Next:** " + tune.instructions(t, st))
            for i, r in enumerate(reversed(st.runs)):
                lines.append(f"*Run {len(st.runs) - i} ({r['settings']}):* {r['reading']}")
        self.out.setMarkdown("\n\n".join(lines))

    def new(self) -> None:
        t, h = self.title(), self.headset.currentText()
        self.state = tune.start_state(t, h, self.goal.currentText().lower(), self.condition.text().strip())
        tune.save_state(self.state)
        self.render(f"Started from Balanced, measured with {tune.measured_with(t)}.")

    def xrft_on(self) -> None:
        if QMessageBox.question(self, "XRFrameTools", "Turn XRFrameTools' logging on for one hour? It switches "
                                "itself off after that, and the setting is backed up.") != QMessageBox.StandardButton.Yes:
            return
        try:
            s = backup.start("XRFrameTools logging on for a tune")
            backup.mark_pending(s)
            QMessageBox.information(self, "XRFrameTools", framelogs.xrft_logging_for(3600, s))
        except Exception as e:
            QMessageBox.warning(self, "XRFrameTools", str(e))

    def toggle_gpu(self) -> None:
        b = self.buttons["Start GP&U logging"]
        if self.gpu.proc:
            n = len(self.gpu.stop())
            b.setText("Start GP&U logging")
            self.render(f"GPU logging stopped ({n} samples). They're used if the log has no GPU time.")
        else:
            self.render(self.gpu.start())
            if self.gpu.proc:
                b.setText("Stop GP&U logging")

    def apply_step(self) -> None:
        if not self.state:
            self.render("Press **Start new tune** first.")
            return
        t, st = self.title(), self.state
        if st.headset == "Quest 3":
            QMessageBox.information(self, "Apply", "Quest 3 settings are set in the headset: " +
                                    tune.instructions(t, st).split(". Start")[0] + ".")
            return
        text = (f"Set {t.name}'s Render Quality to {st.render_quality:.2f}"
                + (" and Smart Smoothing on" if st.reprojection else "") + " in Pimax Play's file for it? "
                "It's backed up first. The refresh rate is set by you in Pimax Play.")
        if QMessageBox.question(self, "Apply this step", text) != QMessageBox.StandardButton.Yes:
            return
        try:
            QMessageBox.information(self, "Apply", "\n".join(tune.apply_step(t, st, presets.game_folders().get(t.id, ""))))
            self.record_versions()
        except Exception as e:
            QMessageBox.warning(self, "Apply", str(e))

    def record_versions(self) -> None:
        """Remember the game, NVIDIA and Pimax Play versions of this tune, so an update can be spotted later."""
        t = self.title()
        last = scanner.load_last()
        paths = [f.path for f in (last.sims if last else []) if f.title_id == t.id]
        start_job(self, lambda p: recheck.record(t, exe_paths(t, paths)), on_done=lambda r: None)

    def read_newest(self) -> None:
        if self.title().id in tune.STEAMVR_TITLES:
            self.read_file()
            return
        try:
            log = framelogs.newest_xrframetools()
        except Exception as e:
            QMessageBox.warning(self, "Read log", str(e))
            return
        if not log:
            QMessageBox.information(self, "Read log", f"No XRFrameTools log in {framelogs.xrft_logs_dir()} yet.")
            return
        self.use(log)

    def read_file(self) -> None:
        steamvr = self.title().id in tune.STEAMVR_TITLES
        start = str(Path.home() if steamvr else framelogs.xrft_logs_dir())
        f, _ = QFileDialog.getOpenFileName(self, "SteamVR frame timing" if steamvr else "XRFrameTools CSV", start,
                                           "Frame logs (*.csv *.json)")
        if not f:
            return
        try:
            log = framelogs.read_steamvr(Path(f)) if steamvr else framelogs.read_xrframetools_csv(Path(f))
        except Exception as e:
            QMessageBox.warning(self, "Read log", str(e))
            return
        self.use(log)

    def use(self, log: framelogs.FrameLog) -> None:
        if not self.state or self.state.done:
            self.new()
        if self.gpu.proc:
            log.gpu_load = self.gpu.stop()
            self.buttons["Start GP&U logging"].setText("Start GP&U logging")
        elif self.gpu.path and self.gpu.path.exists():
            log.gpu_load = framelogs.read_nvidia_smi(self.gpu.path)
        st = self.state
        r = tune.read(log, st.refresh_hz, st.title_id)
        last = cpuwatch.placement(st.title_id).get("last")
        step = tune.next_step(st, r, {"cache cores": True, "wrong cores": False}.get(last))
        self.record_versions()
        self.render(f"**Read {Path(log.path).name}:** {r.line()} {' '.join(log.notes)}\n\n**Result:** {step.text}"
                    + (" Press **Apply this step**." if step.by_app else ""))


class UevrPage(QWidget):
    """Milestone 5: UEVR profiles for your Unreal games, and injection through Chihuahua."""

    def __init__(self):
        super().__init__()
        self.items: list[scanner.Found] = []
        self.list = table(["Game", "Rating", "Profile installed", "UEVR build", "Resolution scale", "Folder"], 5)
        on_enter(self.list, self.find)
        look = [button("&Find profile", self.find, "Opens the game's page on four UEVR profile sites in your browser."),
                button("Open Flat2VR Disc&ord", lambda: QDesktopServices.openUrl(QUrl(uevr.flat2vr_url())),
                       "Opens the Flat2VR Discord in your browser. Download a profile there, then press Check Downloads."),
                button("Check &Downloads", self.check_downloads, "Looks for UEVR profile zips from the last 30 days "
                       "in Downloads and offers to install one."),
                button("Re&fresh", self.refresh, "Reads the list again. Changes nothing.")]
        change = [button("&Install a zip…", self.pick_zip, "Checks the zip in quarantine, then installs it with a backup."),
                  button("Pick &variant…", self.pick_variant, "When Downloads has several profiles for this game, pick "
                         "one (author, site, date), then install it with a backup."),
                  button("Ne&xt scale step…", self.scale_step, "Steps UEVR's resolution scale for this game after a "
                         "test run, like Render Quality. Asks first; config.txt is backed up."),
                  button("&Launch with UEVR…", self.launch, "Starts the game and injects UEVR through Chihuahua. "
                         "Asks first."),
                  button("Get &Chihuahua…", self.get_chihuahua, "Downloads Chihuahua (MIT licence) from GitHub. "
                         "Asks first.")]
        row = button_row(look, change)
        self.info = label("")
        lay = page_layout(self)
        lay.addWidget(label("Find profile opens the game's page on four profile sites; you download the zip. "
                            "The app picks it up from Downloads (or drop a zip on the window), checks it in "
                            "quarantine, and installs it with a backup. UEVR runs through Chihuahua and is never "
                            "bundled. Anti-cheat games are blocked."))
        lay.addLayout(row)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.info)
        lay.addWidget(self.gtav_box())
        self.refresh()

    def refresh(self) -> None:
        last = scanner.load_last()
        self.items = list(last.uevr) if last else []
        rows = []
        for f in self.items:
            stem = Path(f.exe).stem
            info = uevr.installed_info(stem)
            b = uevr.build_for(stem)
            other = (uevr.profiles_root() / stem).is_dir()
            rows.append([f.name, f.rating, info["zip"] if info else ("yes (not from the app)" if other else ""),
                         f"{b['build']}{'' if b.get('known') else ' (unknown)'}, {b.get('delay', 20)} s delay",
                         f"{uevr.read_scale(stem):.2f}" if uevr.config_path(stem).exists() else "", f.path])
        fill(self.list, rows)
        rec = tools.chihuahua_record()
        self.info.setText(f"Chihuahua: {rec['version']}" if rec else "Chihuahua isn't downloaded yet (press Get Chihuahua…).")
        self.gtav_refresh()

    def current(self):
        r = self.list.currentRow()
        return self.items[r] if 0 <= r < len(self.items) else None

    def find(self) -> None:
        f = self.current()
        if not f:
            self.info.setText("Pick a game first.")
            return
        for url in uevr.search_urls(f.name).values():
            tools.open_page(url)
        self.info.setText(f"Opened four search pages for {f.name}. Download a profile, then press Check Downloads.")

    def check_downloads(self) -> None:
        found = uevr.pickup([(f.name, Path(f.exe).stem) for f in self.items])
        if not found:
            self.info.setText(f"No UEVR profile zips from the last 30 days in {uevr.downloads()}.")
            return
        names = [z.name + (f"  →  {m}" if m else "  →  (pick the game)") for z, m in found]
        choice, ok = QInputDialog.getItem(self, "Profiles in Downloads", "Install which one?", names, 0, False)
        if ok:
            z, m = found[names.index(choice)]
            self.install_zip(z, m)

    def pick_zip(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "UEVR profile zip", str(uevr.downloads()), "Zip files (*.zip)")
        if f:
            self.install_zip(Path(f), "")

    def install_zip(self, z: Path, stem: str) -> None:
        q = uevr.quarantine(z)
        if q.rejected:
            QMessageBox.warning(self, "Profile", f"{z.name}\n\n{q.rejected}\n\nNothing was installed.")
            return
        games = {Path(f.exe).stem: f for f in self.items}
        if not stem:
            names = sorted(games)
            if not names:
                QMessageBox.information(self, "Profile", "No Unreal games found yet. Run the Library scan first.")
                return
            cur = self.current()
            pick, ok = QInputDialog.getItem(self, "Profile", f"Which game is {z.name} for?", names,
                                            names.index(Path(cur.exe).stem) if cur else 0, False)
            if not ok:
                return
            stem = pick
        game = games.get(stem)
        if game and uevr.blocked_reason(game):
            QMessageBox.warning(self, "Profile", uevr.blocked_reason(game))
            return
        left = uevr.needs_ok(stem, q)
        if left:
            text = ("This profile has code that runs inside the game:\n\n" + "\n".join(f"• {k}" for k in left) +
                    "\n\nOnly say yes if you trust where the zip came from. OK these?")
            if QMessageBox.question(self, "Profile code", text) != QMessageBox.StandardButton.Yes:
                return
            uevr.approve(stem, q)
        name = game.name if game else stem
        try:
            msg = uevr.install(q, stem, name)
        except uevr.ForeignProfile as e:
            if QMessageBox.question(self, "Profile", f"{e}\n\nReplace it?") != QMessageBox.StandardButton.Yes:
                return
            msg = uevr.install(q, stem, name, replace_foreign=True)
        except Exception as e:
            QMessageBox.warning(self, "Profile", str(e))
            return
        QMessageBox.information(self, "Profile", msg + (f"\n\n{q.notes}" if q.notes else ""))
        self.refresh()

    def get_chihuahua(self) -> None:
        if QMessageBox.question(self, "Chihuahua", "Download Chihuahua (MIT licence) from its GitHub releases? Its "
                                "checksum is checked and kept.") != QMessageBox.StandardButton.Yes:
            return
        self.info.setText("Downloading Chihuahua…")
        start_job(self, lambda p: tools.download_chihuahua(), on_done=self.done)

    def done(self, r) -> None:
        self.info.setText(str(r))
        if not isinstance(r, Exception):
            self.refresh()

    def launch(self) -> None:
        f = self.current()
        if not f:
            self.info.setText("Pick a game first.")
            return
        why = uevr.blocked_reason(f)
        if why:
            QMessageBox.warning(self, "UEVR", why)
            return
        warn = "\n".join(f"• {w}" for w in uevr.warnings(winapi.process_names() or set()))
        if QMessageBox.question(self, "UEVR", f"Start {f.name} and inject UEVR on OpenXR?\n\n{warn}") \
                != QMessageBox.StandardButton.Yes:
            return
        self.info.setText(f"Starting {f.name} through Chihuahua…")
        start_job(self, lambda p: uevr.launch(f), on_done=self.done)

    def pick_variant(self) -> None:
        f = self.current()
        if not f:
            self.info.setText("Pick a game first.")
            return
        stem = Path(f.exe).stem
        v = uevr.variants(f.name, stem)
        if not v:
            self.info.setText(f"No profile zips for {f.name} in {uevr.downloads()} from the last 30 days.")
            return
        names = [f"{x['zip'].name}  ·  by {x['author']}  ·  from {x['source']}  ·  {x['date']}"
                 + ("  (your pick)" if x["picked"] else "") for x in v]
        now = next((i for i, x in enumerate(v) if x["picked"]), 0)
        choice, ok = QInputDialog.getItem(self, "Profile variants", f"{len(v)} profile(s) for {f.name}. "
                                          "Install which one?", names, now, False)
        if not ok:
            return
        uevr.set_pick(stem, v[names.index(choice)]["zip"])
        z = uevr.chosen_zip(f.name, stem)
        if z:
            self.install_zip(z, stem)

    def scale_step(self) -> None:
        f = self.current()
        if not f:
            self.info.setText("Pick a game first.")
            return
        stem = Path(f.exe).stem
        scale = uevr.read_scale(stem)
        runs = {"GPU-limited (frames late, GPU busy)": ("gpu", "smoothness"),
                "Smooth with headroom, I want it sharper": ("none", "clarity"),
                "Smooth, keep it as it is": ("none", "smoothness"),
                "CPU-limited (GPU not busy)": ("cpu", "smoothness")}
        choice, ok = QInputDialog.getItem(self, "UEVR resolution scale", f"{f.name} is at scale {scale:.2f}. "
                                          "How did the last run go?", list(runs), 0, False)
        if not ok:
            return
        new = tune.uevr_scale_step(scale, *runs[choice])
        if new is None:
            self.info.setText(f"Nothing to change: keep scale {scale:.2f}"
                              + (" (a lower scale won't help a CPU limit)." if runs[choice][0] == "cpu" else "."))
            return
        if QMessageBox.question(self, "UEVR resolution scale", f"Set {f.name}'s UEVR resolution scale from "
                                f"{scale:.2f} to {new:.2f}? config.txt is backed up first.") \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            self.info.setText(tune.apply_uevr_scale(stem, new))
        except Exception as e:
            QMessageBox.warning(self, "UEVR resolution scale", str(e))
        self.refresh()

    # ---------- GTA V (R.E.A.L. mod): story mode only, opt-in ----------

    def gtav_box(self) -> QGroupBox:
        box = QGroupBox("GTA V (R.E.A.L. mod)")
        warn = label("✖ " + gtav.WARNING)
        c = status_colour("✖")
        warn.setStyleSheet(f"color: {c.name()}; font-weight: bold" if c else "font-weight: bold")
        self.gtav_ok = QCheckBox("I'll play GTA V VR in &story mode only, never GTA Online with the mod in",
                                 checked=bool(settings.load().get(gtav.OK_KEY, False)))
        self.gtav_ok.toggled.connect(lambda on: (settings.save(**{gtav.OK_KEY: on}), self.gtav_refresh()))
        self.gtav_folder = QComboBox()
        self.gtav_state = label("")
        self.gtav_mod = None
        self.gtav_buttons = [
            button("Pic&k up from Downloads", self.gtav_pickup, "Finds the R.E.A.L. zip in Downloads and checks it "
                   "in quarantine. Each DLL/ASI waits for your OK."),
            button("I&nstall…", self.gtav_install, "Copies the checked mod into the GTA V Legacy folder. Asks first, "
                   "backs up first."),
            button("&Uninstall / restore", self.gtav_uninstall, "Puts the GTA V folder back as it was."),
            button("Launch story &mode (no BattlEye)", self.gtav_launch, "Starts GTA V story mode in VR with "
                   "BattlEye off (that also blocks GTA Online).")]
        lay = QVBoxLayout(box)
        lay.addWidget(warn)
        lay.addWidget(self.gtav_ok)
        lay.addLayout(button_row([self.gtav_folder], self.gtav_buttons, self.gtav_state))
        self.gtav_folder.currentTextChanged.connect(lambda _: self.gtav_refresh(rescan=False))
        return box

    def gtav_game(self) -> Path | None:
        return Path(self.gtav_folder.currentText()) if self.gtav_folder.currentText() else None

    def gtav_refresh(self, rescan: bool = True) -> None:
        if not hasattr(self, "gtav_ok"):
            return
        if rescan:
            try:
                folders = [str(p) for p in gtav.find()]
            except Exception:
                folders = []
            self.gtav_folder.blockSignals(True)
            cur = self.gtav_folder.currentText()
            self.gtav_folder.clear()
            self.gtav_folder.addItems(folders)
            if cur in folders:
                self.gtav_folder.setCurrentText(cur)
            self.gtav_folder.blockSignals(False)
        game = self.gtav_game()
        for b in self.gtav_buttons:
            b.setEnabled(self.gtav_ok.isChecked() and bool(game))
        if not game:
            self.gtav_state.setText("GTA V not found in Steam or Epic.")
            return
        why = gtav.unsupported(game)
        state = {"ours": "mod installed by the app", "other": "a VR mod from another tool is installed",
                 "none": "no VR mod"}[gtav.mod_state(game)]
        self.gtav_state.setText(f"{gtav.edition(game) or 'unknown'} edition · {state}"
                                + (f" · {why}" if why else "") + (f" · ready: {Path(self.gtav_mod.zip).name}"
                                                                  if self.gtav_mod else ""))

    def gtav_pickup(self) -> None:
        zips = gtav.pickup()
        if not zips:
            QMessageBox.information(self, "GTA V", f"No R.E.A.L. mod zip in {uevr.downloads()}. Download it from "
                                    "LukeRoss's Patreon first.")
            return
        names = [z.name for z in zips]
        choice, ok = QInputDialog.getItem(self, "GTA V", "Check which zip?", names, 0, False)
        if not ok:
            return
        m = gtav.quarantine(zips[names.index(choice)])
        if m.rejected:
            QMessageBox.warning(self, "GTA V", f"{choice}\n\n{m.rejected}\n\nNothing was installed.")
            return
        left = gtav.needs_ok(m)
        if left:
            text = ("This mod has code that runs inside GTA V:\n\n" + "\n".join(f"• {k}" for k in left) +
                    "\n\nOnly say yes if you downloaded it from LukeRoss's Patreon. OK these?")
            if QMessageBox.question(self, "GTA V mod code", text) != QMessageBox.StandardButton.Yes:
                return
            gtav.approve(m)
        self.gtav_mod = m
        self.gtav_refresh(rescan=False)

    def gtav_install(self) -> None:
        game = self.gtav_game()
        if not self.gtav_mod:
            QMessageBox.information(self, "GTA V", "Press Pick up from Downloads first.")
            return
        have = gtav.existing_dlls(game)
        listed = "\n".join(f"• {n} ({w})" for n, w in have.items()) or "• none"
        if QMessageBox.question(self, "Install the R.E.A.L. mod", f"Install {Path(self.gtav_mod.zip).name} into "
                                f"{game}?\n\nDLLs/ASIs already there:\n{listed}\n\n{gtav.WARNING}\n\nThe folder is "
                                "backed up first.") != QMessageBox.StandardButton.Yes:
            return
        try:
            QMessageBox.information(self, "GTA V", gtav.install(self.gtav_mod, game))
        except Exception as e:
            QMessageBox.warning(self, "GTA V", str(e))
        self.gtav_refresh(rescan=False)

    def gtav_uninstall(self) -> None:
        game = self.gtav_game()
        if QMessageBox.question(self, "GTA V", f"Remove the R.E.A.L. mod from {game} and put the folder back?") \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            QMessageBox.information(self, "GTA V", "\n".join(gtav.uninstall(game)) or "Done.")
        except Exception as e:
            QMessageBox.warning(self, "GTA V", str(e))
        self.gtav_refresh(rescan=False)

    def gtav_launch(self) -> None:
        game = self.gtav_game()
        if QMessageBox.question(self, "GTA V", f"Start GTA V story mode in VR with BattlEye off?\n\n{gtav.WARNING}") \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            gtav.launch(game)
            self.gtav_state.setText("Started GTA V story mode (BattlEye off).")
        except Exception as e:
            QMessageBox.warning(self, "GTA V", str(e))


class RestorePage(QWidget):
    """Restore: one title, everything, or any single backup session."""

    def __init__(self, titles):
        super().__init__()
        self.title = QComboBox()
        last = scanner.load_last()
        self.title.addItems([t.name for t in titles] + sorted({f.name for f in (last.uevr if last else [])}))
        r1 = button("Restore this &title…", self.restore_title, "Puts back every change the app made to the title "
                    "picked on the left. Asks first.")
        r2 = button("Restore &everything…", self.restore_all, "Puts everything back to how it was before the app. "
                    "Asks first.")
        test = button("Test &backup and restore", self.self_test, "Changes a test file and a test value in the "
                      "app's own folder and registry key, then restores them. Your games aren't touched.")
        sel = button("Restore &selected…", self.restore, "Puts back the backup picked in the list. Asks first.")
        lab = QLabel("Titl&e:")
        lab.setBuddy(self.title)
        top = button_row([lab, self.title, test], [r1, r2])
        self.t = table(["When", "What", "Items", "Restored"], 1)
        on_enter(self.t, self.restore)
        self.log = QPlainTextEdit(readOnly=True)
        self.log.setMaximumHeight(160)
        lay = page_layout(self)
        lay.addWidget(label("Everything the app changes is copied here first. Restore this title puts back every "
                            "change the app made to it (presets, tune steps, its OpenComposite DLL). Restore "
                            "everything puts it all back to how it was before the app."))
        lay.addLayout(top)
        lay.addWidget(heading("Backups"))
        lay.addWidget(self.t, 1)
        self.size_lab = label("")
        clean = button("&Clean up…", self.clean_up, "Deletes backups that were restored more than 90 days ago. "
                       "Lists them and asks first.")
        lay.addLayout(button_row([], [clean, sel], self.size_lab))
        lay.addWidget(self.log)
        self.refresh()

    def refresh(self) -> None:
        self.items = backup.sessions()
        fill(self.t, [[s.created, s.label, s.items, "yes" if s.restored else ""] for s in self.items])
        self.size_lab.setText(f"Backups use {mb(backup.total_size())}.")

    def clean_up(self) -> None:
        cands = backup.cleanup_candidates()
        if not cands:
            self.log.setPlainText("Nothing to clean up: no backup was restored more than 90 days ago.")
            return
        lines = [f"• {i.label} ({i.created}), {mb(n)}" for i, n in cands]
        text = (f"Delete {len(cands)} old backup(s), {mb(sum(n for _, n in cands))} in all? They were restored "
                "more than 90 days ago. This can't be undone.\n\n" + "\n".join(lines[:15])
                + (f"\n…and {len(lines) - 15} more" if len(lines) > 15 else ""))
        if QMessageBox.question(self, "Clean up backups", text) != QMessageBox.StandardButton.Yes:
            return
        self.log.setPlainText("\n".join(backup.delete_sessions([i for i, _ in cands])))
        self.refresh()

    def _confirm(self, what: str, infos) -> bool:
        if not infos:
            self.log.setPlainText(f"Nothing to restore for {what}.")
            return False
        text = f"Put back {len(infos)} change(s) for {what}?\n\n" + "\n".join(f"• {i.label} ({i.created})" for i in infos[:15])
        return QMessageBox.question(self, "Restore", text) == QMessageBox.StandardButton.Yes

    def restore_title(self) -> None:
        name = self.title.currentText()
        infos = backup.for_title(name)
        if self._confirm(name, infos) and not restore_blocked(self):
            self.log.setPlainText("\n".join(backup.restore_many(infos)))
            self.refresh()

    def restore_all(self) -> None:
        infos = [s for s in backup.sessions() if not s.restored and not s.label.startswith("Self-test")]
        if self._confirm("everything", infos) and not restore_blocked(self):
            self.log.setPlainText("\n".join(backup.restore_everything()))
            self.refresh()

    def self_test(self) -> None:
        ok, log = backup.self_test()
        self.log.setPlainText("\n".join(log))
        self.refresh()
        (QMessageBox.information if ok else QMessageBox.warning)(
            self, "Backup test", "Passed: the test change was restored." if ok else "Failed. See the log.")

    def restore(self) -> None:
        row = self.t.currentRow()
        if row < 0:
            self.log.setPlainText("Pick a backup in the list first.")
            return
        s = self.items[row]
        if restore_blocked(self) or QMessageBox.question(
                self, "Restore", f"Put back everything from '{s.label}' ({s.created})?") \
                != QMessageBox.StandardButton.Yes:
            return
        self.log.setPlainText("\n".join(backup.load(s.id).restore()))
        self.refresh()


def restore_blocked(parent) -> bool:
    """Restores write under games and Content Manager, so refuse while any is running."""
    blockers = presets.restore_blockers()
    if blockers:
        QMessageBox.warning(parent, "Restore", "Close these first, then restore again: " + "; ".join(blockers) + ".")
    return bool(blockers)


class SettingsPage(QWidget):
    """Text size, and update checks that only run when you click."""

    def __init__(self):
        super().__init__()
        self.size = QComboBox()
        self.size.addItems([str(n) for n in settings.FONT_SIZES])
        self.size.setCurrentText(str(settings.load()["font_pt"]))
        self.size.currentTextChanged.connect(self.set_size)
        lab = QLabel("&Text size (points):")
        lab.setBuddy(self.size)
        self.theme = QComboBox()
        self.theme.addItems(["Follow Windows", "Light", "Dark"])  # same order as theme.MODES
        self.theme.setCurrentIndex(theme.MODES.index(theme.mode()))
        self.theme.currentIndexChanged.connect(self.set_theme)
        th_lab = QLabel("The&me:")
        th_lab.setBuddy(self.theme)
        row = button_row([lab, self.size, th_lab, self.theme], [])
        cfg = settings.load()
        self.autostart = QCheckBox("&Start with Windows (hidden in the tray)", checked=bool(cfg["start_with_windows"]))
        self.autostart.toggled.connect(self.set_autostart)
        self.quest_ip = QLineEdit(cfg["quest_ip"], placeholderText="e.g. 192.168.1.50 (blank: USB cable)")
        self.quest_ip.editingFinished.connect(lambda: settings.save(quest_ip=self.quest_ip.text().strip()))
        ip_lab = QLabel("&Quest IP for ADB over the network:")
        ip_lab.setBuddy(self.quest_ip)
        self.wrc = QCheckBox("Switch &EA WRC to SteamVR's OpenXR while it runs (admin prompt)",
                             checked=bool(cfg["wrc_steamvr_openxr"]))
        self.wrc.toggled.connect(lambda on: settings.save(wrc_steamvr_openxr=on))
        self.hotkey = QLineEdit(cfg["uevr_hotkey"], placeholderText=hotkey.DEFAULT)
        self.hotkey.editingFinished.connect(self.set_hotkey)
        hk_lab = QLabel("UEVR inject &hotkey:")
        hk_lab.setBuddy(self.hotkey)
        self.hotkey_err = label("")
        self.flat2vr = QLineEdit(cfg["flat2vr_url"], placeholderText=uevr.FLAT2VR_URL)
        self.flat2vr.editingFinished.connect(lambda: settings.save(flat2vr_url=self.flat2vr.text().strip()))
        f2_lab = QLabel("&Flat2VR Discord link:")
        f2_lab.setBuddy(self.flat2vr)
        check = button("&Check for updates", self.check, "Reads the release pages. Nothing is downloaded.")
        self.out = QPlainTextEdit(readOnly=True)
        lay = page_layout(self)
        lay.addWidget(heading("Look"))
        lay.addLayout(row)
        lay.addWidget(heading("Startup"))
        lay.addWidget(self.autostart)
        lay.addWidget(heading("Quest helper"))
        lay.addLayout(button_row([ip_lab, self.quest_ip], []))
        lay.addWidget(label("The Quest's USB-C port holds the Ethernet adapter, so ADB can go over the network: turn on "
                            "wireless debugging on the Quest and put its IP here. The app runs adb connect <ip>:5555."))
        lay.addWidget(heading("EA WRC"))
        lay.addWidget(self.wrc)
        lay.addWidget(heading("UEVR"))
        lay.addLayout(button_row([hk_lab, self.hotkey], [], self.hotkey_err))
        lay.addLayout(button_row([f2_lab, self.flat2vr], []))
        lay.addWidget(heading("Your settings"))
        lay.addLayout(button_row([], [button("E&xport settings…", self.export, "Saves the app's own settings "
                                             "(not backups or games) to a zip, to keep or move to another PC."),
                                      button("&Import settings…", self.import_zip, "Reads a settings zip, shows what "
                                             "it would replace and asks first. Every file is backed up first.")]))
        lay.addWidget(heading("Keyboard"))
        lay.addWidget(label("Ctrl+1 to Ctrl+9 and Ctrl+0 open the tabs, Tab moves between controls, Alt with an "
                            "underlined letter presses that button, and Enter on a list row does its main action "
                            "(Launch, Apply, Find profile, Restore)."))
        lay.addWidget(heading("Updates"))
        lay.addWidget(label("Update checks look at the release pages of OpenComposite, XRFrameTools, Chihuahua and "
                            "UEVR, only when you press the button. Nothing is downloaded here."))
        lay.addLayout(button_row([check], []))
        lay.addWidget(self.out, 1)

    def set_autostart(self, on: bool) -> None:
        settings.save(start_with_windows=on)
        try:
            startup.set_autostart(on)
        except OSError as e:
            QMessageBox.warning(self, "Start with Windows", f"Couldn't change the Windows startup entry: {e}")

    def set_hotkey(self) -> None:
        text = self.hotkey.text().strip() or hotkey.DEFAULT
        try:
            hotkey.parse(text)
        except ValueError as e:
            self.hotkey_err.setText(f"✖ {e}")
            return
        if text == settings.load()["uevr_hotkey"] and not self.hotkey_err.text():
            return
        settings.save(uevr_hotkey=text)
        err = hotkey.register(text) if getattr(QApplication.instance(), "_hotkey", None) else ""
        self.hotkey_err.setText(f"✖ {err}" if err else f"✔ {text} injects UEVR into the game in front.")

    def set_size(self, text: str) -> None:
        settings.save(font_pt=int(text))
        apply_font(int(text))

    def set_theme(self, i: int) -> None:
        settings.save(theme=theme.MODES[i])
        use_theme()

    def export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export settings", "VR Auto-Config settings.zip", "Zip files (*.zip)")
        if not path:
            return
        try:
            names = transfer.export(path)
        except OSError as e:
            QMessageBox.warning(self, "Export settings", f"Couldn't save the zip: {e}")
            return
        self.out.setPlainText(f"Saved {len(names)} file(s) to {path}:\n" + "\n".join(names))

    def import_zip(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import settings", "", "Zip files (*.zip)")
        if not path:
            return
        try:
            names = transfer.preview(path)
        except Exception as e:  # tools.UnsafeZip, a broken zip or one that can't be read
            QMessageBox.warning(self, "Import settings", f"This zip can't be imported: {e}")
            return
        if not names:
            QMessageBox.information(self, "Import settings", "There are no settings files in this zip.")
            return
        text = ("Replace these settings files with the ones in the zip? Each is backed up first, so the Restore "
                "tab can undo it.\n\n" + "\n".join(f"• {n}" for n in names))
        if QMessageBox.question(self, "Import settings", text) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.out.setPlainText("\n".join(transfer.import_zip(path)) + "\n\nRestart the app to use them all.")
        except Exception as e:
            QMessageBox.warning(self, "Import settings", f"This zip can't be imported: {e}")

    def check(self) -> None:
        self.out.setPlainText("Checking…")
        start_job(self, lambda p: "\n".join(tools.check(n) for n in ("OpenComposite", "XRFrameTools", "Chihuahua",
                                                                     "UEVR", "UEVR nightly")),
                  on_done=lambda r: self.out.setPlainText(str(r)))


def pct(held) -> str:
    return "-" if held is None else f"{float(held):.0%}"


class HistoryPage(QWidget):
    """Every VR session the app saw end: when, which sim, and how well it held its frame rate."""

    def __init__(self):
        super().__init__()
        self.sim = QComboBox()
        self.sim.currentTextChanged.connect(lambda _: self.show_rows())
        lab = QLabel("S&im:")
        lab.setBuddy(self.sim)
        self.sums = table(["Sim", "Sessions", "Minutes", "Average held", "Last"], 0)
        self.sums.setMaximumHeight(180)
        self.t = table(["Date", "Sim", "Headset", "Preset", "Held", "Minutes", "Placement"], 6)
        lay = page_layout(self)
        lay.addWidget(label("Held is the share of frames at the headset's full frame rate (only when XRFrameTools "
                            "logged the session). Kept on this PC only."))
        lay.addWidget(heading("Per sim"))
        lay.addWidget(self.sums)
        lay.addLayout(button_row([lab, self.sim], []))
        lay.addWidget(self.t, 1)
        self.refresh()

    def refresh(self) -> None:
        sums = history.summary()
        keep = self.sim.currentText()
        self.sim.blockSignals(True)
        self.sim.clear()
        self.sim.addItems(["All sims"] + sorted(s["sim"] for s in sums))
        self.sim.setCurrentText(keep)
        self.sim.blockSignals(False)
        fill(self.sums, [[s["sim"], s["sessions"], s["minutes"], pct(s["avg_held"]), s["last"]] for s in sums])
        self.show_rows()

    def show_rows(self) -> None:
        s = self.sim.currentText()
        rows = history.load(None if s in ("", "All sims") else s)
        fill(self.t, [[r.get("date") or "", r.get("sim") or "", r.get("headset") or "", r.get("preset") or "",
                       pct(r.get("held")), r.get("minutes") or 0, r.get("placement") or ""] for r in rows])


class ScanPage(QWidget):
    """Milestone 0: the read-only PC scan."""

    def __init__(self):
        super().__init__()
        self.report: Path | None = None
        self.run_btn = button("&Run PC scan", self.start_scan, "Reads headsets, runtimes, sims and settings files "
                              "(a minute or two). Changes nothing.")
        self.open_btn = button("&Open report folder", self.open_folder, "Opens the folder with the report in Explorer.")
        self.open_btn.setEnabled(False)
        self.status = label("Ready.")
        buttons = button_row([self.run_btn, self.open_btn], [], self.status)
        self.table = table(["Question from the plan", "Status", "What the scan found"], 2)
        self.log = QPlainTextEdit(readOnly=True)
        self.full = QTextBrowser()
        self.tabs = QTabWidget()
        self.tabs.addTab(self.table, "Checklist")
        self.tabs.addTab(self.full, "Full report")
        self.tabs.addTab(self.log, "Progress")
        lay = page_layout(self)
        lay.addWidget(label("Reads your headsets, runtimes, sims and settings files and writes a report. "
                            "It changes nothing on your PC."))
        lay.addLayout(buttons)
        lay.addWidget(self.tabs, 1)

    def start_scan(self) -> None:
        self.run_btn.setEnabled(False)
        self.status.setText("Scanning… this takes a minute or two.")
        self.log.clear()
        self.tabs.setCurrentWidget(self.log)
        start_job(self, lambda p: run_scan(p), on_done=self.on_done, on_progress=self.on_line)

    def on_line(self, text: str) -> None:
        if text.startswith("STEP: "):
            self.status.setText(text[6:] + "…")
        self.log.appendPlainText(text)

    def on_done(self, report) -> None:
        self.run_btn.setEnabled(True)
        if not isinstance(report, Path):
            self.status.setText("The scan didn't finish. See the Progress tab.")
            return
        self.show_report(report)
        self.status.setText("Done. Nothing on your PC was changed.")

    def show_report(self, report: Path) -> None:
        self.report = report
        self.open_btn.setEnabled(True)
        text = report.read_text(encoding="utf-8-sig", errors="replace")
        self.full.setMarkdown(text)
        fill(self.table, [[i.item, STATUS_MARK.get(i.status, i.status), i.detail] for i in parse_checklist(text)])
        self.tabs.setCurrentWidget(self.table)

    def open_folder(self) -> None:
        folder = self.report.parent if self.report else reports_root()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))


# ---------- main window ----------

class MainWindow(QMainWindow):
    headset_changed = Signal(str)
    notice = Signal(str)

    def __init__(self, titles) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.setMinimumSize(960, 640)
        self.resize(1280, 820)  # fits a 1920x1080 screen with room for the taskbar
        self.restore_place()
        self.headset_label = QLabel("Headset: checking…")
        f = self.headset_label.font()
        f.setPointSizeF(f.pointSizeF() * 1.2)
        f.setBold(True)
        self.headset_label.setFont(f)
        self.headset_label.setProperty("big", True)
        self.headset_detail = label("")
        self.headset_detail.setToolTip("What the app checked: the headset's USB connection, Pimax's service, "
                                       "Virtual Desktop's Streamer and the active OpenXR runtime. Checked every 10 seconds.")
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.library = LibraryPage(titles)
        self.scan_page = ScanPage()
        self.routing = RoutingPage(titles)
        self.presets = PresetsPage(titles)
        self.tune = TunePage(titles)
        self.uevr = UevrPage()
        self.restore = RestorePage(titles)
        self.settings_page = SettingsPage()
        self.history = HistoryPage()
        for page, name in ((self.library, "Library"), (self.routing, "Routing"), (self.presets, "Presets"),
                           (self.tune, "Tune"), (self.uevr, "UEVR"), (CpuPage(), "CPU setup"),
                           (self.restore, "Restore"), (self.settings_page, "Settings"), (self.scan_page, "PC scan"),
                           (self.history, "History")):
            self.tabs.addTab(page, name)
        for i in range(min(10, self.tabs.count())):  # Ctrl+1 to Ctrl+9, then Ctrl+0 for the tenth
            QShortcut(QKeySequence(f"Ctrl+{(i + 1) % 10}"), self, activated=lambda i=i: self.tabs.setCurrentIndex(i))
        self.tabs.currentChanged.connect(self.tab_changed)
        self.setAcceptDrops(True)
        self.titles = list(titles)
        self.sessions = session.SessionWatch(self.titles)
        self.guard = cpuwatch.PowerGuard()
        self.placement_msg: dict[str, str] = {}
        self.headset_name = "No headset"
        self.recent_run: list[str] = []  # sims started this run, newest first (the tray's Recent before any history)
        self.drift_title = None          # the sim the last "settings were put back" notice was about
        self.notice.connect(lambda text: text.endswith("Click to re-apply.") or setattr(self, "drift_title", None))
        self.theme_timer = QTimer(self, interval=30_000, timeout=self.follow_windows)
        self.theme_timer.start()
        self.routing.notice.connect(self.notice.emit)
        self.library.launch = self.routing.launch
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN // 2)
        lay.setSpacing(2)
        lay.addWidget(self.headset_label)
        lay.addWidget(self.headset_detail)
        lay.addSpacing(GAP)
        lay.addWidget(self.tabs, 1)
        self.setCentralWidget(page)
        self._busy = False
        self.timer = QTimer(self, interval=10_000, timeout=self.poll_headset)
        self.timer.start()
        self.poll_headset()

    def poll_headset(self) -> None:
        if self._busy:
            return
        self._busy = True

        def work(p):
            st = headset.detect()
            procs = winapi.process_names()
            return st, procs, self.guard.poll(procs) if procs is not None else ""

        start_job(self, work, on_done=self.show_headset)

    def tab_changed(self, _i) -> None:
        w = self.tabs.currentWidget()
        if w in (self.restore, self.uevr, self.history):
            w.refresh()

    def follow_windows(self) -> None:
        """With the theme on Follow Windows, switch when Windows switches (checked every 30 seconds)."""
        if theme.mode() == "system" and theme.windows_dark() != getattr(QApplication.instance(), "_dark", None):
            use_theme()

    def show_headset(self, res) -> None:
        self._busy = False
        if isinstance(res, Exception):
            self.headset_label.setText("Headset: couldn't check")
            self.headset_detail.setText(str(res))
            return
        st, procs, guard = res
        self.headset_name = st.name
        self.headset_label.setText(f"Headset: {st.name}")
        both = st.name == "Crystal Light and Quest 3"
        c = status_colour("✖" if both else "✔" if st.name != "No headset" else "◐")
        self.headset_label.setStyleSheet(f"color: {c.name()}" if c else "")
        self.headset_detail.setText(" · ".join(st.details))
        self.headset_changed.emit(st.name)
        self.routing.set_headset(st.name)
        self.presets.set_headset(st.name)
        self.tune.set_headset(st.name)
        self.library.set_headset(st.name)
        if procs is None:  # tasklist failed this time: don't report every sim as ended
            return
        if guard:
            self.notice.emit(guard)
        for note in routing.background_fix(self.routing.titles, self.routing.paths, procs):
            self.notice.emit(note)
        for kind, t, started in self.sessions.poll(procs):
            if kind == "start":
                self.session_started(t)
            else:
                self.session_ended(t, started)

    # ---------- tray notices and the placement watch, per session ----------

    def session_started(self, t) -> None:
        launched = getattr(self.routing, "launched", set())
        if t.id not in launched:  # started from Steam, CM or its own launcher: the same notice
            self.notice.emit(f"{self.headset_name} · {t.name} · {routing.route_word(t, self.headset_name)} · "
                             f"{session.preset_word(t, self.headset_name)}")
        launched.discard(t.id)
        self.recent_run = [t.id] + [i for i in self.recent_run if i != t.id]
        paths = exe_paths(t, self.routing.paths.get(t.id, []))
        start_job(self, lambda p: recheck.changed_since_tune(t, paths),
                  on_done=lambda lines, t=t: bool(isinstance(lines, list) and lines and self.notice.emit(
                      f"{t.name}: changed since your last tune: {'; '.join(lines)}. Open Tune to run a quick check.")))

        def watch(p):
            time.sleep(15)  # let the sim get going
            return cpuwatch.pin(t), cpuwatch.watch(lambda: t.id in self.sessions.running)

        start_job(self, watch, on_done=lambda r, t=t: self.placement_done(t, r))

    def placement_done(self, t, r) -> None:
        if isinstance(r, Exception):
            return
        pinned, ok = r
        self.placement_msg[t.id] = " ".join(x for x in (pinned, cpuwatch.record(t, ok)) if x)

    def session_ended(self, t, started) -> None:
        msg = self.placement_msg.pop(t.id, "")
        backup.session_ended(t.name)
        if t.id == "ea-wrc":
            start_job(self, lambda p: routing.wrc_after_close(t),
                      on_done=lambda r: bool(r) and self.notice.emit(str(r)))
        h = self.headset_name

        def after(p):
            line, rec = session.after_record(t, h, started, msg)
            history.append(rec)
            return line

        start_job(self, after, on_done=lambda line: bool(isinstance(line, str) and line and self.notice.emit(line)))
        ph = h if h in ("Crystal Light", "Quest 3") else self.presets.headset.currentText()
        start_job(self, lambda p: presets.drift(t, ph, presets.game_folders().get(t.id, "")),
                  on_done=lambda n, t=t: self.drift_done(t, n))

    def drift_done(self, t, n) -> None:
        """Read-only check after a session: did the game put back settings the app applied? Never re-applies."""
        if isinstance(n, int) and n > 0:
            self.drift_title = t
            self.notice.emit(f"{t.name}: {n} settings were put back. Click to re-apply.")

    def open_drift(self) -> None:
        """Clicking that tray notice: the Presets tab with the sim picked. You press Apply yourself."""
        t = self.drift_title
        if not t:
            return
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.tabs.setCurrentWidget(self.presets)
        self.presets.select(t)

    def fill_recent(self, menu: QMenu) -> None:
        """The tray's Recent sims, rebuilt each time the menu opens."""
        menu.clear()
        by_id = {t.id: t for t in self.titles}
        ids = [i for i in history.recent_titles(5) if i in by_id] or [i for i in self.recent_run if i in by_id][:5]
        for i in ids:
            t = by_id[i]
            sub = menu.addMenu(t.name)
            sub.addAction(QAction("Get ready", sub, triggered=lambda _=False, t=t: self.get_ready(t)))
            sub.addAction(QAction("Launch", sub, triggered=lambda _=False, t=t: self.routing.launch(t)))
        if not ids:
            menu.addAction(QAction("No sims played yet", menu, enabled=False))

    def get_ready(self, t) -> None:
        """Tray "Get ready for…": the launch checks and automatic fixes, for sims started from their own launcher."""
        start_job(self, lambda p: routing.get_ready(t, self.routing.paths.get(t.id, []), self.headset_name),
                  on_done=lambda r: self.notice.emit("\n".join(r) if isinstance(r, list) else f"Get ready failed: {r}"))

    def inject_hotkey(self) -> None:
        """The UEVR hotkey: inject into the game in front (anti-cheat and other refusals come back as text)."""
        start_job(self, lambda p: uevr.inject_foreground(), on_done=lambda r: self.notice.emit(f"UEVR: {r}"))

    # ---------- remember where the window was ----------

    def restore_place(self) -> None:
        geo = settings.load().get("window", "")
        if geo:
            from PySide6.QtCore import QByteArray
            self.restoreGeometry(QByteArray.fromBase64(geo.encode()))
        screen = self.screen().availableGeometry() if self.screen() else None
        if screen and not screen.intersects(self.frameGeometry()):  # a monitor that's gone: back to the middle
            self.resize(min(1280, screen.width()), min(820, screen.height()))
            self.move(screen.center() - self.rect().center())

    def save_place(self) -> None:
        try:
            settings.save(window=bytes(self.saveGeometry().toBase64()).decode())
        except OSError:
            pass

    def closeEvent(self, e) -> None:
        self.save_place()  # X hides the window to the tray
        super().closeEvent(e)

    # ---------- drag a profile zip onto the window ----------

    def dragEnterEvent(self, e) -> None:
        if any(u.toLocalFile().lower().endswith(".zip") for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        for u in e.mimeData().urls():
            if u.toLocalFile().lower().endswith(".zip"):
                self.tabs.setCurrentWidget(self.uevr)
                self.uevr.install_zip(Path(u.toLocalFile()), "")


def save_screenshots(win: MainWindow, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(win.tabs.count()):
        win.tabs.setCurrentIndex(i)
        page = win.tabs.widget(i)
        lst = getattr(page, "list", None)
        if isinstance(lst, QTableWidget) and lst.rowCount() > 1:
            lst.selectRow(1)
        QApplication.processEvents()
        win.grab().save(str(folder / f"{i + 1:02d}-{win.tabs.tabText(i).replace(' ', '-')}.png"))


def start_log() -> None:
    r"""The windowed .exe has no console, so errors go to %LOCALAPPDATA%\VRAutoConfig\app.log (kept short)."""
    if sys.stderr is not None and not getattr(sys, "frozen", False):
        return
    from .paths import data_dir
    p = data_dir() / "app.log"
    try:
        if p.exists() and p.stat().st_size > 1_000_000:
            p.replace(p.with_suffix(".old.log"))
        f = open(p, "a", encoding="utf-8", buffering=1)
    except OSError:
        return
    f.write(f"\n--- {APP_NAME} {__version__} started {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
    sys.stdout = sys.stderr = f


def main() -> int:
    start_log()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    if not startup.first_instance():  # one copy at a time: ask the first to come to the front
        sock = QLocalSocket()
        sock.connectToServer(startup.SERVER)
        if sock.waitForConnected(1000):
            sock.write(b"show")
            sock.waitForBytesWritten(1000)
        return 0
    app.setQuitOnLastWindowClosed(False)  # the tray keeps it running
    ico = resource_dir("app.ico")
    icon = QIcon(str(ico)) if ico.exists() else app.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
    app.setWindowIcon(icon)
    try:  # keep the Run key in step with the setting (installed .exe only)
        startup.set_autostart(bool(settings.load()["start_with_windows"]))
    except OSError:
        pass
    use_theme()
    apply_font(settings.load()["font_pt"])

    try:
        titles = catalog.load()
    except catalog.CatalogError as e:
        QMessageBox.critical(None, APP_NAME, f"The title catalog has a problem:\n\n{e}")
        return 1

    held = presets.restore_blockers(titles) if backup._pending_ids() else []
    recovered = ["A crash restore is waiting until these close (it runs at the next start): " + "; ".join(held)] \
        if held else backup.recover()
    q = quest.recover()
    if q:
        recovered.append(q)
    win = MainWindow(titles)

    def bring_to_front():
        win.showNormal()
        win.raise_()
        win.activateWindow()

    QLocalServer.removeServer(startup.SERVER)  # a stale one left by a crash
    server = QLocalServer(app)
    server.newConnection.connect(lambda: (server.nextPendingConnection(), bring_to_front()))
    server.listen(startup.SERVER)
    if recovered:
        QMessageBox.information(win, APP_NAME, "The app or a game closed unexpectedly last time, so its changes "
                                "were put back:\n\n" + "\n".join(recovered))

    if QSystemTrayIcon.isSystemTrayAvailable():
        tray = QSystemTrayIcon(icon, app)
        tray.setToolTip(APP_NAME)
        menu = QMenu()
        show = QAction("Open", menu, triggered=lambda: (win.show(), win.raise_(), win.activateWindow()))
        menu.addAction(show)
        recent = menu.addMenu("Recent")
        menu.aboutToShow.connect(lambda: win.fill_recent(recent))
        ready = menu.addMenu("Get ready for…")
        for t in titles:
            ready.addAction(QAction(t.name, ready, triggered=lambda _=False, t=t: win.get_ready(t)))
        menu.addAction(QAction("Quit", menu, triggered=app.quit))
        tray.setContextMenu(menu)
        tray.activated.connect(lambda reason: reason == QSystemTrayIcon.ActivationReason.Trigger and show.trigger())
        win.headset_changed.connect(lambda name: tray.setToolTip(f"{APP_NAME}: {name}"))
        win.notice.connect(lambda text: tray.showMessage(APP_NAME, text, icon, 5000))
        tray.messageClicked.connect(win.open_drift)
        tray.show()
        app._tray = tray
    else:
        app.setQuitOnLastWindowClosed(True)

    app.aboutToQuit.connect(win.save_place)
    app._hotkey, err = hotkey.install(app, win.inject_hotkey)
    app.aboutToQuit.connect(lambda: hotkey.uninstall(app, app._hotkey))
    if err:
        win.settings_page.hotkey_err.setText(f"✖ {err}")
    if "--tray" not in sys.argv or not QSystemTrayIcon.isSystemTrayAvailable():  # --tray: start hidden
        win.show()
    if os.environ.get("VRAC_SCREENSHOTS"):  # used to check the look: saves every tab as a picture, then quits
        QTimer.singleShot(12_000, lambda: (save_screenshots(win, Path(os.environ["VRAC_SCREENSHOTS"])), app.quit()))
    if os.environ.get("VRAC_SHOW_REPORT"):  # used by tests to load a sample report
        win.scan_page.show_report(Path(os.environ["VRAC_SHOW_REPORT"]))
    return app.exec()
