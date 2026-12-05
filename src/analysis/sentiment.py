"""Small transparent sentiment baseline for English, Traditional Chinese and Korean."""

import math
import re

POSITIVE = {
    # English finance terms
    "bullish", "buy", "bought", "long", "upgrade", "beat", "growth", "profit",
    "surge", "rally", "breakout", "strong", "undervalued", "optimistic",
    # Traditional Chinese
    "好", "看好", "買入", "增長", "盈利", "利好", "突破", "反彈", "強勢", "上升", "升",
    # Korean
    "강세", "호재", "상승", "매수", "성장", "흑자", "돌파", "반등", "저평가",
}
NEGATIVE = {
    "bearish", "sell", "sold", "short", "downgrade", "miss", "loss", "crash",
    "drop", "fall", "weak", "overvalued", "pessimistic",
    # Traditional Chinese
    "差", "看淡", "沽出", "下跌", "利淡", "虧損", "破底", "弱勢", "跌", "熊",
    # Korean
    "악재", "하락", "매도", "손실", "적자", "약세", "과대평가",
}
POSITION_LONG = {"long", "buy", "bought", "持有", "買入", "做多", "매수", "보유", "롱"}
POSITION_SHORT = {"short", "sell", "sold", "沽出", "做空", "看淡", "매도", "공매도", "숏"}


def _matches(text, terms):
    lower = text.casefold()
    found = set()
    for term in terms:
        if term.isascii() and term.isalpha():
            if re.search(rf"\b{re.escape(term)}\b", lower):
                found.add(term)
        elif term in lower:
            found.add(term)
    return found


def analyze_text(text):
    text = str(text or "")
    positive = _matches(text, POSITIVE)
    negative = _matches(text, NEGATIVE)
    total = len(positive) + len(negative)
    score = (len(positive) - len(negative)) / total if total else 0.0
    if score >= 0.15:
        direction = "Positive"
    elif score <= -0.15:
        direction = "Negative"
    else:
        direction = "Neutral"
    position = "Long" if _matches(text, POSITION_LONG) else (
        "Short" if _matches(text, POSITION_SHORT) else "Not stated"
    )
    return {
        "sentiment_score": round(score, 4),
        "direction": direction,
        "position": position,
        "positive_terms": sorted(positive),
        "negative_terms": sorted(negative),
        "sentiment_confidence": min(1.0, total / 3),
    }


def engagement_weight(post):
    engagement = sum(int(post.get(field) or 0) for field in ("likes", "views", "author_followers"))
    return 1.0 + math.log1p(max(0, engagement))
