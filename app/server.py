"""
FastAPI backend wrapping the Polymarket data layer and analysis toolkits.
Serves JSON for the Next.js frontend.
Includes a Server-Sent Events endpoint for real-time 1-second streaming.
"""
from __future__ import annotations

import asyncio
import logging
import math
import sys
import traceback
from pathlib import Path

APP_DIR = str(Path(__file__).resolve().parent)
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from contextlib import asynccontextmanager
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.responses import StreamingResponse

import numpy as np
import pandas as pd

from data_layer import fetch_market_meta
from toolkit_news import (
    morning_briefing, narrative_clusters, breaking_signals,
    attention_tracker,
)
from toolkit_regulator import (
    surveillance_scan, fetch_recently_resolved,
    pre_resolution_analysis,
)

try:
    from polymarket_api import fetch_price_history
    HAS_HISTORY = True
except ImportError:
    HAS_HISTORY = False


log = logging.getLogger("api")

_meta_cache: pd.DataFrame | None = None


def _get_meta(n: int = 2000) -> pd.DataFrame:
    global _meta_cache
    if _meta_cache is None or _meta_cache.empty:
        _meta_cache = fetch_market_meta(n)
    return _meta_cache


def _sanitize(val):
    """Convert NaN/Inf to None so JSON serialization never fails."""
    if val is None:
        return None
    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            return None
    return val


def _df_to_records(df: pd.DataFrame, limit: int | None = None) -> list[dict]:
    if df is None or df.empty:
        return []
    d = df.head(limit) if limit else df
    d = d.replace({np.nan: None, np.inf: None, -np.inf: None})
    records = d.to_dict(orient="records")
    for rec in records:
        for k, v in rec.items():
            rec[k] = _sanitize(v)
    return records


def _safe(fn):
    """Wrap a sync endpoint so exceptions return 502 with error detail."""
    import functools

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            log.error("Endpoint %s failed: %s\n%s", fn.__name__, exc, traceback.format_exc())
            return JSONResponse(content={"error": str(exc)}, status_code=502)

    return wrapper


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _meta_cache, _stream_task
    try:
        _meta_cache = fetch_market_meta(2000)
    except Exception:
        _meta_cache = pd.DataFrame()
    _stream_task = asyncio.create_task(_stream_ws())
    yield
    if _stream_task:
        _stream_task.cancel()


