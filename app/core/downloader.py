"""IDM-style multi-connection 512KB chunk downloader with priority streaming & crash-safe resume."""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from telethon.errors import (
    FileMigrateError,
    FileReferenceExpiredError,
    FloodWaitError,
    RPCError,
)
from telethon.tl.functions.upload import GetFileRequest

from app.config import ConfigManager
from app.constants import (
    CHUNK_SIZE,
    CHUNK_TIMEOUT_SECONDS,
    MAX_CHUNK_RETRIES,
    MAX_FLOOD_WAIT_SECONDS,
    PARALLEL_MIN_SIZE,
    PROGRESS_EMIT_INTERVAL,
    SPEED_WINDOW_SECONDS,
    STREAM_HEAD_BYTES,
    STREAM_READAHEAD_CHUNKS,
    STREAM_TAIL_BYTES,
)
from app.core.dc_pool import DCConnectionPool
from app.core.post_fetcher import PostFetcher
from app.core.stream_server import scan_mp4_moov_location
from app.core.tg_client import TGClientManager
from app.db import DownloadStore, compute_total_chunks
from app.models import DownloadStatus, DownloadTask, MediaItem
from app.utils import sanitize_filename, unique_file_path

logger = logging.getLogger(__name__)

TaskCallback = Callable[[DownloadTask], None]

PRIORITY_DEMAND = 0
PRIORITY_TAIL_MOOV = 1
PRIORITY_NORMAL = 10


class _OffsetFileWriter:
    """Cross-platform random-access writer for `.part` files."""

    def __init__(self, path: Path, total_size: int) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        mode = "r+b" if path.exists() else "w+b"
        self._fp = open(path, mode)
        self._fd = self._fp.fileno()
        self._win_lock = threading.Lock()
        self._use_pwrite = hasattr(os, "pwrite") and not sys.platform.startswith("win")
        if total_size > 0:
            current_size = os.fstat(self._fd).st_size
            if current_size < total_size:
                self._fp.truncate(total_size)
                self._fp.flush()

    def write_at(self, offset: int, data: bytes) -> None:
        if self._use_pwrite:
            written = 0
            while written < len(data):
                n = os.pwrite(self._fd, data[written:], offset + written)
                if n <= 0:
                    raise OSError("Short pwrite while saving chunk")
                written += n
        else:
            with self._win_lock:
                self._fp.seek(offset)
                self._fp.write(data)

    def flush_and_sync(self) -> None:
        with self._win_lock:
            self._fp.flush()
            try:
                os.fsync(self._fd)
            except OSError:
                pass

    def close(self) -> None:
        try:
            self.flush_and_sync()
        finally:
            self._fp.close()


class _SpeedTracker:
    """Computes smoothed moving-average throughput over the last ~2 seconds."""

    def __init__(self, window_seconds: float = SPEED_WINDOW_SECONDS) -> None:
        self.window_seconds = window_seconds
        self._samples: deque[tuple[float, int]] = deque()
        self._window_bytes = 0

    def add(self, num_bytes: int, now: Optional[float] = None) -> None:
        ts = time.monotonic() if now is None else now
        self._samples.append((ts, num_bytes))
        self._window_bytes += num_bytes
        self._evict(ts)

    def _evict(self, now: float) -> None:
        cutoff = now - self.window_seconds
        while self._samples and self._samples[0][0] < cutoff:
            _, old_bytes = self._samples.popleft()
            self._window_bytes -= old_bytes

    def speed_bps(self, now: Optional[float] = None) -> float:
        ts = time.monotonic() if now is None else now
        self._evict(ts)
        if not self._samples or self._window_bytes <= 0:
            return 0.0
        span = max(0.35, ts - self._samples[0][0])
        return self._window_bytes / span


