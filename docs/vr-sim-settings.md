# VR Sim Settings — Crystal Light & Quest 3

Nov 28, 2026 · @Jcedwar61

## How to use this

Every value here is a starting point for an RTX 4080 and 7950X3D. Auto-tune will push each one up or down until the game holds your refresh rate. The app ships the Balanced column. Sharp and Smooth are where auto-tune starts when you choose to favour clarity or smoothness.

- **Balanced:** the values in the tables.

- **Sharp:** raise render resolution one step (Pimax Play +0.1, or one Virtual Desktop preset up), plus each sim's Sharp column.

- **Smooth:** drop to 72Hz first, plus each sim's Smooth column.

- **One foveation system at a time:** use either Pimax Play's or the game's, never both stacked.

- **Test the worst case:** full grid, night or rain, at your busiest track. A setting that holds there holds everywhere.

## Crystal Light: Pimax Play baseline

Run every sim through Pimax OpenXR at 90Hz and 0.85 render quality. Per-game overrides in the sections below take priority. Values come from a [Crystal Light settings guide by GPU tier](https://simracingcockpit.gg/pimax-settings-tool/), which keeps 4080-class cards at 90Hz.

| Setting (Pimax Play)         | Balanced     | Sharp        | Smooth       |
|------------------------------|--------------|--------------|--------------|
| OpenXR runtime (General tab) | Pimax OpenXR | Pimax OpenXR | Pimax OpenXR |
| Refresh rate                 | 90Hz         | 90Hz         | 72Hz         |
| Render quality               | 0.85         | 0.95         | 0.85         |
| Sharpening                   | 0.25         | 0.25         | 0.25         |
| Smart Smoothing              | Off          | Off          | Off          |
| 90Hz Upscale                 | Off          | Off          | Off          |
| GPU upscaling                | None         | None         | None         |
| Foveated rendering           | Per game     | Per game     | Per game     |

- Pimax's own [iRacing guide](https://pimax.com/blogs/highlights/iracing-pimax-crystal-light-performance-fps-optimization-guide) holds 90Hz at 0.75 on a 4070 Super, helped by iRacing's own foveation. A 4080 is faster, so 0.85 is a reasonable start, though heavier sims may need less.

- Use per-program settings in Pimax Play for the per-game values, so the global defaults stay put.

- After any Pimax Play update, check that the runtime still says Pimax OpenXR. If SteamVR shows there, games break.

## Quest 3: Virtual Desktop baseline

Run the Quest 3 wired through your USB-C Ethernet adapter on H.264+ at 400 Mbps, using the Ultra preset at 90 fps. To change sharpness, raise the VD preset instead of the in-game or SteamVR resolution, and keep those at 100% ([setup guide](https://abolethvr.substack.com/p/more-on-ez-vd-setup)).

| Setting (Virtual Desktop) | Balanced | Sharp    | Smooth          |
|---------------------------|----------|----------|-----------------|
| OpenXR runtime            | VDXR     | VDXR     | VDXR            |
| VR Graphics Quality       | Ultra    | Godlike  | High            |
| VR Frame Rate             | 90 fps   | 90 fps   | 80 fps, then 72 |
| Codec                     | H.264+   | H.264+   | H.264+          |
| VR Bitrate                | 400 Mbps | 400 Mbps | 400 Mbps        |
| Synchronous SpaceWarp     | Off      | Off      | Automatic       |
| Sharpening                | 80%      | 80%      | 80%             |

- **Ethernet:** turn the Quest's Wi-Fi off before it boots, and VD switches to the cable. One user found about 400–450 Mbps is the Quest 3's ceiling; near 500 Mbps caused 1-second freezes ([thread](https://forums.flightsimulator.com/t/fyi-quest-3-connected-with-a-usb-ethernet-2-5gb-adapter-that-has-pd-insert-massive-performance-increase/772156)). VD doesn't officially support this setup, and the adapter runs hot.

- **Godlike** renders 3072×3216 for the Quest 3's 2064×2208 displays, so it costs much more GPU than Ultra.

- **Codec fallback:** if H.264+ stutters, try AV1 at 200 Mbps. The codec is chosen in the VD Streamer on your PC; the other rows are set in the headset. AV1 needs an RTX 40 card, which you have.

- **SSW** adds generated frames, which blur. Use it only for Smooth, when the game can't hold the frame rate.

## Assetto Corsa (CSP + Pure)

AC runs through OpenComposite on both headsets, and CSP's NVIDIA VRS handles the foveation. Settings follow a [Pimax AC guide](https://simracingcockpit.gg/best-pimax-vr-settings-assetto-corsa/).

- **Runtime:** in `steamapps\common\assettocorsa\system\x64`, rename `openvr_api.dll` to `openvr_api_original.dll`, then drop in the 64-bit OpenComposite DLL (OpenXR branch). AC updates undo the swap, so the app re-checks it.

- **Crystal Light:** baseline 0.85 at 90Hz, Pimax sharpness 0.4 with GPU upscaling off. CSP VRS is the only foveation: Pimax Center Rendering is off, and Quad Views stays off because it has no effect in AC.

- **Quest 3:** baseline Ultra. AC is light enough that Godlike is the first thing to try for Sharp. CSP's VRS detailed area goes to Wide, the CSP VR guide's pick for Quest 3.

| Setting (Content Manager / CSP) | Balanced                                 | Sharp                            | Smooth                                   |
|---------------------------------|------------------------------------------|----------------------------------|------------------------------------------|
| Rendering mode                  | OpenVR                                   | OpenVR                           | OpenVR                                   |
| VSync / Limit framerate         | Off / Off                                | Off / Off                        | Off / Off                                |
| MSAA                            | 4x                                       | 4x                               | 2x                                       |
| Anisotropic filtering           | 16x                                      | 16x                              | 16x                                      |
| Shadows                         | 1024                                     | 2048                             | 1024                                     |
| Reflections                     | 512, two faces per frame                 | 1024, two faces per frame        | 512, two faces per frame                 |
| Mirror resolution               | 256×1024                                 | 256×1024                         | 256×1024                                 |
| Rendering distance              | 1000 m                                   | 1500 m                           | 1000 m                                   |
| Post-processing                 | On, PureVR filter                        | On, PureVR filter                | On, PureVR filter                        |
| Depth of field / motion blur    | Off                                      | Off                              | Off                                      |
| Extra FX, post-process AA       | Off                                      | Off                              | Off                                      |
| CSP Single Pass Stereo          | On                                       | On                               | On                                       |
| CSP NVIDIA VRS                  | On: High performance rate, Balanced area | On: Balanced rate, Balanced area | On: High performance rate, Balanced area |
| Cars casting lights             | 5                                        | 5                                | 3                                        |
| LOD multipliers                 | 75% cars, 80% track                      | 75% cars, 80% track              | 75% cars, 80% track                      |

**More CM, CSP and Pure settings** (every preset unless noted)

| Setting                                                    | Value                           | Note                                                                 |
|------------------------------------------------------------|---------------------------------|----------------------------------------------------------------------|
| Fullscreen                                                 | On                              | Small gain; CM's resolution only sets the monitor window             |
| FXAA                                                       | On                              | Some CSP features need it                                            |
| Smoke                                                      | CSP Particles FX smoke and dust | Instead of AC's own                                                  |
| High quality mirrors, Smart Mirror distance                | On, 400 m                       |                                                                      |
| Overall and glare quality                                  | High                            |                                                                      |
| Saturation, Exposure                                       | 100%, 100%                      | Colour is set in Pure                                                |
| Single YEBIS pass                                          | Off (Smooth: On)                | Can change glare                                                     |
| Replace YEBIS with lightweight alternative                 | Off (Smooth: On)                | Can add glare                                                        |
| Corners masking, Custom VR HUD rendering                   | On                              |                                                                      |
| New KN5 loader, Decompress samples, Flatten nodes          | On                              |                                                                      |
| Chunks optimization                                        | Advanced                        | Basic if the screen goes black                                       |
| Hyperthreading fix                                         | On                              | Needs CSP 0.2.7/0.2.8 preview or newer                               |
| Optimize meshes, Deduplicate meshes, Upgrade AC textures   | On                              | Upgraded textures can add about 5 GB to the AC folder                |
| Low-res drivers for other cars in first person             | On                              |                                                                      |
| Disable mirroring in first person, Lighting in reflections | On, Off                         |                                                                      |
| PP filter, weather style                                   | PureVR, Pure Gamma              | Starting pick; the next filter is tried only if this one is too slow |

- Leave the frame limit off. The headset paces the frame rate.

- Pure: set weather style to Pure Gamma, and turn off Automatically guess white reference point (it can blow out the UI). Turn off Deduplicate textures, which can crash.

- Sharp's 2048 shadows, 1024 reflections and 1500 m distance are my estimates for a 4080, not from the guide. Auto-tune will confirm or roll them back.

The app picks the CSP version and PP filter itself (see the app plan) and skips any row your CSP version doesn't have: NVIDIA VRS needs CSP 0.1.78 or newer, the Hyperthreading fix 0.2.7/0.2.8 preview or newer. Single Pass Stereo can break some Pure shaders, so if something looks wrong it's the first toggle to try. Settings follow the [CSP VR guide](https://arcmite.github.io/arc-website/guides/other/vr-guide.html) as well as the Pimax AC guide.

## Assetto Corsa Competizione

ACC only speaks OpenVR, so it runs through OpenComposite on both headsets. Keep in-game pixel density at 100% and set sharpness in Pimax Play or VD instead. Values are from the [Crystal Light guide](https://simracingcockpit.gg/pimax-settings-tool/) for 4080-class cards.

- **Runtime:** OpenComposite's DLL in the game folder only. System-wide OpenComposite would break the SteamVR sims.

- **Crystal Light:** baseline 0.85 at 90Hz. Quad Views support in ACC is disputed, so leave it off.

- **Quest 3:** baseline Ultra.

- **vrSettings.json:** spectator screen off.

| Setting (in-game) | Balanced | Sharp  | Smooth |
|-------------------|----------|--------|--------|
| VR pixel density  | 100%     | 100%   | 100%   |
| Anti-aliasing     | TAA      | TAA    | TAA    |
| View distance     | Medium   | Medium | Low    |
| Shadows           | Medium   | High   | Low    |
| Volumetric fog    | Off      | Off    | Off    |
| Post processing   | Low      | Low    | Low    |
| Materials quality | High     | High   | High   |
| Mirror quality    | Low      | Low    | Low    |
| Mirror frame rate | 30 fps   | 30 fps | 30 fps |
| Visible cars      | 15       | 15     | 10     |

- The guide gives no visible-car count for this GPU tier. 15 is my starting estimate, and 10 is its limit for weaker cards.

- ACC is usually CPU-limited with a big grid. If auto-tune reports the CPU as the bottleneck, cut visible cars before resolution.

## Le Mans Ultimate

LMU is your heaviest sim. On the Crystal Light it gets a lower render quality (0.8) plus Pimax Quad Views, and its frame rate is capped 3 fps under refresh. Values combine the [Crystal Light guide](https://simracingcockpit.gg/pimax-settings-tool/) and a [Pimax LMU guide](https://simracingcockpit.gg/best-pimax-vr-settings-le-mans-ultimate/). Where they differ, Balanced takes the lighter value.

- **Runtime:** LMU ships its own OpenComposite. Since v1.4 you pick the VR mode at launch. Don't replace its `openvr_api.dll`, because Easy Anti-Cheat blocks it online ([Racelab compatibility table](https://docs.racelab.app/docs/vr/compatibility)).

- **Crystal Light:** render quality 0.8, Quad Views Balance (Pimax Play 2.0 or newer). The LMU guide credits Quad Views with roughly 15–25% headroom. Quad Views only works when Pimax OpenXR is the system runtime. If your Pimax Play has no Quad Views toggle, use render quality 0.75 instead.

- **Quest 3:** baseline Ultra. There's no Quad Views here, so Smooth drops to High.

| Setting (in-game)               | Balanced     | Sharp        | Smooth       |
|---------------------------------|--------------|--------------|--------------|
| MSAA                            | 4x           | 4x           | 4x           |
| Post effects                    | Low          | Low          | Low          |
| VSync                           | Off          | Off          | Off          |
| FPS limit                       | 87 (at 90Hz) | 87 (at 90Hz) | 69 (at 72Hz) |
| Circuit, texture, player detail | High         | High         | High         |
| Shadows                         | Medium       | High         | Medium       |
| Shadow blur                     | Optimal      | Optimal      | Optimal      |
| Reflections                     | Low          | Medium       | Low          |
| Special effects                 | Medium       | Medium       | Medium       |
| Visible vehicles                | 20           | 20           | 15           |
| Look ahead                      | 0%           | 0%           | 0%           |
| Mirrors                         | Virtual only | Virtual only | Virtual only |

- **If it can't hold the frame rate (Crystal Light):** render quality 0.7, then 72Hz, then Quad Views Performance, in that order.

- **Known problems:** the LMU guide ties Windows 11 update KB5077181 to headset disconnects and black screens. Alt-tabbing or a Windows notification can drop LMU to single-digit fps until you restart it, so turn off notifications and overlays while you race.

- Smooth's 15 visible vehicles and 69 fps cap are my estimates, using the same rule of 3 fps under refresh.

## Automobilista 2

AMS2 is the one sim here that should run through SteamVR on both headsets. The [Racelab compatibility table](https://docs.racelab.app/docs/vr/compatibility) says it doesn't work correctly with OpenComposite and strongly recommends SteamVR for non-Oculus headsets. In-game values are from the [Crystal Light guide](https://simracingcockpit.gg/pimax-settings-tool/).

- **Runtime:** SteamVR. Keep SteamVR's own render resolution at 100%, and set resolution in Pimax Play or VD.

- **Crystal Light:** baseline 0.85 at 90Hz for daytime. The guide suggests 72Hz for heavy night or storm races.

- **Quest 3:** baseline Ultra, streamed through VD's SteamVR mode.

| Setting (in-game)     | Balanced | Sharp  | Smooth |
|-----------------------|----------|--------|--------|
| MSAA                  | Medium   | Medium | Low    |
| Texture filtering     | 16x      | 16x    | 16x    |
| Track reflections     | Medium   | High   | Low    |
| Vehicle reflections   | Medium   | High   | Low    |
| Enhanced mirrors      | Off      | Off    | Off    |
| Grass detail          | Off      | Off    | Off    |
| Particle density      | Low      | Low    | Low    |
| Particle detail       | High     | High   | High   |
| Exposure compensation | 0.6      | 0.6    | 0.6    |

- Don't set MSAA to High while Pimax fixed foveated rendering is on. The guide says the two are incompatible.

- Sharp and Smooth reflection steps are my estimates. Night races with full grids are where AMS2 drops frames, so test Smooth there.

## EA Sports WRC

WRC runs native OpenXR on the Quest 3 through VDXR. The Crystal Light likely needs SteamVR as the OpenXR runtime instead. In-game values come from a [Quest 3 + VD guide](https://steamcommunity.com/app/1849250/discussions/0/4757578099474653524) written on a 4090, so Balanced here steps down one notch for your 4080.

- **Crystal Light:** Pimax's own OpenXR runtime has made stages flicker between eyes and ignore head tracking. The workaround, switching the OpenXR runtime to SteamVR, cost one Crystal owner up to 20% performance ([EA forum](https://forums.ea.com/discussions/wrc-vr-beta-technical-issues-en/native-hmd-openxr/8396017)). The app tries Pimax OpenXR first and falls back to SteamVR.

- **Quest 3:** VDXR at Ultra, 80 fps. In VD's Streaming tab, turn Adaptive Quantization off and 2-Pass Encoding on (from the guide).

- **Don't use OpenXR Toolkit:** it doesn't work with this game.

- **Monitor output:** set the PC resolution to 1280×720 borderless fullscreen. A smaller desktop mirror frees a little GPU.

| Setting (in-game)           | Balanced     | Sharp        | Smooth        |
|-----------------------------|--------------|--------------|---------------|
| Upscaler                    | DLSS Quality | DLSS Quality | DLSS Balanced |
| Foveated rendering strength | 2            | 2            | 3             |
| Anisotropic filtering       | 8x           | 8x           | 4x            |
| Shadows                     | Medium       | Medium       | Low           |
| Particles                   | Medium       | High         | Low           |
| Weather                     | High         | High         | Medium        |
| Crowd                       | Medium       | Medium       | Low           |
| Ground cover                | Medium       | High         | Low           |
| Trees                       | High         | High         | Medium        |
| Dynamic objects             | Medium       | Medium       | Low           |
| Post processing             | Low          | Medium       | Low           |
| Car reflections             | Low          | Low          | Low           |
| Mirrors                     | Off          | Off          | Off           |
| Track                       | Medium       | High         | Low           |
| Textures                    | High         | High         | High          |

- **Textures:** the guide says Ultra is overkill without 20 GB of VRAM, so High fits your 4080's 16 GB.

- **NVIDIA profile for WRC:** Low Latency Mode On (not Ultra), texture filtering Quality, negative LOD bias Allow. The author says forcing negative LOD bias causes stereo bugs.

- Balanced and Smooth step down from the guide's values on my estimate for a 4080. Expect auto-tune to move these more than any other sim.

## RaceRoom

RaceRoom needs neither OpenComposite nor SteamVR now. Since its October 2026 update it uses native OpenXR only ([Racelab compatibility table](https://docs.racelab.app/docs/vr/compatibility)), so it runs straight on Pimax OpenXR or VDXR. Start from the in-game High preset, then change the rows below ([Crystal Light guide](https://simracingcockpit.gg/pimax-settings-tool/)).

- **Crystal Light:** render quality 0.67, which the guide pairs with 8x MSAA.

- **Quest 3:** baseline Ultra.

| Setting              | Balanced | Sharp  | Smooth |
|----------------------|----------|--------|--------|
| Pimax render quality | 0.67     | 0.8    | 0.67   |
| MSAA                 | 8x       | 8x     | 4x     |
| Shadows              | Medium   | High   | Low    |
| Mirrors              | Medium   | Medium | Low    |
| Bloom                | On       | On     | On     |

- The guide may predate the October OpenXR switch, so re-test these values. Sharp and Smooth are my estimates.

## iRacing

iRacing runs native OpenXR and does its own fixed foveated rendering, so turn Pimax FFR and Quad Views off. In-game values are from Pimax's [iRacing guide](https://store.pimax.com/blogs/highlights/iracing-pimax-crystal-light-performance-fps-optimization-guide). The foveation starting points are from an [iRacing VR settings guide](https://simracingcockpit.gg/best-pimax-vr-settings-iracing/).

- **Runtime:** pick OpenXR in iRacing's display mode. It uses whichever runtime is active, Pimax OpenXR or VDXR, with no OpenComposite or SteamVR.

- **Crystal Light:** baseline 0.85 at 90Hz. Pimax FFR and Quad Views off.

- **Quest 3:** baseline Ultra.

- **VR mode:** Foveated, with Allow Eye Tracking off. Neither headset has eye tracking.

- **MVP:** switch rendering to MVP and restart iRacing. Native foveation needs it.

| Setting (in-game)               | Balanced       | Sharp          | Smooth              |
|---------------------------------|----------------|----------------|---------------------|
| Monitor resolution              | 1024×720       | 1024×720       | 1024×720            |
| Anti-aliasing                   | MSAA 4x        | MSAA 4x        | Simple + sharpening |
| Shader quality                  | High           | High           | High                |
| Shadow maps                     | On (basic)     | On (basic)     | On (basic)          |
| Self, dynamic and night shadows | Off            | Off            | Off                 |
| Screen space reflections        | Off            | Off            | Off                 |
| Mirrors                         | Virtual mirror | Virtual mirror | Virtual mirror      |
| Headlights in mirrors           | Low            | Low            | Low                 |
| 2048 car textures               | On             | On             | On                  |
| Dynamic LOD                     | Off            | Off            | Off                 |
| Foveated: resolution to keep    | 35%            | 45%            | 30%                 |
| Foveated: inset size            | 40%            | 45%            | 35%                 |

- **If frames drop:** turn things down in this order: reflections, cockpit mirrors, shadows, anti-aliasing, then the foveation sliders. Drop to 72Hz last.

- **rendererDX11OpenXR.ini:** the foveation keys live in `Documents\iRacing\rendererDX11OpenXR.ini`. Edit it only with iRacing closed, or the sim overwrites it on exit. The app follows the same rule.

- Sharp and Smooth foveation values are my estimates. iRacing corrects values outside 25–50% on its own.

## Assetto Corsa EVO

AC EVO is native OpenXR and much heavier than the original AC. On a 4080, the [2026 VR roundup](https://simracingcockpit.gg/vr-sim-racing-games/) says to drop Pimax render quality to 60–65% and run shadows on Low. That roundup also says everything written about EVO's VR before July 2026 is out of date.

- **Runtime:** native OpenXR through Pimax OpenXR or VDXR. No OpenComposite or SteamVR.

- **Update 0.8 (8 July 2026):** added a dedicated VR video profile, a 50–150% pixel-density slider, a VR-tuned MSAA resolve and eye-tracked foveated rendering. Neither of your headsets has eye tracking, so the foveation doesn't help you.

- **Crystal Light:** render quality 0.65 at 90Hz.

- **Quest 3:** start at High, a notch below the baseline, to match the Crystal Light cut.

| Setting                      | Balanced | Sharp  | Smooth |
|------------------------------|----------|--------|--------|
| Pimax render quality         | 0.65     | 0.75   | 0.6    |
| Refresh rate (Crystal Light) | 90Hz     | 90Hz   | 72Hz   |
| VD quality (Quest 3)         | High     | Ultra  | High   |
| In-game pixel density        | 100%     | 100%   | 100%   |
| Shadows                      | Low      | Medium | Low    |

- The roundup gives no other in-game values for a 4080. Auto-tune fills the rest, starting from the game's VR video profile.

- The Quest 3 presets and the Sharp and Smooth steps are my estimates.

## rFactor 2

rFactor 2 is an OpenVR game, so it goes through OpenComposite. The [Racelab compatibility table](https://docs.racelab.app/docs/vr/compatibility) lists it as working with both SteamVR and OpenComposite. Its renderer is the one LMU inherited, so its settings start from LMU's. The [2026 VR roundup](https://simracingcockpit.gg/vr-sim-racing-games/) notes that development stopped when Studio 397 moved to LMU, and the author saw stutter even at a locked 90 fps.

- **Runtime:** OpenComposite in the game folder, with SteamVR as the fallback if it stutters.

- **Crystal Light:** render quality 0.8 at 90Hz, same as LMU.

- **Quest 3:** baseline Ultra.

| Setting (in-game) | Balanced     | Sharp        | Smooth       |
|-------------------|--------------|--------------|--------------|
| MSAA              | 4x           | 4x           | 2x           |
| Post effects      | Low          | Low          | Low          |
| Shadows           | Medium       | High         | Low          |
| Reflections       | Low          | Medium       | Low          |
| Visible vehicles  | 20           | 20           | 15           |
| Mirrors           | Virtual only | Virtual only | Virtual only |
| FPS limit         | 87 (at 90Hz) | 87 (at 90Hz) | 69 (at 72Hz) |

- No current rFactor 2 VR guide gives values for a 4080. Every value here is an estimate carried over from LMU, so expect auto-tune to move it.

## DiRT Rally 2.0

DR2 is an OpenVR game. Without Meta software, the Steam version runs through SteamVR or OpenComposite. It's light enough that the [2026 VR roundup](https://simracingcockpit.gg/vr-sim-racing-games/) has a 4070 running it flat out on a Crystal Light. The trimmed settings below are from Codemasters' [VR performance FAQ](https://forums.ea.com/discussions/other-ea-racing-games-en/vr-performance-faq/7226339), which matters most for Smooth.

- **Runtime:** OpenComposite in the game folder first, with SteamVR as the fallback. Launch it with Steam's VR mode.

- **Crystal Light:** baseline 0.85 at 90Hz. Sharp can go to 1.0.

- **Quest 3:** baseline Ultra, Sharp Godlike.

- **Monitor:** set windowed mode at a modest resolution in `Documents\My Games\DiRT Rally 2.0\hardwaresettings\hardware_settings_config.xml` (`fullscreen="0"`). The FAQ says fullscreen can hurt VR performance.

| Setting (in-game)        | Balanced | Sharp | Smooth |
|--------------------------|----------|-------|--------|
| Preset                   | High     | Ultra | Medium |
| Multisampling            | Off      | Off   | Off    |
| Anti-aliasing            | CMAA     | CMAA  | Off    |
| Ambient occlusion        | Off      | On    | Off    |
| Screen space reflections | Off      | Off   | Off    |
| Ground cover             | Low      | High  | Off    |
| Shader detail            | High     | High  | Low    |

- The FAQ calls multisampling costly in VR and suggests more render resolution instead, so MSAA stays off on every preset.

- If the game drops below 90 fps, it falls to 45. Keep the Smooth column ready for night stages.

- Balanced and Sharp are my estimates for a 4080. The FAQ's numbers are for a GTX 1060.

## F1 25

F1 25 is the weakest VR sim on your list. It's SteamVR only, its anti-cheat blocks OpenComposite, and DLSS is gone from VR mode. A [Pimax F1 25 guide](https://simracingcockpit.gg/best-pimax-vr-settings-f1-25/) puts 4080-class cards at 72Hz with a cropped field of view. EA's [VR tips](https://forums.ea.com/blog/f1-games-game-info-hub-en/f1%C2%AE-25---vr-and-triple-screen-setup-tips-pc-only/12266987) say to start SteamVR before the game.

- **Runtime:** SteamVR on both headsets. The guide puts the cost at 10–15% compared with native OpenXR sims.

- **Crystal Light:** render quality 0.75–0.85. Crop the field of view in Pimax Play to about 90–100° horizontal, which roughly matches the view from inside an F1 helmet. Don't pair high render quality with high in-game pixel density.

- **Quest 3:** VD in SteamVR mode, starting at High.

- **Blur fix:** in `Documents\My Games\F1 25\hardwaresettings\hardware_settings_config_vr.xml`, set `aa_quality` and `aa_sharpness` to `1`, then make the file read-only. The guide says this only partly removes the soft look. The app keeps the original as a backup.

| Setting                      | Balanced | Sharp  | Smooth |
|------------------------------|----------|--------|--------|
| Refresh rate (Crystal Light) | 72Hz     | 72Hz   | 72Hz   |
| Pimax render quality         | 0.75     | 0.85   | 0.75   |
| Pimax FOV crop               | 95°      | 100°   | 90°    |
| VD quality (Quest 3)         | High     | Ultra  | Medium |
| Dynamic resolution           | Off      | Off    | Off    |
| Screen space reflections     | Off      | Off    | Off    |
| Motion blur (incl. pit lane) | Off      | Off    | Off    |
| Lighting and shadows         | Low      | Medium | Low    |
| Particles                    | Medium   | Medium | Low    |
| Crowd                        | Low      | Low    | Off    |
| Track detail                 | Medium   | Medium | Low    |

- **Wobble bug:** the view wobbles when GPU frame times spike past the refresh rate, worst at race starts. It affects Pimax and Quest headsets, and EA hasn't fixed it. Frame-time headroom is the only cure, so auto-tune targets extra headroom here.

- The Quest 3 column and the Sharp and Smooth steps are my estimates.

## BeamNG.drive

BeamNG is native OpenXR but runs VR only on its DirectX 12 or Vulkan renderer. It is the one sim here where BeamNG's own [VR guide](https://docs.beamng.com/support/vr/) says to keep reprojection on, so Smart Smoothing and SSW are switched on for it.

- **Runtime:** native OpenXR through Pimax OpenXR or VDXR, with no OpenComposite or SteamVR. Switch the renderer to DirectX 12 or Vulkan, since VR isn't available on the DirectX 11 fallback. Turn VR on under Options \> Display \> VR.

- **Crystal Light:** 72Hz with Smart Smoothing on.

- **Quest 3:** High preset with SSW on Automatic.

- **VRAM:** the guide recommends 10 GB. Your 4080 has 16 GB.

| Setting                      | Balanced          | Sharp             | Smooth            |
|------------------------------|-------------------|-------------------|-------------------|
| Refresh rate (Crystal Light) | 72Hz              | 90Hz              | 72Hz              |
| Pimax render quality         | 0.75              | 0.85              | 0.65              |
| VD quality (Quest 3)         | High              | Ultra             | Medium            |
| VR window view               | Empty (fastest)   | Empty (fastest)   | Empty (fastest)   |
| Lighting                     | Low               | Normal            | Lowest            |
| Shadows                      | Low               | Normal            | Lowest            |
| Reflections                  | Low               | Low               | Off               |
| Upscaling                    | FSR 3 (automatic) | FSR 3 (automatic) | FSR 3 (automatic) |
| Traffic and AI vehicles      | Few               | Few               | None              |

- **Problem software:** ReShade's OpenXR layers can break VR, OBS adds a Vulkan layer that uses more VRAM, and some old OpenXR Toolkit versions crash. The app checks for these before launch.

- Map choice matters more here than in a racing sim. Detailed maps with traffic cost the most.

- Render quality, presets and the Sharp and Smooth steps are my estimates. The guide gives directions, not numbers.

## Project Motor Racing

PMR's VR is an alpha, and it doesn't work with Virtual Desktop yet, so for now it's Crystal Light only. According to [Traxion](https://traxion.gg/project-motor-racing-receives-vr-update-but-theres-a-catch/), it mostly works in cockpit view and the developers are still asking for feedback on graphics settings. Nobody has published tuned values yet.

- **Turning VR on:** in `Documents\My Games\ProjectMotorRacing\game.xml`, add `<vr enabled="true" overlayHeadLocked="false"/>` below `<game>`, and add `-vr` to the Steam launch options. The app does both.

- **Runtime:** the article doesn't say which runtime it uses. The app will detect it on first launch.

- **Quest 3:** VDXR isn't compatible yet. The app tries VD's SteamVR mode first, then the Steam Link app. Neither is tested.

- **Crystal Light:** start at 72Hz and 0.75 render quality. Those are my estimates, and auto-tune works out the rest.

- **Turn off OpenXR Toolkit:** it can crash the game.

- **Known bugs:** an incomplete UI, no mirror on the monitor, blocky headlights at night, shimmering fences and trees, rain inside the cockpit, and slowdowns after several pauses.

- **Bind Reset Head Tracking.** If the view is off, adjust the seat under Cockpit Setup \> Seat and go back to the session.

## NVIDIA and Windows (every VR game)

These go in NVIDIA's global profile, and the app applies them through NVIDIA Profile Inspector. Values are from the [Crystal Light guide](https://simracingcockpit.gg/pimax-settings-tool/) unless noted.

| Setting                             | Value                      |
|-------------------------------------|----------------------------|
| Power management mode               | Prefer maximum performance |
| Vertical sync                       | Off                        |
| Virtual Reality pre-rendered frames | 1                          |
| Shader cache size                   | 10 GB                      |
| Low Latency Mode                    | On                         |
| Texture filtering quality           | Quality                    |

- **Low Latency Mode:** the guide picks Ultra but calls it disputed for VR. The WRC guide says On, not Ultra, so On is the safe default. Texture filtering Quality also comes from the WRC guide.

- **Sharpening:** apply it in one place only, either Pimax Play or VD. Leave NVIDIA's image sharpening off.

- **Windows:** turn off notifications and the Discord and Steam overlays while you race. LMU in particular can drop to single-digit fps when one pops up.

- **7950X3D:** only one of its two core groups has the extra V-Cache, and sims run best there. That relies on the Balanced power plan, Game Mode, Xbox Game Bar and AMD's chipset driver. SteamVR can switch the plan to High Performance, so the app switches it back. The app checks which cores each sim lands on, and pins it to the V-Cache group only when Game Bar gets it wrong.

## Sources

- [Pimax Crystal Light settings by GPU tier](https://simracingcockpit.gg/pimax-settings-tool/), SimRacingCockpit

- [Best Pimax VR settings for Assetto Corsa](https://simracingcockpit.gg/best-pimax-vr-settings-assetto-corsa/), SimRacingCockpit

- [Best Pimax VR settings for Le Mans Ultimate](https://simracingcockpit.gg/best-pimax-vr-settings-le-mans-ultimate/), SimRacingCockpit

- [iRacing VR settings per headset](https://simracingcockpit.gg/best-pimax-vr-settings-iracing/), SimRacingCockpit

- [Best Pimax VR settings for F1 25](https://simracingcockpit.gg/best-pimax-vr-settings-f1-25/), SimRacingCockpit

- [VR sim racing games in 2026](https://simracingcockpit.gg/vr-sim-racing-games/), SimRacingCockpit

- [iRacing + Crystal Light optimization guide](https://store.pimax.com/blogs/highlights/iracing-pimax-crystal-light-performance-fps-optimization-guide), Pimax

- [VR compatibility table](https://docs.racelab.app/docs/vr/compatibility), Racelab

- [Virtual Desktop setup guide](https://abolethvr.substack.com/p/more-on-ez-vd-setup), AbolethVR

- [Quest 3 over a USB Ethernet adapter](https://forums.flightsimulator.com/t/fyi-quest-3-connected-with-a-usb-ethernet-2-5gb-adapter-that-has-pd-insert-massive-performance-increase/772156), MSFS forums

- [EA WRC VR guide for Quest 3 + VD](https://steamcommunity.com/app/1849250/discussions/0/4757578099474653524), Steam community

- [Native HMD OpenXR thread](https://forums.ea.com/discussions/wrc-vr-beta-technical-issues-en/native-hmd-openxr/8396017), EA forums

- [F1 25 VR and triple-screen setup tips](https://forums.ea.com/blog/f1-games-game-info-hub-en/f1%C2%AE-25---vr-and-triple-screen-setup-tips-pc-only/12266987), EA

- [DiRT Rally 2.0 VR performance FAQ](https://forums.ea.com/discussions/other-ea-racing-games-en/vr-performance-faq/7226339), EA forums

- [BeamNG.drive VR support](https://docs.beamng.com/support/vr/), BeamNG

- [Project Motor Racing VR alpha](https://traxion.gg/project-motor-racing-receives-vr-update-but-theres-a-catch/), Traxion
