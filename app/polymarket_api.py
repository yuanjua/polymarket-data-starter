"""
Polymarket API client for fetching market data, price histories, and events.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

import numpy as np
import pandas as pd
import requests

GAMMA_API = "https://gamma-api.polymarket.com"
CLOB_API = "https://clob.polymarket.com"

_session = requests.Session()
_session.headers.update({"Accept": "application/json"})


# ── Events & Markets ─────────────────────────────────────────────────

def fetch_events(limit: int = 500, sort_by: str = "volume24hr") -> list[dict]:
    seen: set[str] = set()
    events: list[dict] = []
    offset = 0
    while len(events) < limit:
        r = _session.get(
            f"{GAMMA_API}/events",
            params={
                "active": "true",
                "closed": "false",
                "limit": min(500, limit - len(events)),
                "offset": offset,
                "order": sort_by,
                "ascending": "false",
            },
            timeout=30,
        )
        r.raise_for_status()
        batch = r.json()
        if not batch:
            break
        new = 0
        for ev in batch:
            slug = ev.get("slug", "")
            if slug and slug not in seen:
                seen.add(slug)
                events.append(ev)
                new += 1
        if new == 0:
            break
        offset += len(batch)
    return events


def fetch_markets(limit: int = 2000) -> list[dict]:
    all_markets = []
    seen_cids: set[str] = set()
    offset = 0
    while len(all_markets) < limit:
        r = _session.get(
            f"{GAMMA_API}/markets",
            params={
                "active": "true",
                "closed": "false",
                "limit": min(500, limit - len(all_markets)),
                "offset": offset,
                "order": "volume24hr",
                "ascending": "false",
            },
            timeout=30,
        )
        r.raise_for_status()
        data = r.json()
        if not data:
            break
        new = 0
        for m in data:
            cid = m.get("conditionId", "")
            if cid and cid not in seen_cids:
                seen_cids.add(cid)
                all_markets.append(m)
                new += 1
        if new == 0:
            break
        offset += len(data)
    return all_markets


def markets_to_dataframe(markets: list[dict]) -> pd.DataFrame:
    rows = []
    for m in markets:
        prices = json.loads(m.get("outcomePrices") or "[]")
        tokens = json.loads(m.get("clobTokenIds") or "[]")
        outcomes = json.loads(m.get("outcomes") or "[]")
        events = m.get("events") or []
        event_title = events[0]["title"] if events else ""

        yes_price = float(prices[0]) if len(prices) > 0 else None
        no_price = float(prices[1]) if len(prices) > 1 else None

        rows.append({
            "image": m.get("icon") or m.get("image") or "",
            "question": m.get("question", ""),
            "event": event_title,
            "slug": m.get("slug", ""),
            "condition_id": m.get("conditionId", ""),
            "yes_price": yes_price,
            "no_price": no_price,
            "yes_token": tokens[0] if len(tokens) > 0 else None,
            "no_token": tokens[1] if len(tokens) > 1 else None,
            "outcomes": outcomes,
            "volume_24h": float(m.get("volume24hr") or 0),
            "volume_total": float(m.get("volume") or 0),
            "liquidity": float(m.get("liquidity") or 0),
            "best_bid": float(m.get("bestBid") or 0),
            "best_ask": float(m.get("bestAsk") or 0),
            "spread": float(m.get("spread") or 0),
            "last_trade_price": float(m.get("lastTradePrice") or 0),
            "one_day_change": float(m.get("oneDayPriceChange") or 0),
            "one_week_change": float(m.get("oneWeekPriceChange") or 0),
            "one_month_change": float(m.get("oneMonthPriceChange") or 0),
            "end_date": m.get("endDateIso"),
            "neg_risk": m.get("negRisk", False),
            "competitive": float(m.get("competitive") or 0),
        })
    return pd.DataFrame(rows)


# ── Price History ─────────────────────────────────────────────────────

def fetch_price_history(
    token_id: str,
    interval: str = "1w",
    fidelity: int = 60,
) -> pd.DataFrame:
    try:
        r = _session.get(
            f"{CLOB_API}/prices-history",
            params={"market": token_id, "interval": interval, "fidelity": fidelity},
            timeout=10,
        )
        r.raise_for_status()
        history = r.json().get("history", [])
        if not history:
            return pd.DataFrame()
        df = pd.DataFrame(history)
        df["t"] = pd.to_datetime(df["t"], unit="s", utc=True)
        df["p"] = df["p"].astype(float)
        df = df.rename(columns={"t": "timestamp", "p": "price"})
        return df.sort_values("timestamp").reset_index(drop=True)
    except Exception:
        return pd.DataFrame()


def fetch_multiple_histories(
    token_map: dict[str, str],
    interval: str = "1m",
    fidelity: int = 60,
    max_workers: int = 8,
) -> dict[str, pd.DataFrame]:
    """Fetch price histories concurrently. token_map: {token_id: label}"""
    results = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(fetch_price_history, tid, interval, fidelity): label
            for tid, label in token_map.items()
        }
        for fut in as_completed(futures):
            label = futures[fut]
            try:
                df = fut.result()
                if not df.empty:
                    results[label] = df
            except Exception:
                pass
    return results


def build_price_matrix(histories: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Align multiple price series into a single DataFrame indexed by timestamp."""
    if not histories:
        return pd.DataFrame()

    aligned = {}
    for label, df in histories.items():
        series = df.set_index("timestamp")["price"]
        series = series[~series.index.duplicated(keep="last")]
        aligned[label] = series

    matrix = pd.DataFrame(aligned)
    matrix = matrix.sort_index().ffill()
    return matrix


def price_history_to_ohlc(df: pd.DataFrame, freq: str = "1h") -> pd.DataFrame:
    """Resample price series into OHLC candlestick data."""
    if df.empty:
        return pd.DataFrame()
    ohlc = (
        df.set_index("timestamp")["price"]
        .resample(freq)
        .ohlc()
        .dropna()
        .reset_index()
    )
    return ohlc


def compute_volatility(histories: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Compute annualised volatility for each market from price histories."""
    rows = []
    for label, df in histories.items():
        if len(df) < 5:
            continue
        returns = df["price"].pct_change().dropna()
        returns = returns.replace([np.inf, -np.inf], np.nan).dropna()
        if len(returns) < 3:
            continue
        vol = returns.std()
        mean_ret = returns.mean()
        sharpe = mean_ret / vol if vol > 0 else 0
        rows.append({
            "market": label,
            "volatility": vol,
            "mean_return": mean_ret,
            "sharpe": sharpe,
            "max_drawdown": (df["price"].cummax() - df["price"]).max(),
            "price_range": df["price"].max() - df["price"].min(),
            "current": df["price"].iloc[-1],
            "start": df["price"].iloc[0],
            "change": df["price"].iloc[-1] - df["price"].iloc[0],
            "n_points": len(df),
        })
    return pd.DataFrame(rows)
