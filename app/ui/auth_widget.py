"""TGDrop v1.2.0 authentication flow: Phone -> OTP -> 2FA.

Calm centered floating card with step dots, smooth FadeStack transitions,
animated error banner reveal, in-field eye toggle, inline button spinner
(no width jitter), flood-safe countdown, and keyboard-first interaction.
"""

from __future__ import annotations

import asyncio
import re
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont, QFontDatabase, QKeyEvent, QShowEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.config import ConfigManager
from app.core.tg_client import AuthFlowError, TGClientManager
from app.icons import get_app_logo_pixmap
from app.models import UserAccountInfo
from app.ui.animations import FadeStack
from app.ui.components import IconButton
from app.ui.theme import get_tokens
from app.ui.widgets import ErrorBanner, SpinnerButton

_PHONE_CLEAN_RE = re.compile(r"[^\d+]")
_STEP_TOTAL = 3


class AuthWidget(QWidget):
    """Centered minimalist sign-in screen: Phone Number -> OTP Code -> 2FA Password."""

    authenticated = Signal(object)  # UserAccountInfo
    edit_api_requested = Signal()
    theme_change_requested = Signal(str)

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
        self._busy = False
        self._active_phone = ""

        self._flood_timer = QTimer(self)
        self._flood_timer.setInterval(1000)
        self._flood_timer.timeout.connect(self._on_flood_tick)

        self._build_ui()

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

        host = QWidget()
        host_lay = QVBoxLayout(host)
        host_lay.setContentsMargins(24, 20, 24, 24)

        # Floating theme toggle pinned to the top-right of the screen
        top_row = QHBoxLayout()
        top_row.addStretch(1)
        self.theme_btn = IconButton(
            self._theme_icon_name(),
            "Switch theme",
            color=self._muted(),
            fixed_size=36,
            flat=True,
        )
        self.theme_btn.clicked.connect(self._toggle_theme)
        top_row.addWidget(self.theme_btn)
        host_lay.addLayout(top_row)

        host_lay.addStretch(1)
        center_row = QHBoxLayout()
        center_row.addStretch(1)

        card = QFrame()
        card.setObjectName("Card")
        card.setFixedWidth(452)
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(32, 30, 32, 26)
        card_lay.setSpacing(12)

        header_row = QHBoxLayout()
        header_row.setSpacing(10)
        self.brand_logo = QLabel()
        self.brand_logo.setPixmap(get_app_logo_pixmap(34, self._theme_name))
        self.brand_logo.setFixedSize(34, 34)
        header_row.addWidget(self.brand_logo, 0, Qt.AlignmentFlag.AlignVCenter)

        title = QLabel("Sign in to TGDrop")
        title.setObjectName("TitleLabel")
        header_row.addWidget(title, 1)

        # Step indicator dots (Phone / OTP / 2FA)
        dots_row = QHBoxLayout()
        dots_row.setSpacing(6)
        self.step_dots: list[QLabel] = []
        for _ in range(_STEP_TOTAL):
            dot = QLabel()
            dot.setObjectName("StepDot")
            dot.setFixedSize(10, 10)
            dots_row.addWidget(dot)
            self.step_dots.append(dot)
        header_row.addLayout(dots_row)
        card_lay.addLayout(header_row)

        subtitle = QLabel("Direct MTProto connection to official Telegram servers")
        subtitle.setObjectName("MutedLabel")
        subtitle.setWordWrap(True)
        card_lay.addWidget(subtitle)

        card_lay.addSpacing(4)
        self.stack = QStackedWidget()
        self.stack_fader = FadeStack(self.stack)
        card_lay.addWidget(self.stack)

        self._build_phone_page()
        self._build_otp_page()
        self._build_2fa_page()

        # Smooth error banner (reserves height with animated reveal)
        self.error_banner = ErrorBanner(theme_name=self._theme_name)
        card_lay.addWidget(self.error_banner)

        self.edit_api_btn = QPushButton("Edit API Credentials")
        self.edit_api_btn.setObjectName("GhostButton")
        self.edit_api_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_api_btn.clicked.connect(self.edit_api_requested.emit)
        card_lay.addWidget(self.edit_api_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        disclosure = QLabel(
            "Unofficial tool using the Telegram API. Credentials stay only on this device."
        )
        disclosure.setObjectName("MutedLabel")
        disclosure.setAlignment(Qt.AlignmentFlag.AlignCenter)
        disclosure.setWordWrap(True)
        card_lay.addWidget(disclosure)

        center_row.addWidget(card)
        center_row.addStretch(1)
        host_lay.addLayout(center_row)
        host_lay.addStretch(1)

        scroll.setWidget(host)
        self._set_step(0)

    def _build_phone_page(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(10)

        lbl = QLabel("Phone Number")
        lay.addWidget(lbl)

        self.phone_input = QLineEdit()
        self.phone_input.setPlaceholderText("+94 77 123 4567")
        self.phone_input.setClearButtonEnabled(False)
        self.phone_input.returnPressed.connect(self._trigger_send_code)
        self.phone_input.textChanged.connect(self._on_phone_text_changed)
        lay.addWidget(self.phone_input)

        hint = QLabel("Use the international format, for example +94 77 123 4567.")
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        self.send_code_btn = SpinnerButton("Continue", theme_name=self._theme_name)
        self.send_code_btn.clicked.connect(self._trigger_send_code)
        lay.addWidget(self.send_code_btn)
        self.stack.addWidget(page)
        self.phone_page = page

    def _build_otp_page(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(10)

        self.otp_hint = QLabel("Enter the login code sent to your Telegram app.")
        self.otp_hint.setObjectName("MutedLabel")
        self.otp_hint.setWordWrap(True)
        lay.addWidget(self.otp_hint)

        self.otp_input = QLineEdit()
        self.otp_input.setPlaceholderText("12345")
        self.otp_input.setMaxLength(9)
        self.otp_input.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.otp_input.setFont(self._mono_font())
        self.otp_input.returnPressed.connect(self._trigger_verify_code)
        self.otp_input.textChanged.connect(self._on_otp_text_changed)
        lay.addWidget(self.otp_input)

        row = QHBoxLayout()
        self.change_num_btn = QPushButton("Change")
        self.change_num_btn.setObjectName("GhostButton")
        self.change_num_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.change_num_btn.clicked.connect(self._back_to_phone)
        row.addWidget(self.change_num_btn)
        row.addStretch(1)
        self.resend_btn = QPushButton("Resend code")
        self.resend_btn.setObjectName("GhostButton")
        self.resend_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.resend_btn.clicked.connect(self._trigger_resend_code)
        row.addWidget(self.resend_btn)
        lay.addLayout(row)

        self.verify_code_btn = SpinnerButton("Verify Code", theme_name=self._theme_name)
        self.verify_code_btn.clicked.connect(self._trigger_verify_code)
        lay.addWidget(self.verify_code_btn)
        self.stack.addWidget(page)
        self.otp_page = page

    def _build_2fa_page(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(10)

        hint = QLabel("Your account is protected with two-step verification.")
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        wrap = QFrame()
        wrap.setObjectName("PasswordWrap")
        grid = QGridLayout(wrap)
        grid.setContentsMargins(0, 0, 0, 0)
        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Cloud Password")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.returnPressed.connect(self._trigger_verify_2fa)
        self.password_input.setStyleSheet("padding-right: 42px;")
        self.eye_btn = IconButton("eye", "Show password", color=self._muted(), fixed_size=32, flat=True)
        self.eye_btn.clicked.connect(self._toggle_password_visibility)
        grid.addWidget(self.password_input, 0, 0)
        grid.addWidget(self.eye_btn, 0, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(wrap)

        self.verify_2fa_btn = SpinnerButton("Sign In", theme_name=self._theme_name)
        self.verify_2fa_btn.clicked.connect(self._trigger_verify_2fa)
        lay.addWidget(self.verify_2fa_btn)

        back_btn = QPushButton("Back to Phone Number")
        back_btn.setObjectName("GhostButton")
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.clicked.connect(self._back_to_phone)
        lay.addWidget(back_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(page)
        self.twofa_page = page

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _mono_font() -> QFont:
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setPointSize(15)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3.0)
        return font

    def _muted(self) -> str:
        return get_tokens(self._theme_name).text_secondary

    def _theme_icon_name(self) -> str:
        return "sun" if self._theme_name == "dark" else "moon"

    def _set_step(self, index: int) -> None:
        for i, dot in enumerate(self.step_dots):
            current = i == index
            done = i < index
            if dot.property("current") != current or dot.property("done") != done:
                dot.setProperty("current", current)
                dot.setProperty("done", done)
                dot.style().unpolish(dot)
                dot.style().polish(dot)

    def _toggle_theme(self) -> None:
        self.theme_change_requested.emit("light" if self._theme_name == "dark" else "dark")

    @staticmethod
    def normalize_phone(raw: str) -> str:
        """Strip stray spaces/dashes; keep E.164-ish digits and a leading +."""
        cleaned = _PHONE_CLEAN_RE.sub("", (raw or "").strip())
        digits = cleaned.replace("+", "")
        return f"+{digits}" if digits else ""

    # ------------------------------------------------------------------
    # Public API (preserved from v1.1.0)
    # ------------------------------------------------------------------
    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self.brand_logo.setPixmap(get_app_logo_pixmap(34, theme_name))
        self.theme_btn.set_icon_name(self._theme_icon_name(), self._muted())
        self.error_banner.set_theme(theme_name)
        self.eye_btn.set_icon_color(self._muted())
        self.send_code_btn.set_theme(theme_name)
        self.verify_code_btn.set_theme(theme_name)
        self.verify_2fa_btn.set_theme(theme_name)

    def reset_to_phone(self) -> None:
        self._clear_error()
        self._set_busy(False)
        self.otp_input.clear()
        self.password_input.clear()
        self.stack.setCurrentIndex(0)
        self._set_step(0)
        self.phone_input.setFocus()

    # ------------------------------------------------------------------
    # Interactions
    # ------------------------------------------------------------------
    def _on_phone_text_changed(self, text: str) -> None:
        cleaned = _PHONE_CLEAN_RE.sub("", text)
        if "+" in cleaned:
            leading_plus = cleaned.startswith("+")
            cleaned = ("+" if leading_plus else "") + cleaned.replace("+", "")
        cursor = self.phone_input.cursorPosition()
        if cleaned != text:
            self.phone_input.blockSignals(True)
            self.phone_input.setText(cleaned)
            self.phone_input.blockSignals(False)
            self.phone_input.setCursorPosition(min(cursor, len(cleaned)))

    def _on_otp_text_changed(self, text: str) -> None:
        digits = "".join(ch for ch in text if ch.isdigit())
        if digits != text:
            self.otp_input.blockSignals(True)
            self.otp_input.setText(digits)
            self.otp_input.blockSignals(False)
            return
        if len(digits) == 5 and self.verify_code_btn.isEnabled():
            self._trigger_verify_code()

    def _toggle_password_visibility(self) -> None:
        self._password_visible = not self._password_visible
        mode = QLineEdit.EchoMode.Normal if self._password_visible else QLineEdit.EchoMode.Password
        self.password_input.setEchoMode(mode)
        self.eye_btn.set_icon_name("eye-off" if self._password_visible else "eye", self._muted())

    def _show_error(self, message: str) -> None:
        self.error_banner.show_message(message)

    def _clear_error(self) -> None:
        self.error_banner.clear()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.change_num_btn.setEnabled(not busy)
        self.edit_api_btn.setEnabled(not busy)
        if self._flood_remaining > 0:
            self.resend_btn.setEnabled(False)
        else:
            self.resend_btn.setEnabled(not busy)

    def _back_to_phone(self) -> None:
        if self._busy:
            return
        self._clear_error()
        self._set_step(0)
        self.otp_input.clear()
        self.password_input.clear()
        self.stack_fader.switch_to(0)
        self.phone_input.setFocus()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt naming
        if event.key() == Qt.Key.Key_Escape:
            if self.stack.currentIndex() in (1, 2):
                self._back_to_phone()
                return
        super().keyPressEvent(event)

    def _focus_phone_safe(self) -> None:
        try:
            if self.isVisible() and self.stack.currentIndex() == 0:
                self.phone_input.setFocus()
        except RuntimeError:
            pass

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 - Qt naming
        super().showEvent(event)
        if self.stack.currentIndex() == 0:
            QTimer.singleShot(50, self._focus_phone_safe)

    # ------------------------------------------------------------------
    # Async flow (guarded against double submission)
    # ------------------------------------------------------------------
    def _trigger_send_code(self) -> None:
        if self._busy:
            return
        if not self.config_manager.resolve_credentials().is_valid:
            self.edit_api_requested.emit()
            return
        phone = self.normalize_phone(self.phone_input.text())
        if len(phone.replace("+", "")) < 7:
            self._show_error("Enter a valid international phone number, for example +94 77 123 4567.")
            return
        asyncio.create_task(self._do_send_code(phone))

    def _trigger_resend_code(self) -> None:
        if self._busy or self._flood_remaining > 0:
            return
        asyncio.create_task(
            self._do_send_code(self._active_phone or self.normalize_phone(self.phone_input.text()))
        )

    async def _do_send_code(self, phone: str) -> None:
        self._clear_error()
        self._set_busy(True)
        self.send_code_btn.set_busy(True, text="Sending code...")
        try:
            await self.tg_manager.send_code(phone)
            self._active_phone = phone
            self.otp_hint.setText(f"Enter the verification code sent for {phone}.")
            self.otp_input.clear()
            self.stack_fader.switch_to(1)
            self._set_step(1)
            self.otp_input.setFocus()
        except AuthFlowError as exc:
            self._show_error(exc.message)
            if exc.flood_seconds > 0:
                self._start_flood_countdown(exc.flood_seconds)
        except Exception as exc:
            self._show_error(f"Unexpected error: {exc}")
        finally:
            self.send_code_btn.set_busy(False, text="Continue")
            self._set_busy(False)

    def _trigger_verify_code(self) -> None:
        if self._busy:
            return
        code = "".join(ch for ch in self.otp_input.text() if ch.isdigit())
        if not code:
            self._show_error("Enter the code from your Telegram app.")
            return
        asyncio.create_task(self._do_verify_code(code))

    async def _do_verify_code(self, code: str) -> None:
        self._clear_error()
        self._set_busy(True)
        self.verify_code_btn.set_busy(True, text="Verifying...")
        try:
            info: UserAccountInfo = await self.tg_manager.verify_code(code)
            self.authenticated.emit(info)
        except AuthFlowError as exc:
            if exc.needs_2fa:
                self.password_input.clear()
                self.stack_fader.switch_to(2)
                self._set_step(2)
                self.password_input.setFocus()
            else:
                self._show_error(exc.message)
                if exc.flood_seconds > 0:
                    self._start_flood_countdown(exc.flood_seconds)
        except Exception as exc:
            self._show_error(f"Verification failed: {exc}")
        finally:
            self.verify_code_btn.set_busy(False, text="Verify Code")
            self._set_busy(False)

    def _trigger_verify_2fa(self) -> None:
        if self._busy:
            return
        if not self.password_input.text():
            self._show_error("Enter your cloud password to continue.")
            return
        asyncio.create_task(self._do_verify_2fa())

    async def _do_verify_2fa(self) -> None:
        self._clear_error()
        self._set_busy(True)
        self.verify_2fa_btn.set_busy(True, text="Signing in...")
        try:
            info: UserAccountInfo = await self.tg_manager.verify_2fa_password(self.password_input.text())
            self.authenticated.emit(info)
        except AuthFlowError as exc:
            self._show_error(exc.message)
            if exc.flood_seconds > 0:
                self._start_flood_countdown(exc.flood_seconds)
        except Exception as exc:
            self._show_error(f"Sign-in failed: {exc}")
        finally:
            self.verify_2fa_btn.set_busy(False, text="Sign In")
            self._set_busy(False)

    def _start_flood_countdown(self, seconds: int) -> None:
        self._flood_remaining = max(1, int(seconds))
        self._update_flood_text()
        self._flood_timer.start()

    def _update_flood_text(self) -> None:
        self._show_error(
            f"Rate limited by Telegram. Try again in {self._flood_remaining}s."
        )
        self.resend_btn.setText(f"Resend code ({self._flood_remaining}s)")
        self.resend_btn.setEnabled(False)

    def _on_flood_tick(self) -> None:
        self._flood_remaining -= 1
        if self._flood_remaining <= 0:
            self._flood_timer.stop()
            self.resend_btn.setText("Resend code")
            self.resend_btn.setEnabled(True)
            if self._flood_remaining == 0:
                self._clear_error()
        else:
            self._update_flood_text()
