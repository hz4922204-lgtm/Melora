# Melora installer

The Windows installer is built with Inno Setup 6.7.4 and the official
Simplified Chinese language file from the Inno Setup source tree.

## Build

Requirements:

- Python 3.12 with the project's dependencies
- Inno Setup 6.7.4+
- `ChineseSimplified.isl` in Inno Setup's `Languages` folder

The built-in recorder adds `av` (PyAV, including the FFmpeg DLLs under
`av.libs`) and `windows-capture` to the build. `installer/hooks/hook-av.py`
overrides the contrib PyAV hook: it collects the compiled `av` modules and
`av.libs` data only, so PyInstaller does not analyze PyAV's Cython `.py`
sources and pull in Cython, IPython, Matplotlib, Pandas, SQLAlchemy and
their DLLs. `av.libs` is kept once as data rather than duplicated as
binaries. `Melora.spec` also excludes OpenCV (`cv2`), which
`windows-capture` only needs for its optional `save_as_image` helper;
`recorder.py` installs a tiny stub when the frozen app imports
`windows-capture`.

The v1.2.2 PyInstaller onedir bundle was 252.2 MB / 947 files (the v1.2.1
bundle was 248.5 MB / 932 files and v1.2.0 was 184.8 MB); v1.2.3 uses the
same dependency set. `installer/release.ps1 -Version 1.2.3` rebuilds
the Inno Setup installer from it, uploads the installer, both zips and the
existing demo videos, and appends the asset sizes/SHA-256 hashes to the
release notes. See `THIRD_PARTY_NOTICES.md` for the FFmpeg and
windows-capture licences.

The v1.2.2 installer produced by this step was 70,916,557 bytes (SHA-256
`40CE2303A156F4FB69A37F734EA8DF41FE4E3C68C6A08BCA29D6A75DFCE713F7`). It
silently upgraded the local 1.2.1 install with exit code 0 and preserved the
user data; the installed 1.2.2 window-recording audit passed 25/25. Note that
`release.ps1` is saved as UTF-8 with BOM and uses an ASCII-only `-f` format
string for the hash blocks: Windows PowerShell 5.1 reads a BOM-less UTF-8
script as ANSI, and Chinese characters in that format string once swallowed
the `{1}` placeholder. Keep both properties when editing the script.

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
powershell -ExecutionPolicy Bypass -File .\installer\release.ps1 -Version 1.2.3
```

The script checks the version/tag/working tree, reads release notes from the
`## v1.2.3` section of `CHANGELOG.md` (or `-NotesFile`), updates
`melora_version.py` and `installer/Melora.iss` together, runs the offline
tests, layer self-check and native check, builds `Melora-Setup.exe`, creates
`Melora-v1.2.3-Windows-Standalone.zip` and the git-archive source zip,
computes SHA-256, commits and tags `v1.2.3`, pushes `main` and the tag, and
creates the GitHub release with the installer, both zips and any existing demo
videos.  A `## 下载与校验` section with each asset's size and SHA-256 is
appended to the release notes automatically.  `-BuildOnly` stops after the installer and standalone zip (nothing is
committed, pushed or uploaded); `-SkipTests` skips the test step; `-Python`
and `-GhCli` override the executable paths.

`make_zip.py` is the standalone-zip helper used by the release script; it
writes forward-slash entries without directory entries, matching the previous
releases.

## Behaviour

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
- legacy uninstall registry entry removed and version shown as 1.2.0;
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

### v1.2.0 verification (2026-12-31)

- `Melora-Setup.exe` (52,222,060 bytes, SHA-256
  `335EC497E6AA80B50B71C7E28A83B149BAB12DDFDC3EBB21CE09787FBA69C0EA`)
  installed silently over the existing v1.1.1 install with exit code 0.
- Installed apps shows `Melora 1.2.0`; the installed README/CHANGELOG are the
  v1.2.0 versions, `assets/melora.ico` and `assets/melora.png` are the new
  icon, and `Melora.exe` matches the dist build
  (`0D7EE29056B955556BEA2015B45881B3126049D0B73D0E0E3BE46A3748ACA84E`).
