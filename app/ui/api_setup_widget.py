"""Guided BYOK Telegram API Setup screen with EN / Sinhala toggle & privacy-scoped clipboard detect."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QHideEvent, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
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
from app.ui.components import IconButton, StatusPill
from app.ui.theme import get_palette

_GUIDE_TEXT = {
    "en": {
        "title": "Set Up Your Free Telegram API Key",
        "subtitle": (
            "Enter your own personal api_id and api_hash once. "
            "TGDrop is an unofficial tool using the Telegram API. "
            "Your API credentials and login session stay only on this device."
        ),
        "step1": "1. Open my.telegram.org in your browser.",
        "open_btn": "Open my.telegram.org",
        "step2": (
            "2. Log in on the website with your phone number (+94...) and enter the "
            "web login code sent inside your Telegram app (not SMS)."
        ),
        "step3": "3. Open 'API development tools' and create an app using these values:",
        "tip": (
            "Tip: If the page shows ERROR, disable VPN or ad-blockers and avoid "
            "special characters in Short name."
        ),
        "step4": (
            "4. Copy App api_id and App api_hash - TGDrop detects and fills them automatically."
        ),
        "data_note": (
            "Opening my.telegram.org uses a small amount of normal internet data once. "
            "Downloads connect directly to Telegram servers."
        ),
        "auto_clip": "Auto-fill from clipboard",
        "save_btn": "Save & Continue",
    },
    "si": {
        "title": "ඔබගේ නොමිලේ Telegram API Key සකසන්න",
        "subtitle": (
            "ඔබගේ පුද්ගලික api_id සහ api_hash එක් වරක් ඇතුළත් කරන්න. "
            "TGDrop යනු Telegram API භාවිතා කරන නිල නොවන මෘදුකාංගයකි. "
            "ඔබගේ API දත්ත සහ login session මෙම පරිගණකයේ පමණක් සුරැකේ."
        ),
        "step1": "1. ඔබගේ browser එකෙන් my.telegram.org විවෘත කරන්න.",
        "open_btn": "my.telegram.org විවෘත කරන්න",
        "step2": (
            "2. ඔබගේ දුරකථන අංකය (+94...) යොදා, Telegram app එක තුළට ලැබෙන "
            "web login code එක (SMS නොවේ) ඇතුළත් කර ලොග් වන්න."
        ),
        "step3": "3. 'API development tools' වෙත ගොස් පහත අගයන් යොදා app එකක් සාදන්න:",
        "tip": (
            "ඉඟිය: ERROR පණිවිඩයක් පෙන්වන්නේ නම් VPN හෝ ad-blocker අක්‍රිය කර, "
            "Short name සඳහා ඉංග්‍රීසි අකුරු සහ ඉලක්කම් පමණක් භාවිතා කරන්න."
        ),
        "step4": (
            "4. App api_id සහ App api_hash copy කරන්න - TGDrop ඒවා ස්වයංක්‍රීයව හඳුනාගෙන පුරවනු ඇත."
        ),
        "data_note": (
            "my.telegram.org විවෘත කිරීමට එක් වරක් පමණක් සාමාන්‍ය data ස්වල්පයක් වැය වේ. "
            "බාගත කිරීම් සෘජුවම Telegram සේවාදායක වෙත සම්බන්ධ වේ."
        ),
        "auto_clip": "Clipboard වෙතින් ස්වයංක්‍රීයව පුරවන්න",
        "save_btn": "සුරකින්න සහ ඉදිරියට යන්න",
    },
}


class ApiSetupWidget(QWidget):
    """Guided 4-step BYOK API setup screen with privacy-scoped clipboard detection."""

    credentials_saved = Signal()
    cancelled = Signal()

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

    def _build_ui(self) -> None:
        p = get_palette(self._theme_name)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)

        host = QWidget()
        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(24, 24, 24, 24)
        host_layout.addStretch(1)

        center = QHBoxLayout()
        center.addStretch(1)

        card = QFrame()
        card.setObjectName("Card")
        card.setMaximumWidth(620)
        card.setMinimumWidth(520)
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(28, 24, 28, 24)
        c_lay.setSpacing(14)

        # Header row: logo + title + EN/Sinhala toggle
        top_row = QHBoxLayout()
        top_row.setSpacing(12)
        logo = QLabel()
        logo.setPixmap(get_app_logo_pixmap(40))
        top_row.addWidget(logo)

        self.title_label = QLabel("")
        self.title_label.setObjectName("TitleLabel")
        self.title_label.setWordWrap(True)
        top_row.addWidget(self.title_label, 1)

        self.lang_en_btn = QPushButton("EN")
        self.lang_en_btn.setObjectName("FilterChip")
        self.lang_en_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lang_en_btn.clicked.connect(lambda: self._apply_language("en"))
        top_row.addWidget(self.lang_en_btn)

        self.lang_si_btn = QPushButton("සිංහල")
        self.lang_si_btn.setObjectName("FilterChip")
        self.lang_si_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lang_si_btn.clicked.connect(lambda: self._apply_language("si"))
        top_row.addWidget(self.lang_si_btn)
        c_lay.addLayout(top_row)

        self.subtitle_label = QLabel("")
        self.subtitle_label.setObjectName("MutedLabel")
        self.subtitle_label.setWordWrap(True)
        c_lay.addWidget(self.subtitle_label)

        # 4-Step Guide sub-card
        guide_card = QFrame()
        guide_card.setObjectName("SubCard")
        g_lay = QVBoxLayout(guide_card)
        g_lay.setContentsMargins(16, 14, 16, 14)
        g_lay.setSpacing(10)

        step1_row = QHBoxLayout()
        self.step1_label = QLabel("")
        self.step1_label.setWordWrap(True)
        step1_row.addWidget(self.step1_label, 1)

        self.open_portal_btn = QPushButton("")
        self.open_portal_btn.setObjectName("PrimaryButton")
        self.open_portal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_portal_btn.setIcon(get_icon("globe", color="#FFFFFF", size=15))
        self.open_portal_btn.setIconSize(QSize(15, 15))
        self.open_portal_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl("https://my.telegram.org/apps"))
        )
        step1_row.addWidget(self.open_portal_btn)
        g_lay.addLayout(step1_row)

        self.step2_label = QLabel("")
        self.step2_label.setWordWrap(True)
        g_lay.addWidget(self.step2_label)

        self.step3_label = QLabel("")
        self.step3_label.setWordWrap(True)
        g_lay.addWidget(self.step3_label)

        # One-click copy chips for App title & Short name
        chips_row = QHBoxLayout()
        chips_row.setSpacing(10)

        self.copy_title_btn = QPushButton("App title: TGDrop Client")
        self.copy_title_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_title_btn.setIcon(get_icon("copy", color=p.text, size=14))
        self.copy_title_btn.setIconSize(QSize(14, 14))
        self.copy_title_btn.clicked.connect(
            lambda: self._copy_preset("TGDrop Client", self.copy_title_btn, "App title: TGDrop Client")
        )
        chips_row.addWidget(self.copy_title_btn)

        self.copy_short_btn = QPushButton("Short name: tgdropapp")
        self.copy_short_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_short_btn.setIcon(get_icon("copy", color=p.text, size=14))
        self.copy_short_btn.setIconSize(QSize(14, 14))
        self.copy_short_btn.clicked.connect(
            lambda: self._copy_preset("tgdropapp", self.copy_short_btn, "Short name: tgdropapp")
        )
        chips_row.addWidget(self.copy_short_btn)
        chips_row.addStretch(1)
        g_lay.addLayout(chips_row)

        self.tip_label = QLabel("")
        self.tip_label.setObjectName("WarningLabel")
        self.tip_label.setWordWrap(True)
        g_lay.addWidget(self.tip_label)

        self.step4_label = QLabel("")
        self.step4_label.setWordWrap(True)
        g_lay.addWidget(self.step4_label)

        c_lay.addWidget(guide_card)

        # Auto-clipboard toggle + detected pill
        clip_row = QHBoxLayout()
        self.auto_clip_cb = QCheckBox("")
        self.auto_clip_cb.setChecked(self.config_manager.settings.auto_clipboard_api)
        self.auto_clip_cb.stateChanged.connect(self._on_auto_clip_toggled)
        clip_row.addWidget(self.auto_clip_cb)
        clip_row.addStretch(1)

        self.detected_pill = StatusPill(
            "Detected from clipboard",
            bg_color="#183524" if self._theme_name == "dark" else "#E6F7EA",
            fg_color=p.success,
        )
        self.detected_pill.setVisible(False)
        clip_row.addWidget(self.detected_pill)
        c_lay.addLayout(clip_row)

        # API ID input row
        c_lay.addWidget(QLabel("App api_id"))
        id_row = QHBoxLayout()
        id_row.setSpacing(6)
        self.api_id_input = QLineEdit()
        self.api_id_input.setPlaceholderText("e.g. 12345678")
        if self.config_manager.settings.custom_api_id > 0:
            self.api_id_input.setText(str(self.config_manager.settings.custom_api_id))
        self.api_id_input.textChanged.connect(self._refresh_save_enabled)
        self.api_id_input.returnPressed.connect(self._on_save)
        id_row.addWidget(self.api_id_input, 1)

        self.paste_id_btn = IconButton("paste", "Paste api_id (or combined block) from clipboard", color=p.text_secondary)
        self.paste_id_btn.clicked.connect(lambda: self._paste_explicit(target="id"))
        id_row.addWidget(self.paste_id_btn)
        c_lay.addLayout(id_row)

        # API Hash input row
        c_lay.addWidget(QLabel("App api_hash"))
        hash_row = QHBoxLayout()
        hash_row.setSpacing(6)
        self.api_hash_input = QLineEdit()
        self.api_hash_input.setPlaceholderText("32-character hexadecimal string")
        if self.config_manager.settings.custom_api_hash:
            self.api_hash_input.setText(self.config_manager.settings.custom_api_hash)
        self.api_hash_input.textChanged.connect(self._refresh_save_enabled)
        self.api_hash_input.returnPressed.connect(self._on_save)
        hash_row.addWidget(self.api_hash_input, 1)

        self.paste_hash_btn = IconButton("paste", "Paste api_hash (or combined block) from clipboard", color=p.text_secondary)
        self.paste_hash_btn.clicked.connect(lambda: self._paste_explicit(target="hash"))
        hash_row.addWidget(self.paste_hash_btn)
        c_lay.addLayout(hash_row)

        # Inline warning / validation error
        self.error_label = QLabel("")
        self.error_label.setObjectName("ErrorLabel")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        c_lay.addWidget(self.error_label)

        # Subtle data-usage note
        self.data_note_label = QLabel("")
        self.data_note_label.setObjectName("MutedLabel")
        self.data_note_label.setWordWrap(True)
        c_lay.addWidget(self.data_note_label)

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

    def set_allow_cancel(self, allow: bool) -> None:
        self._allow_cancel = allow
        self.cancel_btn.setVisible(allow)

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        p = get_palette(theme_name)
        self.copy_title_btn.setIcon(get_icon("copy", color=p.text, size=14))
        self.copy_short_btn.setIcon(get_icon("copy", color=p.text, size=14))
        self.paste_id_btn.set_icon_color(p.text_secondary)
        self.paste_hash_btn.set_icon_color(p.text_secondary)
        self.detected_pill.apply_colors(
            "#183524" if theme_name == "dark" else "#E6F7EA",
            p.success,
        )

    def _apply_language(self, lang: str) -> None:
        self._lang = lang if lang in _GUIDE_TEXT else "en"
        copy = _GUIDE_TEXT[self._lang]
        self.title_label.setText(copy["title"])
        self.subtitle_label.setText(copy["subtitle"])
        self.step1_label.setText(copy["step1"])
        self.open_portal_btn.setText(copy["open_btn"])
        self.step2_label.setText(copy["step2"])
        self.step3_label.setText(copy["step3"])
        self.tip_label.setText(copy["tip"])
        self.step4_label.setText(copy["step4"])
        self.data_note_label.setText(copy["data_note"])
        self.auto_clip_cb.setText(copy["auto_clip"])
        self.save_btn.setText(copy["save_btn"])

        for key, btn in (("en", self.lang_en_btn), ("si", self.lang_si_btn)):
            btn.setProperty("active", key == self._lang)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _copy_preset(self, value: str, btn: QPushButton, original_label: str) -> None:
        self._last_clipboard_text = value
        QGuiApplication.clipboard().setText(value)
        btn.setText("Copied")
        QTimer.singleShot(1400, lambda: btn.setText(original_label))

    def _on_auto_clip_toggled(self) -> None:
        self.config_manager.settings.auto_clipboard_api = self.auto_clip_cb.isChecked()
        self.config_manager.save()
        if self.auto_clip_cb.isChecked() and self.isVisible():
            self._inspect_clipboard(overwrite=False)

    # --- Privacy-scoped clipboard watcher (ONLY active while this widget is visible) ---

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._connect_clipboard_watcher()
        if self.auto_clip_cb.isChecked():
            self._inspect_clipboard(overwrite=False)

    def hideEvent(self, event: QHideEvent) -> None:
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

    def eventFilter(self, watched, event) -> bool:
        if (
            event.type() == QEvent.Type.WindowActivate
            and self.isVisible()
            and self.auto_clip_cb.isChecked()
        ):
            self._inspect_clipboard(overwrite=False)
        return super().eventFilter(watched, event)

    def _on_clipboard_changed(self) -> None:
        if self.isVisible() and self.auto_clip_cb.isChecked():
            self._inspect_clipboard(overwrite=False)

    def _paste_explicit(self, target: str) -> None:
        self._inspect_clipboard(overwrite=True, explicit_target=target)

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
            QTimer.singleShot(3000, lambda: self.detected_pill.setVisible(False))
            self._refresh_save_enabled()
        elif overwrite:
            # Explicit paste clicked on unrecognized text: show helpful message
            self._show_error(
                "Clipboard does not contain a valid Telegram api_id (numbers) or 32-character api_hash."
            )

    def _refresh_save_enabled(self) -> None:
        ok, _err, _id, _hash = validate_api_credentials(
            self.api_id_input.text(), self.api_hash_input.text()
        )
        self.save_btn.setEnabled(ok)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(True)

    def _clear_error(self) -> None:
        self.error_label.setText("")
        self.error_label.setVisible(False)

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
