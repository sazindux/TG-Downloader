"""Unit tests for SQLite WAL download persistence, chunk resume gaps, and crash recovery."""

from __future__ import annotations

from pathlib import Path

from app.constants import CHUNK_SIZE
from app.db import DownloadStore, compute_total_chunks
from app.models import DownloadStatus


def test_compute_total_chunks() -> None:
    assert compute_total_chunks(0, CHUNK_SIZE) == 0
    assert compute_total_chunks(1, CHUNK_SIZE) == 1
    assert compute_total_chunks(CHUNK_SIZE, CHUNK_SIZE) == 1
    assert compute_total_chunks(CHUNK_SIZE + 1, CHUNK_SIZE) == 2
    assert compute_total_chunks(CHUNK_SIZE * 5, CHUNK_SIZE) == 5


def test_chunk_persistence_gap_calculation_and_crash_recovery(tmp_path: Path) -> None:
    db_path = tmp_path / "tgdrop.db"
    store = DownloadStore(db_path)
    try:
        total_size = CHUNK_SIZE * 5 + 1024  # 6 chunks total (indices 0..5)
        task = store.create_download(
            chat_id=-1001234567890,
            chat_title="Physics Notes",
            msg_id=42,
            source_url="https://t.me/c/1234567890/42",
            media_type="video",
            file_name="lecture_01.mp4",
            save_dir=str(tmp_path),
            temp_path=str(tmp_path / ".lecture_01.part"),
            total_size=total_size,
            connections=4,
            chunk_size=CHUNK_SIZE,
            status=DownloadStatus.DOWNLOADING,
        )
        assert task.total_chunks == 6
        assert store.get_missing_chunks(task.id) == [0, 1, 2, 3, 4, 5]

        # Simulate out-of-order parallel workers completing chunks 0, 2, and 5
        c, b = store.mark_chunk_completed(task.id, 0, CHUNK_SIZE)
        assert (c, b) == (1, CHUNK_SIZE)
        c, b = store.mark_chunk_completed(task.id, 2, CHUNK_SIZE)
        assert (c, b) == (2, CHUNK_SIZE * 2)
        c, b = store.mark_chunk_completed(task.id, 5, 1024)
        assert (c, b) == (3, CHUNK_SIZE * 2 + 1024)

        # Duplicate chunk completion must be idempotent
        c_dup, b_dup = store.mark_chunk_completed(task.id, 2, CHUNK_SIZE)
        assert (c_dup, b_dup) == (3, CHUNK_SIZE * 2 + 1024)
    finally:
        store.close()

    # Simulate unexpected crash / app restart: reopen DB and run crash recovery
    reopened = DownloadStore(db_path)
    try:
        recovered = reopened.recover_interrupted_downloads()
        assert recovered == 1

        resumed_task = reopened.get_download(task.id)
        assert resumed_task is not None
        assert resumed_task.status == DownloadStatus.PAUSED
        assert resumed_task.completed_chunks == 3
        assert resumed_task.downloaded_bytes == CHUNK_SIZE * 2 + 1024

        # Exact remaining chunk gap must be [1, 3, 4]
        assert reopened.get_missing_chunks(task.id) == [1, 3, 4]

        # Complete remaining chunks
        reopened.mark_chunk_completed(task.id, 1, CHUNK_SIZE)
        reopened.mark_chunk_completed(task.id, 3, CHUNK_SIZE)
        reopened.mark_chunk_completed(task.id, 4, CHUNK_SIZE)
        assert reopened.get_missing_chunks(task.id) == []

        # Finalize completion and verify chunk bitmap rows are cleaned up
        final_file = str(tmp_path / "lecture_01.mp4")
        reopened.mark_completed(task.id, final_file, total_size)

        done = reopened.get_download(task.id)
        assert done is not None
        assert done.status == DownloadStatus.COMPLETED
        assert done.final_path == final_file
        assert done.downloaded_bytes == total_size
        assert done.completed_at != ""
        assert reopened.get_completed_chunks(task.id) == set()
    finally:
        reopened.close()


def test_reset_chunks_and_cascade_delete(tmp_path: Path) -> None:
    store = DownloadStore(tmp_path / "tgdrop.db")
    try:
        task = store.create_download(
            chat_id=-100999,
            chat_title="Test",
            msg_id=10,
            source_url="https://t.me/c/999/10",
            media_type="document",
            file_name="archive.zip",
            save_dir=str(tmp_path),
            temp_path=str(tmp_path / ".archive.part"),
            total_size=CHUNK_SIZE * 3,
            connections=4,
        )
        store.mark_chunk_completed(task.id, 0, CHUNK_SIZE)
        store.mark_chunk_completed(task.id, 1, CHUNK_SIZE)
        assert store.get_missing_chunks(task.id) == [2]

        store.reset_chunks(task.id)
        assert store.get_missing_chunks(task.id) == [0, 1, 2]
        reset_task = store.get_download(task.id)
        assert reset_task is not None
        assert reset_task.completed_chunks == 0
        assert reset_task.downloaded_bytes == 0

        store.mark_chunk_completed(task.id, 0, CHUNK_SIZE)
        store.delete_download(task.id)
        assert store.get_download(task.id) is None
        assert store.get_completed_chunks(task.id) == set()
    finally:
        store.close()
