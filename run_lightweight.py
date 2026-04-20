#!/usr/bin/env python3
"""
Polymarket real-time data pipeline MVP.

All 6 modules in one file:
  Module 1 - WebSocket ingestion (producer)
  Module 2 - asyncio.Queue buffer
  Module 3 - Gamma API market discovery
  Module 5 - Parquet storage + DuckDB analytics
  Module 6 - Alert engine (deque rolling windows)
  Module 4 - Orchestrator (this script)

Usage:
  python pipeline.py                 # stream 60s, print report
  python pipeline.py --seconds 300   # stream 5 min
  python pipeline.py --report        # report on existing data
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import time
from collections import defaultdict, deque
from pathlib import Path

import duckdb
import pandas as pd
import requests
import websockets

# ──────────────────────────────────────────────────────────────────────
# Config
# ──────────────────────────────────────────────────────────────────────

WS_URL = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
GAMMA_API = "https://gamma-api.polymarket.com"
DATA_DIR = Path(__file__).resolve().parent / "data"
RAW_DIR = DATA_DIR / "raw"
CACHE_FILE = DATA_DIR / "markets.json"

FLUSH_INTERVAL = 15
FLUSH_ROWS = 3000

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-5s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("pipeline")


# ──────────────────────────────────────────────────────────────────────
# Module 3: Market discovery via Gamma API
# ──────────────────────────────────────────────────────────────────────

PICK_EVENTS = {
    "2026 NBA Champion":                  ("nba",       2),
    "2026 FIFA World Cup Winner":         ("fifa",      2),
    "Fed decision in March?":             ("fed",       4),
    "Next President of Vietnam":          ("vietnam",   2),
    "Presidential Election Winner 2028":  ("pres2028",  2),
    "Bitcoin above":                      ("btc",       3),
    "Elon Musk # tweets February 27":     ("elon",      3),
    "Spurs vs. Nets":                     ("nba-game",  2),
    "UEFA Champions League Winner":       ("ucl",       2),
    "La Liga Winner":                     ("laliga",    2),
}


def discover_markets(*, force: bool = False) -> list[dict]:
    """Fetch top-volume events from Gamma API, pick diverse markets."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    if not force and CACHE_FILE.exists():
        data = json.loads(CACHE_FILE.read_text())
        log.info("Loaded %d cached markets", len(data))
        return data

    events = []
    seen_slugs: set[str] = set()
    offset = 0
    while len(events) < 100:
        resp = requests.get(
            f"{GAMMA_API}/events",
            params={
                "active": "true", "closed": "false",
                "limit": 500, "offset": offset,
                "order": "volume24hr", "ascending": "false",
            },
            timeout=30,
        )
        resp.raise_for_status()
        batch = resp.json()
        if not batch:
            break
        for ev in batch:
            slug = ev.get("slug", "")
            if slug and slug not in seen_slugs:
                seen_slugs.add(slug)
                events.append(ev)
        offset += len(batch)
        if not any(ev.get("slug","") not in seen_slugs for ev in batch):
            break
    log.info("Fetched %d events from Gamma API", len(events))

    all_markets: list[dict] = []
    matched_tags: set[str] = set()

    for ev in events:
        title = ev.get("title", "")
        tag = None
        limit = 2
        for prefix, (t, lim) in PICK_EVENTS.items():
            if prefix.lower() in title.lower() and t not in matched_tags:
                tag = t
                limit = lim
                matched_tags.add(t)
                break
        if not tag:
            continue

        for m in ev.get("markets", [])[:limit]:
            cid = m.get("conditionId", "")
            raw_toks = m.get("clobTokenIds", "[]")
            toks = json.loads(raw_toks) if isinstance(raw_toks, str) else raw_toks
            if cid and toks:
                all_markets.append({
                    "tag": tag,
                    "question": m.get("question", ""),
                    "condition_id": cid,
                    "tokens": toks,
                })

        log.info("  [%-10s] %d markets from '%s'", tag, limit, title[:50])

    CACHE_FILE.write_text(json.dumps(all_markets, indent=2))
    log.info("Discovered %d markets across %d categories", len(all_markets), len(matched_tags))
    return all_markets


def build_token_map(markets: list[dict]) -> dict[str, str]:
    """Map token_id -> short label for logging."""
    labels: dict[str, str] = {}
    for m in markets:
        tag = m["tag"]
        q = m["question"]
        short = q[:30].replace(" ", "")
        for i, tok in enumerate(m["tokens"]):
            side = "YES" if i == 0 else "NO"
            labels[tok] = f"{tag}/{short}/{side}"
    return labels


