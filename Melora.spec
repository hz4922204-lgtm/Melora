# -*- mode: python ; coding: utf-8 -*-
import os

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
    'recorder', 'av', 'windows_capture',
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
    # Our hook-av.py collects only PyAV's compiled modules and its av.libs
    # data. The contrib hook would also analyze PyAV's Cython *.py sources
    # and pull in Cython, IPython, Matplotlib, Pandas, SQLAlchemy and their
    # DLLs (roughly 220 MB of unrelated runtime).
    hookspath=[os.path.join(SPECPATH, 'installer', 'hooks')],
    hooksconfig={},
    runtime_hooks=[],
    # windows-capture imports cv2 only for its optional save_image helper.
    # recorder.py stubs it when frozen, keeping ~110 MB of OpenCV out of
    # the installer.
    excludes=[
        'cv2', 'Cython', 'IPython', 'matplotlib', 'pandas', 'sqlalchemy',
        'jedi', 'pygments', 'prompt_toolkit', 'traitlets', 'lxml',
        'chardet', 'jinja2', 'fsspec', 'tqdm', 'bs4', 'OpenSSL',
        'dateutil', 'pytz',
    ],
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
