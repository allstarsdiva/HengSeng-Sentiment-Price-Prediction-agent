# Submission handoff

## What runs

The pipeline reads recent public social records and Exa news, scores each source separately, combines the available social and news sentiment averages, aligns them to daily prices, evaluates next-bar returns, and writes a static report and CSV forecast for 5 HKEX and 5 KRX assets.

## Current artifact snapshot

- 361 normalized social posts: 66 LIHKG, 291 Naver Finance, and 4 Telegram.
- 30 Exa news results and price history for all 10 assets.
- Forecasts for all 10 assets in `reports/forecast.csv`; report in `reports/index.html`.
- Social plus Exa news is available for all assets. Multiple social platforms are sparse: 1/5 KRX assets and 0/5 HKEX assets currently have two social platforms.

## Run without fetching new data

Use the existing cached files; `--offline` refuses to fetch if a cache is missing:

```powershell
.\venv\Scripts\python.exe run_pipeline.py --offline
.\venv\Scripts\python.exe -m streamlit run dashboard\app.py
```

The first command expects `data/raw/news/exa_news.json` and `data/processed/prices.csv` to exist. It refuses to fetch if either is missing. Outside offline mode, missing news or prices also require explicit `--fetch-exa` or `--refresh-prices` flags. Apify actors run only when a corresponding `--fetch-*` flag is provided, and the default Apify spend cap is `$0.00`.

## Evaluation and limitations

The chronological holdout has 980 rows, but only 17 rows have any social or news features. MAE is 2.6004% for persistence and 2.6151% for both price-only Ridge and price-plus-sentiment Ridge. Sentiment features show no measured lift, so the forecast uses persistence (next price equals the current price). Present this as an honest baseline, not evidence of predictive trading performance.

## Budget and credentials

Do not run Apify collection unless a budget is available and the cap is explicitly set. The last LIHKG-only residential-proxy run used a `$0.25` total charge ceiling; repeating it can incur charges. `.env` and `data/raw/` are ignored by Git. Never put live API keys in a repository or email; provide actor IDs and setup instructions separately from credentials.
