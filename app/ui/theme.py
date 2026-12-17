"""Telegram Desktop-inspired Dark and Light QSS themes for TGDrop."""

from __future__ import annotations

from dataclasses import dataclass

from app.constants import THEME_DARK, THEME_LIGHT


@dataclass(frozen=True, slots=True)
class ThemePalette:
    name: str
    bg: str
    surface: str
    card: str
    input_bg: str
    hover: str
    border: str
    divider: str
    progress_track: str
    accent: str
    accent_hover: str
    accent_pressed: str
    text: str
    text_secondary: str
    success: str
    warning: str
    danger: str
    queued: str
    pill_bg: str
    nav_active_bg: str


DARK_PALETTE = ThemePalette(
    name=THEME_DARK,
    bg="#0E1621",
    surface="#17212B",
    card="#202B36",
    input_bg="#242F3D",
    hover="#2A3746",
    border="#2B3948",
    divider="#22303F",
    progress_track="#2B3948",
    accent="#2AABEE",
    accent_hover="#229ED9",
    accent_pressed="#1C88BC",
    text="#F5F7FA",
    text_secondary="#8FA1B3",
    success="#39B54A",
    warning="#E6A23C",
    danger="#E5534B",
    queued="#6C8299",
    pill_bg="#243140",
    nav_active_bg="#233344",
)

LIGHT_PALETTE = ThemePalette(
    name=THEME_LIGHT,
    bg="#F4F6F9",
    surface="#FFFFFF",
    card="#FFFFFF",
    input_bg="#F0F3F7",
    hover="#E6ECF2",
    border="#DCE3EC",
    divider="#E3E9F0",
    progress_track="#DCE3EC",
    accent="#2AABEE",
    accent_hover="#229ED9",
    accent_pressed="#1B85BA",
    text="#17212B",
    text_secondary="#637381",
    success="#2E9E3F",
    warning="#D48806",
    danger="#D93B34",
    queued="#8898AA",
    pill_bg="#EAF0F6",
    nav_active_bg="#E6F4FC",
)


def get_palette(theme_name: str) -> ThemePalette:
    return LIGHT_PALETTE if theme_name == THEME_LIGHT else DARK_PALETTE


