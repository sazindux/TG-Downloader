"""Filename sanitization, collision resolution, formatting, error mapping, player launcher, and OS helpers."""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app.constants import (
    BROWSER_UNFRIENDLY_VIDEO_EXTS,
    STREAMABLE_AUDIO_EXTS,
    STREAMABLE_MEDIA_TYPES,
    STREAMABLE_VIDEO_EXTS,
)

# Invalid characters across Windows, macOS, and Linux filesystems
_INVALID_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_WHITESPACE_RE = re.compile(r"\s+")
_FLOOD_SECONDS_RE = re.compile(r"(\d+)\s*s(?:ec(?:ond)?s?)?", re.IGNORECASE)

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
    cleaned = _INVALID_CHARS_RE.sub("_", raw)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip(" .")

    if not cleaned:
        cleaned = fallback

    if "." in cleaned and not cleaned.startswith("."):
        stem, _dot, ext = cleaned.rpartition(".")
        ext = ext.strip(" .")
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
    """Return a non-colliding file path inside `directory`."""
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


def format_friendly_error(raw_error: str) -> tuple[str, str]:
    """Map raw Telegram/MTProto/network/OS errors to a short 1-line summary + full details."""
    raw = str(raw_error or "").strip()
    if not raw:
        return "Download failed - click Retry", ""

    lower = raw.lower()

    if "invokewithlayerrequest" in lower or "initconnectionrequest" in lower:
        return "Cross-DC connection handshake failed - click Retry", raw

    if "api_id_published_flood" in lower or "apiidpublishedflood" in lower:
        return "API ID rate-limited by Telegram - update API credentials in Settings", raw

    if "api_id_invalid" in lower or "apiidinvalid" in lower:
        return "Invalid API ID or API Hash - update credentials in Settings", raw

    if "floodwait" in lower or "flood_wait" in lower or "rate limit" in lower:
        match = _FLOOD_SECONDS_RE.search(raw)
        if match:
            return f"Telegram rate limit ({match.group(1)}s) - wait and click Retry", raw
        return "Telegram rate limit reached - wait briefly and click Retry", raw

    if "filereferenceexpired" in lower or "file_reference_expired" in lower or "file reference" in lower:
        return "Telegram file link expired - click Retry to refresh", raw

    if "channelprivate" in lower or "channel_private" in lower:
        return "Private channel is no longer accessible to this account", raw

    if "chatadminrequired" in lower or "chat_admin_required" in lower:
        return "Admin permission required to access this chat content", raw

    if "authkeyunregistered" in lower or "sessionrevoked" in lower or "sessionexpired" in lower:
        return "Telegram session expired - log out and sign in again", raw

    if "no space left" in lower or "enospc" in lower or "disk full" in lower:
        return "Not enough disk space in the downloads folder", raw

    if "permissionerror" in lower or "permission denied" in lower or "access is denied" in lower:
        return "Cannot write to downloads folder - check folder permissions", raw

    if "timeout" in lower or "timed out" in lower:
        return "Connection timed out - check internet and click Retry", raw

    if (
        "connectionerror" in lower
        or "connectionreset" in lower
        or "brokenpipe" in lower
        or "network is unreachable" in lower
        or "getaddrinfo" in lower
    ):
        return "Network interrupted - check connection and click Retry", raw

    # Short clean message if already brief, otherwise condense
    first_line = raw.splitlines()[0].strip()
    if len(first_line) <= 78 and "caused by" not in first_line.lower():
        return first_line, raw
    return f"{first_line[:75].rstrip()}...", raw


def is_streamable_media(media_type: str, file_name: str) -> bool:
    """Return True if a download row can be streamed/played as video or audio."""
    if (media_type or "").lower() in STREAMABLE_MEDIA_TYPES:
        return True
    ext = Path(file_name or "").suffix.lower()
    return ext in STREAMABLE_VIDEO_EXTS or ext in STREAMABLE_AUDIO_EXTS


