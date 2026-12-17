"""Unit tests for MP4 moov box scanner, priority chunk scheduling, and loopback HTTP Range server."""

from __future__ import annotations

import asyncio
import struct
from pathlib import Path
from typing import Optional

import pytest

from app.core.stream_server import (
    LocalStreamServer,
    RangeNotSatisfiableError,
    parse_http_range,
    scan_mp4_moov_location,
)
from app.models import DownloadStatus, DownloadTask


def _box(box_type: bytes, payload: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(payload), box_type) + payload


def _box64(box_type: bytes, declared_size: int, payload: bytes) -> bytes:
    return struct.pack(">I4sQ", 1, box_type, declared_size) + payload


def test_mp4_scanner_front_moov() -> None:
    data = _box(b"ftyp", b"isom\x00\x00\x02\x00") + _box(b"moov", b"\x00" * 32) + _box(b"mdat", b"\x11" * 64)
    assert scan_mp4_moov_location(data, "movie.mp4") == "front"


def test_mp4_scanner_tail_moov_standard_and_64bit_largesize() -> None:
    # Standard 32-bit mdat before moov
    data_32 = _box(b"ftyp", b"mp42\x00\x00\x00\x00") + _box(b"mdat", b"\x22" * 128)
    assert scan_mp4_moov_location(data_32, "lecture.mp4") == "tail_needed"

    # 64-bit largesize mdat (> 4GB declared) before moov
    data_64 = _box(b"ftyp", b"isom\x00\x00\x02\x00") + _box64(b"mdat", 5_000_000_000, b"\x33" * 32)
    assert scan_mp4_moov_location(data_64, "huge_4k.mp4") == "tail_needed"

    # Non-MP4 file
    assert scan_mp4_moov_location(b"\x1a\x45\xdf\xa3" + b"\x00" * 32, "clip.mkv") == "not_mp4"


def test_parse_http_range_variants_and_416() -> None:
    assert parse_http_range("bytes=0-99", 1000) == (0, 99)
    assert parse_http_range("bytes=500-", 1000) == (500, 999)
    assert parse_http_range("bytes=-100", 1000) == (900, 999)
    assert parse_http_range("bytes=0-5000", 1000) == (0, 999)

    with pytest.raises(RangeNotSatisfiableError):
        parse_http_range("bytes=1000-1100", 1000)
    with pytest.raises(RangeNotSatisfiableError):
        parse_http_range("bytes=500-400", 1000)
    with pytest.raises(RangeNotSatisfiableError):
        parse_http_range("items=0-10", 1000)


class _StubStreamProvider:
    def __init__(self, task: DownloadTask, completed: set[int]) -> None:
        self.task = task
        self.completed = set(completed)
        self.cond = asyncio.Condition()
        self.prioritized_ranges: list[tuple[int, int]] = []

    def get_stream_task(self, download_id: int) -> Optional[DownloadTask]:
        return self.task if download_id == self.task.id else None

    def get_completed_chunks_snapshot(self, download_id: int) -> set[int]:
        return set(self.completed)

    def get_chunk_condition(self, download_id: int) -> asyncio.Condition:
        return self.cond

    def prioritize_byte_range(self, download_id: int, start_byte: int, end_byte: int) -> None:
        self.prioritized_ranges.append((start_byte, end_byte))

    async def complete_chunk(self, chunk_idx: int) -> None:
        self.completed.add(chunk_idx)
        async with self.cond:
            self.cond.notify_all()


async def _raw_http_request(port: int, request_bytes: bytes) -> tuple[str, dict[str, str], bytes]:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(request_bytes)
    await writer.drain()
    raw = await reader.read()
    writer.close()
    await writer.wait_closed()
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.decode("iso-8859-1").split("\r\n")
    status_line = lines[0]
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    return status_line, headers, body


