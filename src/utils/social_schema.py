"""Canonical schema shared by social-source adapters."""

from datetime import datetime, timezone
import re

SOCIAL_FIELDS = [
    "ticker", "asset_name", "exchange", "source", "post_id", "author",
    "author_followers", "timestamp_utc", "title", "text", "likes",
    "dislikes", "views", "url", "is_holder_verified",
]
SOCIAL_REQUIRED_FIELDS = [
    "ticker", "asset_name", "exchange", "source", "post_id", "timestamp_utc", "text",
]


def parse_count(value):
    """Convert common count formats (1,234, 2.1K) into an integer."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip().replace(",", "")
    match = re.fullmatch(r"([\d.]+)\s*([KkMm]?)", text)
    if not match:
        return None
    multiplier = {"": 1, "k": 1_000, "m": 1_000_000}[match.group(2).lower()]
    return int(float(match.group(1)) * multiplier)


def to_utc_iso(value):
    if isinstance(value, datetime):
        parsed = value
    elif value:
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc).isoformat()


def normalize_social_post(
    ticker,
    asset_name,
    exchange,
    source,
    post_id,
    author,
    timestamp_utc,
    text,
    likes=None,
    dislikes=None,
    views=None,
    url=None,
    author_followers=None,
    title=None,
    is_holder_verified=None,
):
    return {
        "ticker": ticker,
        "asset_name": asset_name,
        "exchange": exchange,
        "source": source,
        "post_id": str(post_id or ""),
        "author": str(author or ""),
        "author_followers": parse_count(author_followers),
        "timestamp_utc": to_utc_iso(timestamp_utc),
        "title": str(title or ""),
        "text": str(text or "").strip(),
        "likes": parse_count(likes),
        "dislikes": parse_count(dislikes),
        "views": parse_count(views),
        "url": url,
        "is_holder_verified": is_holder_verified,
    }
