"""Settings tab: Downloads path, speed/engine, playback player, theme, network/proxy, API override, account."""

from __future__ import annotations

import asyncio
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.api_cred_parser import parse_api_credentials_text, validate_api_credentials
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
from app.ui.components import CollapsibleSection
from app.utils import detect_media_player, open_folder_in_os


class SettingsWidget(QWidget):
    """Clean grouped Settings screen."""

    theme_changed = Signal(str)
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

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)

        title = QLabel("Settings")
        title.setObjectName("TitleLabel")
        root.addWidget(title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 4, 0)
        lay.setSpacing(14)

        # 1. Downloads Folder card
        dl_card = self._make_card("Downloads Folder")
        dl_row = QHBoxLayout()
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
        lay.addWidget(dl_card)

        # 2. Speed & Engine card
        engine_card = self._make_card("Speed & Engine")
        eng_row = QHBoxLayout()
        eng_row.setSpacing(16)

        c_col = QVBoxLayout()
        c_col.addWidget(QLabel("Connections per file (1-8)"))
        self.conn_spin = QSpinBox()
        self.conn_spin.setRange(MIN_CONNECTIONS, MAX_CONNECTIONS)
        self.conn_spin.valueChanged.connect(self._save_engine_settings)
        c_col.addWidget(self.conn_spin)
        eng_row.addLayout(c_col, 1)

        f_col = QVBoxLayout()
        f_col.addWidget(QLabel("Max simultaneous downloads (1-3)"))
        self.conc_spin = QSpinBox()
        self.conc_spin.setRange(MIN_CONCURRENT_FILES, MAX_CONCURRENT_FILES)
        self.conc_spin.valueChanged.connect(self._save_engine_settings)
        f_col.addWidget(self.conc_spin)
        eng_row.addLayout(f_col, 1)

        engine_card.layout().addLayout(eng_row)
        lay.addWidget(engine_card)

        # 3. Playback card (Play While Downloading)
        play_card = self._make_card("Playback (Stream While Downloading)")
        self.detected_player_label = QLabel("")
        self.detected_player_label.setObjectName("MutedLabel")
        self.detected_player_label.setWordWrap(True)
        play_card.layout().addWidget(self.detected_player_label)

        p_row = QHBoxLayout()
        self.player_path_input = QLineEdit()
        self.player_path_input.setPlaceholderText("Auto-detect VLC / mpv / Browser (optional custom player path)")
        self.player_path_input.setReadOnly(True)
        p_row.addWidget(self.player_path_input, 1)

        browse_player_btn = QPushButton("Browse")
        browse_player_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        browse_player_btn.clicked.connect(self._browse_player_path)
        p_row.addWidget(browse_player_btn)

        clear_player_btn = QPushButton("Auto")
        clear_player_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_player_btn.clicked.connect(self._clear_player_path)
        p_row.addWidget(clear_player_btn)
        play_card.layout().addLayout(p_row)
        lay.addWidget(play_card)

        # 4. Appearance card
        theme_card = self._make_card("Appearance")
        t_row = QHBoxLayout()
        t_row.addWidget(QLabel("Interface Theme"))
        t_row.addStretch(1)
        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Telegram Dark", THEME_DARK)
        self.theme_combo.addItem("Telegram Light", THEME_LIGHT)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_selected)
        t_row.addWidget(self.theme_combo)
        theme_card.layout().addLayout(t_row)
        lay.addWidget(theme_card)

        # 5. Network card (Direct MTProto + collapsed optional Proxy)
        net_card = self._make_card("Network")
        self.direct_checkbox = QCheckBox("Direct MTProto Connection (No Proxy)")
        self.direct_checkbox.stateChanged.connect(self._on_direct_toggled)
        net_card.layout().addWidget(self.direct_checkbox)

        isp_note = QLabel(
            "Recommended for Sri Lankan and carrier Telegram data packages: all traffic goes "
            "directly to official Telegram MTProto servers with zero external telemetry or proxies."
        )
        isp_note.setObjectName("MutedLabel")
        isp_note.setWordWrap(True)
        net_card.layout().addWidget(isp_note)
        lay.addWidget(net_card)

        self.proxy_section = CollapsibleSection(
            "Optional Proxy (Advanced)",
            "Disabled by default",
            theme_name=self.config_manager.settings.theme,
        )
        proxy_warn = QLabel(
            "Warning: Enabling a proxy routes traffic away from direct Telegram IPs and may "
            "consume standard data instead of carrier Telegram packages."
        )
        proxy_warn.setObjectName("WarningLabel")
        proxy_warn.setWordWrap(True)
        self.proxy_section.content_layout.addWidget(proxy_warn)

        p_grid = QHBoxLayout()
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

        # 6. Advanced API Credentials override (collapsed by default)
        self.api_section = CollapsibleSection(
            "Advanced: API Credentials",
            "",
            theme_name=self.config_manager.settings.theme,
        )
        self.api_source_label = QLabel("")
        self.api_source_label.setObjectName("MutedLabel")
        self.api_section.content_layout.addWidget(self.api_source_label)

        api_row = QHBoxLayout()
        self.api_id_input = QLineEdit()
        self.api_id_input.setPlaceholderText("App api_id (numbers only)")
        self.api_hash_input = QLineEdit()
        self.api_hash_input.setPlaceholderText("App api_hash (32 hex chars)")
        api_row.addWidget(self.api_id_input, 1)
        api_row.addWidget(self.api_hash_input, 2)
        self.api_section.content_layout.addLayout(api_row)

        api_btns = QHBoxLayout()
        paste_api_btn = QPushButton("Auto-fill from Clipboard")
        paste_api_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        paste_api_btn.clicked.connect(self._autofill_api_from_clipboard)
        api_btns.addWidget(paste_api_btn)

        guide_btn = QPushButton("Open Setup Guide")
        guide_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        guide_btn.clicked.connect(self.open_api_guide_requested.emit)
        api_btns.addWidget(guide_btn)

        api_btns.addStretch(1)
        clear_api_btn = QPushButton("Clear")
        clear_api_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_api_btn.clicked.connect(self._clear_custom_api)
        save_api_btn = QPushButton("Save Credentials")
        save_api_btn.setObjectName("PrimaryButton")
        save_api_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_api_btn.clicked.connect(self._save_custom_api)
        api_btns.addWidget(clear_api_btn)
        api_btns.addWidget(save_api_btn)
        self.api_section.content_layout.addLayout(api_btns)
        lay.addWidget(self.api_section)

        # 7. Account & Portable Data card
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
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

    @staticmethod
    def _make_card(title: str) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(16, 14, 16, 14)
        c_lay.setSpacing(10)
        lbl = QLabel(title)
        lbl.setObjectName("SectionTitle")
        c_lay.addWidget(lbl)
        return card

    def set_theme(self, theme_name: str) -> None:
        self.proxy_section.set_theme(theme_name)
        self.api_section.set_theme(theme_name)

    def set_account_info(self, info: Optional[UserAccountInfo]) -> None:
        if info is None:
            self.account_label.setText("Not signed in")
            return
        details = [info.display_name]
        if info.username:
            details.append(f"@{info.username}")
        if info.phone:
            details.append(info.masked_phone)
        self.account_label.setText("  •  ".join(details))

    def load_from_settings(self) -> None:
        s = self.config_manager.settings
        self.dl_dir_input.setText(s.download_dir)

        self.conn_spin.blockSignals(True)
        self.conn_spin.setValue(s.connections_per_file)
        self.conn_spin.blockSignals(False)

        self.conc_spin.blockSignals(True)
        self.conc_spin.setValue(s.max_concurrent_files)
        self.conc_spin.blockSignals(False)

        self.player_path_input.setText(s.custom_player_path)
        self._refresh_detected_player()

        self.theme_combo.blockSignals(True)
        idx = self.theme_combo.findData(s.theme)
        if idx >= 0:
            self.theme_combo.setCurrentIndex(idx)
        self.theme_combo.blockSignals(False)

        self.direct_checkbox.blockSignals(True)
        self.direct_checkbox.setChecked(s.direct_connection)
        self.direct_checkbox.blockSignals(False)

        self.proxy_scheme.setCurrentText(s.proxy_scheme)
        self.proxy_host.setText(s.proxy_host)
        self.proxy_port.setValue(s.proxy_port)
        self.proxy_user.setText(s.proxy_username)
        self.proxy_pass.setText(s.proxy_password)

        self.api_id_input.setText(str(s.custom_api_id) if s.custom_api_id > 0 else "")
        self.api_hash_input.setText(s.custom_api_hash)
        self._refresh_api_source()
        self.set_account_info(self.tg_manager.account_info)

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
        self.api_source_label.setText(f"Active credential source: {creds.source}")
        if self.api_section.subtitle_label is not None:
            self.api_section.subtitle_label.setText(creds.source)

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

    def _clear_player_path(self) -> None:
        self.config_manager.settings.custom_player_path = ""
        self.config_manager.save()
        self.player_path_input.clear()
        self._refresh_detected_player()
        self.toast_requested.emit("Stream player reset to auto-detect", "info")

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

    def _on_theme_selected(self) -> None:
        theme = str(self.theme_combo.currentData() or THEME_DARK)
        self.config_manager.settings.theme = theme
        self.config_manager.save()
        self.theme_changed.emit(theme)

    def _on_direct_toggled(self) -> None:
        direct = self.direct_checkbox.isChecked()
        self.config_manager.settings.direct_connection = direct
        self.config_manager.save()
        if not direct:
            self.proxy_section.set_expanded(True)
        else:
            asyncio.create_task(self._reconnect_network())

    def _save_network_settings(self) -> None:
        s = self.config_manager.settings
        s.direct_connection = self.direct_checkbox.isChecked()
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

    def _autofill_api_from_clipboard(self) -> None:
        text = (QGuiApplication.clipboard().text() or "").strip()
        result = parse_api_credentials_text(text)
        if result.is_bot_token:
            self.toast_requested.emit(result.warning, "warning")
            return
        if not result.found_any:
            self.toast_requested.emit(
                "Clipboard does not contain a valid api_id or 32-char api_hash.", "warning"
            )
            return
        if result.api_id is not None:
            self.api_id_input.setText(str(result.api_id))
        if result.api_hash is not None:
            self.api_hash_input.setText(result.api_hash)
        self.toast_requested.emit("Detected credentials from clipboard", "success")

    def _save_custom_api(self) -> None:
        ok, err, api_id, api_hash = validate_api_credentials(
            self.api_id_input.text(), self.api_hash_input.text()
        )
        if not ok:
            self.toast_requested.emit(err, "error")
            return
        self.config_manager.set_custom_credentials(api_id, api_hash)
        self._refresh_api_source()
        self.toast_requested.emit("API credentials saved", "success")

    def _clear_custom_api(self) -> None:
        self.config_manager.clear_custom_credentials()
        self.api_id_input.clear()
        self.api_hash_input.clear()
        self._refresh_api_source()
        self.toast_requested.emit("Cleared saved API credentials", "info")

    def _confirm_logout(self) -> None:
        reply = QMessageBox.question(
            self,
            "Log Out of TGDrop",
            "Active downloads will be paused and your local Telegram session will be removed. Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        )
        if reply == QMessageBox.StandardButton.Yes:
            asyncio.create_task(self._do_logout())

    async def _do_logout(self) -> None:
        await self.download_manager.pause_all()
        await self.download_manager.reset_pool()
        await self.tg_manager.logout()
        self.logged_out.emit()
