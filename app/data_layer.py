"""
Shared data layer for all analyst roles.

Fetches and caches:
  - Market metadata (question, event, category, tokens, resolution info)
  - Price timeseries from CLOB /prices-history
  - Snapshot data for trend analysis (volume, liquidity, spread)

All downstream toolkits (regulator, news editor, risk analyst) depend on this.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
CACHE_DIR = Path(__file__).parent / ".cache"

_session = requests.Session()
_session.headers["Accept"] = "application/json"


CATEGORY_RULES: list[tuple[str, list[str]]] = [
    ("Sports", [
        "nba", "nfl", "mlb", "nhl", "soccer", "football", "basketball",
        "la liga", "premier league", "champions league", "fifa", "world cup",
        "masters", "golf", "tennis", "ufc", "mma", "boxing", "f1 ", "formula",
        "grand prix", "pga", "wimbledon", "serie a", "bundesliga", "ligue 1",
        "carabao", "europa league", "copa ", "epl", "mls", "stanley cup",
        "super bowl", "cricket", "süper lig", "ballon d'or", "ncaa",
    ]),
    ("Esports", [
        "lol:", "league of legends", "dota", "cs2", "csgo", "valorant",
        "lpl playoffs", "lck playoffs", " lec ", "esport",
    ]),
    ("Culture", [
        "elon", "musk", "tweet", "tiktok", "youtube", "twitter",
        "influencer", "oscar", "grammy", "emmy", "taylor swift",
        "kanye", "james bond", "net worth", "pregnant", "married",
    ]),
    ("Tech", [
        "ai ", "openai", "gpt", "claude", "grok", "gemini", "llama",
        "deepseek", "apple", "google", "microsoft", "nvidia", "tesla",
        "spacex", "semiconductor", "gta", "tiktok ban", "meta ", "amazon",
        "acquired",
    ]),
    ("Crypto", [
        "bitcoin", "btc ", "ethereum", "eth ", "solana", "xrp", "crypto",
        "token", "defi", "nft", "airdrop", "memecoin", "pump.fun",
        "hyperliquid", "megaeth", "fdv", "market cap",
    ]),
    ("Finance", [
        "s&p", "nasdaq", "dow ", "gdp", "inflation", "recession",
        "trade deficit", "stock", "bond", "yield", "cpi", "gold ",
        "largest company", "fed decision", "interest rate",
    ]),
    ("Politics", [
        "trump", "biden", "democrat", "republican", "president", "senate",
        "governor", "election", "congress", "nominee", "fed ",
        "tariff", "political", "irs", "fed chair", "speaker", "midterm",
        "cabinet", "scotus", "doge", "bernie", "primary", "ballot",
    ]),
    ("Geopolitics", [
        "iran", "israel", "ukraine", "russia", "china", "war", "strike",
        "ceasefire", "regime", "nato", "sanction", "strait", "hormuz",
        "iraq", "venezuela", "syria", "north korea", "xi jinping",
        "netanyahu", "erdogan", "macron", "starmer", "putin", "zelenskyy",
        "invasion", "annex", "prime minister",
    ]),
    ("Weather", ["weather", "temperature", "climate", "hurricane", "storm",
                 "earthquake"]),
]


def classify(title: str, slug: str = "", tags: list[str] | None = None) -> str:
    text = f"{title} {slug}".lower()
    if tags:
        text += " " + " ".join(t.lower() for t in tags)
    for cat, keywords in CATEGORY_RULES:
        if any(kw in text for kw in keywords):
            return cat
    return "Other"


# ── Market metadata ──────────────────────────────────────────────────

def fetch_market_meta(max_markets: int = 2000) -> pd.DataFrame:
    """Fetch market metadata from Gamma API. Returns a DataFrame with one row per market."""
    cache = CACHE_DIR / "market_meta.parquet"
    CACHE_DIR.mkdir(exist_ok=True)

    if cache.exists() and (time.time() - cache.stat().st_mtime) < 600:
        return pd.read_parquet(cache)

    raw = []
    seen: set[str] = set()
    offset = 0
    while len(raw) < max_markets:
        r = _session.get(f"{GAMMA}/markets", params={
            "active": "true", "closed": "false",
            "limit": 500, "offset": offset,
            "order": "volume24hr", "ascending": "false",
        }, timeout=30)
        batch = r.json()
        if not batch:
            break
        for m in batch:
            cid = m.get("conditionId", "")
            if cid and cid not in seen:
                seen.add(cid)
                raw.append(m)
        offset += len(batch)

    rows = []
    for m in raw:
        prices = json.loads(m.get("outcomePrices") or "[]")
        tokens = json.loads(m.get("clobTokenIds") or "[]")
        outcomes = json.loads(m.get("outcomes") or "[]")
        evts = m.get("events") or []
        ev = evts[0] if evts else {}
        tag_labels = []
        for t in (ev.get("tags") or []):
            tag_labels.append(t.get("label", "") if isinstance(t, dict) else str(t))

        rows.append({
            "condition_id": m.get("conditionId", ""),
            "question": m.get("question", ""),
            "slug": m.get("slug", ""),
            "yes_token": tokens[0] if tokens else "",
            "no_token": tokens[1] if len(tokens) > 1 else "",
            "outcomes": json.dumps(outcomes),
            "yes_price": float(prices[0]) if prices else None,
            "no_price": float(prices[1]) if len(prices) > 1 else None,
            "volume_24h": float(m.get("volume24hr") or 0),
            "volume_total": float(m.get("volume") or 0),
            "liquidity": float(m.get("liquidity") or 0),
            "spread": float(m.get("spread") or 0),
            "best_bid": float(m.get("bestBid") or 0),
            "best_ask": float(m.get("bestAsk") or 0),
            "change_1d": float(m.get("oneDayPriceChange") or 0),
            "change_1h": float(m.get("oneHourPriceChange") or 0),
            "change_1w": float(m.get("oneWeekPriceChange") or 0),
            "change_1m": float(m.get("oneMonthPriceChange") or 0),
            "event_slug": ev.get("slug", ""),
            "event_title": ev.get("title", ""),
            "event_volume_24h": float(ev.get("volume24hr") or 0),
            "event_liquidity": float(ev.get("liquidity") or 0),
            "category": classify(
                ev.get("title", m.get("question", "")),
                ev.get("slug", m.get("slug", "")),
                tag_labels,
            ),
            "end_date": m.get("endDateIso", ""),
            "neg_risk": bool(m.get("negRisk")),
            "image": m.get("icon") or m.get("image") or "",
            "resolution_source": m.get("resolutionSource", ""),
            "group_title": m.get("groupItemTitle", ""),
        })

    df = pd.DataFrame(rows)
    df.to_parquet(cache, index=False)
    return df


# ── Price timeseries ─────────────────────────────────────────────────

def _fetch_one_history(token_id: str, interval: str = "max", fidelity: int = 60) -> pd.DataFrame:
    try:
        r = _session.get(f"{CLOB}/prices-history", params={
            "market": token_id, "interval": interval, "fidelity": fidelity,
        }, timeout=15)
        r.raise_for_status()
        hist = r.json().get("history", [])
        if not hist:
            return pd.DataFrame()
        df = pd.DataFrame(hist)
        df["t"] = pd.to_datetime(df["t"], unit="s", utc=True)
        df["p"] = df["p"].astype(float)
        df = df.rename(columns={"t": "timestamp", "p": "price"})
        return df.sort_values("timestamp").reset_index(drop=True)
    except Exception:
        return pd.DataFrame()


def fetch_price_histories(
    token_map: dict[str, str],
    interval: str = "max",
    fidelity: int = 60,
    max_workers: int = 12,
) -> dict[str, pd.DataFrame]:
    """Fetch price histories concurrently. token_map: {token_id: label}."""
    results = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = {
            pool.submit(_fetch_one_history, tid, interval, fidelity): label
            for tid, label in token_map.items()
        }
        for f in as_completed(futs):
            label = futs[f]
            try:
                df = f.result()
                if not df.empty and len(df) >= 5:
                    results[label] = df
            except Exception:
                pass
    return results


def build_price_matrix(histories: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Align multiple price series into a single timestamp-indexed matrix."""
    if not histories:
        return pd.DataFrame()
    aligned = {}
    for label, df in histories.items():
        s = df.set_index("timestamp")["price"]
        s = s[~s.index.duplicated(keep="last")]
        aligned[label] = s
    mat = pd.DataFrame(aligned).sort_index().ffill()
    return mat


# ── Snapshot for trend analysis ──────────────────────────────────────

def take_snapshot(meta: pd.DataFrame) -> pd.DataFrame:
    """Take a timestamped snapshot of current market state for trend tracking."""
    snap = meta[["condition_id", "question", "category", "event_slug",
                  "yes_price", "volume_24h", "liquidity", "spread",
                  "change_1d", "change_1h"]].copy()
    snap["snapshot_ts"] = datetime.now(timezone.utc)
    return snap


def append_snapshot(snap: pd.DataFrame, path: str | None = None):
    p = Path(path) if path else CACHE_DIR / "snapshots.parquet"
    p.parent.mkdir(exist_ok=True)
    if p.exists():
        existing = pd.read_parquet(p)
        combined = pd.concat([existing, snap], ignore_index=True)
    else:
        combined = snap
    combined.to_parquet(p, index=False)
    return combined


def load_snapshots(path: str | None = None) -> pd.DataFrame:
    p = Path(path) if path else CACHE_DIR / "snapshots.parquet"
    if p.exists():
        return pd.read_parquet(p)
    return pd.DataFrame()