@dataclass
class PriorityChunkScheduler:
    """Thread-safe / asyncio-safe priority chunk queue with deduplication.

    Supports dynamically promoting chunks to priority `0` (streaming head or
    demand-driven byte ranges) or `1` (MP4 tail `moov`) without downloading
    any chunk twice.
    """

    total_chunks: int
    completed: set[int] = field(default_factory=set)
    in_flight: set[int] = field(default_factory=set)
    _queue: asyncio.PriorityQueue[tuple[int, int, int]] = field(
        default_factory=asyncio.PriorityQueue
    )
    _seq: int = 0
    _best_priority: dict[int, int] = field(default_factory=dict)

    def seed_missing(self, missing_chunks: list[int], priority: int = PRIORITY_NORMAL) -> None:
        for chunk_idx in missing_chunks:
            if chunk_idx not in self.completed:
                self.push(chunk_idx, priority)

    def push(self, chunk_idx: int, priority: int) -> None:
        if chunk_idx < 0 or chunk_idx >= self.total_chunks:
            return
        if chunk_idx in self.completed or chunk_idx in self.in_flight:
            return
        prev = self._best_priority.get(chunk_idx)
        if prev is not None and prev <= priority:
            return
        self._best_priority[chunk_idx] = priority
        self._seq += 1
        self._queue.put_nowait((priority, chunk_idx, self._seq))

    def promote_range(self, start_chunk: int, end_chunk: int, priority: int = PRIORITY_DEMAND) -> None:
        lo = max(0, start_chunk)
        hi = min(self.total_chunks - 1, end_chunk)
        for idx in range(lo, hi + 1):
            self.push(idx, priority)

    def pop_nowait(self) -> Optional[int]:
        """Pop the highest-priority uncompleted, non-in-flight chunk index, or None."""
        while True:
            try:
                _prio, chunk_idx, _seq = self._queue.get_nowait()
            except asyncio.QueueEmpty:
                return None
            if chunk_idx in self.completed or chunk_idx in self.in_flight:
                continue
            self.in_flight.add(chunk_idx)
            return chunk_idx

    def mark_done(self, chunk_idx: int) -> None:
        self.in_flight.discard(chunk_idx)
        self.completed.add(chunk_idx)
        self._best_priority.pop(chunk_idx, None)

    def requeue(self, chunk_idx: int, priority: int = PRIORITY_NORMAL) -> None:
        self.in_flight.discard(chunk_idx)
        if chunk_idx not in self.completed:
            self._best_priority.pop(chunk_idx, None)
            self.push(chunk_idx, priority)


