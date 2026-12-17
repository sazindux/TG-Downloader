"""Resolves Telegram links, full grouped_id albums, media metadata, captions, and thumbnails."""

from __future__ import annotations

import logging
import mimetypes
from pathlib import Path
from typing import Any, Optional

from telethon import TelegramClient, utils as tg_utils
from telethon.errors import (
    ChannelInvalidError,
    ChannelPrivateError,
    ChatIdInvalidError,
    FloodWaitError,
    MsgIdInvalidError,
    PeerIdInvalidError,
    UsernameInvalidError,
    UsernameNotOccupiedError,
)
from telethon.tl.types import (
    DocumentAttributeAnimated,
    DocumentAttributeAudio,
    DocumentAttributeFilename,
    DocumentAttributeSticker,
    DocumentAttributeVideo,
    InputDocumentFileLocation,
    InputPhotoFileLocation,
    MessageMediaDocument,
    MessageMediaPhoto,
    PhotoSize,
    PhotoSizeProgressive,
)

from app.constants import (
    ALBUM_SCAN_RADIUS,
    PARALLEL_MIN_SIZE,
    THUMB_MAX_CACHE_BYTES,
    THUMB_MAX_CACHE_FILES,
)
from app.link_parser import LinkParseError, ParsedLink, parse_telegram_link
from app.models import MediaItem, MediaType, PostItem
from app.utils import sanitize_filename

logger = logging.getLogger(__name__)


class PostFetchError(Exception):
    """User-friendly error raised when resolving or fetching a Telegram post fails."""


def _pick_largest_photo_size(photo: Any) -> tuple[Optional[Any], int, Optional[int], Optional[int]]:
    """Select the highest-resolution downloadable PhotoSize from a Telethon Photo."""
    sizes = getattr(photo, "sizes", None) or []
    best = None
    best_bytes = 0
    best_w = None
    best_h = None

    for size in sizes:
        if isinstance(size, PhotoSizeProgressive):
            byte_len = int(size.sizes[-1]) if getattr(size, "sizes", None) else 0
            w = getattr(size, "w", None)
            h = getattr(size, "h", None)
        elif isinstance(size, PhotoSize):
            byte_len = int(getattr(size, "size", 0) or 0)
            w = getattr(size, "w", None)
            h = getattr(size, "h", None)
        else:
            continue
        if byte_len >= best_bytes:
            best = size
            best_bytes = byte_len
            best_w = w
            best_h = h
    return best, best_bytes, best_w, best_h


def _guess_extension(mime_type: str, default_ext: str) -> str:
    if not mime_type:
        return default_ext
    custom_map = {
        "video/mp4": ".mp4",
        "video/x-matroska": ".mkv",
        "video/webm": ".webm",
        "audio/mpeg": ".mp3",
        "audio/mp4": ".m4a",
        "audio/ogg": ".ogg",
        "audio/flac": ".flac",
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "application/x-tgsticker": ".tgs",
        "application/pdf": ".pdf",
        "application/zip": ".zip",
        "application/x-rar-compressed": ".rar",
        "application/x-7z-compressed": ".7z",
        "application/vnd.android.package-archive": ".apk",
        "text/plain": ".txt",
    }
    if mime_type.lower() in custom_map:
        return custom_map[mime_type.lower()]
    guessed = mimetypes.guess_extension(mime_type)
    return guessed or default_ext


