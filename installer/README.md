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
- legacy uninstall registry entry removed and version shown as 1.0.1;
- Desktop and Start Menu shortcuts point to `Melora.exe --gl`;
- user caches, settings and token files retained across upgrade;
- silent uninstall removed app files, shortcuts and Installed apps entry while
  keeping user data;
- reinstall recreated the app and shortcuts.
