"""TGDrop entry point: logging redaction, single-instance lock, qasync loop bootstrap."""

from __future__ import annotations

import asyncio
import logging
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QApplication, QMessageBox
import qasync

from app.config import ConfigManager
from app.constants import APP_NAME, APP_ORG
from app.core.downloader import DownloadManager
from app.core.post_fetcher import PostFetcher
from app.core.stream_server import LocalStreamServer
from app.core.tg_client import TGClientManager
from app.db import DownloadStore
from app.paths import resolve_app_paths
from app.ui.main_window import MainWindow


class RedactingFilter(logging.Filter):
    """Strip sensitive auth values (phone numbers, 32-char hashes, session strings) from logs."""

    _PATTERNS = (
        (re.compile(r"\+\d{7,15}"), "[REDACTED_PHONE]"),
        (re.compile(r"\b[0-9a-fA-F]{32}\b"), "[REDACTED_HASH]"),
        (re.compile(r"(?i)(password|code|api_hash|session)\s*[:=]\s*\S+"), r"\1=[REDACTED]"),
    )

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
            redacted = msg
            for pattern, repl in self._PATTERNS:
                redacted = pattern.sub(repl, redacted)
            if redacted != msg:
                record.msg = redacted
                record.args = ()
        except Exception:
            pass
        return True


def configure_logging(log_path: Path) -> None:
    """Configure rotating file logging inside TGDropData/logs/ with secret redaction."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)

    handler = RotatingFileHandler(
        str(log_path),
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    )
    handler.addFilter(RedactingFilter())
    root_logger.addHandler(handler)

    # Keep Telethon quiet in production to avoid logging raw request payloads
    logging.getLogger("telethon").setLevel(logging.WARNING)


def main() -> int:
    paths = resolve_app_paths(create_dirs=True)
    configure_logging(paths.log_path)

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_ORG)

    # Single-instance lock prevents sqlite3 'database is locked' on the Telethon session
    lock_file = QLockFile(str(paths.lock_path))
    lock_file.setStaleLockTime(10_000)
    if not lock_file.tryLock(250):
        QMessageBox.information(
            None,
            APP_NAME,
            f"{APP_NAME} is already running in this data folder.\n"
            "Close the existing window before opening another instance.",
        )
        return 0

    config_manager = ConfigManager(paths.config_path, paths.default_downloads_dir)
    store = DownloadStore(paths.db_path)
    recovered = store.recover_interrupted_downloads()
    if recovered > 0:
        logging.getLogger(__name__).info(
            "Recovered %d interrupted download(s) to PAUSED state", recovered
        )

    tg_manager = TGClientManager(paths.session_path, config_manager)
    post_fetcher = PostFetcher(paths.thumbs_dir)
    download_manager = DownloadManager(
        store=store,
        tg_manager=tg_manager,
        post_fetcher=post_fetcher,
        config_manager=config_manager,
    )
    stream_server = LocalStreamServer(download_manager)

    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)

    window = MainWindow(
        paths=paths,
        config_manager=config_manager,
        store=store,
        tg_manager=tg_manager,
        post_fetcher=post_fetcher,
        download_manager=download_manager,
        stream_server=stream_server,
    )
    window.show()

    with loop:
        loop.create_task(window.initialize_session())
        exit_code = loop.run_forever()

    lock_file.unlock()
    return int(exit_code or 0)


if __name__ == "__main__":
    sys.exit(main())