# ──────────────────────────────────────────────────────────────────────
# Module 1+2: WebSocket ingestion → asyncio.Queue
# ──────────────────────────────────────────────────────────────────────

async def ingest(token_ids: list[str], queue: asyncio.Queue, stop: asyncio.Event):
    """Connect to WS, subscribe, push parsed ticks onto queue."""
    while not stop.is_set():
        try:
            async with websockets.connect(WS_URL, ping_interval=None, close_timeout=5) as ws:
                await ws.send(json.dumps({
                    "assets_ids": token_ids,
                    "type": "market",
                    "custom_feature_enabled": True,
                }))
                log.info("WS connected, subscribed to %d tokens", len(token_ids))

                ping_task = asyncio.create_task(_ping(ws, stop))
                try:
                    await _read_loop(ws, queue, stop)
                finally:
                    ping_task.cancel()

        except (websockets.ConnectionClosed, ConnectionError, OSError) as e:
            if stop.is_set():
                return
            log.warning("WS error: %s, reconnecting in 3s...", e)
            await asyncio.sleep(3)
        except asyncio.CancelledError:
            return


async def _read_loop(ws, queue: asyncio.Queue, stop: asyncio.Event):
    count = 0
    t0 = time.time()
    async for raw in ws:
        if stop.is_set():
            return
        if raw == "PONG":
            continue
        count += 1
        try:
            payload = json.loads(raw)
            msgs = payload if isinstance(payload, list) else [payload]
            for msg in msgs:
                for tick in _parse(msg):
                    try:
                        queue.put_nowait(tick)
                    except asyncio.QueueFull:
                        pass
        except Exception:
            pass

        if count % 200 == 0:
            qps = count / (time.time() - t0)
            log.info("Ingested %d msgs (%.1f/s), queue=%d", count, qps, queue.qsize())


def _parse(msg: dict) -> list[dict]:
    """Parse a single WS message into flat tick dicts."""
    et = msg.get("event_type", "")
    ts = msg.get("timestamp", "")

    if et == "book":
        bids, asks = msg.get("bids", []), msg.get("asks", [])
        return [{
            "ts": ts, "event": "book",
            "asset_id": msg.get("asset_id", ""),
            "market": msg.get("market", ""),
            "best_bid": bids[-1]["price"] if bids else None,
            "best_ask": asks[0]["price"] if asks else None,
            "bid_depth": len(bids), "ask_depth": len(asks),
            "price": None, "size": None, "side": None,
        }]

    if et == "price_change":
        ticks = []
        for pc in msg.get("price_changes", []):
            ticks.append({
                "ts": ts, "event": "price_change",
                "asset_id": pc.get("asset_id", ""),
                "market": msg.get("market", ""),
                "price": pc.get("price"), "size": pc.get("size"),
                "side": pc.get("side"),
                "best_bid": pc.get("best_bid"), "best_ask": pc.get("best_ask"),
                "bid_depth": None, "ask_depth": None,
            })
        return ticks

    if et == "last_trade_price":
        return [{
            "ts": ts, "event": "trade",
            "asset_id": msg.get("asset_id", ""),
            "market": msg.get("market", ""),
            "price": msg.get("price"), "size": msg.get("size"),
            "side": msg.get("side"),
            "best_bid": None, "best_ask": None,
            "bid_depth": None, "ask_depth": None,
        }]

    if et == "best_bid_ask":
        return [{
            "ts": ts, "event": "bba",
            "asset_id": msg.get("asset_id", ""),
            "market": msg.get("market", ""),
            "best_bid": msg.get("best_bid"), "best_ask": msg.get("best_ask"),
            "price": None, "size": None, "side": None,
            "bid_depth": None, "ask_depth": None,
        }]

    if et in ("new_market", "market_resolved"):
        return [{
            "ts": ts, "event": et,
            "asset_id": msg.get("asset_id", ""),
            "market": msg.get("market", ""),
            "price": None, "size": None, "side": None,
            "best_bid": None, "best_ask": None,
            "bid_depth": None, "ask_depth": None,
        }]

    return []


async def _ping(ws, stop: asyncio.Event):
    try:
        while not stop.is_set():
            await asyncio.sleep(10)
            await ws.send("PING")
    except (asyncio.CancelledError, websockets.ConnectionClosed):
        pass


# ──────────────────────────────────────────────────────────────────────
# Module 5a: Parquet storage (consumer)
# ──────────────────────────────────────────────────────────────────────

