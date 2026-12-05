"""Streamlit dashboard for the cached HKEX and KRX sentiment report."""

import json
import os
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv

FORECAST_FILE = Path("reports/forecast.csv")
VALIDATION_FILE = Path("reports/validation.json")
SOCIAL_FILE = Path("data/processed/social_posts.csv")
NEWS_FILE = Path("data/raw/news/exa_news.json")
PRICE_FILE = Path("data/processed/prices.csv")

# Read local credentials for status only. The dashboard never makes paid calls.
load_dotenv()


def cache_updated(path):
    if not path.exists():
        return "No cached data"
    return pd.Timestamp(path.stat().st_mtime, unit="s", tz="UTC").strftime("Updated %Y-%m-%d %H:%M UTC")


def source_count(path, source=None):
    if not path.exists():
        return 0
    if path.suffix == ".csv":
        frame = pd.read_csv(path, usecols=["source"] if source else None)
        if source:
            return int(frame["source"].eq(source).sum())
        return len(frame)
    with path.open(encoding="utf-8") as file:
        rows = json.load(file)
    return len(rows) if isinstance(rows, list) else 0

st.set_page_config(page_title="Exchange sentiment monitor", layout="wide")
st.markdown(
    """
    <style>
    :root {
      --page: #f5f6f2;
      --panel: #ffffff;
      --ink: #17231f;
      --muted: #64716b;
      --line: #dfe4de;
      --accent: #d9ff68;
      --positive: #548a60;
      --neutral: #9b7a2e;
      --negative: #ad5e59;
    }
    html, body, [class*="css"] {
      font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      color: var(--ink) !important;
    }
    [data-testid="stAppViewContainer"] { background: var(--page); }
    [data-testid="stHeader"] { background: transparent; }
    [data-testid="stAppViewContainer"] *, [data-testid="stSidebar"] * {
      color: var(--ink);
    }
    .block-container { max-width: 1320px; padding: 36px 48px 64px; }
    h1, h2, h3 { color: var(--ink) !important; letter-spacing: -0.025em; }
    h1 { font-size: 44px !important; line-height: 1.08 !important; margin: 16px 0 12px !important; }
    h2 { font-size: 25px !important; margin: 36px 0 8px !important; }
    h3 { font-size: 18px !important; }
    p, label, [data-testid="stCaptionContainer"] { color: var(--muted) !important; }
    input, textarea, [role="listbox"], [data-baseweb="select"] { color: var(--ink) !important; }
    [data-testid="stAlert"] p { color: var(--ink) !important; }
    .scope-pill {
      display: inline-block; padding: 8px 12px; border: 1px solid var(--line);
      border-radius: 999px; background: var(--panel); color: #41514a;
      font-size: 13px; font-weight: 550;
    }
    .lede { max-width: 720px; font-size: 17px; line-height: 1.55; margin: 0 0 20px; }
    .metric-card {
      background: var(--panel); border: 1px solid var(--line); border-radius: 12px;
      padding: 20px 20px 18px; min-height: 104px;
    }
    .metric-label { color: var(--muted); font-size: 14px; margin-bottom: 12px; }
    .metric-value { color: var(--ink); font-size: 28px; font-weight: 650; line-height: 1; }
    .coverage-panel, .validation-panel {
      background: var(--panel); border: 1px solid var(--line); border-radius: 12px;
      padding: 20px 24px; margin-top: 12px;
    }
    .coverage-row { display: flex; justify-content: space-between; gap: 16px; padding: 10px 0; border-bottom: 1px solid var(--line); }
    .coverage-row:last-child { border-bottom: 0; }
    .coverage-title { color: var(--ink); font-weight: 600; }
    .coverage-detail { color: var(--muted); text-align: right; }
    div[data-testid="stDataFrame"] { border: 1px solid var(--line); border-radius: 10px; overflow: hidden; }
    button[kind="primary"] {
      background: var(--accent); color: var(--ink); border: 1px solid #c4e852;
      border-radius: 8px; font-weight: 650; padding: 9px 16px;
      box-shadow: 0 0 18px rgba(190, 232, 72, 0.22);
      transition: none !important; animation: none !important;
    }
    button[kind="primary"]:hover { background: #d1f65c; box-shadow: 0 0 22px rgba(190, 232, 72, 0.3); }
    button, a, div { animation: none !important; }
    [data-testid="stSelectbox"] { max-width: 260px; }
    </style>
    """,
    unsafe_allow_html=True,
)

if not FORECAST_FILE.exists():
    st.title("Exchange sentiment monitor")
    st.info("Activate the project virtual environment, then run `python run_pipeline.py --offline` to build a report from cached data.")
    st.stop()

