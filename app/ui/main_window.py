"""TGDrop v1.2.0 main shell: slim nav rail with sliding active pill, theme toggle, toast.

Hosts Guided API Setup, Auth, and the 3-tab workspace. All cross-page
transitions run through the shared FadeStack helper (stop-before-start +
graphics-effect cleanup + Reduce motion support).
"""

from __future__ import annotations

import asyncio
from typing import Optional

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRect, Qt, QTimer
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
from app.constants import APP_NAME, APP_VERSION, THEME_DARK, THEME_LIGHT
from app.core.downloader import DownloadManager
from app.core.post_fetcher import PostFetcher
from app.core.stream_server import LocalStreamServer
from app.core.tg_client import TGClientManager
from app.db import DownloadStore
from app.icons import get_app_icon, get_app_logo_pixmap, get_icon, render_avatar_pixmap
from app.models import UserAccountInfo
from app.paths import AppPaths
from app.ui.animations import FadeStack, animate_geometry, set_motion_enabled
from app.ui.api_setup_widget import ApiSetupWidget
from app.ui.auth_widget import AuthWidget
from app.ui.components import ToastBanner
from app.ui.downloads_widget import DownloadsWidget
from app.ui.fetch_widget import FetchWidget
from app.ui.settings_widget import SettingsWidget
from app.ui.theme import build_stylesheet, get_tokens
from app.utils import apply_windows_dark_titlebar

