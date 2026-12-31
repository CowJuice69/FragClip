# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec — portable onedir build of FragClip (Windows x64).

Build (after `npm run build` in web/):
    python -m PyInstaller --noconfirm --clean FragClip.spec
Output: dist/FragClip/FragClip.exe (+ dist/FragClip/_internal/)
"""
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH)

datas = [
    (str(ROOT / "web" / "dist"), "web/dist"),
    (str(ROOT / "fragclip" / "data" / "maps.json"), "fragclip/data"),
    # Copied outside the app folder by the updater to swap the program files after exit.
    (str(ROOT / "fragclip" / "update_helper.ps1"), "fragclip"),
]
binaries = []
hiddenimports = collect_submodules("uvicorn") + collect_submodules("fragclip")

for package in ("demoparser2",):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    [str(ROOT / "scripts" / "pyinstaller_entry.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pytest", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FragClip",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="FragClip",
)
