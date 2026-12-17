"""Per-DC MTProtoSender connection pool with proper InvokeWithLayerRequest handshakes."""

from __future__ import annotations

import asyncio
import logging
import platform
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from telethon.errors import AuthBytesInvalidError
from telethon.network import ConnectionTcpAbridged, MTProtoSender
from telethon.tl.alltlobjects import LAYER
from telethon.tl.functions import InitConnectionRequest, InvokeWithLayerRequest
from telethon.tl.functions.auth import (
    ExportAuthorizationRequest,
    ImportAuthorizationRequest,
)
from telethon.tl.functions.help import GetConfigRequest

from app.constants import (
    APP_CLIENT_VERSION,
    CONNECT_TIMEOUT_SECONDS,
    DEVICE_MODEL,
    REQUEST_TIMEOUT_SECONDS,
)

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class PooledSender:
    """Wrapper around an initialized MTProtoSender bound to a specific DC."""

    dc_id: int
    sender: Any
    initialized: bool = False
    broken: bool = False


@dataclass
class _DCBucket:
    """Per-DC pool state with an export lock to prevent concurrent auth races."""

    dc_id: int
    export_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    idle: list[PooledSender] = field(default_factory=list)
    all_senders: list[PooledSender] = field(default_factory=list)


def build_init_layer_request(
    *,
    api_id: int,
    inner_query: Any,
    device_model: str = DEVICE_MODEL,
    system_version: Optional[str] = None,
    app_version: str = APP_CLIENT_VERSION,
) -> InvokeWithLayerRequest:
    """Build the mandatory first RPC request for any new MTProtoSender connection.

    Telegram requires the very first request on every newly opened MTProto
    connection to be `InvokeWithLayerRequest(layer=LAYER, query=InitConnectionRequest(...))`.
    """
    sys_ver = system_version or f"{platform.system()} {platform.release()}".strip() or "Desktop"
    return InvokeWithLayerRequest(
        layer=LAYER,
        query=InitConnectionRequest(
            api_id=int(api_id),
            device_model=device_model,
            system_version=sys_ver,
            app_version=app_version,
            system_lang_code="en",
            lang_pack="",
            lang_code="en",
            query=inner_query,
        ),
    )


