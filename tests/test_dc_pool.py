"""Unit tests for DCConnectionPool InvokeWithLayerRequest handshake (cross-DC & primary-DC)."""

from __future__ import annotations

import asyncio
import sys
import types
from dataclasses import dataclass

# Provide lightweight stub Telethon TL classes when telethon is not installed in offline CI/sandbox
try:
    from telethon.tl.alltlobjects import LAYER
    from telethon.tl.functions import InitConnectionRequest, InvokeWithLayerRequest
    from telethon.tl.functions.auth import (
        ExportAuthorizationRequest,
        ImportAuthorizationRequest,
    )
    from telethon.tl.functions.help import GetConfigRequest
    from telethon.errors import AuthBytesInvalidError
except ImportError:
    LAYER = 229

    class AuthBytesInvalidError(Exception):
        pass

    @dataclass
    class InvokeWithLayerRequest:
        layer: int
        query: object

    @dataclass
    class InitConnectionRequest:
        api_id: int
        device_model: str
        system_version: str
        app_version: str
        system_lang_code: str
        lang_pack: str
        lang_code: str
        query: object

    @dataclass
    class ExportAuthorizationRequest:
        dc_id: int

    @dataclass
    class ImportAuthorizationRequest:
        id: int
        bytes: bytes

    @dataclass
    class GetConfigRequest:
        pass

    class _DummyConn:
        def __init__(self, *args, **kwargs):
            self.args = args
            self.kwargs = kwargs

    class _DummySender:
        def __init__(self, *args, **kwargs):
            pass

    # Install stub modules so app.core.dc_pool imports cleanly even without telethon installed
    telethon_mod = types.ModuleType("telethon")
    errors_mod = types.ModuleType("telethon.errors")
    errors_mod.AuthBytesInvalidError = AuthBytesInvalidError
    network_mod = types.ModuleType("telethon.network")
    network_mod.ConnectionTcpAbridged = _DummyConn
    network_mod.MTProtoSender = _DummySender
    tl_mod = types.ModuleType("telethon.tl")
    alltl_mod = types.ModuleType("telethon.tl.alltlobjects")
    alltl_mod.LAYER = LAYER
    funcs_mod = types.ModuleType("telethon.tl.functions")
    funcs_mod.InitConnectionRequest = InitConnectionRequest
    funcs_mod.InvokeWithLayerRequest = InvokeWithLayerRequest
    auth_mod = types.ModuleType("telethon.tl.functions.auth")
    auth_mod.ExportAuthorizationRequest = ExportAuthorizationRequest
    auth_mod.ImportAuthorizationRequest = ImportAuthorizationRequest
    help_mod = types.ModuleType("telethon.tl.functions.help")
    help_mod.GetConfigRequest = GetConfigRequest

    for name, mod in (
        ("telethon", telethon_mod),
        ("telethon.errors", errors_mod),
        ("telethon.network", network_mod),
        ("telethon.tl", tl_mod),
        ("telethon.tl.alltlobjects", alltl_mod),
        ("telethon.tl.functions", funcs_mod),
        ("telethon.tl.functions.auth", auth_mod),
        ("telethon.tl.functions.help", help_mod),
    ):
        sys.modules.setdefault(name, mod)

from app.core.dc_pool import DCConnectionPool  # noqa: E402


class _FakeDCOption:
    def __init__(self, ip: str, port: int = 443) -> None:
        self.ip_address = ip
        self.port = port


class _FakeExportedAuth:
    def __init__(self, auth_id: int, raw: bytes) -> None:
        self.id = auth_id
        self.bytes = raw


class _FakeSender:
    def __init__(self, auth_key, loggers=None) -> None:
        self.auth_key = auth_key
        self.connected = False
        self.sent_requests: list[object] = []
        self.fail_first_import = False

    def is_connected(self) -> bool:
        return self.connected

    async def connect(self, connection) -> None:
        self.connection = connection
        self.connected = True

    async def send(self, req) -> object:
        self.sent_requests.append(req)
        if self.fail_first_import:
            self.fail_first_import = False
            raise AuthBytesInvalidError("stale auth bytes")
        return True

    async def disconnect(self) -> None:
        self.connected = False


