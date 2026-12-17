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
INPUT_HEIGHT = 44
BUTTON_HEIGHT = 40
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

    # High-emphasis progress / active accent (refined blue)
    accent: str                # progress fill / active states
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
    # Surfaces - true OLED carbon, never navy
    bg="#09090B",
    surface="#0E0E11",
    card="#121215",
    input_bg="#18181C",
    input_pressed="#202026",
    hover="#1C1C21",
    # Lines
    border="#242429",
    divider="#1B1B20",
    focus_ring="#52525B",
    # Text
    text="#F4F4F5",
    text_secondary="#A1A1AA",
    text_muted="#71717A",
    # Primary action - sleek monochrome
    primary_bg="#F4F4F5",
    primary_hover="#E4E4E7",
    primary_text="#09090B",
    # High-emphasis accent
    accent="#3B82F6",
    accent_soft="#101828",
    # Semantic accents
    downloading="#3B82F6",
    success="#22C55E",
    success_soft="#0C1F16",
    warning="#F59E0B",
    warning_soft="#231703",
    danger="#EF4444",
    danger_soft="#271012",
    queued="#71717A",
    # Quick-action chip tints
    tint_violet="#8B5CF6",
    tint_amber="#F59E0B",
    tint_coral="#F43F5E",
    tint_teal="#14B8A6",
    # Components
    toast_bg="#18181C",
    toast_border="#2E2E33",
    scrollbar_handle="#2E2E33",
)

LIGHT_TOKENS = ThemeTokens(
    name=THEME_LIGHT,
    # Surfaces - pure crisp paper
    bg="#FFFFFF",
    surface="#F8F9FA",
    card="#FFFFFF",
    input_bg="#F3F4F6",
    input_pressed="#ECEEF1",
    hover="#F3F4F6",
    # Lines
    border="#E5E7EB",
    divider="#F0F1F3",
    focus_ring="#18181B",
    # Text
    text="#111827",
    text_secondary="#6B7280",
    text_muted="#9CA3AF",
    # Primary action - monochrome ink
    primary_bg="#111827",
    primary_hover="#27272A",
    primary_text="#FFFFFF",
    # High-emphasis accent
    accent="#2563EB",
    accent_soft="#EFF5FF",
    # Semantic accents
    downloading="#2563EB",
    success="#16A34A",
    success_soft="#EAF7EF",
    warning="#D97706",
    warning_soft="#FEF6E7",
    danger="#DC2626",
    danger_soft="#FDEDED",
    queued="#9CA3AF",
    # Quick-action chip tints
    tint_violet="#7C3AED",
    tint_amber="#D97706",
    tint_coral="#E11D48",
    tint_teal="#0D9488",
    # Components
    toast_bg="#FFFFFF",
    toast_border="#E5E7EB",
    scrollbar_handle="#E5E7EB",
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
    background-color: {t.bg};
    color: {t.text};
    font-family: {fonts};
    font-size: 13px;
}}

QMainWindow, QDialog {{
    background-color: {t.bg};
}}

/* Stacked pages must never paint their own band over cards */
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
    padding: 6px 10px;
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
    border-radius: 18px;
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

QLabel {{ background-color: transparent; }}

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
    border-radius: 9px;
    padding: 1px 8px;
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
    background-color: {t.text};
    border: 1px solid {t.text};
}}

QLabel#StepDot[current="true"] {{
    background-color: {t.text};
    border: 1px solid {t.text};
}}

QLabel#StepCircle {{
    background-color: transparent;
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
    padding: 0px 14px;
    selection-background-color: {t.accent};
    selection-color: {t.primary_text};
}}

QPlainTextEdit, QTextEdit {{
    padding: 10px 14px;
}}

QLineEdit {{ min-height: {INPUT_HEIGHT - 16}px; }}

QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border: 1px solid {t.focus_ring};
    background-color: {t.card};
}}

QLineEdit[invalid="true"] {{
    border: 1px solid {t.danger};
}}

QLineEdit:disabled, QPlainTextEdit:disabled {{
    color: {t.text_muted};
}}

QComboBox::drop-down {{
    border: none;
    width: 26px;
}}

QComboBox QAbstractItemView {{
    background-color: {t.card};
    color: {t.text};
    border: 1px solid {t.border};
    border-radius: 10px;
    padding: 4px;
    selection-background-color: {t.input_bg};
    selection-color: {t.text};
    outline: none;
}}

QSpinBox::up-button, QSpinBox::down-button {{
    background-color: {t.input_bg};
    border: none;
    width: 18px;
}}

QSpinBox::up-arrow, QSpinBox::down-arrow {{
    width: 0px;
    height: 0px;
}}

/* ----- Buttons ----- */

QPushButton {{
    background-color: {t.input_bg};
    color: {t.text};
    border: 1px solid {t.border};
    border-radius: 10px;
    padding: 0px 16px;
    min-height: {BUTTON_HEIGHT - 20}px;
    font-weight: 500;
}}

QPushButton:hover {{ background-color: {t.input_pressed}; }}
QPushButton:pressed {{ background-color: {t.input_pressed}; }}

