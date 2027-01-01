# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

datas = []
binaries = []
binaries += [('native/gl_fast.dll', '.')]
hiddenimports = [
    'soundcard.mediafoundation',
    'main', 'audio', 'gl_viz', 'netease', 'smtc_state',
    'palette', 'lattice', 'spectrum', 'widgets', 'tuner',
    'layer_selfcheck', 'i18n', 'player_local',
    'native', 'native.melora_native',
    'pywinauto', 'pywinauto.controls.uiawrapper',
    'pywinauto.controls.uia_controls', 'comtypes',
    'comtypes.gen.UIAutomationClient',
]
tmp_ret = collect_all('winsdk')
datas += tmp_ret[0]
binaries += tmp_ret[1]
hiddenimports += tmp_ret[2]

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Melora',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/melora.ico',
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Melora',
)
