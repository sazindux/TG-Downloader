"""Unit tests for filename sanitization, collision numbering, formatting, and portable paths."""

from __future__ import annotations

import sys
from pathlib import Path

from app.paths import detect_executable_base_dir
from app.utils import (
    format_bytes,
    format_duration,
    format_eta,
    format_speed,
    sanitize_filename,
    unique_file_path,
)


def test_sanitize_windows_reserved_names() -> None:
    assert sanitize_filename("CON.txt") == "_CON.txt"
    assert sanitize_filename("nul") == "_nul"
    assert sanitize_filename("COM1.mp4") == "_COM1.mp4"
    assert sanitize_filename("LPT9.pdf") == "_LPT9.pdf"


def test_sanitize_preserves_sinhala_unicode_and_extension() -> None:
    original = 'සිංහල පාඩම 01: "විද්‍යාව" <2026>.pdf'
    cleaned = sanitize_filename(original)
    assert "සිංහල" in cleaned
    assert cleaned.endswith(".pdf")
    for bad in '<>:"/\\|?*':
        assert bad not in cleaned


def test_sanitize_long_name_preserves_extension() -> None:
    long_name = ("a" * 240) + ".mkv"
    cleaned = sanitize_filename(long_name, max_length=120)
    assert len(cleaned) <= 120
    assert cleaned.endswith(".mkv")


def test_sanitize_empty_or_dots_falls_back() -> None:
    assert sanitize_filename("   ...  ") == "telegram_file"
    assert sanitize_filename("", fallback="clip.mp4") == "clip.mp4"


def test_unique_file_path_collision_numbering(tmp_path: Path) -> None:
    first = unique_file_path(tmp_path, "lesson.pdf")
    assert first == tmp_path / "lesson.pdf"
    first.write_bytes(b"1")

    second = unique_file_path(tmp_path, "lesson.pdf")
    assert second == tmp_path / "lesson (1).pdf"
    second.write_bytes(b"2")

    third = unique_file_path(tmp_path, "lesson.pdf")
    assert third == tmp_path / "lesson (2).pdf"


def test_formatting_helpers() -> None:
    assert format_bytes(0) == "0 B"
    assert format_bytes(512) == "512 B"
    assert format_bytes(1024 * 1024 * 2.5) == "2.50 MB"
    assert format_bytes(1024**3 * 1.2) == "1.20 GB"
    assert format_speed(0) == "0 KB/s"
    assert format_speed(1024 * 1024 * 6.8) == "6.80 MB/s"
    assert format_eta(None) == "--:--"
    assert format_eta(143) == "02:23"
    assert format_eta(3665) == "01:01:05"
    assert format_duration(75) == "1:15"
    assert format_duration(3723) == "1:02:03"


def test_portable_base_dir_macos_bundle_steps_outside() -> None:
    # Path literals must match the host's Path flavour: Windows injects a drive
    # into POSIX-style absolute paths, so use native separators per platform.
    if sys.platform.startswith("win"):
        exe = Path(r"C:\Users\tester\Portable\TGDrop.app\Contents\MacOS\TGDrop")
        expected = Path(r"C:\Users\tester\Portable")
    else:
        exe = Path("/Users/tester/Portable/TGDrop.app/Contents/MacOS/TGDrop")
        expected = Path("/Users/tester/Portable")
    base = detect_executable_base_dir(frozen=True, executable=exe, platform="darwin")
    assert base == expected


def test_portable_base_dir_linux_and_windows_exe_parent() -> None:
    if sys.platform.startswith("win"):
        exe = Path(r"C:\PortableApps\TGDrop\TGDrop.exe")
        expected = Path(r"C:\PortableApps\TGDrop")
        platform_name = "win32"
    else:
        exe = Path("/opt/portable/TGDrop")
        expected = Path("/opt/portable")
        platform_name = "linux"
    base = detect_executable_base_dir(frozen=True, executable=exe, platform=platform_name)
    assert base == expected
