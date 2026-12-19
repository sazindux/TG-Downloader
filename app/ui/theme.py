"""TGDrop v1.2.0 minimalist design system.

Apple / Google / Linear-grade monochrome + hairline aesthetic with a single
source of truth (``ThemeTokens``) powering both Dark (OLED carbon) and Light
(crisp paper) modes. This module is intentionally Qt-free so unit tests can
validate token completeness without a QApplication.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

from app.constants import THEME_DARK, THEME_LIGHT


# ---------------------------------------------------------------------------
# Disciplined spacing grid (4 / 8 / 12 / 16 / 20 / 24 / 32 px)
# ---------------------------------------------------------------------------
SPACE_1 = 4
SPACE_2 = 8
SPACE_3 = 12
SPACE_4 = 16
SPACE_5 = 20
SPACE_6 = 24
SPACE_8 = 32

# Standard control metrics
INPUT_HEIGHT = 40
BUTTON_HEIGHT = 36
CHIP_HEIGHT = 32
HAIRLINE = "#E5E7EB"


@dataclass(frozen=True, slots=True)
class ThemeTokens:
    """Semantic design tokens for one complete theme mode."""

    name: str

    # Surfaces
    bg: str                    # app canvas / window background
    surface: str               # sidebar / grouped surface
    card: str                  # card / composer surface
    input_bg: str              # subtle input / hover / pill fill
    input_pressed: str         # pressed fill
    hover: str                 # generic hover tint

    # Lines
    border: str                # hairline border
    divider: str               # subtle divider
    focus_ring: str            # focused ring

    # Text
    text: str                  # primary text
    text_secondary: str        # secondary text
    text_muted: str            # muted / placeholder

    # Primary action (monochrome high-contrast)
    primary_bg: str            # primary button background
    primary_hover: str
    primary_text: str          # text on primary background

    # High-emphasis progress / active accent (refined azure)
    accent: str                # progress fill / active states
    accent_hover: str          # hover state for accent buttons
    accent_soft: str           # soft tinted pill background for accent states

    # Restrained semantic accents
    downloading: str
    success: str
    success_soft: str
    warning: str
    warning_soft: str
    danger: str
    danger_soft: str
    queued: str

    # Quick-action chip icon tints (icon stroke only; chip stays neutral)
    tint_violet: str
    tint_amber: str
    tint_coral: str
    tint_teal: str

    # Components
    toast_bg: str
    toast_border: str
    scrollbar_handle: str


DARK_TOKENS = ThemeTokens(
    name=THEME_DARK,
    # Surfaces - true OLED carbon with subtle slate elevation
    bg="#09090B",
    surface="#0E0E11",
    card="#131317",
    input_bg="#1A1A20",
    input_pressed="#23232B",
    hover="#1E1E25",
    # Lines
    border="#27272E",
    divider="#1D1D24",
    focus_ring="#3B82F6",
    # Text
    text="#F4F4F5",
    text_secondary="#A1A1AA",
    text_muted="#71717A",
    # Primary action - crisp monochrome ink
    primary_bg="#F4F4F5",
    primary_hover="#E4E4E7",
    primary_text="#09090B",
    # High-emphasis accent - electric azure
    accent="#3B82F6",
    accent_hover="#2563EB",
    accent_soft="#172554",
    # Semantic accents (WCAG AA contrast on dark surfaces)
    downloading="#3B82F6",
    success="#22C55E",
    success_soft="#052E16",
    warning="#F59E0B",
    warning_soft="#2A1B04",
    danger="#F87171",
    danger_soft="#2D1215",
    queued="#71717A",
    # Quick-action chip tints
    tint_violet="#A78BFA",
    tint_amber="#FBBF24",
    tint_coral="#FB7185",
    tint_teal="#2DD4BF",
    # Components
    toast_bg="#18181D",
    toast_border="#2E2E36",
    scrollbar_handle="#34343D",
)

LIGHT_TOKENS = ThemeTokens(
    name=THEME_LIGHT,
    # Surfaces - pure crisp paper + subtle cool sidebar
    bg="#FFFFFF",
    surface="#F6F7F9",
    card="#FFFFFF",
    input_bg="#F1F3F5",
    input_pressed="#E6E8EC",
    hover="#F1F3F5",
    # Lines
    border="#E5E7EB",
    divider="#ECEEF1",
    focus_ring="#2563EB",
    # Text
    text="#0F172A",
    text_secondary="#525B6B",
    text_muted="#8C95A6",
    # Primary action - deep slate ink
    primary_bg="#0F172A",
    primary_hover="#1E293B",
    primary_text="#FFFFFF",
    # High-emphasis accent - cobalt blue
    accent="#2563EB",
    accent_hover="#1D4ED8",
    accent_soft="#DBEAFE",
    # Semantic accents
    downloading="#2563EB",
    success="#15803D",
    success_soft="#DCFCE7",
    warning="#B45309",
    warning_soft="#FEF3C7",
    danger="#DC2626",
    danger_soft="#FEE2E2",
    queued="#94A3B8",
    # Quick-action chip tints
    tint_violet="#7C3AED",
    tint_amber="#D97706",
    tint_coral="#E11D48",
    tint_teal="#0D9488",
    # Components
    toast_bg="#FFFFFF",
    toast_border="#E5E7EB",
    scrollbar_handle="#D1D5DB",
)

_TOKENS = {THEME_DARK: DARK_TOKENS, THEME_LIGHT: LIGHT_TOKENS}


def get_tokens(theme_name: str) -> ThemeTokens:
    """Return the complete token set for the requested theme mode."""
    return _TOKENS.get(theme_name, DARK_TOKENS)


# Backwards-compatible aliases (v1.1.0 naming) for external consumers.
ThemePalette = ThemeTokens
get_palette = get_tokens


def primary_font_stack() -> str:
    """Platform-appropriate clean system font stack."""
    if sys.platform.startswith("win"):
        return '"Segoe UI Variable Text", "Segoe UI", "Nirmala UI", sans-serif'
    if sys.platform == "darwin":
        return '".AppleSystemUIFont", "SF Pro Text", "Sinhala Sangam MN", sans-serif'
    return '"Inter", "Ubuntu", "Noto Sans", "Noto Sans Sinhala", sans-serif'


def mono_font_stack() -> str:
    """Monospace stack for never-jitter numeric download metrics."""
    if sys.platform.startswith("win"):
        return '"Cascadia Mono", "Consolas", monospace'
    if sys.platform == "darwin":
        return '"SF Mono", "Menlo", monospace'
    return '"JetBrains Mono", "Ubuntu Mono", "DejaVu Sans Mono", monospace'


def validate_tokens(tokens: ThemeTokens) -> list[str]:
    """Return a list of validation problems (empty list means tokens are valid).

    Used by unit tests to guarantee both palettes stay complete and well-formed.
    """
    problems: list[str] = []
    for field_name in tokens.__dataclass_fields__:  # type: ignore[attr-defined]
        value = getattr(tokens, field_name)
        if field_name == "name":
            if not value:
                problems.append("name must not be empty")
            continue
        if not isinstance(value, str) or not value.startswith("#") or len(value) not in (7, 4):
            problems.append(f"{field_name} is not a hex color: {value!r}")
    return problems


def build_stylesheet(theme_name: str = THEME_DARK) -> str:
    """Build the complete application QSS once per theme switch."""
    t = get_tokens(theme_name)
    fonts = primary_font_stack()
    mono = mono_font_stack()

    return f"""
