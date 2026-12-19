"""TGDrop v1.2.0 Guided BYOK API Setup screen.

Calm centered floating card with animated EN / Sinhala segmented pill,
numbered hairline guide steps, one-click copy chips with a subtle checkmark
flash, privacy-scoped clipboard detection (identical to v1.1.0 semantics),
inline validation with a BotFather token warning banner, and a top-right
Sun / Moon theme toggle.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QHideEvent, QIcon, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.api_cred_parser import parse_api_credentials_text, validate_api_credentials
from app.config import ConfigManager
from app.icons import get_app_logo_pixmap, get_icon
from app.ui.components import IconButton
from app.ui.theme import get_tokens
from app.ui.widgets import AnimatedToggle, ErrorBanner, SegmentedPill

_GUIDE_TEXT = {
    "en": {
        "title": "Set Up Your Free Telegram API Key",
        "subtitle": (
            "Enter your own personal api_id and api_hash once. "
            "TGDrop is an unofficial tool using the Telegram API. "
            "Your API credentials and login session stay only on this device."
        ),
        "steps": [
            "Open my.telegram.org in your browser.",
            "Log in on the website with your phone number (+94...) and enter the "
            "web login code sent inside your Telegram app (not SMS).",
            "Open 'API development tools' and create an app using these values:",
            "Copy App api_id and App api_hash - TGDrop detects and fills them automatically.",
        ],
        "open_btn": "Open my.telegram.org",
        "tip": (
            "Tip: If the page shows ERROR, disable VPN or ad-blockers and avoid "
            "special characters in Short name."
        ),
        "data_note": (
            "Opening my.telegram.org uses a small amount of normal internet data once. "
            "Downloads connect directly to Telegram servers."
        ),
        "auto_clip": "Auto-fill from clipboard",
        "save_btn": "Save & Continue",
        "saved_note": "Saved locally on this device - never uploaded, never bundled.",
    },
    "si": {
        "title": "ඔබගේ නොමිලේ Telegram API Key සකසන්න",
        "subtitle": (
            "ඔබගේ පුද්ගලික api_id සහ api_hash එක් වරක් ඇතුළත් කරන්න. "
            "TGDrop යනු Telegram API භාවිතා කරන නිල නොවන මෘදුකාංගයකි. "
            "ඔබගේ API දත්ත සහ login session මෙම පරිගණකයේ පමණක් සුරැකේ."
        ),
        "steps": [
            "ඔබගේ browser එකෙන් my.telegram.org විවෘත කරන්න.",
            "ඔබගේ දුරකථන අංකය (+94...) යොදා, Telegram app එක තුළට ලැබෙන "
            "web login code එක (SMS නොවේ) ඇතුළත් කර ලොග් වන්න.",
            "'API development tools' වෙත ගොස් පහත අගයන් යොදා app එකක් සාදන්න:",
            "App api_id සහ App api_hash copy කරන්න - TGDrop ඒවා ස්වයංක්‍රීයව හඳුනාගෙන පුරවනු ඇත.",
        ],
        "open_btn": "my.telegram.org විවෘත කරන්න",
        "tip": (
            "ඉඟිය: ERROR පණිවිඩයක් පෙන්වන්නේ නම් VPN හෝ ad-blocker අක්‍රිය කර, "
            "Short name සඳහා ඉංග්‍රීසි අකුරු සහ ඉලක්කම් පමණක් භාවිතා කරන්න."
        ),
        "data_note": (
            "my.telegram.org විවෘත කිරීමට එක් වරක් පමණක් සාමාන්‍ය data ස්වල්පයක් වැය වේ. "
            "බාගත කිරීම් සෘජුවම Telegram සේවාදායක වෙත සම්බන්ධ වේ."
        ),
        "auto_clip": "Clipboard වෙතින් ස්වයංක්‍රීයව පුරවන්න",
        "save_btn": "සුරකින්න සහ ඉදිරියට යන්න",
        "saved_note": "මෙම පරිගණකයේ පමණක් සුරැකේ - කිසිදා upload නොකෙරේ.",
    },
}


class ApiSetupWidget(QWidget):
    """Guided 4-step BYOK API setup screen with privacy-scoped clipboard detection."""

    credentials_saved = Signal()
    cancelled = Signal()
    theme_change_requested = Signal(str)

    def __init__(
        self,
        config_manager: ConfigManager,
        *,
        theme_name: str = "dark",
        allow_cancel: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.config_manager = config_manager
        self._theme_name = theme_name
        self._allow_cancel = allow_cancel
        self._lang = "en"
        self._clipboard_connected = False
        self._last_clipboard_text = ""

        self._build_ui()
        self._apply_language("en")
        self._refresh_save_enabled()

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
        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(24, 20, 24, 24)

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
        host_layout.addLayout(top_row)

        host_layout.addStretch(1)
        center = QHBoxLayout()
        center.addStretch(1)

        card = QFrame()
        card.setObjectName("Card")
        card.setMaximumWidth(580)
        card.setMinimumWidth(480)
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(28, 26, 28, 24)
        c_lay.setSpacing(14)

        # Header: logo + title
        header_row = QHBoxLayout()
        header_row.setSpacing(12)
        self.brand_logo = QLabel()
        self.brand_logo.setPixmap(get_app_logo_pixmap(36, self._theme_name))
        self.brand_logo.setFixedSize(36, 36)
        header_row.addWidget(self.brand_logo, 0, Qt.AlignmentFlag.AlignVCenter)
        self.title_label = QLabel("")
        self.title_label.setObjectName("TitleLabel")
        self.title_label.setWordWrap(True)
        header_row.addWidget(self.title_label, 1)

        # Animated EN | Sinhala segmented pill
        self.lang_pill = SegmentedPill(
            [("en", "EN"), ("si", "සිංහල")],
            current="en",
            theme_name=self._theme_name,
        )
        self.lang_pill.selection_changed.connect(self._apply_language)
        header_row.addWidget(self.lang_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        c_lay.addLayout(header_row)

        self.subtitle_label = QLabel("")
        self.subtitle_label.setObjectName("MutedLabel")
        self.subtitle_label.setWordWrap(True)
        c_lay.addWidget(self.subtitle_label)

        # 4-step guide sub-card with top-aligned numbered hairline circles
        guide_card = QFrame()
        guide_card.setObjectName("SubCard")
        g_lay = QVBoxLayout(guide_card)
        g_lay.setContentsMargins(18, 16, 18, 16)
        g_lay.setSpacing(12)

        self.step_labels: list[QLabel] = []
        for idx in range(4):
            row = QHBoxLayout()
            row.setSpacing(10)
            circle = QLabel(str(idx + 1))
            circle.setObjectName("StepCircle")
            circle.setFixedSize(22, 22)
            circle.setAlignment(Qt.AlignmentFlag.AlignCenter)
            row.addWidget(circle, 0, Qt.AlignmentFlag.AlignTop)

            if idx == 2:
                step_col = QVBoxLayout()
                step_col.setSpacing(8)
                label = QLabel("")
                label.setWordWrap(True)
                label.setMinimumHeight(24)
                self.step_labels.append(label)
                step_col.addWidget(label)

                chips_row = QHBoxLayout()
                chips_row.setSpacing(8)
                self.copy_title_btn = self._make_copy_chip("TGDrop Client")
                self.copy_short_btn = self._make_copy_chip("tgdropapp")
                chips_row.addWidget(self.copy_title_btn)
                chips_row.addWidget(self.copy_short_btn)
                chips_row.addStretch(1)
                step_col.addLayout(chips_row)
                row.addLayout(step_col, 1)
            else:
                label = QLabel("")
                label.setWordWrap(True)
                label.setMinimumHeight(24)
                self.step_labels.append(label)
                row.addWidget(label, 1)

            if idx == 0:
                self.open_portal_btn = QPushButton("")
                self.open_portal_btn.setObjectName("PrimaryButton")
                self.open_portal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                self.open_portal_btn.setIcon(
                    get_icon("globe", color=self._on_primary(), size=15)
                )
                self.open_portal_btn.setIconSize(QSize(15, 15))
                self.open_portal_btn.clicked.connect(
                    lambda: QDesktopServices.openUrl(QUrl("https://my.telegram.org/apps"))
                )
                row.addWidget(self.open_portal_btn, 0, Qt.AlignmentFlag.AlignVCenter)

            g_lay.addLayout(row)

        self.tip_label = QLabel("")
        self.tip_label.setObjectName("WarningLabel")
        self.tip_label.setWordWrap(True)
        g_lay.addWidget(self.tip_label)
        c_lay.addWidget(guide_card)

        # Auto-clipboard toggle + detected pill
        clip_row = QHBoxLayout()
        clip_row.setSpacing(10)
        self.auto_clip_toggle = AnimatedToggle(
            theme_name=self._theme_name, checked=self.config_manager.settings.auto_clipboard_api
        )
        self.auto_clip_toggle.toggled.connect(self._on_auto_clip_toggled)
        clip_row.addWidget(self.auto_clip_toggle)

        self.auto_clip_label = QLabel("")
        clip_row.addWidget(self.auto_clip_label)
        clip_row.addStretch(1)

        self.detected_pill = StatusPillLocal(
            "Detected from clipboard", theme_name=self._theme_name
        )
        self.detected_pill.setVisible(False)
        clip_row.addWidget(self.detected_pill)
        c_lay.addLayout(clip_row)

        # API ID input with inline paste icon
        c_lay.addWidget(self._field_label("App api_id"))
        self.api_id_input = self._make_cred_input(
            placeholder="e.g. 12345678",
            initial=str(self.config_manager.settings.custom_api_id)
            if self.config_manager.settings.custom_api_id > 0
            else "",
            paste_tip="Paste api_id (or combined block) from clipboard",
            paste_target="id",
        )
        c_lay.addWidget(self.api_id_input)

        # API Hash input with inline paste icon
        c_lay.addWidget(self._field_label("App api_hash"))
        self.api_hash_input = self._make_cred_input(
            placeholder="32-character hexadecimal string",
            initial=self.config_manager.settings.custom_api_hash,
            paste_tip="Paste api_hash (or combined block) from clipboard",
            paste_target="hash",
        )
        c_lay.addWidget(self.api_hash_input)

        # Inline warning / validation error banner
        self.error_banner = ErrorBanner(theme_name=self._theme_name)
        c_lay.addWidget(self.error_banner)

        # Subtle data-usage note + local-save disclosure
        self.data_note_label = QLabel("")
        self.data_note_label.setObjectName("MutedLabel")
        self.data_note_label.setWordWrap(True)
        c_lay.addWidget(self.data_note_label)

        self.saved_note_label = QLabel("")
        self.saved_note_label.setObjectName("MutedLabel")
        self.saved_note_label.setWordWrap(True)
        c_lay.addWidget(self.saved_note_label)

        # Action row
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)

        self.cancel_btn = QPushButton("Back")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.setVisible(self._allow_cancel)
        self.cancel_btn.clicked.connect(self.cancelled.emit)
        btn_row.addWidget(self.cancel_btn)

        self.save_btn = QPushButton("Save & Continue")
        self.save_btn.setObjectName("PrimaryButton")
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(self.save_btn)
        c_lay.addLayout(btn_row)

        center.addWidget(card)
        center.addStretch(1)
        host_layout.addLayout(center)
        host_layout.addStretch(1)

        scroll.setWidget(host)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _muted(self) -> str:
        return get_tokens(self._theme_name).text_secondary

    def _on_primary(self) -> str:
        return get_tokens(self._theme_name).primary_text

    def _theme_icon_name(self) -> str:
        return "sun" if self._theme_name == "dark" else "moon"

    def _toggle_theme(self) -> None:
        self.theme_change_requested.emit("light" if self._theme_name == "dark" else "dark")

    def _field_label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setMinimumHeight(20)
        return lbl

    def _make_copy_chip(self, value: str) -> QPushButton:
        chip = QPushButton(value)
        chip.setObjectName("Chip")
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.setMinimumHeight(30)
        chip.clicked.connect(lambda: self._copy_preset(value, chip))
        return chip

    def _make_cred_input(self, *, placeholder: str, initial: str, paste_tip: str, paste_target: str):
        """Crisp input with a paste IconButton inset inside the field."""

        class _CredInput(QWidget):
            def __init__(inner, parent_widget=None):
                super().__init__(parent_widget)
                inner.input = QLineEdit()
                inner.input.setPlaceholderText(placeholder)
                inner.input.setClearButtonEnabled(False)
                if initial:
                    inner.input.setText(initial)
                inner.btn = IconButton(
                    "paste",
                    paste_tip,
                    color=get_tokens(self._theme_name).text_secondary,
                    fixed_size=32,
                    flat=True,
                )
                grid = QGridLayout(inner)
                grid.setContentsMargins(0, 0, 0, 0)
                grid.addWidget(inner.input, 0, 0)
                grid.addWidget(
                    inner.btn,
                    0,
                    0,
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                )
                inner.input.setStyleSheet("padding-right: 42px;")
                inner.btn.clicked.connect(inner._paste)

            def _paste(inner):
                outer_ref = getattr(inner, "outer", None)
                if outer_ref is not None:
                    outer_ref._paste_explicit(target=paste_target)

            def text(inner) -> str:  # type: ignore[override]
                return inner.input.text()

            def setText(inner, value: str) -> None:  # noqa: N802
                inner.input.setText(value)

            def clear(inner) -> None:
                inner.input.clear()

            def textChanged(inner):  # noqa: N802
                return inner.input.textChanged

            def returnPressed(inner):  # noqa: N802
                return inner.input.returnPressed

        wrap = _CredInput()
        wrap.outer = self
        wrap.input.textChanged.connect(self._refresh_save_enabled)
        wrap.input.returnPressed.connect(self._on_save)
        wrap.set_btn_color = lambda color: wrap.btn.set_icon_color(color)
        return wrap

    def _copy_preset(self, value: str, chip: QPushButton) -> None:
        self._last_clipboard_text = value
        QGuiApplication.clipboard().setText(value)
        chip.setText("Copied")
        chip.setIcon(get_icon("check", color=self._ok_color(), size=14))
        QTimer.singleShot(1400, lambda: self._restore_chip(chip, value))

    def _ok_color(self) -> str:
        return get_tokens(self._theme_name).success

    def _restore_chip(self, chip: QPushButton, original_text: str) -> None:
        try:
            chip.setText(original_text)
            chip.setIcon(QIcon())
        except RuntimeError:
            pass

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def set_allow_cancel(self, allow: bool) -> None:
        self._allow_cancel = allow
        self.cancel_btn.setVisible(allow)

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self.brand_logo.setPixmap(get_app_logo_pixmap(36, theme_name))
        self.theme_btn.set_icon_name(self._theme_icon_name(), self._muted())
        self.lang_pill.set_theme(theme_name)
        self.open_portal_btn.setIcon(get_icon("globe", color=self._on_primary(), size=15))
        self.api_id_input.set_btn_color(self._muted())
        self.api_hash_input.set_btn_color(self._muted())
        self.error_banner.set_theme(theme_name)
        self.auto_clip_toggle.set_theme(theme_name)
        self.detected_pill.set_theme(theme_name)

    def _apply_language(self, lang: str) -> None:
        lang = lang if lang in _GUIDE_TEXT else "en"
        self._lang = lang
        copy = _GUIDE_TEXT[self._lang]
        self.title_label.setText(copy["title"])
        self.subtitle_label.setText(copy["subtitle"])
        for idx, label in enumerate(self.step_labels):
            label.setText(copy["steps"][idx])
        self.open_portal_btn.setText(copy["open_btn"])
        self.tip_label.setText(copy["tip"])
        self.data_note_label.setText(copy["data_note"])
        self.auto_clip_label.setText(copy["auto_clip"])
        self.save_btn.setText(copy["save_btn"])
        self.saved_note_label.setText(copy["saved_note"])

    # ------------------------------------------------------------------
    # Clipboard watcher (privacy-scoped: ONLY active while visible)
    # ------------------------------------------------------------------
    def _on_auto_clip_toggled(self, checked: bool) -> None:
        self.config_manager.settings.auto_clipboard_api = bool(checked)
        self.config_manager.save()
        if checked and self.isVisible():
            self._inspect_clipboard(overwrite=False)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 - Qt naming
        super().showEvent(event)
        self._connect_clipboard_watcher()
        if self.auto_clip_toggle.isChecked():
            self._inspect_clipboard(overwrite=False)

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802 - Qt naming
        self._disconnect_clipboard_watcher()
        super().hideEvent(event)

    def _connect_clipboard_watcher(self) -> None:
        if self._clipboard_connected:
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.dataChanged.connect(self._on_clipboard_changed)
        win = self.window()
        if win is not None:
            win.installEventFilter(self)
        self._clipboard_connected = True

    def _disconnect_clipboard_watcher(self) -> None:
        if not self._clipboard_connected:
            return
        cb = QApplication.clipboard()
        if cb is not None:
            try:
                cb.dataChanged.disconnect(self._on_clipboard_changed)
            except RuntimeError:
                pass
        win = self.window()
        if win is not None:
            win.removeEventFilter(self)
        self._clipboard_connected = False

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt naming
        if (
            event.type() == QEvent.Type.WindowActivate
            and self.isVisible()
            and self.auto_clip_toggle.isChecked()
        ):
            self._inspect_clipboard(overwrite=False)
        return super().eventFilter(watched, event)

    def _on_clipboard_changed(self) -> None:
        if self.isVisible() and self.auto_clip_toggle.isChecked():
            self._inspect_clipboard(overwrite=False)

    def _paste_explicit(self, target: str) -> None:
        self._inspect_clipboard(overwrite=True, explicit_target=target)

    def _hide_detected_pill_safe(self) -> None:
        try:
            self.detected_pill.hide()
        except RuntimeError:
            pass

    def _inspect_clipboard(
        self, *, overwrite: bool = False, explicit_target: str = ""
    ) -> None:
        cb = QApplication.clipboard()
        if cb is None:
            return
        text = (cb.text() or "").strip()
        if not text:
            return
        if not overwrite and text == self._last_clipboard_text:
            return
        self._last_clipboard_text = text

        result = parse_api_credentials_text(text)
        if result.is_bot_token:
            self._show_error(result.warning)
            return

        filled = False
        if result.api_id is not None:
            if overwrite or not self.api_id_input.text().strip():
                if explicit_target in ("", "id") or result.api_hash is not None:
                    self.api_id_input.setText(str(result.api_id))
                    filled = True

        if result.api_hash is not None:
            if overwrite or not self.api_hash_input.text().strip():
                if explicit_target in ("", "hash") or result.api_id is not None:
                    self.api_hash_input.setText(result.api_hash)
                    filled = True

        if filled:
            self._clear_error()
            self.detected_pill.setVisible(True)
            self.detected_pill.raise_()
            QTimer.singleShot(3000, self._hide_detected_pill_safe)
            self._refresh_save_enabled()
        elif overwrite:
            self._show_error(
                "Clipboard does not contain a valid Telegram api_id (numbers) "
                "or 32-character api_hash."
            )

    # ------------------------------------------------------------------
    # Validation & save
    # ------------------------------------------------------------------
    def _refresh_save_enabled(self) -> None:
        ok, _err, _id, _hash = validate_api_credentials(
            self.api_id_input.text(), self.api_hash_input.text()
        )
        self.save_btn.setEnabled(ok)

    def _show_error(self, message: str) -> None:
        self.error_banner.show_message(message)

    def _clear_error(self) -> None:
        self.error_banner.clear()

    def _on_save(self) -> None:
        ok, err, api_id, api_hash = validate_api_credentials(
            self.api_id_input.text(), self.api_hash_input.text()
        )
        if not ok:
            self._show_error(err)
            return
        self._clear_error()
        self.config_manager.set_custom_credentials(api_id, api_hash)
        self.credentials_saved.emit()


class StatusPillLocal(QLabel):
    """Subtle success pill for the clipboard-detected state."""

    def __init__(
        self,
        text: str,
        *,
        theme_name: str = "dark",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(text, parent)
        self._theme_name = theme_name
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.apply_theme_colors()

    def apply_theme_colors(self) -> None:
        t = get_tokens(self._theme_name)
        self.setStyleSheet(
            f"background-color: {t.success_soft}; color: {t.success}; "
            "border-radius: 9px; padding: 3px 10px; font-size: 11px; font-weight: 600;"
        )

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self.apply_theme_colors()
