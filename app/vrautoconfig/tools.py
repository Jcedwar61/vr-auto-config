"""Outside tools: update checks (only when you click) and Chihuahua's download (only when you click).

- OpenComposite, XRFrameTools, Chihuahua and UEVR are checked against their release pages.
- Only Chihuahua is downloaded by the app. XRFrameTools installs system-wide, so you install it
  yourself; OpenComposite stays the build you pick; Chihuahua fetches UEVR's official builds itself.
- Every download is checked: GitHub's own sha256 digest when the release lists one, and the
  file's sha256 is kept so the next launch can see it hasn't changed.
- Zips unpack with path-escape checks (shared with the UEVR quarantine).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from typing import Callable

from . import __version__, winapi
from .paths import data_dir

UA = {"User-Agent": f"VRAutoConfig/{__version__}", "Accept": "application/vnd.github+json"}

TOOLS = {
    "Chihuahua": {"repo": "keton/chihuahua", "asset": "chihuahua.zip", "page": "https://github.com/keton/chihuahua/releases"},
    "UEVR": {"repo": "praydog/UEVR", "page": "https://github.com/praydog/UEVR/releases"},
    "UEVR nightly": {"repo": "praydog/UEVR-nightly", "page": "https://github.com/praydog/UEVR-nightly/releases"},
    "XRFrameTools": {"repo": "fredemmott/XRFrameTools", "page": "https://github.com/fredemmott/XRFrameTools/releases"},
    "OpenComposite": {"gitlab": "znixian%2FOpenOVR", "branch": "openxr",
                      "page": "https://gitlab.com/znixian/OpenOVR/-/tree/openxr"},
}


def fetch_json(url: str):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_bytes(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA["User-Agent"]}), timeout=60) as r:
        return r.read(200 * 2**20 + 1)


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------- safe zip unpacking ----------

class UnsafeZip(Exception):
    pass


def safe_name(name: str) -> PurePosixPath:
    """The member's path inside the folder, or UnsafeZip if it would land outside it."""
    n = name.replace("\\", "/")
    p = PurePosixPath(n)
    if n.startswith("/") or (len(n) > 1 and n[1] == ":") or any(part == ".." for part in p.parts) or not p.parts:
        raise UnsafeZip(f"'{name}' points outside the folder")
    return p


def is_link(info: zipfile.ZipInfo) -> bool:
    return stat.S_ISLNK(info.external_attr >> 16)


def extract(zf: zipfile.ZipFile, dest: Path, max_bytes: int = 500 * 2**20, max_files: int = 5000) -> list[str]:
    infos = zf.infolist()
    if len(infos) > max_files:
        raise UnsafeZip(f"too many files ({len(infos)})")
    if sum(i.file_size for i in infos) > max_bytes:
        raise UnsafeZip("it unpacks to more than 500 MB")
    out = []
    for i in infos:
        rel = safe_name(i.filename)
        if is_link(i):
            raise UnsafeZip(f"'{i.filename}' is a link")
        target = dest.joinpath(*rel.parts)
        if not str(target.resolve()).startswith(str(dest.resolve())):
            raise UnsafeZip(f"'{i.filename}' points outside the folder")
        if i.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(i) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst)
        out.append(str(rel))
    return out


# ---------- update checks ----------

def latest(name: str, fetch: Callable = fetch_json) -> dict:
    """{"version", "page", "date", "assets": [{"name", "url", "sha256"}]}. One web request, on click."""
    t = TOOLS[name]
    if "gitlab" in t:
        b = fetch(f"https://gitlab.com/api/v4/projects/{t['gitlab']}/repository/branches/{t['branch']}")
        c = b.get("commit", {})
        return {"version": c.get("short_id", "?"), "date": c.get("committed_date", "")[:10], "page": t["page"], "assets": []}
    r = fetch(f"https://api.github.com/repos/{t['repo']}/releases/latest")
    assets = [{"name": a.get("name", ""), "url": a.get("browser_download_url", ""),
               "sha256": (a.get("digest") or "").removeprefix("sha256:")} for a in r.get("assets", [])]
    return {"version": r.get("tag_name", "?"), "date": (r.get("published_at") or "")[:10],
            "page": r.get("html_url") or t["page"], "assets": assets}


