"""TGDrop v1.2.0 unified Downloads view.

Ultra-clean hairline cards with painted semantic progress bars, monospace
never-jitter metrics, sliding filter pills, zero-lag in-place row updates
keyed by ``download_id`` (caching thumbnails, status pills, and elided text
so 200ms progress ticks never trigger disk I/O or QSS repolishing),
Play-While-Downloading, themed dialogs, and a calm empty state.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QGuiApplication, QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.config import ConfigManager
from app.core.downloader import DownloadManager
from app.core.stream_server import LocalStreamServer
from app.db import DownloadStore
from app.icons import get_icon, media_type_icon_name
from app.models import DownloadStatus, DownloadTask
from app.ui.components import IconButton, StatusPill
from app.ui.theme import get_tokens
from app.ui.widgets import SegmentedPill, SmoothProgressBar, StyledConfirmDialog
from app.utils import (
    format_bytes,
    format_eta,
    format_friendly_error,
    format_speed,
    is_streamable_media,
    launch_stream_in_player,
    open_file_in_os,
    reveal_in_file_manager,
)

_FILTER_DEFS = (
    ("all", "All"),
    ("active", "Active"),
    ("completed", "Completed"),
    ("failed", "Failed"),
)


class ErrorDetailsDialog(QDialog):
    """Compact themed modal showing full technical error details."""

    def __init__(
        self,
        file_name: str,
        summary: str,
        raw_error: str,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Download Error Details")
        self.setMinimumWidth(480)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(10)

        title = QLabel(file_name)
        title.setObjectName("SectionTitle")
        title.setWordWrap(True)
        lay.addWidget(title)

        sum_lbl = QLabel(summary)
        sum_lbl.setObjectName("ErrorLabel")
        sum_lbl.setWordWrap(True)
        lay.addWidget(sum_lbl)

        box = QPlainTextEdit()
        box.setReadOnly(True)
        box.setPlainText(raw_error or summary)
        box.setFixedHeight(130)
        lay.addWidget(box)

        btns = QHBoxLayout()
        btns.addStretch(1)
        copy_btn = QPushButton("Copy Error")
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.clicked.connect(
            lambda: (
                QGuiApplication.clipboard().setText(raw_error or summary),
                copy_btn.setText("Copied"),
            )
        )
        close_btn = QPushButton("Close")
        close_btn.setObjectName("PrimaryButton")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.accept)
        btns.addWidget(copy_btn)
        btns.addWidget(close_btn)
        lay.addLayout(btns)


class DownloadRowWidget(QFrame):
    """Hairline row for one download task with progress and inline actions."""

    pause_requested = Signal(int)
    resume_requested = Signal(int)
    stream_requested = Signal(int)
    remove_requested = Signal(int, bool)  # download_id, delete_files
    toast_requested = Signal(str, str)  # message, kind

    _STATUS_PILLS = {
        DownloadStatus.DOWNLOADING: ("Downloading", "downloading"),
        DownloadStatus.QUEUED: ("Queued", "queued"),
        DownloadStatus.PAUSED: ("Paused", "paused"),
        DownloadStatus.COMPLETED: ("Completed", "completed"),
        DownloadStatus.FAILED: ("Failed", "failed"),
        DownloadStatus.CANCELLED: ("Cancelled", "cancelled"),
    }

    def __init__(
        self,
        task: DownloadTask,
        *,
        theme_name: str = "dark",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.task = task
        self._theme_name = theme_name
        self._full_name = task.file_name
        self._full_metrics = ""
        self._raw_error = task.error_message
        self._friendly_error = ""

        # Lightweight render caches to avoid disk I/O and QSS repolish on 200ms ticks
        self._thumb_cache_key: tuple[str, str, str] = ("", "", "")
        self._last_status_key: tuple[Optional[DownloadStatus], str] = (None, "")
        self._last_name_elide: tuple[str, int] = ("", -1)
        self._last_chat_elide: tuple[str, int] = ("", -1)
        self._last_metrics_elide: tuple[str, int, DownloadStatus] = ("", -1, task.status)

        self.setObjectName("Card")
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._open_context_menu)

        self._build_ui()
        self.update_task(task)

    def _build_ui(self) -> None:
        t = get_tokens(self._theme_name)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(12)

        # 44x44 rounded thumbnail / type icon square
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(44, 44)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_label.setStyleSheet(
            f"background-color: {t.input_bg}; border: 1px solid {t.border};"
            " border-radius: 10px;"
        )
        layout.addWidget(self.icon_label)

        mid = QVBoxLayout()
        mid.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        self.name_label = QLabel("")
        self.name_label.setStyleSheet("font-weight: 600;")
        self.name_label.setMinimumHeight(22)
        top_row.addWidget(self.name_label, 1)

        self.chat_label = QLabel("")
        self.chat_label.setObjectName("MutedLabel")
        self.chat_label.setMaximumWidth(170)
        top_row.addWidget(self.chat_label)

        self.status_pill = StatusPill("Queued", bg_color=t.input_bg, fg_color=t.text_secondary)
        top_row.addWidget(self.status_pill)
        mid.addLayout(top_row)

        # Painted smooth progress bar - always visible, even at 0% / failed
        self.progress_bar = SmoothProgressBar(theme_name=self._theme_name)
        self.progress_bar.setMinimumWidth(160)
        mid.addWidget(self.progress_bar)

        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(8)
        self.metrics_label = QLabel("")
        self.metrics_label.setObjectName("MetricsLabel")
        self.metrics_label.setMinimumHeight(20)
        self.metrics_label.setMinimumWidth(240)
        metrics_row.addWidget(self.metrics_label, 1)

        self.details_btn = QPushButton("Details")
        self.details_btn.setObjectName("GhostButton")
        self.details_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.details_btn.setVisible(False)
        self.details_btn.clicked.connect(self._open_error_details)
        metrics_row.addWidget(self.details_btn)
        mid.addLayout(metrics_row)

        layout.addLayout(mid, 1)

        # Action icon buttons
        actions = QHBoxLayout()
        actions.setSpacing(4)

        self.stream_btn = IconButton("play_circle", "Play / Stream Now", color=t.accent, fixed_size=32)
        self.stream_btn.clicked.connect(self._on_stream_clicked)
        actions.addWidget(self.stream_btn)

        self.primary_action_btn = IconButton("pause", "Pause", color=t.text, fixed_size=32)
        self.primary_action_btn.clicked.connect(self._on_primary_action)
        actions.addWidget(self.primary_action_btn)

        self.open_file_btn = IconButton("external", "Open File", color=t.text, fixed_size=32)
        self.open_file_btn.clicked.connect(self._on_open_file)
        actions.addWidget(self.open_file_btn)

        self.show_folder_btn = IconButton("folder", "Show in Folder", color=t.text, fixed_size=32)
        self.show_folder_btn.clicked.connect(self._on_show_in_folder)
        actions.addWidget(self.show_folder_btn)

        self.remove_btn = IconButton("trash", "Remove", color=t.text_secondary, fixed_size=32)
        self.remove_btn.clicked.connect(self._on_remove_clicked)
        actions.addWidget(self.remove_btn)

        layout.addLayout(actions)

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        t = get_tokens(theme_name)
        self.icon_label.setStyleSheet(
            f"background-color: {t.input_bg}; border: 1px solid {t.border};"
            " border-radius: 10px;"
        )
        self.stream_btn.set_icon_color(t.accent)
        self.open_file_btn.set_icon_color(t.text)
        self.show_folder_btn.set_icon_color(t.text)
        self.remove_btn.set_icon_color(t.text_secondary)
        self.progress_bar.set_theme(theme_name)
        self.update_task(self.task)

    def _refresh_icon(self) -> None:
        thumb_path = self.task.thumb_path or ""
        media_type = self.task.media_type or ""
        cache_key = (thumb_path, media_type, self._theme_name)
        if cache_key == self._thumb_cache_key:
            return
        self._thumb_cache_key = cache_key

        t = get_tokens(self._theme_name)
        if thumb_path and Path(thumb_path).exists():
            px = QPixmap(thumb_path)
            if not px.isNull():
                self.icon_label.setPixmap(
                    px.scaled(
                        44,
                        44,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                return
        icon_key = media_type_icon_name(media_type)
        self.icon_label.setPixmap(get_icon(icon_key, color=t.text_secondary, size=21).pixmap(21, 21))

    def _apply_elided_texts(self, *, force: bool = False) -> None:
        name_width = max(140, self.name_label.width() - 4)
        name_key = (self._full_name, name_width)
        if force or name_key != self._last_name_elide:
            self._last_name_elide = name_key
            elided_name = self.name_label.fontMetrics().elidedText(
                self._full_name, Qt.TextElideMode.ElideRight, name_width
            )
            self.name_label.setText(elided_name)
            self.name_label.setToolTip(self._full_name)

        chat_width = max(60, self.chat_label.width() - 2)
        chat_key = (self.task.chat_title, chat_width)
        if force or chat_key != self._last_chat_elide:
            self._last_chat_elide = chat_key
            elided_chat = self.chat_label.fontMetrics().elidedText(
                self.task.chat_title, Qt.TextElideMode.ElideRight, chat_width
            )
            self.chat_label.setText(elided_chat)
            self.chat_label.setToolTip(self.task.chat_title)

        metrics_width = max(180, self.metrics_label.width() - 4)
        metrics_key = (self._full_metrics, metrics_width, self.task.status)
        if force or metrics_key != self._last_metrics_elide:
            self._last_metrics_elide = metrics_key
            mode = (
                Qt.TextElideMode.ElideMiddle
                if self.task.status == DownloadStatus.COMPLETED
                else Qt.TextElideMode.ElideRight
            )
            elided_metrics = self.metrics_label.fontMetrics().elidedText(
                self._full_metrics, mode, metrics_width
            )
            self.metrics_label.setText(elided_metrics)
            if self.task.status == DownloadStatus.FAILED and self._raw_error:
                self.metrics_label.setToolTip(self._raw_error)
            else:
                self.metrics_label.setToolTip(self._full_metrics)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        self._apply_elided_texts()

    def update_task(self, task: DownloadTask) -> None:
        self.task = task
        t = get_tokens(self._theme_name)

        self._refresh_icon()
        self._full_name = task.file_name
        self.progress_bar.set_value(task.progress_percent)

        status_key = task.status.value.lower()
        self.progress_bar.set_status(status_key)
        self.progress_bar.set_indeterminate(
            task.status == DownloadStatus.QUEUED
            or (task.status == DownloadStatus.DOWNLOADING and task.progress_percent == 0)
        )

        # Only repolish status pill and action icons when status or theme changes
        state_token = (task.status, self._theme_name)
        if state_token != self._last_status_key:
            self._last_status_key = state_token
            pill_text, pill_kind = self._STATUS_PILLS.get(
                task.status, (task.status.value, "queued")
            )
            pill_colors = {
                "downloading": (t.accent_soft, t.downloading),
                "queued": (t.input_bg, t.text_secondary),
                "paused": (t.warning_soft, t.warning),
                "completed": (t.success_soft, t.success),
                "failed": (t.danger_soft, t.danger),
                "cancelled": (t.input_bg, t.text_secondary),
            }
            bg, fg = pill_colors.get(pill_kind, (t.input_bg, t.text_secondary))
            self.status_pill.setText(pill_text)
            self.status_pill.apply_colors(bg, fg)

            is_completed = task.status == DownloadStatus.COMPLETED
            streamable = is_streamable_media(task.media_type, task.file_name)
            can_stream = streamable and task.status in (
                DownloadStatus.DOWNLOADING,
                DownloadStatus.PAUSED,
                DownloadStatus.QUEUED,
                DownloadStatus.COMPLETED,
            )
            self.stream_btn.setVisible(can_stream)
            self.stream_btn.setToolTip(
                "Play completed media" if is_completed else "Play / Stream while downloading"
            )

            self.open_file_btn.setVisible(is_completed and not can_stream)
            self.show_folder_btn.setVisible(is_completed)
            self.primary_action_btn.setVisible(not is_completed)

            if task.status in (DownloadStatus.DOWNLOADING, DownloadStatus.QUEUED):
                self.primary_action_btn.set_icon_name("pause", t.text)
                self.primary_action_btn.setToolTip("Pause download")
            elif task.status == DownloadStatus.FAILED:
                self.primary_action_btn.set_icon_name("refresh", t.warning)
                self.primary_action_btn.setToolTip("Retry download")
            else:
                self.primary_action_btn.set_icon_name("play", t.accent)
                self.primary_action_btn.setToolTip("Resume download")

        self._raw_error = task.error_message
        self._friendly_error = ""
        show_details = False

        if task.status == DownloadStatus.COMPLETED:
            saved_dir = str(Path(task.final_path or task.save_dir).parent)
            self._full_metrics = f"{format_bytes(task.total_size)}  ·  Saved to {saved_dir}"
        elif task.status == DownloadStatus.FAILED:
            friendly, raw = format_friendly_error(task.error_message)
            self._friendly_error = friendly
            self._raw_error = raw
            self._full_metrics = (
                f"{format_bytes(task.downloaded_bytes)} / {format_bytes(task.total_size)}  ·  {friendly}"
            )
            show_details = bool(raw)
        elif task.status == DownloadStatus.DOWNLOADING:
            parts = [
                f"{format_bytes(task.downloaded_bytes)} / {format_bytes(task.total_size)}",
                format_speed(task.speed_bps),
                f"ETA {format_eta(task.eta_seconds)}",
                f"{task.connections} conn",
            ]
            if task.rate_limit_note:
                parts.append(task.rate_limit_note)
            self._full_metrics = "   ·   ".join(parts)
        elif task.status == DownloadStatus.PAUSED:
            self._full_metrics = (
                f"{format_bytes(task.downloaded_bytes)} / {format_bytes(task.total_size)}  ·  "
                f"{task.progress_percent}% saved"
            )
        else:
            self._full_metrics = f"{format_bytes(task.total_size)}  ·  Waiting in queue"

        self.details_btn.setVisible(show_details)
        self._apply_elided_texts()

    def _open_error_details(self) -> None:
        dlg = ErrorDetailsDialog(
            self.task.file_name,
            self._friendly_error or "Download failed",
            self._raw_error,
            parent=self,
        )
        dlg.exec()

    def _on_stream_clicked(self) -> None:
        if self.task.status == DownloadStatus.COMPLETED:
            self._on_open_file()
        else:
            self.stream_requested.emit(self.task.id)

    def _on_primary_action(self) -> None:
        if self.task.status in (DownloadStatus.DOWNLOADING, DownloadStatus.QUEUED):
            self.pause_requested.emit(self.task.id)
        else:
            self.resume_requested.emit(self.task.id)

    def _on_open_file(self) -> None:
        ok, err = open_file_in_os(self.task.final_path)
        if not ok:
            self.toast_requested.emit(err, "error")

    def _on_show_in_folder(self) -> None:
        target = self.task.final_path or self.task.temp_path or self.task.save_dir
        ok, err = reveal_in_file_manager(target)
        if not ok:
            self.toast_requested.emit(err, "error")

    def _on_remove_clicked(self) -> None:
        if self.task.status == DownloadStatus.COMPLETED:
            dlg = StyledConfirmDialog(
                title="Remove Download",
                message=(
                    f"Remove '{self.task.file_name}' from the downloads list? "
                    "You can also delete the saved file from disk via right-click."
                ),
                confirm_text="Remove from List",
                cancel_text="Cancel",
                destructive=True,
                theme_name=self._theme_name,
                parent=self,
            )
            dlg.exec()
            if dlg.confirmed:
                self.remove_requested.emit(self.task.id, False)
        else:
            self.remove_requested.emit(self.task.id, True)

    def _open_context_menu(self, pos) -> None:
        menu = QMenu(self)
        if is_streamable_media(self.task.media_type, self.task.file_name) and self.task.status in (
            DownloadStatus.DOWNLOADING,
            DownloadStatus.PAUSED,
            DownloadStatus.QUEUED,
            DownloadStatus.COMPLETED,
        ):
            act_play = QAction("Play / Stream Now", self)
            act_play.triggered.connect(self._on_stream_clicked)
            menu.addAction(act_play)

        if self.task.status == DownloadStatus.COMPLETED:
            act_open = QAction("Open File", self)
            act_open.triggered.connect(self._on_open_file)
            menu.addAction(act_open)

            act_folder = QAction("Show in Folder", self)
            act_folder.triggered.connect(self._on_show_in_folder)
            menu.addAction(act_folder)
            menu.addSeparator()

        if self.task.status == DownloadStatus.FAILED and self._raw_error:
            act_err = QAction("View Error Details", self)
            act_err.triggered.connect(self._open_error_details)
            menu.addAction(act_err)
            menu.addSeparator()

        if self.task.source_url:
            act_link = QAction("Copy Link", self)
            act_link.triggered.connect(
                lambda: (
                    QGuiApplication.clipboard().setText(self.task.source_url),
                    self.toast_requested.emit("Copied source link", "info"),
                )
            )
            menu.addAction(act_link)

        path_to_copy = self.task.final_path or self.task.temp_path
        if path_to_copy:
            act_path = QAction("Copy Path", self)
            act_path.triggered.connect(
                lambda: (
                    QGuiApplication.clipboard().setText(path_to_copy),
                    self.toast_requested.emit("Copied file path", "info"),
                )
            )
            menu.addAction(act_path)

        menu.addSeparator()
        act_rm = QAction("Remove from List", self)
        act_rm.triggered.connect(lambda: self.remove_requested.emit(self.task.id, False))
        menu.addAction(act_rm)

        act_del = QAction("Delete File", self)
        act_del.triggered.connect(lambda: self.remove_requested.emit(self.task.id, True))
        menu.addAction(act_del)

        menu.exec(self.mapToGlobal(pos))


class DownloadsWidget(QWidget):
    """Unified Downloads view with sliding filter pills and bulk controls."""

    active_count_changed = Signal(int)
    toast_requested = Signal(str, str)
    go_to_fetch_requested = Signal()

    def __init__(
        self,
        download_manager: DownloadManager,
        store: DownloadStore,
        config_manager: ConfigManager,
        stream_server: LocalStreamServer,
        *,
        theme_name: str = "dark",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.download_manager = download_manager
        self.store = store
        self.config_manager = config_manager
        self.stream_server = stream_server
        self._theme_name = theme_name
        self._filter_mode = "all"
        self._rows: dict[int, DownloadRowWidget] = {}
        self._last_active_count = -1

        self._build_ui()
        self.reload_all()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 20, 28, 18)
        root.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(10)
        title = QLabel("Downloads")
        title.setObjectName("TitleLabel")
        header.addWidget(title)

        self.summary_label = QLabel("")
        self.summary_label.setObjectName("MutedLabel")
        header.addWidget(self.summary_label)
        header.addStretch(1)

        pause_all_btn = QPushButton("Pause All")
        pause_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        pause_all_btn.clicked.connect(lambda: asyncio.create_task(self.download_manager.pause_all()))
        header.addWidget(pause_all_btn)

        resume_all_btn = QPushButton("Resume All")
        resume_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        resume_all_btn.clicked.connect(
            lambda: asyncio.create_task(self.download_manager.resume_all())
        )
        header.addWidget(resume_all_btn)

        clear_btn = QPushButton("Clear Completed")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._on_clear_completed)
        header.addWidget(clear_btn)
        root.addLayout(header)

        # Sliding filter pill bar
        filter_row = QHBoxLayout()
        self.filter_pill = SegmentedPill(
            list(_FILTER_DEFS), current=self._filter_mode, theme_name=self._theme_name
        )
        self.filter_pill.selection_changed.connect(self._set_filter)
        filter_row.addWidget(self.filter_pill)
        filter_row.addStretch(1)
        root.addLayout(filter_row)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.list_host = QWidget()
        self.list_layout = QVBoxLayout(self.list_host)
        self.list_layout.setContentsMargins(0, 2, 4, 0)
        self.list_layout.setSpacing(10)

        self._build_empty_state()

        self.scroll.setWidget(self.list_host)
        root.addWidget(self.scroll, 1)

    def _build_empty_state(self) -> None:
        t = get_tokens(self._theme_name)
        self.empty_widget = QWidget()
        empty_lay = QVBoxLayout(self.empty_widget)
        empty_lay.setContentsMargins(20, 56, 20, 56)
        empty_lay.setSpacing(10)

        icon_lbl = QLabel()
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setPixmap(get_icon("download", color=t.text_muted, size=36).pixmap(36, 36))
        self._empty_icon_lbl = icon_lbl
        empty_lay.addWidget(icon_lbl)

        self.empty_label = QLabel("No downloads yet")
        self.empty_label.setObjectName("SectionTitle")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_lay.addWidget(self.empty_label)

        self.empty_sub = QLabel("Fetch a Telegram post to start downloading media.")
        self.empty_sub.setObjectName("MutedLabel")
        self.empty_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_sub.setWordWrap(True)
        empty_lay.addWidget(self.empty_sub)

        empty_lay.addSpacing(6)
        go_fetch_btn = QPushButton("Go to Fetch")
        go_fetch_btn.setObjectName("PrimaryButton")
        go_fetch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        go_fetch_btn.setFixedWidth(140)
        go_fetch_btn.clicked.connect(self.go_to_fetch_requested.emit)
        empty_lay.addWidget(go_fetch_btn, 0, Qt.AlignmentFlag.AlignHCenter)

        self.list_layout.addWidget(self.empty_widget)
        self.list_layout.addStretch(1)

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self.filter_pill.set_theme(theme_name)
        for row in self._rows.values():
            row.set_theme(theme_name)
        self._refresh_empty_icons()

    def _refresh_empty_icons(self) -> None:
        t = get_tokens(self._theme_name)
        self._empty_icon_lbl.setPixmap(get_icon("download", color=t.text_muted, size=36).pixmap(36, 36))

    def _set_filter(self, mode: str) -> None:
        self._filter_mode = mode
        self._apply_filter_visibility()

    def _matches_filter(self, status: DownloadStatus) -> bool:
        if self._filter_mode == "all":
            return True
        if self._filter_mode == "active":
            return status in (
                DownloadStatus.DOWNLOADING,
                DownloadStatus.QUEUED,
                DownloadStatus.PAUSED,
            )
        if self._filter_mode == "completed":
            return status == DownloadStatus.COMPLETED
        if self._filter_mode == "failed":
            return status in (DownloadStatus.FAILED, DownloadStatus.CANCELLED)
        return True

    def _apply_filter_visibility(self) -> None:
        visible_any = False
        for row in self._rows.values():
            show = self._matches_filter(row.task.status)
            row.setVisible(show)
            if show:
                visible_any = True
        # setVisible() is a cheap internal no-op when unchanged; never guard on
        # isVisible() here because it reports False while the parent is hidden,
        # which would leak the empty state onto the first paint (seen offscreen).
        self.empty_widget.setVisible(not visible_any)

    def reload_all(self) -> None:
        for row in list(self._rows.values()):
            row.setParent(None)
            row.deleteLater()
        self._rows.clear()

        tasks = self.download_manager.list_tasks()
        for task in tasks:
            self._insert_row(task)
        self._apply_filter_visibility()
        self._emit_active_count()

    def _insert_row(self, task: DownloadTask) -> DownloadRowWidget:
        row = DownloadRowWidget(task, theme_name=self._theme_name)
        row.pause_requested.connect(
            lambda did: asyncio.create_task(self.download_manager.pause_download(did))
        )
        row.resume_requested.connect(
            lambda did: asyncio.create_task(self.download_manager.resume_download(did))
        )
        row.stream_requested.connect(
            lambda did: asyncio.create_task(self._start_streaming(did))
        )
        row.remove_requested.connect(self._on_remove_row)
        row.toast_requested.connect(self.toast_requested.emit)
        self._rows[task.id] = row
        self.list_layout.insertWidget(0, row)
        return row

    async def _start_streaming(self, download_id: int) -> None:
        task = self.store.get_download(download_id)
        if task is None:
            return
        if task.status == DownloadStatus.COMPLETED:
            ok, err = open_file_in_os(task.final_path)
            if not ok:
                self.toast_requested.emit(err, "error")
            return

        if not self.stream_server.is_running:
            await self.stream_server.start()

        if task.status == DownloadStatus.PAUSED:
            self.toast_requested.emit("Resuming download to stream...", "info")
            await self.download_manager.resume_download(download_id)
        elif task.downloaded_bytes == 0:
            self.toast_requested.emit("Buffering start of video...", "info")

        self.download_manager.activate_streaming_mode(download_id)
        s_url = self.stream_server.stream_url(download_id, task.file_name)
        w_url = self.stream_server.watch_url(download_id)
        ok, msg, kind = launch_stream_in_player(
            s_url,
            w_url,
            task.file_name,
            custom_player_path=self.config_manager.settings.custom_player_path,
        )
        if msg:
            self.toast_requested.emit(msg, kind if ok else "error")

    def on_task_updated(self, task: DownloadTask) -> None:
        row = self._rows.get(task.id)
        if row is None:
            row = self._insert_row(task)
            status_changed = True
        else:
            status_changed = row.task.status != task.status
            row.update_task(task)
        if status_changed:
            show = self._matches_filter(task.status)
            row.setVisible(show)
            any_vis = any(self._matches_filter(r.task.status) for r in self._rows.values())
            self.empty_widget.setVisible(not any_vis)
        self._emit_active_count()

    def _on_remove_row(self, download_id: int, delete_files: bool) -> None:
        asyncio.create_task(self._do_remove(download_id, delete_files))

    async def _do_remove(self, download_id: int, delete_files: bool) -> None:
        await self.download_manager.remove_download(download_id, delete_files=delete_files)
        row = self._rows.pop(download_id, None)
        if row is not None:
            row.setParent(None)
            row.deleteLater()
        self._apply_filter_visibility()
        self._emit_active_count()

    def _on_clear_completed(self) -> None:
        removed = self.store.clear_completed()
        if removed > 0:
            self.reload_all()
            self.toast_requested.emit(f"Cleared {removed} completed download(s)", "info")

    def _emit_active_count(self) -> None:
        count = sum(
            1
            for r in self._rows.values()
            if r.task.status in (DownloadStatus.DOWNLOADING, DownloadStatus.QUEUED)
        )
        active_speed = sum(
            r.task.speed_bps
            for r in self._rows.values()
            if r.task.status == DownloadStatus.DOWNLOADING
        )
        new_summary = f"{count} active  ·  {format_speed(active_speed)}" if count > 0 else ""
        if self.summary_label.text() != new_summary:
            self.summary_label.setText(new_summary)
        if count != self._last_active_count:
            self._last_active_count = count
            self.active_count_changed.emit(count)
