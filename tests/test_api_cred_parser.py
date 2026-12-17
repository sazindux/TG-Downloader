"""Unit tests for Telegram API credential clipboard parser and validator."""

from __future__ import annotations

from app.api_cred_parser import (
    BOT_TOKEN_WARNING,
    MAX_INT32,
    parse_api_credentials_text,
    validate_api_credentials,
)


def test_parse_single_valid_api_id() -> None:
    res = parse_api_credentials_text("24961234")
    assert res.api_id == 24961234
    assert res.api_hash is None
    assert res.is_bot_token is False


def test_parse_single_valid_api_hash() -> None:
    res = parse_api_credentials_text("0123456789ABCDEF0123456789abcdef")
    assert res.api_id is None
    assert res.api_hash == "0123456789abcdef0123456789abcdef"
    assert res.is_bot_token is False


def test_parse_combined_multiline_paste_from_my_telegram_org() -> None:
    block = """App api_id:
    29184756
    App api_hash:
    a1b2c3d4e5f60718293a4b5c6d7e8f90
    """
    res = parse_api_credentials_text(block)
    assert res.api_id == 29184756
    assert res.api_hash == "a1b2c3d4e5f60718293a4b5c6d7e8f90"
    assert res.is_bot_token is False


def test_reject_out_of_range_64bit_integer() -> None:
    # Greater than signed 32-bit int max (2,147,483,647)
    res = parse_api_credentials_text(str(MAX_INT32 + 1))
    assert res.api_id is None
    assert res.found_any is False

    ok, err, api_id, _ = validate_api_credentials(
        "9999999999", "0123456789abcdef0123456789abcdef"
    )
    assert ok is False
    assert api_id == 0
    assert "32-bit" in err


def test_reject_botfather_token_explicitly() -> None:
    token = "123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw"
    res = parse_api_credentials_text(token)
    assert res.is_bot_token is True
    assert res.api_id is None
    assert res.api_hash is None
    assert res.warning == BOT_TOKEN_WARNING

    ok, err, _, _ = validate_api_credentials(token, "0123456789abcdef0123456789abcdef")
    assert ok is False
    assert "BotFather" in err


def test_ignore_random_non_matching_clipboard_text() -> None:
    for noise in (
        "",
        "   ",
        "https://t.me/channel/12345",
        "Hello world from clipboard!",
        "1234",  # too short
        "zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz",  # non-hex 32 chars
    ):
        res = parse_api_credentials_text(noise)
        assert res.found_any is False
        assert res.is_bot_token is False
