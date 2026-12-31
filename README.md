# Melora

<img src="assets/melora.png" width="88" align="right" alt="Melora icon">

A Windows desktop music visualizer I built. It captures system output, reads the current track from the Windows media session, and turns the audio into a GPU particle ring with synced lyrics and cover-derived colour.

[简体中文](README.zh-CN.md)

![Melora demo](docs/demo.gif)

[Demo video (1080p)](https://github.com/hz4922204-lgtm/Melora/releases/download/v1.2.0/Melora-demo-1080p.mp4) · [Vertical 9:16](https://github.com/hz4922204-lgtm/Melora/releases/download/v1.2.0/Melora-demo-vertical-1080x1920.mp4). The demo uses an original synthetic track and original cover artwork.

## Current status

**v1.2.0 · 2026-12-31 · Available**

- Platform: targets Windows 10 / 11 64-bit; I tested it on Windows 10 22H2 (Build 19045).
- Download: [GitHub Releases](https://github.com/hz4922204-lgtm/Melora/releases/latest).
- What I changed in this release: a new icon (dark aurora tile, glowing M, central star and particle ring) shared by the exe, installer, shortcuts, window and tray; lightweight media hotkeys (Space / numpad 4 and 6 when focused; Ctrl+Alt+Space / Ctrl+Alt+numpad 4 and 6 globally), with no persistent buttons or playlist UI; Settings → About (version, quiet automatic update check) and Settings → Diagnostics (state panel and JSON export); plus GitHub Actions tests and a release script. The lyric clock, global delay compensation and local player fallbacks from v1.1.1 are retained. The render formulas, shaders, particle counts and HUD layout stay unchanged.
- Players I support: NetEase Cloud Music, QQ Music, Kugou, Kuwo, Spotify, Apple Music, Amazon Music and any other player that publishes SMTC.
- What I have actually tested: NetEase Cloud Music 3.1.45.205680 (read-only engine clock on a build with no usable SMTC timeline; real mouse seeks while playing, pause, a seek while paused and resume were verified against a live Melora window; media hotkeys paused/resumed and changed tracks through the system media key), QQ Music 22.22 (SMTC playback and pause plus media control; window time labels also readable when minimised or hidden to the tray), Kugou 20.1.71.28046 (UIA progress slider playback and pause; still readable when minimised or hidden to the tray) and Kuwo 9.6.0.0_W1 (PlayerCore read-only position). The About/Diagnostics tabs, update checks, diagnostics export and both hotkey layers were verified in a live window; 66 offline tests.
- Spotify, Amazon Music and Apple Music: I installed and wired them up, but real playback requires signing in to each account; I do not have post-login playback results yet.
- Limits I know about (v1.2.0 installer): NetEase's read-only clock depends on the signature of the tested 3.1.45.205680 build and falls back if the client changes; QQ's window-time fallback is second-resolution (SMTC still wins when its timeline is usable, and the labels also work while the window is minimised or hidden); KuGou's UIA slider stays readable while its main window is minimised or hidden to the tray, and falls back to the last position plus the monotonic clock if the window is gone or UIA is unavailable; Kuwo 9.6.0.0 writes a paused seek to PlayerCore only when playback resumes; the automatic update check needs the GitHub API and fails silently offline or when rate-limited; media hotkeys control the current player only and have no playlist browser; my builds are unsigned. I verified the display fixes on Windows 10 1920x1080; the pre-merge Windows 11 single-display check is recorded in the fix notes, I have not re-tested Windows 11 myself, and mixed-DPI multi-monitor setups are untested.

See [CHANGELOG.md](CHANGELOG.md) for the full change list.

## v1.2.0 changes (2026-12-31)

This release ships the following changes; download links and SHA-256 hashes are on the [v1.2.0 release](https://github.com/hz4922204-lgtm/Melora/releases/tag/v1.2.0):

- New icon: a dark aurora tile with a glowing M, a central star and a particle ring. It is now used by the exe, installer, shortcuts, window and tray (the tray used to be a hand-drawn orange note). The ICO includes 16/20/24/32/40/48/64/128/256px frames, and an AppUserModelID keeps the taskbar pin/group on the same icon.
- Lightweight media hotkeys: with Melora focused, `Space` toggles play/pause, numpad `4`/`6` goes previous/next. Globally, use `Ctrl+Alt+Space` and `Ctrl+Alt+numpad 4/6`. There are no persistent buttons or playlist UI. Control goes through the current player's SMTC transport controls first; NetEase 3.1.45 in my testing exposes no SMTC session, so that case falls back to the system media key, and only when no other media session is actually playing (a paused QQ session did not block the fallback), so it cannot silently control a different player.
- Settings → About: shows the icon and version; a quiet check runs about six seconds after startup and only a newer release produces a brief HUD hint (never a popup); there are manual “Check for updates” and “Open releases” buttons.
- Settings → Diagnostics: a live summary of the current player, local clocks, lyrics and audio; export a JSON that never contains tokens, lyric text or covers; open the data folder. `--probe` JSON now also includes version, platform, a settings summary and related fields while keeping `smtc` / `local`.
- Engineering: `.github/workflows/tests.yml` runs the offline tests, layer self-check and native frame comparison on Windows; `installer/release.ps1` bumps the version, tests, builds the installer and zips, computes SHA-256, commits, tags, pushes and creates the GitHub release (`-BuildOnly` stops after the build).
- Verification: the offline suite grew from 37 to **66 tests**, all passing. A live window verified the window and global hotkeys, real NetEase pause/resume/next/previous, automatic and manual update checks, and the diagnostics panel plus export.
- Release and install check (2026-12-31): v1.2.0 is published on GitHub Releases with five assets whose sizes and SHA-256 match the local build. The installer silently upgraded v1.1.1; Installed apps shows `Melora 1.2.0`; settings, per-song offsets and tokens kept identical hashes and all 744 lyric-cache files were retained; the installed app started, rendered the current track and exited cleanly, and its `--probe` reports `version 1.2.0`. CI passed on the release commit.

## Features

- GPU particle rendering with OpenGL. This is Melora's only visualizer.
- WASAPI loopback capture: it listens to what the machine is playing, not to a microphone.
- Windows SMTC metadata: title, artist, playback position, duration and album art, with window-title fallback.
- Audio-reactive channels: kick, bass, vocal, high transient, piano/pluck, stereo width, spectral centroid.
- Synced lyric HUD with per-word progress when YRC, KRC or TTML timing is available.
- Strict matching by title, artist, version marker and duration, cached locally.
- Lyric sources: NetEase Cloud Music, Kugou, Kuwo, QQ Music, LRCLIB, Spotify, Apple Music and Amazon Music.
- Local fallbacks for players with incomplete media sessions: a read-only KuGou UI Automation clock (still readable while minimised or hidden to the tray), a version-gated Kuwo PlayerCore reader, a read-only NetEase engine-clock reader (signature scan of `cloudmusic.dll`; no writes or injection) and a QQ window-time-label fallback for builds whose SMTC timeline is missing (also readable while minimised or hidden). The local samplers detect pauses/resumes and seek jumps, and issue an explicit sequence number so the lyric clock re-anchors immediately after a seek. A playing local clock takes priority over a paused SMTC session left open in another player.
- Settings panel: channel gains, presets, output device, low-power mode, global output-delay compensation, lyric-source switches, live source tests and token import.
- About and Diagnostics settings tabs: version, manual/automatic update checks, a current-state panel and diagnostics JSON export.
- Lightweight media hotkeys: Space and numpad track controls, with no playlist or persistent media buttons.

## Requirements

- Windows 10 or Windows 11, 64-bit.
- I tested this on Windows 10 22H2 (Build 19045) with Python 3.12.8. The pre-merge display check also covered one Windows 11 display at 150% scaling; I have not re-tested Windows 11 myself. Melora keeps SMTC, WASAPI loopback, Qt and window-title fallbacks.
- A working OpenGL driver. Melora shows an error screen if OpenGL cannot start.
- Dependencies are listed in `requirements.txt`. Tested versions: PyQt6 6.11.0, numpy 2.5.3, Pillow 12.3.0, psutil 7.2.2, SoundCard 0.4.6, pywin32 312, winsdk 1.0.0b10, pywinauto 0.6.9.

## Install and run

### Windows installer / portable build (no Python required)

End users should use the standalone build:

- **Installer:** download `Melora-Setup.exe` from [GitHub Releases](https://github.com/hz4922204-lgtm/Melora/releases/latest) and run it. It installs per-user to `%LOCALAPPDATA%\Programs\Melora`, creates Desktop and Start Menu shortcuts, registers an uninstall entry in Windows Settings, and launches Melora. Administrator rights and Python are not required.
- **Portable:** download the standalone zip, extract it and run `Melora.exe`. Python and pip are not required.

The standalone executables are built with PyInstaller and bundle CPython, PyQt6, numpy, winsdk, SoundCard and the other dependencies. They are unsigned, so Windows SmartScreen may show an "unknown publisher" prompt on a new machine.

The installer is built with Inno Setup 6.7.4. Installing closes a running Melora first. Upgrades keep `lrc_cache/`, `viz_config.json`, `lyric_offsets.json` and token files. Uninstall offers to remove this local data too.

### From source

```powershell
py -m pip install -r requirements.txt
python main.py --gl
```

or double-click **`启动.bat`**.

If you see `ModuleNotFoundError: No module named 'PyQt6'`, the `python` chosen by the script has no dependencies installed. Either use the standalone build, or install `requirements.txt` into that same interpreter, for example `py -3.12 -m pip install -r requirements.txt`. Python 3.12 is the tested source environment.

`启动.bat` starts the OpenGL galaxy directly (`python main.py --gl`).

The installer creates the Desktop and Start Menu shortcuts. Running from source starts the app without creating or changing shortcuts.

## Language

Melora picks Chinese for Chinese system locale and English for every other locale. The preference can be overridden without editing files:

```powershell
python main.py --gl --lang en
$env:MELORA_LANG = "zh"; python main.py --gl
```

The setting panel and HUD follow the detected language. Lyric content itself is returned in the language of the selected source.

## Controls

| Action | Effect |
| --- | --- |
| Top-bar `SET`, `Ctrl+Alt+G`, tray "Settings" | Open tuner and lyric-source settings |
| Top-bar `FULL` / `WIN` | Enter fullscreen / return to window |
| Top-bar `LOCK`, `Ctrl+Alt+L` | Lock or unlock mouse click-through |
| `Ctrl+Alt+Y`, or `Y` when focused | Fetch and cycle alternate lyric versions |
| `+` / `-` | Shift the current song's lyric timing by ±0.25 s |
| `0` | Reset the current song's lyric offset (the global delay stays) |
| `L` | Set the current line's start to now (includes the global delay) |
| `R` | Clear failed caches for the current track and re-fetch lyrics **and** cover |
| `Esc` | Leave fullscreen/unlock, or close in window mode |
| `Ctrl+Alt+Q` | Quit |
| Tray menu | Show/unlock, settings, fetch lyrics + cover, exit fullscreen, quit |
| `Space` (Melora focused) | Play / pause |
| Numpad `4` / `6` (Melora focused) | Previous / next track |
| `Ctrl+Alt+Space` (any window) | Play / pause |
| `Ctrl+Alt+numpad 4` / `6` (any window) | Previous / next track |

Global hotkeys keep working while the visualizer is locked. The top bar and HUD appear on mouse movement and hide again after idle.

If lyrics are consistently early or late relative to what you hear, open Settings → Tuner → Lyric sync and set "Global output delay": positive values delay the lyrics, negative values advance them, range ±1000 ms, 0 turns it off. It shifts only the lyric clock, never the audio, and applies to every song. `L` now anchors the current line's start at the moment you press it, so repeated presses no longer drift ahead.

Media hotkeys control the current player only: they use the player's SMTC transport controls when available. NetEase 3.1.45 exposes no SMTC session on this machine, so that case uses the system media key, and only while no other media session is actually playing (with QQ paused in the background, the media key still reached the playing NetEase), avoiding control of a different player. With NumLock off, numpad 4/6 is treated as the arrow-key equivalent. Pressing `Space` or a global combo briefly shows “Paused / Playing / Playback toggled / Previous track / Next track” in the HUD; a player that does not accept media control reports a failure instead of faking mouse clicks.

## Lyric sources

The **Lyrics** tab lists every built-in source. Opening that tab runs a live test automatically; use "Test enabled sources" to run it again manually.

| Source | Timing | Notes |
| --- | --- | --- |
| NetEase Cloud Music | YRC; or AMLL TTML by NetEase song ID | `MUSIC_U` token optional |
| Kugou | KRC word timing | KRC decrypted locally |
| Kuwo | Synced LRC | Search + lyric endpoints |
| QQ Music | LRC; or AMLL TTML by QQ song ID | |
| LRCLIB | Synced LRC | International catalogue |
| Spotify | color-lyrics; or AMLL TTML by Spotify ID | Tries a guest token; falls back to LRCLIB |
| Apple Music | iTunes catalogue match + AMLL TTML | Storefront chosen for CJK/Latin; falls back to LRCLIB |
| Amazon Music | LRCLIB line timing | Uses player metadata; Amazon has no public lyric API, so the international lookup is the fallback |

Matching requires the complete title, artist, version marker and duration. Word-timed data is preferred when available. Plain LRC has no per-word start times, so its progress is interpolated across the line.

Third-party endpoints change with region and time; the source test shows the actual live result.

### Cover art and player metadata

Playback metadata comes from the Windows media session (SMTC) for any player that publishes one, with the window-title fallback for players that do not. QQ Music 22.22 supplies a valid SMTC position/duration while playing; if a build's SMTC timeline is zero or missing, Melora reads QQ's main-window `mm:ss` time labels as a fallback, and those labels remain readable while the window is minimised or hidden to the tray. KuGou 20.1.71.28046 exposes no SMTC timeline, so Melora reads its main-window progress Slider through UI Automation, which also remains readable while the window is minimised or hidden to the tray. Kuwo 9.6.0.0 has no SMTC session, so its window title and PlayerCore position are read (version-gated, read-only). NetEase Cloud Music 3.1.45.205680 does not expose a usable SMTC timeline on this machine, so Melora reads its engine playback clock from `cloudmusic.dll` with a unique signature and read-only memory access; this is also the fallback when a minimal NetEase SMTC session omits the timeline. No player-specific SDK is required for reading the current title, artist, position or duration. SMTC playback status reflects pause/resume directly. The local KuGou, Kuwo, QQ and NetEase samplers infer pause, resume and seek jumps from position changes and pass a seek sequence number to the lyric clock, which re-anchors immediately. A paused SMTC session left open in another player does not hide a local clock that is actively playing. Kuwo 9.6.0.0 does not publish a paused seek position in PlayerCore until playback resumes, so that seek is applied on resume.

Cover art is handled separately: the player's own SMTC thumbnail is used first; if it is absent, NetEase, QQ Music, Kugou, Kuwo, the iTunes catalogue and Deezer are queried in parallel. Kugou uses the search result's `union_cover`, Kuwo uses its `artistpicserver` endpoint, and all covers are downloaded in the background. A generated sleeve is shown immediately and replaced when a real cover arrives.

The local read depth, optional CDP commands, API endpoints and token formats are documented in [docs/API.md](docs/API.md).

I verified this end to end on this machine: NetEase Cloud Music 3.1.45 (SMTC title/artist/status/position/duration; I had verified this path earlier), QQ Music 22.22, Kugou 20.1.71 and Kuwo 9.6.0.0_W1; for Kuwo I tested pause/resume, seeking during playback and local files. I installed Spotify 1.3.14 and Amazon Music 9.4, but I do not have post-login playback results yet; I installed Apple Music 1.1795.14597.0 and accepted its EULA, and it also needs an Apple ID login before playback. Amazon Music has no public lyric API, so I fall back to player metadata plus LRCLIB.

### Optional tokens

Tokens are not required for public lookup.

- NetEase: `MUSIC_U`. Paste/import it in Settings, place it in `网易云API.txt` next to `main.py`, or set `MELORA_NETEASE_TOKEN` (the older `SILKCONTOUR_NETEASE_TOKEN` is still read).
- Spotify: access token. Paste/import it in Settings, place it in `spotify_token.txt` next to `main.py`, or set `SPOTIFY_ACCESS_TOKEN`.

## Local data

Melora stores these local files:

- `lrc_cache/` — lyric and cover cache.
- `viz_config.json` — gains, audio device, low-power mode, global output delay and lyric-source selection.
- `lyric_offsets.json` — per-song lyric timing offsets.
- Diagnostics JSON: exported from Settings → Diagnostics to a path you choose, default name `melora_diagnostics_<time>.json`; it contains the version, state, a settings summary and cache counts, never tokens, lyric text or covers.

Delete `viz_config.json` to reset settings. There is no telemetry; network access happens only when fetching lyrics, covers and catalogue data, and when checking for updates. The update check reads only the public GitHub API and sends no account data, tokens or playback content.

## Known limits

- Windows only; audio capture and media metadata use Windows interfaces.
- Spotify, Apple Music and Amazon Music use public or third-party data rather than official lyric clients; some songs fall back to LRCLIB.
- When every enabled source misses a song, the HUD reports that no lyrics were found. Press `R` to retry or `Y` for candidate versions.
- Sources without word timing only provide line-level progress.
- Third-party services can change or be region-limited; no source can guarantee every track on every network.
- The automatic update check needs the GitHub API; offline or rate-limited requests fail silently while a manual check shows the reason.
- Media hotkeys only switch the current track; there is no playlist browser. If the player supports no SMTC transport control and another media session is actively playing, Melora does not risk a system-media-key fallback and reports that the player did not respond.
- The placeholder cover in `docs/preview.png` is still the old swirl from the previous icon (no visual assets were changed in this release).

## Project layout

```
main.py             window, SMTC/playback clock, lyric HUD, entry point
gl_viz.py           OpenGL particle renderer
audio.py            WASAPI loopback and spectral analysis
netease.py          lyric/cover lookup and matching cache
smtc_state.py       SMTC session and album-art reader
melora_version.py   app version (kept in sync with installer/Melora.iss)
updates.py          GitHub release update check (public API, read-only)
diagnostics.py      diagnostics snapshot, sanitising, summary and export
palette.py          cover palette extraction
widgets.py          top bar
tuner.py            settings panel
i18n.py             Chinese/English UI selection
layer_selfcheck.py  offline synthetic checks
tests/              display, lyric clock, player sync, updates and diagnostics tests
启动.bat             source launcher for the OpenGL galaxy
launch.vbs          console-free launcher used by shortcuts
installer/          Inno Setup installer, build script and release.ps1
.github/workflows/  Windows offline-test CI
assets/melora.ico   app/shortcut/window/tray icon (16–256px frames)
assets/melora.png   512px icon (About tab and docs)
```

## License

MIT. See [LICENSE](LICENSE).

This is my personal project and is not affiliated with NetEase Cloud Music, QQ Music, Kugou, Kuwo, Spotify, Apple Music or Amazon Music.
