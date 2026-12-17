"""Package PyInstaller build outputs into portable Windows, Linux, and macOS release archives."""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DIST_DIR = ROOT_DIR / "dist"
RELEASE_DIR = ROOT_DIR / "release"

PORTABLE_README = """TGDrop - Portable Telegram Media Downloader
===========================================

Quick Start:
1. Launch TGDrop (no installer required).
2. Sign in with your Telegram phone number, login code, and 2FA password (if enabled).
3. Paste any Telegram post/album link (public, private, or topic) and click Fetch.

Portable Data Layout:
- TGDropData/   Holds your local Telegram session, SQLite resume DB, settings, and logs.
- Downloads/    Default destination for downloaded media (customizable in Settings).

If launched from a read-only location (e.g. Program Files, /Applications, /usr/bin),
TGDrop automatically falls back to your OS user data directory and ~/Downloads/TGDrop.

Direct Telegram Traffic:
- TGDrop connects directly to official Telegram MTProto servers (no proxy by default,
  no external telemetry or update pings) for carrier Telegram data-package compatibility.
"""


def _write_portable_readme(target_dir: Path) -> Path:
    readme_path = target_dir / "PORTABLE_README.txt"
    readme_path.write_text(PORTABLE_README, encoding="utf-8")
    return readme_path


def package_windows() -> Path:
    exe = DIST_DIR / "TGDrop.exe"
    if not exe.exists():
        raise FileNotFoundError(f"Missing Windows build artifact: {exe}")
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    archive = RELEASE_DIR / "TGDrop-windows-x64.zip"
    readme = _write_portable_readme(RELEASE_DIR)
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zf.write(exe, arcname="TGDrop/TGDrop.exe")
        zf.write(readme, arcname="TGDrop/PORTABLE_README.txt")
    readme.unlink(missing_ok=True)
    print(f"Packaged {archive}")
    return archive


def package_linux() -> Path:
    binary = DIST_DIR / "TGDrop"
    if not binary.exists():
        raise FileNotFoundError(f"Missing Linux build artifact: {binary}")
    mode = binary.stat().st_mode
    binary.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    archive = RELEASE_DIR / "TGDrop-linux-x64.tar.gz"
    readme = _write_portable_readme(RELEASE_DIR)
    with tarfile.open(archive, "w:gz") as tf:
        tf.add(binary, arcname="TGDrop/TGDrop")
        tf.add(readme, arcname="TGDrop/PORTABLE_README.txt")
    readme.unlink(missing_ok=True)
    print(f"Packaged {archive}")
    return archive


def package_macos() -> list[Path]:
    app_bundle = DIST_DIR / "TGDrop.app"
    if not app_bundle.exists():
        raise FileNotFoundError(f"Missing macOS app bundle: {app_bundle}")
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)

    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    outputs: list[Path] = []

    # Ad-hoc sign the bundle so macOS accepts local execution after Gatekeeper clearance
    if shutil.which("codesign"):
        subprocess.run(
            ["codesign", "--force", "--deep", "--sign", "-", str(app_bundle)],
            check=True,
        )

    # Create ZIP preserving symlinks/permissions via ditto when available
    zip_path = RELEASE_DIR / f"TGDrop-macos-{arch}.zip"
    if shutil.which("ditto"):
        subprocess.run(
            ["ditto", "-c", "-k", "--keepParent", str(app_bundle), str(zip_path)],
            check=True,
        )
    else:
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for file_path in app_bundle.rglob("*"):
                if file_path.is_file():
                    zf.write(file_path, arcname=file_path.relative_to(DIST_DIR))
    outputs.append(zip_path)
    print(f"Packaged {zip_path}")

    # Create DMG using hdiutil
    if shutil.which("hdiutil"):
        stage_dir = RELEASE_DIR / "_dmg_stage"
        if stage_dir.exists():
            shutil.rmtree(stage_dir)
        stage_dir.mkdir(parents=True, exist_ok=True)
        shutil.copytree(app_bundle, stage_dir / "TGDrop.app", symlinks=True)
        _write_portable_readme(stage_dir)
        dmg_path = RELEASE_DIR / f"TGDrop-macos-{arch}.dmg"
        dmg_path.unlink(missing_ok=True)
        subprocess.run(
            [
                "hdiutil",
                "create",
                "-volname",
                "TGDrop",
                "-srcfolder",
                str(stage_dir),
                "-ov",
                "-format",
                "UDZO",
                str(dmg_path),
            ],
            check=True,
        )
        shutil.rmtree(stage_dir, ignore_errors=True)
        outputs.append(dmg_path)
        print(f"Packaged {dmg_path}")

    return outputs


def main() -> int:
    parser = argparse.ArgumentParser(description="Package TGDrop portable release artifacts.")
    parser.add_argument(
        "--target",
        choices=("windows", "linux", "macos", "auto"),
        default="auto",
    )
    args = parser.parse_args()
    target = args.target
    if target == "auto":
        if sys.platform.startswith("win"):
            target = "windows"
        elif sys.platform == "darwin":
            target = "macos"
        else:
            target = "linux"

    if target == "windows":
        package_windows()
    elif target == "linux":
        package_linux()
    else:
        package_macos()
    return 0


if __name__ == "__main__":
    sys.exit(main())
