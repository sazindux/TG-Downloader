"""Cross-platform portable root detection and directory layout."""

from __future__ import annotations

import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.constants import (
    APP_NAME,
    CONFIG_FILENAME,
    DB_FILENAME,
    LOCK_FILENAME,
    LOG_FILENAME,
    PORTABLE_DATA_DIR_NAME,
    PORTABLE_DOWNLOADS_DIR_NAME,
    SESSION_BASENAME,
)


@dataclass(frozen=True, slots=True)
class AppPaths:
    """Resolved filesystem locations for TGDrop runtime data and downloads."""

    base_dir: Path
    data_dir: Path
    default_downloads_dir: Path
    logs_dir: Path
    thumbs_dir: Path
    session_path: Path  # Base path passed to Telethon SQLiteSession (without .session)
    db_path: Path
    config_path: Path
    lock_path: Path
    log_path: Path
    is_portable: bool

    def ensure_dirs(self) -> None:
        """Create all runtime directories if they do not exist."""
        for directory in (
            self.data_dir,
            self.default_downloads_dir,
            self.logs_dir,
            self.thumbs_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)


def detect_executable_base_dir(
    *,
    frozen: bool | None = None,
    executable: str | Path | None = None,
    platform: str | None = None,
) -> Path:
    """Return the candidate portable root directory for the current runtime.

    - Frozen on Windows/Linux: directory containing the executable.
    - Frozen inside a macOS .app bundle (`.../TGDrop.app/Contents/MacOS/TGDrop`):
      directory beside `TGDrop.app` (3 levels above `Contents/MacOS`).
    - Source checkout: repository root (parent of `app/`).
    """
    is_frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    plat = sys.platform if platform is None else platform

    if not is_frozen:
        return Path(__file__).resolve().parent.parent

    exe_path = Path(executable if executable is not None else sys.executable).resolve()
    exe_dir = exe_path.parent

    if plat == "darwin":
        parts_lower = [p.lower() for p in exe_path.parts]
        for idx in range(len(parts_lower) - 2):
            if (
                parts_lower[idx].endswith(".app")
                and parts_lower[idx + 1] == "contents"
                and parts_lower[idx + 2] == "macos"
            ):
                # Step outside the .app bundle so data sits next to TGDrop.app
                return Path(*exe_path.parts[:idx])
    return exe_dir


def is_directory_writable(directory: Path) -> bool:
    """Verify write permission by creating and removing a tiny temporary file."""
    try:
        directory.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".tgdrop_probe_", dir=str(directory))
        os.close(fd)
        Path(temp_name).unlink(missing_ok=True)
        return True
    except OSError:
        return False


def get_os_fallback_dirs(platform: str | None = None) -> tuple[Path, Path]:
    """Return OS-standard user data dir and default downloads dir."""
    plat = sys.platform if platform is None else platform
    home = Path.home()

    if plat.startswith("win"):
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            data_dir = Path(local_app_data) / APP_NAME
        else:
            data_dir = home / "AppData" / "Local" / APP_NAME
        downloads_dir = home / "Downloads" / APP_NAME
        return data_dir, downloads_dir

    if plat == "darwin":
        data_dir = home / "Library" / "Application Support" / APP_NAME
        downloads_dir = home / "Downloads" / APP_NAME
        return data_dir, downloads_dir

    xdg_data = os.environ.get("XDG_DATA_HOME")
    if xdg_data:
        data_dir = Path(xdg_data) / APP_NAME
    else:
        data_dir = home / ".local" / "share" / APP_NAME
    downloads_dir = home / "Downloads" / APP_NAME
    return data_dir, downloads_dir


def resolve_app_paths(
    *,
    frozen: bool | None = None,
    executable: str | Path | None = None,
    platform: str | None = None,
    create_dirs: bool = True,
) -> AppPaths:
    """Resolve portable paths, falling back to OS user directories if read-only."""
    base_dir = detect_executable_base_dir(
        frozen=frozen,
        executable=executable,
        platform=platform,
    )
    portable_data = base_dir / PORTABLE_DATA_DIR_NAME
    portable_downloads = base_dir / PORTABLE_DOWNLOADS_DIR_NAME

    if is_directory_writable(base_dir) and is_directory_writable(portable_data):
        data_dir = portable_data
        downloads_dir = portable_downloads
        is_portable = True
    else:
        data_dir, downloads_dir = get_os_fallback_dirs(platform=platform)
        is_portable = False

    paths = AppPaths(
        base_dir=base_dir,
        data_dir=data_dir,
        default_downloads_dir=downloads_dir,
        logs_dir=data_dir / "logs",
        thumbs_dir=data_dir / "thumbs",
        session_path=data_dir / SESSION_BASENAME,
        db_path=data_dir / DB_FILENAME,
        config_path=data_dir / CONFIG_FILENAME,
        lock_path=data_dir / LOCK_FILENAME,
        log_path=data_dir / "logs" / LOG_FILENAME,
        is_portable=is_portable,
    )
    if create_dirs:
        paths.ensure_dirs()
    return paths
