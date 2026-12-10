from pathlib import Path

import pytest

from vrautoconfig import backup, catalog, headset, scanner

TITLES = catalog.load()


def test_catalog_has_13_sims():
    assert len(TITLES) == 13
    assert {t.anti_cheat for t in TITLES} <= catalog.ANTI_CHEAT


def test_catalog_errors_are_plain(tmp_path):
    (tmp_path / "bad.toml").write_text('name = "X"\n', encoding="utf-8")
    with pytest.raises(catalog.CatalogError, match="missing 'steam_app_id'"):
        catalog.load(tmp_path)


def _acf(lib: Path, appid: int, name: str, folder: str) -> Path:
    (lib / "steamapps").mkdir(parents=True, exist_ok=True)
    (lib / "steamapps" / f"appmanifest_{appid}.acf").write_text(
        f'"AppState"\n{{\n\t"appid"\t\t"{appid}"\n\t"name"\t\t"{name}"\n\t"installdir"\t\t"{folder}"\n}}\n',
        encoding="utf-8")
    game = lib / "steamapps" / "common" / folder
    game.mkdir(parents=True, exist_ok=True)
    return game


def _unreal(root: Path, project: str, version: str, wide=False) -> Path:
    exe = root / project / "Binaries" / "Win64" / f"{project}-Win64-Shipping.exe"
    exe.parent.mkdir(parents=True)
    tag = f"++UE{version[0]}+Release-{version}"
    exe.write_bytes(b"MZ" + b"\0" * 5000 + (tag.encode("utf-16-le") if wide else tag.encode()) + b"\0" * 100)
    return exe


@pytest.fixture
def fake_pc(tmp_path):
    """A fake drive with a Steam library, Unreal games and VR games."""
    steam = tmp_path / "Steam"
    lib2 = tmp_path / "D" / "SteamLibrary"
    (steam / "steamapps").mkdir(parents=True)
    (steam / "steamapps" / "libraryfolders.vdf").write_text(
        '"libraryfolders"\n{\n "0"\n {\n  "path"  "%s"\n }\n "1"\n {\n  "path"  "%s"\n }\n}\n'
        % (str(steam).replace("\\", "\\\\"), str(lib2).replace("\\", "\\\\")), encoding="utf-8")
    acc = _acf(steam, 805550, "Assetto Corsa Competizione", "Assetto Corsa Competizione")
    _unreal(acc, "AC2", "4.26")  # a sim built on Unreal must stay a sim
    lmu = _acf(lib2, 2399420, "Le Mans Ultimate", "Le Mans Ultimate")
    (lmu / "EasyAntiCheat").mkdir()
    _acf(lib2, 555, "Half Life VR", "HLVR")
    _acf(lib2, 250820, "SteamVR", "SteamVR")
    hog = _acf(lib2, 777, "Hogwarts Thing", "Hogwarts")
    _unreal(hog, "Phoenix", "4.27", wide=True)
    new = _acf(lib2, 778, "New Unreal", "NewUnreal")
    _unreal(new, "NewGame", "5.5")
    ac = _acf(lib2, 779, "Shooter", "Shooter")
    _unreal(ac, "Shoot", "5.1")
    (ac / "EasyAntiCheat").mkdir()
    # games outside any launcher
    drive = tmp_path / "E"
    _unreal(drive / "Games" / "Indie", "Indie", "5.3")
    vr = drive / "Games" / "VRThing"
    (vr / "plugins").mkdir(parents=True)
    (vr / "VRThing.exe").write_bytes(b"MZ")
    (vr / "plugins" / "openxr_loader.dll").write_bytes(b"MZ")
    (drive / "Games" / "FlatGame").mkdir(parents=True)
    (drive / "Games" / "FlatGame" / "flat.exe").write_bytes(b"MZ")
    (drive / "Windows" / "System32").mkdir(parents=True)
    _unreal(drive / "Windows", "Hidden", "4.20")  # system folders are skipped
    return steam, drive


def fetch_stub(appid):
    return {555: ["Single-player", "VR Only"], 777: ["Single-player"], 778: [], 779: ["Online PvP"]}.get(appid, [])


