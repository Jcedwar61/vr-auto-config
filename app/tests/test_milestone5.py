"""Milestone 5: UEVR profile quarantine, install, Downloads pickup, builds and Chihuahua (all mocked)."""
import hashlib
import io
import json
import os
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from vrautoconfig import backup, tools, uevr


def make_zip(path: Path, files: dict, links: tuple = ()) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
        for name in links:
            info = zipfile.ZipInfo(name)
            info.external_attr = (0o120777 << 16)
            zf.writestr(info, "../../evil")
    return path


PROFILE = {"Game-Win64-Shipping/config.txt": "VR_RenderingMethod=0\n",
           "Game-Win64-Shipping/cvars_standard.txt": "r.x=1\n",
           "Game-Win64-Shipping/README.txt": "Made for the UEVR nightly 1012.\n"}


@pytest.mark.parametrize("bad, why", [
    ({"../../escape.txt": "x"}, "outside"),
    ({"/abs/config.txt": "x"}, "outside"),
    ({"C:/Windows/config.txt": "x"}, "outside"),
    ({"config.txt": "x", "sub/..\\..\\x.txt": "x"}, "outside"),
    ({"config.txt": "x", "run.exe": "MZ"}, "program"),
    ({"config.txt": "x", "install.bat": "x"}, "program"),
    ({"config.txt": "x", "fix.ps1": "x"}, "program"),
    ({"config.txt": "x", "go.vbs": "x"}, "program"),
    ({"config.txt": "x", "hook.dll": "MZ"}, "outside plugins"),
    ({"config.txt": "x", "plugins/x.lua": "x"}, "outside scripts"),
])
def test_quarantine_rejects_crafted_zips(tmp_path, bad, why):
    z = make_zip(tmp_path / "bad.zip", bad)
    q = uevr.quarantine(z)
    assert q.rejected and why in q.rejected
    assert not q.folder
    assert not (tmp_path.parent / "escape.txt").exists()


def test_quarantine_rejects_links(tmp_path):
    q = uevr.quarantine(make_zip(tmp_path / "link.zip", {"config.txt": "x"}, links=("scripts/link.lua",)))
    assert "link" in q.rejected


def test_dlls_and_lua_wait_for_ok_and_are_asked_again_when_changed(tmp_path):
    files = dict(PROFILE, **{"Game-Win64-Shipping/plugins/hud.dll": "MZ1", "Game-Win64-Shipping/scripts/fix.lua": "a"})
    q = uevr.quarantine(make_zip(tmp_path / "p.zip", files))
    assert not q.rejected and set(q.waiting) == {"plugins/hud.dll", "scripts/fix.lua"}
    assert "config.txt" in q.files  # the outer folder was stripped
    with pytest.raises(PermissionError):
        uevr.install(q, "Game-Win64-Shipping", "Game")
    uevr.approve("Game-Win64-Shipping", q)
    assert uevr.needs_ok("Game-Win64-Shipping", q) == {}
    files["Game-Win64-Shipping/scripts/fix.lua"] = "changed"
    q2 = uevr.quarantine(make_zip(tmp_path / "p2.zip", files))
    assert set(uevr.needs_ok("Game-Win64-Shipping", q2)) == {"scripts/fix.lua"}


def test_install_replaces_whole_folder_with_backup_and_restore(tmp_path):
    stem = "Game-Win64-Shipping"
    target = uevr.profiles_root() / stem
    q1 = uevr.quarantine(make_zip(tmp_path / "v1.zip", dict(PROFILE, **{f"{stem}/old_only.txt": "old"})))
    uevr.install(q1, stem, "Game")
    assert (target / "old_only.txt").exists() and uevr.installed_info(stem)["zip"] == "v1.zip"
    q2 = uevr.quarantine(make_zip(tmp_path / "v2.zip", {f"{stem}/config.txt": "VR_RenderingMethod=1\n"}))
    msg = uevr.install(q2, stem, "Game")
    assert "backed up" in msg
    assert not (target / "old_only.txt").exists()  # replaced, never merged
    assert (target / "config.txt").read_text() == "VR_RenderingMethod=1\n"
    assert (tmp_path / "v1.zip").exists() and (tmp_path / "v2.zip").exists()  # zips untouched
    log = backup.restore_many(backup.for_title("Game")[:1])
    assert (target / "old_only.txt").exists() and "VR_RenderingMethod=0" in (target / "config.txt").read_text()
    assert log