def test_loopback_stream_server_range_head_416_403_and_chunk_wakeup(tmp_path: Path) -> None:
    async def _run() -> None:
        # 2 chunks of 1024 bytes each (total 2048 bytes)
        chunk_size = 1024
        part_file = tmp_path / "video.part"
        payload = (b"A" * chunk_size) + (b"B" * chunk_size)
        part_file.write_bytes(payload)

        task = DownloadTask(
            id=7,
            chat_id=-1001,
            chat_title="Test",
            msg_id=1,
            source_url="https://t.me/c/1/1",
            media_type="video",
            file_name="sample.mp4",
            save_dir=str(tmp_path),
            temp_path=str(part_file),
            final_path="",
            total_size=len(payload),
            downloaded_bytes=chunk_size,
            chunk_size=chunk_size,
            total_chunks=2,
            completed_chunks=1,
            connections=4,
            status=DownloadStatus.DOWNLOADING,
        )
        # Only chunk 0 is completed initially; chunk 1 will complete asynchronously
        provider = _StubStreamProvider(task, completed={0})
        server = LocalStreamServer(provider)
        port = await server.start()
        try:
            tok = server.token

            # 1. Invalid token -> 403 Forbidden
            status, _, _ = await _raw_http_request(
                port,
                b"GET /stream/wrongtoken/7/sample.mp4 HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n",
            )
            assert "403" in status

            # 2. HEAD request -> 200 OK, Accept-Ranges: bytes, empty body
            status, headers, body = await _raw_http_request(
                port,
                f"HEAD /stream/{tok}/7/sample.mp4 HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n".encode(),
            )
            assert "200" in status
            assert headers.get("accept-ranges") == "bytes"
            assert headers.get("content-length") == "2048"
            assert headers.get("content-type") == "video/mp4"
            assert body == b""

            # 3. Bounded 206 Partial Content inside chunk 0
            status, headers, body = await _raw_http_request(
                port,
                f"GET /stream/{tok}/7/sample.mp4 HTTP/1.1\r\nHost: 127.0.0.1\r\nRange: bytes=0-15\r\n\r\n".encode(),
            )
            assert "206" in status
            assert headers.get("content-range") == "bytes 0-15/2048"
            assert body == b"A" * 16

            # 4. Out-of-bounds Range -> 416
            status, headers, _ = await _raw_http_request(
                port,
                f"GET /stream/{tok}/7/sample.mp4 HTTP/1.1\r\nHost: 127.0.0.1\r\nRange: bytes=9999-10000\r\n\r\n".encode(),
            )
            assert "416" in status
            assert headers.get("content-range") == "bytes */2048"

            # 5. Open-ended Range spanning chunk 0 -> chunk 1 (waits until chunk 1 wakes up)
            async def wake_chunk_1() -> None:
                await asyncio.sleep(0.08)
                await provider.complete_chunk(1)

            waker = asyncio.create_task(wake_chunk_1())
            status, headers, body = await _raw_http_request(
                port,
                f"GET /stream/{tok}/7/sample.mp4 HTTP/1.1\r\nHost: 127.0.0.1\r\nRange: bytes=1020-\r\n\r\n".encode(),
            )
            await waker
            assert "206" in status
            assert headers.get("content-range") == "bytes 1020-2047/2048"
            assert body == (b"A" * 4) + (b"B" * 1024)

            # 6. Suffix Range (bytes=-8)
            status, headers, body = await _raw_http_request(
                port,
                f"GET /stream/{tok}/7/sample.mp4 HTTP/1.1\r\nHost: 127.0.0.1\r\nRange: bytes=-8\r\n\r\n".encode(),
            )
            assert "206" in status
            assert headers.get("content-range") == "bytes 2040-2047/2048"
            assert body == b"B" * 8
        finally:
            await server.stop()

    asyncio.run(_run())