_NAV_ANIM_MS = 175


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
        self._nav_anim: Optional[QPropertyAnimation] = None

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(get_app_icon(64))
        self.resize(1080, 740)
        self.setMinimumSize(920, 620)

        # Smooth motion is enabled whenever Reduce motion is False
        set_motion_enabled(not config_manager.settings.reduce_motion)

        self._build_ui()
        self.apply_theme(self._theme_name)
        self.download_manager.set_callback(self.downloads_widget.on_task_updated)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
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
        self.api_setup_widget.theme_change_requested.connect(self._on_theme_change_requested)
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
        self.auth_widget.theme_change_requested.connect(self._on_theme_change_requested)
        self.root_stack.addWidget(self.auth_widget)

        # Page 2: Main 3-tab app shell
        shell = QWidget()
        shell_layout = QHBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)

        # --- Slim navigation rail ---
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(218)
        side_lay = QVBoxLayout(sidebar)
        side_lay.setContentsMargins(12, 16, 12, 0)
        side_lay.setSpacing(8)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(9)
        self.brand_logo = QLabel()
        self.brand_logo.setPixmap(get_app_logo_pixmap(30, self._theme_name))
        self.brand_logo.setFixedSize(30, 30)
        brand_row.addWidget(self.brand_logo, 0, Qt.AlignmentFlag.AlignVCenter)

        brand_col = QVBoxLayout()
        brand_col.setSpacing(1)
        brand_name = QLabel(APP_NAME)
        brand_name.setStyleSheet("font-size: 14px; font-weight: 700;")
        brand_col.addWidget(brand_name)

        self.brand_ver_pill = QLabel(f"v{APP_VERSION}")
        self.brand_ver_pill.setObjectName("VersionPill")
        ver_row = QHBoxLayout()
        ver_row.setContentsMargins(0, 0, 0, 0)
        ver_row.setSpacing(0)
        ver_row.addWidget(self.brand_ver_pill)
        ver_row.addStretch(1)
        brand_col.addLayout(ver_row)
        brand_row.addLayout(brand_col, 1)

        self.theme_btn = QPushButton()
        self.theme_btn.setObjectName("IconButton")
        self.theme_btn.setProperty("flat", True)
        self.theme_btn.setFixedSize(32, 32)
        self.theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_btn.setToolTip("Switch theme")
        self.theme_btn.clicked.connect(self._toggle_theme)
        brand_row.addWidget(self.theme_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        side_lay.addLayout(brand_row)

        side_lay.addSpacing(8)

        # Nav items with sliding active pill indicator (child of nav_container)
        self.nav_container = QWidget(sidebar)
        nav_lay = QVBoxLayout(self.nav_container)
        nav_lay.setContentsMargins(0, 0, 0, 0)
        nav_lay.setSpacing(4)

        self._nav_indicator = QFrame(self.nav_container)
        self._nav_indicator.setObjectName("NavIndicator")

        self.nav_fetch_btn = self._make_nav_button("Fetch", "link", 0)
        self.nav_downloads_btn = self._make_nav_button("Downloads", "download", 1)
        self.nav_settings_btn = self._make_nav_button("Settings", "sliders", 2)

        # Rounded numeric badge next to Downloads (visible only when > 0)
        downloads_row = QHBoxLayout()
        downloads_row.setContentsMargins(0, 0, 6, 0)
        downloads_row.setSpacing(4)
        downloads_row.addWidget(self.nav_downloads_btn, 1)
        self.downloads_badge = QLabel("0")
        self.downloads_badge.setObjectName("NavBadge")
        self.downloads_badge.setFixedSize(22, 18)
        self.downloads_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.downloads_badge.setVisible(False)
        downloads_row.addWidget(self.downloads_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        downloads_container = QWidget()
        downloads_container.setLayout(downloads_row)
        downloads_container.setObjectName("NavContainer")
        self._downloads_nav_row = downloads_container

        nav_lay.addWidget(self.nav_fetch_btn)
        nav_lay.addWidget(downloads_container)
        nav_lay.addWidget(self.nav_settings_btn)
        self._nav_indicator.lower()
        side_lay.addWidget(self.nav_container)

        side_lay.addStretch(1)

        # --- Account footer ---
        self.sidebar_footer = QFrame()
        self.sidebar_footer.setObjectName("SidebarFooter")
        foot_lay = QHBoxLayout(self.sidebar_footer)
        foot_lay.setContentsMargins(4, 12, 4, 14)
        foot_lay.setSpacing(10)

        self.avatar_label = QLabel()
        self.avatar_label.setFixedSize(32, 32)
        foot_lay.addWidget(self.avatar_label)

        user_col = QVBoxLayout()
        user_col.setSpacing(1)
        signed_lbl = QLabel("Signed in as")
        signed_lbl.setObjectName("MutedLabel")
        self.sidebar_user_name = QLabel("")
        self.sidebar_user_name.setStyleSheet("font-weight: 600; font-size: 12px;")
        user_col.addWidget(signed_lbl)
        user_col.addWidget(self.sidebar_user_name)
        foot_lay.addLayout(user_col, 1)

        self.connection_dot = QLabel()
        self.connection_dot.setFixedSize(8, 8)
        self.connection_dot.setToolTip("Direct MTProto connection active")
        foot_lay.addWidget(self.connection_dot, 0, Qt.AlignmentFlag.AlignVCenter)

        side_lay.addWidget(self.sidebar_footer)
        shell_layout.addWidget(sidebar)

        # --- Content tabs with smooth fade transitions ---
        self.tab_stack = QStackedWidget()
        self.tab_fader = FadeStack(self.tab_stack)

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
        self.fetch_widget.switch_to_settings.connect(lambda: self.select_tab(2))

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
        self.downloads_widget.go_to_fetch_requested.connect(lambda: self.select_tab(0))

        self.settings_widget = SettingsWidget(
            self.paths,
            self.config_manager,
            self.tg_manager,
            self.download_manager,
        )
        self.settings_widget.theme_changed.connect(self.apply_theme)
        self.settings_widget.motion_changed.connect(self._on_motion_changed)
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

        # Floating toast overlay attached to window (bottom-center pill)
        self.toast = ToastBanner(self)
        self.root_stack.setCurrentIndex(0)
        self.select_tab(0)

    def _make_nav_button(self, label: str, icon_name: str, tab_index: int) -> QPushButton:
        btn = QPushButton(label)
        btn.setObjectName("NavButton")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setMinimumHeight(38)
        btn.clicked.connect(lambda: self.select_tab(tab_index))
        btn.setProperty("tab_index", tab_index)
        btn.setProperty("icon_name", icon_name)
        return btn

    # ------------------------------------------------------------------
    # Theme
    # ------------------------------------------------------------------
    def _theme_icon_name(self) -> str:
        return "sun" if self._theme_name == "dark" else "moon"

    def _toggle_theme(self) -> None:
        self.apply_theme(THEME_LIGHT if self._theme_name == THEME_DARK else THEME_DARK)

    def _on_theme_change_requested(self, theme_name: str) -> None:
        self.apply_theme(theme_name)

    def _on_motion_changed(self, reduce_motion: bool) -> None:
        set_motion_enabled(not reduce_motion)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 - Qt naming
        super().showEvent(event)
        apply_windows_dark_titlebar(int(self.winId()), self._theme_name == THEME_DARK)
        QTimer.singleShot(0, self._snap_nav_indicator_safe)

    def _snap_nav_indicator_safe(self) -> None:
        try:
            self._move_nav_indicator(instant=True)
        except RuntimeError:
            pass

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name if theme_name in (THEME_DARK, THEME_LIGHT) else THEME_DARK
        t = get_tokens(self._theme_name)

        self.config_manager.settings.theme = self._theme_name
        self.config_manager.save()

        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(self._theme_name))

        self.brand_logo.setPixmap(get_app_logo_pixmap(30, self._theme_name))
        self.api_setup_widget.set_theme(self._theme_name)
        self.auth_widget.set_theme(self._theme_name)
        self.fetch_widget.set_theme(self._theme_name)
        self.downloads_widget.set_theme(self._theme_name)
        self.settings_widget.set_theme(self._theme_name)
        self.toast.hide()

        self.theme_btn.setIcon(
            get_icon(self._theme_icon_name(), color=t.text_secondary, size=17)
        )
        if self._signed_in_name:
            self.avatar_label.setPixmap(
                render_avatar_pixmap(
                    self._signed_in_name,
                    bg_color=t.accent,
                    fg_color="#FFFFFF",
                    size=32,
                )
            )
        self._refresh_nav_styles(move_indicator=True)
        self._refresh_connection_dot()
        if self.isVisible():
            apply_windows_dark_titlebar(int(self.winId()), self._theme_name == THEME_DARK)

    def _refresh_nav_styles(self, *, move_indicator: bool = True) -> None:
        t = get_tokens(self._theme_name)
        items = (
            (0, self.nav_fetch_btn, "link"),
            (1, self.nav_downloads_btn, "download"),
            (2, self.nav_settings_btn, "sliders"),
        )
        for idx, btn, icon_name in items:
            active = idx == self._active_tab
            btn.setIcon(
                get_icon(icon_name, color=t.text if active else t.text_secondary, size=17)
            )
            if btn.property("active") != active:
                btn.setProperty("active", active)
                btn.style().unpolish(btn)
                btn.style().polish(btn)
        if move_indicator:
            self._move_nav_indicator(instant=True)
        self._update_badge_colors()

    def _update_badge_colors(self) -> None:
        t = get_tokens(self._theme_name)
        self.downloads_badge.setStyleSheet(
            f"background-color: {t.accent}; color: #FFFFFF;"
            " border-radius: 9px; font-size: 10px; font-weight: 700;"
        )
        self.connection_dot.setStyleSheet(
            f"background-color: {t.success}; border-radius: 4px; border: none;"
        )

    def _refresh_connection_dot(self) -> None:
        self._update_badge_colors()

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------
    def _move_nav_indicator(self, *, instant: bool) -> None:
        container = self._active_nav_button()
        if container is None:
            self._nav_indicator.hide()
            return
        geo = container.geometry()
        if geo.width() <= 0 or geo.height() <= 0:
            return
        self._nav_indicator.show()
        self._nav_indicator.lower()
        if instant:
            if self._nav_anim is not None:
                try:
                    self._nav_anim.stop()
                except RuntimeError:
                    pass
                self._nav_anim = None
            self._nav_indicator.setGeometry(geo)
        else:
            self._nav_anim = animate_geometry(
                self._nav_indicator,
                geo,
                duration=_NAV_ANIM_MS,
                easing=QEasingCurve.Type.OutQuart,
            )

    def _active_nav_button(self) -> Optional[QWidget]:
        mapping = {
            0: self.nav_fetch_btn,
            1: self._downloads_nav_row,
            2: self.nav_settings_btn,
        }
        return mapping.get(self._active_tab)

    def select_tab(self, index: int) -> None:
        changed = index != self._active_tab
        if changed:
            self._active_tab = index
            self.tab_fader.switch_to(index)
            self._move_nav_indicator(instant=False)
        else:
            self.tab_stack.setCurrentIndex(index)
        if index == 2:
            self.settings_widget.load_from_settings()
        self._refresh_nav_styles(move_indicator=not changed)

    def _on_active_count_changed(self, count: int) -> None:
        self._active_downloads = count
        self.downloads_badge.setVisible(count > 0)
        self.downloads_badge.setText(str(count) if count <= 99 else "99+")

    # ------------------------------------------------------------------
    # Toast
    # ------------------------------------------------------------------
    def _handle_fetch_toast(self, message: str, kind: str, action_code: str) -> None:
        if action_code == "open_downloads":
            self.show_toast(
                message,
                kind=kind,
                action_text="View",
                action_callback=lambda: self.select_tab(1),
            )
        else:
            self.show_toast(message, kind=kind)

    def _compute_toast_geometry(self) -> QRect:
        self.toast.adjustSize()
        width = min(460, max(260, self.toast.sizeHint().width() + 28))
        height = max(40, self.toast.sizeHint().height())
        x = max(16, (self.width() - width) // 2)
        y = max(16, self.height() - height - 24)
        return QRect(x, y, width, height)

    def show_toast(
        self,
        message: str,
        *,
        kind: str = "info",
        action_text: str = "",
        action_callback=None,
    ) -> None:
        # Prepare text/button visibility so sizeHint matches the final pill
        self.toast.message_label.setText(message)
        has_action = bool(action_text and action_callback is not None)
        self.toast.action_btn.setText(action_text if has_action else "")
        self.toast.action_btn.setVisible(has_action)
        target_geo = self._compute_toast_geometry()
        self.toast.show_toast(
            message,
            kind=kind,
            action_text=action_text,
            action_callback=action_callback,
            theme_name=self._theme_name,
            target_geometry=target_geo,
        )

    def _position_toast(self) -> None:
        if not self.toast.isVisible():
            return
        self.toast.setGeometry(self._compute_toast_geometry())

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        self._position_toast()
        self._update_sidebar_user_elide()
        self._move_nav_indicator(instant=True)

    def _update_sidebar_user_elide(self) -> None:
        if not self._signed_in_name:
            self.sidebar_user_name.setText("")
            return
        elided = self.sidebar_user_name.fontMetrics().elidedText(
            self._signed_in_name, Qt.TextElideMode.ElideRight, 118
        )
        self.sidebar_user_name.setText(elided)
        self.sidebar_user_name.setToolTip(self._signed_in_name)

    # ------------------------------------------------------------------
    # Page routing (preserved from v1.1.0)
    # ------------------------------------------------------------------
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
            self.show_toast("API credentials saved - sign in with your phone number", kind="success")

    def _on_api_setup_cancelled(self) -> None:
        self.root_stack.setCurrentIndex(self._return_page_after_api)

    async def initialize_session(self) -> None:
        """Route cleanly on launch: Guided API Setup -> Auth -> Main Shell."""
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
        t = get_tokens(self._theme_name)
        self._signed_in_name = info.display_name
        self.avatar_label.setPixmap(
            render_avatar_pixmap(
                info.display_name,
                bg_color=t.accent,
                fg_color="#FFFFFF",
                size=32,
            )
        )
        self._update_sidebar_user_elide()
        self.settings_widget.set_account_info(info)
        self.downloads_widget.reload_all()
        self.root_stack.setCurrentIndex(2)
        self.select_tab(0)
        QTimer.singleShot(0, self._snap_nav_indicator_safe)
        self.show_toast(f"Welcome, {info.display_name}", kind="success")

    def _on_logged_out(self) -> None:
        self._signed_in_name = ""
        self.sidebar_user_name.setText("")
        self.auth_widget.reset_to_phone()
        self.root_stack.setCurrentIndex(1)
        self.show_toast("Signed out successfully", kind="info")

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 - Qt naming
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
