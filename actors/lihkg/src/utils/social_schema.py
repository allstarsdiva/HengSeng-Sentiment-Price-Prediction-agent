
SOCIAL_FIELDS = [
    "ticker",
    "asset_name",
    "exchange",
    "source",
    "post_id",
    "author",
    "timestamp_utc",
    "text",
    "likes",
    "dislikes",
    "views",
    "url"
]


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
    url=None
):
    return {
        "ticker": ticker,
        "asset_name": asset_name,
        "exchange": exchange,
        "source": source,
        "post_id": post_id,
        "author": author,
        "timestamp_utc": timestamp_utc,
        "text": text,
        "likes": likes,
        "dislikes": dislikes,
        "views": views,
        "url": url
    }
