"""Apify adapters. API tokens are read only from the environment."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from apify_client import ApifyClient

from src.utils.assets import ALL_ASSETS, ASSET_BY_TICKER
from src.utils.social_schema import normalize_social_post

NAVER_ACTOR_ID = os.getenv("APIFY_NAVER_ACTOR_ID", "hgservices/naver-stock-discussion-scraper")
TELEGRAM_ACTOR_ID = os.getenv("APIFY_TELEGRAM_ACTOR_ID", "lofomachines/telegram-keyword-search-scraper")
LIHKG_ACTOR_ID = os.getenv("APIFY_LIHKG_ACTOR_ID", "PJDFRxJdpPknN9nYn")
NAVER_STOCKS = {asset["code"]: asset for asset in ALL_ASSETS}


def _client():
    token = os.getenv("APIFY_API_TOKEN")
    if not token:
        raise RuntimeError("APIFY_API_TOKEN is missing; add it to .env")
    return ApifyClient(token)


def _run_actor(actor_id, actor_input, max_items, charge_cap_usd):
    cap = Decimal(str(charge_cap_usd)) if charge_cap_usd is not None else None
    run = _client().actor(actor_id).call(
        run_input=actor_input,
        max_items=max_items,
        max_total_charge_usd=cap,
    )
    if not run:
        raise RuntimeError(f"Apify actor {actor_id} did not return a run")
    if run.status != "SUCCEEDED":
        raise RuntimeError(f"Apify actor {actor_id} ended with {run.status}")
    return run, _client().dataset(run.default_dataset_id).list_items(
        limit=max_items, clean=True
    ).items


def _raw_record_key(item):
    identifier = item.get("reply_id") or item.get("postId") or item.get("post_id") or item.get("id")
    if identifier is not None:
        scope = item.get("thread_id") or item.get("stockCode") or item.get("code") or ""
        return str(scope), str(identifier)
    return json.dumps(item, ensure_ascii=False, sort_keys=True, default=str)


def _save_raw(filename, records, merge=False):
    path = Path("data/raw/social") / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    if merge and path.exists():
        try:
            previous = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(previous, list):
                merged = {_raw_record_key(row): row for row in previous if isinstance(row, dict)}
                merged.update({_raw_record_key(row): row for row in records if isinstance(row, dict)})
                records = list(merged.values())
        except (OSError, json.JSONDecodeError):
            pass
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def fetch_naver_posts(days_back=10, max_results_per_stock=100, charge_cap_usd=1.0):
    """Fetch a bounded, recent sample from Naver's stock discussion boards."""
    cutoff = datetime.now(ZoneInfo("Asia/Seoul")) - timedelta(days=days_back)
    stocks = [asset["code"] for asset in ALL_ASSETS if asset["ticker"].endswith(".KS")]
    run, items = _run_actor(
        NAVER_ACTOR_ID,
        {
            "stocks": stocks,
            "dateFrom": cutoff.strftime("%Y-%m-%d"),
            "maxResults": max_results_per_stock,
        },
        max_items=len(stocks) * max_results_per_stock,
        charge_cap_usd=charge_cap_usd,
    )

    normalized = []
    for item in items:
        if item.get("type", "post") != "post":
            continue
        code = str(item.get("stockCode") or item.get("code") or "").zfill(6)
        asset = NAVER_STOCKS.get(code)
        if not asset:
            continue
        written_at = item.get("writtenAt") or item.get("date")
        if written_at:
            parsed = datetime.fromisoformat(str(written_at).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=ZoneInfo("Asia/Seoul"))
            written_at = parsed.astimezone(timezone.utc)
        normalized.append(
            normalize_social_post(
                ticker=asset["ticker"],
                asset_name=asset["name"],
                exchange="KRX",
                source="Naver Finance",
                post_id=item.get("postId"),
                author=item.get("author"),
                timestamp_utc=written_at,
                title=item.get("title"),
                text=item.get("text") or item.get("title"),
                likes=item.get("likes"),
                dislikes=item.get("dislikes"),
                views=item.get("views"),
                url=item.get("url"),
                is_holder_verified=item.get("isHolderVerified"),
            )
        )
    path = _save_raw("apify_naver_posts.json", items, merge=True)
    print(f"Naver: {len(normalized)} posts from {len(stocks)} stocks (run {run.id}); raw data: {path}")
    return normalized


