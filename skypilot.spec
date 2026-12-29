# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for building SKYPILOT AI Windows 11 executable."""

from PyInstaller.utils.hooks import collect_submodules

hidden_imports = (
    collect_submodules("app")
    + [
        "pydantic_settings",
        "win32crypt",
        "win32gui",
        "win32con",
        "win32process",
        "pyttsx3.drivers",
        "pyttsx3.drivers.sapi5",
    ]
)

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=[],
    datas=[(".env.example", ".")],
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SKYPILOT-AI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="SKYPILOT-AI",
)
