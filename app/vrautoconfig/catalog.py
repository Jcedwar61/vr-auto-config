"""The title catalog: one TOML file per sim in catalog/. Checked at startup."""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .paths import resource_dir

ANTI_CHEAT = {"none", "check", "blocked", "offline-ok"}
RUNTIMES = {"opencomposite", "headset-default", "steamvr"}
# Files and keys a preset may never touch: controls, FFB, telemetry, setups, saves, liveries.
FORBIDDEN_FILE = re.compile(r"controller|keyboard|controls|direct input|ffb|telemetry|broadcasting|"
                            r"custompluginvariables|setup|savegame|livery|liveries|\.svm$|^app\.ini$|motec", re.I)
FORBIDDEN_KEY = re.compile(r"udp|telemetry|motion_platform|ffb|force.?feedback|broadcast", re.I)


class CatalogError(Exception):
    pass


@dataclass(frozen=True)
class Title:
    id: str
    name: str
    steam_app_id: int
    folder_names: tuple[str, ...]
    exe_names: tuple[str, ...]
    anti_cheat: str
    runtime: str
    extra: dict = field(default_factory=dict, compare=False, hash=False)


def _check(fid: str, data: dict) -> Title:
    def need(key, typ):
        if key not in data:
            raise CatalogError(f"{fid}.toml is missing '{key}'.")
        if not isinstance(data[key], typ):
            raise CatalogError(f"{fid}.toml: '{key}' should be a {typ.__name__}.")
        return data[key]

    t = Title(
        id=fid,
        name=need("name", str),
        steam_app_id=need("steam_app_id", int),
        folder_names=tuple(need("folder_names", list)),
        exe_names=tuple(need("exe_names", list)),
        anti_cheat=need("anti_cheat", str),
        runtime=need("runtime", str),
        extra={k: v for k, v in data.items() if k not in {
            "name", "steam_app_id", "folder_names", "exe_names", "anti_cheat", "runtime"}},
    )
    if t.anti_cheat not in ANTI_CHEAT:
        raise CatalogError(f"{fid}.toml: anti_cheat '{t.anti_cheat}' should be one of {sorted(ANTI_CHEAT)}.")
    if t.runtime not in RUNTIMES:
        raise CatalogError(f"{fid}.toml: runtime '{t.runtime}' should be one of {sorted(RUNTIMES)}.")
    files = data.get("files", {})
    for s in data.get("settings", []):
        if "file" not in s or "key" not in s or not any(k in s for k in ("value", "crystal", "quest")):
            raise CatalogError(f"{fid}.toml: each [[settings]] needs file, key and a value.")
        name = files.get(s["file"], s["file"]).replace("\\", "/").rsplit("/", 1)[-1]
        if FORBIDDEN_FILE.search(name) or FORBIDDEN_KEY.search(s["key"]):
            raise CatalogError(f"{fid}.toml: {name} / {s['key']} is a controls, FFB, telemetry or save "
                               "setting, which the app never touches.")
    if not t.folder_names and not t.exe_names and not t.steam_app_id:
        raise CatalogError(f"{fid}.toml has no way to find the game (no folder, exe or Steam app ID).")
    return t


def load(folder: Path | None = None) -> list[Title]:
    folder = folder or resource_dir("catalog")
    titles = []
    for f in sorted(folder.glob("*.toml")):
        try:
            data = tomllib.loads(f.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as e:
            raise CatalogError(f"{f.name} can't be read: {e}") from e
        titles.append(_check(f.stem, data))
    if not titles:
        raise CatalogError(f"No catalog files found in {folder}.")
    return titles