class _FakeClient:
    def __init__(self, primary_dc: int = 2, api_id: int = 123456) -> None:
        self.api_id = api_id
        self._log = None
        self.session = types.SimpleNamespace(dc_id=primary_dc, auth_key=b"PRIMARY_KEY")
        self.export_calls: list[int] = []

    async def _get_dc(self, dc_id: int) -> _FakeDCOption:
        return _FakeDCOption(f"149.154.167.{dc_id}", 443)

    async def __call__(self, req):
        if isinstance(req, ExportAuthorizationRequest):
            self.export_calls.append(req.dc_id)
            return _FakeExportedAuth(auth_id=999, raw=f"AUTH_{req.dc_id}_{len(self.export_calls)}".encode())
        raise AssertionError(f"Unexpected client call: {req!r}")


def test_cross_dc_first_request_is_invoke_with_layer_wrapping_import_auth() -> None:
    async def _run() -> None:
        created: list[_FakeSender] = []

        def make_sender(auth_key, loggers=None):
            s = _FakeSender(auth_key, loggers=loggers)
            created.append(s)
            return s

        client = _FakeClient(primary_dc=2, api_id=204000)
        pool = DCConnectionPool(
            client,
            proxy=None,
            sender_factory=make_sender,
            connection_factory=lambda *a, **kw: ("conn", a, kw),
        )

        pooled = await pool.acquire(4)
        assert pooled.initialized is True
        assert client.export_calls == [4]
        assert len(created) == 1
        assert created[0].auth_key is None  # Cross-DC starts without primary auth_key

        first_req = created[0].sent_requests[0]
        assert isinstance(first_req, InvokeWithLayerRequest)
        assert first_req.layer == LAYER
        assert isinstance(first_req.query, InitConnectionRequest)
        assert first_req.query.api_id == 204000
        assert isinstance(first_req.query.query, ImportAuthorizationRequest)
        assert first_req.query.query.id == 999

        await pool.release(pooled)
        await pool.close_all()

    asyncio.run(_run())


def test_primary_dc_worker_skips_export_and_still_wraps_invoke_with_layer() -> None:
    async def _run() -> None:
        created: list[_FakeSender] = []

        def make_sender(auth_key, loggers=None):
            s = _FakeSender(auth_key, loggers=loggers)
            created.append(s)
            return s

        client = _FakeClient(primary_dc=5, api_id=305000)
        pool = DCConnectionPool(
            client,
            proxy=None,
            sender_factory=make_sender,
            connection_factory=lambda *a, **kw: ("conn", a, kw),
        )

        pooled = await pool.acquire(5)
        assert pooled.initialized is True
        # Same-DC MUST NOT call ExportAuthorizationRequest
        assert client.export_calls == []
        assert len(created) == 1
        assert created[0].auth_key == b"PRIMARY_KEY"

        first_req = created[0].sent_requests[0]
        assert isinstance(first_req, InvokeWithLayerRequest)
        assert first_req.layer == LAYER
        assert isinstance(first_req.query, InitConnectionRequest)
        assert first_req.query.api_id == 305000
        assert isinstance(first_req.query.query, GetConfigRequest)

        await pool.release(pooled)
        await pool.close_all()

    asyncio.run(_run())


def test_cross_dc_retries_once_on_auth_bytes_invalid() -> None:
    async def _run() -> None:
        created: list[_FakeSender] = []

        def make_sender(auth_key, loggers=None):
            s = _FakeSender(auth_key, loggers=loggers)
            s.fail_first_import = True
            created.append(s)
            return s

        client = _FakeClient(primary_dc=2, api_id=405000)
        pool = DCConnectionPool(
            client,
            proxy=None,
            sender_factory=make_sender,
            connection_factory=lambda *a, **kw: ("conn", a, kw),
        )

        pooled = await pool.acquire(1)
        assert pooled.initialized is True
        assert client.export_calls == [1, 1]
        assert len(created[0].sent_requests) == 2
        for req in created[0].sent_requests:
            assert isinstance(req, InvokeWithLayerRequest)
            assert req.layer == LAYER
            assert isinstance(req.query, InitConnectionRequest)
            assert isinstance(req.query.query, ImportAuthorizationRequest)

        await pool.close_all()

    asyncio.run(_run())
