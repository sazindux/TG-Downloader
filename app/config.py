"""Settings persistence (JSON) and layered Telegram API credential resolver."""

from __future__ import annotations

import importlib
import json
import logging
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

from app.api_cred_parser import API_HASH_EXACT_RE, MAX_INT32
from app.constants import (
    DEFAULT_CONNECTIONS,
    DEFAULT_MAX_CONCURRENT_FILES,
    MAX_CONCURRENT_FILES,
    MAX_CONNECTIONS,
    MIN_CONCURRENT_FILES,
    MIN_CONNECTIONS,
    THEME_DARK,
    VALID_THEMES,
)

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ProxyConfig:
    """Optional proxy settings (disabled by default for direct MTProto traffic)."""

    enabled: bool = False
    scheme: str = "socks5"  # socks5 | http
    host: str = ""
    port: int = 1080
    username: str = ""
    password: str = ""

    def to_telethon_tuple(self) -> Optional[tuple]:
        """Return Telethon proxy tuple when explicitly enabled and valid."""
        if not self.enabled or not self.host.strip() or self.port <= 0:
            return None
        scheme = self.scheme.lower().strip()
        if scheme not in ("socks5", "http"):
            return None
        if self.username:
            return (scheme, self.host.strip(), int(self.port), True, self.username, self.password)
        return (scheme, self.host.strip(), int(self.port))


@dataclass(slots=True)
class AppSettings:
    """User-configurable settings stored in TGDropData/config.json."""

    download_dir: str = ""
    connections_per_file: int = DEFAULT_CONNECTIONS
    max_concurrent_files: int = DEFAULT_MAX_CONCURRENT_FILES
    theme: str = THEME_DARK
    direct_connection: bool = True
    proxy_scheme: str = "socks5"
    proxy_host: str = ""
    proxy_port: int = 1080
    proxy_username: str = ""
    proxy_password: str = ""
    custom_api_id: int = 0
    custom_api_hash: str = ""
    custom_player_path: str = ""
    auto_clipboard_api: bool = True
    reduce_motion: bool = False

    def proxy_config(self) -> ProxyConfig:
        return ProxyConfig(
            enabled=not self.direct_connection,
            scheme=self.proxy_scheme,
            host=self.proxy_host,
            port=self.proxy_port,
            username=self.proxy_username,
            password=self.proxy_password,
        )

    def normalize(self, default_download_dir: Path) -> None:
        """Clamp numeric fields and ensure valid defaults."""
        if not self.download_dir.strip():
            self.download_dir = str(default_download_dir)
        self.connections_per_file = max(
            MIN_CONNECTIONS, min(MAX_CONNECTIONS, int(self.connections_per_file))
        )
        self.max_concurrent_files = max(
            MIN_CONCURRENT_FILES,
            min(MAX_CONCURRENT_FILES, int(self.max_concurrent_files)),
        )
        if self.theme not in VALID_THEMES:
            self.theme = THEME_DARK
        if self.proxy_scheme not in ("socks5", "http"):
            self.proxy_scheme = "socks5"
        try:
            self.proxy_port = max(1, min(65535, int(self.proxy_port)))
        except (TypeError, ValueError):
            self.proxy_port = 1080
        try:
            val = int(self.custom_api_id)
            self.custom_api_id = val if 0 <= val <= MAX_INT32 else 0
        except (TypeError, ValueError):
            self.custom_api_id = 0
        self.custom_api_hash = str(self.custom_api_hash or "").strip()
        self.custom_player_path = str(self.custom_player_path or "").strip()
        self.auto_clipboard_api = bool(self.auto_clipboard_api)
        self.reduce_motion = bool(self.reduce_motion)


@dataclass(frozen=True, slots=True)
class ResolvedCredentials:
    """Resolved Telegram API credentials along with their provenance."""

    api_id: int
    api_hash: str
    source: str  # "Saved on this device" | "Built-in build config" | "Environment" | "Not configured"

    @property
    def is_valid(self) -> bool:
        return (
            1 <= self.api_id <= MAX_INT32
            and bool(API_HASH_EXACT_RE.match(self.api_hash.strip()))
        )