def installed(name: str) -> str:
    if name == "Chihuahua":
        rec = chihuahua_record()
        return rec.get("version", "") if rec else ""
    if name == "OpenComposite":
        from . import opencomposite
        src = opencomposite.pinned_dir() / "source.txt"
        return src.read_text(encoding="utf-8").splitlines()[0] if src.exists() else ""
    if name == "XRFrameTools":
        for root in (r"HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall",
                     r"HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall"):
            for sub in winapi.reg_subkeys(root):
                v = winapi.reg_values(f"{root}\\{sub}")
                if "xrframetools" in str(v.get("DisplayName", "")).lower():
                    return str(v.get("DisplayVersion", "installed"))
        return ""
    return "whatever Chihuahua downloads at launch" if name.startswith("UEVR") else ""


def check(name: str, fetch: Callable = fetch_json) -> str:
    have = installed(name)
    try:
        new = latest(name, fetch)
    except Exception as e:
        return f"{name}: couldn't check ({e})."
    when = f" ({new['date']})" if new["date"] else ""
    if have and new["version"] in have:
        return f"{name}: up to date, {new['version']}{when}."
    return f"{name}: latest is {new['version']}{when}" + (f"; you have {have}." if have else ".") + f" {new['page']}"


# ---------- Chihuahua (MIT): download on click, checksum kept ----------

def tools_dir() -> Path:
    d = data_dir() / "tools"
    d.mkdir(parents=True, exist_ok=True)
    return d


def chihuahua_record() -> dict | None:
    try:
        return json.loads((tools_dir() / "chihuahua.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def download_chihuahua(fetch: Callable = fetch_json, get: Callable = fetch_bytes) -> str:
    rel = latest("Chihuahua", fetch)
    asset = next((a for a in rel["assets"] if a["name"].lower() == TOOLS["Chihuahua"]["asset"]), None)
    if not asset:
        raise RuntimeError(f"Chihuahua's latest release ({rel['version']}) has no {TOOLS['Chihuahua']['asset']}.")
    data = get(asset["url"])
    if len(data) > 200 * 2**20:
        raise RuntimeError("The download is far bigger than Chihuahua should be, so it was thrown away.")
    digest = sha256_bytes(data)
    if asset["sha256"] and asset["sha256"].lower() != digest:
        raise RuntimeError("The download's checksum doesn't match GitHub's, so it was thrown away.")
    work = Path(tempfile.mkdtemp(prefix="vrac-dl-"))
    try:
        zpath = work / "chihuahua.zip"
        zpath.write_bytes(data)
        unpack = work / "unpacked"
        unpack.mkdir()
        with zipfile.ZipFile(zpath) as zf:
            extract(zf, unpack)
        exe = next(unpack.rglob("chihuahua.exe"), None)
        if not exe:
            raise RuntimeError("The download has no chihuahua.exe in it.")
        dest = tools_dir() / "chihuahua" / rel["version"]
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(exe.parent, dest)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    files = {str(p.relative_to(dest)): sha256_file(p) for p in dest.rglob("*") if p.is_file()}
    rec = {"version": rel["version"], "url": asset["url"], "zip_sha256": digest,
           "github_digest": bool(asset["sha256"]), "exe": str(dest / "chihuahua.exe"), "files": files}
    (tools_dir() / "chihuahua.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
    how = "matches GitHub's checksum" if asset["sha256"] else "GitHub listed no checksum, so its sha256 is kept to check later"
    return f"Chihuahua {rel['version']} downloaded ({how})."


def chihuahua_exe() -> str:
    """The downloaded chihuahua.exe, only if its files still match the kept checksums."""
    rec = chihuahua_record()
    if not rec:
        raise FileNotFoundError("Chihuahua isn't downloaded yet. Press Get Chihuahua first.")
    base = Path(rec["exe"]).parent
    for rel, digest in rec["files"].items():
        p = base / rel
        if not p.exists() or sha256_file(p) != digest:
            raise RuntimeError(f"{p} has changed since it was downloaded. Press Get Chihuahua to fetch it again.")
    return rec["exe"]


def open_page(url: str) -> None:
    if winapi.IS_WINDOWS:
        os.startfile(url)  # type: ignore[attr-defined]
    else:
        import webbrowser
        webbrowser.open(url)