def extract_media_item(
    message: Any,
    chat_id: int,
    *,
    chat_protected: bool = False,
) -> Optional[MediaItem]:
    """Build a MediaItem (with InputFileLocation & DC info) from a Telethon Message."""
    media = getattr(message, "media", None)
    if media is None:
        return None

    msg_id = int(message.id)
    caption = str(getattr(message, "message", "") or "").strip()
    is_protected = bool(chat_protected or getattr(message, "noforwards", False))

    if isinstance(media, MessageMediaPhoto) and getattr(media, "photo", None) is not None:
        photo = media.photo
        best_size, file_size, width, height = _pick_largest_photo_size(photo)
        dc_id = int(getattr(photo, "dc_id", 0) or 0)
        input_location = None
        if best_size is not None and getattr(best_size, "type", None):
            input_location = InputPhotoFileLocation(
                id=photo.id,
                access_hash=photo.access_hash,
                file_reference=photo.file_reference,
                thumb_size=str(best_size.type),
            )
        file_name = sanitize_filename(f"photo_{msg_id}.jpg")
        return MediaItem(
            msg_id=msg_id,
            chat_id=chat_id,
            media_type=MediaType.PHOTO,
            file_name=file_name,
            file_size=file_size,
            mime_type="image/jpeg",
            dc_id=dc_id,
            width=width,
            height=height,
            caption=caption,
            is_protected=is_protected,
            supports_parallel=(
                input_location is not None and file_size >= PARALLEL_MIN_SIZE and dc_id > 0
            ),
            telethon_message=message,
            input_location=input_location,
        )

    if isinstance(media, MessageMediaDocument) and getattr(media, "document", None) is not None:
        doc = media.document
        attrs = getattr(doc, "attributes", None) or []
        mime_type = str(getattr(doc, "mime_type", "") or "")
        file_size = int(getattr(doc, "size", 0) or 0)
        dc_id = int(getattr(doc, "dc_id", 0) or 0)

        original_name = ""
        duration: Optional[int] = None
        width: Optional[int] = None
        height: Optional[int] = None
        performer = ""
        title = ""
        media_type = MediaType.DOCUMENT

        is_animated = False
        is_sticker = False
        is_video = False
        is_round_video = False
        is_audio = False
        is_voice = False

        for attr in attrs:
            if isinstance(attr, DocumentAttributeFilename):
                original_name = str(attr.file_name or "").strip()
            elif isinstance(attr, DocumentAttributeVideo):
                is_video = True
                is_round_video = bool(getattr(attr, "round_message", False))
                duration = int(round(float(getattr(attr, "duration", 0) or 0)))
                width = getattr(attr, "w", None)
                height = getattr(attr, "h", None)
            elif isinstance(attr, DocumentAttributeAudio):
                is_audio = True
                is_voice = bool(getattr(attr, "voice", False))
                duration = int(round(float(getattr(attr, "duration", 0) or 0)))
                performer = str(getattr(attr, "performer", "") or "").strip()
                title = str(getattr(attr, "title", "") or "").strip()
            elif isinstance(attr, DocumentAttributeAnimated):
                is_animated = True
            elif isinstance(attr, DocumentAttributeSticker):
                is_sticker = True

        if is_sticker:
            media_type = MediaType.STICKER
        elif is_animated:
            media_type = MediaType.ANIMATION
        elif is_round_video:
            media_type = MediaType.VIDEO_NOTE
        elif is_video or mime_type.startswith("video/"):
            media_type = MediaType.VIDEO
        elif is_voice:
            media_type = MediaType.VOICE
        elif is_audio or mime_type.startswith("audio/"):
            media_type = MediaType.AUDIO
        else:
            media_type = MediaType.DOCUMENT

        # Preserve original filename (including UTF-8 / Sinhala) whenever present
        if original_name:
            file_name = sanitize_filename(original_name)
        elif media_type == MediaType.AUDIO and (performer or title):
            ext = _guess_extension(mime_type, ".mp3")
            base = " - ".join(part for part in (performer, title) if part)
            file_name = sanitize_filename(f"{base}{ext}")
        else:
            default_exts = {
                MediaType.VIDEO: ".mp4",
                MediaType.VIDEO_NOTE: ".mp4",
                MediaType.ANIMATION: ".mp4",
                MediaType.VOICE: ".ogg",
                MediaType.AUDIO: ".mp3",
                MediaType.STICKER: ".webp",
                MediaType.DOCUMENT: ".bin",
            }
            ext = _guess_extension(mime_type, default_exts.get(media_type, ".bin"))
            file_name = sanitize_filename(f"{media_type.value}_{msg_id}{ext}")

        input_location = InputDocumentFileLocation(
            id=doc.id,
            access_hash=doc.access_hash,
            file_reference=doc.file_reference,
            thumb_size="",
        )
        return MediaItem(
            msg_id=msg_id,
            chat_id=chat_id,
            media_type=media_type,
            file_name=file_name,
            file_size=file_size,
            mime_type=mime_type,
            dc_id=dc_id,
            duration=duration,
            width=width,
            height=height,
            performer=performer,
            title=title,
            caption=caption,
            is_protected=is_protected,
            supports_parallel=(file_size >= PARALLEL_MIN_SIZE and dc_id > 0),
            telethon_message=message,
            input_location=input_location,
        )

    return None