/* ===== TGDrop v1.2.0 minimalist design system ({t.name}) ===== */

QWidget {{
    background-color: transparent;
    color: {t.text};
    font-family: {fonts};
    font-size: 13px;
}}

QMainWindow, QDialog, QMessageBox {{
    background-color: {t.bg};
    color: {t.text};
}}

/* Stacked pages stay transparent over the canvas */
QStackedWidget {{
    background-color: transparent;
}}

QStackedWidget > QWidget {{
    background-color: transparent;
}}

QToolTip {{
    background-color: {t.card};
    color: {t.text};
    border: 1px solid {t.border};
    border-radius: 6px;
    padding: 5px 10px;
    font-size: 12px;
}}

/* ----- Surfaces ----- */

QFrame#Sidebar {{
    background-color: {t.surface};
    border-right: 1px solid {t.border};
}}

QFrame#SidebarFooter {{
    background-color: transparent;
    border-top: 1px solid {t.divider};
}}

QFrame#Card {{
    background-color: {t.card};
    border: 1px solid {t.border};
    border-radius: 12px;
}}

QFrame#SubCard {{
    background-color: {t.card};
    border: 1px solid {t.border};
    border-radius: 10px;
}}

QFrame#ComposerCard {{
    background-color: {t.card};
    border: 1px solid {t.border};
    border-radius: 16px;
}}

