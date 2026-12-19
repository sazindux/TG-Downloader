"""TGDrop v1.2.0 Settings tab: grouped hairline preference cards.

Apple / Google style centered responsive column: Appearance, Downloads & Engine,
Playback, Network & Data Saver, API Credentials, and Account & Portable Data
with themed confirm dialogs replacing native message boxes.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.config import ConfigManager
from app.constants import (
    MAX_CONCURRENT_FILES,
    MAX_CONNECTIONS,
    MIN_CONCURRENT_FILES,
    MIN_CONNECTIONS,
    THEME_DARK,
    THEME_LIGHT,
)
from app.core.downloader import DownloadManager
from app.core.tg_client import TGClientManager
from app.models import UserAccountInfo
from app.paths import AppPaths
from app.ui.components import CollapsibleSection, IconButton, StatusPill
from app.ui.theme import get_tokens
from app.ui.widgets import AnimatedToggle, SegmentedPill, StyledConfirmDialog
from app.utils import detect_media_player, open_folder_in_os


class SettingsWidget(QWidget):
    """Clean grouped Settings screen."""

    theme_changed = Signal(str)
    motion_changed = Signal(bool)
    logged_out = Signal()
    open_api_guide_requested = Signal()
    toast_requested = Signal(str, str)

    def __init__(
        self,
        paths: AppPaths,
        config_manager: ConfigManager,
        tg_manager: TGClientManager,
        download_manager: DownloadManager,
        *,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.paths = paths
        self.config_manager = config_manager
        self.tg_manager = tg_manager
        self.download_manager = download_manager

        self._build_ui()
        self.load_from_settings()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        root.addWidget(scroll)

        body = QWidget()
        outer = QHBoxLayout(body)
        outer.setContentsMargins(28, 20, 28, 24)
        outer.addStretch(1)

        centered = QWidget()
        centered.setMinimumWidth(520)
        centered.setMaximumWidth(700)
        centered.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lay = QVBoxLayout(centered)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        title = QLabel("Settings")
        title.setObjectName("TitleLabel")
        lay.addWidget(title)
        lay.addSpacing(4)

        # 1. Appearance
        appearance_card = self._make_card("Appearance")
        theme_row = QHBoxLayout()
        theme_row.addWidget(QLabel("Interface Theme"))
        theme_row.addStretch(1)
        self.theme_pill = SegmentedPill(
            [(THEME_DARK, "Dark"), (THEME_LIGHT, "Light")],
            current=self.config_manager.settings.theme,
            theme_name=self.config_manager.settings.theme,
        )
        self.theme_pill.selection_changed.connect(self._on_theme_selected)
        theme_row.addWidget(self.theme_pill)
        appearance_card.layout().addLayout(theme_row)

        motion_row = QHBoxLayout()
        motion_row.setSpacing(12)
        self.reduce_motion_toggle = AnimatedToggle(
            theme_name=self.config_manager.settings.theme,
            checked=self.config_manager.settings.reduce_motion,
        )
        self.reduce_motion_toggle.toggled.connect(self._on_motion_toggled)
        motion_row.addWidget(self.reduce_motion_toggle, 0, Qt.AlignmentFlag.AlignTop)
        motion_col = QVBoxLayout()
        motion_col.setSpacing(2)
        motion_lbl = QLabel("Reduce motion")
        motion_col.addWidget(motion_lbl)
        motion_sub = QLabel("Instant theme and page swaps without transitions.")
        motion_sub.setObjectName("MutedLabel")
        motion_sub.setWordWrap(True)
        motion_col.addWidget(motion_sub)
        motion_row.addLayout(motion_col, 1)
        appearance_card.layout().addLayout(motion_row)
        lay.addWidget(appearance_card)

        # 2. Downloads & Engine
        dl_card = self._make_card("Downloads & Engine")
        dl_row = QHBoxLayout()
        dl_row.setSpacing(8)
        self.dl_dir_input = QLineEdit()
        self.dl_dir_input.setReadOnly(True)
        dl_row.addWidget(self.dl_dir_input, 1)

        browse_btn = QPushButton("Browse")
        browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        browse_btn.clicked.connect(self._browse_download_dir)
        dl_row.addWidget(browse_btn)

        open_dl_btn = QPushButton("Open")
        open_dl_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_dl_btn.clicked.connect(self._open_download_dir)
        dl_row.addWidget(open_dl_btn)
        dl_card.layout().addLayout(dl_row)

        eng_row = QHBoxLayout()
        eng_row.setSpacing(16)

        c_col = QVBoxLayout()
        c_col.setSpacing(6)
        c_col.addWidget(QLabel("Connections per file (1-8)"))
        self.conn_spin = QSpinBox()
        self.conn_spin.setRange(MIN_CONNECTIONS, MAX_CONNECTIONS)
        self.conn_spin.setFixedWidth(116)
        self.conn_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.conn_spin.valueChanged.connect(self._save_engine_settings)
        c_col.addWidget(self.conn_spin)
        eng_row.addLayout(c_col, 1)

        f_col = QVBoxLayout()
        f_col.setSpacing(6)
        f_col.addWidget(QLabel("Max simultaneous downloads (1-3)"))
        self.conc_spin = QSpinBox()
        self.conc_spin.setRange(MIN_CONCURRENT_FILES, MAX_CONCURRENT_FILES)
        self.conc_spin.setFixedWidth(116)
        self.conc_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.conc_spin.valueChanged.connect(self._save_engine_settings)
        f_col.addWidget(self.conc_spin)
        eng_row.addLayout(f_col, 1)
        dl_card.layout().addLayout(eng_row)
        lay.addWidget(dl_card)

        # 3. Playback
        play_card = self._make_card("Playback")
        p_row = QHBoxLayout()
        p_row.setSpacing(8)
        p_row.addWidget(QLabel("Stream player"))
        p_row.addStretch(1)
        self.player_combo = QComboBox()
        self.player_combo.addItem("Auto-detect (recommended)", "")
        self.player_combo.addItem("Custom player", "custom")
        self.player_combo.setMinimumWidth(190)
        self.player_combo.currentIndexChanged.connect(self._on_player_mode_changed)
        p_row.addWidget(self.player_combo)

        self.browse_player_btn = QPushButton("Browse")
        self.browse_player_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browse_player_btn.clicked.connect(self._browse_player_path)
        p_row.addWidget(self.browse_player_btn)
        play_card.layout().addLayout(p_row)

        self.player_path_input = QLineEdit()
        self.player_path_input.setPlaceholderText("Custom player executable (VLC, mpv, ...)")
        self.player_path_input.setReadOnly(True)
        self.player_path_input.setVisible(False)
        play_card.layout().addWidget(self.player_path_input)

        self.detected_player_label = QLabel("")
        self.detected_player_label.setObjectName("MutedLabel")
        self.detected_player_label.setWordWrap(True)
        play_card.layout().addWidget(self.detected_player_label)
        lay.addWidget(play_card)

        # 4. Network & Data Saver
        net_card = self._make_card("Network & Data Saver")
        direct_row = QHBoxLayout()
        direct_row.setSpacing(12)
        self.direct_toggle = AnimatedToggle(
            theme_name=self.config_manager.settings.theme,
            checked=self.config_manager.settings.direct_connection,
        )
        self.direct_toggle.toggled.connect(self._on_direct_toggled)
        direct_row.addWidget(self.direct_toggle, 0, Qt.AlignmentFlag.AlignTop)
        direct_col = QVBoxLayout()
        direct_col.setSpacing(2)
        direct_lbl = QLabel("Direct MTProto Connection - No Proxy")
        direct_col.addWidget(direct_lbl)
        direct_sub = QLabel(
            "Recommended for carrier Telegram data packages: all traffic goes directly "
            "to official Telegram MTProto servers with zero external telemetry."
        )
        direct_sub.setObjectName("MutedLabel")
        direct_sub.setWordWrap(True)
        direct_col.addWidget(direct_sub)
        direct_row.addLayout(direct_col, 1)
        net_card.layout().addLayout(direct_row)
        lay.addWidget(net_card)

        self.proxy_section = CollapsibleSection(
            "Optional Proxy (Advanced)",
            "Disabled by default",
            theme_name=self.config_manager.settings.theme,
        )
        proxy_warn = QLabel(
            "Enabling a proxy routes traffic away from direct Telegram IPs and may consume "
            "standard data instead of carrier Telegram packages."
        )
        proxy_warn.setObjectName("WarningLabel")
        proxy_warn.setWordWrap(True)
        self.proxy_section.content_layout.addWidget(proxy_warn)

        p_grid = QHBoxLayout()
        p_grid.setSpacing(8)
        self.proxy_scheme = QComboBox()
        self.proxy_scheme.addItems(["socks5", "http"])
        self.proxy_host = QLineEdit()
        self.proxy_host.setPlaceholderText("Proxy host (e.g. 127.0.0.1)")
        self.proxy_port = QSpinBox()
        self.proxy_port.setRange(1, 65535)
        self.proxy_port.setValue(1080)
        p_grid.addWidget(self.proxy_scheme)
        p_grid.addWidget(self.proxy_host, 1)
        p_grid.addWidget(self.proxy_port)
        self.proxy_section.content_layout.addLayout(p_grid)

        p_auth = QHBoxLayout()
        p_auth.setSpacing(8)
        self.proxy_user = QLineEdit()
        self.proxy_user.setPlaceholderText("Username (optional)")
        self.proxy_pass = QLineEdit()
        self.proxy_pass.setPlaceholderText("Password (optional)")
        self.proxy_pass.setEchoMode(QLineEdit.EchoMode.Password)
        p_auth.addWidget(self.proxy_user, 1)
        p_auth.addWidget(self.proxy_pass, 1)
        self.proxy_section.content_layout.addLayout(p_auth)

        apply_proxy_btn = QPushButton("Save & Reconnect Network")
        apply_proxy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        apply_proxy_btn.clicked.connect(self._save_network_settings)
        self.proxy_section.content_layout.addWidget(
            apply_proxy_btn, alignment=Qt.AlignmentFlag.AlignRight
        )
        lay.addWidget(self.proxy_section)

        # 5. API Credentials
        api_card = self._make_card("API Credentials")
        api_row = QHBoxLayout()
        api_row.setSpacing(8)
        api_row.addWidget(QLabel("Active source"))
        api_row.addStretch(1)
        self.api_source_pill = StatusPill("Local BYOK", bg_color="", fg_color="")
        api_row.addWidget(self.api_source_pill)

        t = get_tokens(self.config_manager.settings.theme)
        self.edit_api_btn = IconButton("external", "Edit via Setup Guide", color=t.text, fixed_size=32)
        self.edit_api_btn.clicked.connect(self.open_api_guide_requested.emit)
        api_row.addWidget(self.edit_api_btn)

        self.reset_api_btn = IconButton("refresh", "Reset saved credentials", color=t.danger, fixed_size=32)
        self.reset_api_btn.clicked.connect(self._clear_custom_api)
        api_row.addWidget(self.reset_api_btn)
        api_card.layout().addLayout(api_row)

        api_note = QLabel(
            "Credentials are validated and stored only inside TGDropData on this device."
        )
        api_note.setObjectName("MutedLabel")
        api_note.setWordWrap(True)
        api_card.layout().addWidget(api_note)
        lay.addWidget(api_card)

        # 6. Account & Portable Data
        acc_card = self._make_card("Account & Portable Data")
        self.account_label = QLabel("Signed in account: Loading...")
        acc_card.layout().addWidget(self.account_label)

        mode_text = "Portable mode" if self.paths.is_portable else "System user data fallback"
        self.data_path_label = QLabel(f"Active data folder ({mode_text}): {self.paths.data_dir}")
        self.data_path_label.setObjectName("MutedLabel")
        self.data_path_label.setWordWrap(True)
        acc_card.layout().addWidget(self.data_path_label)

        acc_btns = QHBoxLayout()
        open_data_btn = QPushButton("Open Data Folder")
        open_data_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_data_btn.clicked.connect(self._open_data_dir)
        acc_btns.addWidget(open_data_btn)
        acc_btns.addStretch(1)

        logout_btn = QPushButton("Log Out")
        logout_btn.setObjectName("DangerButton")
        logout_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        logout_btn.clicked.connect(self._confirm_logout)
        acc_btns.addWidget(logout_btn)
        acc_card.layout().addLayout(acc_btns)
        lay.addWidget(acc_card)

        lay.addStretch(1)

        outer.addWidget(centered, 1)
        outer.addStretch(1)
        scroll.setWidget(body)

    @staticmethod
    def _make_card(title: str) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(18, 16, 18, 16)
        c_lay.setSpacing(12)
        lbl = QLabel(title)
        lbl.setObjectName("SectionTitle")
        c_lay.addWidget(lbl)
        return card

    # ------------------------------------------------------------------
    # Public API (preserved)
    # ------------------------------------------------------------------
    def set_theme(self, theme_name: str) -> None:
        self.proxy_section.set_theme(theme_name)
        self.theme_pill.set_theme(theme_name)
        self.theme_pill.set_current(theme_name, animate=False, emit_signal=False)
        self.direct_toggle.set_theme(theme_name)
        self.reduce_motion_toggle.set_theme(theme_name)
        t = get_tokens(theme_name)
        self.edit_api_btn.set_icon_color(t.text)
        self.reset_api_btn.set_icon_color(t.danger)
        self._refresh_api_source()

    def set_account_info(self, info: Optional[UserAccountInfo]) -> None:
        if info is None:
            self.account_label.setText("Not signed in")
            return
        details = [info.display_name]
        if info.username:
            details.append(f"@{info.username}")
        if info.phone:
            details.append(info.masked_phone)
        self.account_label.setText("  ·  ".join(details))

    def load_from_settings(self) -> None:
        s = self.config_manager.settings
        self.dl_dir_input.setText(s.download_dir)

        self.conn_spin.blockSignals(True)
        self.conn_spin.setValue(s.connections_per_file)
        self.conn_spin.blockSignals(False)

        self.conc_spin.blockSignals(True)
        self.conc_spin.setValue(s.max_concurrent_files)
        self.conc_spin.blockSignals(False)

        is_custom = bool(s.custom_player_path)
        self.player_combo.blockSignals(True)
        self.player_combo.setCurrentIndex(1 if is_custom else 0)
        self.player_combo.blockSignals(False)
        self.player_path_input.setVisible(is_custom)
        self.player_path_input.setText(s.custom_player_path)
        self._refresh_detected_player()

        # Sync without emitting theme_changed (prevents redundant full-app QSS rebuild)
        self.theme_pill.set_current(s.theme, animate=False, emit_signal=False)

        self.reduce_motion_toggle.blockSignals(True)
        self.reduce_motion_toggle.setChecked(s.reduce_motion)
        self.reduce_motion_toggle.blockSignals(False)

        self.direct_toggle.blockSignals(True)
        self.direct_toggle.setChecked(s.direct_connection)
        self.direct_toggle.blockSignals(False)

        self.proxy_scheme.setCurrentText(s.proxy_scheme)
        self.proxy_host.setText(s.proxy_host)
        self.proxy_port.setValue(s.proxy_port)
        self.proxy_user.setText(s.proxy_username)
        self.proxy_pass.setText(s.proxy_password)

        self._refresh_api_source()
        self.set_account_info(self.tg_manager.account_info)

    # ------------------------------------------------------------------
    # Handlers
    # ------------------------------------------------------------------
    def _refresh_detected_player(self) -> None:
        path, label = detect_media_player(self.config_manager.settings.custom_player_path)
        if path:
            self.detected_player_label.setText(f"Active stream player: {label} ({path})")
        else:
            self.detected_player_label.setText(
                "Active stream player: Web browser fallback (install VLC or mpv for MKV/HEVC streaming)"
            )

    def _refresh_api_source(self) -> None:
        creds = self.config_manager.resolve_credentials()
        t = get_tokens(self._theme_name())
        source_colors = {
            "Saved on this device": (t.success_soft, t.success),
            "Custom override": (t.success_soft, t.success),
            "Built-in build config": (t.accent_soft, t.accent),
            "Environment": (t.accent_soft, t.accent),
            "Not configured": (t.input_bg, t.text_secondary),
        }
        bg, fg = source_colors.get(creds.source, (t.input_bg, t.text_secondary))
        self.api_source_pill.setText(creds.source)
        self.api_source_pill.apply_colors(bg, fg)

    def _theme_name(self) -> str:
        return self.config_manager.settings.theme

    def _browse_download_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Select Downloads Folder", self.dl_dir_input.text()
        )
        if chosen:
            self.config_manager.settings.download_dir = chosen
            self.config_manager.save()
            self.dl_dir_input.setText(chosen)
            self.toast_requested.emit("Downloads folder updated", "success")

    def _browse_player_path(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Select Media Player Executable",
            self.player_path_input.text(),
            "All Files (*)",
        )
        if chosen:
            self.config_manager.settings.custom_player_path = chosen
            self.config_manager.save()
            self.player_path_input.setText(chosen)
            self._refresh_detected_player()
            self.toast_requested.emit("Custom stream player saved", "success")

    def _on_player_mode_changed(self, index: int) -> None:
        mode = self.player_combo.itemData(index)
        if mode == "custom":
            self.player_path_input.setVisible(True)
            if not self.config_manager.settings.custom_player_path:
                self._browse_player_path()
                if not self.config_manager.settings.custom_player_path:
                    self.player_combo.blockSignals(True)
                    self.player_combo.setCurrentIndex(0)
                    self.player_combo.blockSignals(False)
                    self.player_path_input.setVisible(False)
        else:
            if self.config_manager.settings.custom_player_path:
                self.config_manager.settings.custom_player_path = ""
                self.config_manager.save()
                self.toast_requested.emit("Stream player reset to auto-detect", "info")
            self.player_path_input.clear()
            self.player_path_input.setVisible(False)
        self._refresh_detected_player()

    def _open_download_dir(self) -> None:
        ok, err = open_folder_in_os(self.config_manager.get_download_dir())
        if not ok:
            self.toast_requested.emit(err, "error")

    def _open_data_dir(self) -> None:
        ok, err = open_folder_in_os(self.paths.data_dir)
        if not ok:
            self.toast_requested.emit(err, "error")

    def _save_engine_settings(self) -> None:
        self.config_manager.settings.connections_per_file = self.conn_spin.value()
        self.config_manager.settings.max_concurrent_files = self.conc_spin.value()
        self.config_manager.save()

    def _on_theme_selected(self, theme: str) -> None:
        self.config_manager.settings.theme = theme
        self.config_manager.save()
        self.theme_changed.emit(theme)

    def _on_motion_toggled(self, checked: bool) -> None:
        self.config_manager.settings.reduce_motion = bool(checked)
        self.config_manager.save()
        self.motion_changed.emit(bool(checked))
        self.toast_requested.emit(
            "Reduce motion enabled" if checked else "Smooth transitions enabled", "info"
        )

    def _on_direct_toggled(self, checked: bool) -> None:
        direct = bool(checked)
        self.config_manager.settings.direct_connection = direct
        self.config_manager.save()
        if not direct:
            self.proxy_section.set_expanded(True)
        else:
            asyncio.create_task(self._reconnect_network())

    def _save_network_settings(self) -> None:
        s = self.config_manager.settings
        s.direct_connection = self.direct_toggle.isChecked()
        s.proxy_scheme = self.proxy_scheme.currentText()
        s.proxy_host = self.proxy_host.text().strip()
        s.proxy_port = self.proxy_port.value()
        s.proxy_username = self.proxy_user.text().strip()
        s.proxy_password = self.proxy_pass.text()
        self.config_manager.save()
        asyncio.create_task(self._reconnect_network())

    async def _reconnect_network(self) -> None:
        try:
            await self.download_manager.reset_pool()
            await self.tg_manager.reconnect_with_current_settings()
            self.toast_requested.emit("Network settings applied", "success")
        except Exception as exc:
            self.toast_requested.emit(f"Reconnect failed: {exc}", "error")

    def _clear_custom_api(self) -> None:
        self.config_manager.clear_custom_credentials()
        self._refresh_api_source()
        self.toast_requested.emit("Cleared saved API credentials", "info")

    def _confirm_logout(self) -> None:
        confirmed = StyledConfirmDialog.ask(
            title="Log Out of TGDrop",
            message=(
                "Active downloads will be paused and your local Telegram session will "
                "be removed from this device. Continue?"
            ),
            confirm_text="Log Out",
            cancel_text="Cancel",
            destructive=True,
            theme_name=self._theme_name(),
            parent=self,
        )
        if confirmed:
            asyncio.create_task(self._do_logout())

    async def _do_logout(self) -> None:
        await self.download_manager.pause_all()
        await self.download_manager.reset_pool()
        await self.tg_manager.logout()
        self.logged_out.emit()
