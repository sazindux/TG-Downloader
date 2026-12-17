"""Telethon MTProto client manager: direct connection, Phone/OTP/2FA auth, graceful lifecycle."""

from __future__ import annotations

import logging
import platform
from pathlib import Path
from typing import Optional

from telethon import TelegramClient
from telethon.errors import (
    ApiIdInvalidError,
    ApiIdPublishedFloodError,
    AuthKeyDuplicatedError,
    AuthKeyUnregisteredError,
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    PhoneNumberBannedError,
    PhoneNumberFloodError,
    PhoneNumberInvalidError,
    SessionExpiredError,
    SessionPasswordNeededError,
    SessionRevokedError,
    UserDeactivatedBanError,
    UserDeactivatedError,
)

from app.config import ConfigManager, ResolvedCredentials
from app.constants import APP_CLIENT_VERSION, CONNECT_TIMEOUT_SECONDS, DEVICE_MODEL
from app.models import UserAccountInfo

logger = logging.getLogger(__name__)

TERMINAL_AUTH_ERRORS = (
    AuthKeyUnregisteredError,
    AuthKeyDuplicatedError,
    SessionRevokedError,
    SessionExpiredError,
    UserDeactivatedError,
    UserDeactivatedBanError,
)


class AuthFlowError(Exception):
    """User-facing authentication error with optional retry wait or API edit flag."""

    def __init__(
        self,
        message: str,
        *,
        flood_seconds: int = 0,
        needs_2fa: bool = False,
        api_credential_error: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.flood_seconds = flood_seconds
        self.needs_2fa = needs_2fa
        self.api_credential_error = api_credential_error


class TGClientManager:
    """Owns the single Telethon TelegramClient instance for the desktop app."""

    def __init__(self, session_path: Path, config_manager: ConfigManager) -> None:
        self.session_path = session_path
        self.config_manager = config_manager
        self._client: Optional[TelegramClient] = None
        self._phone: str = ""
        self._phone_code_hash: str = ""
        self._account_info: Optional[UserAccountInfo] = None

    @property
    def client(self) -> Optional[TelegramClient]:
        return self._client

    @property
    def account_info(self) -> Optional[UserAccountInfo]:
        return self._account_info

    @property
    def active_credentials(self) -> ResolvedCredentials:
        return self.config_manager.resolve_credentials()

    def _build_client(self) -> TelegramClient:
        creds = self.config_manager.resolve_credentials()
        if not creds.is_valid:
            raise AuthFlowError(
                "Telegram API credentials are not configured.",
                api_credential_error=True,
            )

        proxy_tuple = self.config_manager.settings.proxy_config().to_telethon_tuple()
        sys_ver = f"{platform.system()} {platform.release()}".strip()

        return TelegramClient(
            str(self.session_path),
            creds.api_id,
            creds.api_hash,
            device_model=DEVICE_MODEL,
            system_version=sys_ver,
            app_version=APP_CLIENT_VERSION,
            proxy=proxy_tuple,  # None by default -> direct MTProto traffic
            connection_retries=5,
            retry_delay=2,
            timeout=int(CONNECT_TIMEOUT_SECONDS),
            auto_reconnect=True,
            receive_updates=False,  # Reduces background data usage dramatically
            flood_sleep_threshold=0,  # Handle FloodWait explicitly with UI feedback
        )

    async def ensure_connected(self) -> TelegramClient:
        """Create (if needed) and connect the Telethon client without prompting."""
        if self._client is None:
            self._client = self._build_client()
        if not self._client.is_connected():
            await self._client.connect()
        return self._client

    async def reconnect_with_current_settings(self) -> bool:
        """Rebuild and reconnect the client (e.g. after changing proxy or API override)."""
        await self.disconnect()
        client = await self.ensure_connected()
        authorized = await client.is_user_authorized()
        if authorized:
            await self.refresh_account_info()
        return authorized

    async def check_authorized(self) -> bool:
        """Check whether an existing portable session is authorized."""
        creds = self.config_manager.resolve_credentials()
        if not creds.is_valid:
            return False
        try:
            client = await self.ensure_connected()
            authorized = await client.is_user_authorized()
            if authorized:
                await self.refresh_account_info()
            return bool(authorized)
        except TERMINAL_AUTH_ERRORS as exc:
            logger.warning("Existing Telegram session is no longer valid: %s", type(exc).__name__)
            await self.disconnect()
            self._remove_local_session_files()
            return False

    async def refresh_account_info(self) -> Optional[UserAccountInfo]:
        """Fetch the signed-in user's basic profile summary."""
        if self._client is None:
            return None
        me = await self._client.get_me()
        if me is None:
            self._account_info = None
            return None
        self._account_info = UserAccountInfo(
            user_id=int(me.id),
            first_name=str(getattr(me, "first_name", "") or ""),
            last_name=str(getattr(me, "last_name", "") or ""),
            username=str(getattr(me, "username", "") or ""),
            phone=str(getattr(me, "phone", "") or ""),
        )
        return self._account_info

    async def send_code(self, phone: str) -> None:
        """Request a Telegram login OTP code for `phone` (E.164 format)."""
        cleaned = phone.strip().replace(" ", "").replace("-", "")
        if not cleaned.startswith("+") or len(cleaned) < 8:
            raise AuthFlowError("Enter a valid international phone number, e.g. +94771234567.")

        try:
            client = await self.ensure_connected()
            sent = await client.send_code_request(cleaned)
            self._phone = cleaned
            self._phone_code_hash = str(sent.phone_code_hash)
        except FloodWaitError as exc:
            raise AuthFlowError(
                f"Too many login attempts. Wait {exc.seconds} seconds before trying again.",
                flood_seconds=int(exc.seconds),
            ) from exc
        except ApiIdPublishedFloodError as exc:
            raise AuthFlowError(
                "This API ID is rate-limited by Telegram (API_ID_PUBLISHED_FLOOD). "
                "Set your own API ID and API Hash from my.telegram.org.",
                api_credential_error=True,
            ) from exc
        except ApiIdInvalidError as exc:
            raise AuthFlowError(
                "Invalid Telegram API ID or API Hash. Check your credentials at my.telegram.org.",
                api_credential_error=True,
            ) from exc
        except PhoneNumberInvalidError as exc:
            raise AuthFlowError("Invalid phone number. Include the country code (e.g. +94...).") from exc
        except PhoneNumberBannedError as exc:
            raise AuthFlowError("This phone number is banned from Telegram.") from exc
        except PhoneNumberFloodError as exc:
            raise AuthFlowError(
                "Too many code requests for this number. Try again later."
            ) from exc
        except OSError as exc:
            raise AuthFlowError(
                f"Could not reach Telegram servers. Check your internet connection ({exc})."
            ) from exc

    async def verify_code(self, code: str) -> UserAccountInfo:
        """Submit the OTP code. Raises AuthFlowError(needs_2fa=True) if 2FA is required."""
        digits = "".join(ch for ch in (code or "") if ch.isdigit())
        if len(digits) < 4:
            raise AuthFlowError("Enter the verification code sent to your Telegram app or SMS.")
        if not self._phone or not self._phone_code_hash:
            raise AuthFlowError("Login session expired. Enter your phone number again.")

        try:
            client = await self.ensure_connected()
            await client.sign_in(
                phone=self._phone,
                code=digits,
                phone_code_hash=self._phone_code_hash,
            )
            info = await self.refresh_account_info()
            assert info is not None
            return info
        except SessionPasswordNeededError as exc:
            raise AuthFlowError(
                "Two-step verification is enabled. Enter your cloud password.",
                needs_2fa=True,
            ) from exc
        except PhoneCodeInvalidError as exc:
            raise AuthFlowError("Incorrect verification code. Check the code and try again.") from exc
        except PhoneCodeExpiredError as exc:
            raise AuthFlowError("Verification code expired. Click Resend Code to get a new one.") from exc
        except FloodWaitError as exc:
            raise AuthFlowError(
                f"Too many attempts. Wait {exc.seconds} seconds before trying again.",
                flood_seconds=int(exc.seconds),
            ) from exc

    async def verify_2fa_password(self, password: str) -> UserAccountInfo:
        """Complete sign-in with the account's Telegram 2FA cloud password."""
        if not password:
            raise AuthFlowError("Enter your two-step verification password.")

        try:
            client = await self.ensure_connected()
            await client.sign_in(password=password)
            info = await self.refresh_account_info()
            assert info is not None
            return info
        except PasswordHashInvalidError as exc:
            raise AuthFlowError("Incorrect two-step verification password.") from exc
        except FloodWaitError as exc:
            raise AuthFlowError(
                f"Too many password attempts. Wait {exc.seconds} seconds.",
                flood_seconds=int(exc.seconds),
            ) from exc

    async def logout(self) -> None:
        """Explicitly log out on Telegram servers and remove local session files."""
        if self._client is not None:
            try:
                if self._client.is_connected():
                    await self._client.log_out()
            except Exception as exc:
                logger.warning("Telegram log_out returned an error: %s", exc)
            finally:
                await self.disconnect()
        self._account_info = None
        self._phone = ""
        self._phone_code_hash = ""
        self._remove_local_session_files()

    async def disconnect(self) -> None:
        """Gracefully disconnect without revoking the session."""
        if self._client is not None:
            try:
                await self._client.disconnect()
            except Exception as exc:
                logger.debug("Ignoring error during client disconnect: %s", exc)
            finally:
                self._client = None

    def _remove_local_session_files(self) -> None:
        """Delete the SQLiteSession file and any WAL/journal sidecars."""
        base = str(self.session_path)
        for suffix in (".session", ".session-journal", ".session-wal", ".session-shm"):
            Path(f"{base}{suffix}").unlink(missing_ok=True)
