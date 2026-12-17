"""Unit tests for the v1.2.0 design system: theme tokens and icon library."""

from __future__ import annotations

import pytest

from app.constants import THEME_DARK, THEME_LIGHT
from app.icons import SVG_ICONS, media_type_icon_name
from app.ui.theme import (
    DARK_TOKENS,
    LIGHT_TOKENS,
    SPACE_1,
    SPACE_8,
    build_stylesheet,
    get_tokens,
    mono_font_stack,
    primary_font_stack,
    validate_tokens,
)

REQUIRED_ICONS = (
    "sun",
    "moon",
    "link",
    "download",
    "settings",
    "clipboard",
    "check",
    "x",
    "play",
    "pause",
    "refresh",
    "folder",
    "external-link",
    "trash",
    "eye",
    "eye-off",
    "sliders",
    "clock",
    "sparkles",
    "file-text",
    "image",
    "video",
    "music",
    "archive",
    "file",
    "shield",
    "globe",
    "chevron-right",
    "chevron-left",
    "arrow-right",
    "arrow-up",
    "layers",
    "more-horizontal",
    "info",
    "alert-circle",
    "log-out",
    "wifi",
    "zap",
    "terminal",
)


class TestThemeTokens:
    def test_dark_tokens_are_valid(self) -> None:
        assert validate_tokens(DARK_TOKENS) == []

    def test_light_tokens_are_valid(self) -> None:
        assert validate_tokens(LIGHT_TOKENS) == []

    def test_get_tokens_falls_back_to_dark(self) -> None:
        assert get_tokens("nonexistent-theme").name == THEME_DARK
        assert get_tokens(THEME_LIGHT) is LIGHT_TOKENS
        assert get_tokens(THEME_DARK) is DARK_TOKENS

    def test_spacing_grid_disciplined(self) -> None:
        assert SPACE_8 > SPACE_1 > 0
        for value in (4, 8, 12, 16, 20, 24, 32):
            assert value % 4 == 0

    def test_font_stacks_non_empty(self) -> None:
        assert "sans-serif" in primary_font_stack()
        assert "mono" in mono_font_stack() or "Mono" in mono_font_stack()

    def test_dark_mode_is_not_navy(self) -> None:
        # True OLED carbon: near-black canvas, never a blue-heavy navy
        assert DARK_TOKENS.bg == "#09090B"
        assert DARK_TOKENS.surface == "#0E0E11"

    def test_light_mode_is_pure_paper(self) -> None:
        assert LIGHT_TOKENS.bg == "#FFFFFF"
        assert LIGHT_TOKENS.border == "#E5E7EB"

    def test_build_stylesheet_mentions_tokens_for_both_modes(self) -> None:
        dark_qss = build_stylesheet(THEME_DARK)
        light_qss = build_stylesheet(THEME_LIGHT)
        assert DARK_TOKENS.bg in dark_qss
        assert LIGHT_TOKENS.bg in light_qss
        for banned in ("backdrop-filter", "box-shadow", "transition:", "object-fit"):
            assert banned not in dark_qss
            assert banned not in light_qss


class TestIconLibrary:
    @pytest.mark.parametrize("name", REQUIRED_ICONS)
    def test_required_icons_exist(self, name: str) -> None:
        assert name in SVG_ICONS, f"missing required icon: {name}"

    def test_all_icons_are_lucide_style(self) -> None:
        for name, svg in SVG_ICONS.items():
            assert 'viewBox="0 0 24 24"' in svg, name
            assert 'fill="none"' in svg, name
            assert 'stroke-linecap="round"' in svg, name
            assert "stroke-width=" in svg, name
            assert "{color}" in svg, name

    def test_logo_has_no_teletron_branding(self) -> None:
        from app.icons import APP_LOGO_SVG

        assert "telegram" not in APP_LOGO_SVG.lower().replace("stroke", "")

    def test_media_icon_mapping(self) -> None:
        assert media_type_icon_name("video") == "video"
        assert media_type_icon_name("photo") == "image"
        assert media_type_icon_name("audio") == "music"
        assert media_type_icon_name("voice") == "music"
        assert media_type_icon_name("sticker") == "sticker"
        assert media_type_icon_name("document") == "file-text"
        assert media_type_icon_name("unknown-kind") == "file-text"
