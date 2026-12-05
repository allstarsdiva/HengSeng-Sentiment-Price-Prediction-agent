"""Run the sentiment ingestion, scoring and next-bar forecasting workflow."""

import argparse
import os
from pathlib import Path
from decimal import Decimal

from dotenv import load_dotenv

from src.analysis.pipeline import load_news, load_social_posts, score_and_forecast
from src.ingestion.apify_sources import LIHKG_ACTOR_ID, fetch_lihkg_posts, fetch_naver_posts, fetch_telegram_posts
from src.ingestion.exa_news import fetch_news
from src.ingestion.prices import fetch_prices


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days-back", type=int, default=10)
    parser.add_argument("--fetch-apify", action="store_true", help="Fetch a fresh, bounded Naver sample")
    parser.add_argument("--fetch-lihkg", action="store_true", help="Run the configured deployed LIHKG actor")
    parser.add_argument("--fetch-telegram", action="store_true", help="Use public handles in TELEGRAM_CHANNELS_HK/KR")
    parser.add_argument("--fetch-exa", action="store_true", help="Fetch recent asset news from Exa")
    parser.add_argument("--refresh-prices", action="store_true", help="Refresh daily bars from Yahoo Finance")
    parser.add_argument("--offline", action="store_true", help="Use cached data only; refuse missing inputs instead of fetching")
    args = parser.parse_args()

    raw_news = Path("data/raw/news/exa_news.json")
    price_file = Path("data/processed/prices.csv")
    if args.offline:
        if args.fetch_apify or args.fetch_lihkg or args.fetch_telegram or args.fetch_exa or args.refresh_prices:
            parser.error("--offline cannot be combined with fetch or refresh flags")
        missing = [str(path) for path in (raw_news, price_file) if not path.exists()]
        if missing:
            parser.error("--offline requires cached inputs; missing: " + ", ".join(missing))
    else:
        if not raw_news.exists() and not args.fetch_exa:
            parser.error(f"Missing {raw_news}; pass --fetch-exa to make an explicit Exa request")
        if not price_file.exists() and not args.refresh_prices:
            parser.error(f"Missing {price_file}; pass --refresh-prices to download price history")

    apify_fetches = sum((args.fetch_apify, args.fetch_lihkg, args.fetch_telegram))
    apify_budget = Decimal(os.getenv("APIFY_MAX_CHARGE_USD", "0.00"))
    if apify_budget < 0:
        parser.error("APIFY_MAX_CHARGE_USD cannot be negative")
    if apify_budget == 0 and apify_fetches:
        parser.error("Apify fetching is disabled at the zero-spend default; set APIFY_MAX_CHARGE_USD explicitly when budget is available")
    per_source_cap = apify_budget / apify_fetches if apify_fetches else Decimal("0")
    if apify_fetches:
        print(
            f"Apify total charge cap: ${apify_budget:.2f}; "
            f"maximum per enabled source: ${per_source_cap:.2f}"
        )

    if args.fetch_apify:
        fetch_naver_posts(
            days_back=args.days_back,
            max_results_per_stock=int(os.getenv("NAVER_MAX_RESULTS_PER_STOCK", "100")),
            charge_cap_usd=per_source_cap,
        )
    if args.fetch_lihkg:
        actor_id = os.getenv("APIFY_LIHKG_ACTOR_ID") or LIHKG_ACTOR_ID
        fetch_lihkg_posts(
            actor_id,
            days_back=args.days_back,
            max_threads=int(os.getenv("LIHKG_MAX_THREADS", "1")),
            max_replies=int(os.getenv("LIHKG_MAX_REPLIES_PER_THREAD", "10")),
            charge_cap_usd=per_source_cap,
            proxy_group=os.getenv("LIHKG_PROXY_GROUP"),
        )
    if args.fetch_telegram:
        channels = [
            value.strip()
            for key in ("TELEGRAM_CHANNELS_HK", "TELEGRAM_CHANNELS_KR")
            for value in os.getenv(key, "").split(",")
            if value.strip()
        ]
        fetch_telegram_posts(channels, days_back=args.days_back, charge_cap_usd=per_source_cap)

    if args.fetch_exa:
        fetch_news(days_back=args.days_back, results_per_asset=int(os.getenv("EXA_RESULTS_PER_ASSET", "3")))

    if args.refresh_prices:
        prices = fetch_prices(period=os.getenv("PRICE_HISTORY_PERIOD", "2y"))
    else:
        import pandas as pd
        prices = pd.read_csv(price_file, parse_dates=["date"])

    posts = load_social_posts(days_back=args.days_back)
    news = load_news(days_back=args.days_back)
    score_and_forecast(posts, news, prices)


if __name__ == "__main__":
    main()
