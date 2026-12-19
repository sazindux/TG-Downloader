"""Reusable shared UI components (v1.2.0 minimalist system).

Thin wrappers kept compatible with v1.1.x import paths: ``IconButton``,
``StatusPill``, ``CollapsibleSection``, and ``ToastBanner`` (now living in
``app.ui.widgets`` and re-exported here).
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.icons import get_icon
from app.ui.animations import QWIDGETSIZE_MAX, animate_height
from app.ui.theme import get_tokens
from app.ui.widgets import StyledConfirmDialog, ToastBanner  # noqa: F401 (re-export)

__all__ = [
    "IconButton",
    "StatusPill",
    "CollapsibleSection",
    "ToastBanner",
    "StyledConfirmDialog",
    "make_hairline",
]


class IconButton(QPushButton):
    """Square icon-only button rendered with a crisp inline SVG."""

    def __init__(
        self,
        icon_name: str,
        tooltip: str,
        *,
        color: str = "#F4F4F5",
        size: int = 18,
        fixed_size: int = 34,
        flat: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._icon_size = size
        self._icon_color = ""
        self.setObjectName("IconButton")
        if flat:
            self.setProperty("flat", True)
        self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(fixed_size, fixed_size)
        self.setIconSize(QSize(size, size))
        self.set_icon_color(color)

    def set_icon_name(self, icon_name: str, color: str) -> None:
        if icon_name == self._icon_name and color == self._icon_color:
            return
        self._icon_name = icon_name
        self._icon_color = color
        self.setIcon(get_icon(self._icon_name, color=color, size=self._icon_size))

    def set_icon_color(self, color: str) -> None:
        if color == self._icon_color:
            return
        self._icon_color = color
        self.setIcon(get_icon(self._icon_name, color=color, size=self._icon_size))


class StatusPill(QLabel):
    """Compact rounded status/metadata pill label."""

    def __init__(
        self,
        text: str,
        *,
        bg_color: str = "#1A1A20",
        fg_color: str = "#A1A1AA",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(text, parent)
        self._bg_color = ""
        self._fg_color = ""
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.apply_colors(bg_color, fg_color)

    def apply_colors(self, bg_color: str, fg_color: str) -> None:
        if bg_color == self._bg_color and fg_color == self._fg_color:
            return
        self._bg_color = bg_color
        self._fg_color = fg_color
        self.setStyleSheet(
            f"background-color: {bg_color}; color: {fg_color}; "
            "border-radius: 9px; padding: 3px 10px; font-size: 11px; font-weight: 600;"
        )


def make_hairline(vertical: bool = False) -> QFrame:
    """Return a crisp 1px divider line frame."""
    frame = QFrame()
    frame.setObjectName("Hairline")
    if vertical:
        frame.setFixedWidth(1)
        frame.setMaximumHeight(QWIDGETSIZE_MAX)
    else:
        frame.setFixedHeight(1)
        frame.setMaximumWidth(QWIDGETSIZE_MAX)
    return frame


class CollapsibleSection(QFrame):
    """Clean collapsible card used in Settings for optional advanced sections."""

    expanded_changed = Signal(bool)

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
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        header_row = QHBoxLayout()
        header_row.setSpacing(8)

        self.toggle_btn = QPushButton(title)
        self.toggle_btn.setObjectName("GhostButton")
        self.toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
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
        self.content_layout.setContentsMargins(0, 2, 0, 2)
        self.content_layout.setSpacing(10)
        self.content_widget.setVisible(False)
        self.content_widget.setMaximumHeight(0)
        root.addWidget(self.content_widget)

        self._refresh_chevron()

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self._refresh_chevron()

    def _refresh_chevron(self) -> None:
        t = get_tokens(self._theme_name)
        icon_key = "chevron_down" if self._expanded else "chevron-right"
        self.toggle_btn.setIcon(get_icon(icon_key, color=t.text_secondary, size=15))

    def set_expanded(self, expanded: bool) -> None:
        expanded = bool(expanded)
        if expanded == self._expanded:
            return
        self._expanded = expanded
        self._refresh_chevron()
        if expanded:
            self.content_widget.setMaximumHeight(QWIDGETSIZE_MAX)
            self.content_widget.setVisible(True)
            target_h = max(24, self.content_widget.sizeHint().height())
            animate_height(self.content_widget, target_h, expand=True)
        else:
            animate_height(self.content_widget, 0, expand=False)
        self.expanded_changed.emit(expanded)

    def toggle(self) -> None:
        self.set_expanded(not self._expanded)