def fetch_lihkg_posts(
    actor_id=LIHKG_ACTOR_ID, days_back=10, max_threads=1,
    max_replies=10, charge_cap_usd=0.5, proxy_group=None,
):
    """Fetch a small, charge-bounded sample from LIHKG."""
    client = _client()
    per_run_cap = Decimal(str(charge_cap_usd)) / 2
    max_replies = max(0, int(max_replies))
    proxy_group = str(proxy_group or "").strip().upper()
    if proxy_group and proxy_group != "RESIDENTIAL":
        raise ValueError("LIHKG_PROXY_GROUP currently supports only RESIDENTIAL")
    proxy_config = (
        {"useApifyProxy": True, "apifyProxyGroups": [proxy_group]}
        if proxy_group else None
    )
    assets = [asset for asset in ALL_ASSETS if asset["ticker"].endswith(".HK")]
    queries = [asset["keywords"][-1] for asset in assets]
    search_run = client.actor(actor_id).call(
        run_input={
            "mode": "search", "keywords": queries, "order": "desc_reply_time",
            "dateFrom": f"{days_back}d", "maxItems": max_threads,
            **({"proxyConfiguration": proxy_config} if proxy_config else {}),
        },
        max_items=len(queries) * max_threads,
        max_total_charge_usd=per_run_cap,
    )
    if not search_run or search_run.status != "SUCCEEDED":
        raise RuntimeError(f"LIHKG search actor ended with {getattr(search_run, 'status', 'no run')}")
    search_items = client.dataset(search_run.default_dataset_id).list_items(
        limit=len(queries) * max_threads, clean=True
    ).items
    _save_raw("apify_lihkg_search.json", search_items, merge=True)
    thread_asset = {}
    for item in search_items:
        query = str(item.get("source_query") or "").casefold()
        asset = next((a for a in assets if any(term.casefold() in query for term in a["keywords"])), None)
        if asset and item.get("thread_id"):
            thread_asset[str(item["thread_id"])] = asset
    thread_ids = list(thread_asset)
    if not thread_ids:
        print(f"LIHKG: search returned no matching threads (run {search_run.id}); retained earlier raw data")
        return []
    # The actor bills per thread and reply; keep the requested sample small in
    # addition to the Apify per-run charge ceiling.
    max_threads_by_budget = max(
        0,
        int((per_run_cap - Decimal("0.005")) // (Decimal("0.008") + Decimal("0.003") * max_replies)),
    ) if per_run_cap > Decimal("0.005") else 0
    thread_ids = thread_ids[:max_threads_by_budget]
    if not thread_ids:
        print("LIHKG: detail budget is too small for one bounded thread; retained earlier raw data")
        return []
    detail_item_limit = len(thread_ids) * (max_replies + 1)
    thread_run = client.actor(actor_id).call(
        run_input={
            "mode": "thread", "threadIds": thread_ids,
            "maxItems": len(thread_ids), "maxReplies": max_replies,
            **({"proxyConfiguration": proxy_config} if proxy_config else {}),
        },
        max_items=detail_item_limit,
        max_total_charge_usd=per_run_cap,
    )
    if not thread_run:
        raise RuntimeError("LIHKG thread actor did not return a run")
    if thread_run.status != "SUCCEEDED":
        print(f"LIHKG detail run ended with {thread_run.status}; keeping any partial dataset rows")
    items = client.dataset(thread_run.default_dataset_id).list_items(
        limit=detail_item_limit, clean=True
    ).items
    _save_raw("apify_lihkg_posts.json", items, merge=True)
    normalized = []
    for item in items:
        asset = thread_asset.get(str(item.get("thread_id") or ""))
        if not asset:
            continue
        normalized.append(normalize_social_post(**{
            "ticker": asset["ticker"],
            "asset_name": asset["name"],
            "exchange": "HKEX",
            "source": "LIHKG",
            "post_id": item.get("reply_id") or item.get("thread_id"),
            "author": item.get("author"),
            "timestamp_utc": item.get("created_at"),
            "title": item.get("title"),
            "text": item.get("content") or item.get("title"),
            "likes": item.get("like_count"),
            "dislikes": item.get("dislike_count"),
            "views": item.get("views"),
            "url": item.get("thread_url"),
            "author_followers": item.get("author_followers"),
        }))
    print(f"LIHKG: {len(normalized)} posts from {len(thread_ids)} threads (runs {search_run.id}, {thread_run.id})")
    return normalized


def fetch_telegram_posts(channels, days_back=10, max_per_channel=20, charge_cap_usd=1.0):
    """Fetch from known public channels; channel mode avoids paid search sub-runs."""
    channels = [channel.strip().lstrip("@") for channel in channels if channel.strip()]
    if not channels:
        raise ValueError("Provide public Telegram channel handles in TELEGRAM_CHANNELS_*")
    run, items = _run_actor(
        TELEGRAM_ACTOR_ID,
        {
            "mode": "channel",
            "channels": channels,
            "channelMaxMessages": max_per_channel,
            "channelAfterDate": f"{days_back} days",
        },
        max_items=len(channels) * max_per_channel,
        charge_cap_usd=charge_cap_usd,
    )
    normalized = []
    for item in items:
        if not item.get("text") or not item.get("date"):
            continue
        date = datetime.fromisoformat(str(item["date"]).replace("Z", "+00:00"))
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        text = str(item["text"])
        for asset in ALL_ASSETS:
            if any(keyword.lower() in text.lower() for keyword in asset["keywords"]):
                normalized.append(normalize_social_post(
                    ticker=asset["ticker"], asset_name=asset["name"],
                    exchange="HKEX" if asset["ticker"].endswith(".HK") else "KRX",
                    source="Telegram", post_id=f"{item.get('source_id')}:{item.get('id')}",
                    author=item.get("sender"), timestamp_utc=date, text=text,
                    views=item.get("view_count"), url=item.get("source_url"),
                ))
    _save_raw("apify_telegram_posts.json", items)
    print(f"Telegram: {len(normalized)} matched posts (run {run.id})")
    return normalized
