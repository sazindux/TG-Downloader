"""TGDrop v1.2.0 Fetch tab: centered hero composer, quick-action pills, post preview.

Airy centered rounded composer card with a clean borderless link input,
focus-ring glow, quick-action chips, and smooth post / album preview with
live selected-size accounting.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QIcon, QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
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
from app.ui.components import IconButton, StatusPill, make_hairline
from app.ui.theme import get_tokens
from app.ui.widgets import SpinnerButton
from app.utils import format_bytes, format_duration, sanitize_filename


class MediaItemRow(QFrame):
    """Single media item hairline card inside a fetched post or album."""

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
        self._full_name = item.file_name
        self.setObjectName("SubCard")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(12)

        self.checkbox = QCheckBox()
        self.checkbox.setChecked(True)
        layout.addWidget(self.checkbox)

        self.thumb_label = QLabel()
        self.thumb_label.setFixedSize(44, 44)
        self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._load_thumb()
        layout.addWidget(self.thumb_label)

        info_col = QVBoxLayout()
        info_col.setSpacing(3)

        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        self.name_label = QLabel(item.file_name)
        self.name_label.setStyleSheet("font-weight: 600;")
        self.name_label.setMinimumHeight(22)
        self.name_label.setWordWrap(False)
        self.name_label.setToolTip(item.file_name)
        name_row.addWidget(self.name_label, 1)

        t = get_tokens(self._theme_name)
        self.type_pill = StatusPill(
            item.media_type.value.replace("_", " ").upper(),
            bg_color=t.input_bg,
            fg_color=t.text_secondary,
        )
        name_row.addWidget(self.type_pill)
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

        meta_label = QLabel("   ·   ".join(meta_parts))
        meta_label.setObjectName("MutedLabel")
        info_col.addWidget(meta_label)
        layout.addLayout(info_col, 1)

        self.download_btn = QPushButton("Download")
        self.download_btn.setObjectName("PrimaryButton")
        self.download_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.download_btn.clicked.connect(lambda: self.download_clicked.emit(self.item))
        layout.addWidget(self.download_btn)

    def _elide_name(self) -> None:
        avail = max(120, self.name_label.width() - 4)
        elided = self.name_label.fontMetrics().elidedText(
            self._full_name, Qt.TextElideMode.ElideRight, avail
        )
        self.name_label.setText(elided)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        self._elide_name()

    def _load_thumb(self) -> None:
        t = get_tokens(self._theme_name)
        self.thumb_label.setStyleSheet(
            f"background-color: {t.input_bg}; border: 1px solid {t.border};"
            " border-radius: 10px;"
        )
        if self.item.thumb_path and Path(self.item.thumb_path).exists():
            px = QPixmap(self.item.thumb_path)
            if not px.isNull():
                scaled = px.scaled(
                    44,
                    44,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self.thumb_label.setPixmap(scaled)
                return
        icon_key = media_type_icon_name(self.item.media_type.value)
        self.thumb_label.setPixmap(get_icon(icon_key, color=t.text_secondary, size=22).pixmap(22, 22))

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        t = get_tokens(theme_name)
        self.type_pill.apply_colors(t.input_bg, t.text_secondary)
        self._load_thumb()


class FetchWidget(QWidget):
    """Main Fetch tab: hero composer, quick-action chips, and post preview."""

    toast_requested = Signal(str, str, str)  # message, kind, action_code
    switch_to_downloads = Signal()
    switch_to_settings = Signal()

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
        self._album_mode = False
        self._composer_focused = False
        self._size_lbl: Optional[QLabel] = None

        self._build_ui()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        t = get_tokens(self._theme_name)
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 20, 28, 18)
        root.setSpacing(12)

        # --- Inline context header above the composer ---
        header = QHBoxLayout()
        header.setSpacing(10)

        self.shield_lbl = QLabel()
        self.shield_lbl.setPixmap(get_icon("shield", color=t.text_secondary, size=15).pixmap(15, 15))
        header.addWidget(self.shield_lbl)
        self.direct_label = QLabel("Direct MTProto")
        self.direct_label.setObjectName("MutedLabel")
        header.addWidget(self.direct_label)

        header.addWidget(make_hairline(vertical=True))
        self.engine_label = QLabel(f"{self.config_manager.settings.connections_per_file} conn")
        self.engine_label.setObjectName("MutedLabel")
        header.addWidget(self.engine_label)

        header.addStretch(1)

        self.recent_btn = IconButton(
            "clock", "Recent links", color=t.text_secondary, fixed_size=32, flat=True
        )
        self.recent_btn.clicked.connect(self._show_recent_links)
        header.addWidget(self.recent_btn)

        self.settings_btn = IconButton(
            "sliders", "Open Settings", color=t.text_secondary, fixed_size=32, flat=True
        )
        self.settings_btn.clicked.connect(self.switch_to_settings.emit)
        header.addWidget(self.settings_btn)

        root.addLayout(header)

        # --- Central rounded composer card ---
        self.composer = QFrame()
        self.composer.setObjectName("ComposerCard")
        composer_lay = QVBoxLayout(self.composer)
        composer_lay.setContentsMargins(16, 12, 14, 12)
        composer_lay.setSpacing(10)

        input_row = QHBoxLayout()
        input_row.setSpacing(10)

        self.url_input = QLineEdit()
        self.url_input.setObjectName("LinkInput")
        self.url_input.setPlaceholderText("Paste a Telegram post link (t.me/...)")
        self.url_input.returnPressed.connect(lambda: self._trigger_fetch())
        self.url_input.installEventFilter(self)
        input_row.addWidget(self.url_input, 1)

        self.fetch_icon_btn = QPushButton()
        self.fetch_icon_btn.setObjectName("ComposerSubmitButton")
        self.fetch_icon_btn.setToolTip("Fetch post")
        self.fetch_icon_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fetch_icon_btn.setFixedSize(36, 36)
        self.fetch_icon_btn.setIconSize(QSize(18, 18))
        self.fetch_icon_btn.setIcon(get_icon("arrow-up", color=t.primary_text, size=18))
        self.fetch_icon_btn.clicked.connect(lambda: self._trigger_fetch())
        input_row.addWidget(self.fetch_icon_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        composer_lay.addLayout(input_row)

        composer_lay.addWidget(make_hairline())

        tool_row = QHBoxLayout()
        tool_row.setSpacing(8)

        self.paste_btn = IconButton(
            "paste", "Paste link from clipboard", color=t.text_secondary, fixed_size=30, flat=True
        )
        self.paste_btn.clicked.connect(self._on_paste)
        tool_row.addWidget(self.paste_btn)

        self.clear_btn = IconButton(
            "x", "Clear", color=t.text_secondary, fixed_size=30, flat=True
        )
        self.clear_btn.clicked.connect(self._on_clear)
        tool_row.addWidget(self.clear_btn)

        tool_row.addWidget(make_hairline(vertical=True))

        self.conn_combo = QComboBox()
        for n in range(MIN_CONNECTIONS, MAX_CONNECTIONS + 1):
            self.conn_combo.addItem(f"{n} conn", n)
        default_idx = self.conn_combo.findData(
            self.config_manager.settings.connections_per_file
        )
        if default_idx >= 0:
            self.conn_combo.setCurrentIndex(default_idx)
        self.conn_combo.currentIndexChanged.connect(self._update_engine_label)
        self.conn_combo.setMinimumWidth(88)
        tool_row.addWidget(self.conn_combo)

        self.album_toggle = QPushButton("Album mode")
        self.album_toggle.setObjectName("Chip")
        self.album_toggle.setCheckable(True)
        self.album_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.album_toggle.setFixedHeight(30)
        self.album_toggle.toggled.connect(self._on_album_toggled)
        tool_row.addWidget(self.album_toggle)

        tool_row.addStretch(1)

        self.fetch_btn = SpinnerButton("Fetch", theme_name=self._theme_name)
        self.fetch_btn.setMinimumWidth(112)
        self.fetch_btn.clicked.connect(lambda: self._trigger_fetch())
        tool_row.addWidget(self.fetch_btn)

        composer_lay.addLayout(tool_row)
        root.addWidget(self.composer)

        # --- Quick-action pill row ---
        pills_row = QHBoxLayout()
        pills_row.setSpacing(8)
        pills_row.addStretch(1)

        self.paste_fetch_chip = self._quick_chip(
            "Paste & Fetch", "tint_violet", self._quick_paste_fetch
        )
        pills_row.addWidget(self.paste_fetch_chip)

        self.recent_chip = self._quick_chip(
            "Recent Links", "tint_amber", self._show_recent_links
        )
        pills_row.addWidget(self.recent_chip)

        self.downloads_chip = self._quick_chip(
            "Open Downloads", "tint_coral", lambda: self.switch_to_downloads.emit()
        )
        pills_row.addWidget(self.downloads_chip)

        self.tips_chip = self._quick_chip(
            "Speed Tips", "tint_teal", self._show_speed_tips
        )
        pills_row.addWidget(self.tips_chip)

        pills_row.addStretch(1)
        self.pills_row_container = QWidget()
        self.pills_row_container.setLayout(pills_row)
        root.addWidget(self.pills_row_container)

        # --- Status / error feedback line ---
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setVisible(False)
        root.addWidget(self.status_label)

        # --- Scrollable preview container ---
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.preview_host = QWidget()
        self.preview_layout = QVBoxLayout(self.preview_host)
        self.preview_layout.setContentsMargins(0, 4, 4, 0)
        self.preview_layout.setSpacing(12)

        self._render_empty_state()

        self.scroll.setWidget(self.preview_host)
        root.addWidget(self.scroll, 1)

    # ------------------------------------------------------------------
    # Event filter for true composer focus ring (zero per-keystroke repolish)
    # ------------------------------------------------------------------
    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt naming
        if watched is self.url_input:
            etype = event.type()
            if etype == QEvent.Type.FocusIn and not self._composer_focused:
                self._set_composer_focused(True)
            elif etype == QEvent.Type.FocusOut and self._composer_focused:
                self._set_composer_focused(False)
        return super().eventFilter(watched, event)

    def _set_composer_focused(self, focused: bool) -> None:
        self._composer_focused = focused
        self.composer.setProperty("focused", "true" if focused else "false")
        self.composer.style().unpolish(self.composer)
        self.composer.style().polish(self.composer)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _quick_chip(self, label: str, tint_key: str, handler) -> QPushButton:
        t = get_tokens(self._theme_name)
        chip = QPushButton(label)
        chip.setObjectName("Chip")
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.setFixedHeight(32)
        chip.setMinimumHeight(32)
        chip.setIcon(get_icon(self._chip_icon(label), getattr(t, tint_key), size=15))
        chip.setIconSize(QSize(15, 15))
        chip.clicked.connect(handler)
        return chip

    @staticmethod
    def _chip_icon(label: str) -> str:
        return {
            "Paste & Fetch": "sparkles",
            "Recent Links": "clock",
            "Open Downloads": "folder",
            "Speed Tips": "zap",
        }.get(label, "sparkles")

    def _update_engine_label(self) -> None:
        if self._album_mode:
            self.engine_label.setText(f"{self._selected_connections()} conn  ·  Album mode")
        else:
            self.engine_label.setText(f"{self._selected_connections()} conn")

    def _on_album_toggled(self, checked: bool) -> None:
        self._album_mode = checked
        self.album_toggle.setProperty("active", checked)
        self.album_toggle.style().unpolish(self.album_toggle)
        self.album_toggle.style().polish(self.album_toggle)
        self._update_engine_label()

    def _on_paste(self) -> None:
        cb = QGuiApplication.clipboard()
        text = (cb.text() or "").strip()
        if text:
            self.url_input.setText(text)
            self.url_input.setFocus()
            self._trigger_fetch()

    def _on_clear(self) -> None:
        self.url_input.clear()
        self.url_input.setFocus()

    def _quick_paste_fetch(self) -> None:
        self._on_paste()

    def _show_recent_links(self) -> None:
        links = self.store.list_recent_links(limit=10)
        menu = QMenu(self)
        if not links:
            empty_act = menu.addAction("No recent links yet")
            empty_act.setEnabled(False)
        else:
            for url, chat_title in links:
                label = f"{chat_title}  ·  {url}" if chat_title else url
                act = menu.addAction(label)
                act.setData(url)
                act.triggered.connect(
                    lambda checked=False, u=url: self._use_recent_link(u)
                )
            menu.addSeparator()
            clear_act = menu.addAction("Clear Recents")
            clear_act.triggered.connect(self._clear_recent_links)
        menu.exec(self.recent_btn.mapToGlobal(self.recent_btn.rect().bottomLeft()))

    def _use_recent_link(self, url: str) -> None:
        self.url_input.setText(url)
        self._trigger_fetch()

    def _clear_recent_links(self) -> None:
        try:
            self.store.clear_recent_links()
            self.toast_requested.emit("Recent links cleared", "info", "")
        except Exception as exc:  # noqa: BLE001 - method may not exist in older DBs
            self.toast_requested.emit(f"Could not clear recents: {exc}", "error", "")

    def _show_speed_tips(self) -> None:
        tips = (
            "Engine tips\n"
            "· 4-8 parallel connections give the fastest large-file speeds.\n"
            "· Album mode fetches every item in a grouped album.\n"
            "· Downloads stream directly from official Telegram MTProto servers."
        )
        self._set_status(tips, is_error=False)

    # ------------------------------------------------------------------
    # Theme / preview rendering
    # ------------------------------------------------------------------
    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        t = get_tokens(theme_name)
        self.shield_lbl.setPixmap(get_icon("shield", color=t.text_secondary, size=15).pixmap(15, 15))
        self.recent_btn.set_icon_color(t.text_secondary)
        self.settings_btn.set_icon_color(t.text_secondary)
        self.paste_btn.set_icon_color(t.text_secondary)
        self.clear_btn.set_icon_color(t.text_secondary)
        self.fetch_icon_btn.setIcon(get_icon("arrow-up", color=t.primary_text, size=18))
        self.fetch_btn.set_theme(theme_name)
        self.album_toggle.setIcon(QIcon())
        for chip, tint in (
            (self.paste_fetch_chip, "tint_violet"),
            (self.recent_chip, "tint_amber"),
            (self.downloads_chip, "tint_coral"),
            (self.tips_chip, "tint_teal"),
        ):
            chip.setIcon(get_icon(self._chip_icon(chip.text()), getattr(t, tint), size=15))
        if self._current_post is not None:
            self._render_post(self._current_post, animate=False)
        else:
            self._render_empty_state()

    def _clear_preview(self) -> None:
        self._media_rows.clear()
        self._size_lbl = None
        while self.preview_layout.count():
            child = self.preview_layout.takeAt(0)
            widget = child.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _render_empty_state(self) -> None:
        self._clear_preview()
        self.pills_row_container.setVisible(True)
        t = get_tokens(self._theme_name)

        empty = QWidget()
        lay = QVBoxLayout(empty)
        lay.setContentsMargins(28, 52, 28, 52)
        lay.setSpacing(10)
        lay.addStretch(1)

        icon_lbl = QLabel()
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setPixmap(get_icon("link", color=t.text_muted, size=36).pixmap(36, 36))
        lay.addWidget(icon_lbl)

        h = QLabel("Fetch any Telegram post or album")
        h.setObjectName("SectionTitle")
        h.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(h)

        desc = QLabel(
            "Paste any public, private, topic, album, or protected post link above to "
            "inspect captions and download media."
        )
        desc.setObjectName("MutedLabel")
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setWordWrap(True)
        lay.addWidget(desc)
        lay.addStretch(1)

        self.preview_layout.addWidget(empty)
        self.preview_layout.addStretch(1)

    def _set_status(self, message: str, *, is_error: bool = False) -> None:
        if not message:
            self.status_label.setVisible(False)
            return
        new_obj = "ErrorLabel" if is_error else "MutedLabel"
        if self.status_label.objectName() != new_obj:
            self.status_label.setObjectName(new_obj)
            self.status_label.style().unpolish(self.status_label)
            self.status_label.style().polish(self.status_label)
        self.status_label.setText(message)
        self.status_label.setVisible(True)

    # ------------------------------------------------------------------
    # Fetch flow (preserved from v1.1.0)
    # ------------------------------------------------------------------
    def _trigger_fetch(self) -> None:
        if self.fetch_btn.isEnabled():
            asyncio.create_task(self._do_fetch())

    async def _do_fetch(self) -> None:
        raw_url = self.url_input.text().strip()
        if not raw_url:
            self._set_status("Paste a Telegram post link first.", is_error=True)
            return

        self.fetch_btn.set_busy(True, text="Fetching...")
        self.fetch_icon_btn.setEnabled(False)
        self._set_status("Resolving Telegram post and metadata...", is_error=False)

        try:
            client = await self.tg_manager.ensure_connected()
            post = await self.post_fetcher.fetch_post(
                client, raw_url, force_full_album=self._album_mode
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
            self.fetch_btn.set_busy(False, text="Fetch")
            self.fetch_icon_btn.setEnabled(True)

    def _render_post(self, post: PostItem, *, animate: bool = True) -> None:
        from app.ui.animations import fade_in

        self._clear_preview()
        self.pills_row_container.setVisible(False)
        t = get_tokens(self._theme_name)

        # --- Channel header card ---
        header_card = QFrame()
        header_card.setObjectName("Card")
        hc_lay = QHBoxLayout(header_card)
        hc_lay.setContentsMargins(18, 14, 18, 14)
        hc_lay.setSpacing(10)

        chat_col = QVBoxLayout()
        chat_col.setSpacing(3)
        title_lbl = QLabel(post.chat_title)
        title_lbl.setObjectName("SectionTitle")
        chat_col.addWidget(title_lbl)

        meta_bits: list[str] = []
        if post.date:
            meta_bits.append(post.date.strftime("%Y-%m-%d %H:%M UTC"))
        meta_bits.append(f"Post #{post.primary_msg_id}")
        meta_lbl = QLabel("   ·   ".join(meta_bits))
        meta_lbl.setObjectName("MutedLabel")
        chat_col.addWidget(meta_lbl)
        hc_lay.addLayout(chat_col, 1)

        if post.is_protected:
            prot_pill = StatusPill("Protected", bg_color=t.warning_soft, fg_color=t.warning)
            hc_lay.addWidget(prot_pill)
        if post.is_album:
            alb_pill = StatusPill(
                f"Album · {len(post.media_items)} items", bg_color=t.accent_soft, fg_color=t.accent
            )
            hc_lay.addWidget(alb_pill)

        close_btn = IconButton("x", "Clear preview", color=t.text_secondary, fixed_size=30, flat=True)
        close_btn.clicked.connect(self._reset_to_hero)
        hc_lay.addWidget(close_btn)

        self.preview_layout.addWidget(header_card)

        # --- Single-item album hint ---
        if post.single_forced:
            single_card = QFrame()
            single_card.setObjectName("SubCard")
            s_lay = QHBoxLayout(single_card)
            s_lay.setContentsMargins(14, 10, 14, 10)
            s_note = QLabel("This link requested a single item (?single) from an album.")
            s_note.setObjectName("WarningLabel")
            s_note.setWordWrap(True)
            s_lay.addWidget(s_note, 1)
            fetch_alb_btn = QPushButton("Fetch Full Album")
            fetch_alb_btn.setObjectName("Chip")
            fetch_alb_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            fetch_alb_btn.clicked.connect(self._fetch_full_album)
            s_lay.addWidget(fetch_alb_btn)
            self.preview_layout.addWidget(single_card)

        # --- Caption card ---
        if post.caption:
            cap_card = QFrame()
            cap_card.setObjectName("SubCard")
            cap_lay = QVBoxLayout(cap_card)
            cap_lay.setContentsMargins(16, 12, 16, 12)
            cap_lay.setSpacing(8)

            cap_header = QHBoxLayout()
            cap_lbl = QLabel("Post Text / Caption")
            cap_lbl.setObjectName("MutedLabel")
            cap_header.addWidget(cap_lbl)
            cap_header.addStretch(1)

            copy_btn = QPushButton("Copy Caption")
            copy_btn.setObjectName("GhostButton")
            copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            copy_btn.clicked.connect(lambda: self._copy_caption(post.caption, copy_btn))
            cap_header.addWidget(copy_btn)

            save_txt_btn = QPushButton("Save .txt")
            save_txt_btn.setObjectName("GhostButton")
            save_txt_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            save_txt_btn.clicked.connect(lambda: self._save_caption_txt(post))
            cap_header.addWidget(save_txt_btn)
            cap_lay.addLayout(cap_header)

            caption_box = QPlainTextEdit()
            caption_box.setReadOnly(True)
            caption_box.setPlainText(post.caption)
            line_count = min(10, max(3, post.caption.count("\n") + 2))
            caption_box.setFixedHeight(min(220, line_count * 24 + 22))
            cap_lay.addWidget(caption_box)
            self.preview_layout.addWidget(cap_card)
        elif not post.has_media:
            no_text = QLabel("This post has no downloadable media or caption text.")
            no_text.setObjectName("MutedLabel")
            no_text.setWordWrap(True)
            self.preview_layout.addWidget(no_text)

        # --- Media list ---
        if post.has_media:
            for media in post.media_items:
                row = MediaItemRow(media, theme_name=self._theme_name)
                row.download_clicked.connect(self._download_single)
                row.checkbox.toggled.connect(self._update_selected_summary)
                self._media_rows.append(row)
                self.preview_layout.addWidget(row)

            # Action bar
            action_bar = QFrame()
            action_bar.setObjectName("SubCard")
            ab_lay = QHBoxLayout(action_bar)
            ab_lay.setContentsMargins(14, 10, 14, 10)
            ab_lay.setSpacing(10)

            sel_all_btn = QPushButton("Select All")
            sel_all_btn.setObjectName("GhostButton")
            sel_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            sel_all_btn.clicked.connect(lambda: self._set_all_selected(True))
            ab_lay.addWidget(sel_all_btn)

            clear_sel_btn = QPushButton("Clear")
            clear_sel_btn.setObjectName("GhostButton")
            clear_sel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            clear_sel_btn.clicked.connect(lambda: self._set_all_selected(False))
            ab_lay.addWidget(clear_sel_btn)

            ab_lay.addStretch(1)

            self._size_lbl = QLabel("")
            self._size_lbl.setObjectName("MutedLabel")
            ab_lay.addWidget(self._size_lbl)

            dl_selected_btn = SpinnerButton("Download Selected", theme_name=self._theme_name)
            dl_selected_btn.setMinimumWidth(156)
            dl_selected_btn.clicked.connect(self._download_selected)
            self.dl_selected_btn = dl_selected_btn
            ab_lay.addWidget(dl_selected_btn)

            self.preview_layout.addWidget(action_bar)
            self._update_selected_summary()

        self.preview_layout.addStretch(1)
        if animate:
            fade_in(self.preview_host, duration=180)

    def _update_selected_summary(self) -> None:
        selected = [row.item for row in self._media_rows if row.checkbox.isChecked()]
        total_bytes = sum(max(0, item.file_size) for item in selected)
        if self._size_lbl is not None:
            if not selected:
                self._size_lbl.setText("0 selected")
            elif total_bytes > 0:
                self._size_lbl.setText(f"{len(selected)} selected  ·  {format_bytes(total_bytes)}")
            else:
                self._size_lbl.setText(f"{len(selected)} selected")
        btn = getattr(self, "dl_selected_btn", None)
        if btn is not None and not getattr(btn, "_busy", False):
            btn.setEnabled(bool(selected))

    def _fetch_full_album(self) -> None:
        self._album_mode = True
        self.album_toggle.setChecked(True)
        asyncio.create_task(self._do_fetch())

    def _reset_to_hero(self) -> None:
        self._current_post = None
        self._render_empty_state()
        self.url_input.setFocus()

    # ------------------------------------------------------------------
    # Actions (preserved from v1.1.0)
    # ------------------------------------------------------------------
    def _set_all_selected(self, checked: bool) -> None:
        for row in self._media_rows:
            row.checkbox.setChecked(checked)

    def _selected_connections(self) -> int:
        data = self.conn_combo.currentData()
        if isinstance(data, int):
            return data
        return self.config_manager.settings.connections_per_file

    def _copy_caption(self, text: str, btn: QPushButton) -> None:
        QGuiApplication.clipboard().setText(text)
        original = btn.text()
        btn.setText("Copied")

        def _restore() -> None:
            try:
                btn.setText(original)
            except RuntimeError:
                pass

        QTimer.singleShot(1500, _restore)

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
        self.dl_selected_btn.set_busy(True, text="Adding...")
        asyncio.create_task(self._enqueue_items(selected))

    async def _enqueue_items(self, items: list[MediaItem]) -> None:
        post = self._current_post
        if post is None:
            return
        conns = self._selected_connections()
        try:
            for item in items:
                await self.download_manager.enqueue_media(
                    item,
                    chat_title=post.chat_title,
                    source_url=post.source_url,
                    connections=conns,
                )
            label = items[0].file_name if len(items) == 1 else f"{len(items)} files"
            self.toast_requested.emit(f"Added {label} to Downloads", "success", "open_downloads")
        finally:
            btn = getattr(self, "dl_selected_btn", None)
            if btn is not None:
                try:
                    btn.set_busy(False, text="Download Selected")
                except RuntimeError:
                    pass
