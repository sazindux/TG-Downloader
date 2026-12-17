"""Unit tests for app.link_parser covering all Telegram URL and deep-link formats."""

from __future__ import annotations

import pytest

from app.link_parser import LinkParseError, parse_telegram_link


def test_public_post_link() -> None:
    parsed = parse_telegram_link("https://t.me/telegram/123")
    assert parsed.is_private is False
    assert parsed.username == "telegram"
    assert parsed.message_id == 123
    assert parsed.topic_id is None
    assert parsed.peer_id is None
    assert parsed.single_only is False
    assert parsed.normalized_url == "https://t.me/telegram/123"


def test_public_post_http_and_bare_scheme() -> None:
    p1 = parse_telegram_link("http://telegram.me/My_Channel_01/456/")
    assert p1.username == "My_Channel_01"
    assert p1.message_id == 456

    p2 = parse_telegram_link("t.me/s/durov/789")
    assert p2.username == "durov"
    assert p2.message_id == 789
    assert p2.normalized_url == "https://t.me/durov/789"


def test_public_topic_post_link() -> None:
    parsed = parse_telegram_link("https://t.me/python_forum/42/999")
    assert parsed.is_private is False
    assert parsed.username == "python_forum"
    assert parsed.topic_id == 42
    assert parsed.message_id == 999
    assert parsed.normalized_url == "https://t.me/python_forum/42/999"


def test_private_channel_post_link() -> None:
    parsed = parse_telegram_link("https://t.me/c/1987654321/55")
    assert parsed.is_private is True
    assert parsed.channel_id == 1987654321
    assert parsed.peer_id == -1001987654321
    assert parsed.message_id == 55
    assert parsed.topic_id is None
    assert parsed.normalized_url == "https://t.me/c/1987654321/55"


def test_private_topic_post_link() -> None:
    parsed = parse_telegram_link("https://t.me/c/1234567890/7/888")
    assert parsed.is_private is True
    assert parsed.channel_id == 1234567890
    assert parsed.peer_id == -1001234567890
    assert parsed.topic_id == 7
    assert parsed.message_id == 888
    assert parsed.normalized_url == "https://t.me/c/1234567890/7/888"


def test_deep_link_privatepost_and_thread() -> None:
    parsed = parse_telegram_link("tg://privatepost?channel=1122334455&post=321&thread=12")
    assert parsed.is_private is True
    assert parsed.channel_id == 1122334455
    assert parsed.peer_id == -1001122334455
    assert parsed.topic_id == 12
    assert parsed.message_id == 321


def test_query_single_and_comment() -> None:
    parsed = parse_telegram_link("https://t.me/c/1555666777/200?single&comment=99")
    assert parsed.single_only is True
    assert parsed.comment_id == 99
    assert parsed.peer_id == -1001555666777
    assert parsed.message_id == 200


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "not a link",
        "https://example.com/channel/123",
        "https://t.me/only_username",
        "https://t.me/+AbCdEfGhIjK",
        "https://t.me/joinchat/AbCdEfGh",
        "https://t.me/c/notanumber/123",
        "https://t.me/c/123456/notanumber",
        "https://t.me/c/123456/0",
        "tg://privatepost?channel=abc&post=10",
        "tg://unknown?foo=bar",
    ],
)
def test_invalid_links_raise(bad_url: str) -> None:
    with pytest.raises(LinkParseError):
        parse_telegram_link(bad_url)