class DownloadManager:
    """Coordinates parallel Telegram file downloads, priority streaming, pause/resume, and shutdown."""

    def __init__(
        self,
        store: DownloadStore,
        tg_manager: TGClientManager,
        post_fetcher: PostFetcher,
        config_manager: ConfigManager,
        on_task_updated: Optional[TaskCallback] = None,
    ) -> None:
        self.store = store
        self.tg_manager = tg_manager
        self.post_fetcher = post_fetcher
        self.config_manager = config_manager
        self._on_task_updated = on_task_updated

        self._dc_pool: Optional[DCConnectionPool] = None
        self._active_tasks: dict[int, asyncio.Task[None]] = {}
        self._schedulers: dict[int, PriorityChunkScheduler] = {}
        self._streaming_ids: set[int] = set()
        self._moov_scanned: set[int] = set()
        self._chunk_conditions: dict[int, asyncio.Condition] = {}
        self._live_media: dict[int, MediaItem] = {}
        self._thumbs: dict[int, str] = {}
        self._pause_flags: set[int] = set()
        self._cancel_flags: set[int] = set()
        self._shutting_down = False
        self._scheduler_lock = asyncio.Lock()

    def set_callback(self, callback: TaskCallback) -> None:
        self._on_task_updated = callback

    def _emit(self, task: DownloadTask) -> None:
        if task.id in self._thumbs and not task.thumb_path:
            task.thumb_path = self._thumbs[task.id]
        if self._on_task_updated is not None:
            self._on_task_updated(task)

    def list_tasks(self) -> list[DownloadTask]:
        tasks = self.store.list_downloads()
        for task in tasks:
            if task.id in self._thumbs:
                task.thumb_path = self._thumbs[task.id]
        return tasks

    def active_count(self) -> int:
        return sum(
            1
            for t in self.store.list_downloads()
            if t.status in (DownloadStatus.DOWNLOADING, DownloadStatus.QUEUED)
        )

    # --- StreamProvider interface for LocalStreamServer ---

    def get_stream_task(self, download_id: int) -> Optional[DownloadTask]:
        return self.store.get_download(download_id)

    def get_completed_chunks_snapshot(self, download_id: int) -> set[int]:
        sched = self._schedulers.get(download_id)
        if sched is not None:
            return set(sched.completed)
        return self.store.get_completed_chunks(download_id)

    def get_chunk_condition(self, download_id: int) -> asyncio.Condition:
        cond = self._chunk_conditions.get(download_id)
        if cond is None:
            cond = asyncio.Condition()
            self._chunk_conditions[download_id] = cond
        return cond

    async def _notify_stream_waiters(self, download_id: int) -> None:
        cond = self._chunk_conditions.get(download_id)
        if cond is not None:
            async with cond:
                cond.notify_all()

    def activate_streaming_mode(self, download_id: int) -> None:
        """Promote head chunks (and MP4 tail if moov is at end) for immediate playback."""
        self._streaming_ids.add(download_id)
        task = self.store.get_download(download_id)
        sched = self._schedulers.get(download_id)
        if task is None or sched is None:
            return
        chunk_size = task.chunk_size or CHUNK_SIZE
        head_chunks = max(1, (STREAM_HEAD_BYTES + chunk_size - 1) // chunk_size)
        sched.promote_range(0, head_chunks - 1, priority=PRIORITY_DEMAND)
        self._maybe_promote_mp4_tail(task, sched)

    def prioritize_byte_range(
        self, download_id: int, start_byte: int, end_byte: int
    ) -> None:
        """Bump chunks covering [start_byte..end_byte] plus read-ahead to priority 0."""
        self._streaming_ids.add(download_id)
        task = self.store.get_download(download_id)
        sched = self._schedulers.get(download_id)
        if task is None or sched is None:
            return
        chunk_size = task.chunk_size or CHUNK_SIZE
        c_start = max(0, start_byte // chunk_size)
        c_end = max(c_start, end_byte // chunk_size) + STREAM_READAHEAD_CHUNKS
        sched.promote_range(c_start, c_end, priority=PRIORITY_DEMAND)

    def _maybe_promote_mp4_tail(
        self, task: DownloadTask, sched: PriorityChunkScheduler
    ) -> None:
        """If chunk 0 is complete on an MP4/MOV file and moov isn't at the front, promote tail."""
        if task.id in self._moov_scanned or 0 not in sched.completed:
            return
        part_path = Path(task.temp_path)
        if not part_path.exists():
            return
        try:
            with open(part_path, "rb") as fp:
                head = fp.read(min(task.chunk_size or CHUNK_SIZE, 524_288))
        except OSError:
            return

        self._moov_scanned.add(task.id)
        placement = scan_mp4_moov_location(head, task.file_name)
        if placement == "tail_needed" and task.total_chunks > 2:
            chunk_size = task.chunk_size or CHUNK_SIZE
            tail_count = max(2, (STREAM_TAIL_BYTES + chunk_size - 1) // chunk_size)
            tail_start = max(1, task.total_chunks - tail_count)
            logger.info(
                "MP4 moov not at front for download %s; promoting tail chunks %d..%d",
                task.id,
                tail_start,
                task.total_chunks - 1,
            )
            sched.promote_range(tail_start, task.total_chunks - 1, priority=PRIORITY_TAIL_MOOV)

    # --- Pool & Scheduling ---

    def _ensure_dc_pool(self) -> DCConnectionPool:
        client = self.tg_manager.client
        if client is None:
            raise RuntimeError("Telegram client is not connected")
        if self._dc_pool is None:
            proxy = self.config_manager.settings.proxy_config().to_telethon_tuple()
            self._dc_pool = DCConnectionPool(client, proxy=proxy)
        return self._dc_pool

    async def reset_pool(self) -> None:
        if self._dc_pool is not None:
            await self._dc_pool.close_all()
            self._dc_pool = None

    async def enqueue_media(
        self,
        item: MediaItem,
        *,
        chat_title: str,
        source_url: str,
        connections: Optional[int] = None,
    ) -> DownloadTask:
        """Persist a new download task and schedule it for execution."""
        save_dir = self.config_manager.get_download_dir()
        safe_name = sanitize_filename(item.file_name)
        conn_count = connections or self.config_manager.settings.connections_per_file
        temp_path = save_dir / f".tgdrop_{abs(item.chat_id)}_{item.msg_id}_{int(time.time() * 1000)}.part"

        task = self.store.create_download(
            chat_id=item.chat_id,
            chat_title=chat_title,
            msg_id=item.msg_id,
            source_url=source_url,
            media_type=item.media_type.value,
            file_name=safe_name,
            save_dir=str(save_dir),
            temp_path=str(temp_path),
            total_size=item.file_size,
            connections=conn_count,
            chunk_size=CHUNK_SIZE,
            status=DownloadStatus.QUEUED,
        )
        self._live_media[task.id] = item
        if item.thumb_path:
            self._thumbs[task.id] = item.thumb_path
            task.thumb_path = item.thumb_path

        self._emit(task)
        await self._schedule_next()
        return task

    async def _schedule_next(self) -> None:
        """Start queued downloads up to `max_concurrent_files`."""
        if self._shutting_down:
            return
        async with self._scheduler_lock:
            limit = self.config_manager.settings.max_concurrent_files
            if len(self._active_tasks) >= limit:
                return
            all_tasks = list(reversed(self.store.list_downloads()))
            for task in all_tasks:
                if len(self._active_tasks) >= limit:
                    break
                if task.status == DownloadStatus.QUEUED and task.id not in self._active_tasks:
                    self._pause_flags.discard(task.id)
                    self._cancel_flags.discard(task.id)
                    runner = asyncio.create_task(self._run_download(task.id))
                    self._active_tasks[task.id] = runner

    async def pause_download(self, download_id: int) -> None:
        """Pause an active or queued download cleanly without losing completed chunks."""
        self._pause_flags.add(download_id)
        runner = self._active_tasks.get(download_id)
        if runner is not None and not runner.done():
            runner.cancel()
            try:
                await runner
            except asyncio.CancelledError:
                pass
        else:
            task = self.store.get_download(download_id)
            if task and task.status in (DownloadStatus.QUEUED, DownloadStatus.DOWNLOADING):
                self.store.update_status(download_id, DownloadStatus.PAUSED)
                updated = self.store.get_download(download_id)
                if updated:
                    self._emit(updated)
        await self._notify_stream_waiters(download_id)

    async def resume_download(self, download_id: int) -> None:
        """Re-queue a paused, failed, or cancelled download cleanly."""
        task = self.store.get_download(download_id)
        if task is None:
            return
        if task.status not in (
            DownloadStatus.PAUSED,
            DownloadStatus.FAILED,
            DownloadStatus.CANCELLED,
        ):
            return
        self._pause_flags.discard(download_id)
        self._cancel_flags.discard(download_id)
        self._moov_scanned.discard(download_id)

        # If .part disappeared or was empty for a failed/paused row, reset chunks cleanly
        part_path = Path(task.temp_path) if task.temp_path else None
        if task.completed_chunks > 0 and (part_path is None or not part_path.exists()):
            self.store.reset_chunks(download_id)

        self.store.update_status(download_id, DownloadStatus.QUEUED, error_message="")
        updated = self.store.get_download(download_id)
        if updated:
            self._emit(updated)
        await self._schedule_next()

    async def pause_all(self) -> None:
        for task in self.store.list_downloads():
            if task.status in (DownloadStatus.DOWNLOADING, DownloadStatus.QUEUED):
                await self.pause_download(task.id)

    async def resume_all(self) -> None:
        for task in reversed(self.store.list_downloads()):
            if task.status in (DownloadStatus.PAUSED, DownloadStatus.FAILED):
                await self.resume_download(task.id)

    async def remove_download(self, download_id: int, *, delete_files: bool = False) -> None:
        """Cancel (if running), remove from SQLite, and optionally delete .part / final file."""
        self._cancel_flags.add(download_id)
        runner = self._active_tasks.get(download_id)
        if runner is not None and not runner.done():
            runner.cancel()
            try:
                await runner
            except asyncio.CancelledError:
                pass

        task = self.store.get_download(download_id)
        if task is not None and delete_files:
            for candidate in (task.temp_path, task.final_path):
                if candidate:
                    Path(candidate).unlink(missing_ok=True)
        elif task is not None and task.status != DownloadStatus.COMPLETED and task.temp_path:
            Path(task.temp_path).unlink(missing_ok=True)

        self._live_media.pop(download_id, None)
        self._thumbs.pop(download_id, None)
        self._schedulers.pop(download_id, None)
        self._streaming_ids.discard(download_id)
        self._moov_scanned.discard(download_id)
        await self._notify_stream_waiters(download_id)
        self._chunk_conditions.pop(download_id, None)
        self.store.delete_download(download_id)

    async def shutdown(self) -> None:
        """Gracefully pause all active downloads and close DC connections on app exit."""
        self._shutting_down = True
        active_ids = list(self._active_tasks.keys())
        for download_id in active_ids:
            self._pause_flags.add(download_id)
            runner = self._active_tasks.get(download_id)
            if runner is not None and not runner.done():
                runner.cancel()
        if active_ids:
            await asyncio.gather(
                *(self._active_tasks[d] for d in active_ids if d in self._active_tasks),
                return_exceptions=True,
            )
        for did in list(self._chunk_conditions):
            await self._notify_stream_waiters(did)
        self.store.recover_interrupted_downloads()
        await self.reset_pool()

    async def _run_download(self, download_id: int) -> None:
        try:
            task = self.store.get_download(download_id)
            if task is None:
                return

            self.store.update_status(download_id, DownloadStatus.DOWNLOADING, error_message="")
            task = self.store.get_download(download_id)
            if task is None:
                return
            self._emit(task)

            client = await self.tg_manager.ensure_connected()
            media = self._live_media.get(download_id)
            if media is None or media.input_location is None:
                media = await self.post_fetcher.refresh_media_item(
                    client, task.chat_id, task.msg_id
                )
                if media is None:
                    raise RuntimeError(
                        "Source message is no longer available or your account lost access."
                    )
                self._live_media[download_id] = media

            if media.file_size > 0 and task.total_size != media.file_size:
                self.store.update_size_and_chunks(download_id, media.file_size, task.chunk_size)
                task = self.store.get_download(download_id)
                assert task is not None

            use_parallel = (
                media.supports_parallel
                and media.input_location is not None
                and media.dc_id > 0
                and task.total_size >= PARALLEL_MIN_SIZE
                and task.total_chunks > 1
            )

            if use_parallel:
                try:
                    await self._download_parallel(task, media)
                except asyncio.CancelledError:
                    raise
                except FloodWaitError:
                    raise
                except (RPCError, PermissionError, RuntimeError, OSError) as exc:
                    # Resilience fallback: if parallel cross-DC initialization or transfer
                    # still hits an unexpected RPC/auth error, fall back to main client
                    # single-stream iter_download so the download succeeds instead of 0 B failure.
                    logger.warning(
                        "Parallel download %s hit error (%s); falling back to single-stream download",
                        download_id,
                        exc,
                    )
                    refreshed_task = self.store.get_download(download_id) or task
                    await self._download_single_stream(refreshed_task, media)
            else:
                await self._download_single_stream(task, media)

        except asyncio.CancelledError:
            if download_id in self._cancel_flags:
                self.store.update_status(download_id, DownloadStatus.CANCELLED)
            else:
                self.store.update_status(download_id, DownloadStatus.PAUSED)
                updated = self.store.get_download(download_id)
                if updated:
                    self._emit(updated)
            await self._notify_stream_waiters(download_id)
            raise
        except Exception as exc:
            logger.exception("Download %s failed", download_id)
            self.store.update_status(
                download_id,
                DownloadStatus.FAILED,
                error_message=str(exc) or type(exc).__name__,
            )
            updated = self.store.get_download(download_id)
            if updated:
                self._emit(updated)
            await self._notify_stream_waiters(download_id)
        finally:
            self._active_tasks.pop(download_id, None)
            self._schedulers.pop(download_id, None)
            if not self._shutting_down:
                asyncio.create_task(self._schedule_next())

    async def _download_parallel(self, task: DownloadTask, media: MediaItem) -> None:
        """IDM-style multi-connection 512KB chunk downloader with PriorityQueue scheduling."""
        part_path = Path(task.temp_path)
        completed_set = self.store.get_completed_chunks(task.id)

        if completed_set and (not part_path.exists() or part_path.stat().st_size < task.total_size):
            logger.info("Part file missing or incomplete for download %s; resetting chunks", task.id)
            self.store.reset_chunks(task.id)
            completed_set.clear()

        missing_chunks = self.store.get_missing_chunks(task.id)
        if not missing_chunks and part_path.exists() and part_path.stat().st_size == task.total_size:
            await self._finalize_download(task, part_path)
            return

        sched = PriorityChunkScheduler(
            total_chunks=task.total_chunks,
            completed=set(completed_set),
        )
        sched.seed_missing(missing_chunks, priority=PRIORITY_NORMAL)
        self._schedulers[task.id] = sched

        if task.id in self._streaming_ids:
            self.activate_streaming_mode(task.id)

        writer = _OffsetFileWriter(part_path, task.total_size)
        tracker = _SpeedTracker()
        pool = self._ensure_dc_pool()

        state_lock = asyncio.Lock()
        current_dc = media.dc_id
        current_location = media.input_location
        last_emit = 0.0
        rate_limit_note = ""

        async def refresh_reference() -> None:
            nonlocal current_dc, current_location
            async with state_lock:
                client = await self.tg_manager.ensure_connected()
                refreshed = await self.post_fetcher.refresh_media_item(
                    client, task.chat_id, task.msg_id
                )
                if refreshed is None or refreshed.input_location is None:
                    raise RuntimeError("Could not refresh expired file reference from Telegram.")
                self._live_media[task.id] = refreshed
                current_location = refreshed.input_location
                if refreshed.dc_id > 0:
                    current_dc = refreshed.dc_id

        def maybe_emit(completed_chunks: int, downloaded_bytes: int, force: bool = False) -> None:
            nonlocal last_emit
            now = time.monotonic()
            if not force and (now - last_emit) < PROGRESS_EMIT_INTERVAL:
                return
            last_emit = now
            speed = tracker.speed_bps(now)
            remaining = max(0, task.total_size - downloaded_bytes)
            eta = (remaining / speed) if speed > 1.0 else None
            snapshot = DownloadTask(
                id=task.id,
                chat_id=task.chat_id,
                chat_title=task.chat_title,
                msg_id=task.msg_id,
                source_url=task.source_url,
                media_type=task.media_type,
                file_name=task.file_name,
                save_dir=task.save_dir,
                temp_path=task.temp_path,
                final_path=task.final_path,
                total_size=task.total_size,
                downloaded_bytes=downloaded_bytes,
                chunk_size=task.chunk_size,
                total_chunks=task.total_chunks,
                completed_chunks=completed_chunks,
                connections=task.connections,
                status=DownloadStatus.DOWNLOADING,
                created_at=task.created_at,
                updated_at=task.updated_at,
                speed_bps=speed,
                eta_seconds=eta,
                rate_limit_note=rate_limit_note,
            )
            self._emit(snapshot)

        async def worker() -> None:
            nonlocal current_dc, rate_limit_note
            while True:
                chunk_idx = sched.pop_nowait()
                if chunk_idx is None:
                    return

                offset = chunk_idx * task.chunk_size
                attempt = 0
                completed_ok = False
                try:
                    while True:
                        pooled = None
                        try:
                            pooled = await pool.acquire(current_dc)
                            req = GetFileRequest(
                                location=current_location,
                                offset=offset,
                                limit=task.chunk_size,
                            )
                            result = await asyncio.wait_for(
                                pooled.sender.send(req),
                                timeout=CHUNK_TIMEOUT_SECONDS,
                            )
                            data = bytes(result.bytes)
                            await asyncio.to_thread(writer.write_at, offset, data)
                            tracker.add(len(data))
                            rate_limit_note = ""
                            comp_chunks, dl_bytes = self.store.mark_chunk_completed(
                                task.id, chunk_idx, len(data)
                            )
                            sched.mark_done(chunk_idx)
                            completed_ok = True

                            if chunk_idx == 0 and task.id in self._streaming_ids:
                                self._maybe_promote_mp4_tail(task, sched)

                            await self._notify_stream_waiters(task.id)
                            maybe_emit(comp_chunks, dl_bytes)
                            break

                        except FileMigrateError as exc:
                            if pooled is not None:
                                pooled.broken = True
                            current_dc = int(exc.new_dc)
                            attempt += 1
                            if attempt > MAX_CHUNK_RETRIES:
                                raise RuntimeError(
                                    f"Repeated DC migration errors for chunk {chunk_idx}"
                                ) from exc

                        except FileReferenceExpiredError:
                            await refresh_reference()
                            attempt += 1
                            if attempt > MAX_CHUNK_RETRIES:
                                raise RuntimeError("File reference expired repeatedly.")

                        except FloodWaitError as exc:
                            wait_s = int(exc.seconds) + 1
                            if wait_s > MAX_FLOOD_WAIT_SECONDS:
                                raise RuntimeError(
                                    f"Telegram rate limit too long ({wait_s}s). Pause and retry later."
                                ) from exc
                            rate_limit_note = f"Rate limited - retrying in {wait_s}s"
                            current_row = self.store.get_download(task.id)
                            if current_row:
                                maybe_emit(
                                    current_row.completed_chunks,
                                    current_row.downloaded_bytes,
                                    force=True,
                                )
                            await asyncio.sleep(wait_s)
                            rate_limit_note = ""

                        except (asyncio.TimeoutError, ConnectionError, OSError) as exc:
                            if pooled is not None:
                                pooled.broken = True
                            attempt += 1
                            if attempt > MAX_CHUNK_RETRIES:
                                raise RuntimeError(
                                    f"Network error downloading chunk {chunk_idx}: {exc}"
                                ) from exc
                            await asyncio.sleep(min(2.0 * attempt, 8.0))

                        finally:
                            if pooled is not None:
                                await pool.release(pooled)
                finally:
                    if not completed_ok:
                        sched.requeue(chunk_idx)

        worker_count = max(1, min(task.connections, len(missing_chunks)))
        workers = [asyncio.create_task(worker()) for _ in range(worker_count)]
        try:
            await asyncio.gather(*workers)
        except BaseException:
            for w in workers:
                if not w.done():
                    w.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
            writer.close()
            raise

        writer.close()

        remaining_chunks = self.store.get_missing_chunks(task.id)
        actual_size = part_path.stat().st_size if part_path.exists() else 0
        if remaining_chunks:
            raise RuntimeError(
                f"Download incomplete: {len(remaining_chunks)} chunks remaining."
            )
        if task.total_size > 0 and actual_size != task.total_size:
            raise RuntimeError(
                f"Size verification failed: expected {task.total_size} bytes, got {actual_size}."
            )

        await self._finalize_download(task, part_path)

    async def _download_single_stream(self, task: DownloadTask, media: MediaItem) -> None:
        """Single-connection streaming fallback via main TelegramClient with offset resume."""
        client = await self.tg_manager.ensure_connected()
        part_path = Path(task.temp_path)
        part_path.parent.mkdir(parents=True, exist_ok=True)

        # Resume from contiguous completed prefix chunks if `.part` exists
        chunk_size = task.chunk_size or CHUNK_SIZE
        completed_set = self.store.get_completed_chunks(task.id)
        prefix_chunks = 0
        while prefix_chunks in completed_set:
            prefix_chunks += 1

        resume_offset = prefix_chunks * chunk_size
        if resume_offset > 0 and (not part_path.exists() or part_path.stat().st_size < resume_offset):
            resume_offset = 0
            self.store.reset_chunks(task.id)

        tracker = _SpeedTracker()
        downloaded = resume_offset
        last_emit = 0.0
        target_media = (
            media.telethon_message.media
            if getattr(media.telethon_message, "media", None) is not None
            else media.input_location
        )

        mode = "r+b" if (resume_offset > 0 and part_path.exists()) else "wb"
        with open(part_path, mode) as fp:
            if resume_offset > 0:
                fp.seek(resume_offset)
            async for chunk in client.iter_download(
                target_media,
                offset=resume_offset,
                request_size=chunk_size,
            ):
                fp.write(chunk)
                chunk_idx = downloaded // chunk_size
                downloaded += len(chunk)
                tracker.add(len(chunk))
                if task.total_chunks > 0:
                    self.store.mark_chunk_completed(task.id, chunk_idx, len(chunk))
                else:
                    self.store.update_progress_bytes(task.id, downloaded)
                await self._notify_stream_waiters(task.id)

                now = time.monotonic()
                if (now - last_emit) >= PROGRESS_EMIT_INTERVAL:
                    last_emit = now
                    speed = tracker.speed_bps(now)
                    remaining = max(0, task.total_size - downloaded) if task.total_size > 0 else 0
                    eta = (remaining / speed) if (speed > 1.0 and task.total_size > 0) else None
                    snapshot = DownloadTask(
                        id=task.id,
                        chat_id=task.chat_id,
                        chat_title=task.chat_title,
                        msg_id=task.msg_id,
                        source_url=task.source_url,
                        media_type=task.media_type,
                        file_name=task.file_name,
                        save_dir=task.save_dir,
                        temp_path=task.temp_path,
                        final_path=task.final_path,
                        total_size=max(task.total_size, downloaded),
                        downloaded_bytes=downloaded,
                        chunk_size=chunk_size,
                        total_chunks=max(
                            1, compute_total_chunks(max(task.total_size, downloaded), chunk_size)
                        ),
                        completed_chunks=0,
                        connections=1,
                        status=DownloadStatus.DOWNLOADING,
                        created_at=task.created_at,
                        updated_at=task.updated_at,
                        speed_bps=speed,
                        eta_seconds=eta,
                    )
                    self._emit(snapshot)
            fp.truncate(downloaded)

        await self._finalize_download(task, part_path)

    async def _finalize_download(self, task: DownloadTask, part_path: Path) -> None:
        """Atomically move `.part` to its unique destination filename and mark COMPLETED."""
        dest_dir = Path(task.save_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        final_path = unique_file_path(dest_dir, task.file_name)
        final_size = part_path.stat().st_size if part_path.exists() else task.total_size
        os.replace(part_path, final_path)
        self.store.mark_completed(task.id, str(final_path), final_size)
        await self._notify_stream_waiters(task.id)
        completed_task = self.store.get_download(task.id)
        if completed_task is not None:
            self._emit(completed_task)
