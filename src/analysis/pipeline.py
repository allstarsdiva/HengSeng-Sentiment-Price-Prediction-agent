"""Load collected sources, score sentiment, align daily prices and forecast n+1."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import html
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from src.analysis.sentiment import analyze_text, engagement_weight
from src.utils.assets import ALL_ASSETS, ASSET_BY_TICKER
from src.utils.social_schema import normalize_social_post

RAW_SOCIAL = Path("data/raw/social")
RAW_NEWS = Path("data/raw/news/exa_news.json")
PRICE_FILE = Path("data/processed/prices.csv")
HK_TZ = ZoneInfo("Asia/Hong_Kong")
KR_TZ = ZoneInfo("Asia/Seoul")


def _repair_mojibake(value):
    text = str(value or "")
    if not any(marker in text for marker in ("Ã", "æ", "ç", "è", "å", "ä", "é")):
        return text
    try:
        repaired = text.encode("cp1252").decode("utf-8")
        return repaired if repaired else text
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def _source_timestamp(item, exchange, source):
    value = item.get("timestamp_utc") or item.get("writtenAt") or item.get("date") or item.get("created_at") or item.get("published_at")
    if not value:
        return None
    try:
        parsed = pd.Timestamp(value).to_pydatetime()
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=KR_TZ if source.lower().startswith("naver") else (HK_TZ if exchange == "HKEX" else timezone.utc))
    return parsed.astimezone(timezone.utc)


def _asset_for_item(item, thread_assets=None):
    ticker = str(item.get("ticker") or item.get("symbol") or "")
    if ticker in ASSET_BY_TICKER:
        return ASSET_BY_TICKER[ticker]
    code = str(item.get("stockCode") or item.get("code") or "").strip().zfill(6)
    by_code = next((asset for asset in ALL_ASSETS if asset["code"] == code), None)
    if by_code:
        return by_code
    thread_id = str(item.get("thread_id") or "")
    if thread_assets and thread_id in thread_assets:
        return ASSET_BY_TICKER.get(thread_assets[thread_id])
    content = " ".join(str(item.get(key) or "") for key in ("title", "text", "content", "own_text"))
    lower = content.casefold()
    for asset in ALL_ASSETS:
        if any(keyword.casefold() in lower for keyword in asset["keywords"]):
            return asset
    return None


def load_social_posts(days_back=10):
    cutoff = datetime.now(timezone.utc) - timedelta(days=days_back)
    records = []
    thread_assets = {}
    query_files = [RAW_SOCIAL / "apify_lihkg_search_sample.json", RAW_SOCIAL / "apify_lihkg_search.json"]
    for query_file in query_files:
        if not query_file.exists():
            continue
        try:
            for row in json.loads(query_file.read_text(encoding="utf-8")):
                query = str(row.get("source_query") or "").casefold()
                asset = next((asset for asset in ALL_ASSETS if any(term.casefold() in query for term in asset["keywords"])), None)
                if asset and row.get("thread_id"):
                    thread_assets[str(row["thread_id"])] = asset["ticker"]
        except (OSError, json.JSONDecodeError):
            pass
    for path in sorted(RAW_SOCIAL.glob("*.json")):
        try:
            items = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            print(f"Skipping unreadable social file: {path}")
            continue
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict) or item.get("type") == "notice":
                continue
            asset = _asset_for_item(item, thread_assets)
            if not asset:
                continue
            exchange = "HKEX" if asset["ticker"].endswith(".HK") else "KRX"
            if item.get("source"):
                source = item["source"]
            elif item.get("source_name"):
                source = "Telegram"
            elif "naver" in path.name.lower():
                source = "Naver Finance"
            elif "lihkg" in path.name.lower():
                source = "LIHKG"
            else:
                source = path.stem
            timestamp = _source_timestamp(item, exchange, source)
            if timestamp is None or timestamp < cutoff:
                continue
            text = item.get("text") or item.get("content") or item.get("own_text") or item.get("title") or ""
            title = item.get("title") or ""
            if source.lower().startswith("lihkg"):
                text, title = _repair_mojibake(text), _repair_mojibake(title)
            content = f"{title} {text}".strip()
            if not content:
                continue
            post_id = item.get("post_id") or item.get("postId") or item.get("id") or item.get("reply_id") or item.get("thread_id")
            if not post_id:
                post_id = hashlib.sha1(f"{asset['ticker']}|{source}|{timestamp}|{content}".encode("utf-8")).hexdigest()[:16]
            record = normalize_social_post(
                ticker=asset["ticker"], asset_name=asset["name"], exchange=exchange,
                source=source, post_id=post_id, author=item.get("author") or item.get("sender"),
                author_followers=item.get("author_followers") or item.get("authorFollowers"),
                timestamp_utc=timestamp, title=title, text=text,
                likes=item.get("likes") or item.get("like_count"), dislikes=item.get("dislikes") or item.get("dislike_count"),
                views=item.get("views") or item.get("view_count"),
                url=item.get("url") or item.get("source_url"),
                is_holder_verified=item.get("is_holder_verified") or item.get("isHolderVerified"),
            )
            record.update(analyze_text(content))
            record["engagement_weight"] = engagement_weight(record)
            records.append(record)

    unique = {}
    for post in records:
        key = (post["ticker"], post["source"], post["post_id"])
        unique[key] = post
    posts = list(unique.values())
    output = Path("data/processed/social_posts.csv")
    output.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(posts).to_csv(output, index=False)
    print(f"Social: {len(posts)} unique posts in the last {days_back} days")
    return posts


def load_news(days_back=10):
    if not RAW_NEWS.exists():
        return []
    try:
        items = json.loads(RAW_NEWS.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    cutoff = datetime.now(timezone.utc) - timedelta(days=days_back)
    records = []
    for item in items:
        if not isinstance(item, dict) or item.get("ticker") not in ASSET_BY_TICKER:
            continue
        timestamp = _source_timestamp(item, item.get("exchange", ""), "Exa")
        if timestamp and timestamp < cutoff:
            continue
        record = dict(item)
        record["timestamp_utc"] = timestamp.isoformat() if timestamp else None
        record.update(analyze_text(f"{item.get('title', '')} {item.get('text', '')}"))
        records.append(record)
    Path("data/processed").mkdir(parents=True, exist_ok=True)
    Path("data/processed/news_scored.json").write_text(json.dumps(records, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"News: {len(records)} recent Exa results")
    return records


def _daily_social(posts):
    rows = []
    for post in posts:
        stamp = pd.Timestamp(post["timestamp_utc"])
        tz = HK_TZ if post["exchange"] == "HKEX" else KR_TZ
        rows.append({
            "ticker": post["ticker"], "date": stamp.tz_convert(tz).date(),
            "sentiment_score": post["sentiment_score"],
            "engagement_weight": post["engagement_weight"],
            "likes": post.get("likes") or 0, "views": post.get("views") or 0,
            "source": post["source"],
        })
    columns = ["ticker", "date", "sentiment_score", "engagement_weight", "likes", "views", "source"]
    if not rows:
        return pd.DataFrame(columns=columns + ["social_mentions", "sentiment_weighted", "source_count", "social_engagement"])
    frame = pd.DataFrame(rows)
    def aggregate(group):
        weight = group["engagement_weight"].clip(lower=1)
        return pd.Series({
            "social_mentions": len(group),
            "sentiment_score": group["sentiment_score"].mean(),
            "sentiment_weighted": np.average(group["sentiment_score"], weights=weight),
            "source_count": group["source"].nunique(),
            "social_engagement": group["likes"].sum() + group["views"].sum(),
        })
    return frame.groupby(["ticker", "date"], as_index=False).apply(aggregate, include_groups=False).reset_index(drop=True)


def _daily_news(news):
    rows = []
    for item in news:
        if not item.get("timestamp_utc"):
            continue
        stamp = pd.Timestamp(item["timestamp_utc"])
        tz = HK_TZ if item.get("exchange") == "HKEX" else KR_TZ
        rows.append({"ticker": item["ticker"], "date": stamp.tz_convert(tz).date(), "news_score": item["sentiment_score"]})
    if not rows:
        return pd.DataFrame(columns=["ticker", "date", "news_score", "news_count"])
    return pd.DataFrame(rows).groupby(["ticker", "date"], as_index=False).agg(
        news_score=("news_score", "mean"), news_count=("news_score", "size")
    )


def score_and_forecast(posts, news, prices):
    if prices.empty:
        raise ValueError("Price history is empty; fetch prices before forecasting")
    prices = prices.copy()
    prices["date"] = pd.to_datetime(prices["date"]).dt.date
    social = _daily_social(posts)
    news_daily = _daily_news(news)
    scored_frames = []
    market_feature_columns = ["return_1d", "return_5d", "volatility_20d", "ma20_gap"]
    sentiment_feature_columns = ["sentiment_score", "sentiment_weighted", "social_mentions", "news_score", "news_count"]
    feature_columns = market_feature_columns + sentiment_feature_columns
    for ticker, bars in prices.groupby("ticker"):
        bars = bars.sort_values("date").copy()
        bars["return_1d"] = bars["close"].pct_change()
        bars["return_5d"] = bars["close"].pct_change(5)
        bars["volatility_20d"] = bars["return_1d"].rolling(20, min_periods=5).std()
        bars["ma20_gap"] = bars["close"] / bars["close"].rolling(20, min_periods=5).mean() - 1
        bars["target_return"] = bars["close"].shift(-1) / bars["close"] - 1
        bars["support_20d"] = bars["low"].rolling(20, min_periods=1).min()
        bars["resistance_20d"] = bars["high"].rolling(20, min_periods=1).max()
        bars = bars.merge(social[social.ticker == ticker], on=["ticker", "date"], how="left")
        bars = bars.merge(news_daily[news_daily.ticker == ticker], on=["ticker", "date"], how="left")
        for col in ["sentiment_score", "sentiment_weighted", "social_mentions", "news_score", "news_count"]:
            bars[col] = bars[col].fillna(0)
        bars["exchange"] = bars.get("exchange", pd.Series(["HKEX" if ticker.endswith(".HK") else "KRX"] * len(bars)))
        scored_frames.append(bars)
    data = pd.concat(scored_frames, ignore_index=True)
    data[feature_columns] = data[feature_columns].replace([np.inf, -np.inf], np.nan).fillna(0)
    train_data = data.dropna(subset=["target_return"]).copy()
    unique_dates = sorted(train_data["date"].unique())
    split_at = max(1, int(len(unique_dates) * 0.8))
    cutoff_date = unique_dates[split_at] if split_at < len(unique_dates) else unique_dates[-1]
    train = train_data[train_data["date"] < cutoff_date]
    validation = train_data[train_data["date"] >= cutoff_date]
    model = make_pipeline(StandardScaler(), Ridge(alpha=10.0))
    metrics = {"validation_rows": int(len(validation)), "train_rows": int(len(train)), "split_date": str(cutoff_date)}
    can_fit = len(train) >= 50 and len(validation) >= 10
    model_selected = False
    if can_fit:
        model.fit(train[feature_columns], train["target_return"])
        predictions = model.predict(validation[feature_columns])
        actual = validation["target_return"].to_numpy()
        model_mae = float(mean_absolute_error(actual, predictions))
        baseline_mae = float(mean_absolute_error(actual, np.zeros_like(actual)))
        price_model = make_pipeline(StandardScaler(), Ridge(alpha=10.0))
        price_model.fit(train[market_feature_columns], train["target_return"])
        price_predictions = price_model.predict(validation[market_feature_columns])
        price_only_mae = float(mean_absolute_error(actual, price_predictions))
        validation_social_rows = int((validation["social_mentions"] > 0).sum())
        validation_news_rows = int((validation["news_count"] > 0).sum())
        validation_sentiment_rows = int(
            ((validation["social_mentions"] > 0) | (validation["news_count"] > 0)).sum()
        )
        model_selected = (
            model_mae < baseline_mae
            and model_mae < price_only_mae
            and validation_sentiment_rows >= 30
        )
        metrics.update({
            "model_mae_return": model_mae,
            "model_rmse_return": float(np.sqrt(mean_squared_error(actual, predictions))),
            "price_only_mae_return": price_only_mae,
            "sentiment_mae_lift_vs_price_only": price_only_mae - model_mae,
            "baseline_mae_return": baseline_mae,
            "directional_accuracy": float(np.mean(np.sign(actual) == np.sign(predictions))),
            "price_only_directional_accuracy": float(np.mean(np.sign(actual) == np.sign(price_predictions))),
            "validation_social_rows": validation_social_rows,
            "validation_news_rows": validation_news_rows,
            "validation_sentiment_rows": validation_sentiment_rows,
            "selected_model": "Ridge" if model_selected else "Persistence baseline",
        })
        if not model_selected:
            reasons = []
            if model_mae >= baseline_mae:
                reasons.append("it did not beat persistence")
            if model_mae >= price_only_mae:
                reasons.append("sentiment features did not improve on price-only Ridge")
            if validation_sentiment_rows < 30:
                reasons.append("the holdout has fewer than 30 rows with sentiment observations")
            metrics["selection_reason"] = "Ridge was not selected because " + "; ".join(reasons) + "."
    else:
        metrics["status"] = "Insufficient chronological price rows for a stable 80/20 model evaluation; forecast uses persistence baseline."
        metrics["validation_social_rows"] = int((validation["social_mentions"] > 0).sum())
        metrics["validation_news_rows"] = int((validation["news_count"] > 0).sum())
        metrics["validation_sentiment_rows"] = int(
            ((validation["social_mentions"] > 0) | (validation["news_count"] > 0)).sum()
        )
        metrics["selected_model"] = "Persistence baseline"

    if can_fit:
        model.fit(train_data[feature_columns], train_data["target_return"])
    social_overall = {}
    for ticker, group in pd.DataFrame(posts).groupby("ticker") if posts else []:
        weights = group["engagement_weight"].astype(float).clip(lower=1)
        social_overall[ticker] = {
            "social_mentions": len(group),
            "sentiment_score": float(np.average(group["sentiment_score"], weights=weights)),
            "source_count": group["source"].nunique(),
            "sources": ", ".join(sorted(group["source"].unique())),
        }
    news_by_ticker = defaultdict(list)
    for item in news:
        news_by_ticker[item["ticker"]].append(float(item.get("sentiment_score", 0.0)))
    news_overall = {
        ticker: {
            "news_mentions": len(scores),
            "news_sentiment_score": float(np.mean(scores)),
        }
        for ticker, scores in news_by_ticker.items()
    }
    forecasts = []
    for ticker, bars in data.groupby("ticker"):
        bars = bars.sort_values("date")
        latest = bars.iloc[-1]
        features = latest[feature_columns].to_frame().T
        expected_return = float(model.predict(features)[0]) if model_selected else 0.0
        asset = ASSET_BY_TICKER[ticker]
        social_summary = social_overall.get(ticker, {
            "social_mentions": 0, "sentiment_score": None, "source_count": 0, "sources": "",
        })
        news_summary = news_overall.get(ticker, {"news_mentions": 0, "news_sentiment_score": None})
        social_score = social_summary["sentiment_score"]
        news_score = news_summary["news_sentiment_score"]
        available_scores = [score for score in (social_score, news_score) if score is not None]
        score = float(np.mean(available_scores)) if available_scores else 0.0
        direction = "Positive" if score >= 0.15 else ("Negative" if score <= -0.15 else "Neutral")
        position = {"Positive": "Long", "Negative": "Short", "Neutral": "Neutral"}[direction]
        forecasts.append({
            "exchange": "HKEX" if ticker.endswith(".HK") else "KRX",
            "ticker": ticker,
            "asset_name": asset["name"],
            "as_of": str(latest["date"]),
            "current_price": round(float(latest["close"]), 4),
            "predicted_next_price": round(float(latest["close"] * (1 + expected_return)), 4),
            "predicted_return_pct": round(expected_return * 100, 3),
            "sentiment_score": round(score, 4),
            "social_sentiment_score": round(float(social_score), 4) if social_score is not None else None,
            "news_sentiment_score": round(float(news_score), 4) if news_score is not None else None,
            "direction": direction,
            "position": position,
            "social_mentions": social_summary["social_mentions"],
            "social_sources": social_summary["sources"],
            "social_source_count": social_summary["source_count"],
            "news_mentions": news_summary["news_mentions"],
            "support_20d": round(float(latest["support_20d"]), 4),
            "resistance_20d": round(float(latest["resistance_20d"]), 4),
            "model_status": "Ridge walk-forward" if model_selected else "Persistence baseline",
        })
    forecasts.sort(key=lambda row: (-row["social_mentions"], -abs(row["sentiment_score"]), row["ticker"]))
    daily_file = Path("data/processed/daily_features.csv")
    daily_file.parent.mkdir(parents=True, exist_ok=True)
    data.to_csv(daily_file, index=False)
    output = Path("reports")
    output.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(forecasts).to_csv(output / "forecast.csv", index=False)
    (output / "validation.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    source_coverage = {}
    for exchange in ("HKEX", "KRX"):
        exchange_assets = [
            asset for asset in ALL_ASSETS
            if ("HKEX" if asset["ticker"].endswith(".HK") else "KRX") == exchange
        ]
        asset_source_counts = {
            asset["ticker"]: social_overall.get(asset["ticker"], {}).get("source_count", 0)
            for asset in exchange_assets
        }
        assets_with_social_and_news = sum(
            ticker in social_overall and ticker in news_overall
            for ticker in (asset["ticker"] for asset in exchange_assets)
        )
        source_coverage[exchange] = {
            "sources": sorted({post["source"] for post in posts if post["exchange"] == exchange}),
            "assets_with_multiple_sources": sum(count >= 2 for count in asset_source_counts.values()),
            "assets_with_social_and_news": assets_with_social_and_news,
            "asset_count": len(exchange_assets),
        }
    render_report(forecasts, metrics, len(posts), len(news), output / "index.html", source_coverage)
    print(f"Forecast: {len(forecasts)} assets written to {output / 'forecast.csv'}")
    print("Validation:", json.dumps(metrics, sort_keys=True))
    return pd.DataFrame(forecasts), metrics


def render_report(forecasts, metrics, post_count, news_count, path, source_coverage=None):
    columns = [
        "exchange", "ticker", "asset_name", "current_price", "predicted_next_price",
        "predicted_return_pct", "direction", "sentiment_score", "social_sentiment_score",
        "news_sentiment_score", "position", "social_mentions", "social_sources",
        "news_mentions", "support_20d", "resistance_20d",
    ]
    column_labels = {
        "exchange": "Market", "ticker": "Ticker", "asset_name": "Asset",
        "current_price": "Current price", "predicted_next_price": "Next-bar estimate",
        "predicted_return_pct": "Estimated return (%)", "direction": "Direction",
        "sentiment_score": "Combined sentiment", "social_sentiment_score": "Social sentiment",
        "news_sentiment_score": "Exa news sentiment", "position": "Position signal",
        "social_mentions": "Social posts", "social_sources": "Social platforms",
        "news_mentions": "News results", "support_20d": "20-day support",
        "resistance_20d": "20-day resistance",
    }
    table = pd.DataFrame(forecasts, columns=columns).rename(columns=column_labels).to_html(
        index=False, classes="report-table", border=0,
        float_format=lambda value: f"{value:.3f}",
    )
    metric_labels = {
        "split_date": "Walk-forward split date",
        "train_rows": "Training rows",
        "validation_rows": "Validation rows",
        "baseline_mae_return": "Persistence MAE",
        "price_only_mae_return": "Price-only Ridge MAE",
        "model_mae_return": "Price plus sentiment MAE",
        "sentiment_mae_lift_vs_price_only": "Sentiment MAE lift versus price-only",
        "directional_accuracy": "Sentiment model directional accuracy",
        "price_only_directional_accuracy": "Price-only directional accuracy",
        "validation_social_rows": "Holdout rows with social data",
        "validation_news_rows": "Holdout rows with news data",
        "validation_sentiment_rows": "Holdout rows with any sentiment data",
        "selected_model": "Forecast model selected",
        "selection_reason": "Selection reason",
    }
    percentage_metrics = {
        "baseline_mae_return", "price_only_mae_return", "model_mae_return",
        "sentiment_mae_lift_vs_price_only", "directional_accuracy",
        "price_only_directional_accuracy",
    }
    metric_order = list(metric_labels)
    metric_rows = []
    for key in metric_order:
        if key not in metrics:
            continue
        value = metrics[key]
        if key in percentage_metrics:
            value = f"{float(value):.2%}"
        metric_rows.append(
            f"<div class='validation-row'><span>{html.escape(metric_labels[key])}</span>"
            f"<strong>{html.escape(str(value))}</strong></div>"
        )
    metrics_html = "".join(metric_rows)
    coverage = source_coverage or {}
    coverage_lines = []
    cross_type_count = sum(details.get("assets_with_social_and_news", 0) for details in coverage.values())
    asset_count_total = sum(details.get("asset_count", 0) for details in coverage.values())
    for exchange in ("HKEX", "KRX"):
        details = coverage.get(exchange, {})
        names = details.get("sources", [])
        multiple_assets = details.get("assets_with_multiple_sources", 0)
        asset_count = details.get("asset_count", 0)
        coverage_lines.append(
            f"<div class='coverage-item'><strong>{exchange}: "
            f"{html.escape(', '.join(names) or 'no social data')}</strong>"
            f"<span>{multiple_assets} of {asset_count} assets have posts from at least two social platforms</span></div>"
        )
    coverage_html = "".join(coverage_lines)
    style = """
    :root { color-scheme: light; --page:#f5f6f2; --panel:#fff; --ink:#17231f; --muted:#64716b; --line:#dfe4de; --accent:#d9ff68; }
    * { box-sizing:border-box; }
    body { margin:0; background:var(--page); color:var(--ink); font:15px Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; }
    h1,h2,p,span,strong,th,td { color:var(--ink); }
    .lede,.stat-label,.coverage-item span,.validation-row span { color:var(--muted); }
    main { max-width:1320px; margin:0 auto; padding:36px 48px 64px; }
    .scope-pill { display:inline-block; padding:8px 12px; border:1px solid var(--line); border-radius:999px; background:var(--panel); color:#41514a; font-size:13px; }
    h1 { margin:16px 0 12px; max-width:820px; font-size:44px; line-height:1.08; letter-spacing:-.025em; }
    h2 { margin:36px 0 8px; font-size:24px; letter-spacing:-.02em; }
    .lede { max-width:720px; margin:0 0 20px; color:var(--muted); font-size:17px; line-height:1.55; }
    .hero-row { display:flex; align-items:flex-start; justify-content:space-between; gap:24px; }
    .download { flex:0 0 auto; margin-top:28px; padding:12px 16px; border:1px solid #c4e852; border-radius:8px; background:var(--accent); color:var(--ink); font-weight:650; text-decoration:none; box-shadow:0 0 18px rgba(190,232,72,.22); }
    .stats { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:16px; margin:28px 0 32px; }
    .stat, .coverage, .validation { border:1px solid var(--line); border-radius:12px; background:var(--panel); }
    .stat { min-height:104px; padding:20px; }
    .stat-label { margin-bottom:12px; color:var(--muted); font-size:14px; }
    .stat-value { font-size:28px; font-weight:650; line-height:1; }
    .coverage { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:0 24px; padding:8px 20px; }
    .coverage-item { padding:12px 4px; border-bottom:1px solid var(--line); }
    .coverage-item strong { display:block; margin-bottom:4px; }
    .coverage-item span { color:var(--muted); }
    .table-wrap { overflow-x:auto; margin-top:12px; border:1px solid var(--line); border-radius:10px; background:var(--panel); }
    .report-table { width:100%; border-collapse:collapse; white-space:nowrap; }
    .report-table th,.report-table td { padding:12px 14px; border-bottom:1px solid var(--line); text-align:left; }
    .report-table th { background:#edf0e9; color:#39463f; font-weight:600; }
    .validation { padding:8px 20px; }
    .validation-row { display:flex; justify-content:space-between; gap:16px; padding:12px 4px; border-bottom:1px solid var(--line); }
    .validation-row:last-child { border-bottom:0; }
    .validation-row span { color:var(--muted); }
    @media (max-width:760px) { main { padding:24px 16px 40px; } h1 { font-size:36px; } .hero-row { display:block; } .download { display:inline-block; margin:0 0 16px; } .stats { grid-template-columns:repeat(2,minmax(0,1fr)); } .coverage { grid-template-columns:1fr; } }
    """
    sentiment_coverage = (
        f"Social posts and Exa news: {cross_type_count} of {asset_count_total} assets have both."
    )
    document = f"""<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><title>Exchange sentiment monitor</title><style>{style}</style></head><body><main>
<div class='scope-pill'>Hong Kong and Korea | 10 tracked assets</div>
<div class='hero-row'><div><h1>Exchange sentiment monitor</h1><p class='lede'>Scores public investor posts and recent Exa news, aligns them with daily prices, and reports a next-trading-bar estimate for each tracked stock.</p></div><a class='download' href='forecast.csv' download>Download forecast CSV</a></div>
<section class='stats'><div class='stat'><div class='stat-label'>Social posts</div><div class='stat-value'>{post_count:,}</div></div><div class='stat'><div class='stat-label'>Exa news results</div><div class='stat-value'>{news_count:,}</div></div><div class='stat'><div class='stat-label'>Tracked assets</div><div class='stat-value'>{len(forecasts)}</div></div><div class='stat'><div class='stat-label'>Social plus news</div><div class='stat-value'>{cross_type_count}/{asset_count_total}</div></div></section>
<h2>Source coverage</h2><p class='lede'>{sentiment_coverage} Social platform coverage is shown separately.</p><section class='coverage'>{coverage_html}</section>
<h2>Next-bar estimates</h2><p class='lede'>Ordered by social mentions, then sentiment strength. The combined sentiment equally weights available social and news scores; separate scores are included.</p><div class='table-wrap'>{table}</div>
<h2>Model validation</h2><p class='lede'>The sentiment score uses English, Traditional Chinese, and Korean keyword matching. The forecast uses the model selected by chronological validation.</p><section class='validation'>{metrics_html}</section>
</main></body></html>"""
    path.write_text(document, encoding="utf-8")