QFrame#ComposerCard[focused="true"] {{
    border: 1px solid {t.focus_ring};
}}

QFrame#NavIndicator {{
    background-color: {t.card};
    border: 1px solid {t.border};
    border-radius: 10px;
}}

QFrame#Hairline {{
    background-color: {t.divider};
    border: none;
    max-height: 1px;
}}

QLabel {{
    background-color: transparent;
}}

QLabel#TitleLabel {{
    font-size: 19px;
    font-weight: 700;
    color: {t.text};
}}

QLabel#SectionTitle {{
    font-size: 14px;
    font-weight: 600;
    color: {t.text};
}}

QLabel#MutedLabel {{
    color: {t.text_secondary};
    font-size: 12px;
}}

QLabel#PlaceholderLabel {{
    color: {t.text_muted};
    font-size: 13px;
}}

QLabel#ErrorLabel {{
    color: {t.danger};
    font-size: 12px;
}}

QLabel#WarningLabel {{
    color: {t.warning};
    font-size: 12px;
}}

QLabel#SuccessLabel {{
    color: {t.success};
    font-size: 12px;
}}

QLabel#MetricsLabel {{
    color: {t.text_secondary};
    font-size: 12px;
    font-family: {mono};
}}

QLabel#VersionPill {{
    color: {t.text_muted};
    background-color: {t.input_bg};
    border: 1px solid {t.border};
    border-radius: 8px;
    padding: 1px 7px;
    font-size: 10px;
    font-weight: 600;
}}

QLabel#StepDot {{
    background-color: {t.input_bg};
    border: 1px solid {t.border};
    border-radius: 5px;
    max-width: 10px;
    max-height: 10px;
}}

QLabel#StepDot[done="true"] {{
    background-color: {t.success};
    border: 1px solid {t.success};
}}

QLabel#StepDot[current="true"] {{
    background-color: {t.accent};
    border: 1px solid {t.accent};
}}

QLabel#StepCircle {{
    background-color: {t.input_bg};
    border: 1px solid {t.border};
    border-radius: 11px;
    color: {t.text_secondary};
    font-size: 11px;
    font-weight: 700;
}}

/* ----- Inputs ----- */

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox {{
    background-color: {t.input_bg};
    color: {t.text};
    border: 1px solid {t.border};
    border-radius: 10px;
    padding: 0px 12px;
    selection-background-color: {t.accent};
    selection-color: #FFFFFF;
}}

QPlainTextEdit, QTextEdit {{
    padding: 10px 14px;
}}

QLineEdit, QSpinBox, QComboBox {{
    min-height: 36px;
}}

QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border: 1px solid {t.focus_ring};
    background-color: {t.card};
}}

QLineEdit#LinkInput {{
    background-color: transparent;
    border: none;
    border-radius: 8px;
    padding: 4px 6px;
    font-size: 14px;
    min-height: 34px;
}}

QLineEdit#LinkInput:focus {{
    background-color: transparent;
    border: none;
}}

QLineEdit[invalid="true"] {{
    border: 1px solid {t.danger};
}}

QLineEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{
    color: {t.text_muted};
}}

QComboBox::drop-down {{
    border: none;
    width: 26px;
}}

