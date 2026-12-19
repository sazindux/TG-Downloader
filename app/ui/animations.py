"""Smooth, lag-free transition helpers for TGDrop.

Critical performance rules enforced here:

- Any running animation is ``stop()``-ed before a new one starts.
- ``QGraphicsEffect`` objects are removed (``setGraphicsEffect(None)``) inside
  ``animation.finished`` so Qt never keeps heavy offscreen opacity buffers
  attached to scrolling pages.
- The user's **Reduce motion** preference swaps views instantly with zero
  effect allocation.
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

FADE_MS = 165
SLIDE_MS = 175
QWIDGETSIZE_MAX = 16777215


def set_motion_enabled(enabled: bool) -> None:
    """Persist the global smooth-motion flag (False when Reduce motion is on)."""
    _MOTION_STATE["enabled"] = bool(enabled)


def motion_enabled() -> bool:
    """Return True when smooth transitions are allowed."""
    return _MOTION_STATE["enabled"]


def _safe_clear_effect(widget: QWidget) -> None:
    """Remove any graphics effect safely even if widget was already destroyed."""
    try:
        if widget.graphicsEffect() is not None:
            widget.setGraphicsEffect(None)
    except RuntimeError:
        pass


def _make_fade(
    widget: QWidget,
    start: float,
    end: float,
    duration: int,
    *,
    clear_on_finish: bool = True,
) -> QPropertyAnimation:
    effect = widget.graphicsEffect()
    if not isinstance(effect, QGraphicsOpacityEffect):
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
    effect.setOpacity(start)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(max(1, duration))
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    anim.setStartValue(start)
    anim.setEndValue(end)

    if clear_on_finish:
        def _cleanup() -> None:
            try:
                if getattr(widget, "_tg_fade_anim", None) is anim:
                    widget._tg_fade_anim = None  # type: ignore[attr-defined]
                    _safe_clear_effect(widget)
            except RuntimeError:
                pass

        anim.finished.connect(_cleanup)
    return anim


def fade_in(widget: QWidget, *, duration: int = FADE_MS) -> Optional[QPropertyAnimation]:
    """Fade a widget in from 0 to full opacity, clearing the effect at the end."""
    _stop_animations(widget)
    _safe_clear_effect(widget)
    if not motion_enabled() or not widget.isVisible():
        return None
    anim = _make_fade(widget, 0.0, 1.0, duration)
    widget._tg_fade_anim = anim  # type: ignore[attr-defined]
    anim.start()
    return anim


def crossfade(old_widget: QWidget, new_widget: QWidget, *, duration: int = FADE_MS) -> None:
    """Smooth crossfade between two sibling widgets.

    Only the incoming widget receives an opacity effect; the outgoing widget is
    cleaned up immediately to avoid two stacked offscreen buffers.
    """
    _stop_animations(old_widget)
    _stop_animations(new_widget)
    _safe_clear_effect(old_widget)
    _safe_clear_effect(new_widget)
    if not motion_enabled() or not new_widget.isVisible():
        return
    anim = _make_fade(new_widget, 0.0, 1.0, duration)
    new_widget._tg_fade_anim = anim  # type: ignore[attr-defined]
    anim.start()


def slide_and_fade_in(widget: QWidget, *, dy: int = 10, duration: int = FADE_MS) -> None:
    """Gently slide a widget up a few pixels while fading it in (toast-like)."""
    _stop_animations(widget)
    _safe_clear_effect(widget)
    if not motion_enabled() or not widget.isVisible():
        return
    group = QParallelAnimationGroup(widget)
    end_geom = widget.geometry()
    start_geom = end_geom.translated(0, dy)
    fade_anim = _make_fade(widget, 0.0, 1.0, duration, clear_on_finish=False)
    group.addAnimation(fade_anim)
    pos_anim = QPropertyAnimation(widget, b"geometry", widget)
    pos_anim.setDuration(duration)
    pos_anim.setEasingCurve(QEasingCurve.Type.OutQuart)
    pos_anim.setStartValue(start_geom)
    pos_anim.setEndValue(end_geom)
    group.addAnimation(pos_anim)

    def _cleanup() -> None:
        try:
            if getattr(widget, "_tg_geom_anim", None) is group:
                widget._tg_geom_anim = None  # type: ignore[attr-defined]
                _safe_clear_effect(widget)
        except RuntimeError:
            pass

    group.finished.connect(_cleanup)
    widget._tg_geom_anim = group  # type: ignore[attr-defined]
    group.start()


def animate_geometry(
    widget: QWidget,
    end_geometry,
    *,
    duration: int = SLIDE_MS,
    easing: QEasingCurve.Type = QEasingCurve.Type.OutQuart,
) -> Optional[QPropertyAnimation]:
    """Animate a widget's geometry to ``end_geometry``, stopping prior runs."""
    _stop_animations(widget)
    if not motion_enabled() or not widget.isVisible():
        widget.setGeometry(end_geometry)
        return None
    if widget.geometry() == end_geometry:
        return None
    anim = QPropertyAnimation(widget, b"geometry", widget)
    anim.setDuration(duration)
    anim.setEasingCurve(easing)
    anim.setStartValue(widget.geometry())
    anim.setEndValue(end_geometry)
    widget._tg_geom_anim = anim  # type: ignore[attr-defined]
    anim.start()
    return anim


def animate_height(
    widget: QWidget,
    target_height: int,
    *,
    expand: bool = True,
    duration: int = FADE_MS,
    on_finished=None,
) -> Optional[QPropertyAnimation]:
    """Smoothly expand or collapse a widget's maximumHeight without clipping."""
    _stop_animations(widget)
    if not motion_enabled() or not widget.isVisible():
        widget.setMaximumHeight(QWIDGETSIZE_MAX if expand else 0)
        if not expand:
            widget.setVisible(False)
        if on_finished is not None:
            on_finished()
        return None

    start_h = 0 if expand else widget.height()
    end_h = max(0, target_height) if expand else 0
    widget.setMaximumHeight(start_h)
    anim = QPropertyAnimation(widget, b"maximumHeight", widget)
    anim.setDuration(duration)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    anim.setStartValue(start_h)
    anim.setEndValue(end_h)

    def _done() -> None:
        try:
            if getattr(widget, "_tg_geom_anim", None) is anim:
                widget._tg_geom_anim = None  # type: ignore[attr-defined]
                if expand:
                    widget.setMaximumHeight(QWIDGETSIZE_MAX)
                else:
                    widget.setVisible(False)
                if on_finished is not None:
                    on_finished()
        except RuntimeError:
            pass

    anim.finished.connect(_done)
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

    def switch_to(self, index: int) -> None:
        """Switch pages with a smooth fade (or instantly under Reduce motion)."""
        if index == self._stack.currentIndex():
            return
        current = self._stack.currentWidget()
        if current is not None:
            _stop_animations(current)
            _safe_clear_effect(current)
        self._stack.setCurrentIndex(index)
        target = self._stack.currentWidget()
        if target is not None:
            if motion_enabled() and self._stack.isVisible():
                fade_in(target, duration=FADE_MS)
            else:
                _stop_animations(target)
                _safe_clear_effect(target)
