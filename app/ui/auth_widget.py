"""Zero-API-prompt Telegram authentication flow: Phone -> OTP -> 2FA (with fallback API modal)."""

from __future__ import annotations

import asyncio
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.config import ConfigManager
from app.core.tg_client import AuthFlowError, TGClientManager
from app.icons import get_app_logo_pixmap, get_icon
from app.models import UserAccountInfo
from app.ui.components import IconButton
from app.ui.theme import get_palette


class ApiCredentialsDialog(QDialog):
    """Inline modal shown ONLY if no API credentials exist or on API_ID_PUBLISHED_FLOOD."""

    def __init__(
        self,
        config_manager: ConfigManager,
        *,
        theme_name: str = "dark",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.config_manager = config_manager
        self.setWindowTitle("Telegram API Credentials")
        self.setModal(True)
        self.setFixedWidth(440)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)

        title = QLabel("Configure Telegram API Credentials")
        title.setObjectName("TitleLabel")
        layout.addWidget(title)

        note = QLabel(
            "This build does not have bundled API credentials. "
            "Create a free API ID and API Hash at my.telegram.org and enter them below."
        )
        note.setObjectName("MutedLabel")
        note.setWordWrap(True)
        layout.addWidget(note)

        self.api_id_input = QLineEdit()
        self.api_id_input.setPlaceholderText("API ID (numbers only)")
        if config_manager.settings.custom_api_id > 0:
            self.api_id_input.setText(str(config_manager.settings.custom_api_id))
        layout.addWidget(QLabel("API ID"))
        layout.addWidget(self.api_id_input)

        self.api_hash_input = QLineEdit()
        self.api_hash_input.setPlaceholderText("API Hash (32-character hex string)")
        self.api_hash_input.setText(config_manager.settings.custom_api_hash)
        layout.addWidget(QLabel("API Hash"))
        layout.addWidget(self.api_hash_input)

        self.error_label = QLabel("")
        self.error_label.setObjectName("ErrorLabel")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        layout.addWidget(self.error_label)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save Credentials")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        layout.addLayout(btn_row)

    def _on_save(self) -> None:
        raw_id = self.api_id_input.text().strip()
        raw_hash = self.api_hash_input.text().strip()
        if not raw_id.isdigit() or int(raw_id) <= 0:
            self.error_label.setText("API ID must be a positive integer.")
            self.error_label.setVisible(True)
            return
        if len(raw_hash) < 16:
            self.error_label.setText("API Hash appears too short. Copy the full hash from my.telegram.org.")
            self.error_label.setVisible(True)
            return
        self.config_manager.set_custom_credentials(int(raw_id), raw_hash)
        self.accept()


