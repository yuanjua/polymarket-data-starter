"""Shared fixtures for agent toolkit tests.

All tests run offline — API calls are mocked via the `meta` fixture.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # app/


def _make_market(
    idx: int,
    question: str = "",
    category: str = "Other",
    event_title: str = "",
    event_slug: str = "",
    yes_price: float = 0.50,
    volume_24h: float = 50_000,
    liquidity: float = 100_000,
    spread: float = 0.02,
    change_1d: float = 0.0,
    change_1h: float = 0.0,
    change_1w: float = 0.0,
    change_1m: float = 0.0,
    end_date: str = "",
    neg_risk: bool = False,
) -> dict:
    return {
        "condition_id": f"cond_{idx:04d}",
        "question": question or f"Test market {idx}",
        "slug": f"test-market-{idx}",
        "yes_token": f"tok_yes_{idx:04d}",
        "no_token": f"tok_no_{idx:04d}",
        "outcomes": json.dumps(["Yes", "No"]),
        "yes_price": yes_price,
        "no_price": round(1 - yes_price, 4),
        "volume_24h": volume_24h,
        "volume_total": volume_24h * 30,
        "liquidity": liquidity,
        "spread": spread,
        "best_bid": round(yes_price - spread / 2, 4),
        "best_ask": round(yes_price + spread / 2, 4),
        "change_1d": change_1d,
        "change_1h": change_1h,
        "change_1w": change_1w,
        "change_1m": change_1m,
        "event_slug": event_slug or f"event-{idx // 3}",
        "event_title": event_title or f"Event {idx // 3}",
        "event_volume_24h": volume_24h * 2,
        "event_liquidity": liquidity * 2,
        "category": category,
        "end_date": end_date,
        "neg_risk": neg_risk,
        "image": "",
        "resolution_source": "https://polymarket.com",
        "group_title": "",
    }


@pytest.fixture
def meta() -> pd.DataFrame:
    """A synthetic market metadata DataFrame with ~30 markets across categories."""
    now_plus_12h = (datetime.now(timezone.utc) + timedelta(hours=12)).strftime("%Y-%m-%d")
    now_plus_72h = (datetime.now(timezone.utc) + timedelta(hours=72)).strftime("%Y-%m-%d")
    now_plus_30d = (datetime.now(timezone.utc) + timedelta(days=30)).strftime("%Y-%m-%d")

    markets = [
        _make_market(0, "Bitcoin above $100k?", "Crypto", "Bitcoin milestones", "bitcoin-milestones",
                     0.65, 500_000, 1_000_000, 0.01, -0.05, -0.02, -0.10, -0.15,
                     now_plus_30d),
        _make_market(1, "Bitcoin above $90k?", "Crypto", "Bitcoin milestones", "bitcoin-milestones",
                     0.82, 300_000, 800_000, 0.01, 0.03, 0.01, 0.05, 0.10,
                     now_plus_30d),
        _make_market(2, "ETH above $5k?", "Crypto", "Ethereum milestones", "ethereum-milestones",
                     0.30, 200_000, 500_000, 0.02, -0.04, 0.0, -0.08, -0.12,
                     now_plus_30d),

        _make_market(3, "Will Iran close Strait of Hormuz?", "Geopolitics", "Iran Strait Crisis", "iran-strait-crisis",
                     0.12, 800_000, 2_000_000, 0.03, 0.08, 0.05, 0.10, 0.12,
                     now_plus_72h),
        _make_market(4, "Iran regime change by June?", "Geopolitics", "Iranian regime", "iranian-regime",
                     0.25, 600_000, 1_500_000, 0.02, 0.06, 0.03, 0.09, 0.15,
                     now_plus_30d),
        _make_market(5, "Ukraine ceasefire by April?", "Geopolitics", "Ukraine conflict", "ukraine-conflict",
                     0.35, 400_000, 1_000_000, 0.02, -0.03, -0.01, -0.05, -0.10,
                     now_plus_30d),

        _make_market(6, "Trump wins 2028?", "Politics", "2028 US Election", "2028-us-election",
                     0.40, 700_000, 1_200_000, 0.01, 0.04, 0.02, 0.06, 0.08,
                     now_plus_30d),
        _make_market(7, "DeSantis wins GOP primary?", "Politics", "2028 US Election", "2028-us-election",
                     0.15, 300_000, 600_000, 0.02, -0.02, -0.01, -0.03, -0.05,
                     now_plus_30d),
        _make_market(8, "Fed cuts rate in March?", "Politics", "Fed decisions", "fed-decisions",
                     0.55, 250_000, 500_000, 0.01, 0.02, 0.01, 0.04, 0.06,
                     now_plus_12h),

        _make_market(9, "Lakers vs. Celtics: Lakers win?", "Sports", "Lakers vs. Celtics", "lakers-vs-celtics",
                     0.55, 400_000, 800_000, 0.02, -0.08, -0.05, 0.0, 0.0,
                     now_plus_12h),
        _make_market(10, "Lakers vs. Celtics: Celtics win?", "Sports", "Lakers vs. Celtics", "lakers-vs-celtics",
                     0.45, 400_000, 800_000, 0.02, 0.08, 0.05, 0.0, 0.0,
                     now_plus_12h),
        _make_market(11, "Chiefs win Super Bowl?", "Sports", "Super Bowl 2027", "super-bowl-2027",
                     0.20, 150_000, 400_000, 0.03, 0.03, 0.01, 0.02, 0.05,
                     now_plus_30d),

        _make_market(12, "GPT-5 released by June?", "Tech", "GPT-5 launch", "gpt-5-launch",
                     0.60, 500_000, 900_000, 0.01, -0.04, -0.02, -0.06, -0.10,
                     now_plus_30d),
        _make_market(13, "Apple acquires startup?", "Tech", "Apple acquisitions", "apple-acquisitions",
                     0.10, 80_000, 200_000, 0.03, 0.02, 0.0, 0.03, 0.05,
                     now_plus_30d),

        _make_market(14, "Elon tweets 500 times?", "Culture", "Elon tweet count", "elon-tweet-count",
                     0.70, 100_000, 250_000, 0.02, 0.05, 0.03, 0.08, 0.12,
                     now_plus_72h),

        # manipulation signal: large move, low volume
        _make_market(15, "Will obscure thing happen?", "Other", "Obscure event", "obscure-event",
                     0.50, 3_000, 5_000, 0.08, -0.35, -0.15, -0.40, -0.50,
                     now_plus_30d),
        # wide spread, high volume
        _make_market(16, "Another suspicious market", "Other", "Suspicious event", "suspicious-event",
                     0.50, 60_000, 30_000, 0.06, -0.12, -0.10, -0.15, -0.20,
                     now_plus_30d),

        # low-price tradeable
        _make_market(17, "Long shot outcome", "Finance", "S&P forecast", "sp-forecast",
                     0.04, 50_000, 100_000, 0.01, 0.01, 0.0, 0.02, 0.03,
                     now_plus_30d),
        _make_market(18, "S&P above 6000?", "Finance", "S&P forecast", "sp-forecast",
                     0.75, 150_000, 300_000, 0.01, -0.02, -0.01, -0.03, -0.05,
                     now_plus_30d),

        # null change_1h for breaking-signals fallback test
        _make_market(19, "Surprise big mover", "Geopolitics", "Surprise event", "surprise-event",
                     0.50, 100_000, 200_000, 0.02, 0.60, 0.0, 0.50, 0.55,
                     now_plus_30d),
    ]

    for i in range(20, 30):
        cat = ["Crypto", "Sports", "Politics", "Tech", "Finance"][i % 5]
        markets.append(
            _make_market(i, f"Filler market {i}", cat, f"Filler event {i}", f"filler-{i}",
                         round(0.1 + (i % 8) * 0.1, 2), 20_000 + i * 1000, 50_000 + i * 2000,
                         0.02, round((i % 7 - 3) * 0.01, 3), 0.0, 0.0, 0.0,
                         now_plus_30d)
        )

    return pd.DataFrame(markets)


@pytest.fixture
def price_histories() -> dict[str, pd.DataFrame]:
    """Synthetic price history for 5 tokens over 100 hours."""
    np.random.seed(42)
    base = pd.date_range("2026-02-15", periods=100, freq="h", tz="UTC")
    histories = {}
    for label in ["BTC $100k", "ETH $5k", "Iran Strait", "Trump 2028", "Lakers win"]:
        price = 0.5 + np.cumsum(np.random.randn(100) * 0.01)
        price = np.clip(price, 0.01, 0.99)
        df = pd.DataFrame({"timestamp": base, "price": price})
        histories[label] = df
    return histories
