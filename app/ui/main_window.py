"""Main Telegram-inspired desktop shell with left navigation rail, active badge, and toast overlay."""

from __future__ import annotations

import asyncio
from typing import Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QCloseEvent, QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.config import ConfigManager
from app.constants import APP_NAME, APP_VERSION
from app.core.downloader import DownloadManager
from app.core.post_fetcher import PostFetcher
from app.core.tg_client import TGClientManager
from app.db import DownloadStore
from app.icons import get_app_icon, get_app_logo_pixmap, get_icon
from app.models import UserAccountInfo
from app.paths import AppPaths
from app.ui.auth_widget import AuthWidget
from app.ui.components import ToastBanner
from app.ui.downloads_widget import DownloadsWidget
from app.ui.fetch_widget import FetchWidget
from app.ui.settings_widget import SettingsWidget
from app.ui.theme import build_stylesheet, get_palette


class MainWindow(QMainWindow):
    """Top-level TGDrop desktop window hosting Auth and the 3-tab Navigation Shell."""

    def __init__(
        self,
        paths: AppPaths,
        config_manager: ConfigManager,
        store: DownloadStore,
        tg_manager: TGClientManager,
        post_fetcher: PostFetcher,
        download_manager: DownloadManager,
    ) -> None:
        super().__init__()
        self.paths = paths
        self.config_manager = config_manager
        self.store = store
        self.tg_manager = tg_manager
        self.post_fetcher = post_fetcher
        self.download_manager = download_manager
        self._theme_name = config_manager.settings.theme
        self._active_tab = 0
        self._active_downloads = 0
        self._closing_complete = False
        self._closing_started = False

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(get_app_icon(64))
        self.resize(1060, 720)
        self.setMinimumSize(820, 560)

        self._build_ui()
        self.apply_theme(self._theme_name)
        self.download_manager.set_callback(self.downloads_widget.on_task_updated)

    def _build_ui(self) -> None:
        self.root_stack = QStackedWidget()
        self.setCentralWidget(self.root_stack)

        # Page 0: Authentication screen
        self.auth_widget = AuthWidget(
            self.tg_manager,
            self.config_manager,
            theme_name=self._theme_name,
        )
        self.auth_widget.authenticated.connect(self._on_authenticated)
        self.root_stack.addWidget(self.auth_widget)

        # Page 1: Main 3-tab app shell
        shell = QWidget()
        shell_layout = QHBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)

        # Left navigation rail
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(212)
        side_lay = QVBoxLayout(sidebar)
        side_lay.setContentsMargins(14, 18, 14, 16)
        side_lay.setSpacing(8)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(get_app_logo_pixmap(32))
        brand_row.addWidget(logo)

        brand_col = QVBoxLayout()
        brand_col.setSpacing(0)
        brand_name = QLabel(APP_NAME)
        brand_name.setStyleSheet("font-size: 16px; font-weight: 700;")
        brand_ver = QLabel(f"v{APP_VERSION}")
        brand_ver.setObjectName("MutedLabel")
        brand_col.addWidget(brand_name)
        brand_col.addWidget(brand_ver)
        brand_row.addLayout(brand_col)
        brand_row.addStretch(1)
        side_lay.addLayout(brand_row)
        side_lay.addSpacing(14)

        self.nav_fetch_btn = QPushButton("Fetch")
        self.nav_fetch_btn.setObjectName("NavButton")
        self.nav_fetch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.nav_fetch_btn.setIconSize(QSize(18, 18))
        self.nav_fetch_btn.clicked.connect(lambda: self.select_tab(0))
        side_lay.addWidget(self.nav_fetch_btn)

        self.nav_downloads_btn = QPushButton("Downloads")
        self.nav_downloads_btn.setObjectName("NavButton")
        self.nav_downloads_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.nav_downloads_btn.setIconSize(QSize(18, 18))
        self.nav_downloads_btn.clicked.connect(lambda: self.select_tab(1))
        side_lay.addWidget(self.nav_downloads_btn)

        self.nav_settings_btn = QPushButton("Settings")
        self.nav_settings_btn.setObjectName("NavButton")
        self.nav_settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.nav_settings_btn.setIconSize(QSize(18, 18))
        self.nav_settings_btn.clicked.connect(lambda: self.select_tab(2))
        side_lay.addWidget(self.nav_settings_btn)

        side_lay.addStretch(1)

        self.sidebar_user_label = QLabel("")
        self.sidebar_user_label.setObjectName("MutedLabel")
        self.sidebar_user_label.setWordWrap(True)
        side_lay.addWidget(self.sidebar_user_label)

        shell_layout.addWidget(sidebar)

        # Content stack
        self.tab_stack = QStackedWidget()
        self.fetch_widget = FetchWidget(
            self.tg_manager,
            self.post_fetcher,
            self.download_manager,
            self.store,
            self.config_manager,
            theme_name=self._theme_name,
        )
        self.fetch_widget.toast_requested.connect(self._handle_fetch_toast)
        self.fetch_widget.switch_to_downloads.connect(lambda: self.select_tab(1))

        self.downloads_widget = DownloadsWidget(
            self.download_manager,
            self.store,
            theme_name=self._theme_name,
        )
        self.downloads_widget.active_count_changed.connect(self._on_active_count_changed)
        self.downloads_widget.toast_requested.connect(
            lambda msg, kind: self.show_toast(msg, kind=kind)
        )

        self.settings_widget = SettingsWidget(
            self.paths,
            self.config_manager,
            self.tg_manager,
            self.download_manager,
        )
        self.settings_widget.theme_changed.connect(self.apply_theme)
        self.settings_widget.logged_out.connect(self._on_logged_out)
        self.settings_widget.toast_requested.connect(
            lambda msg, kind: self.show_toast(msg, kind=kind)
        )

        self.tab_stack.addWidget(self.fetch_widget)
        self.tab_stack.addWidget(self.downloads_widget)
        self.tab_stack.addWidget(self.settings_widget)
        shell_layout.addWidget(self.tab_stack, 1)

        self.root_stack.addWidget(shell)

        # Floating toast overlay attached to window
        self.toast = ToastBanner(self)

        self.select_tab(0)

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(theme_name))
        self.auth_widget.set_theme(theme_name)
        self.fetch_widget.set_theme(theme_name)
        self.downloads_widget.set_theme(theme_name)
        self.settings_widget.set_theme(theme_name)
        self._refresh_nav_styles()

    def _refresh_nav_styles(self) -> None:
        p = get_palette(self._theme_name)
        nav_items = (
            (0, self.nav_fetch_btn, "link"),
            (1, self.nav_downloads_btn, "download"),
            (2, self.nav_settings_btn, "settings"),
        )
        for idx, btn, icon_name in nav_items:
            active = idx == self._active_tab
            btn.setProperty("active", active)
            btn.setIcon(get_icon(icon_name, color=p.accent if active else p.text_secondary, size=18))
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def select_tab(self, index: int) -> None:
        self._active_tab = index
        self.tab_stack.setCurrentIndex(index)
        if index == 2:
            self.settings_widget.load_from_settings()
        self._refresh_nav_styles()

    def _on_active_count_changed(self, count: int) -> None:
        self._active_downloads = count
        if count > 0:
            self.nav_downloads_btn.setText(f"Downloads  ({count})")
        else:
            self.nav_downloads_btn.setText("Downloads")

    def _handle_fetch_toast(self, message: str, kind: str, action_code: str) -> None:
        if action_code == "open_downloads":
            self.show_toast(
                message,
                kind=kind,
                action_text="View Downloads",
                action_callback=lambda: self.select_tab(1),
            )
        else:
            self.show_toast(message, kind=kind)

    def show_toast(
        self,
        message: str,
        *,
        kind: str = "info",
        action_text: str = "",
        action_callback=None,
    ) -> None:
        p = get_palette(self._theme_name)
        self.toast.show_toast(
            message,
            kind=kind,
            action_text=action_text,
            action_callback=action_callback,
            palette=p,
        )
        self._position_toast()

    def _position_toast(self) -> None:
        if not self.toast.isVisible():
            return
        self.toast.adjustSize()
        width = min(460, max(260, self.toast.sizeHint().width() + 24))
        height = self.toast.sizeHint().height()
        x = max(16, self.width() - width - 24)
        y = max(16, self.height() - height - 24)
        self.toast.setGeometry(x, y, width, height)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._position_toast()

    async def initialize_session(self) -> None:
        """Check existing portable session on startup and route to Fetch or Auth."""
        try:
            authorized = await self.tg_manager.check_authorized()
        except Exception:
            authorized = False

        if authorized and self.tg_manager.account_info is not None:
            self._on_authenticated(self.tg_manager.account_info)
        else:
            self.root_stack.setCurrentIndex(0)
            # Only show API modal if no credentials exist anywhere (e.g. raw dev checkout)
            if not self.config_manager.resolve_credentials().is_valid:
                self.auth_widget.open_api_dialog()

    def _on_authenticated(self, info: UserAccountInfo) -> None:
        self.sidebar_user_label.setText(f"Signed in as\n{info.display_name}")
        self.settings_widget.set_account_info(info)
        self.downloads_widget.reload_all()
        self.root_stack.setCurrentIndex(1)
        self.select_tab(0)

    def _on_logged_out(self) -> None:
        self.sidebar_user_label.setText("")
        self.auth_widget.reset_to_phone()
        self.root_stack.setCurrentIndex(0)
        self.show_toast("Signed out successfully", kind="info")

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._closing_complete:
            event.accept()
            return
        event.ignore()
        if not self._closing_started:
            self._closing_started = True
            asyncio.create_task(self._graceful_shutdown())

    async def _graceful_shutdown(self) -> None:
        try:
            await self.download_manager.shutdown()
            await self.tg_manager.disconnect()
        finally:
            self.store.close()
            self._closing_complete = True
            self.close()
