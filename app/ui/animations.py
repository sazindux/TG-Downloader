"""Smooth, lag-free transition helpers for TGDrop.

Critical performance rules enforced here:

- Any running animation is ``stop()``-ed before a new one starts.
- ``QGraphicsEffect`` objects are removed (``setGraphicsEffect(None)``) inside
  ``animation.finished`` so Qt never keeps heavy offscreen opacity buffers
  attached to scrolling pages.
- The user's **Reduce motion** preference swaps views instantly.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QParallelAnimationGroup,
    QPropertyAnimation,
)
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget

# Module-level motion preference (persisted in settings; flipped by MainWindow).
_MOTION_STATE = {"enabled": True}

FADE_MS = 180
SLIDE_MS = 180


def set_motion_enabled(enabled: bool) -> None:
    """Persist the global Reduce-motion preference."""
    _MOTION_STATE["enabled"] = bool(enabled)


def motion_enabled() -> bool:
    """Return True when smooth transitions are allowed."""
    return _MOTION_STATE["enabled"]


def _make_fade(widget: QWidget, start: float, end: float, duration: int) -> QPropertyAnimation:
    effect = widget.graphicsEffect()
    if not isinstance(effect, QGraphicsOpacityEffect):
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
    effect.setOpacity(start)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(duration if motion_enabled() else 1)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    anim.setStartValue(start)
    anim.setEndValue(end)

    def _cleanup() -> None:
        widget.setGraphicsEffect(None)

    anim.finished.connect(_cleanup)
    return anim


def fade_in(widget: QWidget, *, duration: int = FADE_MS) -> Optional[QPropertyAnimation]:
    """Fade a widget in from 0 to full opacity, clearing the effect at the end."""
    _stop_animations(widget)
    old_effect = widget.graphicsEffect()
    if old_effect is not None:
        widget.setGraphicsEffect(None)
    anim = _make_fade(widget, 0.0, 1.0, duration)
    widget._tg_fade_anim = anim  # type: ignore[attr-defined]
    anim.start()
    return anim


def crossfade(old_widget: QWidget, new_widget: QWidget, *, duration: int = FADE_MS) -> None:
    """Smooth crossfade between two sibling widgets.

    Only the incoming widget receives an opacity effect; the outgoing widget is
    cleaned up immediately (its visibility change is instantaneous), which
    avoids two stacked offscreen buffers during the swap.
    """
    _stop_animations(old_widget)
    _stop_animations(new_widget)
    old_widget.setGraphicsEffect(None)
    new_widget.setGraphicsEffect(None)
    anim = _make_fade(new_widget, 0.0, 1.0, duration)
    new_widget._tg_fade_anim = anim  # type: ignore[attr-defined]
    anim.start()


def slide_and_fade_in(widget: QWidget, *, dy: int = 10, duration: int = FADE_MS) -> None:
    """Gently slide a widget up a few pixels while fading it in (toast-like)."""
    _stop_animations(widget)
    if not motion_enabled():
        return
    group = QParallelAnimationGroup(widget)
    end_geom = widget.geometry()
    start_geom = end_geom.translated(0, dy)
    group.addAnimation(_make_fade(widget, 0.0, 1.0, duration))
    pos_anim = QPropertyAnimation(widget, b"geometry", widget)
    pos_anim.setDuration(duration)
    pos_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    pos_anim.setStartValue(start_geom)
    pos_anim.setEndValue(end_geom)
    group.addAnimation(pos_anim)
    widget._tg_geom_anim = group  # type: ignore[attr-defined]
    group.start()


def animate_geometry(
    widget: QWidget,
    end_geometry,
    *,
    duration: int = SLIDE_MS,
    easing: QEasingCurve.Type = QEasingCurve.Type.OutCubic,
) -> QPropertyAnimation:
    """Animate a widget's geometry to ``end_geometry``, stopping prior runs."""
    _stop_animations(widget)
    if not motion_enabled():
        widget.setGeometry(end_geometry)
        anim = QPropertyAnimation(widget, b"geometry", widget)
        anim.setDuration(1)
        return anim
    anim = QPropertyAnimation(widget, b"geometry", widget)
    anim.setDuration(duration)
    anim.setEasingCurve(easing)
    anim.setEndValue(end_geometry)
    widget._tg_geom_anim = anim  # type: ignore[attr-defined]
    anim.start()
    return anim


def _stop_animations(widget: QWidget) -> None:
    """Stop any animation this module previously attached to ``widget``."""
    geom_anim: Optional[QAbstractAnimation] = getattr(widget, "_tg_geom_anim", None)
    if geom_anim is not None:
        try:
            geom_anim.stop()
        except RuntimeError:
            pass
        widget._tg_geom_anim = None  # type: ignore[attr-defined]
    fade_anim: Optional[QAbstractAnimation] = getattr(widget, "_tg_fade_anim", None)
    if fade_anim is not None:
        try:
            fade_anim.stop()
        except RuntimeError:
            pass
        widget._tg_fade_anim = None  # type: ignore[attr-defined]


class FadeStack:
    """Reusable page-transition helper for QStackedWidget-style containers."""

    def __init__(self, stack) -> None:
        self._stack = stack
        self._busy = False

    def switch_to(self, index: int) -> None:
        """Switch pages with a smooth fade (or instantly under Reduce motion)."""
        if index == self._stack.currentIndex():
            return
        current = self._stack.currentWidget()
        self._stack.setCurrentIndex(index)
        if current is not None:
            _stop_animations(current)
            current.setGraphicsEffect(None)
        target = self._stack.currentWidget()
        if target is not None:
            fade_in(target, duration=FADE_MS)
