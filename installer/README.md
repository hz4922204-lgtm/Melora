# Melora installer

The Windows installer is built with Inno Setup 6.7.4 and the official
Simplified Chinese language file from the Inno Setup source tree.

## Build

Requirements:

- Python 3.12 with the project's dependencies
- Inno Setup 6.7.4+
- `ChineseSimplified.isl` in Inno Setup's `Languages` folder

From the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File .\installer\build_installer.ps1
```

Pass `-InnoSetupCompiler` if `ISCC.exe` is not in the default locations.
The script runs PyInstaller, stages the runtime files, and writes
`release\Melora-Setup.exe`.

## Release

From the repository root, with a clean `main` that contains `origin/main`
(local release commits may be ahead) and `gh` logged in:

```powershell
powershell -ExecutionPolicy Bypass -File .\installer\release.ps1 -Version 1.2.4
```

The script checks the version/tag/working tree, reads release notes from the
`## v1.2.4` section of `CHANGELOG.md` (or `-NotesFile`), updates
`melora_version.py` and `installer/Melora.iss` together, runs the offline
tests, layer self-check and native check, builds `Melora-Setup.exe`, creates
`Melora-v1.2.4-Windows-Standalone.zip` and the git-archive source zip,
computes SHA-256, commits and tags `v1.2.4`, pushes `main` and the tag, and
creates the GitHub release with the installer, both zips and any existing demo
videos.  A `## 下载与校验` section with each asset's size and SHA-256 is
appended to the release notes automatically.  `-BuildOnly` stops after the installer and standalone zip (nothing is
committed, pushed or uploaded); `-SkipTests` skips the test step; `-Python`
and `-GhCli` override the executable paths.

`make_zip.py` is the standalone-zip helper used by the release script; it
writes forward-slash entries without directory entries, matching the previous
releases.

The v1.2.4 PyInstaller onedir bundle is 184.8 MB / 870 files — the
recorder-free dependency set, matching v1.2.0 (v1.2.3 was 252.2 MB / 947
files because it bundled `av`/FFmpeg and `windows-capture`). The v1.2.4
installer is 52,229,442 bytes (SHA-256
`84FF6AFF2DE6B137337A91785856E318A61E88D9B14CF941B50FEB5B026F7B47`).

## Behaviour

- This is the recorder-free build: it does not bundle `av`/FFmpeg or
  `windows-capture`, and the app has no recording hotkey, settings tab or
  `REC` overlay. Use OBS Studio, Xbox Game Bar or another dedicated recorder
  if you need video.
- Installs per user to `%LOCALAPPDATA%\Programs\Melora`, without administrator
  rights.
- Creates Desktop and Start Menu shortcuts that launch `Melora.exe --gl`.
- Registers the app in Windows Installed apps with a working uninstaller.
- Stops a running Melora instance before replacing files.
- Removes the old IExpress uninstall entry and obsolete `uninstall.ps1`.
- Preserves `lrc_cache\`, `viz_config.json`, `lyric_offsets.json` and token
  files across upgrades.
- On interactive uninstall, asks whether to remove local cache, config and
  token files. Silent uninstall leaves them in place.
- Removes `_internal`, `assets`, `docs` and the install folder when they are
  left empty after uninstall.

## Verified on Windows 10 22H2

- silent upgrade over the old IExpress install while Melora was running;
- running instance closed by the installer;
- legacy uninstall registry entry removed and version shown as 1.1.1;
- Desktop and Start Menu shortcuts point to `Melora.exe --gl`;
- user caches, settings and token files retained across upgrade;
- silent uninstall removed app files, shortcuts and Installed apps entry while
  keeping user data;
- reinstall recreated the app and shortcuts.

### v1.1.1 verification (2026-12-30)

- `Melora-Setup.exe` (51,841,634 bytes, SHA-256
  `4769F93A99FD044F290195BD837D940286F66B11E21E368EB8AF830EDE39237D`)
  installed silently over the existing v1.1.0 install with exit code 0.
- Installed apps shows `Melora 1.1.1`; the installed README/CHANGELOG are the
  v1.1.1 versions and `Melora.exe` was replaced.
- `viz_config.json`, `lyric_offsets.json` and `网易云API.txt` kept identical
  SHA-256 hashes; all 745 files under `lrc_cache\` were retained.
- The installed `Melora.exe --gl` started with a visible 1280x720 window,
  stayed responsive, rendered the current track and exited cleanly;
  `melora_crash.log` stayed at 0 bytes.

### v1.2.4 verification (2027-01-01)

- `Melora-Setup.exe` (52,229,442 bytes, SHA-256
  `84FF6AFF2DE6B137337A91785856E318A61E88D9B14CF941B50FEB5B026F7B47`)
  installed silently over the existing v1.2.3 install with exit code 0.
- Installed apps reports version 1.2.4; `Melora.exe` matches the final
  frozen build (`18CEA5C01D0B84CEB421817AA7B5504044E4FBDE78F49C49CC58D80E148B07CB`,
  8,518,579 bytes). The installed tree is 1,654 files / 218.5 MB (v1.2.3 was
  1,709 / 288.2 MB) and contains no `recorder`, `windows_capture`, `av.libs`,
  `ffmpeg` or `libx264` entries.
- `viz_config.json`, `lyric_offsets.json` and `网易云API.txt` kept identical
  SHA-256 hashes; all 795 pre-existing files under `lrc_cache\` were present
  and unchanged immediately after installation. Running the installed app
  then applied the existing `prune_cache` cap (240 cover files; 538 lyric
  entries remained), clearing 17 older cover images.
- The installed `Melora.exe --probe` reports `version: 1.2.4` and its `extra`
  object has no `recording` entry. It started with a visible 1280x720 window,
  rendered the current track and exited cleanly; the desktop shortcut
  description was updated to `Melora 1.2.4` and launched successfully.
- The source live smoke (`_audit/live_v124_check.py`, 6/6) verified that the
  recorder module, API, hotkey and settings tab are gone, while the cover
  source still follows the live NetEase session and the HUD artist matches
  the player.
