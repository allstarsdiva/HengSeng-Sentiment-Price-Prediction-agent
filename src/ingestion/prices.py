"""Download daily adjusted OHLCV bars using yfinance."""

from pathlib import Path

import pandas as pd
import yfinance as yf

from src.utils.assets import ALL_ASSETS


def fetch_prices(period="2y"):
    frames = []
    failures = []
    for asset in ALL_ASSETS:
        ticker = asset["ticker"]
        try:
            frame = yf.Ticker(ticker).history(period=period, interval="1d", auto_adjust=True)
            if frame.empty:
                failures.append(ticker)
                continue
            frame = frame.rename(columns={
                "Open": "open", "High": "high", "Low": "low",
                "Close": "close", "Volume": "volume",
            })
            frame.index = pd.to_datetime(frame.index).tz_localize(None).normalize()
            frame = frame[["open", "high", "low", "close", "volume"]].copy()
            frame["date"] = frame.index
            frame["ticker"] = ticker
            frame["asset_name"] = asset["name"]
            frame["exchange"] = "HKEX" if ticker.endswith(".HK") else "KRX"
            frames.append(frame.reset_index(drop=True))
            print(f"Prices: {ticker} {len(frame)} bars")
        except Exception as error:
            failures.append(ticker)
            print(f"Prices: could not download {ticker}: {error}")
    if not frames:
        raise RuntimeError("No price history downloaded. Check network access and ticker availability.")
    prices = pd.concat(frames, ignore_index=True)
    path = Path("data/processed/prices.csv")
    path.parent.mkdir(parents=True, exist_ok=True)
    prices.to_csv(path, index=False)
    if failures:
        print("Price download failures:", ", ".join(failures))
    print(f"Saved {len(prices)} bars to {path}")
    return prices
