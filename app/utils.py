"""Filename sanitization, collision resolution, formatting, and OS shell helpers."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# Invalid characters across Windows, macOS, and Linux filesystems
_INVALID_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_WHITESPACE_RE = re.compile(r"\s+")

WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)


def sanitize_filename(
    name: str,
    fallback: str = "telegram_file",
    max_length: int = 180,
) -> str:
    """Sanitize a filename safely for Windows, macOS, and Linux.

    Preserves valid Unicode (including Sinhala, Tamil, CJK, Cyrillic, etc.),
    strips illegal filesystem characters and control codes, guards Windows
    reserved device names, and keeps the file extension intact when truncating.
    """
    raw = unicodedata.normalize("NFC", str(name or "")).strip()
    # Replace path separators or illegal chars with underscore
    cleaned = _INVALID_CHARS_RE.sub("_", raw)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip(" .")

    if not cleaned:
        cleaned = fallback

    # Split stem and extension (handle hidden dotfiles cleanly)
    if "." in cleaned and not cleaned.startswith("."):
        stem, dot, ext = cleaned.rpartition(".")
        ext = ext.strip(" .")
        # Ignore absurdly long non-extension suffixes
        if not ext or len(ext) > 16 or " " in ext:
            stem = cleaned
            ext = ""
    else:
        stem = cleaned
        ext = ""

    stem = stem.strip(" .")
    if not stem:
        stem = fallback

    if stem.upper() in WINDOWS_RESERVED_NAMES:
        stem = f"_{stem}"

    # Enforce maximum character length while keeping extension intact
    ext_part = f".{ext}" if ext else ""
    max_stem_len = max(16, max_length - len(ext_part))
    if len(stem) > max_stem_len:
        stem = stem[:max_stem_len].rstrip(" .")
        if not stem:
            stem = fallback

    result = f"{stem}{ext_part}".strip(" .")
    if not result or result in (".", ".."):
        return fallback
    return result


def unique_file_path(directory: Path, file_name: str) -> Path:
    """Return a non-colliding file path inside `directory`.

    If `file_name` exists, appends ` (1)`, ` (2)`, etc. before the extension.
    """
    safe_name = sanitize_filename(file_name)
    candidate = directory / safe_name
    if not candidate.exists():
        return candidate

    stem = candidate.stem
    suffix = candidate.suffix
    counter = 1
    while True:
        numbered = directory / f"{stem} ({counter}){suffix}"
        if not numbered.exists():
            return numbered
        counter += 1


def format_bytes(num_bytes: int | float | None) -> str:
    """Format a byte count into a concise human-readable string."""
    if num_bytes is None or num_bytes < 0:
        return "0 B"
    value = float(num_bytes)
    units = ("B", "KB", "MB", "GB", "TB")
    for unit in units:
        if value < 1024.0 or unit == units[-1]:
            if unit == "B":
                return f"{int(value)} B"
            if value >= 100:
                return f"{value:.1f} {unit}"
            return f"{value:.2f} {unit}"
        value /= 1024.0
    return f"{int(num_bytes)} B"


def format_speed(bytes_per_sec: float | None) -> str:
    """Format transfer speed as e.g. '6.80 MB/s'."""
    if not bytes_per_sec or bytes_per_sec <= 0:
        return "0 KB/s"
    return f"{format_bytes(bytes_per_sec)}/s"


def format_eta(seconds: float | None) -> str:
    """Format remaining seconds as MM:SS or HH:MM:SS."""
    if seconds is None or seconds < 0 or seconds > 86400 * 7:
        return "--:--"
    total = int(round(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_duration(seconds: int | None) -> str:
    """Format media duration as M:SS or H:MM:SS."""
    if seconds is None or seconds < 0:
        return ""
    total = int(seconds)
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def open_file_in_os(path: str | Path) -> tuple[bool, str]:
    """Open a file with the operating system's default application."""
    target = Path(path)
    if not target.exists():
        return False, f"File not found: {target.name}"
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(target))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target)])
        return True, ""
    except OSError as exc:
        return False, f"Could not open file: {exc}"


def reveal_in_file_manager(path: str | Path) -> tuple[bool, str]:
    """Open the containing folder and highlight the file where supported."""
    target = Path(path)
    if not target.exists():
        parent = target.parent
        if parent.exists():
            return open_folder_in_os(parent)
        return False, f"File or folder not found: {target.name}"

    try:
        if sys.platform.startswith("win"):
            normalized = os.path.normpath(str(target))
            subprocess.Popen(["explorer", f"/select,{normalized}"])
            return True, ""

        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(target)])
            return True, ""

        # Linux: prefer freedesktop FileManager1 D-Bus ShowItems to highlight the file
        if shutil.which("dbus-send"):
            file_uri = target.resolve().as_uri()
            proc = subprocess.run(
                [
                    "dbus-send",
                    "--session",
                    "--dest=org.freedesktop.FileManager1",
                    "--type=method_call",
                    "/org/freedesktop/FileManager1",
                    "org.freedesktop.FileManager1.ShowItems",
                    f"array:string:{file_uri}",
                    "string:",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
                check=False,
            )
            if proc.returncode == 0:
                return True, ""

        subprocess.Popen(["xdg-open", str(target.parent)])
        return True, ""
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"Could not open folder: {exc}"


def open_folder_in_os(folder: str | Path) -> tuple[bool, str]:
    """Open a directory in the OS file manager."""
    target = Path(folder)
    if not target.exists():
        return False, f"Folder not found: {target}"
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(target))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target)])
        return True, ""
    except OSError as exc:
        return False, f"Could not open folder: {exc}"