QComboBox::down-arrow {{
    width: 8px;
    height: 8px;
    border-left: 2px solid {t.text_secondary};
    border-bottom: 2px solid {t.text_secondary};
    margin-right: 8px;
}}

QComboBox QAbstractItemView {{
    background-color: {t.card};
    color: {t.text};
    border: 1px solid {t.border};
    border-radius: 10px;
    padding: 4px;
    selection-background-color: {t.hover};
    selection-color: {t.text};
    outline: none;
}}

QComboBox QAbstractItemView::item {{
    min-height: 28px;
    padding: 4px 10px;
    border-radius: 6px;
}}

QSpinBox::up-button, QSpinBox::down-button {{
    background-color: transparent;
    border: none;
    width: 22px;
}}

QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background-color: {t.hover};
}}

QSpinBox::up-arrow {{
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-bottom: 5px solid {t.text_secondary};
}}

QSpinBox::down-arrow {{
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {t.text_secondary};
}}

/* ----- Buttons ----- */

QPushButton {{
    background-color: {t.input_bg};
    color: {t.text};
    border: 1px solid {t.border};
    border-radius: 10px;
    padding: 4px 14px;
    min-height: 28px;
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: {t.hover};
    border-color: {t.border};
}}

QPushButton:pressed {{
    background-color: {t.input_pressed};
}}

QPushButton:disabled {{
    color: {t.text_muted};
    background-color: {t.input_bg};
    border-color: {t.divider};
}}

QPushButton:focus {{
    border: 1px solid {t.focus_ring};
}}

QPushButton#PrimaryButton {{
    background-color: {t.primary_bg};
    color: {t.primary_text};
    border: 1px solid {t.primary_bg};
    font-weight: 600;
    min-height: 30px;
    padding: 4px 16px;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {t.primary_hover};
    border-color: {t.primary_hover};
}}

QPushButton#PrimaryButton:pressed {{
    background-color: {t.primary_hover};
}}

QPushButton#PrimaryButton:disabled {{
    background-color: {t.input_bg};
    color: {t.text_muted};
    border: 1px solid {t.border};
}}

QPushButton#AccentButton {{
    background-color: {t.accent};
    color: #FFFFFF;
    border: 1px solid {t.accent};
    font-weight: 600;
    min-height: 30px;
    padding: 4px 16px;
}}

QPushButton#AccentButton:hover {{
    background-color: {t.accent_hover};
    border-color: {t.accent_hover};
}}

QPushButton#AccentButton:pressed {{
    background-color: {t.accent_hover};
}}

QPushButton#ComposerSubmitButton {{
    background-color: {t.primary_bg};
    color: {t.primary_text};
    border: none;
    border-radius: 10px;
    padding: 0px;
}}

QPushButton#ComposerSubmitButton:hover {{
    background-color: {t.primary_hover};
}}

QPushButton#ComposerSubmitButton:disabled {{
    background-color: {t.input_bg};
}}

QPushButton#DangerButton {{
    background-color: transparent;
    color: {t.danger};
    border: 1px solid {t.danger};
    font-weight: 600;
}}

QPushButton#DangerButton:hover {{
    background-color: {t.danger_soft};
}}

QPushButton#GhostButton {{
    background-color: transparent;
    border: none;
    color: {t.text_secondary};
    padding: 4px 10px;
    min-height: 26px;
    font-weight: 500;
}}

QPushButton#GhostButton:hover {{
    background-color: {t.hover};
    color: {t.text};
    border: none;
}}

QPushButton#GhostButton:disabled {{
    color: {t.text_muted};
}}

QPushButton#IconButton {{
    background-color: transparent;
    border: 1px solid {t.border};
    border-radius: 9px;
    padding: 0px;
    min-height: 0px;
}}

QPushButton#IconButton:hover {{
    background-color: {t.hover};
    border: 1px solid {t.border};
}}

QPushButton#IconButton:pressed {{
    background-color: {t.input_pressed};
}}

QPushButton#IconButton[flat="true"] {{
    border: none;
    background-color: transparent;
}}

