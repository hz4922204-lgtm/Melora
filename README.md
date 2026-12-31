# Melora

<img src="assets/melora.png" width="88" align="right" alt="Melora icon">

A Windows desktop music visualizer I built. It captures system output, reads the current track from the Windows media session, and turns the audio into a GPU particle ring with synced lyrics and cover-derived colour.

[简体中文](README.zh-CN.md)

![Melora demo](docs/demo.gif)

[Demo video (1080p)](https://github.com/hz4922204-lgtm/Melora/releases/download/v1.2.3/Melora-demo-1080p.mp4) · [Vertical 9:16](https://github.com/hz4922204-lgtm/Melora/releases/download/v1.2.3/Melora-demo-vertical-1080x1920.mp4). The demo uses an original synthetic track and original cover artwork.

## Current status

**v1.2.3 · 2026-12-31 · Available**

- Platform: targets Windows 10 / 11 64-bit; I tested it on Windows 10 22H2 (Build 19045).
- Download: [GitHub Releases](https://github.com/hz4922204-lgtm/Melora/releases/latest).
- What I fixed in this release: v1.2.2 recordings played the galaxy slower than the real window and froze for the last 1–3 seconds. The HUD blend took 21–24 ms per frame, so the encoder only produced 20–25 fps while the video timeline assumed 30 fps; frames were stretched into slow motion and the stop was padded with a frozen last frame. Now only the non-transparent HUD pixels are blended (4–5 ms), every frame is timestamped by the real wall clock, missed slots are skipped instead of stretched (the video drops frames rather than slowing down), and the final-frame padding is capped at 0.4 s. Windowed 1280×720 holds 30 fps and fullscreen 720p stays real-time at about 26 fps on this machine. Album art/artist alignment, window-only capture with the composited lyric HUD, per-catalogue cover caching, the icon, media hotkeys, About/Diagnostics, tests and release tooling from v1.2.2/v1.2.1/v1.2.0 are retained. The render formulas, shaders, particle counts and HUD layout stay unchanged.
- Players I support: NetEase Cloud Music, QQ Music, Kugou, Kuwo, Spotify, Apple Music, Amazon Music and any other player that publishes SMTC.
- What I have actually tested: NetEase Cloud Music 3.1.45.205680 (read-only engine clock on a build with no usable SMTC timeline; real mouse seeks while playing, pause, a seek while paused and resume were verified against a live Melora window; media hotkeys paused/resumed and changed tracks through the system media key), QQ Music 22.22 (SMTC playback and pause plus media control; window time labels also readable when minimised or hidden to the tray), Kugou 20.1.71.28046 (UIA progress slider playback and pause; still readable when minimised or hidden to the tray) and Kuwo 9.6.0.0_W1 (PlayerCore read-only position). The About/Diagnostics tabs, update checks, diagnostics export and both hotkey layers were verified in a live window; cover alignment was verified with real provider responses for all three catalogues and with a live NetEase session; window-only recording was tested in the live window, the PyInstaller frozen build and the installed build; recording pacing was measured frame by frame (windowed 1280×720 at 30 fps with no frozen tail; fullscreen 720p real-time at about 26 fps; full-window occluder and cursor never captured); 93 offline tests.
- Spotify, Amazon Music and Apple Music: I installed and wired them up, but real playback requires signing in to each account; I do not have post-login playback results yet.
- Limits I know about (v1.2.3 installer): NetEase's read-only clock depends on the signature of the tested 3.1.45.205680 build and falls back if the client changes; QQ's window-time fallback is second-resolution (SMTC still wins when its timeline is usable, and the labels also work while the window is minimised or hidden); KuGou's UIA slider stays readable while its main window is minimised or hidden to the tray, and falls back to the last position plus the monotonic clock if the window is gone or UIA is unavailable; Kuwo 9.6.0.0 writes a paused seek to PlayerCore only when playback resumes; the automatic update check needs the GitHub API and fails silently offline or when rate-limited; media hotkeys control the current player only and have no playlist browser; a cover is shown only from the player's SMTC thumbnail or the active player's own catalogue (NetEase, QQ Music, Kugou, Kuwo) — players without a mapped catalogue show the generated sleeve rather than a guessed web cover, and catalogue art can still differ from a specific edition; recording targets 30 fps but captures only Melora's own window plus the lyric HUD: windowed 1280×720 held 30 fps, fullscreen 1080p→720p dropped to about 26 fps while staying real-time, and under heavy load it drops frames rather than slowing down (only a stalled encoder can leave up to 0.4 s of frozen last frame); no microphone or camera, and multi-monitor/mixed-DPI recording is untested; my builds are unsigned. I verified the display fixes on Windows 10 1920x1080; the pre-merge Windows 11 single-display check is recorded in the fix notes, I have not re-tested Windows 11 myself, and mixed-DPI multi-monitor setups are untested.

See [CHANGELOG.md](CHANGELOG.md) for the full change list.

## v1.2.3 changes (2026-12-31)

This release fixes a severe recording defect in v1.2.2: the saved video showed the galaxy slower than the live window and froze for the last 1–3 seconds. Downloads and SHA-256 hashes are on the [v1.2.3 release](https://github.com/hz4922204-lgtm/Melora/releases/tag/v1.2.3). Everything from v1.2.2 (cover alignment, window-only capture with the composited lyric HUD) and earlier releases is retained; the render formulas, shaders, particle counts and HUD layout are unchanged.

- Root cause (measured): the HUD overlay blend converted the whole plate to float32 and took 21–24 ms per frame. With encoding at about 6 ms, the encoder thread produced only 20–25 fps, but the video timeline was fixed at 30 fps. Content was therefore played at roughly 0.7–0.8× speed, and at stop the last frame was repeated until the wall-clock duration was reached — the “video keeps playing, picture frozen” tail. Extra load (such as bringing NetEase forward with the Win key) made the encoder slower and the freeze longer. Window capture itself did not stall: while a full-window magenta occluder and the cursor covered Melora, Windows Graphics Capture still delivered about 30–44 window frames per second.
- Fix: the overlay now blends only HUD pixels with alpha > 0 (about 7.9% of the plate) using uint16 integer maths, cutting the blend to about 4–5 ms with at most one colour level of difference. Every encoded frame is stamped from the real wall clock; if the encoder falls behind, missed slots are skipped instead of being stretched (frames are dropped, the video stays real-time), and the last-frame padding at stop is capped at 0.4 s. Result duration is derived from the final PTS instead of the encoded frame count.
- Verification: **93 offline tests** pass (3 new tests: wall-clock frame slots, capped tail padding, transparent HUD pixels leaving the frame untouched). A **41-check** live audit passed: 1280×720 windowed recording at a true 30 fps (172 frames / 5.733 s, longest still run 1 frame, last-10-frame motion mean 3.07) while a full-window magenta occluder (921,600 desktop pixels) and the cursor covered Melora, with the HUD composited and zero occluder pixels; fullscreen 720p stayed real-time at 26.17 fps (82 frames / 3.13 s, no frozen run) and 480p close-save ran at 30 fps (67 frames / 2.23 s, zero still frames). Pacing probes measured 29–30 encoded frames per second and content timestamps within 0.072 s of capture time under full occlusion, and no frozen run with three extra CPU-burning processes (332 frames / 11.2 s, timestamps within 0.242 s). The 38-check v1.2.2 live audit still passes.
- Recording: windowed 1280×720 holds 30 fps; fullscreen 1080p→720p records at about 26 fps on this machine but remains real-time. Under heavy load the video may drop frames, but it no longer plays in slow motion; only a stalled encoder can leave up to 0.4 s of frozen last frame.
- Frozen build: **26/26 checks** passed on the final PyInstaller `Melora.exe` driven only by the real `Ctrl+Alt+R`: 1280×720, 221 frames, 9.03 s, 12,486,312 bytes, 24.65 fps in that run (some slots were skipped; another run reached 30.0 fps / 271 frames — both stayed real-time with no frozen run), longest still run 0 frames, last-10-frame motion mean 5.96, AAC stereo with the 440 Hz tone, occluder and cursor absent from all sampled frames, HUD present, `WDA=0x11`, no temp files, clean exit 0, and `--probe` reports 1.2.3.
- Release and install check (2026-12-31): v1.2.3 is published on GitHub Releases and set as Latest; all five asset sizes and SHA-256 hashes match the local build, and the v1.2.2 release and assets are untouched. The installer silently upgraded v1.2.2 (exit code 0); Installed apps reports version 1.2.3; config, per-song offsets and token hashes are unchanged and all 769 pre-existing `lrc_cache` files were preserved by the installer. The installed `Melora.exe` matches the final frozen build (`A215FD64BFD12AD3BC448CE83F657FB4BCEB7426FD61082D5A62E5F8981F98A5`); the installed-build recording audit passed **26/26** at 29.38 fps (1280×720, 191 frames, 6.5 s, longest still run 1 frame, last-10-frame motion mean 4.34, AAC stereo 440 Hz, occluder and cursor absent, HUD present, `--probe` reports 1.2.3); the desktop shortcut description was updated to `Melora 1.2.3` and launched successfully; CI passed on the release commit `cf85f37` (run `52977072238`).
- Not done yet: region/window pickers, camera, microphone, picture-in-picture, 60 fps or a software guarantee of 30 fps under all loads; live testing on multiple monitors, mixed DPI or Windows 11.

## v1.2.2 changes (2026-12-31)

This release fixes cover/artist alignment and makes recording capture only Melora's own window; downloads and SHA-256 hashes are on the [v1.2.2 release](https://github.com/hz4922204-lgtm/Melora/releases/tag/v1.2.2). The icon, media hotkeys, About/Updates, Diagnostics, recording, tests and release tooling from v1.2.0/v1.2.1 are retained. The render formulas, shaders, particle counts and HUD layout are unchanged.

- Cover and labels: the same track can have different artwork on each catalogue (`Splendid Radiance` is a white-haired illustration on NetEase and a dark portrait on QQ Music and Kugou). Melora no longer races six cover sources; it uses the player's own SMTC thumbnail first, then only the active player's catalogue (NetEase → NetEase, QQ Music → QQ Music, Kugou → Kugou, Kuwo → Kuwo), cached per catalogue. A player without a mapped catalogue and without a thumbnail shows the generated sleeve instead of a guessed web cover. The title and artist in the HUD stay those of the player; lyric-provider metadata only fills a missing field.
- Recording: Windows Graphics Capture now records only Melora's main window (`window_hwnd`, cursor capture off) — no desktop, other applications or mouse pointer, even when another window covers Melora. The lyric HUD is a separate transparent window, so it is rendered to a premultiplied BGRA snapshot 33 times a second and alpha-composited over the captured frames in the encoder; the video keeps the lyrics, current track and progress bar. Resolution choices follow the window (“Follow window”, 720p, 480p …; never upscaling): windowed is the 1280×720 window, fullscreen follows the 1920×1080 screen. 30 fps H.264 + AAC 48 kHz stereo, optional system audio, the output folder and close-while-recording save are unchanged.
- Verification: **90 offline tests** pass (new `tests/test_cover_alignment.py` with 9 tests, plus 2 new HUD compositing tests in `tests/test_recorder.py`). A **38-check** live audit passed: real provider responses return the three distinct covers, no-source returns nothing, the per-catalogue cache returns each cover separately, the player's artist is kept, and a live NetEase session uses NetEase; 1280×720 recording with a 440 Hz test tone (5.70s, 170 frames, AAC stereo, ffmpeg clean) has no occluder pixels while a 500×420 magenta window and the cursor cover Melora, and keeps the HUD; fullscreen 720p silent (3.2s) and 480p close-save (2.23s) both keep the HUD and exclude the occluder.
- Frozen build: **25/25 checks** passed on the final PyInstaller `Melora.exe` driven only by the real `Ctrl+Alt+R`: 1280×720/30 fps (8.93s, 268 frames, 10,776,439 bytes, AAC stereo with the 440 Hz tone), occluder and cursor absent from the four sampled frames (0 magenta pixels; HUD bright pixels 2,742 / 2,665 / 2,538 / 2,352), `WDA=0x11`, no temp files, clean exit 0, and `--probe` reports 1.2.2.
- Release and install check (2026-12-31): v1.2.2 is published on GitHub Releases and set as Latest; all five asset sizes and SHA-256 hashes match the local build, and the v1.2.1 release and assets are untouched. The installer silently upgraded v1.2.1 (exit code 0); Installed apps reports version 1.2.2; config, per-song offsets and token hashes are unchanged and all 759 pre-existing `lrc_cache` files were preserved by the installer. The installed `Melora.exe` matches the final frozen build (`AECA1294F0B652DD1E1EF43CC7BE104BE9CF1B4DD838040ED116190AAD5AA11E`); the installed-build window-recording audit passed **25/25** (1280×720/30 fps, 6.30s, 188 frames, AAC stereo 440 Hz, occluder and cursor absent, HUD present, `--probe` reports 1.2.2); the desktop shortcut description was updated to `Melora 1.2.2` and launched successfully; CI passed on the release commit `eb11178` (run `52970445529`).
- Not done yet: region/window pickers, camera, microphone, picture-in-picture or 60 fps; live testing on multiple monitors, mixed DPI or Windows 11; older Windows (before Windows 10 1903) has no whole-screen fallback because recording now relies on Windows Graphics Capture. Covers for players without a mapped catalogue rely on their SMTC thumbnail.

## v1.2.1 changes (2026-12-31)

This release adds built-in screen recording on top of v1.2.0; downloads and SHA-256 hashes are on the [v1.2.1 release](https://github.com/hz4922204-lgtm/Melora/releases/tag/v1.2.1). The icon, media hotkeys, About/Updates, Diagnostics, tests and release tooling from v1.2.0 are retained.

- Press `Ctrl+Alt+R` to start recording; press the same hotkey again while recording to stop and save. A “Preparing…” pill appears first, then becomes a `REC` pill with a timer once the first frame arrives; stopping shows “Saving…” and the HUD briefly reports the file name. Settings → Recording also has Start/Stop.
- It records the whole screen containing Melora (including the mouse pointer and any other windows already on that screen), not just the Melora window. The default folder is the current user's Videos folder on C: (`%USERPROFILE%\Videos`); files are named `Melora_<date>_<time>.mp4`. The folder is created before the first recording if missing.
- Settings → Recording changes the output folder (change, open, reset to default) and resolution. Resolution choices never upscale and keep the screen aspect ratio; on a 1920×1080 screen they are Follow screen / 720p / 480p, with Follow screen as the default. Output is 30 fps MP4 (H.264 video, AAC 48 kHz stereo system audio). System audio is recorded by default and can be turned off for a silent video.
- The `REC` pill is a separate top-most prompt. It is excluded from Melora's own recordings through the Windows “exclude from capture” flag, so it does not appear in the saved video. Starting from Settings tucks the settings panel away so it is not recorded, then restores it after saving.
- Closing the window while recording stops and saves first. An invalid or unwritable output folder reports the reason and leaves no partial video. Temporary files (dotfiles in the output folder) are cleaned up after saving or after a failure.
- Verification: the offline suite grew from 66 to **79 tests**, all passing (new `tests/test_recorder.py`). A **64-check** live audit with the real window and real hotkey passed: 1080p with system audio (AAC stereo and a detectable 440 Hz test tone), 720p video-only, 480p, starting from the button, changing and resetting the output folder, an invalid output folder, closing while recording, and the prompt being absent from recorded 1080p frames (template difference about 40–52; it would be near 0 if captured). On screen the pill is now a clean rounded capsule whose corners match the surrounding desktop — the earlier square light frame came from Qt's bitmap mask not actually clipping the window; it now uses a native Win32 rounded window region, with a screenshot regression check. The audit is saved as `_audit/live_recording_check.json`.
- Frozen build: **19/19 checks** passed on the PyInstaller `Melora.exe`: driven only by the real `Ctrl+Alt+R`, it recorded 1080p/30 fps with AAC system audio (4.64s, 139 frames, 8,545,495 bytes, 440 Hz test tone); the pill still had `WDA_EXCLUDEFROMCAPTURE=0x11` and was absent from the video (template difference 49.24–49.30); no temp files remained; closing the main window exited with code 0. The first “Preparing…” after a rebuild took about 3.8–4.4s; once the DLLs are cached it is about 1.0–1.2s. The onedir build is about 248.5 MB with one copy of FFmpeg under `av.libs`; it does not bundle OpenCV, Cython, IPython, Matplotlib, Pandas or SQLAlchemy.
- Release and install check (2026-12-31): v1.2.1 is published on GitHub Releases and set as Latest; all five asset sizes and SHA-256 hashes match the local build, and the v1.2.0 / v1.1.1 releases and assets are untouched. The installer silently upgraded v1.2.0 (exit code 0); Installed apps shows `Melora 1.2.1`; config, per-song offsets and token hashes are unchanged and all 744 `lrc_cache` files were retained. The installed-build recording audit passed **20/20** (1080p/30 fps, AAC 440 Hz tone, prompt absent, `--probe` reports 1.2.1). The desktop shortcut `Melora.lnk` targets the latest installed build and was launched successfully; CI passed on the release commit.
- Dependencies: `windows-capture` (Windows Graphics Capture) and `av` (PyAV/FFmpeg H.264+AAC encoding). The `opencv-python` package declared by `windows-capture` is only for its own `save_image` helper; Melora never calls it and excludes OpenCV from the frozen build. Third-party licences and source links are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- Not done yet: choosing a window/region, camera, microphone, 60 fps; live testing on multiple monitors, mixed DPI or Windows 11; prompt exclusion on Windows older than Windows 10 2004. Exclusion uses `WDA_EXCLUDEFROMCAPTURE`; on older systems the prompt is shown briefly before capture starts and is hidden during recording.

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
- Built-in window recording: `Ctrl+Alt+R` starts/stops recording **Melora's own window** plus the composited lyric HUD; configurable output folder and resolution, defaulting to the Videos folder on C:, Follow window, 30 fps target (real-time: late slots are dropped, not stretched), H.264 + AAC system audio; the desktop, other applications, the mouse pointer and the `REC` prompt are never captured.
- Lightweight media hotkeys: Space and numpad track controls, with no playlist or persistent media buttons.

## Requirements

- Windows 10 or Windows 11, 64-bit.
- I tested this on Windows 10 22H2 (Build 19045) with Python 3.12.8. The pre-merge display check also covered one Windows 11 display at 150% scaling; I have not re-tested Windows 11 myself. Melora keeps SMTC, WASAPI loopback, Qt and window-title fallbacks.
- A working OpenGL driver. Melora shows an error screen if OpenGL cannot start.
- Dependencies are listed in `requirements.txt`. Tested versions: PyQt6 6.11.0, numpy 2.5.3, Pillow 12.3.0, psutil 7.2.2, SoundCard 0.4.6, pywin32 312, winsdk 1.0.0b10, pywinauto 0.6.9, av 19.0.2, windows-capture 2.0.1.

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
| `Ctrl+Alt+R` (any window) | Start recording; press again while recording to stop and save. Settings → Recording also has Start/Stop |

Global hotkeys keep working while the visualizer is locked. The top bar and HUD appear on mouse movement and hide again after idle.

If lyrics are consistently early or late relative to what you hear, open Settings → Tuner → Lyric sync and set "Global output delay": positive values delay the lyrics, negative values advance them, range ±1000 ms, 0 turns it off. It shifts only the lyric clock, never the audio, and applies to every song. `L` now anchors the current line's start at the moment you press it, so repeated presses no longer drift ahead.

Media hotkeys control the current player only: they use the player's SMTC transport controls when available. NetEase 3.1.45 exposes no SMTC session on this machine, so that case uses the system media key, and only while no other media session is actually playing (with QQ paused in the background, the media key still reached the playing NetEase), avoiding control of a different player. With NumLock off, numpad 4/6 is treated as the arrow-key equivalent. Pressing `Space` or a global combo briefly shows “Paused / Playing / Playback toggled / Previous track / Next track” in the HUD; a player that does not accept media control reports a failure instead of faking mouse clicks.

Recording: press `Ctrl+Alt+R` or use Settings → Recording to start; press the same hotkey again to stop and save. It records only Melora's own window — the visualizer and top bar — at a 30 fps target; the desktop, other applications and the mouse pointer never enter the video, even when another window covers Melora or the pointer is over it. Melora's lyric HUD is a separate transparent window, so it is rendered to an image and composited over the captured frames: the saved video keeps the lyrics, current-track line and progress bar without capturing anything around Melora. The `REC` pill and the settings panel are outside the captured window and never appear in the video. The default folder is the Videos folder on C:; Settings → Recording changes the folder and resolution (choices never upscale and keep the window aspect ratio; windowed it follows the 1280×720 window, fullscreen it follows the 1920×1080 screen), and system audio can be turned off. Output is H.264 + AAC MP4; frames are timestamped by real time, so if encoding falls behind the video drops frames and stays real-time instead of playing in slow motion, and the stop padding is capped at 0.4 s. While recording, plain `R` (without Ctrl+Alt) still re-fetches lyrics and cover; only `Ctrl+Alt+R` starts and stops recording.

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

Cover art is handled separately: the player's own SMTC thumbnail is used first; if it is absent, only the catalogue that belongs to the active player is queried — NetEase for NetEase Cloud Music, QQ Music for QQ Music, Kugou for Kugou and Kuwo for Kuwo. The same recording can have different artwork on each service (`Splendid Radiance` is a white-haired illustration on NetEase and a dark portrait on QQ Music and Kugou), so sources are never raced and covers are cached per catalogue. A player without a mapped catalogue and without an SMTC thumbnail shows the generated sleeve; Melora does not guess a web cover for it. The title and artist shown in the HUD come from the player; lyric-provider metadata only fills in a missing field. A generated sleeve is shown immediately and replaced when the real cover arrives.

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
- Recording MP4s — by default `%USERPROFILE%\Videos\Melora_<date>_<time>.mp4`; change the folder in Settings → Recording. Temporary files are dotfiles in the same folder and are removed after saving or after a failure.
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
- Window recording: it captures only Melora's own window, so there is no region or window picker; 30 fps is the target, not a guarantee under load — windowed 1280×720 held 30 fps while fullscreen 1080p→720p recorded at about 26 fps on this machine, and frames may be dropped to keep the video real-time (no slow motion; only a stalled encoder can leave up to 0.4 s of frozen last frame). No microphone, camera or picture-in-picture, and audio is system playback only. Multi-monitor and mixed-DPI recording are untested. The window capture requires Windows Graphics Capture (Windows 10 1903 or newer, tested on Windows 10 22H2); on a display with mixed scaling, the captured window uses its physical pixels.
- The `REC` pill is a separate top-most window and never part of the captured window; it still sets `WDA_EXCLUDEFROMCAPTURE` as a second line of defence for screen captures. If system audio is unavailable, the video is still saved silently; the pill marks it “video only” and the HUD/settings explain after stopping.
- Cover alignment: the cover comes from the player's SMTC thumbnail or the active player's own catalogue; a player with no mapped catalogue (Spotify, Apple Music, Amazon Music and others) relies on its SMTC thumbnail and otherwise shows the generated sleeve. Catalogue artwork is matched strictly and cached per catalogue, but it may still differ from a particular edition or remaster.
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
recorder.py         built-in recording: WGC window capture, HUD compositing, encoding/muxing, REC pill
palette.py          cover palette extraction
widgets.py          top bar
tuner.py            settings panel
i18n.py             Chinese/English UI selection
layer_selfcheck.py  offline synthetic checks
tests/              display, lyric clock, player sync, updates, diagnostics, cover alignment and recorder tests
启动.bat             source launcher for the OpenGL galaxy
launch.vbs          console-free launcher used by shortcuts
installer/          Inno Setup installer, build script and release.ps1
.github/workflows/  Windows offline-test CI
assets/melora.ico   app/shortcut/window/tray icon (16–256px frames)
assets/melora.png   512px icon (About tab and docs)
```

## License

Melora's own source is MIT; see [LICENSE](LICENSE). The PyAV/FFmpeg and windows-capture components used by the recorder are covered by the licences and source links in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

This is my personal project and is not affiliated with NetEase Cloud Music, QQ Music, Kugou, Kuwo, Spotify, Apple Music or Amazon Music.
