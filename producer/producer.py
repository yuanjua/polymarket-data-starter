"""
Module 1 – Polymarket WebSocket producer → Kafka.

Connects to the Polymarket CLOB WebSocket, parses tick events,
and publishes flat JSON records to the `clob_ticks` Kafka topic.
Zero analytical computation – pure high-throughput ingestion.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time

import requests
import websockets
from confluent_kafka import Producer, KafkaError

WS_URL = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
GAMMA_API = "https://gamma-api.polymarket.com"

KAFKA_SERVERS = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka:29092")
KAFKA_TOPIC = os.environ.get("KAFKA_TOPIC", "clob_ticks")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-5s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("producer")

MAX_EVENTS = int(os.environ.get("MAX_EVENTS", "50"))
MAX_OUTCOMES_PER_EVENT = int(os.environ.get("MAX_OUTCOMES_PER_EVENT", "10"))


# ── Market discovery ─────────────────────────────────────────────────

def discover_markets() -> list[dict]:
    """Dynamically fetch top-volume active events and pick top outcomes."""
    seen_slugs: set[str] = set()
    unique_events: list[dict] = []
    offset = 0

    while len(unique_events) < MAX_EVENTS:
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
        new = 0
        for ev in batch:
            slug = ev.get("slug", "")
            if slug not in seen_slugs:
                seen_slugs.add(slug)
                unique_events.append(ev)
                new += 1
        if new == 0:
            break
        offset += len(batch)

    unique_events = unique_events[:MAX_EVENTS]
    log.info("Fetched %d unique events from Gamma API", len(unique_events))

    all_markets: list[dict] = []
    for ev in unique_events:
        title = ev.get("title", "")
        slug = ev.get("slug", "")
        tag = slug[:20].replace("-", "_")

        markets = ev.get("markets") or []
        top_mkts = sorted(markets, key=lambda m: float(m.get("volume24hr") or 0), reverse=True)

        count = 0
        for m in top_mkts[:MAX_OUTCOMES_PER_EVENT]:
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
                count += 1
        log.info("  [%-20s] %d outcomes from '%s'", tag, count, title[:50])

    log.info("Discovered %d markets across %d events", len(all_markets), len(unique_events))
    return all_markets


def build_token_map(markets: list[dict]) -> dict[str, str]:
    labels: dict[str, str] = {}
    for m in markets:
        tag = m["tag"]
        q = m["question"][:30].replace(" ", "")
        for i, tok in enumerate(m["tokens"]):
            labels[tok] = f"{tag}/{q}/{'YES' if i == 0 else 'NO'}"
    return labels


# ── Kafka producer ───────────────────────────────────────────────────

def make_kafka_producer() -> Producer:
    conf = {
        "bootstrap.servers": KAFKA_SERVERS,
        "client.id": "polymarket-producer",
        "linger.ms": 10,
        "batch.num.messages": 500,
        "compression.type": "lz4",
        "acks": "all",
    }
    return Producer(conf)


def delivery_report(err, msg):
    if err is not None:
        log.error("Kafka delivery failed: %s", err)


# ── WebSocket parsing ────────────────────────────────────────────────

def parse_message(msg: dict) -> list[dict]:
    et = msg.get("event_type", "")
    ts = msg.get("timestamp", "")

    if et == "book":
        bids, asks = msg.get("bids", []), msg.get("asks", [])
        return [{
            "ts": ts, "event": "book",
            "asset_id": msg.get("asset_id", ""),
            "market": msg.get("market", ""),
            "best_bid": float(bids[-1]["price"]) if bids else None,
            "best_ask": float(asks[0]["price"]) if asks else None,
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
                "price": _float(pc.get("price")),
                "size": _float(pc.get("size")),
                "side": pc.get("side"),
                "best_bid": _float(pc.get("best_bid")),
                "best_ask": _float(pc.get("best_ask")),
                "bid_depth": None, "ask_depth": None,
            })
        return ticks

    if et == "last_trade_price":
        return [{
            "ts": ts, "event": "trade",
            "asset_id": msg.get("asset_id", ""),
            "market": msg.get("market", ""),
            "price": _float(msg.get("price")),
            "size": _float(msg.get("size")),
            "side": msg.get("side"),
            "best_bid": None, "best_ask": None,
            "bid_depth": None, "ask_depth": None,
        }]

    if et == "best_bid_ask":
        return [{
            "ts": ts, "event": "bba",
            "asset_id": msg.get("asset_id", ""),
            "market": msg.get("market", ""),
            "best_bid": _float(msg.get("best_bid")),
            "best_ask": _float(msg.get("best_ask")),
            "price": None, "size": None, "side": None,
            "bid_depth": None, "ask_depth": None,
        }]

    return []


def _float(v) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (ValueError, TypeError):
        return None


# ── Main loop ────────────────────────────────────────────────────────

async def _ping(ws, stop: asyncio.Event):
    try:
        while not stop.is_set():
            await asyncio.sleep(10)
            await ws.send("PING")
    except (asyncio.CancelledError, websockets.ConnectionClosed):
        pass


async def stream(token_ids: list[str], kafka_prod: Producer):
    stop = asyncio.Event()
    produced = 0
    t0 = time.time()

    while True:
        try:
            async with websockets.connect(WS_URL, ping_interval=None, close_timeout=5) as ws:
                await ws.send(json.dumps({
                    "assets_ids": token_ids,
                    "type": "market",
                    "custom_feature_enabled": True,
                }))
                log.info("WS connected – subscribed to %d tokens", len(token_ids))
                ping_task = asyncio.create_task(_ping(ws, stop))

                try:
                    async for raw in ws:
                        if raw == "PONG":
                            continue
                        try:
                            payload = json.loads(raw)
                            msgs = payload if isinstance(payload, list) else [payload]
                            for m in msgs:
                                for tick in parse_message(m):
                                    value = json.dumps(tick).encode("utf-8")
                                    kafka_prod.produce(
                                        KAFKA_TOPIC,
                                        key=tick.get("market", "").encode("utf-8"),
                                        value=value,
                                        callback=delivery_report,
                                    )
                                    produced += 1
                            kafka_prod.poll(0)

                            if produced % 500 == 0 and produced > 0:
                                elapsed = time.time() - t0
                                log.info("Produced %d msgs (%.1f/s)", produced, produced / elapsed)
                        except Exception as e:
                            log.debug("Parse error: %s", e)
                finally:
                    ping_task.cancel()

        except (websockets.ConnectionClosed, ConnectionError, OSError) as e:
            log.warning("WS error: %s – reconnecting in 3 s", e)
            await asyncio.sleep(3)
        except asyncio.CancelledError:
            break

    kafka_prod.flush(timeout=10)
    log.info("Producer shutdown. Total produced: %d", produced)


def main():
    log.info("Starting Polymarket Kafka producer")
    log.info("Kafka: %s  Topic: %s", KAFKA_SERVERS, KAFKA_TOPIC)

    markets = discover_markets()
    if not markets:
        log.error("No markets found – exiting")
        return

    labels = build_token_map(markets)
    token_ids = list(labels.keys())
    log.info("Streaming %d tokens from %d markets", len(token_ids), len(markets))

    kafka_prod = make_kafka_producer()
    asyncio.run(stream(token_ids, kafka_prod))


if __name__ == "__main__":
    main()