forecast = pd.read_csv(FORECAST_FILE)
if VALIDATION_FILE.exists():
    metrics = json.loads(VALIDATION_FILE.read_text(encoding="utf-8"))
else:
    metrics = {}

with st.sidebar:
    st.subheader("API connections")
    st.caption("Credentials are checked locally. This dashboard does not call APIs or refresh data.")
    apify_ready = bool(os.getenv("APIFY_API_TOKEN"))
    exa_ready = bool(os.getenv("EXA_API_KEY"))
    social_cache_present = SOCIAL_FILE.exists()
    news_cache_present = NEWS_FILE.exists()
    social_rows = source_count(SOCIAL_FILE) if social_cache_present else int(forecast["social_mentions"].sum())
    naver_rows = source_count(SOCIAL_FILE, "Naver Finance") if social_cache_present else None
    lihkg_rows = source_count(SOCIAL_FILE, "LIHKG") if social_cache_present else None
    telegram_rows = source_count(SOCIAL_FILE, "Telegram") if social_cache_present else None
    exa_rows = source_count(NEWS_FILE) if news_cache_present else int(forecast["news_mentions"].sum())
    price_rows = source_count(PRICE_FILE)
    st.markdown(f"**Apify** | {'Configured' if apify_ready else 'Key missing'}")
    if social_cache_present:
        st.caption(f"Social cache: {social_rows:,} total | Naver {naver_rows:,}, LIHKG {lihkg_rows:,}, Telegram {telegram_rows:,}")
        st.caption(cache_updated(SOCIAL_FILE))
    else:
        st.caption(f"Social records represented in report: {social_rows:,} (source cache not bundled)")
    st.markdown(f"**Exa** | {'Configured' if exa_ready else 'Key missing'}")
    st.caption(f"{'Cached' if news_cache_present else 'In report'} news results: {exa_rows:,}")
    st.caption(cache_updated(NEWS_FILE if news_cache_present else FORECAST_FILE))
    st.markdown("**Yahoo Finance** | Public price history")
    if PRICE_FILE.exists():
        st.caption(f"Cached price bars: {price_rows:,}")
        st.caption(cache_updated(PRICE_FILE))
    else:
        st.caption("Price history cache not bundled; forecast includes the latest cached prices.")
        st.caption(cache_updated(FORECAST_FILE))

st.markdown('<div class="scope-pill">Hong Kong and Korea | 10 tracked assets</div>', unsafe_allow_html=True)
header, action = st.columns([0.78, 0.22], vertical_alignment="center")
with header:
    st.title("Exchange sentiment monitor")
    st.markdown(
        '<p class="lede">Scores public investor posts and recent Exa news, aligns them with daily prices, '
        'and reports a next-trading-bar estimate for each tracked stock.</p>',
        unsafe_allow_html=True,
    )
with action:
    st.download_button(
        "Download forecast CSV",
        data=FORECAST_FILE.read_bytes(),
        file_name="forecast.csv",
        mime="text/csv",
        type="primary",
        width="stretch",
    )

exchange_options = ["All exchanges"] + sorted(forecast["exchange"].dropna().unique().tolist())
selected_exchange = st.selectbox("Market", exchange_options)
visible = forecast if selected_exchange == "All exchanges" else forecast[forecast["exchange"] == selected_exchange]

social_posts = int(visible["social_mentions"].sum())
cross_source_assets = int(((visible["social_mentions"] > 0) & (visible["news_mentions"] > 0)).sum())
multiple_social_assets = int((visible["social_source_count"] >= 2).sum())
news_items = int(visible["news_mentions"].sum())

metric_columns = st.columns(4, gap="medium")
metrics_to_show = [
    ("Social posts", f"{social_posts:,}"),
    ("Exa news results", f"{news_items:,}"),
    ("Tracked assets", str(len(visible))),
    ("Social + news", f"{cross_source_assets}/{len(visible)}"),
]
for column, (label, value) in zip(metric_columns, metrics_to_show):
    with column:
        st.markdown(
            f'<div class="metric-card"><div class="metric-label">{label}</div>'
            f'<div class="metric-value">{value}</div></div>',
            unsafe_allow_html=True,
        )

st.subheader("Source coverage")
st.markdown(
    f'<div class="coverage-panel">'
    f'<div class="coverage-row"><span class="coverage-title">Social platforms</span>'
    f'<span class="coverage-detail">{multiple_social_assets} of {len(visible)} assets have two or more</span></div>'
    f'<div class="coverage-row"><span class="coverage-title">Social and Exa news</span>'
    f'<span class="coverage-detail">{cross_source_assets} of {len(visible)} assets have both</span></div>'
    f'</div>',
    unsafe_allow_html=True,
)