def test_priority_chunk_scheduler_ordering_and_deduplication() -> None:
    import sys
    import types

    # Provide lightweight stubs only if real Telethon is not installed (handles
    # partial stubs left in sys.modules by earlier offline tests).
    injected_mods: list[str] = []
    injected_attrs: list[tuple[types.ModuleType, str]] = []
    real_telethon = False
    try:
        import telethon as _tg

        real_telethon = getattr(_tg, "__file__", None) is not None
    except ImportError:
        real_telethon = False

    if not real_telethon:
        class _DummyErr(Exception):
            pass

        err_names = (
            "ApiIdInvalidError",
            "ApiIdPublishedFloodError",
            "AuthBytesInvalidError",
            "AuthKeyDuplicatedError",
            "AuthKeyUnregisteredError",
            "ChannelInvalidError",
            "ChannelPrivateError",
            "ChatIdInvalidError",
            "FileMigrateError",
            "FileReferenceExpiredError",
            "FloodWaitError",
            "MsgIdInvalidError",
            "PasswordHashInvalidError",
            "PeerIdInvalidError",
            "PhoneCodeExpiredError",
            "PhoneCodeInvalidError",
            "PhoneNumberBannedError",
            "PhoneNumberFloodError",
            "PhoneNumberInvalidError",
            "RPCError",
            "SessionExpiredError",
            "SessionPasswordNeededError",
            "SessionRevokedError",
            "UserDeactivatedBanError",
            "UserDeactivatedError",
            "UsernameInvalidError",
            "UsernameNotOccupiedError",
        )
        needed = {
            "telethon": {"TelegramClient": object, "utils": types.ModuleType("telethon.utils")},
            "telethon.errors": {name: _DummyErr for name in err_names},
            "telethon.network": {"ConnectionTcpAbridged": object, "MTProtoSender": object},
            "telethon.tl": {},
            "telethon.tl.alltlobjects": {"LAYER": 200},
            "telethon.tl.functions": {
                "InitConnectionRequest": object,
                "InvokeWithLayerRequest": object,
            },
            "telethon.tl.functions.auth": {
                "ExportAuthorizationRequest": object,
                "ImportAuthorizationRequest": object,
            },
            "telethon.tl.functions.help": {"GetConfigRequest": object},
            "telethon.tl.functions.upload": {"GetFileRequest": object},
            "telethon.tl.types": {
                "DocumentAttributeAnimated": object,
                "DocumentAttributeAudio": object,
                "DocumentAttributeFilename": object,
                "DocumentAttributeSticker": object,
                "DocumentAttributeVideo": object,
                "InputDocumentFileLocation": object,
                "InputPhotoFileLocation": object,
                "MessageMediaDocument": object,
                "MessageMediaPhoto": object,
                "PhotoSize": object,
                "PhotoSizeProgressive": object,
            },
        }
        for mod_name in needed:
            if mod_name not in sys.modules:
                sys.modules[mod_name] = types.ModuleType(mod_name)
                injected_mods.append(mod_name)
        for mod_name, attrs in needed.items():
            mod = sys.modules[mod_name]
            for attr, val in attrs.items():
                if not hasattr(mod, attr):
                    setattr(mod, attr, val)
                    injected_attrs.append((mod, attr))

    try:
        from app.core.downloader import (
            PRIORITY_DEMAND,
            PRIORITY_NORMAL,
            PRIORITY_TAIL_MOOV,
            PriorityChunkScheduler,
        )

        sched = PriorityChunkScheduler(total_chunks=20)
        sched.seed_missing(list(range(20)), priority=PRIORITY_NORMAL)

        # Promote head chunks (0..2) to demand priority 0, and tail chunks (18..19) to moov priority 1
        sched.promote_range(0, 2, priority=PRIORITY_DEMAND)
        sched.promote_range(18, 19, priority=PRIORITY_TAIL_MOOV)
        # Demand seek at chunk 10..11 should jump ahead of tail and normal chunks
        sched.promote_range(10, 11, priority=PRIORITY_DEMAND)

        popped: list[int] = []
        while True:
            idx = sched.pop_nowait()
            if idx is None:
                break
            popped.append(idx)
            sched.mark_done(idx)

        # Verify exact priority order and zero duplicate downloads
        assert popped[:5] == [0, 1, 2, 10, 11]
        assert popped[5:7] == [18, 19]
        assert popped[7:] == [3, 4, 5, 6, 7, 8, 9, 12, 13, 14, 15, 16, 17]
        assert len(popped) == 20
        assert len(set(popped)) == 20
    finally:
        for mod, attr in injected_attrs:
            delattr(mod, attr)
        for mod_name in injected_mods:
            sys.modules.pop(mod_name, None)