QPushButton:disabled {{
    color: {t.text_muted};
    background-color: {t.input_bg};
    border-color: {t.border};
}}

QPushButton:focus {{ border: 1px solid {t.focus_ring}; }}

QPushButton#PrimaryButton {{
    background-color: {t.primary_bg};
    color: {t.primary_text};
    border: none;
    font-weight: 600;
    min-height: {BUTTON_HEIGHT - 16}px;
}}

QPushButton#PrimaryButton:hover {{ background-color: {t.primary_hover}; }}
QPushButton#PrimaryButton:pressed {{ background-color: {t.primary_hover}; }}
QPushButton#PrimaryButton:disabled {{
    background-color: {t.input_bg};
    color: {t.text_muted};
    border: 1px solid {t.border};
}}

QPushButton#AccentButton {{
    background-color: {t.accent};
    color: #FFFFFF;
    border: none;
    font-weight: 600;
    min-height: {BUTTON_HEIGHT - 16}px;
}}

QPushButton#AccentButton:hover {{
    background-color: {t.accent};
    border: none;
}}

QPushButton#DangerButton {{
    background-color: transparent;
    color: {t.danger};
    border: 1px solid {t.danger};
    font-weight: 600;
}}

QPushButton#DangerButton:hover {{ background-color: {t.danger_soft}; }}

QPushButton#GhostButton {{
    background-color: transparent;
    border: none;
    color: {t.text_secondary};
    padding: 0px 10px;
    font-weight: 500;
}}

QPushButton#GhostButton:hover {{
    background-color: {t.input_bg};
    color: {t.text};
    border: none;
}}

QPushButton#GhostButton:disabled {{ color: {t.text_muted}; }}

QPushButton#IconButton {{
    background-color: transparent;
    border: 1px solid {t.border};
    border-radius: 9px;
    padding: 0px;
}}

QPushButton#IconButton:hover {{
    background-color: {t.input_bg};
    border: 1px solid {t.border};
}}

QPushButton#IconButton:pressed {{ background-color: {t.input_pressed}; }}

QPushButton#IconButton[flat="true"] {{
    border: none;
    background-color: transparent;
}}

QPushButton#IconButton[flat="true"]:hover {{
    border: none;
    background-color: {t.input_bg};
}}

QPushButton#NavButton {{
    background-color: transparent;
    border: none;
    border-radius: 10px;
    padding: 0px 14px;
    color: {t.text_secondary};
    font-weight: 600;
    text-align: left;
    min-height: 20px;
}}

QPushButton#NavButton:hover {{ color: {t.text}; background-color: transparent; border: none; }}
QPushButton#NavButton:focus {{ border: none; }}

QPushButton#Chip {{
    background-color: {t.input_bg};
    border: 1px solid {t.border};
    border-radius: 15px;
    padding: 0px 14px;
    color: {t.text_secondary};
    font-size: 12px;
    font-weight: 500;
    min-height: {CHIP_HEIGHT - 16}px;
}}

QPushButton#Chip:hover {{
    background-color: {t.input_pressed};
    color: {t.text};
}}

QPushButton#Chip[active="true"] {{
    background-color: {t.card};
    border: 1px solid {t.text};
    color: {t.text};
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
    border-radius: 8px;
}}

QPushButton#SegButton {{
    background-color: transparent;
    border: none;
    border-radius: 8px;
    padding: 0px 14px;
    color: {t.text_secondary};
    font-size: 12px;
    font-weight: 500;
    min-height: 22px;
}}

QPushButton#SegButton:hover {{ color: {t.text}; border: none; background-color: transparent; }}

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

QCheckBox::indicator:hover {{ border-color: {t.focus_ring}; }}

QCheckBox::indicator:checked {{
    background-color: {t.text};
    border-color: {t.text};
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

QScrollArea > QWidget > QWidget {{ background-color: transparent; }}

QScrollBar:vertical {{
    background-color: transparent;
    width: 8px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background-color: {t.scrollbar_handle};
    border-radius: 4px;
    min-height: 24px;
}}

QScrollBar::handle:vertical:hover {{ background-color: {t.focus_ring}; }}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}

QScrollBar:horizontal {{
    background-color: transparent;
    height: 8px;
    margin: 2px;
}}

QScrollBar::handle:horizontal {{
    background-color: {t.scrollbar_handle};
    border-radius: 4px;
    min-width: 24px;
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0px; }}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; }}

/* ----- Menus ----- */

QMenu {{
    background-color: {t.card};
    border: 1px solid {t.border};
    border-radius: 10px;
    padding: 6px;
}}

QMenu::item {{
    padding: 7px 18px;
    border-radius: 7px;
    color: {t.text};
    background-color: transparent;
}}

QMenu::item:selected {{
    background-color: {t.input_bg};
    color: {t.text};
}}

QMenu::separator {{
    height: 1px;
    background-color: {t.divider};
    margin: 4px 8px;
}}

QMenu::icon {{ padding-left: 4px; }}

/* ----- Dialogs ----- */

QDialog {{
    background-color: {t.bg};
    color: {t.text};
}}
"""
