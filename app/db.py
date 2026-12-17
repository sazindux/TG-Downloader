"""SQLite (WAL) persistence for downloads, chunk resume bitmaps, and recent links."""

from __future__ import annotations

import math
import sqlite3
import threading
from pathlib import Path
from typing import Iterable, Optional

from app.constants import CHUNK_SIZE
from app.models import DownloadStatus, DownloadTask
from app.utils import utc_now_iso

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS downloads (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id          INTEGER NOT NULL,
    chat_title       TEXT    NOT NULL DEFAULT '',
    msg_id           INTEGER NOT NULL,
    source_url       TEXT    NOT NULL DEFAULT '',
    media_type       TEXT    NOT NULL DEFAULT 'document',
    file_name        TEXT    NOT NULL,
    save_dir         TEXT    NOT NULL,
    temp_path        TEXT    NOT NULL,
    final_path       TEXT    NOT NULL DEFAULT '',
    total_size       INTEGER NOT NULL DEFAULT 0,
    downloaded_bytes INTEGER NOT NULL DEFAULT 0,
    chunk_size       INTEGER NOT NULL DEFAULT 524288,
    total_chunks     INTEGER NOT NULL DEFAULT 0,
    completed_chunks INTEGER NOT NULL DEFAULT 0,
    connections      INTEGER NOT NULL DEFAULT 4,
    status           TEXT    NOT NULL DEFAULT 'QUEUED',
    error_message    TEXT    NOT NULL DEFAULT '',
    created_at       TEXT    NOT NULL,
    updated_at       TEXT    NOT NULL,
    completed_at     TEXT    NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS download_chunks (
    download_id INTEGER NOT NULL,
    chunk_index INTEGER NOT NULL,
    PRIMARY KEY (download_id, chunk_index),
    FOREIGN KEY (download_id) REFERENCES downloads(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS recent_links (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    url         TEXT    NOT NULL UNIQUE,
    chat_title  TEXT    NOT NULL DEFAULT '',
    fetched_at  TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_downloads_status ON downloads(status);
CREATE INDEX IF NOT EXISTS idx_downloads_created ON downloads(created_at DESC);
"""


def compute_total_chunks(total_size: int, chunk_size: int = CHUNK_SIZE) -> int:
    """Return total chunk count for a file size and aligned chunk size."""
    if total_size <= 0 or chunk_size <= 0:
        return 0
    return int(math.ceil(total_size / chunk_size))


class DownloadStore:
    """Thread-safe SQLite WAL repository for download state and chunk resume."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            isolation_level=None,  # explicit transactions
        )
        self._conn.row_factory = sqlite3.Row
        self._configure_pragmas()
        self._init_schema()

    def _configure_pragmas(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA synchronous=NORMAL;")
            self._conn.execute("PRAGMA busy_timeout=5000;")
            self._conn.execute("PRAGMA foreign_keys=ON;")

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(_SCHEMA_SQL)

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.execute("PRAGMA wal_checkpoint(PASSIVE);")
            except sqlite3.Error:
                pass
            self._conn.close()

    @staticmethod
    def _row_to_task(row: sqlite3.Row) -> DownloadTask:
        try:
            status = DownloadStatus(row["status"])
        except ValueError:
            status = DownloadStatus.PAUSED
        return DownloadTask(
            id=int(row["id"]),
            chat_id=int(row["chat_id"]),
            chat_title=str(row["chat_title"]),
            msg_id=int(row["msg_id"]),
            source_url=str(row["source_url"]),
            media_type=str(row["media_type"]),
            file_name=str(row["file_name"]),
            save_dir=str(row["save_dir"]),
            temp_path=str(row["temp_path"]),
            final_path=str(row["final_path"]),
            total_size=int(row["total_size"]),
            downloaded_bytes=int(row["downloaded_bytes"]),
            chunk_size=int(row["chunk_size"]),
            total_chunks=int(row["total_chunks"]),
            completed_chunks=int(row["completed_chunks"]),
            connections=int(row["connections"]),
            status=status,
            error_message=str(row["error_message"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
            completed_at=str(row["completed_at"]),
        )

    def create_download(
        self,
        *,
        chat_id: int,
        chat_title: str,
        msg_id: int,
        source_url: str,
        media_type: str,
        file_name: str,
        save_dir: str,
        temp_path: str,
        total_size: int,
        connections: int,
        chunk_size: int = CHUNK_SIZE,
        status: DownloadStatus = DownloadStatus.QUEUED,
    ) -> DownloadTask:
        now = utc_now_iso()
        total_chunks = compute_total_chunks(total_size, chunk_size)
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                cur = self._conn.execute(
                    """
                    INSERT INTO downloads (
                        chat_id, chat_title, msg_id, source_url, media_type,
                        file_name, save_dir, temp_path, final_path,
                        total_size, downloaded_bytes, chunk_size,
                        total_chunks, completed_chunks, connections,
                        status, error_message, created_at, updated_at, completed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', ?, 0, ?, ?, 0, ?, ?, '', ?, ?, '')
                    """,
                    (
                        chat_id,
                        chat_title,
                        msg_id,
                        source_url,
                        media_type,
                        file_name,
                        save_dir,
                        temp_path,
                        total_size,
                        chunk_size,
                        total_chunks,
                        connections,
                        status.value,
                        now,
                        now,
                    ),
                )
                download_id = int(cur.lastrowid)
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise
        task = self.get_download(download_id)
        assert task is not None
        return task

    def get_download(self, download_id: int) -> Optional[DownloadTask]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM downloads WHERE id = ?", (download_id,)
            ).fetchone()
            return self._row_to_task(row) if row is not None else None

    def list_downloads(self) -> list[DownloadTask]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM downloads ORDER BY id DESC"
            ).fetchall()
            return [self._row_to_task(r) for r in rows]

    def recover_interrupted_downloads(self) -> int:
        """Transition any DOWNLOADING or QUEUED rows from a crash/close to PAUSED.

        Preserves all recorded chunk progress so the user can resume cleanly.
        """
        now = utc_now_iso()
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                cur = self._conn.execute(
                    """
                    UPDATE downloads
                       SET status = ?, updated_at = ?
                     WHERE status IN (?, ?)
                    """,
                    (
                        DownloadStatus.PAUSED.value,
                        now,
                        DownloadStatus.DOWNLOADING.value,
                        DownloadStatus.QUEUED.value,
                    ),
                )
                changed = cur.rowcount
                self._conn.execute("COMMIT")
                return int(changed)
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def update_status(
        self,
        download_id: int,
        status: DownloadStatus,
        *,
        error_message: str = "",
    ) -> None:
        now = utc_now_iso()
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                self._conn.execute(
                    """
                    UPDATE downloads
                       SET status = ?, error_message = ?, updated_at = ?
                     WHERE id = ?
                    """,
                    (status.value, error_message, now, download_id),
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def update_progress_bytes(self, download_id: int, downloaded_bytes: int) -> None:
        """Update downloaded_bytes (used by single-connection streaming fallback)."""
        now = utc_now_iso()
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                self._conn.execute(
                    """
                    UPDATE downloads
                       SET downloaded_bytes = ?, updated_at = ?
                     WHERE id = ?
                    """,
                    (max(0, int(downloaded_bytes)), now, download_id),
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def update_size_and_chunks(
        self,
        download_id: int,
        total_size: int,
        chunk_size: int = CHUNK_SIZE,
    ) -> None:
        """Update total_size and total_chunks if exact size is learned late."""
        now = utc_now_iso()
        total_chunks = compute_total_chunks(total_size, chunk_size)
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                self._conn.execute(
                    """
                    UPDATE downloads
                       SET total_size = ?, chunk_size = ?, total_chunks = ?, updated_at = ?
                     WHERE id = ?
                    """,
                    (total_size, chunk_size, total_chunks, now, download_id),
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def mark_chunk_completed(
        self,
        download_id: int,
        chunk_index: int,
        chunk_byte_len: int,
    ) -> tuple[int, int]:
        """Record a completed chunk and atomically update counters.

        Returns `(completed_chunks, downloaded_bytes)`.
        """
        now = utc_now_iso()
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                cur = self._conn.execute(
                    """
                    INSERT OR IGNORE INTO download_chunks (download_id, chunk_index)
                    VALUES (?, ?)
                    """,
                    (download_id, chunk_index),
                )
                inserted = cur.rowcount > 0
                if inserted:
                    self._conn.execute(
                        """
                        UPDATE downloads
                           SET completed_chunks = completed_chunks + 1,
                               downloaded_bytes = MIN(total_size, downloaded_bytes + ?),
                               updated_at = ?
                         WHERE id = ?
                        """,
                        (max(0, int(chunk_byte_len)), now, download_id),
                    )
                row = self._conn.execute(
                    "SELECT completed_chunks, downloaded_bytes FROM downloads WHERE id = ?",
                    (download_id,),
                ).fetchone()
                self._conn.execute("COMMIT")
                if row is None:
                    return 0, 0
                return int(row["completed_chunks"]), int(row["downloaded_bytes"])
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def get_completed_chunks(self, download_id: int) -> set[int]:
        """Return the set of chunk indices already persisted for `download_id`."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT chunk_index FROM download_chunks WHERE download_id = ?",
                (download_id,),
            ).fetchall()
            return {int(r["chunk_index"]) for r in rows}

    def get_missing_chunks(self, download_id: int) -> list[int]:
        """Return ordered list of chunk indices still needed to complete the download."""
        with self._lock:
            row = self._conn.execute(
                "SELECT total_chunks FROM downloads WHERE id = ?", (download_id,)
            ).fetchone()
            if row is None:
                return []
            total_chunks = int(row["total_chunks"])
            if total_chunks <= 0:
                return []
            completed = self.get_completed_chunks(download_id)
            return [idx for idx in range(total_chunks) if idx not in completed]

    def reset_chunks(self, download_id: int) -> None:
        """Clear chunk state when restarting from scratch (e.g., missing .part file)."""
        now = utc_now_iso()
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                self._conn.execute(
                    "DELETE FROM download_chunks WHERE download_id = ?",
                    (download_id,),
                )
                self._conn.execute(
                    """
                    UPDATE downloads
                       SET completed_chunks = 0,
                           downloaded_bytes = 0,
                           error_message = '',
                           updated_at = ?
                     WHERE id = ?
                    """,
                    (now, download_id),
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def mark_completed(
        self,
        download_id: int,
        final_path: str,
        final_size: int,
    ) -> None:
        """Finalize a completed download and clean up its chunk bitmap rows."""
        now = utc_now_iso()
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                self._conn.execute(
                    "DELETE FROM download_chunks WHERE download_id = ?",
                    (download_id,),
                )
                self._conn.execute(
                    """
                    UPDATE downloads
                       SET final_path = ?,
                           file_name = ?,
                           total_size = CASE WHEN ? > 0 THEN ? ELSE total_size END,
                           downloaded_bytes = CASE WHEN ? > 0 THEN ? ELSE total_size END,
                           completed_chunks = total_chunks,
                           status = ?,
                           error_message = '',
                           updated_at = ?,
                           completed_at = ?
                     WHERE id = ?
                    """,
                    (
                        final_path,
                        Path(final_path).name,
                        final_size,
                        final_size,
                        final_size,
                        final_size,
                        DownloadStatus.COMPLETED.value,
                        now,
                        now,
                        download_id,
                    ),
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def delete_download(self, download_id: int) -> None:
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                self._conn.execute("DELETE FROM downloads WHERE id = ?", (download_id,))
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def clear_completed(self) -> int:
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                cur = self._conn.execute(
                    "DELETE FROM downloads WHERE status = ?",
                    (DownloadStatus.COMPLETED.value,),
                )
                removed = cur.rowcount
                self._conn.execute("COMMIT")
                return int(removed)
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def record_recent_link(self, url: str, chat_title: str = "") -> None:
        now = utc_now_iso()
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                self._conn.execute(
                    """
                    INSERT INTO recent_links (url, chat_title, fetched_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(url) DO UPDATE SET
                        chat_title = excluded.chat_title,
                        fetched_at = excluded.fetched_at
                    """,
                    (url, chat_title, now),
                )
                self._conn.execute(
                    """
                    DELETE FROM recent_links
                     WHERE id NOT IN (
                         SELECT id FROM recent_links ORDER BY fetched_at DESC LIMIT 20
                     )
                    """
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def list_recent_links(self, limit: int = 10) -> list[tuple[str, str]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT url, chat_title FROM recent_links ORDER BY fetched_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [(str(r["url"]), str(r["chat_title"])) for r in rows]

    def clear_recent_links(self) -> None:
        """Remove every stored recent link (invoked from the Fetch recents menu)."""
        with self._lock:
            self._conn.execute("DELETE FROM recent_links")