st.subheader("Sentiment by asset")
chart_data = visible.sort_values("sentiment_score", ascending=True)
chart = px.bar(
    chart_data,
    x="sentiment_score",
    y="ticker",
    orientation="h",
    color="direction",
    hover_data=[
        "social_sentiment_score", "news_sentiment_score", "social_mentions",
        "news_mentions", "predicted_return_pct", "social_sources",
    ],
    color_discrete_map={"Positive": "#548a60", "Neutral": "#9b7a2e", "Negative": "#ad5e59"},
)
chart.update_layout(
    height=max(320, 48 * len(visible)),
    margin=dict(l=8, r=16, t=16, b=8),
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="#ffffff",
    font=dict(family="Inter, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif", color="#17231f"),
    legend_title_text="Sentiment",
    xaxis_title="Combined sentiment score",
    yaxis_title=None,
    xaxis=dict(range=[-1, 1], gridcolor="#e6e9e4", zerolinecolor="#9ba69f"),
    yaxis=dict(gridcolor="rgba(0,0,0,0)"),
)
st.plotly_chart(chart, width="stretch", config={"displayModeBar": False})

st.subheader("Next-bar estimates")
st.caption("Rows are ordered by social mentions, then sentiment strength. Prices use the selected validation model.")
display_columns = [
    "ticker", "asset_name", "current_price", "predicted_next_price", "predicted_return_pct",
    "sentiment_score", "social_sentiment_score", "news_sentiment_score", "direction", "position",
    "social_mentions", "news_mentions", "social_sources", "support_20d", "resistance_20d",
]
display = visible[display_columns].rename(columns={
    "ticker": "Ticker",
    "asset_name": "Asset",
    "current_price": "Current price",
    "predicted_next_price": "Next-bar estimate",
    "predicted_return_pct": "Estimated return (%)",
    "sentiment_score": "Combined sentiment",
    "social_sentiment_score": "Social score",
    "news_sentiment_score": "Exa news score",
    "direction": "Direction",
    "position": "Position signal",
    "social_mentions": "Social posts",
    "news_mentions": "News results",
    "social_sources": "Social platforms",
    "support_20d": "20-day support",
    "resistance_20d": "20-day resistance",
})

def row_sentiment_style(row):
    colors = {
        "Positive": ("#edf5eb", "#315c39"),
        "Neutral": ("#f7f3e5", "#80651e"),
        "Negative": ("#f8eeec", "#8f4641"),
    }
    background, emphasis = colors.get(row["Direction"], ("#f6f8f4", "#26372f"))
    styles = [f"background-color: {background}; color: #26372f"] * len(row)
    direction_index = row.index.get_loc("Direction")
    styles[direction_index] = f"background-color: {background}; color: {emphasis}; font-weight: 600"
    return styles


table_style = (
    display.style
    .set_table_styles([
        {"selector": "th", "props": [("background-color", "#e2ecde"), ("color", "#26372f"), ("font-weight", "600")]},
        {"selector": "td", "props": [("color", "#26372f"), ("border-color", "#e2e8e0")]},
    ])
    .apply(row_sentiment_style, axis=1)
)
st.dataframe(table_style, width="stretch", hide_index=True)

if metrics:
    st.subheader("Model validation")
    st.markdown(
        f'<div class="validation-panel">'
        f'<div class="coverage-row"><span class="coverage-title">Price + sentiment MAE</span>'
        f'<span class="coverage-detail">{metrics.get("model_mae_return", float("nan")):.4%}</span></div>'
        f'<div class="coverage-row"><span class="coverage-title">Price-only Ridge MAE</span>'
        f'<span class="coverage-detail">{metrics.get("price_only_mae_return", float("nan")):.4%}</span></div>'
        f'<div class="coverage-row"><span class="coverage-title">Persistence MAE</span>'
        f'<span class="coverage-detail">{metrics.get("baseline_mae_return", float("nan")):.4%}</span></div>'
        f'<div class="coverage-row"><span class="coverage-title">Holdout rows with social or news signals</span>'
        f'<span class="coverage-detail">{metrics.get("validation_sentiment_rows", 0)} of {metrics.get("validation_rows", 0)}</span></div>'
        f'</div>',
        unsafe_allow_html=True,
    )
    if metrics.get("selected_model") != "Ridge":
        st.warning(
            "The forecast uses the persistence baseline, so its next-bar estimate equals the current price. "
            "Current validation shows no predictive lift from sentiment."
        )
st.caption("Sentiment is a multilingual keyword baseline. Review the source scores and data coverage before interpreting the signal.")