def _load_build_config() -> tuple[int, str]:
    """Safely load optional build-time injected app/build_config.py."""
    try:
        mod = importlib.import_module("app.build_config")
        api_id = int(getattr(mod, "TG_API_ID", 0) or 0)
        api_hash = str(getattr(mod, "TG_API_HASH", "") or "").strip()
        return api_id, api_hash
    except ModuleNotFoundError:
        return 0, ""
    except Exception as exc:
        logger.warning("Failed to load app.build_config: %s", exc)
        return 0, ""


def _load_env_credentials() -> tuple[int, str]:
    """Read TG_API_ID and TG_API_HASH from environment variables."""
    raw_id = os.environ.get("TG_API_ID", "").strip()
    raw_hash = os.environ.get("TG_API_HASH", "").strip()
    if not raw_id or not raw_hash:
        return 0, ""
    try:
        return int(raw_id), raw_hash
    except ValueError:
        logger.warning("Ignoring invalid TG_API_ID environment variable")
        return 0, ""


class ConfigManager:
    """Loads, validates, and atomically persists TGDrop settings."""

    def __init__(self, config_path: Path, default_download_dir: Path) -> None:
        self.config_path = config_path
        self.default_download_dir = default_download_dir
        self.settings = self.load()

    def load(self) -> AppSettings:
        settings = AppSettings(download_dir=str(self.default_download_dir))
        if self.config_path.exists():
            try:
                raw = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for key in asdict(settings):
                        if key in raw and raw[key] is not None:
                            setattr(settings, key, raw[key])
            except Exception as exc:
                logger.warning("Could not parse config.json, using defaults: %s", exc)
        settings.normalize(self.default_download_dir)
        return settings

    def save(self) -> None:
        self.settings.normalize(self.default_download_dir)
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.config_path.with_suffix(".json.tmp")
        payload = json.dumps(asdict(self.settings), indent=2, ensure_ascii=False)
        tmp_path.write_text(payload, encoding="utf-8")
        os.replace(tmp_path, self.config_path)

    def resolve_credentials(self) -> ResolvedCredentials:
        """Resolve Telegram API credentials using the strict priority chain:

        1. Saved user credentials in portable TGDropData/config.json
        2. Optional build-time injected app/build_config.py
        3. Environment variables TG_API_ID / TG_API_HASH
        """
        if (
            1 <= self.settings.custom_api_id <= MAX_INT32
            and API_HASH_EXACT_RE.match(self.settings.custom_api_hash)
        ):
            return ResolvedCredentials(
                api_id=self.settings.custom_api_id,
                api_hash=self.settings.custom_api_hash,
                source="Saved on this device",
            )

        build_id, build_hash = _load_build_config()
        if 1 <= build_id <= MAX_INT32 and API_HASH_EXACT_RE.match(build_hash):
            return ResolvedCredentials(
                api_id=build_id,
                api_hash=build_hash,
                source="Built-in build config",
            )

        env_id, env_hash = _load_env_credentials()
        if 1 <= env_id <= MAX_INT32 and API_HASH_EXACT_RE.match(env_hash):
            return ResolvedCredentials(
                api_id=env_id,
                api_hash=env_hash,
                source="Environment",
            )

        return ResolvedCredentials(api_id=0, api_hash="", source="Not configured")

    def set_custom_credentials(self, api_id: int, api_hash: str) -> None:
        self.settings.custom_api_id = max(0, int(api_id))
        self.settings.custom_api_hash = api_hash.strip().lower()
        self.save()

    def clear_custom_credentials(self) -> None:
        self.settings.custom_api_id = 0
        self.settings.custom_api_hash = ""
        self.save()

    def get_download_dir(self) -> Path:
        path = Path(self.settings.download_dir or str(self.default_download_dir))
        path.mkdir(parents=True, exist_ok=True)
        return path
