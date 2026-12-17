"""Unified Downloads tab with semantic progress bars, Play-While-Downloading, and friendly errors."""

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
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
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
from app.ui.theme import get_palette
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


class ErrorDetailsDialog(QDialog):
    """Compact modal showing full technical error details with a one-click Copy Error button."""

    def __init__(
        self,
        file_name: str,
        summary: str,
        raw_error: str,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Download Error Details")
        self.setMinimumWidth(460)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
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
        close_btn.clicked.connect(self.accept)
        btns.addWidget(copy_btn)
        btns.addWidget(close_btn)
        lay.addLayout(btns)


class DownloadRowWidget(QFrame):
    """Visual row representing a single download task with progress, play/stream, and actions."""

    pause_requested = Signal(int)
    resume_requested = Signal(int)
    stream_requested = Signal(int)
    remove_requested = Signal(int, bool)  # download_id, delete_files
    toast_requested = Signal(str, str)  # message, kind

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
        self.setObjectName("Card")
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._open_context_menu)

        self._build_ui()
        self.update_task(task)

    def _build_ui(self) -> None:
        p = get_palette(self._theme_name)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(12)

        # Icon / thumbnail
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(46, 46)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_label.setStyleSheet(
            f"background-color: {p.input_bg}; border-radius: 8px;"
        )
        layout.addWidget(self.icon_label)

        # Middle progress & metadata column
        mid = QVBoxLayout()
        mid.setSpacing(7)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        self.name_label = QLabel("")
        self.name_label.setStyleSheet("font-weight: 600; padding-top: 2px; padding-bottom: 2px;")
        self.name_label.setMinimumHeight(22)
        top_row.addWidget(self.name_label, 1)

        self.chat_label = QLabel("")
        self.chat_label.setObjectName("MutedLabel")
        top_row.addWidget(self.chat_label)

        self.status_pill = StatusPill("QUEUED")
        top_row.addWidget(self.status_pill)
        mid.addLayout(top_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(6)
        mid.addWidget(self.progress_bar)

        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(8)
        self.metrics_label = QLabel("")
        self.metrics_label.setObjectName("MutedLabel")
        self.metrics_label.setMinimumHeight(20)
        metrics_row.addWidget(self.metrics_label, 1)

        self.details_btn = QPushButton("Details")
        self.details_btn.setObjectName("GhostButton")
        self.details_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.details_btn.setStyleSheet("padding: 1px 6px; font-size: 11px;")
        self.details_btn.setVisible(False)
        self.details_btn.clicked.connect(self._open_error_details)
        metrics_row.addWidget(self.details_btn)
        mid.addLayout(metrics_row)

        layout.addLayout(mid, 1)

        # Action icon buttons
        actions = QHBoxLayout()
        actions.setSpacing(6)

        self.stream_btn = IconButton("play_circle", "Play / Stream Now", color=p.accent)
        self.stream_btn.clicked.connect(self._on_stream_clicked)
        actions.addWidget(self.stream_btn)

        self.primary_action_btn = IconButton("pause", "Pause", color=p.text)
        self.primary_action_btn.clicked.connect(self._on_primary_action)
        actions.addWidget(self.primary_action_btn)

        self.open_file_btn = IconButton("external", "Open File", color=p.accent)
        self.open_file_btn.clicked.connect(self._on_open_file)
        actions.addWidget(self.open_file_btn)

        self.show_folder_btn = IconButton("folder", "Show in Folder", color=p.text)
        self.show_folder_btn.clicked.connect(self._on_show_in_folder)
        actions.addWidget(self.show_folder_btn)

        self.remove_btn = IconButton("trash", "Remove", color=p.text_secondary)
        self.remove_btn.clicked.connect(self._on_remove_clicked)
        actions.addWidget(self.remove_btn)

        layout.addLayout(actions)

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        p = get_palette(theme_name)
        self.icon_label.setStyleSheet(
            f"background-color: {p.input_bg}; border-radius: 8px;"
        )
        self.stream_btn.set_icon_color(p.accent)
        self.open_file_btn.set_icon_color(p.accent)
        self.show_folder_btn.set_icon_color(p.text)
        self.remove_btn.set_icon_color(p.text_secondary)
        self.update_task(self.task)

    def _refresh_icon(self) -> None:
        p = get_palette(self._theme_name)
        if self.task.thumb_path and Path(self.task.thumb_path).exists():
            px = QPixmap(self.task.thumb_path)
            if not px.isNull():
                self.icon_label.setPixmap(
                    px.scaled(
                        46,
                        46,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                return
        icon_key = media_type_icon_name(self.task.media_type)
        self.icon_label.setPixmap(get_icon(icon_key, color=p.accent, size=22).pixmap(22, 22))

    def _apply_elided_texts(self) -> None:
        name_width = max(140, self.name_label.width() - 4)
        elided_name = self.name_label.fontMetrics().elidedText(
            self._full_name, Qt.TextElideMode.ElideRight, name_width
        )
        self.name_label.setText(elided_name)
        self.name_label.setToolTip(self._full_name)

        metrics_width = max(180, self.metrics_label.width() - 4)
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

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._apply_elided_texts()

    def update_task(self, task: DownloadTask) -> None:
        self.task = task
        p = get_palette(self._theme_name)

        self._refresh_icon()
        self._full_name = task.file_name
        self.chat_label.setText(task.chat_title)
        self.progress_bar.setValue(task.progress_percent)

        # Apply semantic status property to progress bar and repolish cleanly
        status_key = task.status.value.lower()
        if self.progress_bar.property("status") != status_key:
            self.progress_bar.setProperty("status", status_key)
            self.progress_bar.style().unpolish(self.progress_bar)
            self.progress_bar.style().polish(self.progress_bar)

        status_styles = {
            DownloadStatus.DOWNLOADING: ("Downloading", p.nav_active_bg, p.accent),
            DownloadStatus.QUEUED: ("Queued", p.pill_bg, p.text_secondary),
            DownloadStatus.PAUSED: ("Paused", p.pill_bg, p.warning),
            DownloadStatus.COMPLETED: (
                "Completed",
                "#183524" if self._theme_name == "dark" else "#E6F7EA",
                p.success,
            ),
            DownloadStatus.FAILED: (
                "Failed",
                "#3B1F22" if self._theme_name == "dark" else "#FDECEC",
                p.danger,
            ),
            DownloadStatus.CANCELLED: ("Cancelled", p.pill_bg, p.text_secondary),
        }
        pill_text, bg, fg = status_styles.get(
            task.status, (task.status.value, p.pill_bg, p.text_secondary)
        )
        self.status_pill.setText(pill_text)
        self.status_pill.apply_colors(bg, fg)

        self._raw_error = task.error_message
        self._friendly_error = ""
        show_details = False

        if task.status == DownloadStatus.COMPLETED:
            saved_dir = str(Path(task.final_path or task.save_dir).parent)
            self._full_metrics = f"{format_bytes(task.total_size)}  •  Saved to {saved_dir}"
        elif task.status == DownloadStatus.FAILED:
            friendly, raw = format_friendly_error(task.error_message)
            self._friendly_error = friendly
            self._raw_error = raw
            self._full_metrics = (
                f"{format_bytes(task.downloaded_bytes)} / {format_bytes(task.total_size)}  •  {friendly}"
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
            self._full_metrics = "  •  ".join(parts)
        elif task.status == DownloadStatus.PAUSED:
            self._full_metrics = (
                f"{format_bytes(task.downloaded_bytes)} / {format_bytes(task.total_size)}  •  "
                f"{task.progress_percent}% saved"
            )
        else:
            self._full_metrics = f"{format_bytes(task.total_size)}  •  Waiting in queue"

        self.details_btn.setVisible(show_details)
        self._apply_elided_texts()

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
            self.primary_action_btn.set_icon_name("pause", p.text)
            self.primary_action_btn.setToolTip("Pause download")
        elif task.status == DownloadStatus.FAILED:
            self.primary_action_btn.set_icon_name("refresh", p.warning)
            self.primary_action_btn.setToolTip("Retry download")
        else:
            self.primary_action_btn.set_icon_name("play", p.accent)
            self.primary_action_btn.setToolTip("Resume download")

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
            msg = QMessageBox(self)
            msg.setWindowTitle("Remove Download")
            msg.setText(f"Remove '{self.task.file_name}' from the downloads list?")
            remove_only = msg.addButton("Remove from List", QMessageBox.ButtonRole.AcceptRole)
            delete_disk = msg.addButton("Delete File", QMessageBox.ButtonRole.DestructiveRole)
            msg.addButton(QMessageBox.StandardButton.Cancel)
            msg.exec()
            clicked = msg.clickedButton()
            if clicked == remove_only:
                self.remove_requested.emit(self.task.id, False)
            elif clicked == delete_disk:
                self.remove_requested.emit(self.task.id, True)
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
    """Unified Downloads view with filter chips, Play-While-Downloading, and bulk controls."""

    active_count_changed = Signal(int)
    toast_requested = Signal(str, str)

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

        self._build_ui()
        self.reload_all()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)

        header = QHBoxLayout()
        title = QLabel("Downloads")
        title.setObjectName("TitleLabel")
        header.addWidget(title)
        header.addStretch(1)

        pause_all_btn = QPushButton("Pause All")
        pause_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        pause_all_btn.clicked.connect(lambda: asyncio.create_task(self.download_manager.pause_all()))
        header.addWidget(pause_all_btn)

        resume_all_btn = QPushButton("Resume All")
        resume_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        resume_all_btn.clicked.connect(lambda: asyncio.create_task(self.download_manager.resume_all()))
        header.addWidget(resume_all_btn)

        clear_btn = QPushButton("Clear Completed")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._on_clear_completed)
        header.addWidget(clear_btn)
        root.addLayout(header)

        chips_row = QHBoxLayout()
        chips_row.setSpacing(8)
        self._filter_buttons: dict[str, QPushButton] = {}
        for key, label in (
            ("all", "All"),
            ("active", "Active"),
            ("completed", "Completed"),
            ("failed", "Failed"),
        ):
            btn = QPushButton(label)
            btn.setObjectName("FilterChip")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setProperty("active", key == self._filter_mode)
            btn.clicked.connect(lambda _=False, k=key: self._set_filter(k))
            chips_row.addWidget(btn)
            self._filter_buttons[key] = btn
        chips_row.addStretch(1)
        root.addLayout(chips_row)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.list_host = QWidget()
        self.list_layout = QVBoxLayout(self.list_host)
        self.list_layout.setContentsMargins(0, 0, 4, 0)
        self.list_layout.setSpacing(10)

        self.empty_label = QLabel("No downloads yet. Fetch a Telegram post to start downloading.")
        self.empty_label.setObjectName("MutedLabel")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setContentsMargins(20, 48, 20, 48)
        self.list_layout.addWidget(self.empty_label)
        self.list_layout.addStretch(1)

        self.scroll.setWidget(self.list_host)
        root.addWidget(self.scroll, 1)

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        for row in self._rows.values():
            row.set_theme(theme_name)

    def _set_filter(self, mode: str) -> None:
        self._filter_mode = mode
        for key, btn in self._filter_buttons.items():
            btn.setProperty("active", key == mode)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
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
        self.empty_label.setVisible(not visible_any)

    def reload_all(self) -> None:
        for row in list(self._rows.values()):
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
        else:
            row.update_task(task)
        self._apply_filter_visibility()
        self._emit_active_count()

    def _on_remove_row(self, download_id: int, delete_files: bool) -> None:
        asyncio.create_task(self._do_remove(download_id, delete_files))

    async def _do_remove(self, download_id: int, delete_files: bool) -> None:
        await self.download_manager.remove_download(download_id, delete_files=delete_files)
        row = self._rows.pop(download_id, None)
        if row is not None:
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
        self.active_count_changed.emit(count)
