"""Reusable custom micro-components painted with QPainter (zero emojis, zero lag).

Every animated widget stops its previous animation before starting a new one
and never applies heavyweight graphics effects to repeating list rows.
"""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QPropertyAnimation,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.ui.theme import ThemeTokens, get_tokens

TOGGLE_W, TOGGLE_H, HANDLE_D = 44, 24, 18
SEG_ANIM_MS = 180
TOGGLE_ANIM_MS = 160


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    """Linear-interpolate two colors."""
    return QColor(
        round(a.red() + (b.red() - a.red()) * t),
        round(a.green() + (b.green() - a.green()) * t),
        round(a.blue() + (b.blue() - a.blue()) * t),
        round(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


# ---------------------------------------------------------------------------
# AnimatedToggle - Apple / iOS style pill switch (160ms OutCubic)
# ---------------------------------------------------------------------------
class AnimatedToggle(QAbstractButton):
    """Smooth custom-painted toggle switch."""

    def __init__(
        self,
        *,
        theme_name: str = "dark",
        checked: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._theme_name = theme_name
        self._visual = 1.0 if checked else 0.0
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(TOGGLE_W, TOGGLE_H)

        self._anim = QPropertyAnimation(self, b"visual", self)
        self._anim.setDuration(TOGGLE_ANIM_MS)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._on_toggled)

    def _get_visual(self) -> float:
        return self._visual

    def _set_visual(self, value: float) -> None:
        self._visual = max(0.0, min(1.0, float(value)))
        self.update()

    visual = Property(float, _get_visual, _set_visual)  # type: ignore[arg-type]

    def _on_toggled(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._visual)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt naming
        return QSize(TOGGLE_W, TOGGLE_H)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        t = get_tokens(self._theme_name)
        v = self._visual
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        track_off = QColor(t.input_pressed)
        track_on = QColor(t.primary_bg)
        track = _mix(track_off, track_on, v)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track)
        painter.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 12, 12)

        handle_off = QColor(t.text_muted)
        handle_on = QColor(t.primary_text)
        handle = _mix(handle_off, handle_on, v)
        margin = 3.5
        travel = self.width() - HANDLE_D - margin * 2
        x = margin + travel * v
        painter.setBrush(handle)
        painter.drawEllipse(QRectF(x, margin, HANDLE_D, HANDLE_D))
        painter.end()