class DCConnectionPool:
    """Manages reusable MTProtoSender connections per Telegram Data Center.

    - Uses direct MTProto (`proxy=None`) by default unless the user explicitly enabled a proxy.
    - Always sends `InvokeWithLayerRequest(layer=LAYER, query=InitConnectionRequest(...))`
      as the very first request on EVERY new sender (both primary DC and cross-DC).
    - Skips `ExportAuthorizationRequest` on the primary DC (reusing primary `auth_key` +
      `GetConfigRequest`), and guards cross-DC `ExportAuthorizationRequest` with a per-DC lock.
    """

    def __init__(
        self,
        client: Any,
        proxy: Optional[tuple] = None,
        *,
        sender_factory: Optional[Callable[..., Any]] = None,
        connection_factory: Optional[Callable[..., Any]] = None,
    ) -> None:
        self._client = client
        self._proxy = proxy
        self._sender_factory = sender_factory or MTProtoSender
        self._connection_factory = connection_factory or ConnectionTcpAbridged
        self._buckets: dict[int, _DCBucket] = {}
        self._pool_lock = asyncio.Lock()
        self._closed = False

    def _get_bucket(self, dc_id: int) -> _DCBucket:
        bucket = self._buckets.get(dc_id)
        if bucket is None:
            bucket = _DCBucket(dc_id=dc_id)
            self._buckets[dc_id] = bucket
        return bucket

    def _resolve_api_id(self) -> int:
        api_id = getattr(self._client, "api_id", None)
        if api_id:
            return int(api_id)
        init_req = getattr(self._client, "_init_request", None)
        if init_req is not None and getattr(init_req, "api_id", None):
            return int(init_req.api_id)
        raise RuntimeError("Could not determine Telegram api_id for DCConnectionPool")

    async def acquire(self, dc_id: int) -> PooledSender:
        """Borrow an initialized MTProtoSender for `dc_id`, creating one if needed."""
        if self._closed:
            raise RuntimeError("DCConnectionPool is closed")

        async with self._pool_lock:
            bucket = self._get_bucket(dc_id)
            while bucket.idle:
                candidate = bucket.idle.pop()
                if (
                    not candidate.broken
                    and candidate.initialized
                    and candidate.sender.is_connected()
                ):
                    return candidate
                await self._dispose_sender(bucket, candidate)

        return await self._create_sender(dc_id)

    async def release(self, pooled: PooledSender) -> None:
        """Return a healthy sender to its DC bucket, or dispose of it if broken/disconnected."""
        async with self._pool_lock:
            bucket = self._get_bucket(pooled.dc_id)
            if (
                self._closed
                or pooled.broken
                or not pooled.initialized
                or not pooled.sender.is_connected()
            ):
                await self._dispose_sender(bucket, pooled)
                return
            bucket.idle.append(pooled)

    async def _create_sender(self, dc_id: int) -> PooledSender:
        """Connect a new MTProtoSender to `dc_id` and perform the InvokeWithLayer handshake."""
        bucket = self._get_bucket(dc_id)
        primary_dc = int(self._client.session.dc_id)
        dc_option = await self._client._get_dc(dc_id)
        api_id = self._resolve_api_id()

        is_cross_dc = dc_id != primary_dc
        auth_key = None if is_cross_dc else self._client.session.auth_key
        loggers = getattr(self._client, "_log", None)

        sender = self._sender_factory(auth_key, loggers=loggers)

        try:
            connection = self._connection_factory(
                dc_option.ip_address,
                dc_option.port,
                dc_id,
                loggers=loggers,
                proxy=self._proxy,
            )
            await asyncio.wait_for(
                sender.connect(connection),
                timeout=CONNECT_TIMEOUT_SECONDS,
            )

            if is_cross_dc:
                # Guard ExportAuthorization per DC so concurrent workers never race
                async with bucket.export_lock:
                    exported = await asyncio.wait_for(
                        self._client(ExportAuthorizationRequest(dc_id=dc_id)),
                        timeout=REQUEST_TIMEOUT_SECONDS,
                    )
                    init_layer_req = build_init_layer_request(
                        api_id=api_id,
                        inner_query=ImportAuthorizationRequest(
                            id=exported.id,
                            bytes=exported.bytes,
                        ),
                    )
                    try:
                        await asyncio.wait_for(
                            sender.send(init_layer_req),
                            timeout=REQUEST_TIMEOUT_SECONDS,
                        )
                    except AuthBytesInvalidError:
                        # Retry once with freshly exported authorization bytes
                        exported = await asyncio.wait_for(
                            self._client(ExportAuthorizationRequest(dc_id=dc_id)),
                            timeout=REQUEST_TIMEOUT_SECONDS,
                        )
                        retry_req = build_init_layer_request(
                            api_id=api_id,
                            inner_query=ImportAuthorizationRequest(
                                id=exported.id,
                                bytes=exported.bytes,
                            ),
                        )
                        await asyncio.wait_for(
                            sender.send(retry_req),
                            timeout=REQUEST_TIMEOUT_SECONDS,
                        )
            else:
                # Same-DC secondary worker: do NOT call ExportAuthorizationRequest.
                # Still send InvokeWithLayerRequest(InitConnectionRequest(GetConfigRequest))
                # as the very first request on this newly opened connection.
                init_layer_req = build_init_layer_request(
                    api_id=api_id,
                    inner_query=GetConfigRequest(),
                )
                await asyncio.wait_for(
                    sender.send(init_layer_req),
                    timeout=REQUEST_TIMEOUT_SECONDS,
                )
        except Exception:
            try:
                await sender.disconnect()
            except Exception:
                pass
            raise

        pooled = PooledSender(dc_id=dc_id, sender=sender, initialized=True, broken=False)
        async with self._pool_lock:
            bucket.all_senders.append(pooled)
        return pooled

    async def _dispose_sender(self, bucket: _DCBucket, pooled: PooledSender) -> None:
        pooled.broken = True
        pooled.initialized = False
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
                    pooled.initialized = False
                    try:
                        await pooled.sender.disconnect()
                    except Exception:
                        pass
            self._buckets.clear()
