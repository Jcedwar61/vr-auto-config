# VR Auto-Config

A Windows 11 tray app that sets up PC VR sim racing for you. It finds your sims, routes each one to the right VR runtime, applies tested graphics presets (with a backup first), and tunes them from real frame-timing logs until they hold your headset's refresh rate.

Built for the **Pimax Crystal Light** (Pimax Play) and **Meta Quest 3** (Virtual Desktop), with an NVIDIA RTX GPU and an AMD dual-CCD X3D CPU in mind.

**[Download the latest installer](https://github.com/Jcedwar61/vr-auto-config/releases/latest)**

## Features

- **PC scan:** a read-only report of headsets, OpenXR/OpenVR runtimes, API layers, sims and their settings files. It changes nothing.
- **Library:** finds games on every fixed drive plus Steam, Epic and GOG, sorted into sims, native VR games and UEVR candidates, with Launch buttons.
- **Routing:** picks SteamVR, Pimax OpenXR, VDXR or OpenComposite per game, and places OpenComposite where it's needed (AC, ACC, rF2, DR2).
- **Presets:** a researched Balanced preset for every supported sim, covering Pimax Play's per-game file and the game's own config files. Each one shows a preview, backs up first and checks that only the target keys changed.
- **Auto-tune:** reads XRFrameTools and SteamVR frame timings plus GPU load, then steps render quality or game settings up or down.
- **CPU check:** keeps sims on the V-Cache cores of a 7950X3D-class CPU (power plan, Game Mode, Game Bar, AMD chipset driver), pinning only as a fallback.
- **UEVR helper:** finds and safely installs UEVR profiles (zips are checked in quarantine first), with an inject hotkey (Ctrl+Alt+U).
- **Backups and Restore:** every change is backed up. Restore one game or everything, with crash recovery.
- **Tray:** "Get ready for…" and recent sims, notices when a game resets your settings, update checks for OpenComposite, XRFrameTools, Chihuahua and UEVR, a session History tab, and settings export/import.
- Dark mode, adjustable text size and full keyboard use.

## Supported sims

Assetto Corsa, Assetto Corsa Competizione, Assetto Corsa EVO, Automobilista 2, BeamNG.drive, DiRT Rally 2.0, EA Sports WRC, F1 25, iRacing, Le Mans Ultimate, Project Motor Racing, RaceRoom Racing Experience and rFactor 2. GTA V (R.E.A.L. VR mod, story mode only) is opt-in.

## Install

1. Download `VRAutoConfig-Setup-<version>.exe` from [Releases](https://github.com/Jcedwar61/vr-auto-config/releases).
2. Run it. It installs for your user only, so there's no admin prompt. The installer isn't code-signed, so Windows SmartScreen may warn: click *More info*, then *Run anyway*.
3. The app starts in the tray. Closing the window hides it to the tray; Quit is in the tray menu.

## Safety

- Nothing is changed until you press Apply or Fix, and every change is backed up first.
- Games with anti-cheat that blocks injected DLLs (for example iRacing's Easy Anti-Cheat) are never given OpenComposite or mods.
- The Quest Store PIN, if you enter one, is kept in Windows Credential Manager and scrubbed from logs and errors.
- Logs and reports stay on your PC in `%LOCALAPPDATA%\VRAutoConfig\`.

## Build from source

Needs Windows 11, Python 3.11 or newer and Inno Setup 6:

```
winget install Python.Python.3.12
winget install JRSoftware.InnoSetup
packaging\build.cmd
```

`build.cmd` runs the tests, builds the app with PyInstaller (one folder), then makes `dist\VRAutoConfig-Setup-<version>.exe`.

To run from source: `pip install -r requirements.txt`, then `python -m vrautoconfig` from the `app` folder. Run the tests with `python -m pytest -q app\tests`.

## Layout

- `app/vrautoconfig/`: the app (PySide6). `catalog/` holds one TOML file per sim; `resources/discovery.ps1` is the PC scan.
- `app/tests/`: the test suite.
- `packaging/`: build script and Inno Setup installer script.
- `docs/`: the app plan and the researched VR settings for each sim.

See [CHANGELOG.md](CHANGELOG.md) for what changed in each version.

## License

[MIT](LICENSE)
