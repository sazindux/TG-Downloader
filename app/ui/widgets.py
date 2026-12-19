"""Reusable custom micro-components painted with QPainter (zero emojis, zero lag).

Every animated widget stops its previous animation before starting a new one,
respects the global Reduce-motion flag, pauses timers when hidden, and never
applies heavyweight graphics effects to repeating list rows.
"""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.ui.animations import (
    QWIDGETSIZE_MAX,
    animate_height,
    motion_enabled,
)
from app.ui.theme import ThemeTokens, get_tokens

TOGGLE_W, TOGGLE_H, HANDLE_D = 42, 24, 18
SEG_ANIM_MS = 175
TOGGLE_ANIM_MS = 155


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    """Linear-interpolate two colors."""
    return QColor(
        round(a.red() + (b.red() - a.red()) * t),
        round(a.green() + (b.green() - a.green()) * t),
        round(a.blue() + (b.blue() - a.blue()) * t),
        round(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


# ---------------------------------------------------------------------------
# AnimatedToggle - Apple / Linear style pill switch (155ms OutCubic)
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
        self._hovered = False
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
        target = 1.0 if checked else 0.0
        self._anim.stop()
        if not motion_enabled() or not self.isVisible():
            self._set_visual(target)
            return
        self._anim.setStartValue(self._visual)
        self._anim.setEndValue(target)
        self._anim.start()

    def enterEvent(self, event) -> None:  # noqa: N802 - Qt naming
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt naming
        self._hovered = False
        self.update()
        super().leaveEvent(event)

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

        track_off = QColor(t.hover if self._hovered else t.input_pressed)
        track_on = QColor(t.accent_hover if self._hovered else t.accent)
        track = _mix(track_off, track_on, v)

        border_off = QColor(t.border)
        border_on = QColor(track_on)
        pen = QPen(_mix(border_off, border_on, v))
        pen.setWidthF(1.0)
        painter.setPen(pen)
        painter.setBrush(track)
        painter.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0), 11.5, 11.5)

        handle_off = QColor(t.text_secondary)
        handle_on = QColor("#FFFFFF")
        handle = _mix(handle_off, handle_on, v)
        margin = 3.0
        travel = self.width() - HANDLE_D - margin * 2.0
        x = margin + travel * v
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(handle)
        painter.drawEllipse(QRectF(x, margin, HANDLE_D, HANDLE_D))
        painter.end()