QPushButton#IconButton[flat="true"]:hover {{
    border: none;
    background-color: {t.hover};
}}

QPushButton#NavButton {{
    background-color: transparent;
    border: none;
    border-radius: 10px;
    padding: 0px 12px;
    color: {t.text_secondary};
    font-weight: 500;
    text-align: left;
    min-height: 20px;
}}

QPushButton#NavButton:hover {{
    color: {t.text};
    background-color: transparent;
    border: none;
}}

QPushButton#NavButton[active="true"] {{
    color: {t.text};
    font-weight: 600;
}}

QPushButton#NavButton:focus {{
    border: none;
}}

QPushButton#Chip {{
    background-color: {t.input_bg};
    border: 1px solid {t.border};
    border-radius: 15px;
    padding: 0px 14px;
    color: {t.text_secondary};
    font-size: 12px;
    font-weight: 500;
    min-height: 24px;
}}

QPushButton#Chip:hover {{
    background-color: {t.hover};
    border-color: {t.focus_ring};
    color: {t.text};
}}

QPushButton#Chip[active="true"] {{
    background-color: {t.accent_soft};
    border: 1px solid {t.accent};
    color: {t.accent};
    font-weight: 600;
}}

/* ----- Segmented control ----- */

QFrame#SegmentHost {{
    background-color: {t.input_bg};
    border: 1px solid {t.border};
    border-radius: 10px;
}}

QFrame#SegmentIndicator {{
    background-color: {t.card};
    border: 1px solid {t.border};
    border-radius: 7px;
}}

QPushButton#SegButton {{
    background-color: transparent;
    border: none;
    border-radius: 7px;
    padding: 0px 14px;
    color: {t.text_secondary};
    font-size: 12px;
    font-weight: 500;
    min-height: 22px;
}}

QPushButton#SegButton:hover {{
    color: {t.text};
    border: none;
    background-color: transparent;
}}

QPushButton#SegButton[active="true"] {{
    color: {t.text};
    font-weight: 600;
}}

/* ----- Checkbox ----- */

QCheckBox {{
    background-color: transparent;
    spacing: 10px;
    color: {t.text};
}}

QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border-radius: 5px;
    border: 1px solid {t.border};
    background-color: {t.input_bg};
}}

QCheckBox::indicator:hover {{
    border-color: {t.focus_ring};
}}

QCheckBox::indicator:checked {{
    background-color: {t.accent};
    border: 2px solid {t.accent};
}}

QCheckBox::indicator:disabled {{
    border-color: {t.divider};
    background-color: {t.surface};
}}

/* ----- Scroll areas ----- */

QScrollArea {{
    background-color: transparent;
    border: none;
}}

QScrollArea > QWidget > QWidget {{
    background-color: transparent;
}}

QScrollBar:vertical {{
    background-color: transparent;
    width: 8px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background-color: {t.scrollbar_handle};
    border-radius: 4px;
    min-height: 28px;
}}

QScrollBar::handle:vertical:hover {{
    background-color: {t.text_muted};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}

QScrollBar:horizontal {{
    background-color: transparent;
    height: 8px;
    margin: 2px;
}}

QScrollBar::handle:horizontal {{
    background-color: {t.scrollbar_handle};
    border-radius: 4px;
    min-width: 28px;
}}

QScrollBar::handle:horizontal:hover {{
    background-color: {t.text_muted};
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}

QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
}}

/* ----- Menus ----- */

QMenu {{
    background-color: {t.card};
    border: 1px solid {t.border};
    border-radius: 10px;
    padding: 5px;
}}

QMenu::item {{
    padding: 7px 16px;
    border-radius: 7px;
    color: {t.text};
    background-color: transparent;
}}

QMenu::item:selected {{
    background-color: {t.hover};
    color: {t.text};
}}

QMenu::item:disabled {{
    color: {t.text_muted};
}}

QMenu::separator {{
    height: 1px;
    background-color: {t.divider};
    margin: 4px 8px;
}}

QMenu::icon {{
    padding-left: 4px;
}}
"""
