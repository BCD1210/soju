# Community compatibility reports

These are user reports, not additional maintainer-verified games. Results can
depend on the game build, renderer, Mac and macOS version. Opening a store client
does not establish that its games work.

| Game / store | Reported environment | Result and limits | Source |
| --- | --- | --- | --- |
| Heroes of the Storm / Battle.net | M3 Ultra 512 GB (Mac15,14), macOS 27.2.1, Soju 1.14.55, CX engine v1.10 + D3DMetal | In-game: works out of the box through Battle.net, 60 FPS (vsync) at 1920×1200 on Ultra, GPU frame time about 6 ms. Headphones connected after the bottle was running were not used until a restart: the Wine CoreAudio driver kept the output device that was the macOS default when the game started. From Soju 1.14.57 (engine v1.11) the game's sound moves to the new macOS default output ([patch](../patches/engine/0008-coreaudio-follow-default-output.patch)). On a Mac mini M4 Pro with a 3440×1440 display the first start quit with e_gfxErrorAPIError: the game opens fullscreen at 1920×1200, a mode that display lacks, and the engine accepted only exact modes. Soju 1.14.58 (engine v1.12) uses the closest mode ([patch](../patches/engine/0009-win32u-closest-display-mode.patch)). In a window the tutorial ran at the game's 100 FPS cap on the same Mac. | [#246](https://github.com/BCD1210/soju/issues/246) |
| The Witcher 3 (Remastered, DirectX 12 only) / Steam | M5 Pro 64 GB, macOS 27.2, Soju 1.14.16, CX engine v1.8, Apple GPTK 4.0 beta 3 (plain `soju gptk`) | In-game: runs well, steady 60 FPS (vsync) at 3472×2266 with the RT Ultra preset, sound works. With older GPTK builds it loops on access violations on a black screen; the Steam bottle (DXMT, Direct3D 11) cannot run it. REDlauncher crashes in its Chromium GPU thread, so the player started `witcher3.exe` from `bin/x64_dx12` directly, in a separate prefix on the CX engine. Not yet tried through Steam's DirectX 12 mode (`soju steam-gptk on`). | [#112](https://github.com/BCD1210/soju/issues/112) |
| Diablo II: Resurrected / Battle.net | M5 Air (issue title), macOS 27, Soju 1.6.6 | Reporter reached gameplay at medium settings, 40–60 FPS. Resolution and session duration not supplied; edition name awaits clarification. | [#49](https://github.com/BCD1210/soju/issues/49) |
| Dark Souls III / Steam | M5 Pro, macOS 26.6.2, Soju 1.6.6 | DXMT stalls for about one minute on enemy kills and Continue. Reporter says per-game DXVK + MoltenVK removes the stalls, at about 30 FPS with a CPU limit. See the opt-in [renderer switch](STEAM-GAMES.md#per-game-renderer). Soju 1.6.9 also adds a DXMT [tessellation cap](STEAM-GAMES.md#tessellation-cap-dxmt) to try; not yet confirmed in the game. | [#48](https://github.com/BCD1210/soju/issues/48) |
| Honkai: Star Rail / Epic | MacBook Pro M5, macOS 26.3, Soju 1.6.5 | White screen, cannot reach gameplay. The report's selected “Works in-game” field conflicts with its description; **not a working-game confirmation**. Exact failing process and logs are still needed. | [#47](https://github.com/BCD1210/soju/issues/47) |
| Diablo II: Resurrected / Battle.net | M2 Max, macOS 26.0.1 | No game window. This OS is below the documented D2R minimum of 26.4. Soju 1.6.6 adds the missing preflight/diagnostic check; the reporter's result after updating macOS is still pending. | [#44](https://github.com/BCD1210/soju/issues/44) |

For Honkai: Star Rail, a white screen alone does not identify a renderer,
launcher or anti-cheat fault. Please include `soju doctor epic`, the last relevant
launch log lines, and whether the white window belongs to Epic, HoYoPlay or the
game. Remove account details and personal paths. The general Wine limitation for
kernel anti-cheat still applies; this project does not supply anti-cheat bypasses.