# ---------------------------------------------------------------------------
# SegmentedPill - sliding active pill indicator (175ms OutQuart)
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
        self._current_key = ""
        self._anim: Optional[QPropertyAnimation] = None

        self.setObjectName("SegmentHost")
        self.setFixedHeight(32)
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
            btn.setFixedHeight(26)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.clicked.connect(lambda checked=False, k=key: self.set_current(k))
            row.addWidget(btn)
            self._buttons[key] = btn

        self._indicator.lower()
        initial = current or (self._keys[0] if self._keys else "")
        self.set_current(initial, animate=False, emit_signal=False)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().showEvent(event)
        QTimer.singleShot(0, self._snap_indicator_safe)

    def _snap_indicator_safe(self) -> None:
        try:
            self._move_indicator(instant=True)
        except RuntimeError:
            pass

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        self._move_indicator(instant=True)

    def current_key(self) -> str:
        if self._current_key in self._buttons:
            return self._current_key
        for key, btn in self._buttons.items():
            if btn.isChecked():
                return key
        return self._keys[0] if self._keys else ""

    def set_current(
        self,
        key: str,
        *,
        animate: bool = True,
        emit_signal: bool = True,
    ) -> None:
        if key not in self._buttons:
            key = self._keys[0] if self._keys else ""
        changed = key != self._current_key
        self._current_key = key
        for k, btn in self._buttons.items():
            active = k == key
            if btn.isChecked() != active:
                btn.setChecked(active)
            if btn.property("active") != active:
                btn.setProperty("active", active)
                btn.style().unpolish(btn)
                btn.style().polish(btn)
        self._move_indicator(instant=not animate)
        if emit_signal and changed:
            self.selection_changed.emit(key)

    def _move_indicator(self, *, instant: bool) -> None:
        key = self.current_key()
        btn = self._buttons.get(key)
        if btn is None:
            self._indicator.hide()
            return
        target = btn.geometry()
        if target.width() <= 0 or target.height() <= 0:
            return
        self._indicator.show()
        self._indicator.lower()
        if instant or not motion_enabled() or not self.isVisible():
            if self._anim is not None:
                self._anim.stop()
                self._anim = None
            self._indicator.setGeometry(target)
        else:
            if self._anim is not None:
                self._anim.stop()
            current_geo = self._indicator.geometry()
            if current_geo.width() <= 0:
                self._indicator.setGeometry(target)
                return
            self._anim = QPropertyAnimation(self._indicator, b"geometry", self._indicator)
            self._anim.setDuration(SEG_ANIM_MS)
            self._anim.setEasingCurve(QEasingCurve.Type.OutQuart)
            self._anim.setStartValue(current_geo)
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

    The track is always visible (even at 0% / paused / failed). A smooth
    gradient indeterminate shimmer runs only when visible and requested.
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
        self._anim.setDuration(200)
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
        new_val = max(0.0, min(100.0, float(percent)))
        if abs(new_val - self._value) < 0.05 and abs(new_val - self._displayed) < 0.05:
            return
        self._value = new_val
        self._anim.stop()
        if animate and motion_enabled() and self.isVisible():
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
        if on and self.isVisible() and motion_enabled():
            self._shimmer_timer.start()
        else:
            self._shimmer_timer.stop()
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().showEvent(event)
        if self._indeterminate and motion_enabled() and not self._shimmer_timer.isActive():
            self._shimmer_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if self._shimmer_timer.isActive():
            self._shimmer_timer.stop()
        super().hideEvent(event)

    def _on_shimmer_tick(self) -> None:
        self._shimmer_phase = (self._shimmer_phase + 0.035) % 1.0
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
        w = float(self.width())
        h = float(self.height())
        if w <= 0 or h <= 0:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)

        radius = h / 2.0
        track_path = QPainterPath()
        track_path.addRoundedRect(QRectF(0.0, 0.0, w, h), radius, radius)
        painter.fillPath(track_path, QColor(t.input_pressed))

        fill = self._fill_color(t)
        painter.setClipPath(track_path)
        if self._indeterminate:
            band_w = max(36.0, w * 0.28)
            head = self._shimmer_phase * (w + band_w) - band_w
            grad = QLinearGradient(head, 0.0, head + band_w, 0.0)
            transparent_fill = QColor(fill)
            transparent_fill.setAlpha(0)
            peak_fill = QColor(fill)
            peak_fill.setAlpha(215)
            grad.setColorAt(0.0, transparent_fill)
            grad.setColorAt(0.5, peak_fill)
            grad.setColorAt(1.0, transparent_fill)
            painter.fillRect(QRectF(0.0, 0.0, w, h), grad)
        else:
            fill_w = max(0.0, w * (self._displayed / 100.0))
            if fill_w > 0.0:
                fill_path = QPainterPath()
                fill_path.addRoundedRect(QRectF(0.0, 0.0, fill_w, h), radius, radius)
                painter.fillPath(fill_path, fill)
        painter.end()


# ---------------------------------------------------------------------------
# InlineSpinner - lightweight QPainter rotating arc
# ---------------------------------------------------------------------------
class InlineSpinner(QWidget):
    """Small rotating arc spinner for inline use inside buttons and rows."""

    def __init__(
        self,
        *,
        size: int = 16,
        color: str = "",
        theme_name: str = "dark",
        parent: Optional[QWidget] = None,
    ) -> None:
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
        self._angle = (self._angle - 12) % 360
        self.update()

    def start(self) -> None:
        if not self._running:
            self._running = True
            self.show()
            if self.isVisible():
                self._timer.start()

    def stop(self) -> None:
        if self._running:
            self._running = False
            self._timer.stop()
            self.hide()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().showEvent(event)
        if self._running and not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if self._timer.isActive():
            self._timer.stop()
        super().hideEvent(event)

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
        color = QColor(self._color or t.text_secondary)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(2.5, 2.5, self.width() - 5.0, self.height() - 5.0)

        track_color = QColor(color)
        track_color.setAlpha(55)
        track_pen = QPen(track_color)
        track_pen.setWidthF(2.0)
        painter.setPen(track_pen)
        painter.drawEllipse(rect)

        arc_pen = QPen(color)
        arc_pen.setWidthF(2.0)
        arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(arc_pen)
        painter.drawArc(rect, self._angle * 16, 110 * 16)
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
        was_visible = self.isVisible()
        self.text_label.setText(message)
        self.setMaximumHeight(QWIDGETSIZE_MAX)
        self.setVisible(True)
        self.adjustSize()
        if was_visible:
            return
        target = max(38, self.sizeHint().height())
        animate_height(self, target, expand=True, duration=170)

    def clear(self) -> None:
        if not self.isVisible():
            self.set_hidden()
            return
        animate_height(self, 0, expand=False, duration=140)

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self.refresh_style()


