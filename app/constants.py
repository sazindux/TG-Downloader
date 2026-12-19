"""Application-wide constants and defaults for TGDrop."""

from __future__ import annotations

APP_NAME = "TGDrop"
APP_VERSION = "1.2.1"
APP_ORG = "TGDrop"
APP_DESCRIPTION = "Portable Cross-Platform Telegram Media Downloader"

# MTProto / Telethon client identity (honest desktop client identifiers)
DEVICE_MODEL = "TGDrop Desktop"
APP_CLIENT_VERSION = f"TGDrop {APP_VERSION}"

# Download engine parameters
CHUNK_SIZE = 524_288  # 512 KB (Telegram's max aligned upload.getFile chunk)
PARALLEL_MIN_SIZE = 1_048_576  # 1 MB threshold for multi-connection pool
DEFAULT_CONNECTIONS = 4
MIN_CONNECTIONS = 1
MAX_CONNECTIONS = 8
DEFAULT_MAX_CONCURRENT_FILES = 2
MIN_CONCURRENT_FILES = 1
MAX_CONCURRENT_FILES = 3

# Timeouts and retry budgets
CONNECT_TIMEOUT_SECONDS = 20.0
REQUEST_TIMEOUT_SECONDS = 30.0
CHUNK_TIMEOUT_SECONDS = 45.0
MAX_CHUNK_RETRIES = 6
MAX_FLOOD_WAIT_SECONDS = 300
DC_IDLE_TIMEOUT_SECONDS = 120.0

# Streaming / play-while-downloading parameters
STREAM_HEAD_BYTES = 6 * 1024 * 1024  # First 6 MB prioritized for instant playback start
STREAM_TAIL_BYTES = 6 * 1024 * 1024  # Last 6 MB prioritized when MP4 moov atom is at end
STREAM_READAHEAD_CHUNKS = 3
STREAM_SUBCHUNK_SIZE = 131_072  # 128 KB HTTP response streaming read size
STREAM_CHUNK_WAIT_TIMEOUT = 45.0

STREAMABLE_MEDIA_TYPES = frozenset({"video", "video_note", "animation", "audio", "voice"})
STREAMABLE_VIDEO_EXTS = frozenset({".mp4", ".mkv", ".webm", ".mov", ".m4v", ".avi", ".ts", ".m2ts"})
STREAMABLE_AUDIO_EXTS = frozenset({".mp3", ".m4a", ".flac", ".ogg", ".wav", ".opus", ".aac"})
BROWSER_UNFRIENDLY_VIDEO_EXTS = frozenset({".mkv", ".avi", ".ts", ".m2ts"})

# UI and cache throttling
PROGRESS_EMIT_INTERVAL = 0.20  # 200 ms between UI progress signals
SPEED_WINDOW_SECONDS = 2.0
ALBUM_SCAN_RADIUS = 12
THUMB_MAX_CACHE_FILES = 250
THUMB_MAX_CACHE_BYTES = 25 * 1024 * 1024  # 25 MB

# Portable directory names
PORTABLE_DATA_DIR_NAME = "TGDropData"
PORTABLE_DOWNLOADS_DIR_NAME = "Downloads"
SESSION_BASENAME = "tgdrop"
DB_FILENAME = "tgdrop.db"
CONFIG_FILENAME = "config.json"
LOCK_FILENAME = "tgdrop.lock"
LOG_FILENAME = "tgdrop.log"

# UI themes
THEME_DARK = "dark"
THEME_LIGHT = "light"
VALID_THEMES = (THEME_DARK, THEME_LIGHT)