async def store(queue: asyncio.Queue, stop: asyncio.Event):
    """Drain queue → buffer → flush to parquet."""
    buf: list[dict] = []
    last_flush = time.time()
    total = 0

    while not stop.is_set():
        try:
            tick = await asyncio.wait_for(queue.get(), timeout=1.0)
            buf.append(tick)
        except asyncio.TimeoutError:
            pass
        except asyncio.CancelledError:
            break

        now = time.time()
        if buf and (len(buf) >= FLUSH_ROWS or now - last_flush >= FLUSH_INTERVAL):
            _flush(buf)
            total += len(buf)
            log.info("Flushed %d ticks (total %d)", len(buf), total)
            buf = []
            last_flush = now

    if buf:
        _flush(buf)
        total += len(buf)
    log.info("Storage done. Total written: %d", total)


def _flush(rows: list[dict]):
    df = pd.DataFrame(rows)
    # Force float conversions for price and size
    for col in ['price', 'size', 'best_bid', 'best_ask']:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce')
    
    ts = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    path = RAW_DIR / f"ticks_{ts}.parquet"
    df.to_parquet(path, index=False)

# ──────────────────────────────────────────────────────────────────────
# Module 6: Alert engine (consumer)
# ──────────────────────────────────────────────────────────────────────

async def alert(queue: asyncio.Queue, stop: asyncio.Event, labels: dict[str, str]):
    """Consume ticks, check rolling-window thresholds."""
    trade_sizes: dict[str, deque] = defaultdict(lambda: deque(maxlen=200))
    bba_hist: dict[str, deque] = defaultdict(lambda: deque(maxlen=100))
    n_alerts = 0
    n_ticks = 0

    while not stop.is_set():
        try:
            tick = await asyncio.wait_for(queue.get(), timeout=1.0)
        except asyncio.TimeoutError:
            continue
        except asyncio.CancelledError:
            break

        n_ticks += 1
        aid = tick.get("asset_id", "")
        lbl = labels.get(aid, aid[:16])

        if tick["event"] == "trade":
            try:
                sz = float(tick.get("size") or 0)
            except (ValueError, TypeError):
                continue
            window = trade_sizes[aid]
            if len(window) >= 10:
                mean = sum(window) / len(window)
                if mean > 0 and sz > mean * 3:
                    n_alerts += 1
                    log.warning("ALERT VOLUME_SPIKE %s size=%.0f vs mean=%.0f", lbl, sz, mean)
            window.append(sz)

        if tick["event"] not in ("book",) and tick.get("best_bid") and tick.get("best_ask"):
            try:
                bid, ask = float(tick["best_bid"]), float(tick["best_ask"])
            except (ValueError, TypeError):
                continue
            if bid <= 0 or ask <= 0:
                continue
            mid = (bid + ask) / 2
            spread_pct = (ask - bid) / mid if mid > 0 else 0
            if 0.10 < mid < 0.90 and spread_pct >= 0.20:
                n_alerts += 1
                log.warning("ALERT WIDE_SPREAD %s spread=%.1f%% bid=%.3f ask=%.3f",
                            lbl, spread_pct * 100, bid, ask)

            window = bba_hist[aid]
            window.append(bid)
            if len(window) >= 20:
                move = abs(bid - window[0])
                if move >= 0.03:
                    n_alerts += 1
                    log.warning("ALERT PRICE_MOVE %s %.3f->%.3f (%.1f%%)",
                                lbl, window[0], bid, move / window[0] * 100 if window[0] > 0 else 0)

    log.info("Alerts done. %d ticks, %d alerts", n_ticks, n_alerts)


# ──────────────────────────────────────────────────────────────────────
# Module 5b: DuckDB analytics on parquet
# ──────────────────────────────────────────────────────────────────────