# ---------------------------------------------------------------------------
# SpinnerButton - primary button with an inline spinner that never resizes
# ---------------------------------------------------------------------------
class SpinnerButton(QPushButton):
    """Primary button hosting an inline rotating spinner (no width jitter)."""

    def __init__(
        self,
        text: str,
        *,
        theme_name: str = "dark",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(text, parent)
        self._theme_name = theme_name
        self.setObjectName("PrimaryButton")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._spinner = InlineSpinner(
            size=16,
            color=_resolved_spinner_color(theme_name),
            theme_name=theme_name,
            parent=self,
        )
        self._spinner.hide()
        self._busy = False

    def set_busy(self, busy: bool, *, text: Optional[str] = None) -> None:
        self._busy = busy
        if text is not None:
            self.setText(text)
        if busy:
            self._position_spinner()
            self._spinner.start()
        else:
            self._spinner.stop()
        self.setEnabled(not busy)

    def _position_spinner(self) -> None:
        self._spinner.setGeometry(
            max(6, self.width() - 26),
            max(0, (self.height() - 16) // 2),
            16,
            16,
        )

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self._spinner.set_theme(theme_name)
        self._spinner.set_color(_resolved_spinner_color(theme_name))

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        if self._busy or self._spinner.isVisible():
            self._position_spinner()


def _resolved_spinner_color(theme_name: str) -> str:
    """Spinner ink contrasting cleanly with the disabled primary button fill."""
    return get_tokens(theme_name).text_secondary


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

    def _stop_toast_anims(self) -> None:
        if self._anim is not None:
            try:
                self._anim.stop()
            except RuntimeError:
                pass
            self._anim = None
        if self._fade is not None:
            try:
                self._fade.stop()
            except RuntimeError:
                pass
            self._fade = None
        try:
            if self.graphicsEffect() is not None:
                self.setGraphicsEffect(None)
        except RuntimeError:
            pass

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
        target_geometry: Optional[QRect] = None,
    ) -> None:
        t = palette if isinstance(palette, ThemeTokens) else get_tokens(theme_name)
        accent_color = {
            "success": t.success,
            "warning": t.warning,
            "error": t.danger,
        }.get(kind, t.accent)
        border = accent_color if kind in ("success", "warning", "error") else t.toast_border
        self.setStyleSheet(
            "QFrame#ToastBanner {"
            f" background-color: {t.toast_bg};"
            f" border: 1px solid {border};"
            " border-radius: 12px; }"
        )
        self.dot.setStyleSheet(
            f"background-color: {accent_color}; border-radius: 4px; border: none;"
        )
        self.message_label.setText(message)
        self._callback = action_callback
        if action_text and action_callback is not None:
            self.action_btn.setText(action_text)
            self.action_btn.setVisible(True)
        else:
            self.action_btn.setVisible(False)

        self._stop_toast_anims()
        self.adjustSize()
        if target_geometry is not None:
            self.setGeometry(target_geometry)

        self.setVisible(True)
        self.raise_()
        self._timer.start(duration_ms)

        if not motion_enabled():
            return

        end_geom = QRect(target_geometry) if target_geometry is not None else self.geometry()
        start_geom = end_geom.translated(0, 14)
        self._anim = QPropertyAnimation(self, b"geometry", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutQuart)
        self._anim.setStartValue(start_geom)
        self._anim.setEndValue(end_geom)
        self._anim.start()

        effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(effect)
        effect.setOpacity(0.0)
        fade = QPropertyAnimation(effect, b"opacity", self)
        fade.setDuration(180)
        fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)

        def _clear_fade() -> None:
            try:
                if self._fade is fade:
                    self._fade = None
                    self.setGraphicsEffect(None)
            except RuntimeError:
                pass

        fade.finished.connect(_clear_fade)
        self._fade = fade
        fade.start()

    def _auto_hide(self) -> None:
        self._stop_toast_anims()
        if not motion_enabled() or not self.isVisible():
            self.setVisible(False)
            return
        effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(effect)
        effect.setOpacity(1.0)
        fade = QPropertyAnimation(effect, b"opacity", self)
        fade.setDuration(140)
        fade.setEasingCurve(QEasingCurve.Type.InCubic)
        fade.setStartValue(1.0)
        fade.setEndValue(0.0)

        def _finish_hide() -> None:
            try:
                if self._fade is fade:
                    self._fade = None
                    self.setVisible(False)
                    self.setGraphicsEffect(None)
            except RuntimeError:
                pass

        fade.finished.connect(_finish_hide)
        self._fade = fade
        fade.start()

    def _on_action_clicked(self) -> None:
        self._timer.stop()
        self._stop_toast_anims()
        self.setVisible(False)
        if self._callback is not None:
            cb = self._callback
            self._callback = None
            cb()
