"""Offscreen Qt6 smoke test for TGDrop v1.2.0 UI redesign.

Instantiates every screen (API Setup EN/Sinhala, Auth Phone/OTP/2FA + error
state, Fetch empty + populated preview, Downloads with active/paused/
completed/failed rows, Settings, MainWindow), switches Dark/Light themes,
resizes to 920x620 and 1280x800, renders every SVG icon, and saves PNG
screenshots OUTSIDE the repository for visual inspection.

Run:  QT_QPA_PLATFORM=offscreen python scripts/smoke_test_ui.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import ConfigManager  # noqa: E402
from app.core.downloader import DownloadManager  # noqa: E402
from app.core.post_fetcher import PostFetcher  # noqa: E402
from app.core.stream_server import LocalStreamServer  # noqa: E402
from app.core.tg_client import TGClientManager  # noqa: E402
from app.db import DownloadStore  # noqa: E402
from app.icons import SVG_ICONS, get_icon  # noqa: E402
from app.models import DownloadStatus, DownloadTask, MediaItem, MediaType, PostItem  # noqa: E402
from app.paths import resolve_app_paths  # noqa: E402

SHOT_DIR = Path("/tmp/render/ui")
WARNING_LOG: list[str] = []


def _qt_message_handler(mode, context, message) -> None:
    text = str(message)
    if any(
        token in text.lower()
        for token in ("warning", "missing", "cannot find", "failed", "error")
    ):
        WARNING_LOG.append(text)


def make_fake_task(
    *,
    task_id: int,
    status: DownloadStatus,
    name: str,
    chat: str,
    progress: int,
    downloaded: int,
    total: int,
    speed: float = 0.0,
    error: str = "",
) -> DownloadTask:
    return DownloadTask(
        id=task_id,
        chat_id=-100100200300,
        chat_title=chat,
        msg_id=1234 + task_id,
        source_url=f"https://t.me/{chat.lower().replace(' ', '_')}/1234",
        media_type="video" if "video" in name.lower() else "document",
        file_name=name,
        save_dir="/tmp/downloads",
        temp_path="/tmp/downloads/file.part",
        final_path="/tmp/downloads/file.mkv",
        total_size=total,
        downloaded_bytes=downloaded,
        chunk_size=524288,
        total_chunks=max(1, total // 524288),
        completed_chunks=max(1, (total // 524288) * progress // 100),
        connections=4,
        status=status,
        error_message=error,
        speed_bps=speed,
        eta_seconds=143 if speed else None,
    )


def main() -> int:
    from PySide6.QtCore import qInstallMessageHandler

    qInstallMessageHandler(_qt_message_handler)

    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    data_root = Path(tempfile.mkdtemp(prefix="tgdrop_smoke_"))
    app = QApplication(sys.argv)

    paths = resolve_app_paths(
        frozen=False,
        executable=None,
        platform=sys.platform,
        create_dirs=True,
    )
    # Redirect all runtime data to the temp sandbox (AppPaths is frozen)
    import dataclasses

    data_dir = data_root / "TGDropData"
    paths = dataclasses.replace(
        paths,
        data_dir=data_dir,
        default_downloads_dir=data_root / "Downloads",
        logs_dir=data_dir / "logs",
        thumbs_dir=data_dir / "thumbs",
        session_path=data_dir / "tgdrop",
        db_path=data_dir / "tgdrop.db",
        config_path=data_dir / "config.json",
        lock_path=data_dir / "tgdrop.lock",
    )
    paths.ensure_dirs()

    config_manager = ConfigManager(paths.config_path, paths.default_downloads_dir)
    store = DownloadStore(paths.db_path)
    tg_manager = TGClientManager(paths.session_path, config_manager)
    post_fetcher = PostFetcher(paths.thumbs_dir)
    download_manager = DownloadManager(store, tg_manager, post_fetcher, config_manager)
    stream_server = LocalStreamServer(download_manager)

    failures: list[str] = []

    # 0. Render every icon at several sizes (catches SVG parse errors)
    for name in SVG_ICONS:
        for size in (15, 18, 24):
            px = get_icon(name, color="#111827", size=size).pixmap(size, size)
            if px.isNull():
                failures.append(f"icon {name}@{size} rendered null")

    # 1. MainWindow (boots into API Setup since credentials are missing)
    from app.ui.main_window import MainWindow

    window = MainWindow(
        paths=paths,
        config_manager=config_manager,
        store=store,
        tg_manager=tg_manager,
        post_fetcher=post_fetcher,
        download_manager=download_manager,
        stream_server=stream_server,
    )
    window.resize(1080, 740)
    window.show()
    app.processEvents()

    import time as _time

    def settle(ms: int = 260) -> None:
        """Pump the event loop long enough for 180ms transitions to finish."""
        deadline = _time.monotonic() + ms / 1000.0
        while _time.monotonic() < deadline:
            app.processEvents()
            _time.sleep(0.01)

    def shot(name: str) -> None:
        settle()
        pix = window.grab()
        ok = pix.save(str(SHOT_DIR / f"{name}.png"))
        if not ok:
            failures.append(f"failed to save screenshot {name}")

    def switch_root(index: int) -> None:
        window.root_stack.setCurrentIndex(index)
        app.processEvents()

    def set_theme(theme: str) -> None:
        window.apply_theme(theme)
        app.processEvents()

    # --- API Setup: EN + Sinhala, both themes ---
    switch_root(0)
    set_theme("dark")
    shot("01_api_setup_dark_en")
    window.api_setup_widget._apply_language("si")
    app.processEvents()
    shot("02_api_setup_dark_si")
    set_theme("light")
    shot("03_api_setup_light_en")
    window.api_setup_widget._apply_language("en")

    # BotFather token warning banner state
    window.api_setup_widget._show_error(
        "That looks like a Bot Token from @BotFather. Get your App api_id and api_hash from my.telegram.org."
    )
    app.processEvents()
    shot("04_api_setup_botfather_warning")
    window.api_setup_widget._clear_error()

    # --- Auth: Phone / OTP / 2FA / error state ---
    switch_root(1)
    set_theme("dark")
    shot("05_auth_dark_phone")
    window.auth_widget.otp_hint.setText("Enter the verification code sent for +94771234567.")
    window.auth_widget.stack.setCurrentIndex(1)
    window.auth_widget._set_step(1)
    app.processEvents()
    shot("06_auth_dark_otp")
    window.auth_widget.stack.setCurrentIndex(2)
    window.auth_widget._set_step(2)
    window.auth_widget._show_error(
        "The password you entered is invalid. Please try again with your two-step verification password."
    )
    app.processEvents()
    shot("07_auth_dark_2fa_error")
    set_theme("light")
    shot("08_auth_light_phone")
    window.auth_widget._clear_error()

    # --- Shell: Fetch hero (empty) both themes ---
    switch_root(2)
    set_theme("dark")
    window.select_tab(0)
    app.processEvents()
    shot("09_fetch_dark_hero")
    set_theme("light")
    shot("10_fetch_light_hero")

    # --- Fetch populated preview state (Sinhala caption + media rows) ---
    post = PostItem(
        source_url="https://t.me/sinhalalessons/4821",
        chat_id=-1001553722845,
        chat_title="සිංහල පාඩම්",
        chat_username="sinhalalessons",
        primary_msg_id=4821,
        date=datetime(2026, 12, 17, 10, 30, tzinfo=timezone.utc),
        caption=(
            "පාඩම 42 - ව්‍යාකරණ සටහන්\n\n"
            "අද පාඩමේදී අපි වාක්‍ය රචනය සහ ශබ්ද රූප ගැන කතා කරමු. "
            "පහත වීඩියෝව බාගත කරගෙන අභ්‍යාස වලට පිළිතුරු දෙන්න.\n\n"
            "Lesson 42 - grammar notes with exercises PDF attached."
        ),
        is_protected=True,
        is_album=True,
        media_items=[
            MediaItem(
                msg_id=4821,
                chat_id=-1001553722845,
                media_type=MediaType.VIDEO,
                file_name="සිංහල පාඩම 42 - ව්‍යාකරණ.mp4",
                file_size=734003200,
                duration=1845,
                width=1920,
                height=1080,
                mime_type="video/mp4",
            ),
            MediaItem(
                msg_id=4822,
                chat_id=-1001553722845,
                media_type=MediaType.DOCUMENT,
                file_name="Lesson 42 - exercises.pdf",
                file_size=2048153,
                mime_type="application/pdf",
            ),
            MediaItem(
                msg_id=4823,
                chat_id=-1001553722845,
                media_type=MediaType.PHOTO,
                file_name="cover_photo_42.jpg",
                file_size=288451,
            ),
        ],
    )
    window.fetch_widget.url_input.setText(post.source_url)
    # Set _current_post like the real fetch flow does, so theme switches
    # inside the preview state re-render the post instead of the hero.
    window.fetch_widget._current_post = post
    window.fetch_widget._render_post(post, animate=False)
    app.processEvents()
    set_theme("dark")
    shot("11_fetch_dark_preview")
    set_theme("light")
    shot("12_fetch_light_preview")

    # --- Downloads with active / paused / completed / failed rows ---
    window.downloads_widget.on_task_updated(
        make_fake_task(
            task_id=1,
            status=DownloadStatus.DOWNLOADING,
            name="සිංහල පාඩම 42 - ව්‍යාකරණ.mp4",
            chat="සිංහල පාඩම්",
            progress=34,
            downloaded=250_000_000,
            total=734_003_200,
            speed=7_025_664,
        )
    )
    window.downloads_widget.on_task_updated(
        make_fake_task(
            task_id=2,
            status=DownloadStatus.PAUSED,
            name="Lesson 42 - exercises.pdf",
            chat="සිංහල පාඩම්",
            progress=12,
            downloaded=245_760,
            total=2_048_153,
        )
    )
    window.downloads_widget.on_task_updated(
        make_fake_task(
            task_id=3,
            status=DownloadStatus.COMPLETED,
            name="cover_photo_42.jpg",
            chat="සිංහල පාඩම්",
            progress=100,
            downloaded=288_451,
            total=288_451,
        )
    )
    window.downloads_widget.on_task_updated(
        make_fake_task(
            task_id=4,
            status=DownloadStatus.FAILED,
            name="Lesson 41 - audio recap.m4a",
            chat="සිංහල පාඩම්",
            progress=2,
            downloaded=1_048_576,
            total=52_428_800,
            error="FloodWaitError: A wait of 317 seconds is required (caused by GetFileRequest)",
        )
    )
    window.select_tab(1)
    set_theme("dark")
    app.processEvents()
    shot("13_downloads_dark")
    set_theme("light")
    app.processEvents()
    shot("14_downloads_light")

    # Filter pills interaction
    window.downloads_widget.filter_pill.set_current("active")
    app.processEvents()
    shot("15_downloads_dark_active_filter")
    window.downloads_widget.filter_pill.set_current("all")

    # --- Settings ---
    window.select_tab(2)
    set_theme("dark")
    app.processEvents()
    shot("16_settings_dark")
    set_theme("light")
    app.processEvents()
    shot("17_settings_light")

    # --- Resize sweeps on shell (no overlap / clipping exceptions) ---
    for w, h in ((920, 620), (1280, 800), (920, 620)):
        window.resize(w, h)
        app.processEvents()
    shot("18_shell_resized_920x620")

    # --- Theme toggle via the Sun/Moon button (assert it flips both ways) ---
    before = window._theme_name
    window._toggle_theme()
    app.processEvents()
    if window._theme_name == before:
        failures.append("theme toggle did not flip the theme")
    window._toggle_theme()
    app.processEvents()
    if window._theme_name != before:
        failures.append("theme toggle did not flip back")

    # --- Auth widget step transitions with Enter simulation checks ---
    window.auth_widget.reset_to_phone()
    app.processEvents()
    if window.auth_widget.stack.currentIndex() != 0:
        failures.append("auth reset_to_phone did not return to phone step")

    # ---- Report ----
    critical_warnings = [
        w
        for w in WARNING_LOG
        if "missing" in w.lower() or "cannot find" in w.lower() or "not found" in w.lower()
    ]
    print("\n=== SMOKE TEST SUMMARY ===")
    print(f"screenshots saved to {SHOT_DIR} ({len(list(SHOT_DIR.glob('*.png')))} files)")
    print(f"icons rendered: {len(SVG_ICONS) * 3} combos")
    print(f"qt warnings captured: {len(WARNING_LOG)} (critical: {len(critical_warnings)})")
    for w in critical_warnings[:10]:
        print("  CRITICAL:", w)
    if failures:
        print("FAILURES:")
        for f in failures:
            print("  -", f)
        return 1
    print("ALL SMOKE CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
