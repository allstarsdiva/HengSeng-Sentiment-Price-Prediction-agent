"""Fetch recent news snippets for the configured assets with Exa."""

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path

from exa_py import Exa

from src.utils.assets import ALL_ASSETS


def _value(obj, *names, default=None):
    for name in names:
        value = obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)
        if value is not None:
            return value
    return default


def fetch_news(days_back=10, results_per_asset=5):
    api_key = os.getenv("EXA_API_KEY")
    if not api_key:
        raise RuntimeError("EXA_API_KEY is missing; add it to .env")
    exa = Exa(api_key=api_key)
    cutoff = datetime.now(timezone.utc) - timedelta(days=days_back)
    records = []
    for asset in ALL_ASSETS:
        query = f"{asset['name']} {asset['ticker']} stock market news"
        response = exa.search(
            query,
            num_results=results_per_asset,
            type="auto",
            start_published_date=cutoff.isoformat(),
            contents={"highlights": {"num_sentences": 3}},
        )
        for result in response.results:
            published = _value(result, "published_date", "publishedDate")
            records.append({
                "ticker": asset["ticker"],
                "asset_name": asset["name"],
                "exchange": "HKEX" if asset["ticker"].endswith(".HK") else "KRX",
                "source": "Exa",
                "title": _value(result, "title", default=""),
                "url": _value(result, "url", default=""),
                "published_at": published,
                "text": " ".join(_value(result, "highlights", default=[]) or []),
                "author": _value(result, "author", default=""),
                "query": query,
            })
    path = Path("data/raw/news/exa_news.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"Exa: saved {len(records)} news results to {path}")
    return records