class AuthWidget(QWidget):
    """Centered Telegram-style sign-in screen: Phone Number -> OTP Code -> 2FA Password."""

    authenticated = Signal(object)  # UserAccountInfo

    def __init__(
        self,
        tg_manager: TGClientManager,
        config_manager: ConfigManager,
        *,
        theme_name: str = "dark",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.tg_manager = tg_manager
        self.config_manager = config_manager
        self._theme_name = theme_name
        self._flood_remaining = 0
        self._password_visible = False

        self._flood_timer = QTimer(self)
        self._flood_timer.setInterval(1000)
        self._flood_timer.timeout.connect(self._on_flood_tick)

        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.addStretch(1)

        center_row = QHBoxLayout()
        center_row.addStretch(1)

        card = QFrame()
        card.setObjectName("Card")
        card.setFixedWidth(420)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(32, 32, 32, 32)
        card_layout.setSpacing(14)

        logo_label = QLabel()
        logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_label.setPixmap(get_app_logo_pixmap(56))
        card_layout.addWidget(logo_label)

        title = QLabel("Sign in to TGDrop")
        title.setObjectName("TitleLabel")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(title)

        subtitle = QLabel("Direct MTProto connection to official Telegram servers")
        subtitle.setObjectName("MutedLabel")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setWordWrap(True)
        card_layout.addWidget(subtitle)

        self.stack = QStackedWidget()
        card_layout.addWidget(self.stack)

        # Page 0: Phone number
        phone_page = QWidget()
        p_lay = QVBoxLayout(phone_page)
        p_lay.setContentsMargins(0, 8, 0, 0)
        p_lay.setSpacing(10)

        p_lay.addWidget(QLabel("Phone Number"))
        self.phone_input = QLineEdit()
        self.phone_input.setPlaceholderText("+94 77 123 4567")
        self.phone_input.returnPressed.connect(self._trigger_send_code)
        p_lay.addWidget(self.phone_input)

        self.send_code_btn = QPushButton("Continue")
        self.send_code_btn.setObjectName("PrimaryButton")
        self.send_code_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_code_btn.clicked.connect(self._trigger_send_code)
        p_lay.addWidget(self.send_code_btn)
        self.stack.addWidget(phone_page)

        # Page 1: OTP Code
        otp_page = QWidget()
        o_lay = QVBoxLayout(otp_page)
        o_lay.setContentsMargins(0, 8, 0, 0)
        o_lay.setSpacing(10)

        self.otp_hint = QLabel("Enter the login code sent to your Telegram app.")
        self.otp_hint.setObjectName("MutedLabel")
        self.otp_hint.setWordWrap(True)
        o_lay.addWidget(self.otp_hint)

        self.otp_input = QLineEdit()
        self.otp_input.setPlaceholderText("12345")
        self.otp_input.setMaxLength(8)
        self.otp_input.returnPressed.connect(self._trigger_verify_code)
        self.otp_input.textChanged.connect(self._on_otp_text_changed)
        o_lay.addWidget(self.otp_input)

        self.verify_code_btn = QPushButton("Verify Code")
        self.verify_code_btn.setObjectName("PrimaryButton")
        self.verify_code_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.verify_code_btn.clicked.connect(self._trigger_verify_code)
        o_lay.addWidget(self.verify_code_btn)

        otp_links = QHBoxLayout()
        self.resend_btn = QPushButton("Resend Code")
        self.resend_btn.setObjectName("GhostButton")
        self.resend_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.resend_btn.clicked.connect(self._trigger_resend_code)

        self.change_num_btn = QPushButton("Change Number")
        self.change_num_btn.setObjectName("GhostButton")
        self.change_num_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.change_num_btn.clicked.connect(self._back_to_phone)

        otp_links.addWidget(self.resend_btn)
        otp_links.addStretch(1)
        otp_links.addWidget(self.change_num_btn)
        o_lay.addLayout(otp_links)
        self.stack.addWidget(otp_page)

        # Page 2: 2FA Password
        twofa_page = QWidget()
        t_lay = QVBoxLayout(twofa_page)
        t_lay.setContentsMargins(0, 8, 0, 0)
        t_lay.setSpacing(10)

        t_hint = QLabel("Your account is protected with two-step verification.")
        t_hint.setObjectName("MutedLabel")
        t_hint.setWordWrap(True)
        t_lay.addWidget(t_hint)

        pw_row = QHBoxLayout()
        pw_row.setSpacing(6)
        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Cloud Password")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.returnPressed.connect(self._trigger_verify_2fa)
        pw_row.addWidget(self.password_input, 1)

        p = get_palette(self._theme_name)
        self.eye_btn = IconButton("eye", "Show password", color=p.text_secondary)
        self.eye_btn.clicked.connect(self._toggle_password_visibility)
        pw_row.addWidget(self.eye_btn)
        t_lay.addLayout(pw_row)

        self.verify_2fa_btn = QPushButton("Sign In")
        self.verify_2fa_btn.setObjectName("PrimaryButton")
        self.verify_2fa_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.verify_2fa_btn.clicked.connect(self._trigger_verify_2fa)
        t_lay.addWidget(self.verify_2fa_btn)

        back_btn = QPushButton("Back to Phone Number")
        back_btn.setObjectName("GhostButton")
        back_btn.clicked.connect(self._back_to_phone)
        t_lay.addWidget(back_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(twofa_page)

        # Inline error and optional API credential edit link
        self.error_label = QLabel("")
        self.error_label.setObjectName("ErrorLabel")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        card_layout.addWidget(self.error_label)

        self.edit_api_btn = QPushButton("Edit API Credentials")
        self.edit_api_btn.setObjectName("GhostButton")
        self.edit_api_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_api_btn.setVisible(False)
        self.edit_api_btn.clicked.connect(self.open_api_dialog)
        card_layout.addWidget(self.edit_api_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        center_row.addWidget(card)
        center_row.addStretch(1)
        outer.addLayout(center_row)
        outer.addStretch(1)

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        p = get_palette(theme_name)
        icon_name = "eye_off" if self._password_visible else "eye"
        self.eye_btn.set_icon_name(icon_name, p.text_secondary)

    def ensure_credentials_or_prompt(self) -> bool:
        """Return True if credentials are ready; otherwise show the fallback API modal."""
        if self.config_manager.resolve_credentials().is_valid:
            self.edit_api_btn.setVisible(False)
            return True
        return self.open_api_dialog()

    def open_api_dialog(self) -> bool:
        dlg = ApiCredentialsDialog(
            self.config_manager, theme_name=self._theme_name, parent=self
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._clear_error()
            self.edit_api_btn.setVisible(False)
            asyncio.create_task(self.tg_manager.disconnect())
            return True
        return False

    def reset_to_phone(self) -> None:
        self._clear_error()
        self.otp_input.clear()
        self.password_input.clear()
        self.stack.setCurrentIndex(0)
        self.phone_input.setFocus()

    def _back_to_phone(self) -> None:
        self._clear_error()
        self.otp_input.clear()
        self.password_input.clear()
        self.stack.setCurrentIndex(0)

    def _toggle_password_visibility(self) -> None:
        self._password_visible = not self._password_visible
        mode = (
            QLineEdit.EchoMode.Normal
            if self._password_visible
            else QLineEdit.EchoMode.Password
        )
        self.password_input.setEchoMode(mode)
        p = get_palette(self._theme_name)
        self.eye_btn.set_icon_name("eye_off" if self._password_visible else "eye", p.text_secondary)

    def _show_error(self, message: str, *, show_api_edit: bool = False) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(True)
        self.edit_api_btn.setVisible(show_api_edit)

    def _clear_error(self) -> None:
        self.error_label.setText("")
        self.error_label.setVisible(False)
        self.edit_api_btn.setVisible(False)

    def _set_busy(self, busy: bool) -> None:
        self.send_code_btn.setEnabled(not busy and self._flood_remaining <= 0)
        self.verify_code_btn.setEnabled(not busy and self._flood_remaining <= 0)
        self.verify_2fa_btn.setEnabled(not busy and self._flood_remaining <= 0)
        self.resend_btn.setEnabled(not busy and self._flood_remaining <= 0)

    def _start_flood_countdown(self, seconds: int) -> None:
        self._flood_remaining = max(1, seconds)
        self._set_busy(False)
        self._flood_timer.start()

    def _on_flood_tick(self) -> None:
        self._flood_remaining -= 1
        if self._flood_remaining <= 0:
            self._flood_timer.stop()
            self._clear_error()
            self._set_busy(False)
        else:
            self._show_error(
                f"Rate limited by Telegram. Try again in {self._flood_remaining}s."
            )

    def _on_otp_text_changed(self, text: str) -> None:
        digits = "".join(ch for ch in text if ch.isdigit())
        if len(digits) == 5 and self.verify_code_btn.isEnabled():
            self._trigger_verify_code()

    def _trigger_send_code(self) -> None:
        if not self.ensure_credentials_or_prompt():
            self._show_error(
                "API credentials are required to sign in.", show_api_edit=True
            )
            return
        asyncio.create_task(self._do_send_code())

    def _trigger_resend_code(self) -> None:
        asyncio.create_task(self._do_send_code())

    async def _do_send_code(self) -> None:
        self._clear_error()
        self._set_busy(True)
        self.send_code_btn.setText("Sending code...")
        try:
            phone = self.phone_input.text().strip()
            await self.tg_manager.send_code(phone)
            self.otp_hint.setText(f"Enter the verification code sent for {phone}.")
            self.otp_input.clear()
            self.stack.setCurrentIndex(1)
            self.otp_input.setFocus()
        except AuthFlowError as exc:
            self._show_error(exc.message, show_api_edit=exc.api_credential_error)
            if exc.flood_seconds > 0:
                self._start_flood_countdown(exc.flood_seconds)
        except Exception as exc:
            self._show_error(f"Unexpected error: {exc}")
        finally:
            self.send_code_btn.setText("Continue")
            self._set_busy(False)

    def _trigger_verify_code(self) -> None:
        asyncio.create_task(self._do_verify_code())

    async def _do_verify_code(self) -> None:
        self._clear_error()
        self._set_busy(True)
        self.verify_code_btn.setText("Verifying...")
        try:
            info: UserAccountInfo = await self.tg_manager.verify_code(self.otp_input.text())
            self.authenticated.emit(info)
        except AuthFlowError as exc:
            if exc.needs_2fa:
                self.password_input.clear()
                self.stack.setCurrentIndex(2)
                self.password_input.setFocus()
            else:
                self._show_error(exc.message, show_api_edit=exc.api_credential_error)
                if exc.flood_seconds > 0:
                    self._start_flood_countdown(exc.flood_seconds)
        except Exception as exc:
            self._show_error(f"Verification failed: {exc}")
        finally:
            self.verify_code_btn.setText("Verify Code")
            self._set_busy(False)

    def _trigger_verify_2fa(self) -> None:
        asyncio.create_task(self._do_verify_2fa())

    async def _do_verify_2fa(self) -> None:
        self._clear_error()
        self._set_busy(True)
        self.verify_2fa_btn.setText("Signing in...")
        try:
            info: UserAccountInfo = await self.tg_manager.verify_2fa_password(
                self.password_input.text()
            )
            self.authenticated.emit(info)
        except AuthFlowError as exc:
            self._show_error(exc.message)
            if exc.flood_seconds > 0:
                self._start_flood_countdown(exc.flood_seconds)
        except Exception as exc:
            self._show_error(f"Sign-in failed: {exc}")
        finally:
            self.verify_2fa_btn.setText("Sign In")
            self._set_busy(False)
