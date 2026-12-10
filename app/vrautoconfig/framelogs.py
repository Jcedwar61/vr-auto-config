"""Frame-time logs for auto-tune: XRFrameTools, SteamVR frame timing and nvidia-smi GPU load.

Every reader returns a FrameLog: one row per frame (or per averaged row), times in milliseconds.
Readers only read. The one thing that runs is XRFrameTools' own binlog-to-csv tool, which
writes its CSV into the app's own folder.

XRFrameTools format (from its source on GitHub, Nov 2026, src/lib/CSVWriter.cpp and MainWindow.cpp):
- Logs: %LOCALAPPDATA%\\XRFrameTools\\Logs\\*.XRFTBinLog (binary). "Convert to CSV" in its window,
  or `binlog-to-csv --output out.csv in.XRFTBinLog`, makes a CSV with a UTF-8 BOM and headers like
  "Frame Interval (µs)", "App CPU (µs)", "Render CPU (µs)", "Render GPU (µs)". Each row may average
  several frames ("Count" column).
- Render GPU is only filled for DirectX 11 titles; elsewhere it's 0 or empty.

SteamVR format: an ASSUMPTION. SteamVR's frame timing window has no documented file export.
The reader takes a CSV or JSON whose fields are SteamVR's Compositor_FrameTiming names
(m_flClientFrameIntervalMs, m_flTotalRenderGpuMs, m_flPreSubmitGpuMs, m_flCompositorRenderCpuMs,
m_nNumMisPresented ...), with or without the m_fl/m_n prefix, which is what tools that dump
GetFrameTimings() write. shortcut: check this against a real export on the dev PC.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import winapi
from .paths import data_dir


@dataclass
class FrameLog:
    source: str                       # "XRFrameTools", "SteamVR", ...
    path: str
    interval: list[float] = field(default_factory=list)   # ms between frames
    gpu: list[float] = field(default_factory=list)        # ms of GPU work per frame (empty if unknown)
    cpu: list[float] = field(default_factory=list)        # ms of game CPU work per frame (empty if unknown)
    weight: list[int] = field(default_factory=list)       # frames each row stands for
    gpu_load: list[float] = field(default_factory=list)   # % from nvidia-smi, if it was logged
    notes: list[str] = field(default_factory=list)

    @property
    def frames(self) -> int:
        return sum(self.weight) if self.weight else len(self.interval)


def _num(v) -> float | None:
    try:
        f = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return f if f == f else None  # NaN -> None


def _norm(h: str) -> str:
    return re.sub(r"[^a-z0-9]", "", h.lower().replace("µs", "us").replace("μs", "us"))


# ---------- XRFrameTools ----------

def xrft_logs_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", "")) / "XRFrameTools" / "Logs"


def read_xrframetools_csv(path: Path) -> FrameLog:
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        raise ValueError(f"{Path(path).name} is empty.")
    head = [_norm(h) for h in rows[0]]

    def col(*names):
        for n in names:
            if n in head:
                return head.index(n)
        return None

    i_int = col("frameintervalus")
    if i_int is None:
        raise ValueError(f"{Path(path).name} isn't an XRFrameTools CSV (no 'Frame Interval (µs)' column).")
    i_app, i_rcpu, i_gpu, i_n = col("appcpuus"), col("rendercpuus"), col("rendergpuus"), col("count")
    log = FrameLog("XRFrameTools", str(path))
    gpu_seen = False
    for r in rows[1:]:
        if len(r) <= i_int:
            continue
        iv = _num(r[i_int])
        if not iv:
            continue
        get = lambda i: (_num(r[i]) or 0.0) if i is not None and i < len(r) else 0.0
        log.interval.append(iv / 1000)
        log.cpu.append((get(i_app) + get(i_rcpu)) / 1000)
        g = get(i_gpu)
        gpu_seen = gpu_seen or g > 0
        log.gpu.append(g / 1000)
        log.weight.append(max(1, int(get(i_n) or 1)))
    if not gpu_seen:
        log.gpu = []
        log.notes.append("No GPU time in this log (XRFrameTools only has it for DirectX 11 titles), "
                         "so GPU load from nvidia-smi is used instead.")
    if not any(log.cpu):
        log.cpu = []
    return log


def find_binlog_to_csv() -> str:
    cands = [shutil.which("binlog-to-csv") or ""]
    for base in (os.environ.get("ProgramFiles", ""), os.environ.get("LOCALAPPDATA", "") + "\\Programs"):
        if base:
            cands.append(os.path.join(base, "XRFrameTools", "binlog-to-csv.exe"))
    return next((c for c in cands if c and os.path.isfile(c)), "")


def newest_xrframetools(folder: Path | None = None, since: float = 0.0, converter: str | None = None) -> FrameLog | None:
    """The newest XRFrameTools log. A CSV next to it is used if there is one; otherwise the
    binary log is converted with XRFrameTools' own binlog-to-csv into the app's folder."""
    folder = folder or xrft_logs_dir()
    if not folder.is_dir():
        return None
    logs = [p for p in folder.glob("*") if p.suffix.lower() in (".xrftbinlog", ".csv") and p.stat().st_mtime >= since]
    if not logs:
        return None
    newest = max(logs, key=lambda p: p.stat().st_mtime)
    if newest.suffix.lower() == ".csv":
        return read_xrframetools_csv(newest)
    side = newest.with_suffix(".csv")
    if side.exists():
        return read_xrframetools_csv(side)
    tool = find_binlog_to_csv() if converter is None else converter
    if not tool:
        raise FileNotFoundError(f"{newest.name} is a binary log. Open XRFrameTools and use 'Convert log "
                                "files to CSV', then press Read newest log again.")
    out = data_dir() / "tune" / "csv" / (newest.stem + ".csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([tool, "--output", str(out), str(newest)], check=True, capture_output=True,
                   timeout=120, creationflags=winapi.NO_WINDOW)
    return read_xrframetools_csv(out)


# ---------- SteamVR frame timing (format is an assumption, see the top of this file) ----------

_SVR = {"interval": ("clientframeintervalms", "flclientframeintervalms", "mflclientframeintervalms"),
        "gpu": ("totalrendergpums", "fltotalrendergpums", "mfltotalrendergpums"),
        "pregpu": ("presubmitgpums", "mflpresubmitgpums"),
        "cpu": ("clientcpums", "appcpums", "mflclientcpums", "submitframems", "mflsubmitframems")}


def read_steamvr(path: Path) -> FrameLog:
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig", errors="replace")
    if text.lstrip().startswith(("[", "{")):
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("frames") or data.get("timings") or data.get("FrameTimings") or [data]
        recs = [{_norm(k): v for k, v in d.items()} for d in data if isinstance(d, dict)]
    else:
        rd = csv.DictReader(io.StringIO(text))
        recs = [{_norm(k or ""): v for k, v in r.items()} for r in rd]

    def pick(rec, name):
        for k in _SVR[name]:
            if k in rec:
                return _num(rec[k])
        return None

    log = FrameLog("SteamVR", str(p))
    for rec in recs:
        iv = pick(rec, "interval")
        if not iv:
            continue
        log.interval.append(iv)
        g = pick(rec, "gpu") or pick(rec, "pregpu")
        if g is not None:
            log.gpu.append(g)
        c = pick(rec, "cpu")
        if c is not None:
            log.cpu.append(c)
        log.weight.append(1)
    if not log.interval:
        raise ValueError(f"{p.name} has no SteamVR frame timing (no ClientFrameIntervalMs field).")
    if len(log.gpu) != len(log.interval):
        log.gpu = []
    if len(log.cpu) != len(log.interval):
        log.cpu = []
    log.notes.append("SteamVR timing format is an assumption until it's checked against a real export.")
    return log


# ---------- nvidia-smi GPU load ----------
# shortcut: nvidia-smi gives load over time, not per-frame timing. Upgrade when single-frame spikes need explaining.

NVSMI_ARGS = ["--query-gpu=timestamp,utilization.gpu", "--format=csv,noheader,nounits", "-lms", "500"]


def nvidia_smi() -> str:
    for c in (shutil.which("nvidia-smi") or "", r"C:\Windows\System32\nvidia-smi.exe"):
        if c and os.path.isfile(c):
            return c
    return ""


def read_nvidia_smi(path: Path) -> list[float]:
    """GPU load % from `nvidia-smi --query-gpu=timestamp,utilization.gpu --format=csv[,noheader,nounits]`."""
    out = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        parts = [x.strip() for x in line.split(",")]
        if len(parts) >= 2:
            v = _num(parts[-1].rstrip("% "))
            if v is not None:
                out.append(v)
    return out


class GpuLogger:
    """Runs nvidia-smi only while a tuning run is going, writing to the app's folder."""

    def __init__(self):
        self.proc: subprocess.Popen | None = None
        self.path: Path | None = None

    def start(self) -> str:
        exe = nvidia_smi()
        if not exe:
            return "nvidia-smi wasn't found (it comes with the NVIDIA driver)."
        import time
        self.path = data_dir() / "tune" / "gpu" / time.strftime("gpu-%Y%m%d-%H%M%S.csv")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.proc = subprocess.Popen([exe, *NVSMI_ARGS, "-f", str(self.path)], creationflags=winapi.NO_WINDOW,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return "Logging GPU load."

    def stop(self) -> list[float]:
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.proc = None
        return read_nvidia_smi(self.path) if self.path and self.path.exists() else []


# ---------- XRFrameTools logging switch (HKCU, backed up) ----------

XRFT_KEY = r"HKCU\Software\Fred Emmott\XRFrameTools"


def xrft_logging_for(seconds: int, session=None) -> str:
    """Turn XRFrameTools' logging on for a while (BinaryLoggingEnabledUntil = Unix time it ends).
    It's on only during tuning runs, as the plan says. Backed up first."""
    import time
    if not winapi.IS_WINDOWS:
        return "Windows only."
    if session:
        session.backup_reg(XRFT_KEY, "BinaryLoggingEnabledUntil")
    wr = winapi.winreg
    hive, sub = winapi._hive(XRFT_KEY)
    with wr.CreateKeyEx(hive, sub, 0, wr.KEY_SET_VALUE) as k:
        wr.SetValueEx(k, "BinaryLoggingEnabledUntil", 0, wr.REG_QWORD, int(time.time()) + seconds)
    return f"XRFrameTools logging is on for {seconds // 60} minutes, then it switches itself off."