def test_a_folder_the_app_didnt_install_needs_your_ok(tmp_path):
    stem = "Other-Win64-Shipping"
    mine = uevr.profiles_root() / stem
    mine.mkdir(parents=True)
    (mine / "config.txt").write_text("mine\n")
    q = uevr.quarantine(make_zip(tmp_path / "o.zip", {"config.txt": "theirs\n"}))
    with pytest.raises(uevr.ForeignProfile):
        uevr.install(q, stem, "Other")
    assert (mine / "config.txt").read_text() == "mine\n"
    uevr.install(q, stem, "Other", replace_foreign=True)
    assert (mine / "config.txt").read_text() == "theirs\n"


def test_build_record_from_profile_notes(tmp_path):
    stem = "Game-Win64-Shipping"
    uevr.install(uevr.quarantine(make_zip(tmp_path / "n.zip", PROFILE)), stem, "Game")
    assert uevr.build_for(stem) == {"delay": 20, "build": "Nightly", "known": True}
    plain = uevr.quarantine(make_zip(tmp_path / "plain.zip", {"config.txt": "x"}))
    uevr.install(plain, "Plain-Win64-Shipping", "Plain")
    assert uevr.build_for("Plain-Win64-Shipping")["known"] is False


def test_downloads_pickup_matches_games(tmp_path):
    dl = tmp_path / "Downloads"
    dl.mkdir()
    make_zip(dl / "Hogwarts Legacy UEVR profile v2.zip", {"HogwartsLegacy/config.txt": "x"})
    make_zip(dl / "random.zip", {"photo.jpg": "x"})
    make_zip(dl / "unknown_profile.zip", {"config.txt": "x"})
    old = make_zip(dl / "HogwartsLegacy-old.zip", {"config.txt": "x"})
    t = time.time() - 90 * 86400
    os.utime(old, (t, t))
    found = uevr.pickup([("Hogwarts Legacy", "HogwartsLegacy")], dl)
    names = {z.name: m for z, m in found}
    assert names == {"Hogwarts Legacy UEVR profile v2.zip": "HogwartsLegacy", "unknown_profile.zip": ""}


def test_search_urls():
    u = uevr.search_urls("Hogwarts Legacy")
    assert set(u) == {"uevr-profiles.com", "PCVR Central", "Nexus Mods", "GitHub"}
    assert all("Hogwarts+Legacy" in v for v in u.values())


def test_anti_cheat_games_stay_blocked():
    f = SimpleNamespace(name="Shooter", rating="Blocked", reason="Anti-cheat: EasyAntiCheat", anti_cheat=["EasyAntiCheat"],
                        exe="C:/g/Shooter-Win64-Shipping.exe", path="C:/g", steam_app_id=1)
    with pytest.raises(PermissionError, match="never injected"):
        uevr.launch(f, run=lambda *a, **k: pytest.fail("ran"), chihuahua="chihuahua.exe")


def test_chihuahua_command_and_crash_retry(tmp_path):
    f = SimpleNamespace(name="Game", rating="Likely", reason="", anti_cheat=[], exe=str(tmp_path / "Game-Win64-Shipping.exe"),
                        path=str(tmp_path), steam_app_id=123)
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        return SimpleNamespace(returncode=1 if len(calls) == 1 else 0)

    msg = uevr.launch(f, run=run, chihuahua="C:/tools/chihuahua.exe")
    assert calls[0] == ["C:/tools/chihuahua.exe", f.exe, "--delay", "20", "--runtime", "OpenXR", "--uevr-build",
                        "Nightly", "--launch-cmd", "steam://rungameid/123"]
    assert calls[1][3] == "35" and "Injected" in msg  # delay raised once after the crash
    assert uevr.build_for("Game-Win64-Shipping")["delay"] == 35
    (tmp_path / "Engine/Plugins/Runtime/OpenXR").mkdir(parents=True)
    assert "-nohmd" in uevr.command("c.exe", f.exe, 20, "Release", nohmd=uevr.has_own_vr_plugin(f.path))