app = FastAPI(title="Polymarket Insights API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Market Data ──────────────────────────────────────────────────────

@app.get("/api/markets")
@_safe
def get_markets(limit: int = Query(200, ge=10, le=2000)):
    meta = _get_meta()
    cols = [
        "condition_id", "question", "slug", "yes_price", "no_price",
        "volume_24h", "volume_total", "liquidity", "spread", "best_bid", "best_ask",
        "change_1d", "change_1h", "change_1w", "change_1m",
        "event_slug", "event_title", "category", "end_date", "image",
    ]
    available = [c for c in cols if c in meta.columns]
    return _df_to_records(meta[available].head(limit))


@app.get("/api/markets/pulse")
@_safe
def get_pulse():
    meta = _get_meta()
    spread_col = meta[meta["spread"] > 0]["spread"]
    return {
        "total_markets": len(meta),
        "total_volume_24h": float(meta["volume_24h"].sum()),
        "total_liquidity": float(meta["liquidity"].sum()),
        "median_probability": float(meta["yes_price"].median()),
        "competitive_markets": int(meta["yes_price"].between(0.2, 0.8).sum()),
        "avg_spread": float(spread_col.mean()) if len(spread_col) > 0 else 0.0,
        "categories": int(meta["category"].nunique()),
        "events": int(meta["event_slug"].nunique()),
    }


@app.get("/api/markets/movers")
@_safe
def get_movers(limit: int = Query(10, ge=1, le=50)):
    meta = _get_meta()
    movers = meta[meta["change_1d"].notna() & (meta["change_1d"] != 0)].copy()
    movers = movers.drop_duplicates(subset=["question"], keep="first")
    gainers = movers.nlargest(limit, "change_1d")
    losers = movers.nsmallest(limit, "change_1d")
    cols = ["question", "category", "yes_price", "change_1d", "volume_24h", "image", "event_title"]
    available = [c for c in cols if c in gainers.columns]
    return {
        "gainers": _df_to_records(gainers[available]),
        "losers": _df_to_records(losers[available]),
    }


@app.get("/api/markets/categories")
@_safe
def get_categories():
    meta = _get_meta()
    cats = meta.groupby("category").agg(
        count=("condition_id", "count"),
        volume_24h=("volume_24h", "sum"),
        liquidity=("liquidity", "sum"),
    ).sort_values("volume_24h", ascending=False).reset_index()
    return _df_to_records(cats)


@app.get("/api/markets/events")
@_safe
def get_top_events(limit: int = Query(15, ge=5, le=50)):
    meta = _get_meta()
    ev = meta.groupby("event_title").agg(
        volume_24h=("volume_24h", "sum"),
        market_count=("condition_id", "count"),
        category=("category", "first"),
    ).sort_values("volume_24h", ascending=False).head(limit).reset_index()
    return _df_to_records(ev)


@app.get("/api/markets/uncertain")
@_safe
def get_uncertain(limit: int = Query(12, ge=5, le=30)):
    meta = _get_meta()
    uncertain = meta[meta["yes_price"].notna()].copy()
    uncertain["dist50"] = (uncertain["yes_price"] - 0.5).abs()
    top = uncertain.nsmallest(limit, "dist50")
    cols = ["question", "yes_price", "volume_24h", "category", "change_1d"]
    return _df_to_records(top[cols])


@app.get("/api/history/{token_id}")
@_safe
def get_price_history(token_id: str, interval: str = "1m", fidelity: int = 60):
    if HAS_HISTORY:
        df = fetch_price_history(token_id, interval, fidelity)
        if not df.empty:
            df["timestamp"] = df["timestamp"].astype(str)
            return _df_to_records(df)
    return []


# ── News Desk ────────────────────────────────────────────────────────

@app.get("/api/news/briefing")
@_safe
def get_briefing(min_vol: float = 10000, min_move: float = 0.03, limit: int = 20):
    meta = _get_meta()
    movers = morning_briefing(meta, min_vol=min_vol, min_move=min_move)
    cols = ["question", "category", "yes_price", "change_1d", "abs_change",
            "volume_24h", "event_title", "image"]
    available = [c for c in cols if c in movers.columns]
    return _df_to_records(movers[available], limit)


@app.get("/api/news/narratives")
@_safe
def get_narratives(min_vol: float = 10000, min_move: float = 0.02):
    meta = _get_meta()
    clusters = narrative_clusters(meta, min_vol=min_vol, min_move=min_move)[:12]
    for c in clusters:
        for k, v in c.items():
            if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                c[k] = None
        for m in c.get("markets", []):
            for k, v in m.items():
                if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                    m[k] = None
    return clusters


@app.get("/api/news/signals")
@_safe
def get_signals(min_move: float = 0.05, limit: int = 20):
    meta = _get_meta()
    signals = breaking_signals(meta, min_move_1h=min_move)
    cols = ["question", "category", "effective_1h", "change_1d",
            "yes_price", "volume_24h", "event_title"]
    available = [c for c in cols if c in signals.columns]
    return _df_to_records(signals[available], limit)


@app.get("/api/news/attention")
@_safe
def get_attention():
    meta = _get_meta()
    attn = attention_tracker(meta).reset_index()
    return _df_to_records(attn)


# ── Regulator ────────────────────────────────────────────────────────

@app.get("/api/regulator/surveillance")
@_safe
def get_surveillance(limit: int = 30):
    meta = _get_meta()
    flagged = surveillance_scan(meta)
    cols = ["question", "category", "flags", "change_1d", "change_1h",
            "volume_24h", "liquidity", "move_vol_ratio", "spread"]
    available = [c for c in cols if c in flagged.columns]
    return _df_to_records(flagged[available], limit)


@app.get("/api/regulator/pre-resolution")
@_safe
def get_pre_resolution(hours: int = 168, min_move: float = 0.02, limit: int = 20):
    meta = _get_meta()
    pre = pre_resolution_analysis(meta, hours_threshold=hours, min_move=min_move)
    cols = ["question", "category", "hours_until_resolution", "change_1d",
            "volume_24h", "liquidity", "yes_price"]
    available = [c for c in cols if c in pre.columns]
    return _df_to_records(pre[available], limit)


@app.get("/api/regulator/resolved")
@_safe
def get_resolved(limit: int = 30):
    resolved = fetch_recently_resolved(limit)
    return _df_to_records(resolved)


@app.get("/api/regulator/stats")
@_safe
def get_regulator_stats():
    meta = _get_meta()
    flagged = surveillance_scan(meta)
    pre = pre_resolution_analysis(meta)
    extreme = int(flagged["flags"].str.contains("EXTREME").sum()) if not flagged.empty else 0
    low_vol = int(flagged["flags"].str.contains("LARGE_MOVE_LOW_VOL").sum()) if not flagged.empty else 0
    spikes = int(flagged["flags"].str.contains("HOUR_SPIKE").sum()) if not flagged.empty else 0
    return {
        "flagged_total": len(flagged),
        "extreme_moves": extreme,
        "low_vol_anomalies": low_vol,
        "hour_spikes": spikes,
        "pre_resolution_count": len(pre),
    }


# ── Meta ─────────────────────────────────────────────────────────────

@app.post("/api/refresh")
@_safe
def refresh_data():
    global _meta_cache
    _meta_cache = fetch_market_meta(2000)
    return {"status": "ok", "markets": len(_meta_cache)}


# ── Real-Time 1-Second Streaming via SSE ─────────────────────────────

import json as _json
from collections import deque as _deque

_stream_buffer: list[dict] = []
_stream_lock = asyncio.Lock()
_stream_task: asyncio.Task | None = None
_BUFFER_MAX = 500
_BUFFER_TRIM = 300

WS_URL = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
GAMMA_API = "https://gamma-api.polymarket.com"


_market_id_to_label: dict[str, str] = {}


def _discover_top_tokens(n_events: int = 15, per_event: int = 5) -> tuple[list[str], dict[str, str]]:
    """Discover top-volume tokens for real-time streaming."""
    import requests as _req
    resp = _req.get(f"{GAMMA_API}/events", params={
        "active": "true", "closed": "false",
        "limit": 500, "offset": 0,
        "order": "volume24hr", "ascending": "false",
    }, timeout=20)
    resp.raise_for_status()
    events = resp.json()[:n_events]
    token_ids: list[str] = []
    labels: dict[str, str] = {}
    for ev in events:
        for m in (ev.get("markets") or [])[:per_event]:
            raw = m.get("clobTokenIds", "[]")
            toks = _json.loads(raw) if isinstance(raw, str) else raw
            q = m.get("question", "")[:50]
            cond_id = m.get("conditionId", "")
            for tok in toks:
                token_ids.append(tok)
                labels[tok] = q
            if cond_id:
                _market_id_to_label[cond_id] = q
    return token_ids, labels


def _parse_ws_ticks(msg: dict) -> list[dict]:
    """Extract all meaningful ticks from a WS message."""
    et = msg.get("event_type", "")
    ts = msg.get("timestamp", "")

    if et == "last_trade_price":
        p = msg.get("price")
        s = msg.get("size")
        try:
            return [{
                "ts": ts, "type": "trade",
                "asset_id": msg.get("asset_id", ""),
                "market": msg.get("market", ""),
                "price": float(p) if p else None,
                "size": float(s) if s else None,
                "side": msg.get("side"),
            }]
        except (ValueError, TypeError):
            return []

    if et == "price_change":
        ticks = []
        for pc in msg.get("price_changes", []):
            try:
                ticks.append({
                    "ts": ts, "type": "price",
                    "asset_id": pc.get("asset_id", ""),
                    "market": msg.get("market", ""),
                    "price": float(pc["price"]) if pc.get("price") else None,
                    "size": float(pc["size"]) if pc.get("size") else None,
                    "side": pc.get("side"),
                })
            except (ValueError, TypeError):
                continue
        return ticks

    if et == "book":
        bids = msg.get("bids", [])
        asks = msg.get("asks", [])
        try:
            best_bid = float(bids[-1]["price"]) if bids else None
            best_ask = float(asks[0]["price"]) if asks else None
        except (ValueError, TypeError, IndexError):
            return []
        mid = (best_bid + best_ask) / 2 if best_bid and best_ask else best_bid or best_ask
        if mid:
            return [{
                "ts": ts, "type": "book",
                "asset_id": msg.get("asset_id", ""),
                "market": msg.get("market", ""),
                "price": mid,
                "size": None,
                "side": None,
            }]

    if et == "best_bid_ask":
        try:
            bid = float(msg["best_bid"]) if msg.get("best_bid") else None
            ask = float(msg["best_ask"]) if msg.get("best_ask") else None
        except (ValueError, TypeError):
            return []
        mid = (bid + ask) / 2 if bid and ask else bid or ask
        if mid:
            return [{
                "ts": ts, "type": "bba",
                "asset_id": msg.get("asset_id", ""),
                "market": msg.get("market", ""),
                "price": mid,
                "size": None,
                "side": None,
            }]

    return []


async def _stream_ws():
    """Background task: connect to Polymarket WS and fill _stream_buffer.
    
    Reconnects every 30s to get fresh book snapshots, ensuring the
    volatile leaderboard stays updated even during quiet market periods.
    """
    global _stream_buffer
    try:
        import websockets
    except ImportError:
        log.warning("websockets not installed — SSE streaming disabled")
        return

    _RECONNECT_INTERVAL = 30  # reconnect every 30s to refresh book snapshots

    while True:
        try:
            token_ids, labels = _discover_top_tokens()
            if not token_ids:
                await asyncio.sleep(30)
                continue

            async with websockets.connect(WS_URL, ping_interval=None, close_timeout=5) as ws:
                await ws.send(_json.dumps({
                    "assets_ids": token_ids,
                    "type": "market",
                    "custom_feature_enabled": True,
                }))

                ping_stop = asyncio.Event()

                async def _ping():
                    try:
                        while not ping_stop.is_set():
                            await asyncio.sleep(10)
                            await ws.send("PING")
                    except (asyncio.CancelledError, Exception):
                        pass

                pt = asyncio.create_task(_ping())
                import time as _time
                connect_time = _time.time()
                try:
                    while True:
                        if _time.time() - connect_time > _RECONNECT_INTERVAL:
                            break
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
                        except asyncio.TimeoutError:
                            continue
                        if raw == "PONG":
                            continue
                        try:
                            payload = _json.loads(raw)
                            msgs = payload if isinstance(payload, list) else [payload]
                            for m in msgs:
                                for tick in _parse_ws_ticks(m):
                                    tick["label"] = (
                                        labels.get(tick["asset_id"])
                                        or _market_id_to_label.get(tick["market"], "")
                                        or tick["market"][:30]
                                    )
                                    _stream_buffer.append(tick)
                            if len(_stream_buffer) > _BUFFER_MAX:
                                del _stream_buffer[:len(_stream_buffer) - _BUFFER_TRIM]
                        except Exception:
                            pass
                finally:
                    ping_stop.set()
                    pt.cancel()

        except Exception as e:
            log.warning("SSE streamer error: %s — reconnecting in 5s", e)
            await asyncio.sleep(5)


@app.get("/api/stream/live")
async def stream_live():
    """SSE endpoint: yields the latest ticks every 1 second."""
    last_seen = len(_stream_buffer)

    async def event_gen():
        nonlocal last_seen
        while True:
            await asyncio.sleep(1)
            buf = _stream_buffer
            current_len = len(buf)
            if current_len > last_seen:
                new_ticks = buf[last_seen:current_len]
                last_seen = current_len
            elif current_len < last_seen:
                new_ticks = buf[-20:]
                last_seen = current_len
            else:
                new_ticks = []

            batch: list[dict] = []
            for t in new_ticks[-20:]:
                clean = {}
                for k, v in t.items():
                    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                        clean[k] = None
                    else:
                        clean[k] = v
                batch.append(clean)
            yield f"data: {_json.dumps(batch)}\n\n"

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/stream/snapshot")
@_safe
def stream_snapshot():
    """Return the latest buffered ticks (for initial hydration)."""
    recent = _stream_buffer[-30:]
    out = []
    for t in recent:
        clean = {}
        for k, v in t.items():
            if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                clean[k] = None
            else:
                clean[k] = v
        out.append(clean)
    return out


@app.get("/api/stream/volatile")
@_safe
def stream_volatile():
    """Aggregate recent ticks into a ranked volatile-events leaderboard."""
    from collections import defaultdict
    buf = _stream_buffer[-200:]
    by_label: dict[str, list[dict]] = defaultdict(list)
    for t in buf:
        lbl = t.get("label", "")
        if lbl:
            by_label[lbl].append(t)

    rows = []
    for label, ticks in by_label.items():
        prices = [t["price"] for t in ticks if t.get("price") is not None]
        if not prices:
            continue
        latest = prices[-1]
        high = max(prices)
        low = min(prices)
        spread = high - low
        tick_count = len(ticks)
        trades = sum(1 for t in ticks if t.get("type") == "trade")
        total_size = sum(t.get("size") or 0 for t in ticks)
        rows.append({
            "label": label,
            "mid_price": round(latest, 4),
            "high": round(high, 4),
            "low": round(low, 4),
            "spread": round(spread, 4),
            "tick_count": tick_count,
            "trades": trades,
            "total_size": round(total_size, 2),
        })
    rows.sort(key=lambda r: r["tick_count"], reverse=True)
    return rows[:20]


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=True)
