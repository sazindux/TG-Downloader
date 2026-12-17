"""Reusable UI components: SVG icon buttons, status pills, collapsible sections, and toast banner."""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.icons import get_icon
from app.ui.theme import ThemePalette, get_palette


class IconButton(QPushButton):
    """Square icon-only button rendered with a crisp inline SVG."""

    def __init__(
        self,
        icon_name: str,
        tooltip: str,
        *,
        color: str = "#F5F7FA",
        size: int = 18,
        fixed_size: int = 34,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._icon_size = size
        self.setObjectName("IconButton")
        self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(fixed_size, fixed_size)
        self.setIconSize(QSize(size, size))
        self.set_icon_color(color)

    def set_icon_name(self, icon_name: str, color: str) -> None:
        self._icon_name = icon_name
        self.set_icon_color(color)

    def set_icon_color(self, color: str) -> None:
        self.setIcon(get_icon(self._icon_name, color=color, size=self._icon_size))


class StatusPill(QLabel):
    """Compact rounded status/metadata pill label."""

    def __init__(
        self,
        text: str,
        *,
        bg_color: str = "#243140",
        fg_color: str = "#8FA1B3",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.apply_colors(bg_color, fg_color)

    def apply_colors(self, bg_color: str, fg_color: str) -> None:
        self.setStyleSheet(
            f"background-color: {bg_color}; color: {fg_color}; "
            "border-radius: 9px; padding: 2px 9px; font-size: 11px; font-weight: 600;"
        )


class CollapsibleSection(QFrame):
    """Clean collapsible card used in Settings for optional Proxy and Advanced API sections."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        *,
        theme_name: str = "dark",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._expanded = False
        self._theme_name = theme_name

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(8)

        self.toggle_btn = QPushButton(title)
        self.toggle_btn.setObjectName("GhostButton")
        self.toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_btn.setStyleSheet("text-align: left; font-weight: 600; padding: 2px 4px;")
        self.toggle_btn.clicked.connect(self.toggle)
        header_row.addWidget(self.toggle_btn)

        if subtitle:
            self.subtitle_label = QLabel(subtitle)
            self.subtitle_label.setObjectName("MutedLabel")
            header_row.addWidget(self.subtitle_label)
        else:
            self.subtitle_label = None

        header_row.addStretch(1)
        root.addLayout(header_row)

        self.content_widget = QWidget()
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(4, 4, 4, 2)
        self.content_layout.setSpacing(10)
        self.content_widget.setVisible(False)
        root.addWidget(self.content_widget)

        self._refresh_chevron()

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self._refresh_chevron()

    def _refresh_chevron(self) -> None:
        p = get_palette(self._theme_name)
        icon_key = "chevron_down" if self._expanded else "chevron_right"
        self.toggle_btn.setIcon(get_icon(icon_key, color=p.text_secondary, size=16))

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = expanded
        self.content_widget.setVisible(expanded)
        self._refresh_chevron()

    def toggle(self) -> None:
        self.set_expanded(not self._expanded)


class ToastBanner(QFrame):
    """Floating toast notification banner with optional single-click action button."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("ToastBanner")
        self.setVisible(False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(10)

        self.message_label = QLabel("")
        self.message_label.setWordWrap(True)
        layout.addWidget(self.message_label, 1)

        self.action_btn = QPushButton("")
        self.action_btn.setObjectName("PrimaryButton")
        self.action_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action_btn.setVisible(False)
        self.action_btn.clicked.connect(self._on_action_clicked)
        layout.addWidget(self.action_btn)

        self._callback: Optional[Callable[[], None]] = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_toast(
        self,
        message: str,
        *,
        kind: str = "info",
        action_text: str = "",
        action_callback: Optional[Callable[[], None]] = None,
        duration_ms: int = 3800,
        palette: Optional[ThemePalette] = None,
    ) -> None:
        p = palette or get_palette("dark")
        border_color = {
            "success": p.success,
            "warning": p.warning,
            "error": p.danger,
        }.get(kind, p.accent)

        self.setStyleSheet(
            f"QFrame#ToastBanner {{ background-color: {p.card}; "
            f"border: 1px solid {border_color}; border-radius: 10px; }}"
        )
        self.message_label.setText(message)
        self._callback = action_callback
        if action_text and action_callback is not None:
            self.action_btn.setText(action_text)
            self.action_btn.setVisible(True)
        else:
            self.action_btn.setVisible(False)

        self.setVisible(True)
        self.raise_()
        self._timer.start(duration_ms)

    def _on_action_clicked(self) -> None:
        self._timer.stop()
        self.hide()
        if self._callback is not None:
            cb = self._callback
            self._callback = None
            cb()
