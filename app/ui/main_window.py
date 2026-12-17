"""Main Telegram-inspired desktop shell with Guided API Setup, Auth, 3-tab rail, and dark title bar."""

from __future__ import annotations

import asyncio
from typing import Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QCloseEvent, QResizeEvent, QShowEvent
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
from app.constants import APP_NAME, APP_VERSION, THEME_DARK
from app.core.downloader import DownloadManager
from app.core.post_fetcher import PostFetcher
from app.core.stream_server import LocalStreamServer
from app.core.tg_client import TGClientManager
from app.db import DownloadStore
from app.icons import get_app_icon, get_app_logo_pixmap, get_icon, render_avatar_pixmap
from app.models import UserAccountInfo
from app.paths import AppPaths
from app.ui.api_setup_widget import ApiSetupWidget
from app.ui.auth_widget import AuthWidget
from app.ui.components import ToastBanner
from app.ui.downloads_widget import DownloadsWidget
from app.ui.fetch_widget import FetchWidget
from app.ui.settings_widget import SettingsWidget
from app.ui.theme import build_stylesheet, get_palette
from app.utils import apply_windows_dark_titlebar


class MainWindow(QMainWindow):
    """Top-level TGDrop desktop window hosting Guided API Setup, Auth, and the 3-tab Shell."""

    def __init__(
        self,
        paths: AppPaths,
        config_manager: ConfigManager,
        store: DownloadStore,
        tg_manager: TGClientManager,
        post_fetcher: PostFetcher,
        download_manager: DownloadManager,
        stream_server: LocalStreamServer,
    ) -> None:
        super().__init__()
        self.paths = paths
        self.config_manager = config_manager
        self.store = store
        self.tg_manager = tg_manager
        self.post_fetcher = post_fetcher
        self.download_manager = download_manager
        self.stream_server = stream_server
        self._theme_name = config_manager.settings.theme
        self._active_tab = 0
        self._active_downloads = 0
        self._return_page_after_api = 1  # 1 = Auth, 2 = Shell
        self._signed_in_name = ""
        self._closing_complete = False
        self._closing_started = False

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(get_app_icon(64))
        self.resize(1080, 740)
        self.setMinimumSize(920, 620)

        self._build_ui()
        self.apply_theme(self._theme_name)
        self.download_manager.set_callback(self.downloads_widget.on_task_updated)

    def _build_ui(self) -> None:
        self.root_stack = QStackedWidget()
        self.setCentralWidget(self.root_stack)

        # Page 0: Guided BYOK API Setup screen
        self.api_setup_widget = ApiSetupWidget(
            self.config_manager,
            theme_name=self._theme_name,
            allow_cancel=False,
        )
        self.api_setup_widget.credentials_saved.connect(self._on_api_credentials_saved)
        self.api_setup_widget.cancelled.connect(self._on_api_setup_cancelled)
        self.root_stack.addWidget(self.api_setup_widget)

        # Page 1: Telegram Phone -> OTP -> 2FA Auth screen
        self.auth_widget = AuthWidget(
            self.tg_manager,
            self.config_manager,
            theme_name=self._theme_name,
        )
        self.auth_widget.authenticated.connect(self._on_authenticated)
        self.auth_widget.edit_api_requested.connect(
            lambda: self._open_api_setup(return_page=1, allow_cancel=True)
        )
        self.root_stack.addWidget(self.auth_widget)

        # Page 2: Main 3-tab app shell
        shell = QWidget()
        shell_layout = QHBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)

        # Left navigation rail
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        side_lay = QVBoxLayout(sidebar)
        side_lay.setContentsMargins(14, 18, 14, 0)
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

        # Polished Sidebar Account Footer with hairline divider & avatar badge
        self.sidebar_footer = QFrame()
        self.sidebar_footer.setObjectName("SidebarFooter")
        foot_lay = QHBoxLayout(self.sidebar_footer)
        foot_lay.setContentsMargins(6, 12, 6, 14)
        foot_lay.setSpacing(10)

        self.avatar_label = QLabel()
        self.avatar_label.setFixedSize(34, 34)
        foot_lay.addWidget(self.avatar_label)

        user_col = QVBoxLayout()
        user_col.setSpacing(1)
        signed_lbl = QLabel("Signed in as")
        signed_lbl.setObjectName("MutedLabel")
        self.sidebar_user_name = QLabel("")
        self.sidebar_user_name.setStyleSheet("font-weight: 600; font-size: 13px;")
        user_col.addWidget(signed_lbl)
        user_col.addWidget(self.sidebar_user_name)
        foot_lay.addLayout(user_col, 1)

        side_lay.addWidget(self.sidebar_footer)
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
            self.config_manager,
            self.stream_server,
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
        self.settings_widget.open_api_guide_requested.connect(
            lambda: self._open_api_setup(return_page=2, allow_cancel=True)
        )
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

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        apply_windows_dark_titlebar(int(self.winId()), self._theme_name == THEME_DARK)

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(theme_name))
        self.api_setup_widget.set_theme(theme_name)
        self.auth_widget.set_theme(theme_name)
        self.fetch_widget.set_theme(theme_name)
        self.downloads_widget.set_theme(theme_name)
        self.settings_widget.set_theme(theme_name)
        self._refresh_nav_styles()
        if self.isVisible():
            apply_windows_dark_titlebar(int(self.winId()), theme_name == THEME_DARK)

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
        width = min(480, max(260, self.toast.sizeHint().width() + 24))
        height = self.toast.sizeHint().height()
        x = max(16, self.width() - width - 24)
        y = max(16, self.height() - height - 24)
        self.toast.setGeometry(x, y, width, height)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._position_toast()
        self._update_sidebar_user_elide()

    def _update_sidebar_user_elide(self) -> None:
        if not self._signed_in_name:
            self.sidebar_user_name.setText("")
            return
        elided = self.sidebar_user_name.fontMetrics().elidedText(
            self._signed_in_name, Qt.TextElideMode.ElideRight, 136
        )
        self.sidebar_user_name.setText(elided)
        self.sidebar_user_name.setToolTip(self._signed_in_name)

    def _open_api_setup(self, *, return_page: int, allow_cancel: bool) -> None:
        self._return_page_after_api = return_page
        self.api_setup_widget.set_allow_cancel(allow_cancel)
        self.root_stack.setCurrentIndex(0)

    def _on_api_credentials_saved(self) -> None:
        asyncio.create_task(self.tg_manager.disconnect())
        if self._return_page_after_api == 2 and self.tg_manager.account_info is not None:
            self.settings_widget.load_from_settings()
            self.root_stack.setCurrentIndex(2)
            self.show_toast("API credentials updated", kind="success")
        else:
            self.auth_widget.reset_to_phone()
            self.root_stack.setCurrentIndex(1)
            self.show_toast("API credentials saved — sign in with your phone number", kind="success")

    def _on_api_setup_cancelled(self) -> None:
        self.root_stack.setCurrentIndex(self._return_page_after_api)

    async def initialize_session(self) -> None:
        """Route cleanly on launch: Guided API Setup -> Auth -> Main Shell."""
        # Start loopback stream server quietly on 127.0.0.1 ephemeral port
        try:
            await self.stream_server.start()
        except Exception:
            pass

        if not self.config_manager.resolve_credentials().is_valid:
            self._open_api_setup(return_page=1, allow_cancel=False)
            return

        try:
            authorized = await self.tg_manager.check_authorized()
        except Exception:
            authorized = False

        if authorized and self.tg_manager.account_info is not None:
            self._on_authenticated(self.tg_manager.account_info)
        else:
            self.auth_widget.reset_to_phone()
            self.root_stack.setCurrentIndex(1)

    def _on_authenticated(self, info: UserAccountInfo) -> None:
        p = get_palette(self._theme_name)
        self._signed_in_name = info.display_name
        self.avatar_label.setPixmap(render_avatar_pixmap(info.display_name, bg_color=p.accent, size=34))
        self._update_sidebar_user_elide()
        self.settings_widget.set_account_info(info)
        self.downloads_widget.reload_all()
        self.root_stack.setCurrentIndex(2)
        self.select_tab(0)

    def _on_logged_out(self) -> None:
        self._signed_in_name = ""
        self.sidebar_user_name.setText("")
        self.auth_widget.reset_to_phone()
        self.root_stack.setCurrentIndex(1)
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
            await self.stream_server.stop()
            await self.download_manager.shutdown()
            await self.tg_manager.disconnect()
        finally:
            self.store.close()
            self._closing_complete = True
            self.close()
