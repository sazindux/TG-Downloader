"""Domain dataclasses and enums for TGDrop."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class MediaType(str, Enum):
    """Normalized media categories extracted from Telegram messages."""

    VIDEO = "video"
    VIDEO_NOTE = "video_note"
    PHOTO = "photo"
    DOCUMENT = "document"
    AUDIO = "audio"
    VOICE = "voice"
    ANIMATION = "animation"
    STICKER = "sticker"
    TEXT = "text"


class DownloadStatus(str, Enum):
    """Lifecycle states for a persisted download task."""

    QUEUED = "QUEUED"
    DOWNLOADING = "DOWNLOADING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


@dataclass(slots=True)
class MediaItem:
    """Single downloadable media attachment inside a Telegram post or album."""

    msg_id: int
    chat_id: int
    media_type: MediaType
    file_name: str
    file_size: int = 0
    mime_type: str = ""
    dc_id: int = 0
    duration: Optional[int] = None
    width: Optional[int] = None
    height: Optional[int] = None
    performer: str = ""
    title: str = ""
    thumb_path: Optional[str] = None
    caption: str = ""
    is_protected: bool = False
    supports_parallel: bool = True
    # Live Telethon objects (not persisted to SQLite; refreshed on resume if needed)
    telethon_message: object = field(default=None, repr=False)
    input_location: object = field(default=None, repr=False)


@dataclass(slots=True)
class PostItem:
    """Resolved Telegram post or grouped album preview."""

    source_url: str
    chat_id: int
    chat_title: str
    chat_username: Optional[str]
    primary_msg_id: int
    date: Optional[datetime]
    caption: str
    is_protected: bool = False
    is_album: bool = False
    single_forced: bool = False
    grouped_id: Optional[int] = None
    media_items: list[MediaItem] = field(default_factory=list)

    @property
    def has_media(self) -> bool:
        return len(self.media_items) > 0

    @property
    def total_size(self) -> int:
        return sum(item.file_size for item in self.media_items)


@dataclass(slots=True)
class DownloadTask:
    """Persisted download record stored in SQLite and rendered in the Downloads UI."""

    id: int
    chat_id: int
    chat_title: str
    msg_id: int
    source_url: str
    media_type: str
    file_name: str
    save_dir: str
    temp_path: str
    final_path: str
    total_size: int
    downloaded_bytes: int
    chunk_size: int
    total_chunks: int
    completed_chunks: int
    connections: int
    status: DownloadStatus
    error_message: str = ""
    created_at: str = ""
    updated_at: str = ""
    completed_at: str = ""
    # Ephemeral runtime telemetry (not stored in SQLite)
    speed_bps: float = 0.0
    eta_seconds: Optional[float] = None
    rate_limit_note: str = ""
    thumb_path: Optional[str] = None

    @property
    def progress_ratio(self) -> float:
        if self.status == DownloadStatus.COMPLETED:
            return 1.0
        if self.total_size > 0:
            return min(1.0, max(0.0, self.downloaded_bytes / self.total_size))
        if self.total_chunks > 0:
            return min(1.0, max(0.0, self.completed_chunks / self.total_chunks))
        return 0.0

    @property
    def progress_percent(self) -> int:
        return int(round(self.progress_ratio * 100))


@dataclass(slots=True)
class UserAccountInfo:
    """Basic profile summary of the signed-in Telegram account."""

    user_id: int
    first_name: str
    last_name: str = ""
    username: str = ""
    phone: str = ""

    @property
    def display_name(self) -> str:
        full = f"{self.first_name} {self.last_name}".strip()
        if full:
            return full
        if self.username:
            return f"@{self.username}"
        return f"User {self.user_id}"

    @property
    def masked_phone(self) -> str:
        digits = "".join(ch for ch in self.phone if ch.isdigit())
        if len(digits) < 6:
            return self.phone
        return f"+{digits[:3]} *** {digits[-4:]}"