class PostFetcher:
    """Fetches Telegram posts, full albums, captions, and lightweight preview thumbnails."""

    def __init__(self, thumbs_dir: Path) -> None:
        self.thumbs_dir = thumbs_dir
        self.thumbs_dir.mkdir(parents=True, exist_ok=True)

    async def resolve_entity(self, client: TelegramClient, parsed: ParsedLink) -> Any:
        """Resolve a public username or private -100<id> peer via Telethon."""
        target: Any = parsed.peer_id if parsed.is_private else parsed.username
        try:
            return await client.get_entity(target)
        except (ValueError, PeerIdInvalidError, ChannelInvalidError):
            if not parsed.is_private or parsed.peer_id is None:
                raise
            # Refresh dialog cache for private channels not yet seen by this session
            async for dialog in client.iter_dialogs():
                if int(dialog.id) == int(parsed.peer_id):
                    return dialog.entity
            raise PostFetchError(
                "Could not access this private chat. Make sure your account is a member of the channel or group."
            )

    async def fetch_post(
        self,
        client: TelegramClient,
        raw_url: str,
        *,
        force_full_album: bool = False,
    ) -> PostItem:
        """Parse `raw_url`, fetch the message (and full grouped album), and prepare preview data."""
        try:
            parsed = parse_telegram_link(raw_url)
        except LinkParseError as exc:
            raise PostFetchError(str(exc)) from exc

        try:
            entity = await self.resolve_entity(client, parsed)
            target_msg = await client.get_messages(entity, ids=parsed.message_id)
        except PostFetchError:
            raise
        except ChannelPrivateError as exc:
            raise PostFetchError(
                "This channel or group is private and your account does not have access to it."
            ) from exc
        except (UsernameNotOccupiedError, UsernameInvalidError) as exc:
            raise PostFetchError(
                f"Channel or username '{parsed.username}' was not found on Telegram."
            ) from exc
        except (ChatIdInvalidError, ChannelInvalidError, PeerIdInvalidError) as exc:
            raise PostFetchError(
                "Could not locate that chat. Check the link and confirm your account is a member."
            ) from exc
        except MsgIdInvalidError as exc:
            raise PostFetchError("Invalid message ID in the Telegram link.") from exc
        except FloodWaitError as exc:
            raise PostFetchError(
                f"Telegram rate limit reached. Wait {exc.seconds} seconds before fetching again."
            ) from exc
        except Exception as exc:
            logger.exception("Unexpected error fetching Telegram post")
            raise PostFetchError(f"Failed to fetch post: {exc}") from exc

        if target_msg is None:
            raise PostFetchError(
                "Message not found. It may have been deleted or belong to a chat you cannot view."
            )

        chat_id = int(tg_utils.get_peer_id(entity))
        chat_title = str(
            getattr(entity, "title", None)
            or getattr(entity, "first_name", None)
            or parsed.display_target
        )
        chat_username = getattr(entity, "username", None)
        chat_protected = bool(getattr(entity, "noforwards", False))

        grouped_id = getattr(target_msg, "grouped_id", None)
        single_forced = parsed.single_only and not force_full_album

        messages = [target_msg]
        if grouped_id is not None and not single_forced:
            start_id = max(1, parsed.message_id - ALBUM_SCAN_RADIUS)
            end_id = parsed.message_id + ALBUM_SCAN_RADIUS
            candidate_ids = list(range(start_id, end_id + 1))
            try:
                batch = await client.get_messages(entity, ids=candidate_ids)
                matched_by_id: dict[int, Any] = {int(target_msg.id): target_msg}
                for msg in batch or []:
                    if msg is not None and getattr(msg, "grouped_id", None) == grouped_id:
                        matched_by_id[int(msg.id)] = msg
                messages = [matched_by_id[mid] for mid in sorted(matched_by_id)]
            except FloodWaitError:
                # Fall back gracefully to the single already-fetched message
                messages = [target_msg]

        # Collect media items and combine unique non-empty captions cleanly
        media_items: list[MediaItem] = []
        captions: list[str] = []
        seen_captions: set[str] = set()
        post_protected = chat_protected

        for msg in messages:
            if getattr(msg, "noforwards", False):
                post_protected = True
            text = str(getattr(msg, "message", "") or "").strip()
            if text and text not in seen_captions:
                seen_captions.add(text)
                captions.append(text)
            item = extract_media_item(msg, chat_id, chat_protected=chat_protected)
            if item is not None:
                media_items.append(item)

        # Fetch lightweight thumbnails for preview cards
        for item in media_items:
            item.thumb_path = await self._fetch_thumbnail(client, item)

        self._prune_thumb_cache()

        return PostItem(
            source_url=parsed.normalized_url,
            chat_id=chat_id,
            chat_title=chat_title,
            chat_username=chat_username,
            primary_msg_id=int(target_msg.id),
            date=getattr(target_msg, "date", None),
            caption="\n\n".join(captions),
            is_protected=post_protected,
            is_album=len(messages) > 1 or (grouped_id is not None and not single_forced),
            single_forced=single_forced and grouped_id is not None,
            grouped_id=int(grouped_id) if grouped_id is not None else None,
            media_items=media_items,
        )

    async def refresh_media_item(
        self,
        client: TelegramClient,
        chat_id: int,
        msg_id: int,
    ) -> Optional[MediaItem]:
        """Re-fetch a message to obtain a fresh file_reference on FileReferenceExpiredError."""
        try:
            entity = await client.get_entity(chat_id)
            msg = await client.get_messages(entity, ids=msg_id)
            if msg is None:
                return None
            return extract_media_item(msg, chat_id)
        except Exception as exc:
            logger.warning("Failed to refresh file_reference for (%s, %s): %s", chat_id, msg_id, exc)
            return None

    async def _fetch_thumbnail(self, client: TelegramClient, item: MediaItem) -> Optional[str]:
        """Download a tiny preview thumbnail into TGDropData/thumbs/ if available."""
        if item.telethon_message is None:
            return None
        if item.media_type not in (
            MediaType.PHOTO,
            MediaType.VIDEO,
            MediaType.VIDEO_NOTE,
            MediaType.ANIMATION,
            MediaType.STICKER,
            MediaType.DOCUMENT,
        ):
            return None

        thumb_file = self.thumbs_dir / f"thumb_{abs(item.chat_id)}_{item.msg_id}.jpg"
        if thumb_file.exists() and thumb_file.stat().st_size > 0:
            return str(thumb_file)

        try:
            # thumb=0 picks the smallest thumbnail size to minimize data usage
            downloaded = await client.download_media(
                item.telethon_message,
                file=str(thumb_file),
                thumb=0,
            )
            if downloaded and Path(downloaded).exists() and Path(downloaded).stat().st_size > 0:
                return str(downloaded)
            thumb_file.unlink(missing_ok=True)
            return None
        except Exception:
            thumb_file.unlink(missing_ok=True)
            return None

    def _prune_thumb_cache(self) -> None:
        """Keep thumbnail disk cache bounded in file count and total bytes."""
        try:
            files = sorted(
                (p for p in self.thumbs_dir.iterdir() if p.is_file()),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            total_bytes = 0
            for idx, path in enumerate(files):
                size = path.stat().st_size
                if idx >= THUMB_MAX_CACHE_FILES or total_bytes + size > THUMB_MAX_CACHE_BYTES:
                    path.unlink(missing_ok=True)
                else:
                    total_bytes += size
        except OSError:
            pass
