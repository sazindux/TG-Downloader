"""Per-DC MTProtoSender connection pool for parallel chunk downloads."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Optional

from telethon import TelegramClient
from telethon.errors import AuthBytesInvalidError
from telethon.network import ConnectionTcpAbridged, MTProtoSender
from telethon.tl.functions.auth import (
    ExportAuthorizationRequest,
    ImportAuthorizationRequest,
)

from app.constants import CONNECT_TIMEOUT_SECONDS, REQUEST_TIMEOUT_SECONDS

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class PooledSender:
    """Wrapper around an authenticated MTProtoSender bound to a specific DC."""

    dc_id: int
    sender: MTProtoSender
    broken: bool = False


@dataclass
class _DCBucket:
    """Per-DC pool state with an export lock to prevent concurrent auth races."""

    dc_id: int
    export_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    idle: list[PooledSender] = field(default_factory=list)
    all_senders: list[PooledSender] = field(default_factory=list)


class DCConnectionPool:
    """Manages reusable MTProtoSender connections per Telegram Data Center.

    - Uses direct MTProto (`proxy=None`) by default unless the user explicitly enabled a proxy.
    - Handles cross-DC authorization cleanly via ExportAuthorization / ImportAuthorization
      protected by a per-DC asyncio.Lock.
    """

    def __init__(self, client: TelegramClient, proxy: Optional[tuple] = None) -> None:
        self._client = client
        self._proxy = proxy
        self._buckets: dict[int, _DCBucket] = {}
        self._pool_lock = asyncio.Lock()
        self._closed = False

    def _get_bucket(self, dc_id: int) -> _DCBucket:
        bucket = self._buckets.get(dc_id)
        if bucket is None:
            bucket = _DCBucket(dc_id=dc_id)
            self._buckets[dc_id] = bucket
        return bucket

    async def acquire(self, dc_id: int) -> PooledSender:
        """Borrow an authenticated MTProtoSender for `dc_id`, creating one if needed."""
        if self._closed:
            raise RuntimeError("DCConnectionPool is closed")

        async with self._pool_lock:
            bucket = self._get_bucket(dc_id)
            while bucket.idle:
                candidate = bucket.idle.pop()
                if not candidate.broken and candidate.sender.is_connected():
                    return candidate
                await self._dispose_sender(bucket, candidate)

        return await self._create_sender(dc_id)

    async def release(self, pooled: PooledSender) -> None:
        """Return a healthy sender to its DC bucket, or dispose of it if broken/closed."""
        async with self._pool_lock:
            bucket = self._get_bucket(pooled.dc_id)
            if self._closed or pooled.broken or not pooled.sender.is_connected():
                await self._dispose_sender(bucket, pooled)
                return
            bucket.idle.append(pooled)

    async def _create_sender(self, dc_id: int) -> PooledSender:
        """Connect a new MTProtoSender to `dc_id` and authorize it if cross-DC."""
        bucket = self._get_bucket(dc_id)
        primary_dc = int(self._client.session.dc_id)
        dc_option = await self._client._get_dc(dc_id)

        sender = MTProtoSender(
            None if dc_id != primary_dc else self._client.session.auth_key,
            loggers=self._client._log,
        )

        try:
            await asyncio.wait_for(
                sender.connect(
                    ConnectionTcpAbridged(
                        dc_option.ip_address,
                        dc_option.port,
                        dc_id,
                        loggers=self._client._log,
                        proxy=self._proxy,
                    )
                ),
                timeout=CONNECT_TIMEOUT_SECONDS,
            )

            if dc_id != primary_dc:
                # Guard ExportAuthorization per DC so workers never race on export/import
                async with bucket.export_lock:
                    exported = await asyncio.wait_for(
                        self._client(ExportAuthorizationRequest(dc_id=dc_id)),
                        timeout=REQUEST_TIMEOUT_SECONDS,
                    )
                    import_req = ImportAuthorizationRequest(
                        id=exported.id,
                        bytes=exported.bytes,
                    )
                    # Wrap with InvokeWithLayer + InitConnection via client's init request
                    init_req = self._client._init_request
                    init_req.query = import_req
                    try:
                        await asyncio.wait_for(
                            sender.send(init_req),
                            timeout=REQUEST_TIMEOUT_SECONDS,
                        )
                    except AuthBytesInvalidError:
                        # Retry once with a fresh export if Telegram invalidated the bytes
                        exported = await asyncio.wait_for(
                            self._client(ExportAuthorizationRequest(dc_id=dc_id)),
                            timeout=REQUEST_TIMEOUT_SECONDS,
                        )
                        init_req.query = ImportAuthorizationRequest(
                            id=exported.id,
                            bytes=exported.bytes,
                        )
                        await asyncio.wait_for(
                            sender.send(init_req),
                            timeout=REQUEST_TIMEOUT_SECONDS,
                        )
            else:
                # Same DC reuses the primary auth key directly
                pass
        except Exception:
            try:
                await sender.disconnect()
            except Exception:
                pass
            raise

        pooled = PooledSender(dc_id=dc_id, sender=sender)
        async with self._pool_lock:
            bucket.all_senders.append(pooled)
        return pooled

    async def _dispose_sender(self, bucket: _DCBucket, pooled: PooledSender) -> None:
        pooled.broken = True
        if pooled in bucket.all_senders:
            bucket.all_senders.remove(pooled)
        try:
            await pooled.sender.disconnect()
        except Exception:
            pass

    async def close_all(self) -> None:
        """Disconnect every pooled MTProtoSender cleanly on shutdown."""
        self._closed = True
        async with self._pool_lock:
            for bucket in self._buckets.values():
                senders = list(bucket.all_senders)
                bucket.idle.clear()
                bucket.all_senders.clear()
                for pooled in senders:
                    pooled.broken = True
                    try:
                        await pooled.sender.disconnect()
                    except Exception:
                        pass
            self._buckets.clear()
