# VR Auto-Config — App Plan

Nov 28, 2026 · @Jcedwar61

## At a glance

VR Auto-Config is one Windows app that sits in your tray. You press Launch, or launch from Steam as usual. The app works out which headset you're wearing and sends the game to the right runtime. Then it applies that title's preset, injects UEVR for Unreal games, and logs frame times so auto-tune can improve the preset. Everything it changes is backed up and comes back with one click.

It covers your 13 VR sims, using the values in [VR Sim Settings — Crystal Light & Quest 3](https://claude.ai/artifact/ViJaVeFkPc8GK363AdSMaj). Any other VR game it finds gets the general layers (runtime, headset, driver). Unreal Engine games get UEVR on top.

*(The launch pipeline diagram, 8 steps and 2 decisions, is only in the online version of this doc.)*

If no headset is found, the launch stops there. UEVR is injected only into Unreal games without anti-cheat.

## Your requirements

Every want you've given, and how the app meets it.

| You asked for | How the app does it |
| --- | --- |
| A standalone app | A Windows tray app with a library window, separate from SimCoach |
| Both headsets | Crystal Light through Pimax Play. Quest 3 through Virtual Desktop over your Ethernet adapter, with no Meta software |
| Automatic headset detection | Checks the Crystal Light on USB and Pimax's service, and Quest 3 through the VD Streamer. Holds the launch if neither is connected |
| Presets for all of VR, plus auto-tune | Four layers of settings for any VR title, on top of a one-time system setup. Auto-tune adjusts headset resolution and refresh from frame-time logs |
| Settings for all your sims | 13 titles with researched starting values. NASCAR 25 is left out because it has no VR |
| OpenXR, OpenComposite and SteamVR | All three are installed and managed, and each title gets the one that works for it |
| The best runtime picked automatically | The system runtime follows your headset, and titles that need another one get it at launch. Never switched while a game is running, and any title can be locked |
| Pimax Play settings per title | The app writes Pimax Play's per-game settings if they're kept in a file it can edit. Otherwise it sets the global values just before launch |
| Crystal Light without Pimax Play | Not possible on Windows, so the app keeps Pimax Play in the background instead |
| UEVR: scan every drive, find and download profiles | One scanner for every fixed drive that sorts what it finds into sims, native VR games and UEVR candidates, plus a Find profile button and automatic pickup from your Downloads folder. Fully automatic download comes once a profile site provides a feed |
| Works with the UEVR Injector | Automatic injection through Chihuahua, using official UEVR builds, on the headset's OpenXR runtime |
| Built with ponytail | The smallest complete code: existing tools are reused, not rebuilt |
| Help when the CPU is the limit | A V-Cache setup check that fixes what it can, a guard that puts the Balanced power plan back after SteamVR changes it, a per-sim check of which cores it runs on, and CPU-first tuning steps |

## What the scanner finds

One scan of every fixed drive sorts your installed games into sims, native VR games and UEVR candidates. The first scan is a full one. After that it only rechecks folders that changed.

| Group | How it's recognised | What you see |
| --- | --- | --- |
| Sims | The 13 sims in the catalog, matched by Steam app ID or `.exe` name. Any other racing game with VR support joins the native VR group | Runtime, preset and Tuned chips |
| Native VR games | Steam's store data marks VR-only and VR-supported games, the same flags SteamDB shows as `OpenVrSupport` and `onlyvrsupport` and a "Launch in Steam VR Mode" option ([SteamDB example](https://steamdb.info/app/611670/config)). Games outside Steam are found through Pimax Play's game list, then by checking the folder for VR runtime files like `openvr_api.dll` or `openxr_loader.dll`. Those are marked *possible VR* until you confirm. VR tools like SteamVR and VD are left out | Runtime chip and the general preset layers |
| UEVR candidates | Unreal games, found by their shipping `.exe` and engine folders, with the engine version read from the `.exe` | A rating: **Ready** (compatible, with a profile), **Likely** (compatible, no profile yet), **Needs a nightly** (Unreal 5.5 or newer), **Native VR instead**, or **Blocked** (anti-cheat, or a locked Game Pass folder) |

- **Where it looks:** Steam libraries, including non-Steam games you've added to Steam, plus Epic, GOG, Xbox and Pimax Play's list. Then every fixed drive, for anything installed outside a launcher. You can also add a folder, or drop an `.exe` onto the window.
- **The UEVR ratings:** stable UEVR covers Unreal 4.8 to 5.4, so newer games are marked as needing a nightly build. A game with an official VR version is shown as native VR rather than as a UEVR candidate.
- **Steam's VR flags:** read from Steam's store data for each installed game and cached. Anything Steam doesn't mark falls back to the file check.
- **Light on your drives:** it reads folder and file names only, plus each Unreal game's `.exe` version. Windows and system folders are skipped, and results are cached.

## Runtime routing

The system-wide OpenXR runtime follows your headset: Pimax OpenXR while the Crystal Light is on, VDXR while the Quest 3 is. That covers games however they're started, whether from the app, Steam, Content Manager or iRacing's own UI. It also keeps Pimax features working, because Pimax Play only turns on OpenXR Quad Views when Pimax OpenXR is the active runtime ([Pimax](https://eu.pimax.com/blogs/blogs/how-to-use-pimax-openxr)).

The one exception is EA WRC on the Crystal Light, which may need SteamVR's OpenXR. The app switches the system setting before WRC starts and switches it back afterwards. A per-game `XR_RUNTIME_JSON` variable could do this without touching the system setting, since the OpenXR loader reads it before the registry ([Khronos forum](https://community.khronos.org/t/openxr-loader-how-to-select-runtime/108524/2)). But it only reaches games the app starts itself, so it waits until it's needed. Runtime file paths come from the registry's list of installed runtimes and are never hard-coded.

AC, ACC, rFactor 2 and DiRT Rally 2.0 each get OpenComposite's `openvr_api.dll` in their own folder, checked before every launch, so it works however the game is started. System-wide OpenComposite stays off, because it would break AMS2 and F1 25 on SteamVR. On first run, the app checks for it and switches it back, with a backup. `VR_OVERRIDE` stays an experiment until it's proven on Windows; the only evidence so far is from Linux ([AUR note](https://aur.archlinux.org/packages/opencomposite-git)).

| Title | Crystal Light | Quest 3 | Anti-cheat | How it's routed |
| --- | --- | --- | --- | --- |
| Assetto Corsa | OpenComposite → Pimax OpenXR | OpenComposite → VDXR | None | DLL in `system\x64`; still launched from Content Manager |
| ACC | OpenComposite → Pimax OpenXR | OpenComposite → VDXR | None | DLL in the game folder |
| Le Mans Ultimate | Built-in OpenComposite → Pimax OpenXR | Built-in OpenComposite → VDXR | Easy Anti-Cheat | Headset default; its DLL is never touched |
| Automobilista 2 | SteamVR (Pimax driver) | SteamVR through VD | None | SteamVR started for it |
| EA Sports WRC | Pimax OpenXR, else SteamVR's OpenXR | VDXR | EA Javelin | Started by the EA app, so an exception switches the system setting and switches it back after |
| RaceRoom | Native OpenXR | Native OpenXR | Check | Headset default |
| iRacing | Native OpenXR | Native OpenXR | Check | Headset default, so its own UI works |
| AC EVO | Native OpenXR | Native OpenXR | Check (online since 0.3) | Headset default |
| rFactor 2 | OpenComposite, SteamVR fallback | OpenComposite, SteamVR fallback | None | DLL in the game folder |
| DiRT Rally 2.0 | OpenComposite, SteamVR fallback | OpenComposite, SteamVR fallback | None | DLL in the game folder |
| F1 25 | SteamVR | SteamVR through VD | EA Javelin | Started by the EA app, never wrapped |
| BeamNG.drive | Native OpenXR (DX12 or Vulkan) | Native OpenXR | None | Headset default |
| Project Motor Racing | Detected on first launch | VD's SteamVR mode, then Steam Link (untested) | Check | VDXR isn't compatible yet |
| UEVR games | UEVR on OpenXR | UEVR on OpenXR | Blocked, unless it can be switched off for offline play | Headset default |

- **OpenXR layers:** the app lists every implicit OpenXR layer, such as OpenKneeboard, SimHub, Racelab, ReShade, OpenXR-MotionCompensation and XRFrameTools. It warns when one is known to crash a title: ReShade and MotionCompensation with WRC and BeamNG, and any layer in an anti-cheat title. XRFrameTools logging is on only during tuning runs. Switching a layer off for just one game ([Khronos loader spec](https://registry.khronos.org/OpenXR/specs/1.1/loader.html)) waits, because that also needs the app to start the game.
- **Re-check before launch:** Pimax Play and VD each have their own runtime setting and can change the system default, so the app checks it again right before every launch.
- **Quest 3:** OpenComposite and VDXR titles need the VD Streamer connected. AMS2 and F1 25 go through VD's SteamVR mode.
- **SteamVR:** it only starts for titles routed to it. OpenComposite's per-game DLL doesn't depend on `openvrpaths.vrpath`, which SteamVR rewrites.
- **Pimax Play version:** the app warns below 1.44.2 or 2.0.2, the versions that fixed Pimax OpenXR with OpenComposite.
- **OpenComposite's future:** a July 2026 NixOS wiki edit calls it unmaintained ([NixOS wiki](https://wiki.nixos.org/w/index.php?oldid=33742&title=VR)). The app pins a known-good build for each title and keeps the previous DLL.

## How it's built

The app is one Python codebase, and version 1 is just the tray app. A Steam launch wrapper and an admin helper are held back unless milestone 0 shows they're needed (see the ponytail pass). Admin jobs show one Windows prompt when they come up: switching the system runtime if Pimax Play or VD don't do it themselves, importing an NVIDIA profile, or writing into a game under Program Files.

| Part | Job | Reuses |
| --- | --- | --- |
| Detector | Finds the headset: the Crystal Light by its USB device and Pimax's service, the Quest 3 by the VD Streamer's process, then its connection. Also finds installed runtimes from the registry, games from launcher records plus a scan of every fixed drive, anti-cheat, other mods' DLLs, and other UEVR managers | The launchers' own records |
| Title catalog | One TOML file per title, which allows comments, so you can read and edit it. Checked at startup, with plain-English errors | Python's built-in TOML reader |
| Appliers | Change only the value of a known key, then re-read the file to confirm nothing else moved. That comparison doubles as the preview. Never touch telemetry, controls or force-feedback files | NVIDIA Profile Inspector, OpenComposite |
| Session runner | Runs the launch pipeline and keeps a restore-pending file |  |
| Launch wrapper | Later, only if needed: a small console program Steam runs as `vrlaunch.exe %command%`. It passes the game's arguments through untouched and waits for the game's child processes, so Steam's playtime and overlay keep working |  |
| Layer check | Lists implicit OpenXR layers and warns about ones known to crash a title | The approach of the OpenXR API Layers GUI |
| Auto-tune | Reads frame timing and picks the next step | XRFrameTools, SteamVR's frame timing, NVIDIA's GPU counters |
| VR mod manager | UEVR through Chihuahua's command line. Later, mods that install as a DLL in the game folder, like GTA V's R.E.A.L. | Chihuahua, UEVR |
| Backup store | A copy of every file and registry value before it changes, grouped by session |  |
| Interface | Tray icon, library window, notices | PySide6 |
| CPU guard | Runs the V-Cache setup check, puts Balanced back after SteamVR, watches which cores each sim uses, pins a sim only when Game Bar misses it | Windows power plans, Game Bar, AMD's chipset driver |

- **Crash safety:** a restore-pending file is written before any per-session change. If the app or a game crashes, the next start puts those changes back.
- **Steam launch options:** later, and only if needed: edited in Steam's `localconfig.vdf` only while Steam is fully closed, then read back to confirm.
- **Your data:** Tuned presets, journals and logs live in `%LOCALAPPDATA%\VRAutoConfig\`, and the logs rotate.
- **Packaging:** PyInstaller in one-folder mode with no compression packer. It starts faster and trips antivirus less than a single `.exe`. The app never injects anything itself; UEVR's files do that from their own folder.
- **Updates:** OpenComposite, XRFrameTools, Chihuahua and UEVR are only checked when you click, and each download's checksum is kept.
- **Self-checks:** your real config files are copied in as test files. A `selftest` command applies every preset to them and checks the result, and dry-run mode shows the changes without writing.
- **Toolkit:** PySide6 is the one big dependency, there because you asked for a fluid app.

## Presets and auto-tune

Every title has a Balanced preset for each headset, plus a Tuned preset that auto-tune writes. When you tune, you choose whether it favours clarity or smoothness. A preset is spread across four layers.

1. **Runtime:** which OpenXR or OpenVR path the game takes.
2. **Headset:** Pimax Play's per-game settings (refresh rate, render quality, foveation, smoothing, FOV crop), or the Virtual Desktop values to set in the headset.
3. **Driver:** an NVIDIA profile, only for titles that need their own, which today is just WRC. Everything else uses the global profile from setup.
4. **Game:** the title's own config files. This layer only exists for titles in the catalog. Any other VR game gets layers 1–3.

Game Mode, power plan, notifications and V-Cache placement are a one-time setup that the app checks and fixes, not part of each preset. The CPU section below covers it.

**How a tuning run works**

1. **Two kinds of test:** GPU steps use a replay, which draws the same scene every time. CPU steps need a live race start against AI at your usual grid size, because replays don't run AI or physics.
2. **Worst case for Balanced:** night, wet and a full grid, where the sim has them. A clarity-first tune can use a solo daytime run instead. Each Tuned preset records which condition it came from.
3. **Measure:** XRFrameTools for OpenXR titles, and SteamVR's own frame timing for AMS2 and F1 25, which XRFrameTools can't see. Where the log has no GPU time, the app uses frame interval plus NVIDIA's GPU load. That covers DirectX 12 and Vulkan titles like BeamNG and most UE5 games. The budget is 11.1 ms at 90Hz, 12.5 ms at 80Hz and 13.9 ms at 72Hz.
4. **Find the limit:** if the graphics card is the bottleneck, it lowers render quality in 0.05 steps, then the refresh rate. If the processor is, resolution won't help, so it moves on to the CPU steps in the next section, starting with which cores the sim is on. If there's headroom, it raises render quality. Changing in-game settings automatically comes later.
5. **Restart between steps:** Pimax render quality and most in-game settings only apply after a restart, so each step relaunches the game and waits for the headset to report ready.
6. **Stop:** when 99% of frames land at least 10% under budget, usually within 3–5 runs. F1 25 needs 15% because of its wobble bug. The result is saved as Tuned for that title and headset.
7. **Re-check:** after a game, driver or Pimax Play update, it offers a quick check run.

- **Quest 3:** the refresh steps are 90, then 80, then 72Hz. Fine steps use VDXR's own render-resolution percentage (95–105%), and coarse steps the VD quality preset. Both are set in the headset, so the app tells you the value and checks the result on the next run.
- **Crystal Light:** the app uses Pimax Play's own names: Render Quality, Fixed Foveated Rendering, OpenXR Quad Views, Smart Smoothing. Quad Views resets to Balanced when Pimax Play restarts, so the app sets it again at every launch.
- **UEVR games:** auto-tune adjusts UEVR's resolution scale.
- **Anti-cheat titles:** XRFrameTools loads inside the game, so these are tuned only offline, and only once the logger is confirmed safe for that title.

## Assetto Corsa: Content Manager, CSP and Pure

AC is always launched from Content Manager, so the app treats CM, Custom Shaders Patch and Pure as one stack. It detects all three every time CM starts, picks the best CSP version and post-processing filter for your PC, and sets CM's video, CSP and Pure settings for the headset in use. Exact values are in the settings doc's Assetto Corsa section.

### What it detects

| Part | How it's found | What it records |
| --- | --- | --- |
| Content Manager | Any `Content Manager.exe` on any drive (CM is portable), plus `%LOCALAPPDATA%\AcTools Content Manager` | Version, and which AC folder it points to |
| CSP | `dwrite.dll` and the `extension` folder in the AC root | Version from the line CSP writes at the top of its log; stable or preview. Until that log exists, AC settings wait for the first run |
| Pure | `extension\config-ext\Pure\pure_config.ini` in the AC root | Pure version, and whether Pure is the Weather FX selected in CM |
| PP filters | `system\cfg\ppfilters` in the AC root | Every installed filter, and which one CM has selected |
| Documents | `Documents\Assetto Corsa\cfg` | Whether OneDrive has moved it, a common cause of lost or reverted settings |

### Settings matched to your hardware

- **RTX 4080:** the NVIDIA-only VR features go on: CSP Single Pass Stereo and NVIDIA VRS, which needs a GTX 16 or RTX card and Single Pass Stereo. Balanced runs 4x MSAA; Sharp raises shadows and reflections.
- **7950X3D:** Single Pass Stereo also cuts CPU load, which matters in AC's big grids. CSP's Hyperthreading fix goes on (it's meant for CPUs with many cores). The CPU check from When the CPU is the limit confirms `acs.exe` runs on the V-Cache cores. Guides pin `acs.exe` to those cores with Process Lasso; the app does that only when the V-Cache driver isn't already steering it, never both.
- **Crystal Light:** Pimax OpenXR is the runtime OpenComposite talks to. CSP VRS is the only foveation, so Pimax Center Rendering is off and Quad Views stays off (it has no effect in AC). Pimax sharpness 0.4, with GPU upscaling off.
- **Quest 3:** VDXR is the runtime, and CSP's VRS detailed area is widened to Wide, the CSP VR guide's pick for Quest 3.
- **Every headset:** CM's frame limit and VSync off (the headset paces frames), Extra FX and post-process AA off (they don't work in VR), reflections never set to Static (it breaks Pure), and colour adjusted in Pure, not CM's saturation slider.

### Choosing the CSP version

The app recommends one version, and CM does the switch, since CM already installs and changes CSP versions with one click.

1. **Hard limits:** the version must have the VR features in your preset (NVIDIA VRS arrived in 0.1.78, the Hyperthreading fix in the 0.2.7 and 0.2.8 previews) and fall inside the CSP range your Pure version supports.
2. **Preference:** the newest stable build that passes, because stable is free and well tested. A preview is picked only if you already have it (installed, or a Patreon zip in Downloads) and the catalog lists a VR fix in it, or the test below shows it's faster.
3. **Test:** after a switch, the app runs the same replay test as before (GPU and CPU frame times, CSP log errors). If the new version is slower or logs errors, it says so and offers its backup of the old `dwrite.dll` and `extension` folder.
4. **No automatic downgrades:** online servers can require a CSP version or modules, so the app never recommends anything older than what you have unless you ask.

### Choosing the post-processing filter

1. **Candidates:** only the filters already in your `ppfilters` folder. The app never downloads one.
2. **Rules:** with Pure as the Weather FX, filters made for Pure come first, and VR-made filters before screen ones. PureVR is the default. A filter made only for Sol, or one that needs Extra FX, is marked risky.
3. **Cost:** only the top-ranked filter is timed on the replay test, since post-processing is one of AC's biggest VR costs. If it drops Balanced below the headset's frame rate, the next one is tried.
4. **Look:** the app can't judge looks. If you prefer another filter, pick it in CM and the app keeps it as your choice for that headset. Weather style stays Pure Gamma.

### Version-aware writing

- Every AC entry in the catalog names the part and the version range it's known to work on. Stable and preview CSP builds are tracked separately because previews carry features stable lacks.
- The app writes only keys that already exist in your files at your version. A renamed or removed key is skipped and listed, never added blindly.
- **Newer than the catalog:** the app shows what it would change and writes nothing unless you press **Apply anyway**, which writes only keys that still exist, after a backup. The next catalog update covers that version properly.
- **Older than the catalog:** only that version's keys, plus a note on which VR features you're missing and the version that adds them.
- **Pure vs CSP:** on a mismatch the app warns and leaves Pure alone.

### Where it writes, and where it never writes

- **CSP:** only your user settings in `Documents\Assetto Corsa\cfg\extension\`, never the defaults in `assettocorsa\extension\config`, which updates overwrite.
- **Pure:** only the VR keys in `pure_config.ini`. Pure's weather and look presets stay yours.
- **AC video (`video.ini`), including the PP filter:** written only while CM is closed, then re-read once CM opens. If CM puts its own values back, the app stops writing `video.ini` and saves a CM video preset per headset for you to pick instead.
- **VR mode:** CM rendering mode OpenVR plus the per-game OpenComposite DLL, re-checked after every AC update.
- **Never touched:** CM, CSP and Pure program files (CM does installs and switches; Pure installs with its own batch file), CSP Lua apps, car and track mods, and anything behind Patreon or Gumroad.

### Working alongside CM

- You keep launching from CM. The app applies the active headset's settings when CM starts, which is in time because CSP reads its settings when a session loads, and again if you swap headsets while CM is open.
- Changes you make in CM's settings pages win. The app reads them back after the session and keeps them as your override.
- When CM updates CSP or you install a new Pure, the next CM start triggers a re-check: valid keys are re-applied, the version and filter picks are re-run, and anything dropped shows in a tray notice.

### Backups, resets and self-checks

- Before any write: a copy of `cfg\extension`, `pure_config.ini` and `video.ini`. Before a CSP switch: a copy of `dwrite.dll` and the `extension` folder.
- **Restore** puts back the whole copy, like CSP's own reset (renaming `cfg\extension`), but returns your old settings instead of factory defaults.
- `selftest` fixtures: a stable CSP, a preview CSP, one newer than the catalog and one older; two Pure versions; a OneDrive-moved Documents folder. Each must produce the right picks and writes, and the newer one must write nothing.

**Ponytail pass on this section:** cut a key-mapping "Learn this version" tool (Apply anyway does the job), a live filter switcher in the headset (pick in CM instead), timing every installed filter (top pick first, the next only if it's too slow), a Pure LCS trial, CSP version cross-checks from its files, and Lite/full detection (back only if the Lite check finds hidden pages). Kept: backups before every write and CSP switch, the version limits, and no automatic downgrades.

## When the CPU is the limit

Your 7950X3D runs games best on the core group with the extra cache, and getting each sim there is the biggest CPU win. The app sets that up once, checks it every session, and only steps in for a sim when Windows gets it wrong. After that, auto-tune works through the in-game settings that load the CPU.

**Setup check, which fixes what it can with your OK**

- **Chipset driver:** the *AMD 3D V-Cache Performance Optimizer* device must show in Device Manager, and its `amd3dvcacheSvc` service must be running ([VRChat wiki](https://wiki.vrchat.com/wiki/AMD_X3D_Series_Processors)). If not, the app links AMD's chipset driver download.
- **Game Mode and Xbox Game Bar:** Game Mode on, and Game Bar installed and up to date.
- **Balanced power plan:** AMD's core parking only works on Balanced, and some owners found it doesn't kick in on High Performance ([summary of reports](https://windowsforum.com/news/amd-ryzen-dual-ccd-x3d-gaming-why-windows-balanced-power-plan-matters.449796/?amp=1)). The app switches to Balanced.
- **The cache cores:** the app asks Windows which cores share the large cache, rather than assuming which group it is.
- **BIOS:** if only 8 cores show up, a BIOS setting such as X3D Turbo Mode has turned one core group off, which a BIOS update can do. The app warns you.
- **RAM speed:** if your memory runs below 6000 MT/s, the EXPO profile is off in the BIOS. The app tells you, since it can't change the BIOS.
- **Major Windows updates:** these can bring back the other power plans, so the check runs again after one.

**Every session**

- **SteamVR guard:** SteamVR's startup can switch Windows to High Performance. If it does, the app switches back to Balanced as soon as SteamVR is up. That matters for AMS2 and F1 25.
- **Placement watch:** for the first minutes of a session, the app checks which cores the sim is busy on.
- **Game Bar first:** if a sim lands on the wrong cores, the app asks you once to mark it as a game in Game Bar, the method AMD intends.
- **Pinning as the fallback:** if a sim still lands on the wrong cores, the app pins just that sim to the cache cores at every launch. It never pins a sim Game Bar already handles. One tester found the 7950X3D does best with either Game Bar on and Balanced, or pinning and High Performance, but not the two mixed ([MSFS forum](https://forums.flightsimulator.com/t/msfs-and-process-lasso/340602?page=3)).

**Auto-tune's CPU steps**

When the frame logs show the processor is the limit, the app works through these in order, testing each before the next. It changes placement, refresh rate and reprojection itself. In version 1, it asks you to change the in-game settings, then tests the result.

1. **Placement:** a sim on the wrong cores looks CPU-limited, so this is always checked first.
2. **AI or visible cars:** the biggest in-game setting in ACC, LMU and AMS2.
3. **Mirrors:** virtual mirrors, or lower mirror quality and frame rate.
4. **Single-pass rendering:** checks it's on where the sim has it, CSP's Single Pass Stereo in AC and MVP in iRacing.
5. **Refresh rate:** 72Hz on the Crystal Light, and 80Hz then 72Hz on the Quest 3.
6. **Reprojection, last:** Pimax Smart Smoothing or VD's SSW, marked as a trade-off because it adds smearing.

Ponytail keeps this small: one placement check, one pin, one helper move, and no rules engine like Process Lasso's.

## VR mods: UEVR first

The app finds your Unreal games, offers the best way to play each one in VR, and runs UEVR through [Chihuahua](https://github.com/keton/chihuahua), an MIT-licensed auto-injector. Chihuahua has command-line options for the delay, the runtime and the UEVR build, and fetches UEVR from its official releases. UEVR itself can't be bundled, because its license is all rights reserved ([VR.org guide](https://vr.org/uevr)).

1. **Scan:** it finds Unreal games by their `-Win64-Shipping.exe` and engine folders on every fixed drive. Game Pass copies have a different `.exe` name and are kept apart. Copies locked inside `WindowsApps` are marked *can't inject*.
2. **Official VR versions:** if an official VR version of the game is installed, such as a Flat2VR Studios port, the scanner rates the game Native VR instead and offers no profile ([Road to VR](https://roadtovr.com/vr-porting-studio-flat2vr-announces-4-more-games-getting-official-vr-support/)).
3. **Find profiles:**
   - **Version 1:** a *Find profile* button for each game opens its page on uevr-profiles.com, PCVR Central, Nexus Mods or GitHub. The app picks the zip up from your Downloads folder once you've downloaded it, and you can also drag a zip onto the window.
   - **Later:** fully automatic download, once a profile site provides a feed or gives permission. uevr-profiles.com is hand-curated with no public API, so the app will ask its maintainer first.
   - **Flat2VR Discord:** an *Open thread* button, plus the same pickup from Downloads.
4. **Pick a variant:** a game can have several profiles, by author, motion controls or game version. The app lists them, shows each one's author, source and date, and remembers your pick.
5. **Inspect safely:** zips unpack into a quarantine folder first. Any path that escapes the folder is rejected, and so is any `.exe`, `.bat`, `.ps1` or `.vbs`. DLLs in `plugins\` and Lua in `scripts\` wait for your OK, and the app asks again if an update changes them.
6. **Install:** it backs up, then replaces the whole folder in `AppData\Roaming\UnrealVRMod\<exe name>`. It never merges into an old profile, never renames a zip, and never overwrites files another UEVR manager put there.
7. **UEVR build:** profiles don't state the build they need in a form the app can read, so the app records one per game. It uses the profile's notes when they say, otherwise marks it *unknown* and tries the latest nightly, with stable as the fallback. Builds are kept side by side.
8. **Launch and inject:** OpenXR by default, with OpenVR only as a fallback, since it needs SteamVR. Games that ship their own VR plugins get `-nohmd` and the VR plugin nullifier. Injection waits for the game window and for the CPU to settle. After a crash, the app raises the delay and retries once. A hotkey injects on demand.

- **Anti-cheat:** each title gets one of three states: none; can be switched off for offline play, which you opt into, and then the app launches the offline mode; or blocked.
- **Before injecting:** the app warns about HDR and about crash-prone overlays like RivaTuner, Razer and Overwolf.
- **Other VR mods, later:** the same manager gets a second kind of adapter for mods that install as a DLL in the game folder. First up is LukeRoss's R.E.A.L. mod for GTA V, story mode and offline only. REFramework for RE Engine games comes after. Teknoparrot and VRto3D stay out of the VR library.
- **Rai Pal:** an open-source manager that already detects games and runs UEVR ([Rai Pal](https://github.com/Raicuparta/rai-pal)). It has no export or VR detection, so it isn't used. Chihuahua handles injection.
- **Credit:** profiles are community work. The app never rehosts or edits a zip, and each profile links back to its author.

## Everyday use

Most days you just launch a game. The app does the rest and only speaks up when something needs you.

- **Tray icon:** shows the headset it sees (Crystal Light, Quest 3 or none). Click it for the library.
- **Library:** every VR title found, each with chips for its runtime, preset, Tuned status and VR mod. Each row has a Launch button.
- **Launching from Steam:** works the same, because presets are already in the files and the runtime already follows your headset.
- **Get ready for:** a tray action for sims you start from their own launchers, like iRacing or Content Manager. It applies everything before you click Drive there.
- **At launch:** a short notice such as *Crystal Light · LMU · Pimax OpenXR · Balanced*.
- **After a session:** one line, for example *held 90 fps on 99% of frames*. It also says if the sim ran on the wrong cores and what it did about it.
- **Quest 3 checks:** a warning when VD is on Wi-Fi or below its target bitrate. Before races over 90 minutes, a reminder to use a power pass-through adapter with a charger of at least 65 W.
- **Headset checklist:** the settings the app can't reach. For the Quest 3: a recenter key in each sim and VD's headset-side values. Boundary, autosleep and blocking dialogs are handled over ADB once that's confirmed on your headset. For the Crystal Light: Pimax Play settings it couldn't write.
- **Tune:** a guided test run that says what it's testing and what it changed.
- **Restore:** per title, or everything back to how it was before the app.
- **No pop-ups in the headset:** questions wait until you're out of the game.

## Safety, backups and restore

Nothing changes without a backup, and nothing changes while a game is running.

- **Backups:** every file and registry value is copied before it changes, and a restore-pending file covers the few per-session changes, so a crash never leaves things half-changed.
- **Existing keys only:** the app changes settings already in a file, and re-reads the file to confirm nothing else changed. A key a game update moved is skipped and reported.
- **Files it never touches:** telemetry, controls and force-feedback files, so SimHub, Racelab, SecondMonitor and SimCoach keep working. Car setups, save files and liveries are never touched either. The telemetry and controls files include `CustomPluginVariables.JSON`, `controller.json`, `keyboard.json`, ACC's `broadcasting.json` and iRacing's telemetry keys in `app.ini`.
- **Games closed:** config files are edited only with the game shut, since several sims overwrite them on exit. Content Manager owns AC's video settings, so the app writes through CM's presets or checks again right before `acs.exe` starts.
- **After updates:** before each launch, the app checks what game updates can undo, like AC's OpenComposite DLL, and fixes it.
- **Other mods' files:** before placing a DLL, the app lists the DLLs already in the game folder. It never overwrites one it doesn't know.
- **Anti-cheat titles:** nothing is injected and no game files are replaced. Routing uses the system runtime only.
- **Downloaded mod code:** profiles unpack into quarantine first. Executables are refused, and DLLs and scripts wait for your OK.
- **Antivirus:** if Windows Defender quarantines a UEVR or tool file, the app tells you which file and why.
- **Admin jobs:** nothing runs with admin rights in the background in version 1. Each admin job shows a Windows prompt and is logged.
- **Never mid-session:** runtimes and headset settings are never changed while a VR game is running.

## Ponytail review

Ponytail has run on this plan at all three of its levels. **Lite** names a smaller option for each part; that's the Why column below. **Full** asks three questions in order: does it need to exist, does a tool already do it, can it wait? **Ultra** questions anything the need doesn't justify. It cut eight extras nobody asked for, and leaves four calls to you. Nothing you asked for is cut.

| Part | In version 1 | Why |
| --- | --- | --- |
| Admin helper | **Cut.** The app checks whether Pimax Play and VD already switch the system runtime when their headset connects. If not, it asks once per headset swap | Both already have a runtime setting, and a privileged background task is the riskiest code in the plan |
| Steam wrapper | **Cut.** Presets are written ahead of time and the system runtime follows the headset, so a normal Steam launch already gets the right setup | Steam's launch-options file is fragile to edit, and EA titles can't be wrapped anyway |
| Per-game runtime variable | **Cut.** Only EA WRC on the Crystal Light needs another runtime, and the EA app starts it, so the variable can't reach it | Without the wrapper, the variable only works for games the app starts itself |
| Per-game layer switching | **Shrunk** to a layer check that warns about known crashes. XRFrameTools logs only during tuning | Switching layers per game also needs the app to start the game |
| Windows and CPU layer | **Moved** out of the presets into a one-time setup check that fixes what it can | None of it changes per title |
| NVIDIA profiles | **One global import** at setup. Only WRC gets its own profile | No other title has its own values |
| Auto-tune | **Headset resolution and refresh only.** CPU steps are suggested, and the app tests each one after you make it | One kind of setting gets most of the gain, with far less to break |
| Native VR detection | **Steam's store data,** with the file check as the fallback | A plain answer beats a file format Steam has changed before |
| Headset detection | **Process and connection checks only** | A test VR session only confirmed what the connection already shows |
| Session journal | **Shrunk** to the backup folder plus one *restore pending* file | Most changes are meant to stay |
| Mod adapter framework and Rai Pal | **Cut.** UEVR through Chihuahua only | No groundwork for later, and no two tools for one job |
| Profile fetching | A Find profile button plus pickup from your Downloads folder. Automatic download once a profile site provides a feed | No scraping without permission |
| GPU load | `nvidia-smi`, which comes with the driver | A tool you already have |
| SteamVR frame timing, GTA V | **Later,** at milestones 4b and 5b | Neither blocks the core job |
| Passive tuning, foreign-mod chips, the Defender exclusion offer, the *other VR mods* group, the *keep my overlays* switch, moving helper apps to other cores, removing other power plans, a separate official-ports lookup | **Cut by ultra** | Nobody asked for them and safety doesn't need them. Moving helpers also worked against Game Bar's core parking, the SteamVR guard already covers power plans, and the scanner rates installed official ports as Native VR |
| Zip quarantine, backups and restore, anti-cheat blocks, protecting telemetry and FFB files | **Never cut** | Safety |
| Scanning every drive, profile search and download, headset detection, runtime per title, Pimax per-title settings, presets, auto-tune, UEVR injection, the Quest helper, the CPU checks | **Kept** | You asked for each of them |

**Quest helper moved into version 1:** developer mode is already on in your Quest 3, so the app can use ADB, Google's Android debugging tool, which isn't Meta software. At the start of a session it turns off the boundary, blocking dialogs and autosleep, and turns them back on afterwards ([Meta scriptable testing](https://developers.meta.com/horizon/documentation/native/android/ts-scriptable-testing/)). Meta warns these stay off across reboots and can cause burn-in and battery drain, which is why the app always switches them back. It also reads the battery level before long races.

### Ultra: your calls

You decided these four on 28 November:

- **Presets:** Balanced plus Tuned, where you pick clarity or smoothness when tuning. The settings doc's Sharp and Smooth columns become the starting points for those two goals.
- **In-game settings:** all 13 sims, added one at a time, each checked on your PC first.
- **UEVR profiles:** a Find profile button and Downloads pickup in version 1. Fully automatic once a profile site provides a feed.
- **GTA V:** kept as milestone 5b.

### What the app touches, and what it could break

| Where | What changes |
| --- | --- |
| Windows | The power plan, the system OpenXR runtime (for WRC), NVIDIA's global profile and WRC's |
| Your user folders | Pimax Play's settings, the VD Streamer's settings if they're in a file, UEVR profiles, the app's own folder |
| Game folders | OpenComposite's DLL and settings file in AC, ACC, rFactor 2 and DR2. Each sim's graphics config. PMR's `game.xml` |
| Quest 3 | Boundary, autosleep and blocking dialogs, over ADB |
| Running sims | Core pinning, only when Game Bar misses a sim |

- **Online play in anti-cheat titles:** no file changes or injection there, and pinning only once it's checked.
- **The other headset's setup:** the runtime is checked again before every launch.
- **SimHub, Racelab and SimCoach:** telemetry, controls and FFB files are never touched.
- **Car setups, saves and liveries:** never touched.
- **The Quest's screen and battery:** its settings are always switched back, even after a crash.
- **Other mods' files:** unknown DLLs are never overwritten.
- **Your Meta Store PIN,** which the Quest helper needs: kept in Windows Credential Manager only, never in files or logs.
- **Uploads:** none. The app only downloads tools and profiles.

### Self-checks

Each part gets one small test, all run by `selftest`.

| Part | Check |
| --- | --- |
| Scanner | A fake drive with a Steam library, an Unreal game and a VR game. Each lands in the right group |
| Appliers | Every preset is applied to copies of your real config files, and only the target settings change |
| Routing | A dry run for each title prints its runtime, which must match the routing table |
| Auto-tune | Sample frame logs (GPU-limited, CPU-limited, headroom) each give the right next step |
| Zip quarantine | A crafted zip with a path escape and an `.exe` gets rejected |
| Restore | After a simulated crash mid-session, the next start puts every file back |
| CPU guard | A faked switch to High Performance gets put back to Balanced |
| Quest helper | After a session, reading the settings back shows boundary and autosleep on |

### Shortcuts, and when to upgrade them

Each shortcut carries a `shortcut:` comment in the code that names its limit.

| Shortcut | Its limit | Upgrade when |
| --- | --- | --- |
| Steam's store data for VR flags | Misses games no longer on the store | Many games show as *possible VR* |
| Auto-tune changes headset resolution and refresh only | Can't fix a CPU-limited sim on its own | The in-game config editors have proven reliable |
| A system runtime switch for WRC | Changes the runtime for everything while WRC runs | WRC can be launched through the app |
| Profiles through Find profile and Downloads pickup | One click per game to download | A profile site provides a feed |
| `nvidia-smi` for GPU load | Shows load over time, not timing for each frame | Single-frame spikes need explaining |
| Placement watch by load on each core | Can misread a sim that uses few threads | It flags a sim wrongly |
| Pinning at launch | A sim restarted by its own launcher loses the pin | That happens with one of your sims |

### Never cut

- **Checks on anything from outside:** profile zips, the title catalog, and checksums for downloaded tools.
- **Protection against losing data:** backups and the restore-pending file.
- **Security:** no admin process in the background, the anti-cheat blocks, and the Store PIN kept in Credential Manager.
- **Accessibility:** readable text with a size setting, full keyboard use, and notices that don't rely on colour alone.
- **What the hardware needs:** refresh-rate steps for each headset, the Quest's bitrate ceilings, Pimax Play version checks, and finding your CPU's cache cores.

## Build order

The first milestone only reads. Then three sims go end to end, one for each route, before the other ten are added. Each milestone ends with a check you can see on your PC.

| # | Milestone | Done when |
| --- | --- | --- |
| 0 | Discovery script, read-only | It saves your runtime paths, Pimax and VD settings locations, XRFrameTools logs and every sim's config files, and answers the checklist below |
| 1 | Scanner, headset detection, backups | It sorts every installed game on every drive into sims, native VR games and rated UEVR candidates, shows which headset is on, restores a test change, and finishes the CPU setup check or says what's left |
| 2 | Routing for AC, iRacing and AMS2 | One OpenComposite sim, one native OpenXR sim and one SteamVR sim each reach the right headset from the app, from Steam and from their own launchers, and AC's Content Manager, CSP and Pure versions are detected correctly |
| 3 | All 13 sims, all five preset layers | The Quest helper switches its settings over ADB and back. Balanced is applied everywhere and visible in each game and in Pimax Play, and `selftest` passes |
| 4 | Auto-tune for OpenXR titles | LMU on the Crystal Light gets a Tuned preset within 5 runs, and a sim running on the wrong cores gets caught and fixed |
| 4b | Auto-tune for SteamVR titles | AMS2 is measured through SteamVR's own timing |
| 5 | UEVR through Chihuahua | One of your Unreal games gets its profile and injects without you opening the injector |
| 5b | GTA V | GTA V story mode launches in VR from the library |
| 6 | Polish | Tray notices, update checks and the restore screen work end to end |

## To verify on your PC

These need your PC connected before any code is written. Each one decides how a part gets built.

- [ ] Pimax OpenXR as the system runtime, with WRC's per-title exception to SteamVR's OpenXR, behaves as planned
- [ ] VDXR registers as the active runtime, whether it stays after VD disconnects, and where its runtime file lives
- [ ] Where Pimax Play stores per-game Render Quality, FFR and Quad Views. Pimax's guides only show `config.json` being edited to add games, so this is unconfirmed
- [ ] The Pimax runtime keeps working with the Pimax Play window closed, and which Pimax changes need a headset or service restart
- [ ] How to detect each headset: the Crystal Light's USB IDs and Pimax service, and the VD Streamer's process, log and connection
- [ ] Whether the VD Streamer's own settings (codec, encoder options, preferred runtime) live in a file the app can set
- [ ] Whether OpenComposite is switched on system-wide right now (it gets switched off, with a backup)
- [ ] `VR_OVERRIDE` on Windows, as an experiment
- [ ] AC's OpenComposite hand-tracking crash on the Crystal Light: fixed by Pimax Play 2.0.2, or is there a setting to turn hand tracking off
- [ ] Steam's `localconfig.vdf` can be edited safely with Steam closed
- [ ] Where XRFrameTools keeps its logs, whether the app can read them without the Convert to CSV step, and which of your titles report GPU time
- [ ] Anti-cheat status for iRacing, AC EVO, RaceRoom and Project Motor Racing, and whether XRFrameTools or VDXR load under LMU's Easy Anti-Cheat
- [ ] Each sim's real config paths and keys, and which LMU files mix graphics with controls
- [ ] UEVR's resolution-scale key in `config.txt`
- [ ] Permission or a feed from uevr-profiles.com

* [ ] The Quest helper works on your normal account. Meta's page describes a single test user and your Store PIN
* [ ] ADB reaches the Quest over the network through your Ethernet adapter, since its USB-C port is taken. Meta's page only covers USB

- [ ] Reading each Unreal game's engine version from its `.exe` works on your games
- [ ] Steam's store data reports VR support for your installed games

* [ ] Which core group has the large cache on your CPU, and whether Game Bar recognises each of your sims as a game
* [ ] Whether SteamVR switches your power plan with the Crystal Light and with VD, given there are no base stations, and whether switching plans needs admin
* [ ] Your RAM's running speed, which shows whether EXPO is on
* [ ] Whether pinning a sim to the cache cores is safe under LMU's and iRacing's anti-cheat

**Assetto Corsa stack**

- [ ] Which settings pages and CSP version options CM Lite hides, if any
- [ ] Whether CM rewrites `video.ini` or CSP settings when it starts or launches a session
- [ ] Where CM keeps its Video and CSP presets, and their format
- [ ] Whether CM installs a CSP preview from a zip dropped on it
- [ ] Where Pure records its version, and which CSP versions each Pure release supports
- [ ] Where CM stores the selected PP filter, and whether filters state the Pure version they need
- [ ] Whether your CSP build has its own OpenXR output (no guide mentions one, so OpenComposite stays the plan)

## Expert review

Fifteen reviewers checked the draft, each from their own field. The last six joined for the Assetto Corsa stack. These are the biggest changes each one made.

| Reviewer | Biggest change |
| --- | --- |
| VR runtimes | The system runtime follows the headset. OpenComposite goes in by per-game DLL. Layers are switched off per game, never globally |
| Sim racing | Telemetry, controls and FFB files are off limits. Replays are for GPU steps only. Balanced is tuned for night, wet and a full grid. Passive tuning suggested, later cut by ponytail |
| App programming | The admin helper has one job. Steam wrapper, crash journal, TOML catalog, one-folder build. Milestone 0 and a 3-sim slice first |
| VR modding | Room for GTA V and REFramework mods. Zip hardening. Frame timing gaps on DirectX 12 and Vulkan covered |
| Pimax and Pimax Play | Pimax OpenXR must be the system runtime for Quad Views. Version warnings. Quad Views is set again at every launch |
| Quest 3 | An 80Hz step. Battery and proximity-sensor checks. An optional ADB helper for headset settings |
| Virtual Desktop | PC-side and headset-side settings split apart. VDXR's resolution percentage as the fine step. The Streamer must be connected |
| UEVR | Chihuahua's command line instead of new injection code. Builds pinned per game. Smarter injection timing and the VR plugin nullifier |
| Flat2VR | Official VR ports shown first. Authors credited. Permission before scraping. Profile variants |
| Content Manager | CM stays the launcher and does every CSP install and switch. Settings go in when CM starts, and CM presets are the fallback if CM rewrites video.ini |
| Custom Shaders Patch | Version ranges per key, stable and preview tracked apart, feature floors (VRS 0.1.78, Hyperthreading fix 0.2.7/0.2.8 preview), no automatic downgrades, Learn this version for new builds |
| Pure | Your Pure version limits the CSP pick. PureVR filter, Pure Gamma, white reference guessing off, reflections never Static. Only VR keys are touched |
| AC VR performance | One foveation method only, CSP VRS, so Quad Views and Pimax Center Rendering are off in AC. Filters are timed before one is picked |
| NVIDIA GPU | Single Pass Stereo and VRS on because the 4080 supports them. Driver-profile tweaks such as forcing ReBar left out |
| AMD X3D CPU | acs.exe checked on the V-Cache cores. Pinning only when the V-Cache driver isn't already steering it, never both |

**Claims the panel corrected:**

- *VD's settings all live on the headset.* Only partly true: the codec and encoder options are set in the PC Streamer.
- *XRFrameTools logs GPU time for every game.* Only for DirectX 11 titles, and it can't see SteamVR-only games at all.
- *A per-game variable stops SteamVR rewriting its default.* It doesn't stop it, it just goes around it.
- *Profiles say which UEVR build they need.* Not in a form an app can read, so builds are pinned per game.
- *uevr-profiles.com can simply be searched.* It's hand-curated with no public API, so the app asks permission first.

## Sources

Some of these were opened by the review panel rather than by me.

- [VR Sim Settings — Crystal Light & Quest 3](https://claude.ai/artifact/ViJaVeFkPc8GK363AdSMaj), the companion settings doc and its sources
- [OpenXR loader: how to select a runtime](https://community.khronos.org/t/openxr-loader-how-to-select-runtime/108524/2), Khronos forum
- [OpenXR loader specification](https://registry.khronos.org/OpenXR/specs/1.1/loader.html), Khronos
- [opencomposite-git package notes](https://aur.archlinux.org/packages/opencomposite-git), AUR
- [NixOS wiki VR page, July 2026 revision](https://wiki.nixos.org/w/index.php?oldid=33742&title=VR)
- [How to use Pimax OpenXR](https://eu.pimax.com/blogs/blogs/how-to-use-pimax-openxr), Pimax
- [XRFrameTools](https://github.com/fredemmott/XRFrameTools), GitHub
- [How to use UEVR](https://vr.org/uevr), VR.org
- [Chihuahua](https://github.com/keton/chihuahua), GitHub
- [Rai Pal](https://github.com/Raicuparta/rai-pal), GitHub
- [Flat2VR announces more official VR ports](https://roadtovr.com/vr-porting-studio-flat2vr-announces-4-more-games-getting-official-vr-support/), Road to VR
- [PCVR Central mods catalog](https://pcvrcentral.com/mods?sort=rated&view=recently-added)
- [UEVR official site](https://uevr.io/)

* [AMD X3D series processors](https://wiki.vrchat.com/wiki/AMD_X3D_Series_Processors), VRChat wiki
* [Why the Balanced power plan matters for dual-CCD X3D](https://windowsforum.com/news/amd-ryzen-dual-ccd-x3d-gaming-why-windows-balanced-power-plan-matters.449796/?amp=1), Windows Forum
* [MSFS and Process Lasso](https://forums.flightsimulator.com/t/msfs-and-process-lasso/340602?page=3), MSFS forums
* [Meta Quest scriptable testing](https://developers.meta.com/horizon/documentation/native/android/ts-scriptable-testing/), Meta