def detect_media_player(custom_player_path: str = "") -> tuple[Optional[str], str]:
    """Detect the best local media player for Range HTTP streaming.

    Priority:
    1. User-configured custom player path (if it exists)
    2. VLC
    3. mpv
    4. Browser fallback (`(None, "browser")`)
    """
    custom = (custom_player_path or "").strip()
    if custom and Path(custom).is_file():
        return str(Path(custom)), Path(custom).stem

    # 2. VLC
    vlc_in_path = shutil.which("vlc")
    if vlc_in_path:
        return vlc_in_path, "VLC"

    vlc_candidates: list[Path] = []
    if sys.platform.startswith("win"):
        for env_key in ("ProgramFiles", "ProgramFiles(x86)"):
            base = os.environ.get(env_key)
            if base:
                vlc_candidates.append(Path(base) / "VideoLAN" / "VLC" / "vlc.exe")
    elif sys.platform == "darwin":
        vlc_candidates.append(Path("/Applications/VLC.app/Contents/MacOS/VLC"))
    else:
        vlc_candidates.extend([Path("/usr/bin/vlc"), Path("/snap/bin/vlc")])

    for cand in vlc_candidates:
        if cand.is_file():
            return str(cand), "VLC"

    # 3. mpv
    mpv_in_path = shutil.which("mpv")
    if mpv_in_path:
        return mpv_in_path, "mpv"

    mpv_candidates: list[Path] = []
    if sys.platform.startswith("win"):
        for env_key in ("ProgramFiles", "LOCALAPPDATA"):
            base = os.environ.get(env_key)
            if base:
                mpv_candidates.append(Path(base) / "mpv" / "mpv.exe")
    elif sys.platform == "darwin":
        mpv_candidates.extend(
            [
                Path("/Applications/mpv.app/Contents/MacOS/mpv"),
                Path("/opt/homebrew/bin/mpv"),
                Path("/usr/local/bin/mpv"),
            ]
        )
    else:
        mpv_candidates.extend([Path("/usr/bin/mpv"), Path("/usr/local/bin/mpv")])

    for cand in mpv_candidates:
        if cand.is_file():
            return str(cand), "mpv"

    return None, "browser"


def launch_stream_in_player(
    stream_url: str,
    watch_url: str,
    file_name: str,
    *,
    custom_player_path: str = "",
) -> tuple[bool, str, str]:
    """Launch a live loopback stream in VLC, mpv, a custom player, or the default browser.

    Returns `(ok, toast_message, toast_kind)`.
    """
    player_path, player_label = detect_media_player(custom_player_path)
    if player_path:
        try:
            subprocess.Popen([player_path, stream_url])
            return True, f"Streaming in {player_label}...", "info"
        except OSError as exc:
            return False, f"Could not launch {player_label}: {exc}", "error"

    ext = Path(file_name or "").suffix.lower()
    opened = webbrowser.open(watch_url)
    if not opened:
        return False, "Could not open web browser for streaming.", "error"
    if ext in BROWSER_UNFRIENDLY_VIDEO_EXTS:
        return (
            True,
            "No VLC or mpv found. Install VLC for smooth MKV streaming while downloading - opening in browser.",
            "warning",
        )
    return True, "Opening stream in your web browser...", "info"


def apply_windows_dark_titlebar(hwnd: int, dark: bool) -> bool:
    """Toggle Windows 10/11 immersive dark mode on the native window title bar."""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        dwmapi = ctypes.windll.dwmapi  # type: ignore[attr-defined]
        value = ctypes.c_int(1 if dark else 0)
        # DWMWA_USE_IMMERSIVE_DARK_MODE = 20 (Win11 / Win10 2004+), fallback 19 (older Win10)
        for attr in (20, 19):
            res = dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(int(hwnd)),
                ctypes.c_uint(attr),
                ctypes.byref(value),
                ctypes.sizeof(value),
            )
            if res == 0:
                return True
        return False
    except Exception:
        return False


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
