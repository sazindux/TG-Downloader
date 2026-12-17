"""Unit tests for human-friendly Telegram/MTProto error formatting."""

from __future__ import annotations

from app.utils import format_friendly_error


def test_invoke_with_layer_error_mapped_cleanly() -> None:
    raw = (
        "The very first request must always be InvokeWithLayerRequest "
        "(caused by InitConnectionRequest(ImportAuthorizationRequest))"
    )
    summary, details = format_friendly_error(raw)
    assert "handshake" in summary.lower()
    assert "retry" in summary.lower()
    assert details == raw


def test_flood_wait_error_preserves_seconds() -> None:
    raw = "FloodWaitError: A wait of 42 seconds is required"
    summary, details = format_friendly_error(raw)
    assert "42s" in summary
    assert details == raw


def test_channel_private_and_api_id_published_flood() -> None:
    s1, d1 = format_friendly_error("ChannelPrivateError: The channel specified is private")
    assert "private channel" in s1.lower()
    assert "ChannelPrivateError" in d1

    s2, d2 = format_friendly_error("API_ID_PUBLISHED_FLOOD: API ID is rate limited")
    assert "settings" in s2.lower()
    assert "API_ID_PUBLISHED_FLOOD" in d2


def test_unknown_long_error_condensed_and_raw_preserved() -> None:
    raw = "UnexpectedProtocolError: " + ("x" * 120)
    summary, details = format_friendly_error(raw)
    assert len(summary) <= 80
    assert summary.endswith("...")
    assert details == raw
