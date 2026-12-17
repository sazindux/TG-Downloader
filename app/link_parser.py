"""Robust Telegram message link and deep-link parser."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import parse_qs, urlparse

_ALLOWED_HOSTS = frozenset({"t.me", "www.t.me", "telegram.me", "www.telegram.me", "telegram.dog"})
_USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,31}$")
_DIGITS_RE = re.compile(r"^\d+$")


class LinkParseError(ValueError):
    """Raised when a string is not a supported Telegram post or message link."""


@dataclass(frozen=True, slots=True)
class ParsedLink:
    """Structured representation of a Telegram post/message link."""

    raw_url: str
    normalized_url: str
    is_private: bool
    message_id: int
    username: Optional[str] = None
    channel_id: Optional[int] = None  # Raw positive ID from /c/<id> or tg://privatepost
    peer_id: Optional[int] = None  # -100<channel_id> for private supergroups/channels
    topic_id: Optional[int] = None
    single_only: bool = False
    comment_id: Optional[int] = None

    @property
    def display_target(self) -> str:
        if self.username:
            return f"@{self.username}"
        if self.peer_id is not None:
            return str(self.peer_id)
        return "Unknown"


def _parse_optional_positive_int(raw: Optional[str]) -> Optional[int]:
    if not raw:
        return None
    if _DIGITS_RE.match(raw):
        val = int(raw)
        return val if val > 0 else None
    return None


def parse_telegram_link(raw_input: str) -> ParsedLink:
    """Parse any standard Telegram post URL or tg:// deep link.

    Supported formats:
    - https://t.me/<username>/<msg_id>
    - https://t.me/<username>/<topic_id>/<msg_id>
    - https://t.me/s/<username>/<msg_id>
    - https://t.me/c/<channel_id>/<msg_id>
    - https://t.me/c/<channel_id>/<topic_id>/<msg_id>
    - tg://privatepost?channel=<id>&post=<msg_id>[&thread=<topic_id>]
    - Tolerates http://, telegram.me/, telegram.dog/, missing scheme, ?single, ?comment=...
    """
    text = (raw_input or "").strip()
    if not text:
        raise LinkParseError("Paste a Telegram post link to continue.")

    # Handle bare host links like "t.me/channel/123"
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", text):
        if text.startswith(("t.me/", "www.t.me/", "telegram.me/", "telegram.dog/")):
            text = f"https://{text}"
        else:
            raise LinkParseError(
                "Invalid link format. Expected a t.me/... or tg://privatepost?... link."
            )

    parsed = urlparse(text)
    scheme = parsed.scheme.lower()
    query = parse_qs(parsed.query, keep_blank_values=True)

    single_only = "single" in query
    comment_id = _parse_optional_positive_int(query.get("comment", [None])[0])
    query_thread_id = _parse_optional_positive_int(query.get("thread", [None])[0])

    # Deep link: tg://privatepost?channel=123456&post=789
    if scheme == "tg":
        netloc = parsed.netloc.lower()
        if netloc == "privatepost":
            channel_raw = (query.get("channel", [""])[0] or "").strip()
            post_raw = (query.get("post", [""])[0] or "").strip()
            if not _DIGITS_RE.match(channel_raw) or not _DIGITS_RE.match(post_raw):
                raise LinkParseError(
                    "Invalid tg://privatepost link: missing numeric channel or post ID."
                )
            channel_id = int(channel_raw)
            msg_id = int(post_raw)
            if channel_id <= 0 or msg_id <= 0:
                raise LinkParseError("Channel ID and message ID must be positive integers.")
            peer_id = int(f"-100{channel_id}")
            norm = (
                f"https://t.me/c/{channel_id}/{query_thread_id}/{msg_id}"
                if query_thread_id
                else f"https://t.me/c/{channel_id}/{msg_id}"
            )
            return ParsedLink(
                raw_url=raw_input.strip(),
                normalized_url=norm,
                is_private=True,
                message_id=msg_id,
                channel_id=channel_id,
                peer_id=peer_id,
                topic_id=query_thread_id,
                single_only=single_only,
                comment_id=comment_id,
            )

        if netloc == "resolve":
            domain = (query.get("domain", [""])[0] or "").strip().lstrip("@")
            post_raw = (query.get("post", [""])[0] or "").strip()
            if not _USERNAME_RE.match(domain) or not _DIGITS_RE.match(post_raw):
                raise LinkParseError(
                    "Invalid tg://resolve link: missing username or post ID."
                )
            msg_id = int(post_raw)
            if msg_id <= 0:
                raise LinkParseError("Message ID must be a positive integer.")
            norm = f"https://t.me/{domain}/{msg_id}"
            return ParsedLink(
                raw_url=raw_input.strip(),
                normalized_url=norm,
                is_private=False,
                message_id=msg_id,
                username=domain,
                topic_id=query_thread_id,
                single_only=single_only,
                comment_id=comment_id,
            )

        raise LinkParseError(f"Unsupported tg:// deep link action: {netloc or 'unknown'}.")

    if scheme not in ("http", "https"):
        raise LinkParseError("Only https://t.me/... and tg://privatepost?... links are supported.")

    host = parsed.netloc.lower()
    if host not in _ALLOWED_HOSTS:
        raise LinkParseError(f"Unsupported domain '{host}'. Use a t.me or telegram.me link.")

    segments = [seg for seg in parsed.path.split("/") if seg]
    if not segments:
        raise LinkParseError("Link is missing a channel name and message ID.")

    # Private channel / supergroup: /c/<channel_id>/<msg_id> or /c/<channel_id>/<topic_id>/<msg_id>
    if segments[0].lower() == "c":
        if len(segments) not in (3, 4):
            raise LinkParseError(
                "Invalid private link. Expected t.me/c/<channel_id>/<msg_id> or t.me/c/<channel_id>/<topic_id>/<msg_id>."
            )
        channel_raw = segments[1]
        if not _DIGITS_RE.match(channel_raw):
            raise LinkParseError("Invalid private channel ID in link.")
        channel_id = int(channel_raw)
        if channel_id <= 0:
            raise LinkParseError("Channel ID must be a positive integer.")

        if len(segments) == 3:
            topic_id = query_thread_id
            msg_raw = segments[2]
        else:
            topic_raw, msg_raw = segments[2], segments[3]
            if not _DIGITS_RE.match(topic_raw):
                raise LinkParseError("Invalid topic ID in private link.")
            topic_id = int(topic_raw)

        if not _DIGITS_RE.match(msg_raw):
            raise LinkParseError("Invalid message ID in private link.")
        msg_id = int(msg_raw)
        if msg_id <= 0:
            raise LinkParseError("Message ID must be a positive integer.")

        peer_id = int(f"-100{channel_id}")
        norm = (
            f"https://t.me/c/{channel_id}/{topic_id}/{msg_id}"
            if topic_id
            else f"https://t.me/c/{channel_id}/{msg_id}"
        )
        return ParsedLink(
            raw_url=raw_input.strip(),
            normalized_url=norm,
            is_private=True,
            message_id=msg_id,
            channel_id=channel_id,
            peer_id=peer_id,
            topic_id=topic_id,
            single_only=single_only,
            comment_id=comment_id,
        )

    # Reject invite links clearly
    if segments[0].startswith("+") or segments[0].lower() == "joinchat":
        raise LinkParseError(
            "This is a chat invite link, not a message link. Open the chat and copy a specific post link."
        )

    # Strip web preview prefix /s/<username>/<msg_id>
    if segments[0].lower() == "s" and len(segments) >= 3:
        segments = segments[1:]

    if len(segments) not in (2, 3):
        raise LinkParseError(
            "Link must include a message ID, e.g. https://t.me/channel/123."
        )

    username = segments[0].lstrip("@")
    if not _USERNAME_RE.match(username):
        raise LinkParseError(f"Invalid Telegram username '{username}' in link.")

    if len(segments) == 2:
        topic_id = query_thread_id
        msg_raw = segments[1]
    else:
        topic_raw, msg_raw = segments[1], segments[2]
        if not _DIGITS_RE.match(topic_raw):
            raise LinkParseError("Invalid topic ID in link.")
        topic_id = int(topic_raw)

    if not _DIGITS_RE.match(msg_raw):
        raise LinkParseError("Invalid message ID in link.")
    msg_id = int(msg_raw)
    if msg_id <= 0:
        raise LinkParseError("Message ID must be a positive integer.")

    norm = (
        f"https://t.me/{username}/{topic_id}/{msg_id}"
        if topic_id
        else f"https://t.me/{username}/{msg_id}"
    )
    return ParsedLink(
        raw_url=raw_input.strip(),
        normalized_url=norm,
        is_private=False,
        message_id=msg_id,
        username=username,
        topic_id=topic_id,
        single_only=single_only,
        comment_id=comment_id,
    )
