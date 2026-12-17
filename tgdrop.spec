# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform PyInstaller spec for TGDrop.

- Windows: single-file windowed executable (`dist/TGDrop.exe`)
- Linux: single-file executable (`dist/TGDrop`)
- macOS: onedir `.app` bundle (`dist/TGDrop.app`) for clean macOS LaunchServices behavior
"""

from __future__ import annotations

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).resolve()
ICONS_DIR = ROOT / "assets" / "icons"

is_windows = sys.platform.startswith("win")
is_macos = sys.platform == "darwin"

icon_path = None
if is_windows and (ICONS_DIR / "app.ico").exists():
    icon_path = str(ICONS_DIR / "app.ico")
elif is_macos and (ICONS_DIR / "app.icns").exists():
    icon_path = str(ICONS_DIR / "app.icns")
elif (ICONS_DIR / "app.png").exists():
    icon_path = str(ICONS_DIR / "app.png")

hiddenimports = [
    "cryptg",
    "qasync",
    "sqlite3",
    "PySide6.QtSvg",
    "PySide6.QtXml",
    *collect_submodules("telethon.tl.functions"),
    *collect_submodules("telethon.tl.types"),
]
if (ROOT / "app" / "build_config.py").exists():
    hiddenimports.append("app.build_config")

binaries = []
try:
    binaries += collect_dynamic_libs("cryptg")
except Exception:
    pass

excludes = [
    "tkinter",
    "unittest",
    "pytest",
    "PySide6.QtWebEngine",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtQuick",
    "PySide6.QtQml",
    "PySide6.QtMultimedia",
]

a = Analysis(
    [str(ROOT / "app" / "main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

if is_macos:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="TGDrop",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        icon=icon_path,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        name="TGDrop",
    )
    app = BUNDLE(
        coll,
        name="TGDrop.app",
        icon=icon_path,
        bundle_identifier="com.tgdrop.desktop",
        info_plist={
            "CFBundleName": "TGDrop",
            "CFBundleDisplayName": "TGDrop",
            "CFBundleShortVersionString": "1.2.0",
            "CFBundleVersion": "1.2.0",
            "NSHighResolutionCapable": True,
        },
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="TGDrop",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        icon=icon_path,
    )