# ---------------------------------------------------------------------------
# SegmentedPill - sliding active pill indicator (180ms OutCubic)
# ---------------------------------------------------------------------------
class SegmentedPill(QFrame):
    """Segmented control with a smooth sliding active pill behind the options."""

    selection_changed = Signal(str)

    def __init__(
        self,
        options: list[tuple[str, str]],
        *,
        current: str = "",
        theme_name: str = "dark",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._theme_name = theme_name
        self._keys = [key for key, _ in options]
        self._buttons: dict[str, QPushButton] = {}
        self._anim: Optional[QPropertyAnimation] = None

        self.setObjectName("SegmentHost")
        self.setFixedHeight(30)
        self.setSizePolicy(self.sizePolicy().horizontalPolicy(), QSizePolicy.Policy.Fixed)
        self._indicator = QFrame(self)
        self._indicator.setObjectName("SegmentIndicator")

        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        for key, label in options:
            btn = QPushButton(label)
            btn.setObjectName("SegButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setCheckable(True)
            btn.setFixedHeight(24)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.clicked.connect(lambda checked=False, k=key: self.set_current(k))
            row.addWidget(btn)
            self._buttons[key] = btn

        # The sliding pill must sit BEHIND the transparent buttons so their
        # labels stay visible when the active pill slides under them.
        self._indicator.lower()
        self.set_current(current or (self._keys[0] if self._keys else ""), animate=False)

    # Keep a stable pill geometry even when size changes
    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        self._move_indicator(instant=True)

    def current_key(self) -> str:
        for key, btn in self._buttons.items():
            if btn.isChecked():
                return key
        return self._keys[0] if self._keys else ""

    def set_current(self, key: str, *, animate: bool = True) -> None:
        if key not in self._buttons:
            key = self._keys[0] if self._keys else ""
        for k, btn in self._buttons.items():
            active = k == key
            if btn.isChecked() != active:
                btn.setChecked(active)
            if btn.property("active") != active:
                btn.setProperty("active", active)
                btn.style().unpolish(btn)
                btn.style().polish(btn)
        self._move_indicator(instant=not animate)
        self.selection_changed.emit(key)

    def _move_indicator(self, *, instant: bool) -> None:
        key = self.current_key()
        btn = self._buttons.get(key)
        if btn is None:
            self._indicator.hide()
            return
        self._indicator.show()
        self._indicator.lower()
        target = QRect(btn.geometry().adjusted(-2, 0, 2, 0))
        if instant:
            if self._anim is not None:
                self._anim.stop()
                self._anim = None
            self._indicator.setGeometry(target)
        else:
            if self._anim is not None:
                self._anim.stop()
            self._anim = QPropertyAnimation(self._indicator, b"geometry", self._indicator)
            self._anim.setDuration(SEG_ANIM_MS)
            self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._anim.setEndValue(target)
            self._anim.start()

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self.update()


# ---------------------------------------------------------------------------
# SmoothProgressBar - painted rounded bar with interpolated value glide
# ---------------------------------------------------------------------------
class SmoothProgressBar(QWidget):
    """Rounded progress bar with a smooth interpolated fill and status colors.

    The track is always visible (even at 0% / paused / failed). A subtle
    indeterminate shimmer appears only when requested (connecting / buffering).
    """

    def __init__(self, *, theme_name: str = "dark", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._theme_name = theme_name
        self._value = 0.0
        self._displayed = 0.0
        self._status = "downloading"
        self._indeterminate = False
        self._shimmer_phase = 0.0
        self.setFixedHeight(6)
        self.setMinimumWidth(80)

        self._anim = QPropertyAnimation(self, b"displayedValue", self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._shimmer_timer = QTimer(self)
        self._shimmer_timer.setInterval(33)
        self._shimmer_timer.timeout.connect(self._on_shimmer_tick)

    def _get_displayed(self) -> float:
        return self._displayed

    def _set_displayed(self, value: float) -> None:
        self._displayed = max(0.0, min(100.0, float(value)))
        self.update()

    displayedValue = Property(float, _get_displayed, _set_displayed)  # type: ignore[arg-type]

    def set_value(self, percent: float, *, animate: bool = True) -> None:
        self._value = max(0.0, min(100.0, float(percent)))
        self._anim.stop()
        if animate:
            self._anim.setStartValue(self._displayed)
            self._anim.setEndValue(self._value)
            self._anim.start()
        else:
            self._set_displayed(self._value)

    def set_status(self, status: str) -> None:
        if status != self._status:
            self._status = status
            self.update()

    def set_indeterminate(self, on: bool) -> None:
        if on == self._indeterminate:
            return
        self._indeterminate = on
        if on:
            self._shimmer_timer.start()
        else:
            self._shimmer_timer.stop()
        self.update()

    def _on_shimmer_tick(self) -> None:
        self._shimmer_phase = (self._shimmer_phase + 0.045) % 1.0
        self.update()

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self.update()

    def _fill_color(self, t: ThemeTokens) -> QColor:
        return {
            "downloading": QColor(t.downloading),
            "queued": QColor(t.queued),
            "paused": QColor(t.warning),
            "completed": QColor(t.success),
            "failed": QColor(t.danger),
            "cancelled": QColor(t.queued),
        }.get(self._status, QColor(t.accent))

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        t = get_tokens(self._theme_name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)

        radius = self.height() / 2.0
        track_path = QPainterPath()
        track_path.addRoundedRect(QRectF(0, 0, self.width(), self.height()), radius, radius)
        painter.fillPath(track_path, QColor(t.input_pressed))

        fill = self._fill_color(t)
        if self._indeterminate:
            band_w = max(18.0, self.width() * 0.18)
            head = self._shimmer_phase * (self.width() + band_w) - band_w
            band = QRectF(max(0.0, head), 0, band_w, self.height())
            painter.setClipRect(QRectF(0, 0, self.width(), self.height()))
            painter.setOpacity(0.55)
            painter.fillPath(track_path, fill)
            painter.setOpacity(0.85)
            painter.fillRect(band, QColor(t.text_muted))
            painter.setOpacity(1.0)
        else:
            fill_w = max(0.0, self.width() * (self._displayed / 100.0))
            if fill_w > 0:
                fill_path = QPainterPath()
                fill_path.addRoundedRect(QRectF(0, 0, fill_w, self.height()), radius, radius)
                painter.fillPath(fill_path, fill)
        painter.end()


# ---------------------------------------------------------------------------
# InlineSpinner - lightweight QPainter rotating arc
# ---------------------------------------------------------------------------
class InlineSpinner(QWidget):
    """Small rotating arc spinner for inline use inside buttons and rows."""

    def __init__(self, *, size: int = 16, color: str = "", theme_name: str = "dark",
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._theme_name = theme_name
        self._color = color
        self._angle = 0
        self._running = False
        self.setFixedSize(size, size)

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    def _tick(self) -> None:
        self._angle = (self._angle + 11) % 360
        self.update()

    def start(self) -> None:
        if not self._running:
            self._running = True
            self.show()
            self._timer.start()

    def stop(self) -> None:
        if self._running:
            self._running = False
            self._timer.stop()
            self.hide()

    def set_color(self, color: str) -> None:
        self._color = color
        self.update()

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if not self._running:
            return
        t = get_tokens(self._theme_name)
        color = self._color or t.text
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor(color))
        pen.setWidthF(2.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        rect = QRectF(2.5, 2.5, self.width() - 5, self.height() - 5)
        painter.drawArc(rect, self._angle * 16, 100 * 16)
        painter.end()


# ---------------------------------------------------------------------------
# StyledConfirmDialog - themed rounded modal (replaces raw QMessageBox)
# ---------------------------------------------------------------------------
class StyledConfirmDialog(QDialog):
    """Hairline rounded confirmation dialog matching the active theme."""

    def __init__(
        self,
        *,
        title: str,
        message: str,
        confirm_text: str = "Confirm",
        cancel_text: str = "Cancel",
        destructive: bool = False,
        theme_name: str = "dark",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._theme_name = theme_name
        self.confirmed = False
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(420)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(10)

        title_lbl = QLabel(title)
        title_lbl.setObjectName("SectionTitle")
        title_lbl.setWordWrap(True)
        lay.addWidget(title_lbl)

        msg_lbl = QLabel(message)
        msg_lbl.setObjectName("MutedLabel")
        msg_lbl.setWordWrap(True)
        lay.addWidget(msg_lbl)

        lay.addSpacing(6)
        btns = QHBoxLayout()
        btns.addStretch(1)

        cancel_btn = QPushButton(cancel_text)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        btns.addWidget(cancel_btn)

        confirm_btn = QPushButton(confirm_text)
        confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        confirm_btn.setObjectName("DangerButton" if destructive else "PrimaryButton")
        confirm_btn.clicked.connect(self._accept)
        btns.addWidget(confirm_btn)
        lay.addLayout(btns)

    def _accept(self) -> None:
        self.confirmed = True
        self.accept()

    @staticmethod
    def ask(
        *,
        title: str,
        message: str,
        confirm_text: str = "Confirm",
        cancel_text: str = "Cancel",
        destructive: bool = False,
        theme_name: str = "dark",
        parent: Optional[QWidget] = None,
    ) -> bool:
        dlg = StyledConfirmDialog(
            title=title,
            message=message,
            confirm_text=confirm_text,
            cancel_text=cancel_text,
            destructive=destructive,
            theme_name=theme_name,
            parent=parent,
        )
        dlg.exec()
        return dlg.confirmed


# ---------------------------------------------------------------------------
# ErrorBanner - crisp outlined error banner with smooth height reveal
# ---------------------------------------------------------------------------
class ErrorBanner(QFrame):
    """Smoothly revealed error banner with an alert icon and wrapped copy."""

    def __init__(self, *, theme_name: str = "dark", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._theme_name = theme_name
        self.setObjectName("ErrorBanner")
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 10, 12, 10)
        row.setSpacing(10)
        self.icon_label = QLabel()
        row.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignTop)
        self.text_label = QLabel("")
        self.text_label.setWordWrap(True)
        self.text_label.setTextFormat(Qt.TextFormat.PlainText)
        self.text_label.setObjectName("ErrorLabel")
        row.addWidget(self.text_label, 1)
        self.set_hidden()

        self._height_anim: Optional[QPropertyAnimation] = None
        self.refresh_style()

    def _refresh_icon(self) -> None:
        t = get_tokens(self._theme_name)
        from app.icons import get_icon

        self.icon_label.setPixmap(get_icon("alert", color=t.danger, size=16).pixmap(16, 16))

    def refresh_style(self) -> None:
        t = get_tokens(self._theme_name)
        self.setStyleSheet(
            "QFrame#ErrorBanner {"
            f" background-color: {t.danger_soft};"
            f" border: 1px solid {t.danger};"
            " border-radius: 10px; }"
        )
        self._refresh_icon()

    def set_hidden(self) -> None:
        self.setMaximumHeight(0)
        self.setVisible(False)

    def show_message(self, message: str) -> None:
        self.text_label.setText(message)
        self.setVisible(True)
        self.adjustSize()
        target = max(36, self.sizeHint().height())
        self.setMaximumHeight(0)
        if self._height_anim is not None:
            self._height_anim.stop()
            self._height_anim = None
        self._height_anim = QPropertyAnimation(self, b"maximumHeight", self)
        self._height_anim.setDuration(180)
        self._height_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._height_anim.setEndValue(target)
        self._height_anim.start()

    def clear(self) -> None:
        if self._height_anim is not None:
            self._height_anim.stop()
            self._height_anim = None
        self.set_hidden()

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self.refresh_style()


# ---------------------------------------------------------------------------
# SpinnerButton - primary button with an inline spinner that never resizes
# ---------------------------------------------------------------------------
class SpinnerButton(QPushButton):
    """Primary button hosting an inline rotating spinner (no width jitter)."""

    def __init__(self, text: str, *, theme_name: str = "dark",
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("PrimaryButton")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._spinner = InlineSpinner(size=16, color=None, theme_name=theme_name, parent=self)
        self._spinner.set_color(_resolved_spinner_color(theme_name))
        self._spinner.hide()
        self._busy = False

    def set_busy(self, busy: bool, *, text: Optional[str] = None) -> None:
        self._busy = busy
        if text is not None:
            self.setText(text)
        if busy:
            self._spinner.setGeometry(self.width() - 26, (self.height() - 16) // 2, 16, 16)
            self._spinner.start()
        else:
            self._spinner.stop()
        self.setEnabled(not busy)

    def set_theme(self, theme_name: str) -> None:
        self._spinner.set_color(_resolved_spinner_color(theme_name))

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        if self._spinner.isVisible():
            self._spinner.setGeometry(self.width() - 26, (self.height() - 16) // 2, 16, 16)


def _resolved_spinner_color(theme_name: str) -> str:
    """Spinner ink contrasting the monochrome primary button."""
    return "#09090B" if theme_name != "dark" else "#09090B"


# ---------------------------------------------------------------------------
# ToastBanner - floating bottom-center pill toast with slide-up + fade
# ---------------------------------------------------------------------------
class ToastBanner(QFrame):
    """Floating toast notification with optional inline action button."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("ToastBanner")
        self.setVisible(False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(10)

        self.dot = QLabel()
        self.dot.setFixedSize(8, 8)
        layout.addWidget(self.dot)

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
        self._timer.timeout.connect(self._auto_hide)
        self._anim: Optional[QPropertyAnimation] = None
        self._fade: Optional[QPropertyAnimation] = None

    def show_toast(
        self,
        message: str,
        *,
        kind: str = "info",
        action_text: str = "",
        action_callback: Optional[Callable[[], None]] = None,
        duration_ms: int = 3800,
        palette: Optional[ThemeTokens] = None,
        theme_name: str = "dark",
    ) -> None:
        t = palette if isinstance(palette, ThemeTokens) else get_tokens(theme_name)
        border = {
            "success": t.success,
            "warning": t.warning,
            "error": t.danger,
        }.get(kind, t.toast_border)
        self.setStyleSheet(
            "QFrame#ToastBanner {"
            f" background-color: {t.toast_bg};"
            f" border: 1px solid {border};"
            " border-radius: 12px; }"
        )
        self.dot.setStyleSheet(
            f"background-color: {border}; border-radius: 4px; border: none;"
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

        # Smooth slide-up + fade-in; stop any prior animation first.
        if self._anim is not None:
            self._anim.stop()
            self._anim = None
        if self._fade is not None:
            self._fade.stop()
            self._fade = None
        self.setGraphicsEffect(None)

        end_geom = self.geometry()
        start_geom = end_geom.translated(0, 12)
        self._anim = QPropertyAnimation(self, b"geometry", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.setStartValue(start_geom)
        self._anim.setEndValue(end_geom)
        self._anim.start()

        from PySide6.QtWidgets import QGraphicsOpacityEffect

        effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(effect)
        effect.setOpacity(0.0)
        self._fade = QPropertyAnimation(effect, b"opacity", self)
        self._fade.setDuration(180)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.finished.connect(lambda: self.setGraphicsEffect(None))
        self._fade.start()

    def _auto_hide(self) -> None:
        self.setVisible(False)
        self.setGraphicsEffect(None)

    def _on_action_clicked(self) -> None:
        self._timer.stop()
        self.setVisible(False)
        self.setGraphicsEffect(None)
        if self._callback is not None:
            cb = self._callback
            self._callback = None
            cb()
