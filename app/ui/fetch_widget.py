"""Fetch tab: Telegram link bar, Post/Album Preview card, Caption actions, and Media selection."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.config import ConfigManager
from app.constants import MAX_CONNECTIONS, MIN_CONNECTIONS
from app.core.downloader import DownloadManager
from app.core.post_fetcher import PostFetcher, PostFetchError
from app.core.tg_client import TGClientManager
from app.db import DownloadStore
from app.icons import get_icon, media_type_icon_name
from app.models import MediaItem, PostItem
from app.ui.components import IconButton, StatusPill
from app.ui.theme import get_palette
from app.utils import format_bytes, format_duration, sanitize_filename


class MediaItemRow(QFrame):
    """Single media item card inside a fetched post or album."""

    download_clicked = Signal(object)  # MediaItem

    def __init__(
        self,
        item: MediaItem,
        *,
        theme_name: str = "dark",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.item = item
        self._theme_name = theme_name
        self.setObjectName("SubCard")

        p = get_palette(theme_name)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(12)

        self.checkbox = QCheckBox()
        self.checkbox.setChecked(True)
        layout.addWidget(self.checkbox)

        # Thumbnail or crisp SVG file-type icon
        self.thumb_label = QLabel()
        self.thumb_label.setFixedSize(56, 56)
        self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb_label.setStyleSheet(
            f"background-color: {p.input_bg}; border-radius: 8px;"
        )
        self._load_thumb(p.accent)
        layout.addWidget(self.thumb_label)

        # File info column
        info_col = QVBoxLayout()
        info_col.setSpacing(4)

        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        self.name_label = QLabel(item.file_name)
        self.name_label.setStyleSheet("font-weight: 600;")
        self.name_label.setWordWrap(True)
        name_row.addWidget(self.name_label, 1)

        type_pill = StatusPill(
            item.media_type.value.replace("_", " ").upper(),
            bg_color=p.pill_bg,
            fg_color=p.accent,
        )
        name_row.addWidget(type_pill)
        info_col.addLayout(name_row)

        meta_parts: list[str] = []
        if item.file_size > 0:
            meta_parts.append(format_bytes(item.file_size))
        else:
            meta_parts.append("Size pending")
        if item.duration is not None and item.duration > 0:
            meta_parts.append(format_duration(item.duration))
        if item.width and item.height:
            meta_parts.append(f"{item.width}x{item.height}")
        if item.mime_type:
            meta_parts.append(item.mime_type)

        meta_label = QLabel("  •  ".join(meta_parts))
        meta_label.setObjectName("MutedLabel")
        info_col.addWidget(meta_label)
        layout.addLayout(info_col, 1)

        self.download_btn = QPushButton("Download")
        self.download_btn.setObjectName("PrimaryButton")
        self.download_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.download_btn.setIcon(get_icon("download", color="#FFFFFF", size=15))
        self.download_btn.setIconSize(QSize(15, 15))
        self.download_btn.clicked.connect(lambda: self.download_clicked.emit(self.item))
        layout.addWidget(self.download_btn)

    def _load_thumb(self, fallback_color: str) -> None:
        if self.item.thumb_path and Path(self.item.thumb_path).exists():
            px = QPixmap(self.item.thumb_path)
            if not px.isNull():
                scaled = px.scaled(
                    56,
                    56,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self.thumb_label.setPixmap(scaled)
                return
        icon_key = media_type_icon_name(self.item.media_type.value)
        icon = get_icon(icon_key, color=fallback_color, size=24)
        self.thumb_label.setPixmap(icon.pixmap(24, 24))


class FetchWidget(QWidget):
    """Main Fetch tab for pasting Telegram links, previewing posts/albums, and queueing downloads."""

    toast_requested = Signal(str, str, str)  # message, kind, action_code
    switch_to_downloads = Signal()

    def __init__(
        self,
        tg_manager: TGClientManager,
        post_fetcher: PostFetcher,
        download_manager: DownloadManager,
        store: DownloadStore,
        config_manager: ConfigManager,
        *,
        theme_name: str = "dark",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.tg_manager = tg_manager
        self.post_fetcher = post_fetcher
        self.download_manager = download_manager
        self.store = store
        self.config_manager = config_manager
        self._theme_name = theme_name
        self._current_post: Optional[PostItem] = None
        self._media_rows: list[MediaItemRow] = []

        self._build_ui()

    def _build_ui(self) -> None:
        p = get_palette(self._theme_name)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(16)

        # Top header
        header = QVBoxLayout()
        header.setSpacing(4)
        title = QLabel("Fetch Telegram Post")
        title.setObjectName("TitleLabel")
        subtitle = QLabel(
            "Paste any public, private, topic, or album link to inspect captions and download media."
        )
        subtitle.setObjectName("MutedLabel")
        header.addWidget(title)
        header.addWidget(subtitle)
        root.addLayout(header)

        # Link bar card
        bar_card = QFrame()
        bar_card.setObjectName("Card")
        bar_layout = QHBoxLayout(bar_card)
        bar_layout.setContentsMargins(14, 12, 14, 12)
        bar_layout.setSpacing(10)

        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Paste Telegram post link (t.me/... or tg://privatepost?...)")
        self.url_input.returnPressed.connect(lambda: self._trigger_fetch(False))
        bar_layout.addWidget(self.url_input, 1)

        self.paste_btn = IconButton("paste", "Paste link from clipboard", color=p.text_secondary)
        self.paste_btn.clicked.connect(self._on_paste)
        bar_layout.addWidget(self.paste_btn)

        self.fetch_btn = QPushButton("Fetch")
        self.fetch_btn.setObjectName("PrimaryButton")
        self.fetch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fetch_btn.setIcon(get_icon("search", color="#FFFFFF", size=16))
        self.fetch_btn.setIconSize(QSize(16, 16))
        self.fetch_btn.setMinimumWidth(104)
        self.fetch_btn.clicked.connect(lambda: self._trigger_fetch(False))
        bar_layout.addWidget(self.fetch_btn)

        root.addWidget(bar_card)

        # Status / error feedback banner
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setVisible(False)
        root.addWidget(self.status_label)

        # Scrollable preview container
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.preview_host = QWidget()
        self.preview_layout = QVBoxLayout(self.preview_host)
        self.preview_layout.setContentsMargins(0, 0, 4, 0)
        self.preview_layout.setSpacing(14)

        self._render_empty_state()

        self.scroll.setWidget(self.preview_host)
        root.addWidget(self.scroll, 1)

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        p = get_palette(theme_name)
        self.paste_btn.set_icon_color(p.text_secondary)
        if self._current_post is not None:
            self._render_post(self._current_post)

    def _clear_preview(self) -> None:
        self._media_rows.clear()
        while self.preview_layout.count():
            child = self.preview_layout.takeAt(0)
            widget = child.widget()
            if widget is not None:
                widget.deleteLater()

    def _render_empty_state(self) -> None:
        self._clear_preview()
        p = get_palette(self._theme_name)
        empty = QFrame()
        empty.setObjectName("Card")
        lay = QVBoxLayout(empty)
        lay.setContentsMargins(28, 42, 28, 42)
        lay.setSpacing(10)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        icon_lbl = QLabel()
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setPixmap(get_icon("link", color=p.accent, size=34).pixmap(34, 34))
        lay.addWidget(icon_lbl)

        h = QLabel("Ready to inspect a Telegram post")
        h.setObjectName("SectionTitle")
        h.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(h)

        desc = QLabel(
            "Supports public channels (t.me/channel/123), private groups (t.me/c/...), "
            "topics, albums, protected posts, and text-only messages."
        )
        desc.setObjectName("MutedLabel")
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setWordWrap(True)
        lay.addWidget(desc)

        self.preview_layout.addWidget(empty)
        self.preview_layout.addStretch(1)

    def _on_paste(self) -> None:
        cb = QGuiApplication.clipboard()
        text = (cb.text() or "").strip()
        if text:
            self.url_input.setText(text)
            self.url_input.setFocus()

    def _set_status(self, message: str, *, is_error: bool = False) -> None:
        if not message:
            self.status_label.setVisible(False)
            return
        self.status_label.setObjectName("ErrorLabel" if is_error else "MutedLabel")
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)
        self.status_label.setText(message)
        self.status_label.setVisible(True)

    def _trigger_fetch(self, force_full_album: bool) -> None:
        asyncio.create_task(self._do_fetch(force_full_album=force_full_album))

    async def _do_fetch(self, *, force_full_album: bool = False) -> None:
        raw_url = self.url_input.text().strip()
        if not raw_url:
            self._set_status("Paste a Telegram post link first.", is_error=True)
            return

        self.fetch_btn.setEnabled(False)
        self.fetch_btn.setText("Fetching...")
        self._set_status("Resolving Telegram post and metadata...", is_error=False)

        try:
            client = await self.tg_manager.ensure_connected()
            post = await self.post_fetcher.fetch_post(
                client, raw_url, force_full_album=force_full_album
            )
            self._current_post = post
            self.store.record_recent_link(post.source_url, post.chat_title)
            self._set_status("")
            self._render_post(post)
        except PostFetchError as exc:
            self._set_status(str(exc), is_error=True)
        except Exception as exc:
            self._set_status(f"Unexpected error: {exc}", is_error=True)
        finally:
            self.fetch_btn.setEnabled(True)
            self.fetch_btn.setText("Fetch")

    def _render_post(self, post: PostItem) -> None:
        self._clear_preview()
        p = get_palette(self._theme_name)

        # Post header + metadata card
        card = QFrame()
        card.setObjectName("Card")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(18, 16, 18, 16)
        c_lay.setSpacing(12)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        title_lbl = QLabel(post.chat_title)
        title_lbl.setObjectName("SectionTitle")
        top_row.addWidget(title_lbl)

        if post.is_protected:
            prot_pill = StatusPill(
                "Protected",
                bg_color="#3B2B1B" if self._theme_name == "dark" else "#FFF3DF",
                fg_color=p.warning,
            )
            top_row.addWidget(prot_pill)

        if post.is_album:
            alb_pill = StatusPill(
                f"Album ({len(post.media_items)} items)",
                bg_color=p.pill_bg,
                fg_color=p.accent,
            )
            top_row.addWidget(alb_pill)

        top_row.addStretch(1)

        date_str = post.date.strftime("%Y-%m-%d %H:%M UTC") if post.date else "Unknown date"
        meta_lbl = QLabel(f"Post #{post.primary_msg_id}  •  {date_str}")
        meta_lbl.setObjectName("MutedLabel")
        top_row.addWidget(meta_lbl)
        c_lay.addLayout(top_row)

        # Offer full album fetch when ?single query parameter was present
        if post.single_forced:
            single_bar = QHBoxLayout()
            single_note = QLabel("This link requested a single item (?single) from an album.")
            single_note.setObjectName("WarningLabel")
            fetch_alb_btn = QPushButton("Fetch Full Album")
            fetch_alb_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            fetch_alb_btn.clicked.connect(lambda: self._trigger_fetch(True))
            single_bar.addWidget(single_note, 1)
            single_bar.addWidget(fetch_alb_btn)
            c_lay.addLayout(single_bar)

        # Caption / text box
        if post.caption:
            cap_header = QHBoxLayout()
            cap_lbl = QLabel("Post Text / Caption")
            cap_lbl.setObjectName("MutedLabel")
            cap_header.addWidget(cap_lbl)
            cap_header.addStretch(1)

            copy_btn = QPushButton("Copy Caption")
            copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            copy_btn.setIcon(get_icon("copy", color=p.text, size=14))
            copy_btn.setIconSize(QSize(14, 14))
            copy_btn.clicked.connect(lambda: self._copy_caption(post.caption, copy_btn))
            cap_header.addWidget(copy_btn)

            save_txt_btn = QPushButton("Save .txt")
            save_txt_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            save_txt_btn.setIcon(get_icon("save", color=p.text, size=14))
            save_txt_btn.setIconSize(QSize(14, 14))
            save_txt_btn.clicked.connect(lambda: self._save_caption_txt(post))
            cap_header.addWidget(save_txt_btn)
            c_lay.addLayout(cap_header)

            caption_box = QPlainTextEdit()
            caption_box.setReadOnly(True)
            caption_box.setPlainText(post.caption)
            line_count = min(10, max(3, post.caption.count("\n") + 2))
            caption_box.setFixedHeight(min(220, line_count * 22 + 18))
            c_lay.addWidget(caption_box)
        elif not post.has_media:
            no_text = QLabel("This post has no downloadable media or caption text.")
            no_text.setObjectName("MutedLabel")
            c_lay.addWidget(no_text)

        # Media toolbar + list
        if post.has_media:
            toolbar = QHBoxLayout()
            toolbar.setSpacing(10)

            sel_all_btn = QPushButton("Select All")
            sel_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            sel_all_btn.clicked.connect(lambda: self._set_all_selected(True))
            toolbar.addWidget(sel_all_btn)

            clear_sel_btn = QPushButton("Clear")
            clear_sel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            clear_sel_btn.clicked.connect(lambda: self._set_all_selected(False))
            toolbar.addWidget(clear_sel_btn)

            toolbar.addStretch(1)

            conn_lbl = QLabel("Connections:")
            conn_lbl.setObjectName("MutedLabel")
            toolbar.addWidget(conn_lbl)

            self.conn_combo = QComboBox()
            for n in range(MIN_CONNECTIONS, MAX_CONNECTIONS + 1):
                self.conn_combo.addItem(f"{n} conn", n)
            default_idx = self.conn_combo.findData(
                self.config_manager.settings.connections_per_file
            )
            if default_idx >= 0:
                self.conn_combo.setCurrentIndex(default_idx)
            toolbar.addWidget(self.conn_combo)

            dl_selected_btn = QPushButton(
                f"Download Selected ({format_bytes(post.total_size)})"
                if post.total_size > 0
                else "Download Selected"
            )
            dl_selected_btn.setObjectName("PrimaryButton")
            dl_selected_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            dl_selected_btn.setIcon(get_icon("download", color="#FFFFFF", size=15))
            dl_selected_btn.setIconSize(QSize(15, 15))
            dl_selected_btn.clicked.connect(self._download_selected)
            toolbar.addWidget(dl_selected_btn)

            c_lay.addLayout(toolbar)

            for media in post.media_items:
                row = MediaItemRow(media, theme_name=self._theme_name)
                row.download_clicked.connect(self._download_single)
                self._media_rows.append(row)
                c_lay.addWidget(row)

        self.preview_layout.addWidget(card)
        self.preview_layout.addStretch(1)

    def _set_all_selected(self, checked: bool) -> None:
        for row in self._media_rows:
            row.checkbox.setChecked(checked)

    def _selected_connections(self) -> int:
        combo = getattr(self, "conn_combo", None)
        if combo is not None:
            data = combo.currentData()
            if isinstance(data, int):
                return data
        return self.config_manager.settings.connections_per_file

    def _copy_caption(self, text: str, btn: QPushButton) -> None:
        QGuiApplication.clipboard().setText(text)
        orig_text = btn.text()
        btn.setText("Copied")
        QTimer.singleShot(1500, lambda: btn.setText(orig_text))

    def _save_caption_txt(self, post: PostItem) -> None:
        default_dir = self.config_manager.get_download_dir()
        suggested = sanitize_filename(f"{post.chat_title}_post_{post.primary_msg_id}.txt")
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Caption as Text",
            str(default_dir / suggested),
            "Text Files (*.txt);;All Files (*)",
        )
        if not file_path:
            return
        try:
            Path(file_path).write_text(post.caption, encoding="utf-8")
            self.toast_requested.emit(f"Saved caption to {Path(file_path).name}", "success", "")
        except OSError as exc:
            self.toast_requested.emit(f"Could not save caption: {exc}", "error", "")

    def _download_single(self, item: MediaItem) -> None:
        if self._current_post is None:
            return
        asyncio.create_task(self._enqueue_items([item]))

    def _download_selected(self) -> None:
        if self._current_post is None:
            return
        selected = [row.item for row in self._media_rows if row.checkbox.isChecked()]
        if not selected:
            self.toast_requested.emit("Select at least one media item to download.", "warning", "")
            return
        asyncio.create_task(self._enqueue_items(selected))

    async def _enqueue_items(self, items: list[MediaItem]) -> None:
        post = self._current_post
        if post is None:
            return
        conns = self._selected_connections()
        for item in items:
            await self.download_manager.enqueue_media(
                item,
                chat_title=post.chat_title,
                source_url=post.source_url,
                connections=conns,
            )
        label = items[0].file_name if len(items) == 1 else f"{len(items)} files"
        self.toast_requested.emit(f"Added {label} to Downloads", "success", "open_downloads")