def build_stylesheet(theme_name: str = THEME_DARK) -> str:
    """Return the complete Qt StyleSheet for the chosen theme."""
    p = get_palette(theme_name)
    return f"""
QWidget {{
    background-color: {p.bg};
    color: {p.text};
    font-family: "Segoe UI", "Inter", "SF Pro Text", "Noto Sans", "Iskoola Pota", "Nirmala UI", sans-serif;
    font-size: 13px;
}}

QMainWindow, QDialog {{
    background-color: {p.bg};
}}

QFrame#Sidebar {{
    background-color: {p.surface};
    border-right: 1px solid {p.border};
}}

QFrame#SidebarFooter {{
    background-color: transparent;
    border-top: 1px solid {p.divider};
}}

QFrame#Card {{
    background-color: {p.card};
    border: 1px solid {p.border};
    border-radius: 12px;
}}

QFrame#SubCard {{
    background-color: {p.surface};
    border: 1px solid {p.border};
    border-radius: 10px;
}}

QFrame#ToastBanner {{
    background-color: {p.card};
    border: 1px solid {p.accent};
    border-radius: 10px;
}}

QLabel {{
    background-color: transparent;
    padding-top: 1px;
    padding-bottom: 1px;
}}

QLabel#TitleLabel {{
    font-size: 20px;
    font-weight: 700;
    color: {p.text};
}}

QLabel#SectionTitle {{
    font-size: 14px;
    font-weight: 600;
    color: {p.text};
}}

QLabel#MutedLabel {{
    color: {p.text_secondary};
    font-size: 12px;
}}

QLabel#ErrorLabel {{
    color: {p.danger};
    font-size: 12px;
}}

QLabel#WarningLabel {{
    color: {p.warning};
    font-size: 12px;
}}

QLabel#SuccessLabel {{
    color: {p.success};
    font-size: 12px;
}}

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox {{
    background-color: {p.input_bg};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 8px;
    padding: 8px 12px;
    selection-background-color: {p.accent};
    selection-color: #FFFFFF;
}}

QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border: 1px solid {p.accent};
}}

QComboBox::drop-down {{
    border: none;
    width: 24px;
}}

QComboBox QAbstractItemView {{
    background-color: {p.card};
    color: {p.text};
    border: 1px solid {p.border};
    selection-background-color: {p.nav_active_bg};
    selection-color: {p.text};
}}

QPushButton {{
    background-color: {p.input_bg};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: {p.hover};
}}

QPushButton:disabled {{
    color: {p.text_secondary};
    background-color: {p.surface};
    border-color: {p.border};
}}

QPushButton#PrimaryButton {{
    background-color: {p.accent};
    color: #FFFFFF;
    border: none;
    font-weight: 600;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {p.accent_hover};
}}

QPushButton#PrimaryButton:pressed {{
    background-color: {p.accent_pressed};
}}

QPushButton#PrimaryButton:disabled {{
    background-color: {p.border};
    color: {p.text_secondary};
}}

QPushButton#DangerButton {{
    background-color: transparent;
    color: {p.danger};
    border: 1px solid {p.danger};
}}

QPushButton#DangerButton:hover {{
    background-color: {p.danger};
    color: #FFFFFF;
}}

QPushButton#GhostButton {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {p.text_secondary};
    padding: 5px 10px;
}}

QPushButton#GhostButton:hover {{
    background-color: {p.hover};
    color: {p.text};
}}

QPushButton#IconButton {{
    background-color: {p.input_bg};
    border: 1px solid {p.border};
    border-radius: 8px;
    padding: 6px;
}}

QPushButton#IconButton:hover {{
    background-color: {p.hover};
    border-color: {p.accent};
}}

QPushButton#NavButton {{
    background-color: transparent;
    border: none;
    border-radius: 10px;
    padding: 10px 14px;
    text-align: left;
    color: {p.text_secondary};
    font-weight: 600;
}}

QPushButton#NavButton:hover {{
    background-color: {p.hover};
    color: {p.text};
}}

QPushButton#NavButton[active="true"] {{
    background-color: {p.nav_active_bg};
    color: {p.accent};
}}

QPushButton#FilterChip {{
    background-color: {p.surface};
    border: 1px solid {p.border};
    border-radius: 14px;
    padding: 5px 12px;
    color: {p.text_secondary};
    font-size: 12px;
}}

QPushButton#FilterChip:hover {{
    background-color: {p.hover};
    color: {p.text};
}}

QPushButton#FilterChip[active="true"] {{
    background-color: {p.accent};
    border-color: {p.accent};
    color: #FFFFFF;
    font-weight: 600;
}}

QCheckBox {{
    background-color: transparent;
    spacing: 8px;
}}

QCheckBox::indicator {{
    width: 17px;
    height: 17px;
    border-radius: 4px;
    border: 1px solid {p.border};
    background-color: {p.input_bg};
}}

QCheckBox::indicator:checked {{
    background-color: {p.accent};
    border-color: {p.accent};
}}

QProgressBar {{
    background-color: {p.progress_track};
    border: none;
    border-radius: 3px;
    min-height: 6px;
    max-height: 6px;
    text-align: center;
}}

QProgressBar::chunk {{
    background-color: {p.accent};
    border-radius: 3px;
    margin: 0px;
}}

QProgressBar[status="downloading"]::chunk {{
    background-color: {p.accent};
}}

QProgressBar[status="completed"]::chunk {{
    background-color: {p.success};
}}

QProgressBar[status="paused"]::chunk {{
    background-color: {p.warning};
}}

QProgressBar[status="failed"]::chunk {{
    background-color: {p.danger};
}}

QProgressBar[status="queued"]::chunk {{
    background-color: {p.queued};
}}

QScrollArea {{
    background-color: transparent;
    border: none;
}}

QScrollBar:vertical {{
    background-color: transparent;
    width: 8px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background-color: {p.border};
    border-radius: 4px;
    min-height: 24px;
}}

QScrollBar::handle:vertical:hover {{
    background-color: {p.text_secondary};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QMenu {{
    background-color: {p.card};
    border: 1px solid {p.border};
    border-radius: 8px;
    padding: 4px;
}}

QMenu::item {{
    padding: 7px 16px;
    border-radius: 6px;
}}

QMenu::item:selected {{
    background-color: {p.nav_active_bg};
    color: {p.accent};
}}
"""