- `viz_config.json`, `lyric_offsets.json` and `网易云API.txt` kept identical
  SHA-256 hashes; all 744 files under `lrc_cache\` were retained.
- The installed `Melora.exe --gl` started with a visible 1280x720 window,
  stayed responsive, rendered the current track and exited cleanly;
  `melora_crash.log` stayed at 0 bytes. The installed `--probe` reports
  `version: 1.2.0`.

### v1.2.2 verification (2026-12-31)

- `Melora-Setup.exe` (70,916,557 bytes, SHA-256
  `40CE2303A156F4FB69A37F734EA8DF41FE4E3C68C6A08BCA29D6A75DFCE713F7`)
  installed silently over the existing v1.2.1 install with exit code 0.
- Installed apps reports version 1.2.2; the installed README/CHANGELOG are
  the v1.2.2 versions, and `Melora.exe` matches the final frozen build
  (`AECA1294F0B652DD1E1EF43CC7BE104BE9CF1B4DD838040ED116190AAD5AA11E`,
  8,591,107 bytes).
- `viz_config.json`, `lyric_offsets.json` and `网易云API.txt` kept identical
  SHA-256 hashes; all 759 pre-existing files under `lrc_cache\` were present
  and unchanged immediately after installation. Running the installed app
  then applied the existing `prune_cache` cap (240 cover files; 513 lyric
  entries remained), clearing 8 older cover images.
- The installed window-recording audit passed **25/25**: 1280x720 / 30 fps,
  188 frames, 6.30 s, 7,824,747 bytes, AAC 48 kHz stereo with the 440 Hz test
  tone; a top-most magenta occluder (210,000 pixels on the desktop
  screenshot) and the mouse pointer were not captured (0 / 0 / 0 / 0 sampled
  magenta pixels) while the lyric HUD was composited (2,458 / 2,189 / 1,897 /
  1,880 bright pixels); `WDA=0x11`; no temp files; clean exit 0; `--probe`
  reports `version: 1.2.2`. The desktop shortcut description was updated to
  `Melora 1.2.2`, still targets `Melora.exe --gl`, and was launched
  successfully.

### v1.2.3 verification (2026-12-31)

- `Melora-Setup.exe` (70,920,677 bytes, SHA-256
  `4769988DF69C95583EF10AAB2907432A55EE7E408035A70787573D602281D44F`)
  installed silently over the existing v1.2.2 install with exit code 0.
- Installed apps reports version 1.2.3; the installed README/CHANGELOG are
  the v1.2.3 versions, and `Melora.exe` matches the final frozen build
  (`A215FD64BFD12AD3BC448CE83F657FB4BCEB7426FD61082D5A62E5F8981F98A5`,
  8,591,107 bytes).
- `viz_config.json`, `lyric_offsets.json` and `网易云API.txt` kept identical
  SHA-256 hashes; all 769 pre-existing files under `lrc_cache\` were present
  and unchanged immediately after installation. Running the installed app
  then applied the existing `prune_cache` cap (240 cover files; 522 lyric
  entries remained), clearing 8 older cover images.
- The installed recording audit passed **26/26** with the new real-time pace
  check: 1280x720, 191 frames, 6.50 s, 10,142,469 bytes, 29.38 fps, longest
  still run 1 frame, last-10-frame motion mean 4.34, AAC 48 kHz stereo with
  the 440 Hz test tone, occluder and cursor absent (0 / 0 / 0 / 0 sampled
  magenta pixels) while the lyric HUD was composited, `WDA=0x11`, no temp
  files, clean exit 0, and `--probe` reports `version: 1.2.3`.
- The final frozen-build audit also passed 26/26: 1280x720, 221 frames,
  9.03 s, 24.65 fps in that run (some slots skipped; another run reached
  30.0 fps / 271 frames), longest still run 0 frames, last-10-frame motion
  mean 5.96. Both runs stayed real-time with no frozen run; the earlier
  v1.2.2 slow-motion/frozen-tail defect is gone. The desktop shortcut
  description was updated to `Melora 1.2.3` and launched successfully.
