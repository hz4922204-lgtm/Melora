# -*- coding: utf-8 -*-
"""Lean PyInstaller hook for PyAV (overrides the contrib hook).

The PyAV wheel ships both compiled ``*.pyd`` modules and their Cython ``*.py``
sources (which ``import cython``).  The contrib hook's
``collect_submodules('av')`` makes PyInstaller analyze those sources, pulling
in Cython, IPython, Matplotlib, Pandas, SQLAlchemy and its DLLs -- none of
which are needed at runtime.  This hook collects the compiled modules and
the few pure-Python package files PyAV actually imports.
"""
import os

from PyInstaller.utils.hooks import get_package_paths

pkg_base, pkg_dir = get_package_paths("av")

hiddenimports = ["fractions", "dataclasses", "uuid"]
datas = []

lib_dir = os.path.join(pkg_base, "av.libs")
if os.path.isdir(lib_dir):
    # Keep the original av.libs layout; av/__init__.py adds this directory
    # with os.add_dll_directory().  Data files (not binaries) avoid a second
    # copy of every FFmpeg DLL at the bundle root.
    datas += [(os.path.join(lib_dir, name), "av.libs")
              for name in os.listdir(lib_dir)]


def _add(module):
    if module not in hiddenimports:
        hiddenimports.append(module)


for dirpath, _dirnames, filenames in os.walk(pkg_dir):
    rel = os.path.relpath(dirpath, pkg_dir)
    parts = [] if rel == "." else rel.split(os.sep)
    for name in filenames:
        if name.endswith(".pyd"):
            _add(".".join(["av"] + parts + [name[:-4]]))
        elif name == "__init__.py":
            _add(".".join(["av"] + parts))
        elif name == "about.py":
            _add(".".join(["av"] + parts + ["about"]))