def test_nightly_falls_back_to_stable(tmp_path):
    f = SimpleNamespace(name="G", rating="Likely", reason="", anti_cheat=[], exe=str(tmp_path / "G-Win64-Shipping.exe"),
                        path=str(tmp_path), steam_app_id=0)
    builds = []

    def run(cmd, **kw):
        builds.append(cmd[cmd.index("--uevr-build") + 1])
        return SimpleNamespace(returncode=0 if builds[-1] == "Release" else 1)

    assert "Release" in uevr.launch(f, run=run, chihuahua="c.exe")
    assert builds == ["Nightly", "Nightly", "Release"]
    assert uevr.build_for("G-Win64-Shipping")["build"] == "Release"


def test_overlay_and_hdr_warnings():
    w = uevr.warnings({"rtss", "overwolf", "explorer"})
    assert any("RivaTuner" in x for x in w) and any("Overwolf" in x for x in w) and any("HDR" in x for x in w)


# ---------- downloads, mocked: nothing touches the network ----------

def chihuahua_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("chihuahua/chihuahua.exe", b"MZ fake chihuahua")
        zf.writestr("chihuahua/LICENSE", "MIT")
    return buf.getvalue()


def release(data: bytes, digest: str | None):
    return {"tag_name": "v0.4.1", "published_at": "2026-06-23T00:00:00Z", "html_url": "https://github.com/keton/chihuahua/releases/tag/v0.4.1",
            "assets": [{"name": "chihuahua.zip", "browser_download_url": "https://example.invalid/chihuahua.zip",
                        "digest": f"sha256:{digest}" if digest else None}]}


def test_chihuahua_download_checks_github_digest_and_keeps_checksums():
    data = chihuahua_zip()
    good = hashlib.sha256(data).hexdigest()
    msg = tools.download_chihuahua(fetch=lambda url: release(data, good), get=lambda url: data)
    assert "matches GitHub" in msg
    exe = tools.chihuahua_exe()
    assert Path(exe).read_bytes() == b"MZ fake chihuahua"
    rec = tools.chihuahua_record()
    assert rec["zip_sha256"] == good and rec["version"] == "v0.4.1"
    Path(exe).write_bytes(b"tampered")
    with pytest.raises(RuntimeError, match="changed"):
        tools.chihuahua_exe()


def test_chihuahua_download_refuses_a_bad_checksum():
    data = chihuahua_zip()
    with pytest.raises(RuntimeError, match="checksum"):
        tools.download_chihuahua(fetch=lambda url: release(data, "0" * 64), get=lambda url: data)
    assert tools.chihuahua_record() is None


def test_chihuahua_download_refuses_an_escaping_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../../chihuahua.exe", b"MZ")
    data = buf.getvalue()
    with pytest.raises(tools.UnsafeZip):
        tools.download_chihuahua(fetch=lambda url: release(data, None), get=lambda url: data)


def test_update_checks_are_mocked_and_plain():
    data = chihuahua_zip()
    assert "latest is v0.4.1" in tools.check("Chihuahua", fetch=lambda url: release(data, None))
    tools.download_chihuahua(fetch=lambda url: release(data, None), get=lambda url: data)
    assert "up to date" in tools.check("Chihuahua", fetch=lambda url: release(data, None))
    gl = {"commit": {"short_id": "abc123", "committed_date": "2026-07-01T00:00:00Z"}}
    assert "abc123" in tools.check("OpenComposite", fetch=lambda url: gl)
    assert "couldn't check" in tools.check("XRFrameTools", fetch=lambda url: (_ for _ in ()).throw(OSError("offline")))