def test_scanner_sorts_games(fake_pc, tmp_path, data_dir):
    steam, drive = fake_pc
    profiles = tmp_path / "roaming" / "UnrealVRMod" / "Phoenix-Win64-Shipping"
    profiles.mkdir(parents=True)
    games = scanner.steam_games(str(steam))
    r = scanner.scan(TITLES, drives=[str(drive)], games=games, fetch=fetch_stub)

    assert [f.name for f in r.sims] == ["Assetto Corsa Competizione", "Le Mans Ultimate"]
    assert "EasyAntiCheat" in r.sims[1].anti_cheat
    assert {f.name: f.vr for f in r.native_vr} == {"Half Life VR": "vr-only", "VRThing": "possible"}
    rated = {f.name: (f.rating, f.engine) for f in r.uevr}
    assert rated == {
        "Hogwarts Thing": ("Ready", "4.27"),
        "New Unreal": ("Needs a nightly", "5.5"),
        "Shooter": ("Blocked", "5.1"),
        "Indie": ("Likely", "5.3"),
    }
    assert r.other_count == 0  # flat games outside launchers are not listed at all
    assert "Assetto Corsa" in r.missing_sims
    assert (data_dir / "last-scan.json").exists()


def test_scanner_cache_is_used(fake_pc, data_dir):
    steam, drive = fake_pc
    games = scanner.steam_games(str(steam))
    scanner.scan(TITLES, drives=[], games=games, fetch=fetch_stub)
    calls = []
    scanner.scan(TITLES, drives=[], games=games, fetch=lambda a: calls.append(a) or [])
    assert calls == []  # Steam flags came from the cache


def test_drive_walk_finds_game_roots(tmp_path):
    # Seen on the real PC: DLLs and exes deep inside a game, and the Steam client itself
    for f in ["WRC/WRC/Binaries/Win64/WRC.exe", "WRC/Engine/Binaries/ThirdParty/OpenXR/win64/openxr_loader.dll",
              "BS/Beat Saber.exe", "BS/Beat Saber_Data/Plugins/x86_64/openvr_api.dll",
              "Steam/steam.exe", "Steam/openvr_api.dll", "Steam/bin/cef/openvr_api.dll"]:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_bytes(b"")
    hits = scanner.walk_drives([str(tmp_path)], {"wrc.exe"})
    assert sorted((Path(g.path).name, g.name) for g in hits) == [("BS", "Beat Saber"), ("WRC", "WRC")]


def test_offline_steam_is_retried_later(fake_pc):
    steam, _ = fake_pc
    r = scanner.scan(TITLES, drives=[], games=scanner.steam_games(str(steam)), fetch=lambda a: None)
    assert r.notes  # told to retry
    assert "Half Life VR" not in {f.name for f in r.native_vr}


def test_headset_detection():
    assert headset.detect(usb=["Pimax Crystal Light"], procs={"piservice"}, runtime=r"C:\Pimax\PiOpenXR_64.json").name == "Crystal Light"
    q = headset.detect(usb=[], procs={"virtualdesktop.streamer"}, runtime=r"C:\VD\OpenXR\virtualdesktop-openxr.json")
    assert q.name == "Quest 3"
    none = headset.detect(usb=[], procs={"virtualdesktop.streamer"}, runtime=r"C:\Pimax\PiOpenXR_64.json")
    assert none.name == "No headset" and any("untested" in d for d in none.details)


def test_backup_self_test_restores():
    ok, log = backup.self_test()
    assert ok, log
    assert backup.sessions()[0].restored


def test_crash_recovery(tmp_path):
    f = tmp_path / "game.ini"
    f.write_text("a=1", encoding="utf-8")
    s = backup.start("session")
    s.backup_file(f)
    backup.mark_pending(s)
    f.write_text("a=2", encoding="utf-8")
    # the app crashes here; next start:
    log = backup.recover()
    assert f.read_text(encoding="utf-8") == "a=1" and log
    assert backup.recover() == []  # only once