def report():
    """Print analytics report from saved parquet files."""
    glob = str(RAW_DIR / "ticks_*.parquet")
    con = duckdb.connect(":memory:")

    print("\n" + "=" * 70)
    print("  POLYMARKET DATA PIPELINE — ANALYTICS REPORT")
    print("=" * 70)

    try:
        row = con.execute(f"""
            SELECT count(*) AS n,
                   count(DISTINCT market) AS markets,
                   min(ts) AS t_min, max(ts) AS t_max,
                   count(*) FILTER (event='trade') AS trades,
                   count(*) FILTER (event='price_change') AS price_chg,
                   count(*) FILTER (event='book') AS books,
                   count(*) FILTER (event='bba') AS bbas
            FROM read_parquet('{glob}')
        """).fetchone()
    except duckdb.IOException:
        print("  No data files found. Run the pipeline first.")
        print("=" * 70)
        return

    n, markets, t_min, t_max, trades, pchg, books, bbas = row
    print(f"\n  Total ticks:  {n:,}")
    print(f"  Markets:      {markets}")
    print(f"  Time range:   {t_min} → {t_max}")
    print(f"  Trades: {trades:,}  |  Price changes: {pchg:,}  |  Books: {books:,}  |  BBA: {bbas:,}")

    print(f"\n  {'─'*66}")
    print("  TOP MARKETS BY ACTIVITY")
    print(f"  {'─'*66}")
    rows = con.execute(f"""
        SELECT market,
               count(*) AS ticks,
               count(*) FILTER (event='trade') AS trades,
               count(DISTINCT asset_id) AS tokens
        FROM read_parquet('{glob}')
        GROUP BY market ORDER BY ticks DESC LIMIT 10
    """).fetchall()
    for mkt, ticks, trades, tokens in rows:
        print(f"  {mkt[:45]}…  ticks={ticks:,}  trades={trades}  tokens={tokens}")

    print(f"\n  {'─'*66}")
    print("  SPREAD DISTRIBUTION (from price_change events)")
    print(f"  {'─'*66}")
    rows = con.execute(f"""
        SELECT market,
               count(*) AS n,
               avg(CAST(best_ask AS DOUBLE) - CAST(best_bid AS DOUBLE)) AS avg_spread
        FROM read_parquet('{glob}')
        WHERE best_bid IS NOT NULL AND best_ask IS NOT NULL
        GROUP BY market ORDER BY avg_spread LIMIT 10
    """).fetchall()
    for mkt, n, avg_s in rows:
        print(f"  {mkt[:45]}…  n={n:,}  avg_spread={avg_s:.4f}")

    print(f"\n  {'─'*66}")
    print("  EVENT TYPE BREAKDOWN")
    print(f"  {'─'*66}")
    rows = con.execute(f"""
        SELECT event, count(*) AS n FROM read_parquet('{glob}')
        GROUP BY event ORDER BY n DESC
    """).fetchall()
    for ev, n in rows:
        print(f"  {ev:20s} {n:>10,}")

    print("\n" + "=" * 70 + "\n")


# ──────────────────────────────────────────────────────────────────────
# Module 4: Orchestrator
# ──────────────────────────────────────────────────────────────────────

async def run(seconds: int):
    log.info("Discovering markets via Gamma API...")
    markets = discover_markets()
    if not markets:
        log.error("No markets found")
        return

    labels = build_token_map(markets)
    token_ids = list(labels.keys())
    log.info("Pipeline starting: %d tokens from %d markets for %ds",
             len(token_ids), len(markets), seconds)

    main_q: asyncio.Queue = asyncio.Queue(maxsize=50_000)
    store_q: asyncio.Queue = asyncio.Queue(maxsize=50_000)
    alert_q: asyncio.Queue = asyncio.Queue(maxsize=50_000)
    stop = asyncio.Event()

    async def fanout():
        while not stop.is_set():
            try:
                tick = await asyncio.wait_for(main_q.get(), timeout=1.0)
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                return
            for q in (store_q, alert_q):
                try:
                    q.put_nowait(tick)
                except asyncio.QueueFull:
                    pass

    tasks = [
        asyncio.create_task(ingest(token_ids, main_q, stop), name="ingest"),
        asyncio.create_task(fanout(), name="fanout"),
        asyncio.create_task(store(store_q, stop), name="store"),
        asyncio.create_task(alert(alert_q, stop, labels), name="alert"),
    ]

    await asyncio.sleep(seconds)
    log.info("Time's up, shutting down...")
    stop.set()
    await asyncio.sleep(3)
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)

    report()


def main():
    p = argparse.ArgumentParser(description="Polymarket data pipeline MVP")
    p.add_argument("--seconds", type=int, default=60, help="Duration to stream (default 60)")
    p.add_argument("--report", action="store_true", help="Just print report on existing data")
    p.add_argument("--discover", action="store_true", help="Force re-discover markets")
    args = p.parse_args()

    if args.report:
        report()
        return

    if args.discover:
        CACHE_FILE.unlink(missing_ok=True)

    try:
        asyncio.run(run(args.seconds))
    except KeyboardInterrupt:
        log.info("Interrupted")
        report()


if __name__ == "__main__":
    main()
