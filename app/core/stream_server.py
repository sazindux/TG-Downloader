"""Pure-stdlib loopback HTTP Range streaming server & MP4 moov box scanner for Play-While-Downloading."""

from __future__ import annotations

import asyncio
import html
import logging
import mimetypes
import secrets
import struct
from pathlib import Path
from typing import Any, Optional, Protocol
from urllib.parse import quote, unquote

from app.constants import (
    CHUNK_SIZE,
    STREAM_CHUNK_WAIT_TIMEOUT,
    STREAM_SUBCHUNK_SIZE,
)
from app.models import DownloadStatus, DownloadTask

logger = logging.getLogger(__name__)

_EXPLICIT_MIME_MAP = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
    ".avi": "video/x-msvideo",
    ".ts": "video/mp2t",
    ".m2ts": "video/mp2t",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".flac": "audio/flac",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".wav": "audio/wav",
    ".aac": "audio/aac",
}

_MP4_EXTS = frozenset({".mp4", ".m4v", ".mov"})


class RangeNotSatisfiableError(ValueError):
    """Raised when an HTTP Range header cannot be satisfied for the target file size."""


class StreamProvider(Protocol):
    """Interface implemented by DownloadManager for LocalStreamServer."""

    def get_stream_task(self, download_id: int) -> Optional[DownloadTask]: ...

    def get_completed_chunks_snapshot(self, download_id: int) -> set[int]: ...

    def get_chunk_condition(self, download_id: int) -> asyncio.Condition: ...

    def prioritize_byte_range(
        self, download_id: int, start_byte: int, end_byte: int
    ) -> None: ...


def guess_stream_mime(file_name: str) -> str:
    """Return an accurate media MIME type for HTTP Content-Type."""
    ext = Path(file_name or "").suffix.lower()
    if ext in _EXPLICIT_MIME_MAP:
        return _EXPLICIT_MIME_MAP[ext]
    guessed, _ = mimetypes.guess_type(file_name)
    return guessed or "application/octet-stream"


def scan_mp4_moov_location(head_bytes: bytes, file_name: str = "") -> str:
    """Scan top-level MP4/QuickTime boxes in `head_bytes` to detect `moov` placement.

    Handles standard 32-bit sizes, 64-bit `largesize` (`size == 1`), and
    box-to-EOF (`size == 0`).

    Returns:
    - `"front"`: `moov` box header was found within `head_bytes` (fast-start MP4).
    - `"tail_needed"`: Valid MP4 (`ftyp` seen) where `mdat` precedes `moov` or `moov`
      is not present in `head_bytes` -> tail chunks should be prioritized.
    - `"not_mp4"`: File is not an MP4/MOV container.
    """
    if file_name and Path(file_name).suffix.lower() not in _MP4_EXTS:
        return "not_mp4"
    if len(head_bytes) < 8:
        return "not_mp4"

    offset = 0
    total = len(head_bytes)
    saw_ftyp = False
    saw_mdat = False

    while offset + 8 <= total:
        size32, box_type = struct.unpack(">I4s", head_bytes[offset : offset + 8])
        header_len = 8

        if size32 == 1:
            if offset + 16 > total:
                break
            box_size = struct.unpack(">Q", head_bytes[offset + 8 : offset + 16])[0]
            header_len = 16
        elif size32 == 0:
            box_size = total - offset
        else:
            box_size = size32

        if box_size < header_len:
            break

        if box_type == b"ftyp":
            saw_ftyp = True
        elif box_type == b"moov":
            return "front"
        elif box_type == b"mdat":
            saw_mdat = True
            if saw_ftyp:
                # mdat appeared before moov; moov is almost certainly at the tail
                return "tail_needed"

        next_offset = offset + box_size
        if next_offset <= offset:
            break
        offset = next_offset
        if offset >= total:
            break

    if saw_ftyp or saw_mdat:
        return "tail_needed"
    return "not_mp4"


