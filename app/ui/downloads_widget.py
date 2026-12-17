"""Unified Downloads tab: Active, Queued, Paused, Failed, and Completed tasks."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.core.downloader import DownloadManager
from app.db import DownloadStore
from app.icons import get_icon, media_type_icon_name
from app.models import DownloadStatus, DownloadTask
from app.ui.components import IconButton, StatusPill
from app.ui.theme import get_palette
from app.utils import (
    format_bytes,
    format_eta,
    format_speed,
    open_file_in_os,
    reveal_in_file_manager,
)


class DownloadRowWidget(QFrame):
    """Visual row representing a single download task with progress, speed, and actions."""

    pause_requested = Signal(int)
    resume_requested = Signal(int)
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
        self.icon_label.setFixedSize(44, 44)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_label.setStyleSheet(
            f"background-color: {p.input_bg}; border-radius: 8px;"
        )
        layout.addWidget(self.icon_label)

        # Middle progress & metadata column
        mid = QVBoxLayout()
        mid.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        self.name_label = QLabel("")
        self.name_label.setStyleSheet("font-weight: 600;")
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
        self.progress_bar.setFixedHeight(8)
        mid.addWidget(self.progress_bar)

        self.metrics_label = QLabel("")
        self.metrics_label.setObjectName("MutedLabel")
        mid.addWidget(self.metrics_label)

        layout.addLayout(mid, 1)

        # Action icon buttons
        actions = QHBoxLayout()
        actions.setSpacing(6)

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
                        44,
                        44,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                return
        icon_key = media_type_icon_name(self.task.media_type)
        self.icon_label.setPixmap(get_icon(icon_key, color=p.accent, size=22).pixmap(22, 22))

    def update_task(self, task: DownloadTask) -> None:
        self.task = task
        p = get_palette(self._theme_name)

        self._refresh_icon()
        self.name_label.setText(task.file_name)
        self.chat_label.setText(task.chat_title)
        self.progress_bar.setValue(task.progress_percent)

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

        # Build metrics line
        if task.status == DownloadStatus.COMPLETED:
            metrics = f"{format_bytes(task.total_size)}  •  Saved to {Path(task.final_path or task.save_dir).parent}"
        elif task.status == DownloadStatus.FAILED:
            err = task.error_message or "Download failed"
            metrics = f"{format_bytes(task.downloaded_bytes)} / {format_bytes(task.total_size)}  •  {err}"
        elif task.status == DownloadStatus.DOWNLOADING:
            parts = [
                f"{format_bytes(task.downloaded_bytes)} / {format_bytes(task.total_size)}",
                format_speed(task.speed_bps),
                f"ETA {format_eta(task.eta_seconds)}",
                f"{task.connections} conn",
            ]
            if task.rate_limit_note:
                parts.append(task.rate_limit_note)
            metrics = "  •  ".join(parts)
        elif task.status == DownloadStatus.PAUSED:
            metrics = (
                f"{format_bytes(task.downloaded_bytes)} / {format_bytes(task.total_size)}  •  "
                f"{task.progress_percent}% saved"
            )
        else:
            metrics = f"{format_bytes(task.total_size)}  •  Waiting in queue"

        self.metrics_label.setText(metrics)

        # Toggle buttons based on state
        is_completed = task.status == DownloadStatus.COMPLETED
        self.open_file_btn.setVisible(is_completed)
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
        if self.task.status == DownloadStatus.COMPLETED:
            act_open = QAction("Open File", self)
            act_open.triggered.connect(self._on_open_file)
            menu.addAction(act_open)

            act_folder = QAction("Show in Folder", self)
            act_folder.triggered.connect(self._on_show_in_folder)
            menu.addAction(act_folder)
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
    """Unified Downloads view with filter chips and bulk controls."""

    active_count_changed = Signal(int)
    toast_requested = Signal(str, str)

    def __init__(
        self,
        download_manager: DownloadManager,
        store: DownloadStore,
        *,
        theme_name: str = "dark",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.download_manager = download_manager
        self.store = store
        self._theme_name = theme_name
        self._filter_mode = "all"  # all | active | completed | failed
        self._rows: dict[int, DownloadRowWidget] = {}

        self._build_ui()
        self.reload_all()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)

        # Header + bulk controls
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

        # Filter chips row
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

        # Scroll area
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
        row.remove_requested.connect(self._on_remove_row)
        row.toast_requested.connect(self.toast_requested.emit)
        self._rows[task.id] = row
        # Insert at top (index 0, above empty_label and stretch)
        self.list_layout.insertWidget(0, row)
        return row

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
