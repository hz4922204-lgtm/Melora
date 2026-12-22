# Melora

A Windows desktop music visualizer I built. It captures system output, reads the current track from the Windows media session, and turns the audio into a GPU particle ring with synced lyrics and cover-derived colour.

[简体中文](README.zh-CN.md)

![Melora preview](docs/preview.png)

## Current status

**v1.0.0 · 2026-12-22 · Available**

- Platform: targets Windows 10 / 11 64-bit; I tested it on Windows 10 22H2 (Build 19045).
- Download: [GitHub Releases](https://github.com/hz4922204-lgtm/Melora/releases/latest).
- What I changed in this release: pause/resume detection, lyric-clock re-anchoring after seeking, read-only local KuGou/Kuwo probes, extra cover sources, and one-key lyric/cover refetch (`R`).
- Players I support: NetEase Cloud Music, QQ Music, Kugou, Kuwo, Spotify, Apple Music, Amazon Music and any other player that publishes SMTC.
- What I have actually tested: NetEase Cloud Music 3.1.45, QQ Music 22.22, Kugou 20.1.71 and Kuwo 9.6.0.0_W1; for Kuwo I tested pause/resume, seeking during playback and local files.
- Spotify, Amazon Music and Apple Music: I installed and wired them up, but real playback requires signing in to each account; I do not have post-login playback results yet.
- Limits I know about: Kuwo 9.6.0.0 writes a paused seek to PlayerCore only when playback resumes; KuGou's UIA slider disappears while minimized and re-syncs when the window returns; my builds are unsigned; I have not tested Windows 11 separately.

See [CHANGELOG.md](CHANGELOG.md) for the full change list.

## Features

- GPU particle rendering with OpenGL (`--gl`), with an automatic QPainter fallback.
- WASAPI loopback capture: it listens to what the machine is playing, not to a microphone.
- Windows SMTC metadata: title, artist, playback position, duration and album art, with window-title fallback.
- Audio-reactive channels: kick, bass, vocal, high transient, piano/pluck, stereo width, spectral centroid.
- Synced lyric HUD with per-word progress when YRC, KRC or TTML timing is available.
- Strict matching by title, artist, version marker and duration, cached locally.
- Lyric sources: NetEase Cloud Music, Kugou, Kuwo, QQ Music, LRCLIB, Spotify, Apple Music and Amazon Music.
- Local fallbacks for players with incomplete media sessions: a read-only KuGou UI Automation clock and a version-gated Kuwo PlayerCore reader. The local samplers detect pauses/resumes and seek jumps, and issue an explicit sequence number so the lyric clock re-anchors immediately after a seek.
- Settings panel: channel gains, presets, output device, low-power mode, lyric-source switches, live source tests and token import.

## Requirements

- Windows 10 or Windows 11, 64-bit.
- I tested this on Windows 10 22H2 (Build 19045) with Python 3.12.8. I have not tested Windows 11 separately; Melora only uses SMTC, WASAPI loopback and Qt APIs present on both systems, and keeps the window-title and QPainter fallbacks.
- A working OpenGL driver for GPU mode.
- Dependencies are listed in `requirements.txt`. Tested versions: PyQt6 6.11.0, numpy 2.5.3, Pillow 12.3.0, psutil 7.2.2, SoundCard 0.4.6, pywin32 312, winsdk 1.0.0b10, pywinauto 0.6.9.

## Install and run

### Windows installer / portable build (no Python required)

End users should use the standalone build:

- **Installer:** download `Melora-Setup.exe` from [GitHub Releases](https://github.com/hz4922204-lgtm/Melora/releases/latest) and run it. It installs per-user to `%LOCALAPPDATA%\Programs\Melora`, creates Desktop and Start Menu shortcuts, registers an uninstall entry in Windows Settings, and launches Melora. Administrator rights and Python are not required.
- **Portable:** download the standalone zip, extract it and run `Melora.exe`. Python and pip are not required.

The standalone executables are built with PyInstaller and bundle CPython, PyQt6, numpy, winsdk, SoundCard and the other dependencies. They are unsigned, so Windows SmartScreen may show an "unknown publisher" prompt on a new machine.

### From source

```powershell
py -m pip install -r requirements.txt
python main.py --gl
```

or double-click **`启动.bat`**.

If you see `ModuleNotFoundError: No module named 'PyQt6'`, the `python` chosen by the script has no dependencies installed. Either use the standalone build, or install `requirements.txt` into that same interpreter, for example `py -3.12 -m pip install -r requirements.txt`. Python 3.12 is the tested source environment.

`启动.bat` starts GPU mode first. If the GPU process exits with an error, it automatically starts once more in normal mode (`python main.py`). If you need to start without GPU directly, use `python main.py`.

The first launch creates a **Melora** shortcut on the desktop and in the program folder. The icon is the app's deep-blue three-arm spiral placeholder cover (`assets/melora.ico`). The desktop shortcut uses `launch.vbs` so no console window is left visible.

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
| `+` / `-` | Shift lyric timing by ±0.25 s |
| `0` | Reset lyric offset |
| `L` | Sync lyrics using the current line |
| `R` | Clear failed caches for the current track and re-fetch lyrics **and** cover |
| `Esc` | Leave fullscreen/unlock, or close in window mode |
| `Ctrl+Alt+Q` | Quit |
| Tray menu | Show/unlock, settings, fetch lyrics + cover, exit fullscreen, quit |

Global hotkeys keep working while the visualizer is locked. The top bar and HUD appear on mouse movement and hide again after idle.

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

Playback metadata comes from the Windows media session (SMTC) for any player that publishes one, with the window-title fallback for players that do not. No player-specific SDK is required for reading the current title, artist, position or duration. SMTC playback status reflects pause/resume directly. The local KuGou and Kuwo samplers infer pause, resume and seek jumps from position changes and pass a seek sequence number to the lyric clock, which re-anchors immediately. Kuwo 9.6.0.0 does not publish a paused seek position in PlayerCore until playback resumes, so that seek is applied on resume.

Cover art is handled separately: the player's own SMTC thumbnail is used first; if it is absent, NetEase, QQ Music, Kugou, Kuwo, the iTunes catalogue and Deezer are queried in parallel. Kugou uses the search result's `union_cover`, Kuwo uses its `artistpicserver` endpoint, and all covers are downloaded in the background. A generated sleeve is shown immediately and replaced when a real cover arrives.

The local read depth, optional CDP commands, API endpoints and token formats are documented in [docs/API.md](docs/API.md).

I verified this end to end on this machine: NetEase Cloud Music 3.1.45 (SMTC title/artist/status/position/duration; I had verified this path earlier), QQ Music 22.22, Kugou 20.1.71 and Kuwo 9.6.0.0_W1; for Kuwo I tested pause/resume, seeking during playback and local files. I installed Spotify 1.3.14 and Amazon Music 9.4, but I do not have post-login playback results yet; I installed Apple Music 1.1795.14597.0 and accepted its EULA, and it also needs an Apple ID login before playback. Amazon Music has no public lyric API, so I fall back to player metadata plus LRCLIB.

### Optional tokens

Tokens are not required for public lookup.

- NetEase: `MUSIC_U`. Paste/import it in Settings, place it in `网易云API.txt` next to `main.py`, or set `MELORA_NETEASE_TOKEN` (the older `SILKCONTOUR_NETEASE_TOKEN` is still read).
- Spotify: access token. Paste/import it in Settings, place it in `spotify_token.txt` next to `main.py`, or set `SPOTIFY_ACCESS_TOKEN`.

Both token files are covered by `.gitignore`. Do not commit them.

## Local data

Melora writes these locally and does not include them in the repository:

- `lrc_cache/` — lyric and cover cache.
- `viz_config.json` — gains, audio device, low-power mode and lyric-source selection.
- `lyric_offsets.json` — per-song lyric timing offsets.

Delete `viz_config.json` to reset settings. There is no telemetry; network access happens only when fetching lyrics, covers and catalogue data.

## Known limits

- Windows only; audio capture and media metadata use Windows interfaces.
- Spotify, Apple Music and Amazon Music use public or third-party data rather than official lyric clients; some songs fall back to LRCLIB.
- When every enabled source misses a song, the HUD reports that no lyrics were found. Press `R` to retry or `Y` for candidate versions.
- Sources without word timing only provide line-level progress.
- Third-party services can change or be region-limited; no source can guarantee every track on every network.

## Project layout

```
main.py             window, SMTC/playback clock, lyric HUD, entry point
gl_viz.py           OpenGL particle renderer
visualizer.py       QPainter renderer fallback
audio.py            WASAPI loopback and spectral analysis
netease.py          lyric/cover lookup and matching cache
smtc_state.py       SMTC session and album-art reader
palette.py          cover palette extraction
widgets.py          top bar
tuner.py            settings panel
i18n.py             Chinese/English UI selection
layer_selfcheck.py  offline synthetic checks
启动.bat             GPU-first launcher with normal-mode fallback
launch.vbs          console-free launcher used by shortcuts
make_shortcut.vbs   creates the Melora shortcuts
assets/melora.ico   application/shortcut icon
```

## License

MIT. See [LICENSE](LICENSE).

This is my personal project and is not affiliated with NetEase Cloud Music, QQ Music, Kugou, Kuwo, Spotify, Apple Music or Amazon Music.