def parse_http_range(range_header: str, total_size: int) -> tuple[int, int]:
    """Parse an HTTP `Range` header into an inclusive `(start, end)` byte range.

    Supports:
    - `bytes=X-` (open-ended)
    - `bytes=X-Y` (bounded)
    - `bytes=-N` (suffix)
    Raises `RangeNotSatisfiableError` on malformed or out-of-bounds ranges.
    """
    if total_size <= 0:
        raise RangeNotSatisfiableError("Empty resource")

    header = (range_header or "").strip()
    if not header.lower().startswith("bytes="):
        raise RangeNotSatisfiableError("Unsupported range unit")

    spec = header[6:].split(",")[0].strip()
    if "-" not in spec:
        raise RangeNotSatisfiableError("Malformed byte range")

    start_str, end_str = spec.split("-", 1)
    start_str = start_str.strip()
    end_str = end_str.strip()

    if not start_str and not end_str:
        raise RangeNotSatisfiableError("Empty byte range")

    if not start_str:
        # Suffix range: bytes=-N
        if not end_str.isdigit():
            raise RangeNotSatisfiableError("Invalid suffix range")
        suffix_len = int(end_str)
        if suffix_len <= 0:
            raise RangeNotSatisfiableError("Zero suffix range")
        start = max(0, total_size - suffix_len)
        end = total_size - 1
        return start, end

    if not start_str.isdigit():
        raise RangeNotSatisfiableError("Invalid range start")
    start = int(start_str)
    if start >= total_size:
        raise RangeNotSatisfiableError("Range start past EOF")

    if not end_str:
        end = total_size - 1
    else:
        if not end_str.isdigit():
            raise RangeNotSatisfiableError("Invalid range end")
        end = min(int(end_str), total_size - 1)

    if end < start:
        raise RangeNotSatisfiableError("Range end precedes start")
    return start, end


def _build_watch_html(file_name: str, stream_url: str, mime_type: str) -> bytes:
    safe_name = html.escape(file_name)
    safe_url = html.escape(stream_url, quote=True)
    safe_mime = html.escape(mime_type, quote=True)
    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{safe_name} - TGDrop</title>
<style>
  body {{
    margin: 0;
    background: #0E1621;
    color: #F5F7FA;
    font-family: "Segoe UI", Inter, "Noto Sans", "Iskoola Pota", sans-serif;
    display: flex;
    flex-direction: column;
    min-height: 100vh;
  }}
  header {{
    padding: 14px 20px;
    background: #17212B;
    border-bottom: 1px solid #2B3948;
    font-size: 14px;
    font-weight: 600;
    word-break: break-word;
  }}
  main {{
    flex: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    padding: 20px;
    gap: 14px;
  }}
  video {{
    width: 100%;
    max-width: 1120px;
    max-height: 78vh;
    background: #000;
    border-radius: 10px;
    border: 1px solid #2B3948;
  }}
  .note {{
    color: #8FA1B3;
    font-size: 12px;
    max-width: 720px;
    text-align: center;
  }}
</style>
</head>
<body>
  <header>{safe_name}</header>
  <main>
    <video controls autoplay preload="auto">
      <source src="{safe_url}" type="{safe_mime}">
      Your browser cannot play this video codec natively.
    </video>
    <div class="note">
      Streaming locally from TGDrop (127.0.0.1). If audio or video does not play in your browser
      (for example MKV or HEVC/H.265), install VLC or mpv for direct playback.
    </div>
  </main>
