"""Pure, unit-testable parser and validator for Telegram API ID & API Hash clipboard text."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

MAX_INT32 = 2_147_483_647

BOT_TOKEN_RE = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{20,}$")
BOT_TOKEN_SEARCH_RE = re.compile(r"(?<![A-Za-z0-9_])\d{5,15}:[A-Za-z0-9_-]{20,}(?![A-Za-z0-9_])")
API_ID_EXACT_RE = re.compile(r"^\d{5,10}$")
API_HASH_EXACT_RE = re.compile(r"^[0-9a-fA-F]{32}$")

_LABELED_API_ID_RE = re.compile(
    r"(?i)(?:app\s+)?api[\s_-]*id\s*[:=\-]?\s*(\d{5,10})\b"
)
_LABELED_API_HASH_RE = re.compile(
    r"(?i)(?:app\s+)?api[\s_-]*hash\s*[:=\-]?\s*([0-9a-fA-F]{32})\b"
)
_TOKEN_API_HASH_RE = re.compile(r"(?<![0-9a-fA-F])([0-9a-fA-F]{32})(?![0-9a-fA-F])")
_TOKEN_API_ID_RE = re.compile(r"(?<![0-9a-fA-F])(\d{5,10})(?![0-9a-fA-F])")

BOT_TOKEN_WARNING = (
    "That looks like a Bot Token from @BotFather. "
    "Get your App api_id and api_hash from my.telegram.org."
)


@dataclass(frozen=True, slots=True)
class CredParseResult:
    """Result of inspecting clipboard or pasted text for Telegram API credentials."""

    api_id: Optional[int] = None
    api_hash: Optional[str] = None
    is_bot_token: bool = False
    warning: str = ""

    @property
    def found_any(self) -> bool:
        return self.api_id is not None or self.api_hash is not None


def _valid_int32_api_id(digits: str) -> Optional[int]:
    if not API_ID_EXACT_RE.match(digits):
        return None
    try:
        val = int(digits)
    except ValueError:
        return None
    if 1 <= val <= MAX_INT32:
        return val
    return None


def parse_api_credentials_text(text: str) -> CredParseResult:
    """Inspect clipboard or pasted text and extract valid `api_id` and/or `api_hash`.

    - Explicitly rejects BotFather tokens (`123456789:AA...`) with a helpful warning.
    - Enforces strict signed 32-bit integer range (`1 <= api_id <= 2_147_483_647`).
    - Requires exact 32-character hexadecimal `api_hash`.
    - Supports single-field copies as well as combined multi-line copies from `my.telegram.org`.
    """
    raw = (text or "").strip()
    if not raw or len(raw) > 8192:
        return CredParseResult()

    # 1. Explicit BotFather token rejection
    if BOT_TOKEN_RE.match(raw) or BOT_TOKEN_SEARCH_RE.search(raw):
        return CredParseResult(is_bot_token=True, warning=BOT_TOKEN_WARNING)

    # 2. Exact single-value matches
    exact_id = _valid_int32_api_id(raw)
    if exact_id is not None:
        return CredParseResult(api_id=exact_id)

    if API_HASH_EXACT_RE.match(raw):
        return CredParseResult(api_hash=raw.lower())

    # 3. Multi-line / combined copy from my.telegram.org
    found_id: Optional[int] = None
    found_hash: Optional[str] = None

    labeled_id = _LABELED_API_ID_RE.search(raw)
    if labeled_id:
        found_id = _valid_int32_api_id(labeled_id.group(1))

    labeled_hash = _LABELED_API_HASH_RE.search(raw)
    if labeled_hash:
        found_hash = labeled_hash.group(1).lower()

    # Fallback: if multi-line text contains both an unlabeled 32-hex hash and a valid 5-10 digit id
    if found_hash is None:
        hash_match = _TOKEN_API_HASH_RE.search(raw)
        if hash_match:
            found_hash = hash_match.group(1).lower()

    if found_id is None and (found_hash is not None or "\n" in raw):
        # Only pull unlabeled numbers when accompanied by a hash or structured lines
        for match in _TOKEN_API_ID_RE.finditer(raw):
            candidate = _valid_int32_api_id(match.group(1))
            if candidate is not None:
                found_id = candidate
                break

    return CredParseResult(api_id=found_id, api_hash=found_hash)


def validate_api_credentials(raw_id: str, raw_hash: str) -> tuple[bool, str, int, str]:
    """Validate manual or auto-filled API ID and API Hash inputs.

    Returns `(is_valid, error_message, parsed_api_id, normalized_api_hash)`.
    """
    id_str = (raw_id or "").strip()
    hash_str = (raw_hash or "").strip()

    if BOT_TOKEN_RE.match(id_str) or BOT_TOKEN_RE.match(hash_str):
        return False, BOT_TOKEN_WARNING, 0, ""

    if not id_str:
        return False, "Enter your numeric App api_id from my.telegram.org.", 0, ""

    if not id_str.isdigit():
        return False, "App api_id must contain numbers only.", 0, ""

    api_id = int(id_str)
    if api_id < 1 or api_id > MAX_INT32:
        return (
            False,
            f"App api_id must be between 1 and {MAX_INT32:,} (32-bit integer).",
            0,
            "",
        )

    if not hash_str:
        return False, "Enter your 32-character App api_hash from my.telegram.org.", 0, ""

    if not API_HASH_EXACT_RE.match(hash_str):
        return (
            False,
            "App api_hash must be an exact 32-character hexadecimal string.",
            0,
            "",
        )

    return True, "", api_id, hash_str.lower()
