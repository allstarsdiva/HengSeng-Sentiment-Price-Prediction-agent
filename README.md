# Exchange Sentiment and Price Forecasting Agent

This project collects public investor discussions and recent news for five Hong Kong-listed and five Korea-listed assets, aligns signals with daily prices, and produces a next-bar price estimate and visual report.

## Quick start

1. Create an environment and install dependencies:

   ```powershell
   py -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. The repository includes the generated reports but excludes API credentials and post/news source text. For a local run, copy `.env.example` to `.env` and add credentials only if you intend to fetch data. The dashboard reads local credential presence but never calls a provider. Never commit `.env`, raw data, or processed post/news text; `.gitignore` excludes them.

3. Run the pipeline:

   ```powershell
   python run_pipeline.py --offline
   ```

   `--offline` requires cached `data/processed/prices.csv` and `data/raw/news/exa_news.json`; it refuses to fetch if either is missing. These caches are excluded from GitHub. Use it with local cache files for a no-spend run.

4. Open the report or dashboard:

   ```powershell
   start reports\index.html
   python -m streamlit run dashboard\app.py
   ```

The root `requirements.txt` contains the dependencies for the pipeline and dashboard. The deployed LIHKG actor has its own runtime requirements in `actors/lihkg/requirements.txt`.

## API integrations

- **Apify** powers Naver Finance, LIHKG, and public Telegram collection. Configure `APIFY_API_TOKEN` and the optional actor IDs in `.env`.
- **Exa** fetches recent news for the tracked assets. Configure `EXA_API_KEY` in `.env`.
- **Yahoo Finance** supplies historical daily prices through `yfinance`; it does not use an API key.

Apify actor IDs used by this project:

- Naver Finance: `hgservices/naver-stock-discussion-scraper`
- LIHKG: `PJDFRxJdpPknN9nYn`
- Telegram: `lofomachines/telegram-keyword-search-scraper`

The required credential variable names are `APIFY_API_TOKEN` and `EXA_API_KEY`; `.env.example` contains blank values and the actor IDs. Tokens are account credentials and are intentionally excluded from GitHub. If reviewers require live credentials, provide temporary, budget-limited values through an approved private channel and revoke them after review.

The dashboard displays credential presence and cached row counts without revealing credential values or making network requests. Fetches are run explicitly from the CLI. Apify is disabled by default with `APIFY_MAX_CHARGE_USD=0.00`; when budget is available, set an explicit cap before enabling an Apify fetch. The cap is shared across enabled Apify sources. Exa fetches are also explicit and may incur usage charges. With no remaining budget, use only:

```powershell
python run_pipeline.py --offline
```

## Data collection

The asset list is in `src/utils/assets.py`. The configured coverage is five HKEX stocks and five KRX stocks. Social records are normalized to `src/utils/social_schema.py` and timestamps are converted to UTC.

### Apify

The Naver adapter collects the five KRX stock boards for the last 10 days. This command makes a metered API call, so it requires an explicitly configured positive cap:

```powershell
python run_pipeline.py --fetch-apify
```

The adapter defaults to a maximum of 100 posts per stock. `APIFY_MAX_CHARGE_USD` is a total cap for the whole command: when multiple Apify sources are enabled, the budget is divided evenly between them. No individual run can exceed its allocated share. The Naver sample currently stored in `data/raw/social/apify_naver_sample.json` contains 100 records from the five Korean tickers.

The LIHKG adapter uses the account's API-based actor and searches the five Chinese company names. Its allocated share is divided between search and detail runs. `LIHKG_MAX_THREADS` and `LIHKG_MAX_REPLIES_PER_THREAD` bound the detail sample; the adapter computes a safe thread count from the allocated detail budget. If LIHKG returns HTTP 429, `LIHKG_PROXY_GROUP=RESIDENTIAL` selects the residential proxy fallback. Residential traffic is metered. Do not run a fetch unless you have budget explicitly available; the last successful LIHKG-only run used a `$0.25` total cap. Empty runs preserve prior rows and partial rows are merged.

```powershell
python run_pipeline.py --fetch-lihkg
```

Set `APIFY_LIHKG_ACTOR_ID` in `.env` if you deploy the actor under a different ID.

To collect Telegram posts, select public, relevant channel handles and put them in `TELEGRAM_CHANNELS_HK` and `TELEGRAM_CHANNELS_KR` as comma-separated values, then run:

```powershell
python run_pipeline.py --fetch-telegram
```

The adapter uses public-channel mode so it does not launch a separate Google search actor. It matches collected post text to the configured asset names and tickers. A separate keyword search run was attempted for Hong Kong names but returned no records because the actor's Google discovery requests received HTTP 403.

To run a deployed LIHKG actor, set `APIFY_LIHKG_ACTOR_ID` and use:

```powershell
python run_pipeline.py --fetch-lihkg
```

The old browser-based LIHKG actor returned zero records because its selectors no longer match the site. The API-based actor has returned partial thread and reply data. Residential proxy resolved the recent LIHKG HTTP 429 block, but further collection can incur charges. Do not raise the charge cap to work around rate limits.

When usage budget is available, refresh prices and news explicitly:

```powershell
python run_pipeline.py --fetch-exa --refresh-prices
```

This flag runs Exa and may incur API charges; do not use it for an offline submission run.

## Processing and outputs

- `src/analysis/sentiment.py` applies an interpretable English, Traditional Chinese and Korean keyword baseline. It derives a sentiment score and direction from each post; the report's position label follows the aggregated asset-level sentiment so neutral sentiment cannot display a stray `Long`/`Short` label.
- `src/analysis/pipeline.py` deduplicates posts, filters them to the requested recent window, aggregates sentiment by asset and local trading date, computes 20-bar support/resistance, and fits a pooled Ridge model to next-bar returns.
- Training and validation use a chronological 80/20 split. The report compares persistence, price-only Ridge, and price-plus-sentiment Ridge, and counts holdout rows with social or news observations. Sentiment Ridge is selected only if it beats both baselines and has at least 30 signal rows in validation.
- `reports/forecast.csv` contains the combined sentiment score plus separate social and Exa news scores, current price, next-bar estimate, position and support/resistance. The combined score gives equal weight to the available source-type averages.
- `reports/validation.json` contains walk-forward validation metrics.
- `reports/index.html` is the static report; `dashboard/app.py` is the interactive Streamlit view.
- `data/processed/` stores price bars, scored records and daily features. `data/raw/` is gitignored.

## Current progress and remaining gaps

The latest bounded run contains 361 normalized social posts: 66 LIHKG, 291 Naver Finance, and 4 Telegram. Exa returned 30 news results, with social posts and Exa news available for all 10 assets; the report combines their sentiment scores while keeping each component visible. Social-platform coverage is thinner: only 1 of 5 KRX assets has posts from both Naver Finance and Telegram, and none of the 5 HKEX assets has a second social platform.

The price-plus-sentiment Ridge model's chronological validation MAE was slightly worse than persistence and identical to price-only Ridge (sentiment MAE lift: 0). Only 17 of 980 validation rows had any social or news observations (6 social, 12 news). The pipeline therefore selects the persistence forecast. The current validation does not establish that sentiment predicts returns.

Remaining improvements (not required to run the current report):

1. Add a second HK social source from the allowed list (for example, an active public Telegram channel with ticker-specific discussion). The tested `hksharkstock` feed returned two promotional posts and no tracked asset mentions, so it is not counted in the report.
2. Expand historical sentiment data before making claims about predictive lift; the current holdout contains only 17 rows with any sentiment observations.
3. If you share the repository, provide actor IDs and setup steps but transfer live tokens through a secure channel. Never commit `.env` or publish its contents.

`check_api_config.py` intentionally prints the full Exa key at the owner's request. Do not run it during a screen share or where terminal output is recorded.