</body>
</html>
"""
    return doc.encode("utf-8")


class LocalStreamServer:
    """Loopback-only (`127.0.0.1`) HTTP Range server for streaming active downloads."""

    def __init__(self, provider: StreamProvider) -> None:
        self._provider = provider
        self._token = secrets.token_urlsafe(16)
        self._server: Optional[asyncio.AbstractServer] = None
        self._port: int = 0
        self._client_tasks: set[asyncio.Task[None]] = set()

    @property
    def token(self) -> str:
        return self._token

    @property
    def port(self) -> int:
        return self._port

    @property
    def is_running(self) -> bool:
        return self._server is not None and self._port > 0

    async def start(self) -> int:
        """Bind strictly to 127.0.0.1 on an ephemeral port and start serving."""
        if self._server is not None:
            return self._port
        self._server = await asyncio.start_server(
            self._accept_client,
            host="127.0.0.1",
            port=0,
        )
        sockets = self._server.sockets or []
        if not sockets:
            raise RuntimeError("LocalStreamServer failed to bind a loopback socket")
        self._port = int(sockets[0].getsockname()[1])
        logger.info("LocalStreamServer listening on 127.0.0.1:%d", self._port)
        return self._port

    async def stop(self) -> None:
        """Close the loopback server and cancel all active client connections."""
        for task in list(self._client_tasks):
            if not task.done():
                task.cancel()
        if self._client_tasks:
            await asyncio.gather(*self._client_tasks, return_exceptions=True)
            self._client_tasks.clear()

        if self._server is not None:
            self._server.close()
            try:
                await self._server.wait_closed()
            except Exception:
                pass
            self._server = None
        self._port = 0

    def stream_url(self, download_id: int, file_name: str) -> str:
        safe = quote(file_name or f"media_{download_id}.bin")
        return f"http://127.0.0.1:{self._port}/stream/{self._token}/{download_id}/{safe}"

    def watch_url(self, download_id: int) -> str:
        return f"http://127.0.0.1:{self._port}/watch/{self._token}/{download_id}"

    def _accept_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        task = asyncio.create_task(self._handle_client(reader, writer))
        self._client_tasks.add(task)
        task.add_done_callback(self._client_tasks.discard)

    async def _send_simple_response(
        self,
        writer: asyncio.StreamWriter,
        status_line: str,
        body: bytes = b"",
        content_type: str = "text/plain; charset=utf-8",
        extra_headers: Optional[list[str]] = None,
    ) -> None:
        headers = [
            f"HTTP/1.1 {status_line}",
            f"Content-Type: {content_type}",
            f"Content-Length: {len(body)}",
            "Connection: close",
        ]
        if extra_headers:
            headers.extend(extra_headers)
        raw = ("\r\n".join(headers) + "\r\n\r\n").encode("ascii") + body
        writer.write(raw)
        await writer.drain()

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            raw_head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=10.0)
        except Exception:
            writer.close()
            return

        try:
            lines = raw_head.decode("iso-8859-1", errors="replace").split("\r\n")
            if not lines:
                await self._send_simple_response(writer, "400 Bad Request", b"Bad Request")
                return

            parts = lines[0].split()
            if len(parts) < 2:
                await self._send_simple_response(writer, "400 Bad Request", b"Bad Request")
                return

            method = parts[0].upper()
            raw_path = parts[1].split("?", 1)[0]
            if method not in ("GET", "HEAD"):
                await self._send_simple_response(
                    writer, "405 Method Not Allowed", b"Method Not Allowed"
                )
                return

            headers: dict[str, str] = {}
            for line in lines[1:]:
                if ":" in line:
                    k, v = line.split(":", 1)
                    headers[k.strip().lower()] = v.strip()

            segments = [unquote(seg) for seg in raw_path.split("/") if seg]
            if len(segments) < 3 or segments[0] not in ("stream", "watch"):
                await self._send_simple_response(writer, "404 Not Found", b"Not Found")
                return

            route, token, id_str = segments[0], segments[1], segments[2]
            if not secrets.compare_digest(token, self._token):
                await self._send_simple_response(writer, "403 Forbidden", b"Forbidden")
                return

            if not id_str.isdigit():
                await self._send_simple_response(writer, "400 Bad Request", b"Invalid ID")
                return

            download_id = int(id_str)
            task = self._provider.get_stream_task(download_id)
            if task is None:
                await self._send_simple_response(writer, "404 Not Found", b"Download not found")
                return

            if route == "watch":
                mime = guess_stream_mime(task.file_name)
                html_body = _build_watch_html(
                    task.file_name, self.stream_url(download_id, task.file_name), mime
                )
                await self._send_simple_response(
                    writer,
                    "200 OK",
                    b"" if method == "HEAD" else html_body,
                    content_type="text/html; charset=utf-8",
                )
                return

            await self._serve_stream(writer, method, headers, download_id, task)
        except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError):
            pass
        except Exception as exc:
            logger.debug("LocalStreamServer client error: %s", exc)
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    async def _serve_stream(
        self,
        writer: asyncio.StreamWriter,
        method: str,
        headers: dict[str, str],
        download_id: int,
        task: DownloadTask,
    ) -> None:
        total_size = int(task.total_size)
        if total_size <= 0:
            # Fall back to on-disk size if already finalized
            if task.final_path and Path(task.final_path).exists():
                total_size = Path(task.final_path).stat().st_size
            elif task.temp_path and Path(task.temp_path).exists():
                total_size = Path(task.temp_path).stat().st_size

        if total_size <= 0:
            await self._send_simple_response(
                writer, "503 Service Unavailable", b"File size not yet available"
            )
            return

        range_header = headers.get("range")
        if range_header:
            try:
                start, end = parse_http_range(range_header, total_size)
            except RangeNotSatisfiableError:
                await self._send_simple_response(
                    writer,
                    "416 Range Not Satisfiable",
                    b"Range Not Satisfiable",
                    extra_headers=[f"Content-Range: bytes */{total_size}"],
                )
                return
            is_partial = True
        else:
            start, end = 0, total_size - 1
            is_partial = False

        content_length = end - start + 1
        mime_type = guess_stream_mime(task.file_name)

        resp_headers = [
            "HTTP/1.1 206 Partial Content" if is_partial else "HTTP/1.1 200 OK",
            f"Content-Type: {mime_type}",
            "Accept-Ranges: bytes",
            f"Content-Length: {content_length}",
            "Cache-Control: no-store",
            "Connection: close",
        ]
        if is_partial:
            resp_headers.append(f"Content-Range: bytes {start}-{end}/{total_size}")

        writer.write(("\r\n".join(resp_headers) + "\r\n\r\n").encode("ascii"))
        await writer.drain()

        if method == "HEAD":
            return

        # Prioritize the requested byte range immediately
        self._provider.prioritize_byte_range(download_id, start, end)

        chunk_size = task.chunk_size or CHUNK_SIZE
        pos = start
        cond = self._provider.get_chunk_condition(download_id)

        while pos <= end:
            current_task = self._provider.get_stream_task(download_id)
            if current_task is None:
                return

            chunk_idx = pos // chunk_size
            ready, read_path = self._resolve_readable_file(current_task, download_id, chunk_idx)

            if not ready:
                if current_task.status in (
                    DownloadStatus.FAILED,
                    DownloadStatus.CANCELLED,
                ):
                    return
                # Ask downloader to prioritize this chunk + read-ahead
                self._provider.prioritize_byte_range(download_id, pos, min(end, pos + chunk_size * 2))
                try:
                    async with cond:
                        await asyncio.wait_for(cond.wait(), timeout=STREAM_CHUNK_WAIT_TIMEOUT)
                except asyncio.TimeoutError:
                    return
                continue

            if read_path is None:
                return

            # Compute how many contiguous bytes we can read within this chunk
            chunk_end_byte = min(end, (chunk_idx + 1) * chunk_size - 1)
            to_read = min(STREAM_SUBCHUNK_SIZE, chunk_end_byte - pos + 1)

            data = await asyncio.to_thread(self._read_file_slice, read_path, pos, to_read)
            if not data:
                # Possible atomic rename mid-read: loop and re-resolve path once
                current_task = self._provider.get_stream_task(download_id)
                if current_task and current_task.final_path and Path(current_task.final_path).exists():
                    data = await asyncio.to_thread(
                        self._read_file_slice, Path(current_task.final_path), pos, to_read
                    )
                if not data:
                    return

            writer.write(data)
            await writer.drain()
            pos += len(data)

    def _resolve_readable_file(
        self, task: DownloadTask, download_id: int, chunk_idx: int
    ) -> tuple[bool, Optional[Path]]:
        """Check whether `chunk_idx` is readable and return the active file path."""
        if task.status == DownloadStatus.COMPLETED and task.final_path:
            final_p = Path(task.final_path)
            if final_p.exists():
                return True, final_p

        part_p = Path(task.temp_path) if task.temp_path else None
        if part_p is not None and part_p.exists():
            completed = self._provider.get_completed_chunks_snapshot(download_id)
            if chunk_idx in completed:
                return True, part_p
            # Single-stream sequential fallback writes bytes sequentially without chunk rows
            chunk_size = task.chunk_size or CHUNK_SIZE
            needed_end = min(task.total_size, (chunk_idx + 1) * chunk_size)
            if task.completed_chunks == 0 and task.downloaded_bytes >= needed_end:
                return True, part_p

        # Re-check final_path in case atomic rename just occurred
        if task.final_path:
            final_p = Path(task.final_path)
            if final_p.exists():
                return True, final_p

        return False, None

    @staticmethod
    def _read_file_slice(path: Path, offset: int, length: int) -> bytes:
        try:
            with open(path, "rb") as fp:
                fp.seek(offset)
                return fp.read(length)
        except OSError:
            return b""
